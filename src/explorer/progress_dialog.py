#!/usr/bin/env python3
"""
Aero7 Explorer - Windows 7 Ultimate Async File Operation Progress & Conflict Dialogs

Provides:
  - Pure-Python chunked async file operation engine (`OperationContext`,
    `copy_move_worker`, `delete_worker`) with pause/resume, cancellation,
    rolling-window real-time speed + ETA calculation, speed history buffer,
    and thread-safe conflict resolution (Replace / Skip / Keep both / Apply to all).
  - `Aero7ConflictDialog(Aero7DialogWindow)`: Authentic Windows 7 Command-Link
    file conflict dialog comparing source & destination files.
  - `Aero7ProgressDialog(Aero7DialogWindow)`: Authentic Windows 7 frosted-glass
    async progress window with aqua-green header banner, animated green shimmer
    progress bar (amber when paused, crimson on error), live item/bytes/speed/ETA,
    collapsible "More details" panel with Cairo speed curve, and Pause/Cancel controls.
"""

from __future__ import annotations

import collections
import datetime
import errno
import os
import shutil
import stat
import sys
import tempfile
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

import archive_helper as arch

CHUNK_SIZE = 256 * 1024  # 256 KiB per streaming chunk

def _bootstrap_common_path() -> None:
    here = Path(__file__).resolve().parent
    candidates = (
        here.parent / "apps" / "common",
        Path.home() / ".local" / "share" / "aero7-apps" / "common",
        Path("/usr/share/aero7-glass-suite/apps/common"),
        here,
    )
    for cand in reversed(candidates):
        if cand.is_dir():
            s = str(cand)
            if s not in sys.path:
                sys.path.insert(0, s)


_PROGRESS_CSS_LOADED = False
_AERO7_WINDOW_MOD: Any = None

# 5-language Win7 Progress & Conflict Dialog fallback strings
_FALLBACK_STRINGS: dict[str, dict[str, str]] = {
    "en": {
        "dlg.cancel": "Cancel",
        "cmd.close": "Close",
        "op.more_details": "More details",
        "op.fewer_details": "Hide details",
        "op.pause": "Pause",
        "op.resume": "Resume",
        "op.scanning": "Discovering items...",
        "op.paused": "Paused",
        "op.cancelling": "Cancelling...",
        "op.calculating": "Calculating...",
        "op.lbl_name": "Name:",
        "op.lbl_from": "From:",
        "op.lbl_to": "To:",
        "op.lbl_transferred": "Transferred:",
        "op.lbl_items_left": "Items remaining:",
        "op.lbl_speed": "Speed:",
        "op.lbl_eta": "Time remaining:",
        "op.completed_errors": "Completed with {n} error(s)",
        "conflict.title_copy": "Copy File",
        "conflict.title_move": "Move File",
        "conflict.heading": "There is already a file with the same name in this location.",
        "conflict.heading_click_keep": "Click the file you want to keep",
        "conflict.replace_title_copy": "Copy and Replace",
        "conflict.replace_title_move": "Move and Replace",
        "conflict.replace_desc_copy": "Replace the file in the destination folder with the file you are copying:",
        "conflict.replace_desc_move": "Replace the file in the destination folder with the file you are moving:",
        "conflict.skip_title_copy": "Don't copy",
        "conflict.skip_title_move": "Don't move",
        "conflict.skip_desc": "No files will be changed. Leave this file in the destination folder:",
        "conflict.keep_title_copy": "Copy, but keep both files",
        "conflict.keep_title_move": "Move, but keep both files",
        "conflict.keep_desc_copy": "The file you are copying will be renamed \"{renamed}\"",
        "conflict.keep_desc_move": "The file you are moving will be renamed \"{renamed}\"",
        "conflict.apply_next_n": "Do this for the next {n} conflicts",
        "conflict.apply_all": "Do this for all remaining conflicts",
        "conflict.size_fmt": "Size: {size}",
        "conflict.modified_fmt": "Date modified: {mtime}",
    },
    "zh-CN": {
        "dlg.cancel": "取消",
        "cmd.close": "关闭",
        "op.more_details": "详细信息",
        "op.fewer_details": "隐藏详细信息",
        "op.pause": "暂停",
        "op.resume": "继续",
        "op.scanning": "正在发现项目...",
        "op.paused": "已暂停",
        "op.cancelling": "正在取消...",
        "op.calculating": "正在计算...",
        "op.lbl_name": "名称:",
        "op.lbl_from": "从:",
        "op.lbl_to": "到:",
        "op.lbl_transferred": "已传输:",
        "op.lbl_items_left": "剩余项目:",
        "op.lbl_speed": "速度:",
        "op.lbl_eta": "剩余时间:",
        "op.completed_errors": "已完成，但出现 {n} 个错误",
        "conflict.title_copy": "复制文件",
        "conflict.title_move": "移动文件",
        "conflict.heading": "此位置已存在同名文件。",
        "conflict.heading_click_keep": "单击要保留的文件",
        "conflict.replace_title_copy": "复制和替换",
        "conflict.replace_title_move": "移动和替换",
        "conflict.replace_desc_copy": "用正在复制的文件替换目标文件夹中的文件:",
        "conflict.replace_desc_move": "用正在移动的文件替换目标文件夹中的文件:",
        "conflict.skip_title_copy": "不要复制",
        "conflict.skip_title_move": "不要移动",
        "conflict.skip_desc": "不会更改任何文件。将此文件保留在目标文件夹中:",
        "conflict.keep_title_copy": "复制，但保留这两个文件",
        "conflict.keep_title_move": "移动，但保留这两个文件",
        "conflict.keep_desc_copy": "正在复制的文件将被重命名为“{renamed}”",
        "conflict.keep_desc_move": "正在移动的文件将被重命名为“{renamed}”",
        "conflict.apply_next_n": "对下 {n} 个冲突执行此操作",
        "conflict.apply_all": "对后续所有冲突执行此操作",
        "conflict.size_fmt": "大小: {size}",
        "conflict.modified_fmt": "修改日期: {mtime}",
    },
    "zh-TW": {
        "dlg.cancel": "取消",
        "cmd.close": "關閉",
        "op.more_details": "詳細資訊",
        "op.fewer_details": "隱藏詳細資訊",
        "op.pause": "暫停",
        "op.resume": "繼續",
        "op.scanning": "正在探索項目...",
        "op.paused": "已暫停",
        "op.cancelling": "正在取消...",
        "op.calculating": "正在計算...",
        "op.lbl_name": "名稱:",
        "op.lbl_from": "從:",
        "op.lbl_to": "到:",
        "op.lbl_transferred": "已傳輸:",
        "op.lbl_items_left": "剩餘項目:",
        "op.lbl_speed": "速度:",
        "op.lbl_eta": "剩餘時間:",
        "op.completed_errors": "已完成，但發生 {n} 個錯誤",
        "conflict.title_copy": "複製檔案",
        "conflict.title_move": "移動檔案",
        "conflict.heading": "這個位置已經有同名的檔案。",
        "conflict.heading_click_keep": "按一下您要保留的檔案",
        "conflict.replace_title_copy": "複製並取代",
        "conflict.replace_title_move": "移動並取代",
        "conflict.replace_desc_copy": "以您正在複製的檔案取代目的地資料夾中的檔案:",
        "conflict.replace_desc_move": "以您正在移動的檔案取代目的地資料夾中的檔案:",
        "conflict.skip_title_copy": "不要複製",
        "conflict.skip_title_move": "不要移動",
        "conflict.skip_desc": "不會變更任何檔案。保留目的地資料夾中的這個檔案:",
        "conflict.keep_title_copy": "複製，但保留這兩個檔案",
        "conflict.keep_title_move": "移動，但保留這兩個檔案",
        "conflict.keep_desc_copy": "您正在複製的檔案將重新命名為「{renamed}」",
        "conflict.keep_desc_move": "您正在移動的檔案將重新命名為「{renamed}」",
        "conflict.apply_next_n": "對接下來的 {n} 個衝突執行此動作",
        "conflict.apply_all": "對所有剩餘的衝突執行此動作",
        "conflict.size_fmt": "大小: {size}",
        "conflict.modified_fmt": "修改日期: {mtime}",
    },
    "ja": {
        "dlg.cancel": "キャンセル",
        "cmd.close": "閉じる",
        "op.more_details": "詳細情報",
        "op.fewer_details": "詳細情報を隠す",
        "op.pause": "一時停止",
        "op.resume": "再開",
        "op.scanning": "項目を検出しています...",
        "op.paused": "一時停止中",
        "op.cancelling": "キャンセルしています...",
        "op.calculating": "計算中...",
        "op.lbl_name": "名前:",
        "op.lbl_from": "コピー元:",
        "op.lbl_to": "コピー先:",
        "op.lbl_transferred": "転送済み:",
        "op.lbl_items_left": "残りの項目:",
        "op.lbl_speed": "速度:",
        "op.lbl_eta": "残り時間:",
        "op.completed_errors": "{n} 件のエラーで完了しました",
        "conflict.title_copy": "ファイルのコピー",
        "conflict.title_move": "ファイルの移動",
        "conflict.heading": "この場所には同じ名前のファイルが既にあります。",
        "conflict.heading_click_keep": "残すファイルをクリックしてください",
        "conflict.replace_title_copy": "コピーして置き換える",
        "conflict.replace_title_move": "移動して置き換える",
        "conflict.replace_desc_copy": "コピー先のフォルダーのファイルをコピーするファイルで置き換えます:",
        "conflict.replace_desc_move": "移動先のフォルダーのファイルを移動するファイルで置き換えます:",
        "conflict.skip_title_copy": "コピーしない",
        "conflict.skip_title_move": "移動しない",
        "conflict.skip_desc": "ファイルは変更されません。コピー先のフォルダーのファイルをそのまま残します:",
        "conflict.keep_title_copy": "コピーするが、両方のファイルを保持する",
        "conflict.keep_title_move": "移動するが、両方のファイルを保持する",
        "conflict.keep_desc_copy": "コピーするファイルの名前は「{renamed}」に変更されます",
        "conflict.keep_desc_move": "移動するファイルの名前は「{renamed}」に変更されます",
        "conflict.apply_next_n": "次の {n} 個の競合に同じ処理を行う",
        "conflict.apply_all": "残りのすべての競合に同じ処理を行う",
        "conflict.size_fmt": "サイズ: {size}",
        "conflict.modified_fmt": "更新日時: {mtime}",
    },
    "ko": {
        "dlg.cancel": "취소",
        "cmd.close": "닫기",
        "op.more_details": "자세히",
        "op.fewer_details": "간단히",
        "op.pause": "일시 중지",
        "op.resume": "계속",
        "op.scanning": "항목 검색 중...",
        "op.paused": "일시 중지됨",
        "op.cancelling": "취소 중...",
        "op.calculating": "계산 중...",
        "op.lbl_name": "이름:",
        "op.lbl_from": "원본:",
        "op.lbl_to": "대상:",
        "op.lbl_transferred": "전송됨:",
        "op.lbl_items_left": "남은 항목:",
        "op.lbl_speed": "속도:",
        "op.lbl_eta": "남은 시간:",
        "op.completed_errors": "{n}개의 오류와 함께 완료됨",
        "conflict.title_copy": "파일 복사",
        "conflict.title_move": "파일 이동",
        "conflict.heading": "이 위치에 같은 이름의 파일이 이미 있습니다.",
        "conflict.heading_click_keep": "유지할 파일을 클릭하십시오",
        "conflict.replace_title_copy": "복사하고 바꾸기",
        "conflict.replace_title_move": "이동하고 바꾸기",
        "conflict.replace_desc_copy": "대상 폴더의 파일을 복사 중인 파일로 바꿉니다:",
        "conflict.replace_desc_move": "대상 폴더의 파일을 이동 중인 파일로 바꿉니다:",
        "conflict.skip_title_copy": "복사 안 함",
        "conflict.skip_title_move": "이동 안 함",
        "conflict.skip_desc": "파일이 변경되지 않습니다. 대상 폴더에 이 파일을 그대로 둡니다:",
        "conflict.keep_title_copy": "복사하지만 두 파일 모두 유지",
        "conflict.keep_title_move": "이동하지만 두 파일 모두 유지",
        "conflict.keep_desc_copy": "복사 중인 파일의 이름이 \"{renamed}\"(으)로 바뀝니다",
        "conflict.keep_desc_move": "이동 중인 파일의 이름이 \"{renamed}\"(으)로 바뀝니다",
        "conflict.apply_next_n": "다음 {n}개의 충돌에 대해 이 작업 수행",
        "conflict.apply_all": "남은 모든 충돌에 대해 이 작업 수행",
        "conflict.size_fmt": "크기: {size}",
        "conflict.modified_fmt": "수정한 날짜: {mtime}",
    },
}

# Progress & Conflict dialog styles now live in explorer.css (loaded at canonical APP_CSS_PRIORITY = 812)
_PROGRESS_EXTRA_CSS = ""


def _ensure_progress_css() -> None:
    global _PROGRESS_CSS_LOADED
    if _PROGRESS_CSS_LOADED or not _HAS_GTK:
        return
    css_path = Path(__file__).resolve().parent / "explorer.css"
    ensure_fn = getattr(_AERO7_WINDOW_MOD, "ensure_aero7_css", None)
    if callable(ensure_fn):
        ensure_fn(css_path if css_path.is_file() else None)
    load_fn = getattr(_AERO7_WINDOW_MOD, "load_app_css", None)
    if callable(load_fn) and css_path.is_file():
        load_fn(css_path)
    _PROGRESS_CSS_LOADED = True


def _normalize_lang_code(code: str | None) -> str:
    if not code:
        return "en"
    low = str(code).lower().replace("_", "-")
    if low.startswith("zh-tw") or low.startswith("zh-hk") or low.startswith("zh-hant"):
        return "zh-TW"
    if low.startswith("zh"):
        return "zh-CN"
    if low.startswith("ja"):
        return "ja"
    if low.startswith("ko"):
        return "ko"
    return "en"


def _tr(i18n: Any, key: str, **kwargs: Any) -> str:
    """Resolve key through i18n.t() first, falling back to 5-language defaults."""
    if i18n is not None and hasattr(i18n, "t"):
        try:
            res = i18n.t(key, **kwargs)
            if isinstance(res, str) and res and res != key:
                return res
        except Exception:
            pass
    lang = _normalize_lang_code(getattr(i18n, "lang", "en") if i18n is not None else "en")
    table = _FALLBACK_STRINGS.get(lang, _FALLBACK_STRINGS["en"])
    raw = table.get(key) or _FALLBACK_STRINGS["en"].get(key) or key
    if kwargs:
        try:
            return raw.format(**kwargs)
        except Exception:
            return raw
    return raw


def classify_conflict_icon(name: str, is_dir: bool = False) -> str:
    """Return a freedesktop icon name suited for Win7 conflict file preview tiles."""
    if is_dir:
        return "folder"
    low = (name or "").lower()
    if any(low.endswith(ext) for ext in (".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".svg", ".ico")):
        return "image-x-generic"
    if any(low.endswith(ext) for ext in (".mp3", ".wav", ".flac", ".ogg", ".m4a", ".aac")):
        return "audio-x-generic"
    if any(low.endswith(ext) for ext in (".mp4", ".mkv", ".avi", ".webm", ".mov")):
        return "video-x-generic"
    if any(low.endswith(ext) for ext in (".zip", ".tar", ".gz", ".tgz", ".bz2", ".xz", ".7z", ".rar")):
        return "package-x-generic"
    if any(low.endswith(ext) for ext in (".sh", ".py", ".js", ".ts", ".bash")):
        return "text-x-script"
    return "text-x-generic"


def progress_bar_state(snap: ProgressSnapshot) -> str:
    """Map ProgressSnapshot to canonical visual state: 'error'|'paused'|'scanning'|'done'|'running'."""
    if snap.errors:
        return "error"
    if snap.phase == "paused":
        return "paused"
    if snap.phase == "scanning":
        return "scanning"
    if snap.phase == "done":
        return "done"
    return "running"


def compute_taskbar_progress_state(
    snap: ProgressSnapshot,
    *,
    has_active_conflict: bool = False,
) -> tuple[str, float]:
    """Map ProgressSnapshot + conflict status to ITaskbarList3 / Unity.LauncherEntry (state, fraction)."""
    frac = max(0.0, min(1.0, float(snap.fraction)))
    if snap.errors:
        return ("error", frac if frac > 0.0 else 1.0)
    if has_active_conflict or snap.phase == "paused":
        return ("paused", frac)
    if snap.phase == "scanning":
        return ("indeterminate", 0.0)
    if snap.phase == "done":
        return ("none", 0.0)
    return ("normal", frac)

try:
    import gi

    gi.require_version("Gtk", "4.0")
    gi.require_version("Gdk", "4.0")
    gi.require_version("Gio", "2.0")
    from gi.repository import Gdk, Gio, GLib, Gtk, Pango  # noqa: E402

    _bootstrap_common_path()
    import aero7_window as _a7w  # noqa: E402

    _AERO7_WINDOW_MOD = _a7w
    Aero7DialogWindow = _a7w.Aero7DialogWindow
    make_color_icon = _a7w.make_color_icon

    _HAS_GTK = True
except Exception:
    _HAS_GTK = False


# ---------------------------------------------------------------------------
# Pure-Python Formatting Helpers (zero GI dependency)
# ---------------------------------------------------------------------------

def format_size(size: int) -> str:
    if size < 0:
        return "0 B"
    if size < 1024:
        return f"{size} B"
    val = float(size)
    for unit in ("KB", "MB", "GB", "TB"):
        val /= 1024.0
        if val < 1024.0 or unit == "TB":
            return f"{val:.1f} {unit}" if val < 100 else f"{val:.0f} {unit}"
    return f"{size} B"


def format_rate(bytes_per_sec: float) -> str:
    if bytes_per_sec <= 0:
        return "0 B/s"
    if bytes_per_sec < 1024:
        return f"{bytes_per_sec:.0f} B/s"
    val = float(bytes_per_sec)
    for unit in ("KB/s", "MB/s", "GB/s"):
        val /= 1024.0
        if val < 1024.0 or unit == "GB/s":
            return f"{val:.1f} {unit}" if val < 100 else f"{val:.0f} {unit}"
    return f"{bytes_per_sec:.0f} B/s"


def format_mtime(ts: float) -> str:
    if ts <= 0:
        return "—"
    try:
        return datetime.datetime.fromtimestamp(ts).strftime("%Y/%m/%d %H:%M")
    except Exception:
        return "—"


def format_eta(seconds: float | None, t: Callable[..., str]) -> str:
    if seconds is None or seconds < 0 or seconds > 3600 * 99:
        return t("op.calculating")
    sec = int(round(seconds))
    if sec <= 1:
        return t("op.eta_less_sec")
    if sec < 60:
        return t("op.eta_secs", s=sec)
    mins, rem_s = divmod(sec, 60)
    if mins < 60:
        return t("op.eta_mins", m=mins, s=rem_s)
    hrs, rem_m = divmod(mins, 60)
    return t("op.eta_hours", h=hrs, m=rem_m)


# ---------------------------------------------------------------------------
# Thread-Safe Operation State & Context
# ---------------------------------------------------------------------------

@dataclass
class ConflictInfo:
    src_name: str
    src_size: int
    src_mtime: float
    dest_path: Path
    dest_size: int
    dest_mtime: float
    renamed_preview: str
    is_dir: bool = False
    src_path: Path | None = None
    op_kind: str = "copy"
    remaining_conflicts: int = 0
    icon_name: str = ""


@dataclass
class ProgressSnapshot:
    phase: str = "scanning"  # scanning | running | paused | cancelling | done
    current_name: str = ""
    current_src_dir: str = ""
    current_dst_dir: str = ""
    src_label: str = ""
    dst_label: str = ""
    total_items: int = 0
    done_items: int = 0
    total_bytes: int = 0
    done_bytes: int = 0
    speed_bps: float = 0.0
    eta_seconds: float | None = None
    fraction: float = 0.0
    errors: list[str] = field(default_factory=list)
    cancelled: bool = False


@dataclass
class OperationResult:
    op_kind: str
    cancelled: bool
    done_items: int
    total_items: int
    done_bytes: int
    errors: list[str]
    moved_uris: list[str] = field(default_factory=list)


class OperationContext:
    """
    Thread-safe progress/control bridge shared between background I/O worker
    and GTK4 UI (or headless unit test harness).
    """

    def __init__(
        self,
        op_kind: str,
        t_func: Callable[..., str],
        conflict_resolver: Callable[[ConflictInfo], tuple[str, bool]] | None = None,
        src_label: str = "",
        dst_label: str = "",
    ) -> None:
        self.op_kind = op_kind
        self.t = t_func
        self._conflict_resolver = conflict_resolver

        self._lock = threading.Lock()
        self._run_event = threading.Event()
        self._run_event.set()  # set = running, clear = paused
        self._cancel_event = threading.Event()

        self._phase = "scanning"
        self._current_name = ""
        self._current_src_dir = ""
        self._current_dst_dir = ""
        self._src_label = src_label
        self._dst_label = dst_label

        self._total_items = 0
        self._done_items = 0
        self._total_bytes = 0
        self._done_bytes = 0
        self._errors: list[str] = []
        self._moved_uris: list[str] = []

        self._apply_all_policy: str | None = None
        self._pending_conflicts: int = 0

        self._start_time = time.monotonic()
        self._pause_started: float | None = None
        self._paused_total = 0.0
        self._samples: collections.deque[tuple[float, int]] = collections.deque(maxlen=64)
        self._speed_bps = 0.0
        self._speed_history: collections.deque[float] = collections.deque([0.0] * 48, maxlen=48)
        self._last_hist_push = 0.0

    # --- Control API (called from UI thread) ---

    def pause(self) -> None:
        with self._lock:
            if not self._run_event.is_set() or self._cancel_event.is_set():
                return
            self._run_event.clear()
            self._pause_started = time.monotonic()
            if self._phase == "running":
                self._phase = "paused"

    def resume(self) -> None:
        with self._lock:
            if self._run_event.is_set():
                return
            if self._pause_started is not None:
                self._paused_total += max(0.0, time.monotonic() - self._pause_started)
                self._pause_started = None
            self._samples.clear()
            self._run_event.set()
            if self._phase == "paused":
                self._phase = "running"

    def is_paused(self) -> bool:
        return not self._run_event.is_set()

    def cancel(self) -> None:
        with self._lock:
            self._cancel_event.set()
            self._run_event.set()  # unblock paused worker immediately
            self._phase = "cancelling"

    def is_cancelled(self) -> bool:
        return self._cancel_event.is_set()

    # --- Worker API (called from background thread) ---

    def wait_if_paused(self) -> None:
        while not self._run_event.is_set() and not self._cancel_event.is_set():
            self._run_event.wait(0.08)

    def set_phase_scanning(self) -> None:
        with self._lock:
            if not self._cancel_event.is_set():
                self._phase = "scanning"

    def set_locations(self, src_label: str | None = None, dst_label: str | None = None) -> None:
        with self._lock:
            if src_label is not None:
                self._src_label = src_label
            if dst_label is not None:
                self._dst_label = dst_label

    def set_totals(self, total_items: int, total_bytes: int) -> None:
        now = time.monotonic()
        with self._lock:
            self._total_items = max(0, total_items)
            self._total_bytes = max(0, total_bytes)
            self._start_time = now
            self._paused_total = 0.0
            self._samples.clear()
            self._samples.append((now, self._done_bytes))
            if not self._cancel_event.is_set():
                self._phase = "paused" if not self._run_event.is_set() else "running"

    def set_current_item(self, name: str, src_dir: str = "", dst_dir: str = "") -> None:
        with self._lock:
            self._current_name = name
            if src_dir:
                self._current_src_dir = src_dir
            if dst_dir:
                self._current_dst_dir = dst_dir

    def add_bytes(self, delta: int) -> None:
        if delta <= 0:
            return
        now = time.monotonic()
        with self._lock:
            self._done_bytes += delta
            self._samples.append((now, self._done_bytes))
            self._recalc_speed_locked(now)

    def item_done(self) -> None:
        with self._lock:
            self._done_items += 1

    def record_moved_uri(self, uri: str) -> None:
        with self._lock:
            self._moved_uris.append(uri)

    def record_error(self, message: str) -> None:
        with self._lock:
            self._errors.append(message)

    def mark_finished(self) -> OperationResult:
        with self._lock:
            self._phase = "done"
            return OperationResult(
                op_kind=self.op_kind,
                cancelled=self._cancel_event.is_set(),
                done_items=self._done_items,
                total_items=self._total_items,
                done_bytes=self._done_bytes,
                errors=list(self._errors),
                moved_uris=list(self._moved_uris),
            )

    def set_pending_conflicts(self, count: int) -> None:
        with self._lock:
            self._pending_conflicts = max(0, int(count))

    def resolve_conflict(
        self,
        src_name: str,
        src_size: int,
        src_mtime: float,
        dest_path: Path,
        is_dir: bool = False,
        *,
        src_path: Path | None = None,
        remaining_conflicts: int | None = None,
    ) -> str:
        """
        Return one of: 'replace' | 'skip' | 'keep_both' | 'cancel'.
        Pauses speed accounting while awaiting interactive user resolution.
        """
        if self._cancel_event.is_set():
            return "cancel"
        with self._lock:
            if self._pending_conflicts > 0:
                self._pending_conflicts -= 1
            rem_count = (
                max(0, int(remaining_conflicts))
                if remaining_conflicts is not None
                else self._pending_conflicts
            )
            if self._apply_all_policy is not None:
                return self._apply_all_policy

        if self._conflict_resolver is None:
            return "keep_both"

        dest_size = 0
        dest_mtime = 0.0
        try:
            st = dest_path.stat()
            dest_size = 0 if stat.S_ISDIR(st.st_mode) else st.st_size
            dest_mtime = st.st_mtime
        except OSError:
            pass

        preview = arch.unique_dest_path(dest_path.parent, dest_path.name, is_dir_hint=is_dir).name
        info = ConflictInfo(
            src_name=src_name,
            src_size=src_size,
            src_mtime=src_mtime,
            dest_path=dest_path,
            dest_size=dest_size,
            dest_mtime=dest_mtime,
            renamed_preview=preview,
            is_dir=is_dir,
            src_path=src_path,
            op_kind=self.op_kind,
            remaining_conflicts=rem_count,
            icon_name=classify_conflict_icon(src_name, is_dir),
        )

        # Exclude interactive decision wait time from speed / ETA measurements
        wait_start = time.monotonic()
        action, apply_all = self._conflict_resolver(info)
        wait_elapsed = max(0.0, time.monotonic() - wait_start)

        with self._lock:
            self._paused_total += wait_elapsed
            self._samples.clear()
            if action == "cancel":
                self._cancel_event.set()
            elif apply_all and action in ("replace", "skip", "keep_both"):
                self._apply_all_policy = action
        return action

    def _recalc_speed_locked(self, now: float) -> None:
        # Keep a 2.0-second rolling window for responsive real-time rate
        while len(self._samples) > 2 and (now - self._samples[0][0]) > 2.0:
            self._samples.popleft()
        inst = 0.0
        if len(self._samples) >= 2:
            dt = now - self._samples[0][0]
            db = self._samples[-1][1] - self._samples[0][1]
            if dt > 0.05:
                inst = max(0.0, db / dt)
        elapsed = max(0.05, (now - self._start_time) - self._paused_total)
        avg = self._done_bytes / elapsed
        rate = inst if inst > 0 else avg
        if self._speed_bps <= 0:
            self._speed_bps = rate
        else:
            # Smooth EMA so UI numbers remain readable without frantic jitter
            self._speed_bps = self._speed_bps * 0.65 + rate * 0.35

    def snapshot(self) -> tuple[ProgressSnapshot, list[float]]:
        now = time.monotonic()
        with self._lock:
            is_paused = not self._run_event.is_set()
            if not is_paused and self._phase == "running":
                # Decay speed toward 0 if stalled between chunks for >2.5s
                if self._samples and (now - self._samples[-1][0]) > 2.5:
                    self._speed_bps *= 0.7
                    if self._speed_bps < 1.0:
                        self._speed_bps = 0.0
                if now - self._last_hist_push >= 0.16:
                    self._last_hist_push = now
                    self._speed_history.append(self._speed_bps)
            elif is_paused:
                if now - self._last_hist_push >= 0.25:
                    self._last_hist_push = now
                    self._speed_history.append(0.0)

            if self._total_bytes > 0:
                frac = min(1.0, max(0.0, self._done_bytes / self._total_bytes))
            elif self._total_items > 0:
                frac = min(1.0, max(0.0, self._done_items / self._total_items))
            else:
                frac = 0.0

            eta: float | None = None
            if not is_paused and self._total_bytes > 0 and self._speed_bps > 1.0:
                rem = max(0, self._total_bytes - self._done_bytes)
                eta = rem / self._speed_bps
            elif self._done_items >= self._total_items and self._total_items > 0 and self._phase == "done":
                eta = 0.0

            snap = ProgressSnapshot(
                phase=self._phase,
                current_name=self._current_name,
                current_src_dir=self._current_src_dir,
                current_dst_dir=self._current_dst_dir,
                src_label=self._src_label,
                dst_label=self._dst_label,
                total_items=self._total_items,
                done_items=self._done_items,
                total_bytes=self._total_bytes,
                done_bytes=self._done_bytes,
                speed_bps=0.0 if is_paused else self._speed_bps,
                eta_seconds=None if is_paused else eta,
                fraction=frac,
                errors=list(self._errors),
                cancelled=self._cancel_event.is_set(),
            )
            return snap, list(self._speed_history)


# ---------------------------------------------------------------------------
# Pure-Python Chunked Copy / Move / Delete Workers
# ---------------------------------------------------------------------------

def _scan_path_totals(
    paths: list[Path],
    is_cancelled: Callable[[], bool],
) -> tuple[int, int]:
    """Return (total_file_items, total_bytes) recursively without following symlinks."""
    total_items = 0
    total_bytes = 0
    for p in paths:
        if is_cancelled():
            break
        if p.is_symlink():
            total_items += 1
            continue
        if not p.exists():
            continue
        if p.is_dir():
            stack = [p]
            dir_has_files = False
            while stack:
                if is_cancelled():
                    break
                cur = stack.pop()
                try:
                    with os.scandir(cur) as it:
                        for entry in it:
                            if is_cancelled():
                                break
                            try:
                                if entry.is_symlink():
                                    total_items += 1
                                    dir_has_files = True
                                elif entry.is_dir(follow_symlinks=False):
                                    stack.append(Path(entry.path))
                                else:
                                    total_items += 1
                                    dir_has_files = True
                                    total_bytes += entry.stat(follow_symlinks=False).st_size
                            except OSError:
                                continue
                except OSError:
                    continue
            if not dir_has_files:
                total_items += 1
        else:
            total_items += 1
            try:
                total_bytes += p.stat().st_size
            except OSError:
                pass
    return total_items, total_bytes


def _is_same_or_subpath(parent_dir: Path, candidate: Path) -> bool:
    """True if candidate equals parent_dir or lies inside parent_dir (resolving symlinks)."""
    try:
        try:
            p_real = os.path.realpath(str(parent_dir))
        except OSError:
            p_real = os.path.abspath(str(parent_dir))
        try:
            c_real = os.path.realpath(str(candidate))
        except OSError:
            c_real = os.path.abspath(str(candidate))
        return os.path.commonpath([p_real, c_real]) == p_real
    except ValueError:
        return False


def _copy_single_file_chunked(
    src: Path,
    dest: Path,
    ctx: OperationContext,
) -> bool:
    """Stream src into a sibling temp file, then atomically replace dest on completion."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        dir=str(dest.parent),
        prefix=".aero7-copy-",
        suffix=".tmp",
    )
    tmp_path = Path(tmp_name)
    completed = False
    try:
        try:
            out_f = os.fdopen(fd, "wb")
        except Exception:
            os.close(fd)
            raise
        with out_f:
            with open(src, "rb") as in_f:
                while True:
                    ctx.wait_if_paused()
                    if ctx.is_cancelled():
                        break
                    buf = in_f.read(CHUNK_SIZE)
                    if not buf:
                        break
                    out_f.write(buf)
                    ctx.add_bytes(len(buf))
            if not ctx.is_cancelled():
                out_f.flush()
        if not ctx.is_cancelled():
            try:
                shutil.copystat(src, tmp_path, follow_symlinks=False)
            except OSError:
                pass
            os.replace(str(tmp_path), str(dest))
            completed = True
    finally:
        if not completed:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass
    return completed


def _copy_or_move_file(
    src: Path,
    dest: Path,
    is_move: bool,
    ctx: OperationContext,
) -> bool:
    """
    Copy or move one file/symlink from src to dest with conflict resolution.
    Returns True if source was successfully transferred (and can be considered moved).
    """
    ctx.wait_if_paused()
    if ctx.is_cancelled():
        return False

    ctx.set_current_item(name=src.name, src_dir=str(src.parent), dst_dir=str(dest.parent))

    src_abs = os.path.abspath(str(src))
    dst_abs = os.path.abspath(str(dest))
    if src_abs == dst_abs:
        if is_move:
            # Moving onto itself is a safe no-op
            try:
                sz = 0 if src.is_symlink() else src.stat().st_size
            except OSError:
                sz = 0
            ctx.add_bytes(sz)
            ctx.item_done()
            return True
        # Copying into same directory: classic Win7 auto-rename ("file (2).ext")
        dest = arch.unique_dest_path(dest.parent, dest.name, is_dir_hint=False)

    try:
        st = src.lstat()
        src_size = 0 if stat.S_ISLNK(st.st_mode) else st.st_size
        src_mtime = st.st_mtime
    except OSError as exc:
        ctx.record_error(f"{src.name}: {exc}")
        ctx.item_done()
        return False

    final_dest = dest
    if final_dest.exists() or final_dest.is_symlink():
        decision = ctx.resolve_conflict(
            src_name=src.name,
            src_size=src_size,
            src_mtime=src_mtime,
            dest_path=final_dest,
            is_dir=False,
            src_path=src,
        )
        if decision == "cancel":
            return False
        if decision == "skip":
            ctx.add_bytes(src_size)
            ctx.item_done()
            return False
        if decision == "keep_both":
            final_dest = arch.unique_dest_path(dest.parent, dest.name, is_dir_hint=False)
        elif decision == "replace":
            if final_dest.is_dir() and not final_dest.is_symlink():
                try:
                    shutil.rmtree(final_dest)
                except OSError as exc:
                    ctx.record_error(f"{src.name}: {exc}")
                    ctx.item_done()
                    return False

    try:
        if src.is_symlink():
            if final_dest.exists() or final_dest.is_symlink():
                final_dest.unlink()
            final_dest.parent.mkdir(parents=True, exist_ok=True)
            os.symlink(os.readlink(src), final_dest)
            if is_move:
                src.unlink()
            ctx.item_done()
            return True

        if is_move:
            final_dest.parent.mkdir(parents=True, exist_ok=True)
            try:
                # os.replace atomically replaces a destination symlink itself rather than following it
                os.replace(str(src), str(final_dest))
                ctx.add_bytes(src_size)
                ctx.item_done()
                return True
            except OSError as exc:
                if exc.errno != errno.EXDEV:
                    raise
                # Cross-filesystem move: atomic chunked copy then unlink source
                ok = _copy_single_file_chunked(src, final_dest, ctx)
                if ok:
                    src.unlink()
                    ctx.item_done()
                return ok

        ok = _copy_single_file_chunked(src, final_dest, ctx)
        if ok:
            ctx.item_done()
        return ok
    except Exception as exc:
        ctx.record_error(f"{src.name}: {exc}")
        ctx.item_done()
        return False


def _copy_or_move_dir(
    src_dir: Path,
    dest_dir: Path,
    is_move: bool,
    ctx: OperationContext,
) -> bool:
    """
    Recursively copy or move a directory into dest_dir (merging if dest_dir exists).
    Returns True if all items in src_dir were successfully moved/copied.
    """
    ctx.wait_if_paused()
    if ctx.is_cancelled():
        return False

    src_abs = os.path.abspath(str(src_dir))
    dst_abs = os.path.abspath(str(dest_dir))

    if src_abs == dst_abs:
        if is_move:
            return True
        dest_dir = arch.unique_dest_path(dest_dir.parent, dest_dir.name, is_dir_hint=True)
    elif _is_same_or_subpath(src_dir, dest_dir):
        ctx.record_error(ctx.t("op.err_same_or_nested", name=src_dir.name))
        return False

    # Fast-path same-filesystem move when target does not yet exist
    if is_move and not dest_dir.exists() and not dest_dir.is_symlink():
        try:
            dest_dir.parent.mkdir(parents=True, exist_ok=True)
            dir_items, dir_bytes = _scan_path_totals([src_dir], ctx.is_cancelled)
            os.rename(src_dir, dest_dir)
            ctx.set_current_item(name=src_dir.name, src_dir=str(src_dir.parent), dst_dir=str(dest_dir.parent))
            ctx.add_bytes(dir_bytes)
            for _ in range(max(1, dir_items)):
                ctx.item_done()
            return True
        except OSError as exc:
            if exc.errno != errno.EXDEV:
                # Fall through to recursive merge/copy if rename rejected
                pass

    # If destination exists as a symlink (including symlink-to-directory) or regular file, prompt conflict
    if dest_dir.is_symlink() or (dest_dir.exists() and not dest_dir.is_dir()):
        try:
            st = src_dir.stat()
            src_mtime = st.st_mtime
        except OSError:
            src_mtime = 0.0
        decision = ctx.resolve_conflict(
            src_name=src_dir.name,
            src_size=0,
            src_mtime=src_mtime,
            dest_path=dest_dir,
            is_dir=True,
            src_path=src_dir,
        )
        if decision == "cancel" or decision == "skip":
            return False
        if decision == "keep_both":
            dest_dir = arch.unique_dest_path(dest_dir.parent, dest_dir.name, is_dir_hint=True)
        elif decision == "replace":
            try:
                dest_dir.unlink()
            except OSError as exc:
                ctx.record_error(f"{src_dir.name}: {exc}")
                return False

    try:
        dest_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        ctx.record_error(f"{src_dir.name}: {exc}")
        return False

    all_ok = True
    had_entries = False
    try:
        with os.scandir(src_dir) as it:
            children = sorted(it, key=lambda d: d.name.lower())
    except OSError as exc:
        ctx.record_error(f"{src_dir.name}: {exc}")
        return False

    for child in children:
        ctx.wait_if_paused()
        if ctx.is_cancelled():
            return False
        had_entries = True
        child_src = Path(child.path)
        child_dst = dest_dir / child.name
        if child.is_dir(follow_symlinks=False):
            ok = _copy_or_move_dir(child_src, child_dst, is_move, ctx)
            if not ok:
                all_ok = False
        else:
            ok = _copy_or_move_file(child_src, child_dst, is_move, ctx)
            if not ok:
                all_ok = False

    if not had_entries:
        ctx.set_current_item(name=src_dir.name, src_dir=str(src_dir.parent), dst_dir=str(dest_dir.parent))
        ctx.item_done()

    try:
        shutil.copystat(src_dir, dest_dir, follow_symlinks=False)
    except OSError:
        pass

    if is_move and all_ok and not ctx.is_cancelled():
        try:
            src_dir.rmdir()
        except OSError:
            pass

    return all_ok


def _count_copy_move_conflicts(
    src_items: list[tuple[str, Path]],
    dest_dir: Path,
    is_cancelled: Callable[[], bool],
) -> int:
    """Estimate colliding file entries before copy/move so conflict dialog shows N remaining."""
    conflicts = 0
    for _uri, src_p in src_items:
        if is_cancelled():
            break
        target = dest_dir / src_p.name
        if os.path.abspath(str(src_p)) == os.path.abspath(str(target)):
            continue
        if src_p.is_dir() and not src_p.is_symlink():
            if not target.exists() and not target.is_symlink():
                continue
            if target.is_symlink() or not target.is_dir():
                conflicts += 1
                continue
            stack: list[tuple[Path, Path]] = [(src_p, target)]
            while stack:
                if is_cancelled():
                    break
                cur_s, cur_d = stack.pop()
                try:
                    with os.scandir(cur_s) as it:
                        for ent in it:
                            if is_cancelled():
                                break
                            cs = Path(ent.path)
                            cd = cur_d / ent.name
                            if not (cd.exists() or cd.is_symlink()):
                                continue
                            if ent.is_dir(follow_symlinks=False) and cd.is_dir() and not cd.is_symlink():
                                stack.append((cs, cd))
                            else:
                                conflicts += 1
                except OSError:
                    continue
        elif target.exists() or target.is_symlink():
            conflicts += 1
    return conflicts


def copy_move_worker(
    src_items: list[tuple[str, Path]],
    dest_dir: Path,
    is_move: bool,
    ctx: OperationContext,
) -> None:
    """
    Async worker for Copy / Move operations.
    `src_items` is a list of `(orig_uri, local_path)` pairs.
    """
    ctx.set_phase_scanning()
    paths = [p for _, p in src_items]
    total_items, total_bytes = _scan_path_totals(paths, ctx.is_cancelled)
    if ctx.is_cancelled():
        return
    ctx.set_pending_conflicts(_count_copy_move_conflicts(src_items, dest_dir, ctx.is_cancelled))
    ctx.set_totals(total_items=max(total_items, 1), total_bytes=total_bytes)

    for uri, src_p in src_items:
        ctx.wait_if_paused()
        if ctx.is_cancelled():
            break
        if not src_p.exists() and not src_p.is_symlink():
            continue

        target = dest_dir / src_p.name
        if src_p.is_dir() and not src_p.is_symlink():
            ok = _copy_or_move_dir(src_p, target, is_move, ctx)
        else:
            ok = _copy_or_move_file(src_p, target, is_move, ctx)

        if is_move and ok:
            ctx.record_moved_uri(uri)


def _delete_local_tree(
    root: Path,
    ctx: OperationContext,
) -> None:
    """Iteratively delete a local directory tree with pause/cancel and progress."""
    files_to_del: list[Path] = []
    dirs_to_del: list[Path] = []
    stack: list[Path] = [root]

    while stack:
        if ctx.is_cancelled():
            return
        cur = stack.pop()
        dirs_to_del.append(cur)
        try:
            with os.scandir(cur) as it:
                for entry in it:
                    if ctx.is_cancelled():
                        return
                    ep = Path(entry.path)
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(ep)
                        else:
                            files_to_del.append(ep)
                    except OSError:
                        files_to_del.append(ep)
        except OSError as exc:
            ctx.record_error(f"{cur.name}: {exc}")

    for fp in files_to_del:
        ctx.wait_if_paused()
        if ctx.is_cancelled():
            return
        ctx.set_current_item(name=fp.name, src_dir=str(fp.parent), dst_dir="")
        try:
            sz = 0 if fp.is_symlink() else fp.stat().st_size
        except OSError:
            sz = 0
        try:
            fp.unlink()
        except OSError as exc:
            ctx.record_error(f"{fp.name}: {exc}")
        ctx.add_bytes(sz)
        ctx.item_done()

    for dp in reversed(dirs_to_del):
        ctx.wait_if_paused()
        if ctx.is_cancelled():
            return
        ctx.set_current_item(name=dp.name, src_dir=str(dp.parent), dst_dir="")
        try:
            dp.rmdir()
        except OSError as exc:
            ctx.record_error(f"{dp.name}: {exc}")
        if not files_to_del and dp == root:
            ctx.item_done()


def _gio_delete_recursive(gfile: Any, display_name: str, ctx: OperationContext) -> None:
    """Recursively delete a virtual Gio.File (such as folders inside trash:///)."""
    ctx.wait_if_paused()
    if ctx.is_cancelled():
        return
    try:
        info = gfile.query_info("standard::type", Gio.FileQueryInfoFlags.NOFOLLOW_SYMLINKS, None)
        is_dir = info.get_file_type() == Gio.FileType.DIRECTORY
    except Exception:
        is_dir = False

    if is_dir:
        try:
            enum = gfile.enumerate_children("standard::name,standard::display-name", Gio.FileQueryInfoFlags.NOFOLLOW_SYMLINKS, None)
            while True:
                if ctx.is_cancelled():
                    break
                cinfo = enum.next_file(None)
                if cinfo is None:
                    break
                child = enum.get_child(cinfo)
                _gio_delete_recursive(child, cinfo.get_display_name() or cinfo.get_name() or "", ctx)
            enum.close(None)
        except Exception:
            pass

    if not ctx.is_cancelled():
        ctx.set_current_item(name=display_name)
        gfile.delete(None)


def delete_worker(
    targets: list[tuple[str, str | None, str, bool]],
    permanent: bool,
    ctx: OperationContext,
) -> None:
    """
    Async worker for Trash (permanent=False) and Permanent Delete (permanent=True).
    `targets` is a list of `(uri, local_path_or_none, display_name, is_dir)`.
    """
    ctx.set_phase_scanning()
    if permanent:
        local_paths = [Path(p) for _, p, _, _ in targets if p]
        virtual_count = sum(1 for _, p, _, _ in targets if not p)
        local_items, local_bytes = _scan_path_totals(local_paths, ctx.is_cancelled)
        if ctx.is_cancelled():
            return
        ctx.set_totals(total_items=max(local_items + virtual_count, 1), total_bytes=local_bytes)
    else:
        ctx.set_totals(total_items=max(len(targets), 1), total_bytes=0)

    for uri, path_str, disp_name, is_dir in targets:
        ctx.wait_if_paused()
        if ctx.is_cancelled():
            break
        ctx.set_current_item(
            name=disp_name,
            src_dir=str(Path(path_str).parent) if path_str else uri,
            dst_dir="",
        )
        try:
            if not permanent:
                if _HAS_GTK:
                    Gio.File.new_for_uri(uri).trash(None)
                else:
                    raise RuntimeError("Gio not available for trash operation")
                ctx.item_done()
            else:
                if path_str:
                    p = Path(path_str)
                    if p.is_dir() and not p.is_symlink():
                        _delete_local_tree(p, ctx)
                    else:
                        try:
                            sz = 0 if p.is_symlink() else p.stat().st_size
                        except OSError:
                            sz = 0
                        p.unlink()
                        ctx.add_bytes(sz)
                        ctx.item_done()
                elif _HAS_GTK:
                    gfile = Gio.File.new_for_uri(uri)
                    _gio_delete_recursive(gfile, disp_name, ctx)
                    ctx.item_done()
        except Exception as exc:
            ctx.record_error(f"{disp_name}: {exc}")
            ctx.item_done()


# ---------------------------------------------------------------------------
# GTK4 Windows 7 Aero Glass Dialogs
# ---------------------------------------------------------------------------

if _HAS_GTK:

    class Aero7ConflictDialog(Aero7DialogWindow):
        """
        Authentic Windows 7 'Copy File / Move File' Three-Card Command-Link Conflict Dialog:
          1. Copy and Replace (with embedded source file icon / folder path / size / modified date)
          2. Don't copy (with embedded destination file icon / folder path / size / modified date)
          3. Copy, but keep both files (with auto-renamed preview)
          + Footer checkbox: 'Do this for the next N conflicts' / 'Do this for all remaining conflicts'
        """

        def __init__(
            self,
            parent: Gtk.Window | None,
            info: ConflictInfo,
            i18n: Any,
            on_decision: Callable[[str, bool], None],
        ) -> None:
            _ensure_progress_css()
            self.i18n = i18n
            is_move = info.op_kind == "move"

            title_key = "conflict.title_move" if is_move else "conflict.title_copy"
            super().__init__(
                parent,
                title=self._t(title_key),
                icon_name="dialog-warning",
                width=486,
                modal=True,
                resizable=False,
                white_client=True,
                close_on_escape=True,
            )
            self._on_decision = on_decision
            self._resolved = False

            body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=9)
            body.add_css_class("aero7-dialog-body")
            body.set_vexpand(True)

            # Win7 heading + instruction subheading
            hdr = Gtk.Label(label=self._t("conflict.heading"), xalign=0.0)
            hdr.add_css_class("aero7-dialog-heading")
            hdr.set_wrap(True)
            hdr.set_max_width_chars(48)
            body.append(hdr)

            sub = Gtk.Label(label=self._t("conflict.heading_click_keep"), xalign=0.0)
            sub.add_css_class("aero7-dialog-sub")
            sub.set_wrap(True)
            sub.set_max_width_chars(50)
            body.append(sub)

            icon_name = info.icon_name or classify_conflict_icon(info.src_name, info.is_dir)
            src_dir_str = str(info.src_path.parent) if info.src_path is not None else ""
            dst_dir_str = str(info.dest_path.parent)

            # Three Win7 large Command-Link cards
            choices_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=7)

            choice_specs: list[tuple[str, str, str, str, tuple[str, str, int, float] | None]] = [
                (
                    "replace",
                    self._t("conflict.replace_title_move" if is_move else "conflict.replace_title_copy"),
                    self._t("conflict.replace_desc_move" if is_move else "conflict.replace_desc_copy"),
                    "go-next-symbolic",
                    (info.src_name, src_dir_str, info.src_size, info.src_mtime),
                ),
                (
                    "skip",
                    self._t("conflict.skip_title_move" if is_move else "conflict.skip_title_copy"),
                    self._t("conflict.skip_desc"),
                    "go-next-symbolic",
                    (info.dest_path.name, dst_dir_str, info.dest_size, info.dest_mtime),
                ),
                (
                    "keep_both",
                    self._t("conflict.keep_title_move" if is_move else "conflict.keep_title_copy"),
                    self._t(
                        "conflict.keep_desc_move" if is_move else "conflict.keep_desc_copy",
                        renamed=info.renamed_preview,
                    ),
                    "go-next-symbolic",
                    None,
                ),
            ]

            first_btn: Gtk.Button | None = None
            for action, title_txt, desc_txt, sym_icon, file_meta in choice_specs:
                btn = Gtk.Button()
                btn.add_css_class("aero7-cmdlink-btn")
                row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)

                arrow = Gtk.Image.new_from_icon_name(sym_icon)
                arrow.set_pixel_size(18)
                arrow.add_css_class("aero7-cmdlink-arrow")
                arrow.set_valign(Gtk.Align.START)
                arrow.set_margin_top(2)
                row.append(arrow)

                col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
                col.set_hexpand(True)

                tl = Gtk.Label(label=title_txt, xalign=0.0)
                tl.add_css_class("aero7-cmdlink-title")
                tl.set_wrap(True)
                col.append(tl)

                dl = Gtk.Label(label=desc_txt, xalign=0.0)
                dl.add_css_class("aero7-cmdlink-desc")
                dl.set_wrap(True)
                dl.set_max_width_chars(48)
                col.append(dl)

                if file_meta is not None:
                    fname, fdir, fsize, fmtime = file_meta
                    tile = self._build_file_preview_tile(icon_name, fname, fdir, fsize, fmtime)
                    col.append(tile)

                row.append(col)
                btn.set_child(row)
                btn.connect("clicked", lambda _b, act=action: self._finish(act))
                choices_box.append(btn)
                if first_btn is None:
                    first_btn = btn

            body.append(choices_box)
            self.client_box.append(body)

            # Footer: 'Do this for the next N conflicts' on left, Cancel on right
            if info.remaining_conflicts > 0:
                chk_label = self._t("conflict.apply_next_n", n=info.remaining_conflicts)
            else:
                chk_label = self._t("conflict.apply_all")
            self._chk_all = Gtk.CheckButton(label=chk_label)

            footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            footer.add_css_class("aero7-dialog-footer")
            footer.set_hexpand(True)
            self._chk_all.set_hexpand(True)
            self._chk_all.set_halign(Gtk.Align.START)
            footer.append(self._chk_all)

            btn_cancel = Gtk.Button(label=self._t("dlg.cancel"))
            btn_cancel.add_css_class("aero7-win7-btn")
            btn_cancel.connect("clicked", lambda _b: self._finish("cancel"))
            footer.append(btn_cancel)
            self.client_box.append(footer)

            self.connect("close-request", self._on_close_req)
            self.present()
            if first_btn is not None:
                first_btn.grab_focus()

        def _t(self, key: str, **kwargs: Any) -> str:
            return _tr(self.i18n, key, **kwargs)

        def _build_file_preview_tile(
            self,
            icon_name: str,
            fname: str,
            folder_path: str,
            size_bytes: int,
            mtime: float,
        ) -> Gtk.Box:
            tile = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=9)
            tile.add_css_class("aero7-conflict-file-tile")

            ico = make_color_icon(icon_name, 32, "aero7-app-icon")
            ico.set_valign(Gtk.Align.CENTER)
            tile.append(ico)

            meta = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
            meta.set_hexpand(True)

            nlbl = Gtk.Label(label=fname, xalign=0.0)
            nlbl.add_css_class("aero7-conflict-fname")
            nlbl.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
            meta.append(nlbl)

            if folder_path:
                plbl = Gtk.Label(label=folder_path, xalign=0.0)
                plbl.add_css_class("aero7-conflict-fpath")
                plbl.set_ellipsize(Pango.EllipsizeMode.START)
                meta.append(plbl)

            info_line = f"{self._t('conflict.size_fmt', size=format_size(size_bytes))}   {self._t('conflict.modified_fmt', mtime=format_mtime(mtime))}"
            mlbl = Gtk.Label(label=info_line, xalign=0.0)
            mlbl.add_css_class("aero7-conflict-fmeta")
            mlbl.set_ellipsize(Pango.EllipsizeMode.END)
            meta.append(mlbl)

            tile.append(meta)
            return tile

        def _finish(self, action: str) -> None:
            if self._resolved:
                return
            self._resolved = True
            apply_all = self._chk_all.get_active()
            self.close()
            self._on_decision(action, apply_all)

        def _on_close_req(self, *_args: Any) -> bool:
            if not self._resolved:
                self._resolved = True
                self._on_decision("cancel", False)
            return False


    class Aero7ProgressDialog(Aero7DialogWindow):
        """
        Authentic Windows 7 Ultimate Async File Operation Frosted-Glass Progress Dialog.
        Inherits Aero7DialogWindow (4-sided 6px glass frame + 30px crystal titlebar).
        """

        _OP_META: dict[str, tuple[str, str, str]] = {
            # op_kind -> (title_key, heading_n_key, icon_name)
            "copy": ("op.copy_title", "op.copying_n", "folder"),
            "move": ("op.move_title", "op.moving_n", "folder"),
            "trash": ("op.trash_title", "op.trashing_n", "user-trash"),
            "delete": ("op.delete_title", "op.deleting_n", "user-trash-full"),
            "compress": ("op.compress_title", "op.compressing_n", "application-x-archive"),
            "extract": ("op.extract_title", "op.extracting_n", "application-x-archive"),
        }

        def __init__(
            self,
            parent: Gtk.Window | None,
            op_kind: str,
            i18n: Any,
            worker_fn: Callable[[OperationContext], Any],
            *,
            src_label: str = "",
            dst_label: str = "",
            on_complete: Callable[[OperationResult], None] | None = None,
        ) -> None:
            _ensure_progress_css()
            self.i18n = i18n
            self.t = lambda key, **kw: _tr(self.i18n, key, **kw)
            self.op_kind = op_kind
            self._worker_fn = worker_fn
            self._on_complete = on_complete

            title_key, self._heading_n_key, op_icon = self._OP_META.get(
                op_kind, ("op.copy_title", "op.copying_n", "folder")
            )
            self._base_title = self.t(title_key)

            super().__init__(
                parent,
                title=self._base_title,
                icon_name=op_icon,
                width=462,
                height=-1,
                modal=False,
                resizable=False,
                white_client=True,
                close_on_escape=False,
            )

            self._parent_win = parent
            self._destroyed = False
            self._finished = False
            self._poll_id = 0
            self._auto_close_id = 0
            self._active_conflict_dlg: Aero7ConflictDialog | None = None
            self._speed_history: list[float] = [0.0] * 48
            self._last_visual_state: str = "scanning"
            self._taskbar_error_flashed: bool = False
            self._taskbar_state: str = "none"

            self.ctx = OperationContext(
                op_kind=op_kind,
                t_func=self.t,
                conflict_resolver=self._resolve_conflict_from_worker,
                src_label=src_label,
                dst_label=dst_label,
            )

            self._build_ui(op_icon)
            self.connect("close-request", self._on_close_request)
            self.connect("destroy", self._on_destroy)

        def _build_ui(self, op_icon: str) -> None:
            t = self.t

            # 1. Classic Windows 7 40px Aqua-Green Luminous Fade-Glow Header Band
            self.banner_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            self.banner_box.add_css_class("aero7-op-banner")

            banner_ico = make_color_icon(op_icon, 24, "aero7-app-icon")
            banner_ico.set_valign(Gtk.Align.CENTER)
            self.banner_box.append(banner_ico)

            banner_text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            banner_text.set_hexpand(True)
            banner_text.set_valign(Gtk.Align.CENTER)

            self.lbl_banner_title = Gtk.Label(label=t("op.scanning"), xalign=0.0)
            self.lbl_banner_title.add_css_class("aero7-op-banner-title")
            self.lbl_banner_title.set_ellipsize(Pango.EllipsizeMode.END)
            banner_text.append(self.lbl_banner_title)

            self.lbl_banner_route = Gtk.Label(label="", xalign=0.0)
            self.lbl_banner_route.add_css_class("aero7-op-banner-sub")
            self.lbl_banner_route.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
            banner_text.append(self.lbl_banner_route)

            self.banner_box.append(banner_text)
            self.client_box.append(self.banner_box)

            # 2. Solid White Progress Body
            body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            body.add_css_class("aero7-op-body")
            body.set_vexpand(True)

            # Current item line
            cur_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            lbl_nk = Gtk.Label(label=t("op.lbl_name"), xalign=0.0)
            lbl_nk.add_css_class("aero7-details-key")
            cur_row.append(lbl_nk)

            self.lbl_current_item = Gtk.Label(label=t("op.scanning"), xalign=0.0)
            self.lbl_current_item.add_css_class("aero7-op-current-item")
            self.lbl_current_item.set_hexpand(True)
            self.lbl_current_item.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
            cur_row.append(self.lbl_current_item)
            body.append(cur_row)

            # Iconic Windows 7 Animated Green Shimmer ProgressBar
            self.progress_bar = Gtk.ProgressBar()
            self.progress_bar.add_css_class("aero7-op-progress")
            self.progress_bar.set_pulse_step(0.08)
            self.progress_bar.set_fraction(0.0)
            body.append(self.progress_bar)

            # Compact Telemetry Row (ETA + Transferred + Speed)
            telem_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            self.lbl_eta_summary = Gtk.Label(label=f"{t('op.lbl_eta')} {t('op.calculating')}", xalign=0.0)
            self.lbl_eta_summary.add_css_class("aero7-op-telem")
            self.lbl_eta_summary.set_hexpand(True)
            self.lbl_eta_summary.set_ellipsize(Pango.EllipsizeMode.END)
            telem_row.append(self.lbl_eta_summary)

            self.lbl_rate_summary = Gtk.Label(label="", xalign=1.0)
            self.lbl_rate_summary.add_css_class("aero7-op-telem-bold")
            telem_row.append(self.lbl_rate_summary)
            body.append(telem_row)

            # 3. Collapsible "More details" Panel (Gtk.Revealer)
            self.details_revealer = Gtk.Revealer()
            self.details_revealer.set_transition_type(Gtk.RevealerTransitionType.SLIDE_DOWN)
            self.details_revealer.set_transition_duration(140)
            self.details_revealer.set_reveal_child(False)

            det_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            det_box.add_css_class("aero7-op-details-box")

            det_box.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))

            # Real-time Cairo Transfer Rate Curve (for byte-based ops)
            self.speed_canvas = Gtk.DrawingArea()
            self.speed_canvas.add_css_class("aero7-op-speed-graph")
            self.speed_canvas.set_content_height(54)
            self.speed_canvas.set_hexpand(True)
            self.speed_canvas.set_draw_func(self._draw_speed_graph)
            if self.op_kind not in ("trash",):
                det_box.append(self.speed_canvas)

            grid = Gtk.Grid(column_spacing=12, row_spacing=4)
            self._det_vals: dict[str, Gtk.Label] = {}
            det_rows = [
                ("from", t("op.lbl_from")),
                ("to", t("op.lbl_to")),
                ("transferred", t("op.lbl_transferred")),
                ("items_left", t("op.lbl_items_left")),
                ("speed", t("op.lbl_speed")),
                ("eta", t("op.lbl_eta")),
            ]
            for r_idx, (key, lbl_text) in enumerate(det_rows):
                kl = Gtk.Label(label=lbl_text, xalign=0.0)
                kl.add_css_class("aero7-details-key")
                vl = Gtk.Label(label="—", xalign=0.0)
                vl.add_css_class("aero7-details-val")
                vl.set_hexpand(True)
                vl.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
                grid.attach(kl, 0, r_idx, 1, 1)
                grid.attach(vl, 1, r_idx, 1, 1)
                self._det_vals[key] = vl
            det_box.append(grid)

            self.details_revealer.set_child(det_box)
            body.append(self.details_revealer)

            # Error report container (hidden unless errors occur)
            self.error_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            self.error_box.add_css_class("aero7-op-error-box")
            self.error_box.set_visible(False)
            self.lbl_error_summary = Gtk.Label(label="", xalign=0.0)
            self.lbl_error_summary.add_css_class("aero7-op-error-title")
            self.error_box.append(self.lbl_error_summary)

            err_scroll = Gtk.ScrolledWindow()
            err_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
            err_scroll.set_max_content_height(100)
            err_scroll.set_propagate_natural_height(True)
            self.lbl_error_list = Gtk.Label(label="", xalign=0.0)
            self.lbl_error_list.add_css_class("aero7-details-key")
            self.lbl_error_list.set_wrap(True)
            self.lbl_error_list.set_selectable(True)
            err_scroll.set_child(self.lbl_error_list)
            self.error_box.append(err_scroll)
            body.append(self.error_box)

            self.client_box.append(body)

            # 4. Classic Windows 7 Footer Strip (More details toggle + Pause + Cancel)
            footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            footer.add_css_class("aero7-dialog-footer")
            footer.set_hexpand(True)

            self.btn_details = Gtk.Button()
            self.btn_details.add_css_class("aero7-details-toggle-btn")
            det_btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
            self.lbl_det_chev = Gtk.Label(label="▾")
            self.lbl_det_chev.add_css_class("aero7-details-chev")
            det_btn_row.append(self.lbl_det_chev)
            self.lbl_det_txt = Gtk.Label(label=t("op.more_details"))
            det_btn_row.append(self.lbl_det_txt)
            self.btn_details.set_child(det_btn_row)
            self.btn_details.connect("clicked", self._on_toggle_details)
            footer.append(self.btn_details)

            spacer = Gtk.Box()
            spacer.set_hexpand(True)
            footer.append(spacer)

            self.btn_pause = Gtk.Button(label=t("op.pause"))
            self.btn_pause.add_css_class("aero7-win7-btn")
            self.btn_pause.connect("clicked", self._on_toggle_pause)
            footer.append(self.btn_pause)

            self.btn_cancel = Gtk.Button(label=t("dlg.cancel"))
            self.btn_cancel.add_css_class("aero7-win7-btn")
            self.btn_cancel.connect("clicked", self._on_cancel_clicked)
            footer.append(self.btn_cancel)

            self.client_box.append(footer)

        def start(self) -> None:
            """Present the dialog, start the polling timer, and launch the background thread."""
            self.present()
            self._poll_id = GLib.timeout_add(90, self._poll_progress)

            def _runner() -> None:
                try:
                    self._worker_fn(self.ctx)
                except Exception as exc:
                    self.ctx.record_error(str(exc))
                result = self.ctx.mark_finished()
                GLib.idle_add(self._on_worker_finished, result)

            th = threading.Thread(target=_runner, name=f"aero7-op-{self.op_kind}", daemon=True)
            th.start()

        def _push_taskbar_progress(self, state: str, fraction: float) -> None:
            """Forward progress state to ITaskbarList3 / aero_dwm_v1 / Unity.LauncherEntry contract."""
            self._taskbar_state = str(state)
            fn = getattr(self, "set_taskbar_progress", None)
            if callable(fn):
                try:
                    fn(str(state), max(0.0, min(1.0, float(fraction))))
                except Exception:
                    pass

        def _push_taskbar_flash(self, count: int = 3, continuous: bool = True) -> None:
            """Pulse Superbar button on conflict prompt or I/O error."""
            fn = getattr(self, "flash_taskbar_window", None)
            if callable(fn):
                try:
                    fn(int(count), continuous=bool(continuous))
                except Exception:
                    pass

        def _resolve_conflict_from_worker(self, info: ConflictInfo) -> tuple[str, bool]:
            """Bridge conflict resolution safely from worker thread to GTK main thread."""
            done_ev = threading.Event()
            holder: dict[str, Any] = {"action": "cancel", "apply_all": False}

            def _present_prompt() -> bool:
                if self._destroyed or self.ctx.is_cancelled() or self._finished:
                    done_ev.set()
                    return False

                def _on_dec(action: str, apply_all: bool) -> None:
                    self._active_conflict_dlg = None
                    holder["action"] = action
                    holder["apply_all"] = apply_all
                    done_ev.set()

                self._active_conflict_dlg = Aero7ConflictDialog(self, info, self.i18n, _on_dec)
                try:
                    snap, _hist = self.ctx.snapshot()
                    frac = float(snap.fraction)
                except Exception:
                    frac = 0.0
                self._push_taskbar_progress("paused", frac)
                self._push_taskbar_flash(3, continuous=True)
                return False

            GLib.idle_add(_present_prompt)
            while not done_ev.is_set():
                if self.ctx.is_cancelled():
                    return ("cancel", False)
                done_ev.wait(0.08)
            return str(holder["action"]), bool(holder["apply_all"])

        def _on_toggle_details(self, *_args: Any) -> None:
            expanded = not self.details_revealer.get_reveal_child()
            self.details_revealer.set_reveal_child(expanded)
            self.lbl_det_chev.set_text("▴" if expanded else "▾")
            self.lbl_det_txt.set_text(self.t("op.fewer_details") if expanded else self.t("op.more_details"))
            if not expanded:
                self.set_default_size(462, -1)

        def _on_toggle_pause(self, *_args: Any) -> None:
            if self._finished:
                return
            if self.ctx.is_paused():
                self.ctx.resume()
                self.btn_pause.set_label(self.t("op.pause"))
                self.progress_bar.remove_css_class("paused")
                self.banner_box.remove_css_class("paused")
            else:
                self.ctx.pause()
                self.btn_pause.set_label(self.t("op.resume"))
                self.progress_bar.add_css_class("paused")
                self.banner_box.add_css_class("paused")
            self._poll_progress()

        def _on_cancel_clicked(self, *_args: Any) -> None:
            if self._finished:
                self._push_taskbar_progress("none", 0.0)
                self.close()
                return
            self.ctx.cancel()
            self._push_taskbar_progress("none", 0.0)
            self.btn_pause.set_sensitive(False)
            self.btn_cancel.set_sensitive(False)
            self.lbl_current_item.set_text(self.t("op.cancelling"))
            if self._active_conflict_dlg is not None:
                try:
                    self._active_conflict_dlg.close()
                except Exception:
                    pass

        def _on_close_request(self, *_args: Any) -> bool:
            self._push_taskbar_progress("none", 0.0)
            if not self._finished:
                self.ctx.cancel()
                if self._active_conflict_dlg is not None:
                    try:
                        self._active_conflict_dlg.close()
                    except Exception:
                        pass
            return False

        def _on_destroy(self, *_args: Any) -> None:
            self._destroyed = True
            self._push_taskbar_progress("none", 0.0)
            if not self._finished:
                self.ctx.cancel()
            if self._poll_id:
                try:
                    GLib.source_remove(self._poll_id)
                except Exception:
                    pass
                self._poll_id = 0
            if self._auto_close_id:
                try:
                    GLib.source_remove(self._auto_close_id)
                except Exception:
                    pass
                self._auto_close_id = 0

        def _poll_progress(self) -> bool:
            if self._destroyed or self._finished:
                self._poll_id = 0
                return False

            snap, hist = self.ctx.snapshot()
            self._speed_history = hist
            t = self.t

            # Sync 3D progress bar & 40px header visual state (running green / paused amber / error red)
            vstate = progress_bar_state(snap)
            self._last_visual_state = vstate
            has_conflict = self._active_conflict_dlg is not None
            tb_state, tb_frac = compute_taskbar_progress_state(
                snap,
                has_active_conflict=has_conflict,
            )
            self._push_taskbar_progress(tb_state, tb_frac)
            if tb_state == "error" and not self._taskbar_error_flashed:
                self._taskbar_error_flashed = True
                self._push_taskbar_flash(3, continuous=True)

            if vstate == "error":
                self.progress_bar.remove_css_class("paused")
                self.progress_bar.add_css_class("error")
                self.banner_box.remove_css_class("paused")
                self.banner_box.add_css_class("error")
            elif vstate == "paused" or has_conflict:
                self.progress_bar.remove_css_class("error")
                self.progress_bar.add_css_class("paused")
                self.banner_box.remove_css_class("error")
                self.banner_box.add_css_class("paused")
            else:
                self.progress_bar.remove_css_class("paused")
                self.progress_bar.remove_css_class("error")
                self.banner_box.remove_css_class("paused")
                self.banner_box.remove_css_class("error")

            if snap.phase == "scanning":
                self.progress_bar.pulse()
                self.lbl_banner_title.set_text(t("op.scanning"))
                self.lbl_current_item.set_text(t("op.scanning"))
                return True

            pct = int(round(snap.fraction * 100.0))
            self.set_dialog_title(t("op.title_pct", pct=pct, op=self._base_title))
            self.progress_bar.set_fraction(snap.fraction)

            # Banner summary
            if self.op_kind in ("trash", "delete"):
                self.lbl_banner_title.set_text(t(self._heading_n_key, n=snap.total_items))
            else:
                self.lbl_banner_title.set_text(
                    t(self._heading_n_key, n=snap.total_items, size=format_size(snap.total_bytes))
                )

            if snap.src_label and snap.dst_label:
                self.lbl_banner_route.set_text(t("op.from_to", src=snap.src_label, dst=snap.dst_label))
                self.lbl_banner_route.set_visible(True)
            elif snap.dst_label:
                self.lbl_banner_route.set_text(t("op.in_location", dst=snap.dst_label))
                self.lbl_banner_route.set_visible(True)
            else:
                self.lbl_banner_route.set_visible(False)

            if snap.phase == "cancelling":
                self.lbl_current_item.set_text(t("op.cancelling"))
            elif snap.current_name:
                self.lbl_current_item.set_text(snap.current_name)

            # Telemetry lines
            if snap.phase == "paused":
                self.lbl_eta_summary.set_text(t("op.paused"))
                rate_str = t("op.paused")
                eta_str = t("op.paused")
            else:
                eta_str = format_eta(snap.eta_seconds, t)
                self.lbl_eta_summary.set_text(f"{t('op.lbl_eta')} {eta_str}")
                rate_str = format_rate(snap.speed_bps) if snap.total_bytes > 0 else ""

            if snap.total_bytes > 0:
                xfer_str = f"{format_size(snap.done_bytes)} / {format_size(snap.total_bytes)}"
                self.lbl_rate_summary.set_text(f"{xfer_str}  •  {rate_str}" if rate_str else xfer_str)
            else:
                xfer_str = f"{snap.done_items} / {snap.total_items}"
                self.lbl_rate_summary.set_text(xfer_str)

            # Update collapsible details labels & speed curve only when visible
            if self.details_revealer.get_reveal_child():
                rem_items = max(0, snap.total_items - snap.done_items)
                rem_bytes = max(0, snap.total_bytes - snap.done_bytes)
                self._det_vals["from"].set_text(snap.current_src_dir or snap.src_label or "—")
                self._det_vals["to"].set_text(snap.current_dst_dir or snap.dst_label or "—")
                self._det_vals["transferred"].set_text(xfer_str)
                self._det_vals["items_left"].set_text(
                    t("op.items_left_val", n=rem_items, size=format_size(rem_bytes))
                    if snap.total_bytes > 0
                    else str(rem_items)
                )
                self._det_vals["speed"].set_text(rate_str or "—")
                self._det_vals["eta"].set_text(eta_str)
                if self.speed_canvas.get_visible():
                    self.speed_canvas.queue_draw()

            return True

        def _draw_speed_graph(self, _area: Gtk.DrawingArea, cr: Any, w: int, h: int) -> None:
            if w <= 4 or h <= 4:
                return
            # Crisp white plot box with Win7 subtle light-blue grid
            cr.set_source_rgb(0.985, 0.992, 1.0)
            cr.rectangle(0, 0, w, h)
            cr.fill()

            cr.set_source_rgba(0.76, 0.84, 0.92, 0.55)
            cr.set_line_width(1.0)
            for frac in (0.25, 0.5, 0.75):
                y = round(h * frac) + 0.5
                cr.move_to(0, y)
                cr.line_to(w, y)
                cr.stroke()

            samples = self._speed_history
            peak = max(samples) if samples else 0.0
            scale_max = max(peak * 1.18, 1024.0)
            n = len(samples)

            if n >= 2:
                step_x = w / float(n - 1)
                pts = [(i * step_x, h - 3.0 - (val / scale_max) * (h - 8.0)) for i, val in enumerate(samples)]

                # Translucent Aero green area fill
                cr.move_to(0, h)
                for px, py in pts:
                    cr.line_to(px, py)
                cr.line_to(w, h)
                cr.close_path()
                if self._last_visual_state == "error":
                    cr.set_source_rgba(0.84, 0.20, 0.16, 0.26)
                elif self.ctx.is_paused():
                    cr.set_source_rgba(0.86, 0.68, 0.14, 0.28)
                else:
                    cr.set_source_rgba(0.14, 0.74, 0.28, 0.24)
                cr.fill()

                # Crisp top stroke
                cr.move_to(pts[0][0], pts[0][1])
                for px, py in pts[1:]:
                    cr.line_to(px, py)
                if self._last_visual_state == "error":
                    cr.set_source_rgb(0.76, 0.14, 0.10)
                elif self.ctx.is_paused():
                    cr.set_source_rgb(0.76, 0.56, 0.08)
                else:
                    cr.set_source_rgb(0.05, 0.62, 0.18)
                cr.set_line_width(1.6)
                cr.stroke()

            # Peak label in top-right corner
            if peak > 0:
                cr.set_source_rgba(0.24, 0.36, 0.48, 0.85)
                cr.select_font_face("Sans", 0, 0)
                cr.set_font_size(9.5)
                txt = format_rate(peak)
                ext = cr.text_extents(txt)
                cr.move_to(max(4.0, w - ext.width - 6.0), 12.0)
                cr.show_text(txt)

            # Hairline border
            cr.set_source_rgb(0.74, 0.80, 0.86)
            cr.set_line_width(1.0)
            cr.rectangle(0.5, 0.5, w - 1.0, h - 1.0)
            cr.stroke()

        def _on_worker_finished(self, result: OperationResult) -> bool:
            self._finished = True
            if self._poll_id:
                try:
                    GLib.source_remove(self._poll_id)
                except Exception:
                    pass
                self._poll_id = 0

            if self._on_complete is not None and not getattr(self._parent_win, "_destroyed", False):
                try:
                    self._on_complete(result)
                except Exception:
                    pass

            if self._destroyed:
                return False

            if result.errors and not result.cancelled:
                self._push_taskbar_progress("error", 1.0)
                if not self._taskbar_error_flashed:
                    self._taskbar_error_flashed = True
                    self._push_taskbar_flash(3, continuous=True)
                self.progress_bar.set_fraction(1.0)
                self.progress_bar.remove_css_class("paused")
                self.progress_bar.add_css_class("error")
                self.banner_box.remove_css_class("paused")
                self.banner_box.add_css_class("error")
                self.lbl_banner_title.set_text(self.t("op.completed_errors", n=len(result.errors)))
                self.lbl_error_summary.set_text(self.t("op.completed_errors", n=len(result.errors)))
                self.lbl_error_list.set_text("\n".join(result.errors[:30]))
                self.error_box.set_visible(True)
                self.btn_pause.set_visible(False)
                self.btn_cancel.set_sensitive(True)
                self.btn_cancel.set_label(self.t("cmd.close"))
                self.btn_cancel.add_css_class("primary")
                self.btn_cancel.grab_focus()
                return False

            if result.cancelled:
                self._push_taskbar_progress("none", 0.0)
                self.close()
                return False

            # Smoothly flash 100% completion then auto-close
            self._push_taskbar_progress("none", 0.0)
            self.progress_bar.set_fraction(1.0)
            self.set_dialog_title(self.t("op.title_pct", pct=100, op=self._base_title))
            self._auto_close_id = GLib.timeout_add(160, self._auto_close)
            return False

        def _auto_close(self) -> bool:
            self._auto_close_id = 0
            self._push_taskbar_progress("none", 0.0)
            if self._destroyed:
                return False
            try:
                self.close()
            except Exception:
                pass
            return False
