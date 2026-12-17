#!/usr/bin/env python3
"""
Aero7 Glass - Authentic Windows 7 Native GTK4 Common Item File Dialog (IFileDialog)

Provides a shared Windows 7 Open / Save / Select Folder dialog built on Aero7DialogWindow,
Win7NavBar, Win32ComboBox, and Aero7TaskDialog with zero inline Python CSS and full
5-language (en, zh-CN, zh-TW, ja, ko) GSettings-synced localization:
  - Top Win7NavBar (Back / Forward / Recent history) + editable breadcrumb/path bar + live filter box
  - Compact Win7 command bar (New folder / Hidden files toggle)
  - Left Favorites/Places & Computer/Drives navigation pane
  - Right sortable Win7 file list (Icon + Name, Date modified, Type, Size)
  - Bottom Win7 form rows: File name entry, Save as type / Filter Win32ComboBox, optional
    extra_combo (e.g. Notepad Encoding: UTF-8 / UTF-8 BOM / UTF-16 LE / ANSI), Open/Save/Select Folder
    & Cancel buttons
  - Convenience functions: `open_file_dialog()`, `save_file_dialog()`, `select_folder_dialog()`
  - Pure headless-testable helpers: `parse_file_filters()`, `filter_matches_filename()`,
    `extract_default_extension()`, `resolve_save_path()`
"""

from __future__ import annotations

import datetime
import fnmatch
import os
import sys
from pathlib import Path
from typing import Any, Callable, Sequence

_HAS_GTK = False


def _import_sibling(module_name: str) -> Any:
    """Resolve a sibling module in src/apps/common whether imported as common.* or flat."""
    pkg = __package__
    if pkg and f"{pkg}.{module_name}" in sys.modules:
        return sys.modules[f"{pkg}.{module_name}"]
    if f"common.{module_name}" in sys.modules:
        return sys.modules[f"common.{module_name}"]
    if module_name in sys.modules:
        return sys.modules[module_name]
    if pkg and pkg in sys.modules:
        return __import__(f"{pkg}.{module_name}", fromlist=[module_name])
    try:
        return __import__(f"common.{module_name}", fromlist=[module_name])
    except ImportError:
        common_dir = str(Path(__file__).resolve().parent)
        if common_dir not in sys.path:
            sys.path.insert(0, common_dir)
        return __import__(module_name)


try:
    import gi

    gi.require_version("Gtk", "4.0")
    gi.require_version("Gdk", "4.0")
    gi.require_version("Gio", "2.0")

    from gi.repository import Gdk, Gio, GLib, Gtk, Pango  # noqa: E402

    _a7w = _import_sibling("aero7_window")
    Aero7DialogWindow = _a7w.Aero7DialogWindow
    BaseI18n = _a7w.BaseI18n
    Win32MenuPopover = _a7w.Win32MenuPopover
    load_aero7_gsettings = _a7w.load_aero7_gsettings
    make_color_icon = _a7w.make_color_icon
    normalize_lang = _a7w.normalize_lang
    show_aero7_prompt_dialog = _a7w.show_aero7_prompt_dialog

    _a7c = _import_sibling("aero7_controls")
    Win32ComboBox = _a7c.Win32ComboBox

    _a7d = _import_sibling("aero7_dialogs")
    Aero7TaskDialog = _a7d.Aero7TaskDialog

    try:
        _a7n = _import_sibling("aero7_nav_bar")
        Win7NavBar = _a7n.Win7NavBar
    except Exception:
        Win7NavBar = None

    _HAS_GTK = True
except Exception:
    _HAS_GTK = False
    Gdk = None  # type: ignore[assignment]
    Gio = None  # type: ignore[assignment]
    GLib = None  # type: ignore[assignment]
    Gtk = None  # type: ignore[assignment]
    Pango = None  # type: ignore[assignment]
    Aero7DialogWindow = object  # type: ignore[assignment,misc]
    Win32MenuPopover = None  # type: ignore[assignment]
    Win32ComboBox = None  # type: ignore[assignment]
    Aero7TaskDialog = None  # type: ignore[assignment]
    Win7NavBar = None  # type: ignore[assignment]

    def normalize_lang(code: str | None) -> str:
        low = (code or "en").lower().replace("_", "-")
        if low.startswith(("zh-tw", "zh-hk", "zh-hant")):
            return "zh-TW"
        if low.startswith("zh"):
            return "zh-CN"
        if low.startswith("ja"):
            return "ja"
        if low.startswith("ko"):
            return "ko"
        return "en"

    def load_aero7_gsettings() -> Any:
        return None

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


# ---------------------------------------------------------------------------
# 5-Language Localization (en, zh-CN, zh-TW, ja, ko — 100% Key Parity)
# ---------------------------------------------------------------------------

FILE_DIALOG_STRINGS: dict[str, dict[str, str]] = {
    "en": {
        "fd.title.open": "Open",
        "fd.title.save": "Save As",
        "fd.title.folder": "Select Folder",
        "fd.nav.back": "Back",
        "fd.nav.forward": "Forward",
        "fd.nav.recent": "Recent pages",
        "fd.nav.up": "Up one level",
        "fd.nav.refresh": "Refresh (F5)",
        "fd.search.placeholder": "Search {folder}",
        "fd.cmd.new_folder": "New folder",
        "fd.cmd.show_hidden": "Show hidden items",
        "fd.places.favorites": "Favorites",
        "fd.places.computer": "Computer",
        "fd.place.desktop": "Desktop",
        "fd.place.downloads": "Downloads",
        "fd.place.documents": "Documents",
        "fd.place.pictures": "Pictures",
        "fd.place.music": "Music",
        "fd.place.home": "Home",
        "fd.place.filesystem": "File System (/)",
        "fd.col.name": "Name",
        "fd.col.date": "Date modified",
        "fd.col.type": "Type",
        "fd.col.size": "Size",
        "fd.type.folder": "File folder",
        "fd.type.file": "File",
        "fd.type.ext": "{ext} File",
        "fd.empty": "This folder is empty.",
        "fd.no_matches": "No items match your search.",
        "fd.label.filename": "File name:",
        "fd.label.folder": "Folder:",
        "fd.label.filetype": "Save as type:",
        "fd.label.openfilter": "Files of type:",
        "fd.filter.all": "All Files (*.*)",
        "fd.btn.open": "Open",
        "fd.btn.save": "Save",
        "fd.btn.select_folder": "Select Folder",
        "fd.btn.cancel": "Cancel",
        "fd.btn.yes": "Yes",
        "fd.btn.no": "No",
        "fd.btn.ok": "OK",
        "fd.newfolder.title": "New Folder",
        "fd.newfolder.prompt": "Enter a name for the new folder:",
        "fd.newfolder.default": "New folder",
        "fd.newfolder.error": "Could not create folder \"{name}\":\n{error}",
        "fd.overwrite.title": "Confirm Save As",
        "fd.overwrite.heading": "{name} already exists.",
        "fd.overwrite.msg": "Do you want to replace it?",
        "fd.notfound.title": "File Not Found",
        "fd.notfound.heading": "{name}",
        "fd.notfound.msg": "File not found.\nCheck the file name and try again.",
        "fd.error.title": "Location Not Available",
        "fd.error.read": "Cannot open \"{path}\":\n{error}",
    },
    "zh-CN": {
        "fd.title.open": "打开",
        "fd.title.save": "另存为",
        "fd.title.folder": "选择文件夹",
        "fd.nav.back": "后退",
        "fd.nav.forward": "前进",
        "fd.nav.recent": "最近的页面",
        "fd.nav.up": "向上一级",
        "fd.nav.refresh": "刷新 (F5)",
        "fd.search.placeholder": "搜索 {folder}",
        "fd.cmd.new_folder": "新建文件夹",
        "fd.cmd.show_hidden": "显示隐藏项目",
        "fd.places.favorites": "收藏夹",
        "fd.places.computer": "计算机",
        "fd.place.desktop": "桌面",
        "fd.place.downloads": "下载",
        "fd.place.documents": "文档",
        "fd.place.pictures": "图片",
        "fd.place.music": "音乐",
        "fd.place.home": "主目录",
        "fd.place.filesystem": "文件系统 (/)",
        "fd.col.name": "名称",
        "fd.col.date": "修改日期",
        "fd.col.type": "类型",
        "fd.col.size": "大小",
        "fd.type.folder": "文件夹",
        "fd.type.file": "文件",
        "fd.type.ext": "{ext} 文件",
        "fd.empty": "此文件夹为空。",
        "fd.no_matches": "没有与搜索条件匹配的项。",
        "fd.label.filename": "文件名(N):",
        "fd.label.folder": "文件夹(F):",
        "fd.label.filetype": "保存类型(T):",
        "fd.label.openfilter": "文件类型(T):",
        "fd.filter.all": "所有文件 (*.*)",
        "fd.btn.open": "打开(O)",
        "fd.btn.save": "保存(S)",
        "fd.btn.select_folder": "选择文件夹",
        "fd.btn.cancel": "取消",
        "fd.btn.yes": "是(Y)",
        "fd.btn.no": "否(N)",
        "fd.btn.ok": "确定",
        "fd.newfolder.title": "新建文件夹",
        "fd.newfolder.prompt": "请输入新文件夹的名称：",
        "fd.newfolder.default": "新建文件夹",
        "fd.newfolder.error": "无法创建文件夹“{name}”：\n{error}",
        "fd.overwrite.title": "确认另存为",
        "fd.overwrite.heading": "{name} 已存在。",
        "fd.overwrite.msg": "要替换它吗？",
        "fd.notfound.title": "找不到文件",
        "fd.notfound.heading": "{name}",
        "fd.notfound.msg": "找不到文件。\n请检查文件名，然后重试。",
        "fd.error.title": "位置不可用",
        "fd.error.read": "无法打开“{path}”：\n{error}",
    },
    "zh-TW": {
        "fd.title.open": "開啟舊檔",
        "fd.title.save": "另存新檔",
        "fd.title.folder": "選取資料夾",
        "fd.nav.back": "上一頁",
        "fd.nav.forward": "下一頁",
        "fd.nav.recent": "最近的頁面",
        "fd.nav.up": "上一層",
        "fd.nav.refresh": "重新整理 (F5)",
        "fd.search.placeholder": "搜尋 {folder}",
        "fd.cmd.new_folder": "新增資料夾",
        "fd.cmd.show_hidden": "顯示隱藏項目",
        "fd.places.favorites": "我的最愛",
        "fd.places.computer": "電腦",
        "fd.place.desktop": "桌面",
        "fd.place.downloads": "下載",
        "fd.place.documents": "文件",
        "fd.place.pictures": "圖片",
        "fd.place.music": "音樂",
        "fd.place.home": "家目錄",
        "fd.place.filesystem": "檔案系統 (/)",
        "fd.col.name": "名稱",
        "fd.col.date": "修改日期",
        "fd.col.type": "類型",
        "fd.col.size": "大小",
        "fd.type.folder": "檔案資料夾",
        "fd.type.file": "檔案",
        "fd.type.ext": "{ext} 檔案",
        "fd.empty": "這個資料夾是空的。",
        "fd.no_matches": "沒有符合搜尋條件的項目。",
        "fd.label.filename": "檔案名稱(N):",
        "fd.label.folder": "資料夾(F):",
        "fd.label.filetype": "存檔類型(T):",
        "fd.label.openfilter": "檔案類型(T):",
        "fd.filter.all": "所有檔案 (*.*)",
        "fd.btn.open": "開啟(O)",
        "fd.btn.save": "儲存(S)",
        "fd.btn.select_folder": "選取資料夾",
        "fd.btn.cancel": "取消",
        "fd.btn.yes": "是(Y)",
        "fd.btn.no": "否(N)",
        "fd.btn.ok": "確定",
        "fd.newfolder.title": "新增資料夾",
        "fd.newfolder.prompt": "請輸入新資料夾的名稱：",
        "fd.newfolder.default": "新資料夾",
        "fd.newfolder.error": "無法建立資料夾「{name}」：\n{error}",
        "fd.overwrite.title": "確認另存新檔",
        "fd.overwrite.heading": "{name} 已經存在。",
        "fd.overwrite.msg": "您要取代它嗎？",
        "fd.notfound.title": "找不到檔案",
        "fd.notfound.heading": "{name}",
        "fd.notfound.msg": "找不到檔案。\n請檢查檔案名稱後再試一次。",
        "fd.error.title": "位置無法使用",
        "fd.error.read": "無法開啟「{path}」：\n{error}",
    },
    "ja": {
        "fd.title.open": "開く",
        "fd.title.save": "名前を付けて保存",
        "fd.title.folder": "フォルダーの選択",
        "fd.nav.back": "戻る",
        "fd.nav.forward": "進む",
        "fd.nav.recent": "最近のページ",
        "fd.nav.up": "1 つ上のフォルダーへ",
        "fd.nav.refresh": "最新の情報に更新 (F5)",
        "fd.search.placeholder": "{folder} の検索",
        "fd.cmd.new_folder": "新しいフォルダー",
        "fd.cmd.show_hidden": "隠しファイルを表示",
        "fd.places.favorites": "お気に入り",
        "fd.places.computer": "コンピューター",
        "fd.place.desktop": "デスクトップ",
        "fd.place.downloads": "ダウンロード",
        "fd.place.documents": "ドキュメント",
        "fd.place.pictures": "ピクチャ",
        "fd.place.music": "ミュージック",
        "fd.place.home": "ホーム",
        "fd.place.filesystem": "ファイル システム (/)",
        "fd.col.name": "名前",
        "fd.col.date": "更新日時",
        "fd.col.type": "種類",
        "fd.col.size": "サイズ",
        "fd.type.folder": "ファイル フォルダー",
        "fd.type.file": "ファイル",
        "fd.type.ext": "{ext} ファイル",
        "fd.empty": "このフォルダーは空です。",
        "fd.no_matches": "検索条件に一致する項目はありません。",
        "fd.label.filename": "ファイル名(N):",
        "fd.label.folder": "フォルダー(F):",
        "fd.label.filetype": "ファイルの種類(T):",
        "fd.label.openfilter": "ファイルの種類(T):",
        "fd.filter.all": "すべてのファイル (*.*)",
        "fd.btn.open": "開く(O)",
        "fd.btn.save": "保存(S)",
        "fd.btn.select_folder": "フォルダーの選択",
        "fd.btn.cancel": "キャンセル",
        "fd.btn.yes": "はい(Y)",
        "fd.btn.no": "いいえ(N)",
        "fd.btn.ok": "OK",
        "fd.newfolder.title": "新しいフォルダー",
        "fd.newfolder.prompt": "新しいフォルダーの名前を入力してください:",
        "fd.newfolder.default": "新しいフォルダー",
        "fd.newfolder.error": "フォルダー \"{name}\" を作成できませんでした:\n{error}",
        "fd.overwrite.title": "名前を付けて保存の確認",
        "fd.overwrite.heading": "{name} は既に存在します。",
        "fd.overwrite.msg": "上書きしますか?",
        "fd.notfound.title": "ファイルが見つかりません",
        "fd.notfound.heading": "{name}",
        "fd.notfound.msg": "ファイルが見つかりません。\nファイル名を確認して再実行してください。",
        "fd.error.title": "場所が利用できません",
        "fd.error.read": "\"{path}\" を開けませんでした:\n{error}",
    },
    "ko": {
        "fd.title.open": "열기",
        "fd.title.save": "다른 이름으로 저장",
        "fd.title.folder": "폴더 선택",
        "fd.nav.back": "뒤로",
        "fd.nav.forward": "앞으로",
        "fd.nav.recent": "최근 페이지",
        "fd.nav.up": "상위 폴더로",
        "fd.nav.refresh": "새로 고침 (F5)",
        "fd.search.placeholder": "{folder} 검색",
        "fd.cmd.new_folder": "새 폴더",
        "fd.cmd.show_hidden": "숨긴 항목 표시",
        "fd.places.favorites": "즐겨찾기",
        "fd.places.computer": "컴퓨터",
        "fd.place.desktop": "바탕 화면",
        "fd.place.downloads": "다운로드",
        "fd.place.documents": "문서",
        "fd.place.pictures": "사진",
        "fd.place.music": "음악",
        "fd.place.home": "홈",
        "fd.place.filesystem": "파일 시스템 (/)",
        "fd.col.name": "이름",
        "fd.col.date": "수정한 날짜",
        "fd.col.type": "유형",
        "fd.col.size": "크기",
        "fd.type.folder": "파일 폴더",
        "fd.type.file": "파일",
        "fd.type.ext": "{ext} 파일",
        "fd.empty": "이 폴더는 비어 있습니다.",
        "fd.no_matches": "검색 조건에 맞는 항목이 없습니다.",
        "fd.label.filename": "파일 이름(N):",
        "fd.label.folder": "폴더(F):",
        "fd.label.filetype": "파일 형식(T):",
        "fd.label.openfilter": "파일 형식(T):",
        "fd.filter.all": "모든 파일 (*.*)",
        "fd.btn.open": "열기(O)",
        "fd.btn.save": "저장(S)",
        "fd.btn.select_folder": "폴더 선택",
        "fd.btn.cancel": "취소",
        "fd.btn.yes": "예(Y)",
        "fd.btn.no": "아니요(N)",
        "fd.btn.ok": "확인",
        "fd.newfolder.title": "새 폴더",
        "fd.newfolder.prompt": "새 폴더의 이름을 입력하십시오:",
        "fd.newfolder.default": "새 폴더",
        "fd.newfolder.error": "\"{name}\" 폴더를 만들 수 없습니다:\n{error}",
        "fd.overwrite.title": "다른 이름으로 저장 확인",
        "fd.overwrite.heading": "{name} 파일이 이미 있습니다.",
        "fd.overwrite.msg": "바꾸시겠습니까?",
        "fd.notfound.title": "파일을 찾을 수 없음",
        "fd.notfound.heading": "{name}",
        "fd.notfound.msg": "파일을 찾을 수 없습니다.\n파일 이름을 확인하고 다시 시도하십시오.",
        "fd.error.title": "위치를 사용할 수 없음",
        "fd.error.read": "\"{path}\" 위치를 열 수 없습니다:\n{error}",
    },
}


def resolve_file_dialog_i18n(
    i18n: Any | None = None,
    settings: Any | None = None,
) -> BaseI18n:
    """Create a 5-language BaseI18n bound to FILE_DIALOG_STRINGS respecting caller locale."""
    gs = settings if settings is not None else getattr(i18n, "settings", None)
    if gs is None:
        gs = load_aero7_gsettings()
    local = BaseI18n(FILE_DIALOG_STRINGS, gs)
    caller_lang = getattr(i18n, "lang", None)
    if isinstance(caller_lang, str) and caller_lang:
        local.lang = normalize_lang(caller_lang)
    return local


# ---------------------------------------------------------------------------
# Pure Headless-Testable Helpers (Filters, Save Path, Formatting, Places)
# ---------------------------------------------------------------------------

def _split_pattern_string(raw: str) -> list[str]:
    parts: list[str] = []
    for chunk in str(raw or "").replace(",", ";").split(";"):
        tok = chunk.strip()
        if tok:
            parts.append(tok)
    return parts


def parse_file_filters(
    filters: Sequence[tuple[str, Sequence[str] | str]] | None,
    *,
    all_files_label: str = "All Files (*.*)",
) -> list[tuple[str, list[str]]]:
    """
    Normalize flexible filter specs into `[(label, [pattern, ...]), ...]`.

    Accepts:
      - `[("Text Documents (*.txt)", ["*.txt"]), ("All Files (*.*)", ["*"])]`
      - `[("Images", "*.png;*.jpg;*.jpeg")]`
      - `None` or empty -> `[("All Files (*.*)", ["*"])]`
    """
    out: list[tuple[str, list[str]]] = []
    if filters:
        for entry in filters:
            if not isinstance(entry, (tuple, list)) or len(entry) < 2:
                continue
            label = str(entry[0]).strip()
            raw_pats = entry[1]
            pats: list[str] = []
            if isinstance(raw_pats, str):
                pats.extend(_split_pattern_string(raw_pats))
            else:
                for p in raw_pats or ():
                    pats.extend(_split_pattern_string(str(p)))
            if not pats:
                pats = ["*"]
            if label:
                out.append((label, pats))
    if not out:
        out.append((all_files_label, ["*"]))
    return out


def filter_matches_filename(
    filename: str,
    patterns: Sequence[str] | str | None,
) -> bool:
    """Return True if `filename` matches at least one glob pattern (case-insensitive)."""
    name = str(filename or "").strip()
    if not name:
        return False
    if patterns is None:
        return True
    if isinstance(patterns, str):
        pat_list = _split_pattern_string(patterns)
    else:
        pat_list = []
        for p in patterns:
            pat_list.extend(_split_pattern_string(str(p)))
    if not pat_list:
        return True

    low_name = name.lower()
    for pat in pat_list:
        low_pat = pat.strip().lower()
        if low_pat in ("*", "*.*", ""):
            return True
        if fnmatch.fnmatchcase(low_name, low_pat):
            return True
    return False


def extract_default_extension(patterns: Sequence[str] | str | None) -> str:
    """
    Extract the first concrete `.ext` from a filter pattern list (e.g. `['*.txt'] -> '.txt'`).
    Returns `''` for wildcard-only filters like `['*']` or `['*.*']`.
    """
    if patterns is None:
        return ""
    if isinstance(patterns, str):
        pat_list = _split_pattern_string(patterns)
    else:
        pat_list = []
        for p in patterns:
            pat_list.extend(_split_pattern_string(str(p)))

    for pat in pat_list:
        cleaned = pat.strip()
        if cleaned in ("*", "*.*", ""):
            continue
        if cleaned.startswith("*.") and len(cleaned) > 2:
            ext = cleaned[1:]
            if "*" not in ext and "?" not in ext and "[" not in ext:
                return ext.lower()
        elif cleaned.startswith(".") and len(cleaned) > 1:
            if "*" not in cleaned and "?" not in cleaned and "[" not in cleaned:
                return cleaned.lower()
    return ""


def resolve_save_path(
    directory: str | Path,
    name: str,
    default_ext: str | Sequence[str] | None = "",
) -> str:
    """
    Resolve a Save dialog file name against `directory`, appending `default_ext`
    when the target file name has no extension and `default_ext` is concrete.
    """
    raw = str(name or "").strip()
    if not raw:
        return ""

    expanded = os.path.expanduser(raw)
    base_dir = Path(os.path.expanduser(str(directory or os.getcwd())))
    target = Path(expanded) if os.path.isabs(expanded) else (base_dir / expanded)

    ext = ""
    if isinstance(default_ext, str):
        ext_cand = default_ext.strip()
        if ext_cand.startswith("*."):
            ext = extract_default_extension(ext_cand)
        elif ext_cand and ext_cand not in ("*", "*.*", "."):
            ext = ext_cand if ext_cand.startswith(".") else f".{ext_cand}"
            if "*" in ext or "?" in ext:
                ext = ""
    elif default_ext is not None:
        ext = extract_default_extension(default_ext)

    # Append default extension only when user entered a bare stem without an explicit suffix
    if ext and not target.suffix and not raw.endswith(os.sep) and not raw.endswith("/"):
        target = target.with_name(target.name + ext)

    return str(target)


def format_file_size(size_bytes: int) -> str:
    """Format byte count in Win7 Details style (KB / MB / GB)."""
    n = max(0, int(size_bytes))
    if n == 0:
        return "0 KB"
    if n < 1024:
        return "1 KB"
    kb = n / 1024.0
    if kb < 1024.0:
        return f"{int(round(kb)):,} KB"
    mb = kb / 1024.0
    if mb < 1024.0:
        return f"{mb:,.1f} MB"
    gb = mb / 1024.0
    return f"{gb:,.2f} GB"


def format_file_mtime(timestamp: float) -> str:
    """Format POSIX mtime in compact Win7 column style (`YYYY/MM/DD HH:MM`)."""
    if not timestamp or timestamp <= 0:
        return ""
    try:
        dt = datetime.datetime.fromtimestamp(timestamp)
        return dt.strftime("%Y/%m/%d %H:%M")
    except Exception:
        return ""


_IMAGE_EXTS = frozenset({".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp", ".svg", ".ico", ".tif", ".tiff"})
_AUDIO_EXTS = frozenset({".wav", ".mp3", ".ogg", ".oga", ".flac", ".m4a", ".aac", ".opus"})
_VIDEO_EXTS = frozenset({".mp4", ".mkv", ".webm", ".avi", ".mov", ".wmv", ".flv"})
_ARCHIVE_EXTS = frozenset({".zip", ".tar", ".gz", ".bz2", ".xz", ".7z", ".rar", ".tgz"})
_TEXT_EXTS = frozenset({".txt", ".md", ".log", ".ini", ".cfg", ".conf", ".json", ".xml", ".yaml", ".yml", ".csv", ".theme"})
_CODE_EXTS = frozenset({".py", ".sh", ".bash", ".js", ".ts", ".c", ".h", ".cpp", ".rs", ".css", ".html"})
_FONT_EXTS = frozenset({".ttf", ".otf", ".ttc", ".woff", ".woff2"})


def classify_entry_type(
    path: Path,
    is_dir: bool,
    i18n: BaseI18n | None = None,
) -> tuple[str, str]:
    """Return `(localized_type_label, icon_name)` for a file or folder entry."""
    t = i18n.t if i18n is not None else (lambda k, **kw: FILE_DIALOG_STRINGS["en"].get(k, k).format(**kw))
    if is_dir:
        return t("fd.type.folder"), "folder"
    ext = path.suffix.lower()
    if ext in _IMAGE_EXTS:
        icon = "image-x-generic"
    elif ext in _AUDIO_EXTS:
        icon = "audio-x-generic"
    elif ext in _VIDEO_EXTS:
        icon = "video-x-generic"
    elif ext in _ARCHIVE_EXTS:
        icon = "package-x-generic"
    elif ext in _FONT_EXTS:
        icon = "font-x-generic"
    elif ext in _CODE_EXTS:
        icon = "text-x-script"
    elif ext in _TEXT_EXTS:
        icon = "text-x-generic"
    elif ext in (".desktop", ".exe", ".bin", ".AppImage"):
        icon = "application-x-executable"
    else:
        icon = "text-x-generic"

    if ext and len(ext) > 1:
        return t("fd.type.ext", ext=ext[1:].upper()), icon
    return t("fd.type.file"), icon


def _read_xdg_user_dirs() -> dict[str, Path]:
    home = Path.home()
    defaults: dict[str, Path] = {
        "desktop": home / "Desktop",
        "downloads": home / "Downloads",
        "documents": home / "Documents",
        "pictures": home / "Pictures",
        "music": home / "Music",
    }
    cfg = Path(os.environ.get("XDG_CONFIG_HOME") or (home / ".config")) / "user-dirs.dirs"
    if cfg.is_file():
        key_map = {
            "XDG_DESKTOP_DIR": "desktop",
            "XDG_DOWNLOAD_DIR": "downloads",
            "XDG_DOCUMENTS_DIR": "documents",
            "XDG_PICTURES_DIR": "pictures",
            "XDG_MUSIC_DIR": "music",
        }
        try:
            for line in cfg.read_text(encoding="utf-8", errors="replace").splitlines():
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                k = k.strip()
                if k not in key_map:
                    continue
                raw = v.strip().strip('"').strip("'")
                if raw.startswith("$HOME"):
                    raw = str(home) + raw[len("$HOME") :]
                p = Path(raw)
                if p.exists():
                    defaults[key_map[k]] = p
        except Exception:
            pass
    return defaults


def discover_places(
    i18n: BaseI18n | None = None,
) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    """Return `(favorites, drives)` sidebar items for the Win7 File Dialog left pane."""
    t = i18n.t if i18n is not None else (lambda k, **kw: FILE_DIALOG_STRINGS["en"].get(k, k).format(**kw))
    home = Path.home()
    xdg = _read_xdg_user_dirs()

    favorites: list[dict[str, str]] = []
    fav_specs = (
        ("desktop", "fd.place.desktop", "user-desktop"),
        ("downloads", "fd.place.downloads", "folder-download"),
        ("documents", "fd.place.documents", "folder-documents"),
        ("pictures", "fd.place.pictures", "folder-pictures"),
        ("music", "fd.place.music", "folder-music"),
    )
    seen_paths: set[str] = set()
    for key, label_key, icon_name in fav_specs:
        p = xdg.get(key)
        if p is not None and p.is_dir():
            sp = str(p)
            seen_paths.add(sp)
            favorites.append({"label": t(label_key), "path": sp, "icon": icon_name})

    home_str = str(home)
    if home.is_dir() and home_str not in seen_paths:
        favorites.append({"label": t("fd.place.home"), "path": home_str, "icon": "user-home"})

    drives: list[dict[str, str]] = [
        {"label": t("fd.place.filesystem"), "path": os.path.abspath(os.sep), "icon": "drive-harddisk"},
    ]
    seen_mounts = {os.path.abspath(os.sep)}

    if os.path.isfile("/proc/mounts"):
        try:
            with open("/proc/mounts", "r", encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    parts = line.split()
                    if len(parts) < 3:
                        continue
                    mp = parts[1].replace("\\040", " ")
                    fstype = parts[2]
                    if fstype in ("proc", "sysfs", "tmpfs", "devtmpfs", "cgroup", "cgroup2", "overlay", "squashfs"):
                        continue
                    if not mp.startswith(("/mnt/", "/media/", "/run/media/")):
                        continue
                    if mp in seen_mounts or not os.path.isdir(mp):
                        continue
                    seen_mounts.add(mp)
                    drives.append({"label": Path(mp).name or mp, "path": mp, "icon": "drive-removable-media"})
        except Exception:
            pass

    return favorites, drives


# ---------------------------------------------------------------------------
# Aero7FileDialog (Win7 IFileDialog Open / Save / Select Folder)
# ---------------------------------------------------------------------------

class Aero7FileDialog(Aero7DialogWindow):
    """
    Authentic Windows 7 Common Item File Dialog (`IFileDialog`) built on Aero7DialogWindow.

    Supports `mode="open"`, `mode="save"`, and `mode="select_folder"`, with optional
    `extra_label` / `extra_options` (e.g. Notepad's `Encoding:` dropdown).
    """

    def __init__(
        self,
        parent: Any | None,
        title: str | None = None,
        *,
        mode: str = "open",
        initial_dir: str | Path | None = None,
        initial_name: str = "",
        filters: Sequence[tuple[str, Sequence[str] | str]] | None = None,
        extra_label: str | None = None,
        extra_options: Sequence[tuple[str, str] | str] | None = None,
        extra_default: int = 0,
        callback: Callable[..., Any] | None = None,
        on_select: Callable[..., Any] | None = None,
        confirm_overwrite: bool = True,
        i18n: Any | None = None,
        width: int = 760,
        height: int = 504,
    ) -> None:
        if not _HAS_GTK:
            raise RuntimeError("GTK4 / PyGObject is required to instantiate Aero7FileDialog")

        self.mode = mode if mode in ("open", "save", "select_folder") else "open"
        self.i18n = resolve_file_dialog_i18n(i18n)
        t = self.i18n.t

        default_title_key = {
            "open": "fd.title.open",
            "save": "fd.title.save",
            "select_folder": "fd.title.folder",
        }[self.mode]
        win_title = title if title else t(default_title_key)

        super().__init__(
            parent,
            title=win_title,
            icon_name="folder" if self.mode == "select_folder" else "document-open",
            width=width,
            height=height,
            modal=True,
            resizable=True,
            white_client=True,
            close_on_escape=True,
        )
        self.add_css_class("aero7-file-dialog")

        self._callback = callback
        self._on_select = on_select
        self._confirm_overwrite = bool(confirm_overwrite)
        self._has_extra = bool(extra_options)
        self._completed = False

        # Resolve starting directory
        start_dir = self._resolve_initial_dir(initial_dir)
        self.current_dir: Path = start_dir
        self._history: list[Path] = [start_dir]
        self._history_idx: int = 0
        self._show_hidden: bool = False
        self._sort_col: str = "name"
        self._sort_asc: bool = True
        self._search_text: str = ""
        self._entries: list[dict[str, Any]] = []
        self._row_entry_map: dict[Any, dict[str, Any]] = {}
        self._path_edit_mode: bool = False
        self._history_popover: Any | None = None

        self._filters: list[tuple[str, list[str]]] = parse_file_filters(
            filters,
            all_files_label=t("fd.filter.all"),
        )
        self._active_filter_idx: int = 0

        self._extra_label = extra_label
        self._extra_options = list(extra_options) if extra_options else []
        self._extra_default = max(0, int(extra_default))

        self._build_ui(initial_name=initial_name)
        self._navigate_to(self.current_dir, record_history=False)

        key_ctrl = Gtk.EventControllerKey()
        key_ctrl.connect("key-pressed", self._on_dialog_key_pressed)
        self.add_controller(key_ctrl)
        self.connect("close-request", self._on_close_request)

    @staticmethod
    def _resolve_initial_dir(initial_dir: str | Path | None) -> Path:
        if initial_dir:
            cand = Path(os.path.expanduser(str(initial_dir)))
            if cand.is_file():
                cand = cand.parent
            if cand.is_dir():
                return cand.resolve()
        home = Path.home()
        if home.is_dir():
            return home
        return Path(os.getcwd())

    def _build_ui(self, *, initial_name: str = "") -> None:
        t = self.i18n.t

        # 1. Top Win7 Navigation + Breadcrumb/Address + Live Search strip
        nav_strip = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        nav_strip.add_css_class("aero7-filedlg-nav-bar")
        nav_strip.set_hexpand(True)

        if Win7NavBar is not None:
            self.nav_bar = Win7NavBar(
                on_back=self._go_back,
                on_forward=self._go_forward,
                on_history=self._show_history_menu,
                show_history=True,
                large=False,
            )
            self.nav_bar.btn_back.set_tooltip_text(t("fd.nav.back"))
            self.nav_bar.btn_forward.set_tooltip_text(t("fd.nav.forward"))
            self.nav_bar.btn_history.set_tooltip_text(t("fd.nav.recent"))
            nav_strip.append(self.nav_bar)
        else:
            self.nav_bar = None
            btn_b = Gtk.Button(label="←")
            btn_b.add_css_class("aero7-win7-btn")
            btn_b.connect("clicked", lambda _b: self._go_back())
            btn_f = Gtk.Button(label="→")
            btn_f.add_css_class("aero7-win7-btn")
            btn_f.connect("clicked", lambda _b: self._go_forward())
            nav_strip.append(btn_b)
            nav_strip.append(btn_f)

        # Recessed address bar shell (breadcrumbs + editable path entry + Up + Refresh)
        addr_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        addr_box.add_css_class("aero7-filedlg-address-bar")
        addr_box.set_hexpand(True)

        self.addr_icon = make_color_icon("folder", 16, "aero7-file-icon")
        self.addr_icon.set_margin_start(4)
        self.addr_icon.set_margin_end(2)
        addr_box.append(self.addr_icon)

        self.path_stack = Gtk.Stack()
        self.path_stack.set_hexpand(True)

        self.crumb_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        self.crumb_box.add_css_class("aero7-filedlg-crumbs")
        self.crumb_box.set_hexpand(True)
        crumb_click = Gtk.GestureClick()
        crumb_click.connect("pressed", self._on_crumb_blank_click)
        self.crumb_box.add_controller(crumb_click)

        self.path_entry = Gtk.Entry()
        self.path_entry.add_css_class("aero7-filedlg-path-entry")
        self.path_entry.set_hexpand(True)
        self.path_entry.connect("activate", self._on_path_entry_activate)
        pe_key = Gtk.EventControllerKey()
        pe_key.connect("key-pressed", self._on_path_entry_key)
        self.path_entry.add_controller(pe_key)
        pe_focus = Gtk.EventControllerFocus()
        pe_focus.connect("leave", lambda *_a: self._exit_path_edit_mode())
        self.path_entry.add_controller(pe_focus)

        self.path_stack.add_named(self.crumb_box, "crumbs")
        self.path_stack.add_named(self.path_entry, "edit")
        self.path_stack.set_visible_child_name("crumbs")
        addr_box.append(self.path_stack)

        self.btn_up = Gtk.Button()
        self.btn_up.add_css_class("aero7-filedlg-inline-btn")
        self.btn_up.set_child(Gtk.Image.new_from_icon_name("go-up-symbolic"))
        self.btn_up.set_tooltip_text(t("fd.nav.up"))
        self.btn_up.connect("clicked", lambda _b: self._go_up())
        addr_box.append(self.btn_up)

        self.btn_refresh = Gtk.Button()
        self.btn_refresh.add_css_class("aero7-filedlg-inline-btn")
        self.btn_refresh.set_child(Gtk.Image.new_from_icon_name("view-refresh-symbolic"))
        self.btn_refresh.set_tooltip_text(t("fd.nav.refresh"))
        self.btn_refresh.connect("clicked", lambda _b: self._reload_directory())
        addr_box.append(self.btn_refresh)

        nav_strip.append(addr_box)

        # Live filter / search box
        self.search_entry = Gtk.Entry()
        self.search_entry.add_css_class("aero7-filedlg-search")
        self.search_entry.set_size_request(164, -1)
        self.search_entry.set_icon_from_icon_name(Gtk.EntryIconPosition.SECONDARY, "edit-find-symbolic")
        self.search_entry.connect("changed", self._on_search_changed)
        nav_strip.append(self.search_entry)

        self.client_box.append(nav_strip)

        # 2. Compact Win7 Command Bar (New folder / Hidden toggle)
        cmd_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        cmd_bar.add_css_class("aero7-filedlg-cmdbar")
        cmd_bar.set_hexpand(True)

        self.btn_new_folder = Gtk.Button()
        self.btn_new_folder.add_css_class("aero7-filedlg-cmd-btn")
        nf_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        nf_row.append(make_color_icon("folder-new", 16, "aero7-file-icon"))
        nf_row.append(Gtk.Label(label=t("fd.cmd.new_folder")))
        self.btn_new_folder.set_child(nf_row)
        self.btn_new_folder.connect("clicked", lambda _b: self._on_new_folder_clicked())
        cmd_bar.append(self.btn_new_folder)

        cmd_spacer = Gtk.Box()
        cmd_spacer.set_hexpand(True)
        cmd_bar.append(cmd_spacer)

        self.chk_hidden = Gtk.CheckButton(label=t("fd.cmd.show_hidden"))
        self.chk_hidden.add_css_class("aero7-filedlg-hidden-chk")
        self.chk_hidden.set_active(self._show_hidden)
        self.chk_hidden.connect("toggled", self._on_hidden_toggled)
        cmd_bar.append(self.chk_hidden)

        self.client_box.append(cmd_bar)

        # 3. Main Split Pane: Left Places Sidebar + Right File List
        paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        paned.add_css_class("aero7-filedlg-paned")
        paned.set_position(178)
        paned.set_hexpand(True)
        paned.set_vexpand(True)

        # Left sidebar
        left_scroll = Gtk.ScrolledWindow()
        left_scroll.add_css_class("aero7-filedlg-places-scroll")
        left_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        left_scroll.set_size_request(156, -1)

        self.places_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        self.places_box.add_css_class("aero7-filedlg-places")
        self._populate_places_sidebar()
        left_scroll.set_child(self.places_box)
        paned.set_start_child(left_scroll)
        paned.set_resize_start_child(False)
        paned.set_shrink_start_child(False)

        # Right file list pane
        right_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        right_box.add_css_class("aero7-filedlg-list-pane")
        right_box.set_hexpand(True)
        right_box.set_vexpand(True)

        # Column header row
        hdr_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        hdr_row.add_css_class("aero7-filedlg-col-headers")
        hdr_row.set_hexpand(True)
        self._col_buttons: dict[str, Gtk.Button] = {}
        col_specs = (
            ("name", t("fd.col.name"), True, -1),
            ("mtime", t("fd.col.date"), False, 126),
            ("type", t("fd.col.type"), False, 108),
            ("size", t("fd.col.size"), False, 76),
        )
        for col_id, col_label, hexp, col_w in col_specs:
            cb = Gtk.Button()
            cb.add_css_class("aero7-filedlg-col-btn")
            cb.set_hexpand(hexp)
            if col_w > 0:
                cb.set_size_request(col_w, -1)
            lbl = Gtk.Label(label=col_label, xalign=0.0 if col_id != "size" else 1.0)
            lbl.set_hexpand(True)
            cb.set_child(lbl)
            cb.connect("clicked", lambda _b, c=col_id: self._on_sort_column(c))
            hdr_row.append(cb)
            self._col_buttons[col_id] = cb
        right_box.append(hdr_row)
        self._refresh_sort_headers()

        # File rows scrollable list
        list_scroll = Gtk.ScrolledWindow()
        list_scroll.add_css_class("aero7-filedlg-list-scroll")
        list_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        list_scroll.set_hexpand(True)
        list_scroll.set_vexpand(True)

        self.file_listbox = Gtk.ListBox()
        self.file_listbox.add_css_class("aero7-filedlg-listbox")
        self.file_listbox.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.file_listbox.set_activate_on_single_click(False)
        self.file_listbox.connect("row-selected", self._on_file_row_selected)
        self.file_listbox.connect("row-activated", self._on_file_row_activated)
        list_scroll.set_child(self.file_listbox)
        right_box.append(list_scroll)

        paned.set_end_child(right_box)
        paned.set_resize_end_child(True)
        paned.set_shrink_end_child(False)
        self.client_box.append(paned)

        # 4. Bottom Win7 Form Rows + Action Footer (#F0F0F0)
        form_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        form_box.add_css_class("aero7-filedlg-footer")
        form_box.set_hexpand(True)

        # Row 1: File name / Folder + Filter ComboBox
        row1 = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        row1.set_hexpand(True)

        lbl_name_key = "fd.label.folder" if self.mode == "select_folder" else "fd.label.filename"
        lbl_name = Gtk.Label(label=t(lbl_name_key), xalign=1.0)
        lbl_name.add_css_class("aero7-filedlg-form-label")
        lbl_name.set_size_request(86, -1)
        row1.append(lbl_name)

        self.filename_entry = Gtk.Entry()
        self.filename_entry.add_css_class("aero7-dialog-entry")
        self.filename_entry.add_css_class("aero7-filedlg-name-entry")
        self.filename_entry.set_hexpand(True)
        if initial_name:
            self.filename_entry.set_text(initial_name)
        elif self.mode == "select_folder":
            self.filename_entry.set_text(self.current_dir.name or str(self.current_dir))
        self.filename_entry.connect("activate", lambda _e: self._on_accept())
        row1.append(self.filename_entry)

        self.filter_combo: Any | None = None
        if self.mode != "select_folder":
            combo_items = [(str(idx), lbl) for idx, (lbl, _pats) in enumerate(self._filters)]
            self.filter_combo = Win32ComboBox(
                combo_items,
                selected_index=0,
                on_changed=self._on_filter_changed,
                min_width=192,
                extra_class="aero7-filedlg-filter-combo",
            )
            row1.append(self.filter_combo)
        form_box.append(row1)

        # Optional Row 2: extra_combo (e.g. Notepad Encoding) + Primary & Cancel buttons
        row2 = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        row2.set_hexpand(True)

        self.extra_combo: Any | None = None
        if self._has_extra:
            spacer_left = Gtk.Box()
            spacer_left.set_hexpand(True)
            row2.append(spacer_left)

            if self._extra_label:
                elbl = Gtk.Label(label=self._extra_label, xalign=1.0)
                elbl.add_css_class("aero7-filedlg-form-label")
                row2.append(elbl)

            sel_idx = min(self._extra_default, max(0, len(self._extra_options) - 1))
            self.extra_combo = Win32ComboBox(
                self._extra_options,
                selected_index=sel_idx,
                min_width=142,
                extra_class="aero7-filedlg-extra-combo",
            )
            row2.append(self.extra_combo)
        else:
            spacer_left = Gtk.Box()
            spacer_left.set_hexpand(True)
            row2.append(spacer_left)

        accept_key = {
            "open": "fd.btn.open",
            "save": "fd.btn.save",
            "select_folder": "fd.btn.select_folder",
        }[self.mode]
        self.btn_accept = Gtk.Button(label=t(accept_key))
        self.btn_accept.add_css_class("aero7-win7-btn")
        self.btn_accept.add_css_class("primary")
        self.btn_accept.add_css_class("default")
        self.btn_accept.connect("clicked", lambda _b: self._on_accept())
        row2.append(self.btn_accept)

        self.btn_cancel = Gtk.Button(label=t("fd.btn.cancel"))
        self.btn_cancel.add_css_class("aero7-win7-btn")
        self.btn_cancel.connect("clicked", lambda _b: self._finish(None))
        row2.append(self.btn_cancel)

        form_box.append(row2)
        self.client_box.append(form_box)
        self.set_default_widget(self.btn_accept)

    def _populate_places_sidebar(self) -> None:
        t = self.i18n.t
        favorites, drives = discover_places(self.i18n)

        def _add_group(header_text: str, items: list[dict[str, str]]) -> None:
            hdr = Gtk.Label(label=header_text, xalign=0.0)
            hdr.add_css_class("aero7-filedlg-places-hdr")
            self.places_box.append(hdr)
            for item in items:
                btn = Gtk.Button()
                btn.add_css_class("aero7-filedlg-place-btn")
                row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
                row.append(make_color_icon(item["icon"], 16, "aero7-file-icon"))
                lbl = Gtk.Label(label=item["label"], xalign=0.0)
                lbl.set_ellipsize(Pango.EllipsizeMode.END)
                lbl.set_hexpand(True)
                row.append(lbl)
                btn.set_child(row)
                btn.set_tooltip_text(item["path"])
                btn.connect("clicked", lambda _b, p=item["path"]: self._navigate_to(Path(p)))
                self.places_box.append(btn)

        if favorites:
            _add_group(t("fd.places.favorites"), favorites)
        if drives:
            _add_group(t("fd.places.computer"), drives)

    # ------------------------------------------------------------------
    # Navigation, Breadcrumbs & Directory Listing
    # ------------------------------------------------------------------

    def _update_nav_buttons(self) -> None:
        can_back = self._history_idx > 0
        can_fwd = self._history_idx + 1 < len(self._history)
        if self.nav_bar is not None:
            self.nav_bar.btn_back.set_sensitive(can_back)
            self.nav_bar.btn_forward.set_sensitive(can_fwd)
            self.nav_bar.btn_history.set_sensitive(len(self._history) > 1)
        self.btn_up.set_sensitive(self.current_dir.parent != self.current_dir)

    def _rebuild_breadcrumbs(self) -> None:
        child = self.crumb_box.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            self.crumb_box.remove(child)
            child = nxt

        parts = list(self.current_dir.parts)
        accum = Path(parts[0]) if parts else Path(os.sep)
        segs: list[tuple[str, Path]] = []
        for idx, part in enumerate(parts):
            if idx == 0:
                label = part if part not in ("/", "\\") else os.sep
                segs.append((label, accum))
            else:
                accum = accum / part
                segs.append((part, accum))

        # Collapse leading segments if deep (> 5 segments)
        display_segs = segs
        if len(segs) > 5:
            overflow_btn = Gtk.Button(label="«")
            overflow_btn.add_css_class("aero7-filedlg-crumb-btn")
            overflow_btn.connect("clicked", lambda _b, p=segs[-5][1]: self._navigate_to(p))
            self.crumb_box.append(overflow_btn)
            display_segs = segs[-4:]

        for idx, (label, path_obj) in enumerate(display_segs):
            if idx > 0:
                sep = Gtk.Label(label="▸")
                sep.add_css_class("aero7-filedlg-crumb-sep")
                self.crumb_box.append(sep)
            btn = Gtk.Button(label=label)
            btn.add_css_class("aero7-filedlg-crumb-btn")
            btn.connect("clicked", lambda _b, p=path_obj: self._navigate_to(p))
            self.crumb_box.append(btn)

        # Trailing clickable blank area to switch to edit mode
        tail = Gtk.Box()
        tail.set_hexpand(True)
        self.crumb_box.append(tail)

    def _enter_path_edit_mode(self) -> None:
        self._path_edit_mode = True
        self.path_entry.set_text(str(self.current_dir))
        self.path_stack.set_visible_child_name("edit")
        self.path_entry.grab_focus()
        self.path_entry.select_region(0, -1)

    def _exit_path_edit_mode(self) -> None:
        if not self._path_edit_mode:
            return
        self._path_edit_mode = False
        self.path_stack.set_visible_child_name("crumbs")

    def _on_crumb_blank_click(self, _gest: Any, _n_press: int, x: float, _y: float) -> None:
        try:
            hit = self.crumb_box.pick(x, 8.0, Gtk.PickFlags.DEFAULT)
            if hit is not None and hit is not self.crumb_box:
                cur = hit
                while cur is not None and cur is not self.crumb_box:
                    if isinstance(cur, Gtk.Button):
                        return
                    cur = cur.get_parent()
        except Exception:
            pass
        self._enter_path_edit_mode()

    def _on_path_entry_activate(self, entry: Gtk.Entry) -> None:
        raw = entry.get_text().strip()
        self._exit_path_edit_mode()
        if not raw:
            return
        cand = Path(os.path.expanduser(raw))
        if cand.is_dir():
            self._navigate_to(cand)
        elif cand.is_file():
            self._navigate_to(cand.parent)
            self.filename_entry.set_text(cand.name)
        else:
            self._show_error(
                self.i18n.t("fd.error.title"),
                self.i18n.t("fd.notfound.msg"),
            )

    def _on_path_entry_key(self, _ctrl: Any, keyval: int, _kc: int, _st: Any) -> bool:
        if keyval == getattr(Gdk, "KEY_Escape", 0xFF1B):
            self._exit_path_edit_mode()
            return True
        return False

    def _navigate_to(self, target: Path, *, record_history: bool = True) -> None:
        try:
            resolved = target.resolve()
        except Exception:
            resolved = target
        if not resolved.is_dir():
            return
        self.current_dir = resolved
        if record_history:
            if self._history_idx < len(self._history) - 1:
                self._history = self._history[: self._history_idx + 1]
            if not self._history or self._history[-1] != resolved:
                self._history.append(resolved)
                self._history_idx = len(self._history) - 1
        self._exit_path_edit_mode()
        self._update_nav_buttons()
        self._rebuild_breadcrumbs()
        folder_name = resolved.name or str(resolved)
        self.search_entry.set_placeholder_text(self.i18n.t("fd.search.placeholder", folder=folder_name))
        if self.mode == "select_folder":
            self.filename_entry.set_text(folder_name)
        self._reload_directory()

    def _go_back(self) -> None:
        if self._history_idx > 0:
            self._history_idx -= 1
            self._navigate_to(self._history[self._history_idx], record_history=False)

    def _go_forward(self) -> None:
        if self._history_idx + 1 < len(self._history):
            self._history_idx += 1
            self._navigate_to(self._history[self._history_idx], record_history=False)

    def _go_up(self) -> None:
        parent = self.current_dir.parent
        if parent != self.current_dir:
            self._navigate_to(parent, record_history=True)

    def _show_history_menu(self, anchor_btn: Gtk.Button) -> None:
        if Win32MenuPopover is None or len(self._history) <= 1:
            return
        if self._history_popover is not None:
            try:
                self._history_popover.popdown()
                self._history_popover.unparent()
            except Exception:
                pass
            self._history_popover = None
        pop = Win32MenuPopover(anchor_btn, min_width=220)
        pop.set_position(Gtk.PositionType.BOTTOM)
        for idx in range(len(self._history) - 1, -1, -1):
            p = self._history[idx]
            label = p.name or str(p)
            pop.add_item(
                label,
                lambda i=idx: self._jump_history(i),
                checked=(idx == self._history_idx),
                radio=True,
                use_underline=False,
            )
        self._history_popover = pop
        if self.nav_bar is not None:
            self.nav_bar.set_history_open(True)

        def _closed(_p: Any) -> None:
            if self.nav_bar is not None:
                self.nav_bar.set_history_open(False)
            if self._history_popover is pop:
                self._history_popover = None
            try:
                if pop.get_parent() is not None:
                    pop.unparent()
            except Exception:
                pass

        pop.connect("closed", _closed)
        pop.popup()

    def _jump_history(self, idx: int) -> None:
        if 0 <= idx < len(self._history):
            self._history_idx = idx
            self._navigate_to(self._history[idx], record_history=False)

    def _reload_directory(self) -> None:
        entries: list[dict[str, Any]] = []
        try:
            with os.scandir(self.current_dir) as it:
                for de in it:
                    name = de.name
                    if not self._show_hidden and name.startswith("."):
                        continue
                    try:
                        is_dir = de.is_dir(follow_symlinks=True)
                        st = de.stat(follow_symlinks=True)
                        size = 0 if is_dir else int(st.st_size)
                        mtime = float(st.st_mtime)
                    except OSError:
                        is_dir = False
                        size = 0
                        mtime = 0.0
                    p = Path(de.path)
                    type_label, icon_name = classify_entry_type(p, is_dir, self.i18n)
                    entries.append(
                        {
                            "name": name,
                            "path": p,
                            "is_dir": is_dir,
                            "size": size,
                            "mtime": mtime,
                            "type": type_label,
                            "icon": icon_name,
                        }
                    )
        except OSError as exc:
            self._show_error(
                self.i18n.t("fd.error.title"),
                self.i18n.t("fd.error.read", path=str(self.current_dir), error=str(exc)),
            )
            entries = []

        self._entries = entries
        self._render_entries()

    def _active_filter_patterns(self) -> list[str]:
        if 0 <= self._active_filter_idx < len(self._filters):
            return self._filters[self._active_filter_idx][1]
        return ["*"]

    def _render_entries(self) -> None:
        t = self.i18n.t
        child = self.file_listbox.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            self.file_listbox.remove(child)
            child = nxt
        self._row_entry_map.clear()

        patterns = self._active_filter_patterns()
        query = self._search_text.strip().lower()

        filtered: list[dict[str, Any]] = []
        for item in self._entries:
            if query and query not in item["name"].lower():
                continue
            if self.mode == "select_folder":
                if not item["is_dir"]:
                    continue
            else:
                if not item["is_dir"] and not filter_matches_filename(item["name"], patterns):
                    continue
            filtered.append(item)

        # Sort folders first, then by active column
        col = self._sort_col
        rev = not self._sort_asc

        def _sort_key(it: dict[str, Any]) -> Any:
            if col == "mtime":
                return (it["mtime"], it["name"].lower())
            if col == "type":
                return (it["type"].lower(), it["name"].lower())
            if col == "size":
                return (it["size"], it["name"].lower())
            return it["name"].lower()

        dirs = sorted([e for e in filtered if e["is_dir"]], key=_sort_key, reverse=rev)
        files = sorted([e for e in filtered if not e["is_dir"]], key=_sort_key, reverse=rev)
        ordered = dirs + files

        if not ordered:
            empty_row = Gtk.ListBoxRow()
            empty_row.set_selectable(False)
            empty_row.set_activatable(False)
            msg = t("fd.no_matches") if query else t("fd.empty")
            lbl = Gtk.Label(label=msg, xalign=0.5)
            lbl.add_css_class("aero7-dialog-sub")
            lbl.set_margin_top(28)
            lbl.set_margin_bottom(28)
            empty_row.set_child(lbl)
            self.file_listbox.append(empty_row)
            return

        for item in ordered:
            row_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            row_box.add_css_class("aero7-filedlg-row")

            name_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            name_box.set_hexpand(True)
            name_box.append(make_color_icon(item["icon"], 16, "aero7-file-icon"))
            lbl_n = Gtk.Label(label=item["name"], xalign=0.0)
            lbl_n.set_ellipsize(Pango.EllipsizeMode.END)
            lbl_n.set_hexpand(True)
            name_box.append(lbl_n)
            row_box.append(name_box)

            lbl_d = Gtk.Label(label=format_file_mtime(item["mtime"]), xalign=0.0)
            lbl_d.add_css_class("aero7-filedlg-col-dim")
            lbl_d.set_size_request(126, -1)
            lbl_d.set_ellipsize(Pango.EllipsizeMode.END)
            row_box.append(lbl_d)

            lbl_t = Gtk.Label(label=item["type"], xalign=0.0)
            lbl_t.add_css_class("aero7-filedlg-col-dim")
            lbl_t.set_size_request(108, -1)
            lbl_t.set_ellipsize(Pango.EllipsizeMode.END)
            row_box.append(lbl_t)

            lbl_s = Gtk.Label(
                label="" if item["is_dir"] else format_file_size(item["size"]),
                xalign=1.0,
            )
            lbl_s.add_css_class("aero7-filedlg-col-dim")
            lbl_s.set_size_request(76, -1)
            row_box.append(lbl_s)

            row = Gtk.ListBoxRow()
            row.set_child(row_box)
            self._row_entry_map[row] = item
            self.file_listbox.append(row)

    def _on_sort_column(self, col_id: str) -> None:
        if self._sort_col == col_id:
            self._sort_asc = not self._sort_asc
        else:
            self._sort_col = col_id
            self._sort_asc = True
        self._refresh_sort_headers()
        self._render_entries()

    def _refresh_sort_headers(self) -> None:
        t = self.i18n.t
        labels = {
            "name": t("fd.col.name"),
            "mtime": t("fd.col.date"),
            "type": t("fd.col.type"),
            "size": t("fd.col.size"),
        }
        arrow = " ▴" if self._sort_asc else " ▾"
        for cid, btn in self._col_buttons.items():
            lbl = btn.get_child()
            if isinstance(lbl, Gtk.Label):
                lbl.set_text(labels[cid] + (arrow if cid == self._sort_col else ""))

    def _on_search_changed(self, entry: Gtk.Entry) -> None:
        self._search_text = entry.get_text()
        self._render_entries()

    def _on_hidden_toggled(self, chk: Gtk.CheckButton) -> None:
        self._show_hidden = bool(chk.get_active())
        self._reload_directory()

    def _on_filter_changed(self, item_id: str, _label: str) -> None:
        try:
            self._active_filter_idx = int(item_id)
        except Exception:
            self._active_filter_idx = 0
        self._render_entries()

    def _on_file_row_selected(self, _lb: Gtk.ListBox, row: Gtk.ListBoxRow | None) -> None:
        if row is None:
            return
        item = self._row_entry_map.get(row)
        if item is None:
            return
        if self.mode == "select_folder":
            if item["is_dir"]:
                self.filename_entry.set_text(item["name"])
        elif not item["is_dir"]:
            self.filename_entry.set_text(item["name"])

    def _on_file_row_activated(self, _lb: Gtk.ListBox, row: Gtk.ListBoxRow) -> None:
        item = self._row_entry_map.get(row)
        if item is None:
            return
        if item["is_dir"]:
            self._navigate_to(item["path"])
        else:
            self.filename_entry.set_text(item["name"])
            self._on_accept()

    def _on_new_folder_clicked(self) -> None:
        t = self.i18n.t

        def _create(folder_name: str) -> None:
            cleaned = folder_name.strip().replace("/", "_").replace("\\", "_")
            if not cleaned or cleaned in (".", ".."):
                return
            dest = self.current_dir / cleaned
            try:
                dest.mkdir(parents=False, exist_ok=False)
            except OSError as exc:
                self._show_error(
                    t("fd.newfolder.title"),
                    t("fd.newfolder.error", name=cleaned, error=str(exc)),
                )
                return
            self._navigate_to(dest)

        show_aero7_prompt_dialog(
            self,
            title=t("fd.newfolder.title"),
            default_text=t("fd.newfolder.default"),
            on_ok=_create,
            prompt_label=t("fd.newfolder.prompt"),
            icon_name="folder-new",
            ok_label=t("fd.btn.ok"),
            cancel_label=t("fd.btn.cancel"),
            select_stem=False,
        )

    # ------------------------------------------------------------------
    # Accept / Overwrite / Cancel Completion
    # ------------------------------------------------------------------

    def get_extra_value(self) -> str | None:
        if self.extra_combo is None:
            return None
        return self.extra_combo.get_selected_id()

    def _on_accept(self) -> None:
        t = self.i18n.t
        raw_name = self.filename_entry.get_text().strip()

        if self.mode == "select_folder":
            sel_row = self.file_listbox.get_selected_row()
            sel_item = self._row_entry_map.get(sel_row) if sel_row is not None else None
            if sel_item is not None and sel_item["is_dir"] and raw_name == sel_item["name"]:
                self._finish(str(sel_item["path"]))
                return
            if raw_name:
                cand = Path(os.path.expanduser(raw_name))
                if not cand.is_absolute():
                    sub = self.current_dir / raw_name
                    if sub.is_dir():
                        self._finish(str(sub))
                        return
                elif cand.is_dir():
                    self._finish(str(cand))
                    return
            self._finish(str(self.current_dir))
            return

        # Open / Save mode: if user selected a folder and filename matches or is blank, enter it
        sel_row = self.file_listbox.get_selected_row()
        sel_item = self._row_entry_map.get(sel_row) if sel_row is not None else None
        if not raw_name:
            if sel_item is not None and sel_item["is_dir"]:
                self._navigate_to(sel_item["path"])
            return

        # Direct directory path navigation
        expanded_raw = Path(os.path.expanduser(raw_name))
        cand_dir = expanded_raw if expanded_raw.is_absolute() else (self.current_dir / raw_name)
        if cand_dir.is_dir():
            self._navigate_to(cand_dir)
            self.filename_entry.set_text("")
            return

        if self.mode == "open":
            target = cand_dir
            if not target.exists():
                self._show_error(
                    t("fd.notfound.title"),
                    t("fd.notfound.msg"),
                    heading=t("fd.notfound.heading", name=raw_name),
                )
                return
            self._finish(str(target))
            return

        # Save mode
        default_ext = extract_default_extension(self._active_filter_patterns())
        resolved_str = resolve_save_path(self.current_dir, raw_name, default_ext)
        if not resolved_str:
            return
        target_path = Path(resolved_str)
        if target_path.is_dir():
            self._navigate_to(target_path)
            return

        if self._confirm_overwrite and target_path.exists():
            dlg = Aero7TaskDialog(
                self,
                title=t("fd.overwrite.title"),
                main_instruction=t("fd.overwrite.heading", name=target_path.name),
                content=t("fd.overwrite.msg"),
                icon="warning",
                buttons=[("yes", t("fd.btn.yes")), ("no", t("fd.btn.no"))],
                default_response="no",
                on_response=lambda resp: self._finish(resolved_str) if resp == "yes" else None,
            )
            dlg.present()
            return

        self._finish(resolved_str)

    def _show_error(self, title: str, message: str, *, heading: str = "") -> None:
        t = self.i18n.t
        if Aero7TaskDialog is not None:
            dlg = Aero7TaskDialog(
                self,
                title=title,
                main_instruction=heading or title,
                content=message,
                icon="warning",
                buttons=[("ok", t("fd.btn.ok"))],
                default_response="ok",
            )
            dlg.present()

    def _finish(self, result_path: str | None) -> None:
        if self._completed:
            return
        self._completed = True
        extra_val = self.get_extra_value()
        try:
            self.close()
        except Exception:
            pass

        if self._callback is not None:
            if self._has_extra:
                self._callback(result_path, extra_val)
            else:
                self._callback(result_path)
        elif self._on_select is not None and result_path is not None:
            if self._has_extra:
                self._on_select(result_path, extra_val)
            else:
                self._on_select(result_path)

    def _on_close_request(self, *_args: Any) -> bool:
        if not self._completed:
            self._completed = True
            if self._callback is not None:
                extra_val = self.get_extra_value()
                if self._has_extra:
                    self._callback(None, extra_val)
                else:
                    self._callback(None)
        return False

    def _on_dialog_key_pressed(
        self,
        _ctrl: Any,
        keyval: int,
        _keycode: int,
        state: Any,
    ) -> bool:
        mod_type = getattr(Gdk, "ModifierType", None)
        alt_mask = int(getattr(mod_type, "ALT_MASK", 0)) if mod_type else 0
        ctrl_mask = int(getattr(mod_type, "CONTROL_MASK", 0)) if mod_type else 0
        st = int(state)
        is_alt = bool(st & alt_mask)
        is_ctrl = bool(st & ctrl_mask)

        if keyval == getattr(Gdk, "KEY_F5", 0xFFC2):
            self._reload_directory()
            return True
        if is_alt and keyval == getattr(Gdk, "KEY_Left", 0xFF51):
            self._go_back()
            return True
        if is_alt and keyval == getattr(Gdk, "KEY_Right", 0xFF53):
            self._go_forward()
            return True
        if is_alt and keyval == getattr(Gdk, "KEY_Up", 0xFF52):
            self._go_up()
            return True
        if (is_alt and keyval in (getattr(Gdk, "KEY_d", 0x064), getattr(Gdk, "KEY_D", 0x044))) or (
            is_ctrl and keyval in (getattr(Gdk, "KEY_l", 0x06C), getattr(Gdk, "KEY_L", 0x04C))
        ):
            self._enter_path_edit_mode()
            return True
        if keyval == getattr(Gdk, "KEY_BackSpace", 0xFF08) and not is_alt and not is_ctrl:
            focus = self.get_focus()
            if not isinstance(focus, (Gtk.Entry, Gtk.Text)):
                self._go_up()
                return True
        return False


# ---------------------------------------------------------------------------
# Public Convenience API (Imported by Control Panel, TaskMgr, Explorer & Accessories)
# ---------------------------------------------------------------------------

def open_file_dialog(
    parent: Any | None,
    title: str | None = None,
    *,
    initial_dir: str | Path | None = None,
    filters: Sequence[tuple[str, Sequence[str] | str]] | None = None,
    initial_name: str = "",
    extra_label: str | None = None,
    extra_options: Sequence[tuple[str, str] | str] | None = None,
    extra_default: int = 0,
    callback: Callable[..., Any] | None = None,
    on_select: Callable[..., Any] | None = None,
    i18n: Any | None = None,
) -> Aero7FileDialog:
    """Present the authentic Windows 7 Open File dialog."""
    dlg = Aero7FileDialog(
        parent,
        title=title,
        mode="open",
        initial_dir=initial_dir,
        initial_name=initial_name,
        filters=filters,
        extra_label=extra_label,
        extra_options=extra_options,
        extra_default=extra_default,
        callback=callback,
        on_select=on_select,
        i18n=i18n,
    )
    dlg.present()
    dlg.filename_entry.grab_focus()
    return dlg


def save_file_dialog(
    parent: Any | None,
    title: str | None = None,
    *,
    initial_dir: str | Path | None = None,
    initial_name: str = "",
    filters: Sequence[tuple[str, Sequence[str] | str]] | None = None,
    extra_label: str | None = None,
    extra_options: Sequence[tuple[str, str] | str] | None = None,
    extra_default: int = 0,
    callback: Callable[..., Any] | None = None,
    on_select: Callable[..., Any] | None = None,
    confirm_overwrite: bool = True,
    i18n: Any | None = None,
) -> Aero7FileDialog:
    """Present the authentic Windows 7 Save As dialog."""
    dlg = Aero7FileDialog(
        parent,
        title=title,
        mode="save",
        initial_dir=initial_dir,
        initial_name=initial_name,
        filters=filters,
        extra_label=extra_label,
        extra_options=extra_options,
        extra_default=extra_default,
        callback=callback,
        on_select=on_select,
        confirm_overwrite=confirm_overwrite,
        i18n=i18n,
    )
    dlg.present()
    dlg.filename_entry.grab_focus()
    if initial_name:
        stem_end = len(Path(initial_name).stem) if "." in initial_name and not initial_name.startswith(".") else -1
        dlg.filename_entry.select_region(0, stem_end)
    return dlg


def select_folder_dialog(
    parent: Any | None,
    title: str | None = None,
    *,
    initial_dir: str | Path | None = None,
    callback: Callable[..., Any] | None = None,
    on_select: Callable[..., Any] | None = None,
    i18n: Any | None = None,
) -> Aero7FileDialog:
    """Present the authentic Windows 7 Select Folder dialog."""
    dlg = Aero7FileDialog(
        parent,
        title=title,
        mode="select_folder",
        initial_dir=initial_dir,
        callback=callback,
        on_select=on_select,
        i18n=i18n,
    )
    dlg.present()
    return dlg


__all__ = [
    "FILE_DIALOG_STRINGS",
    "Aero7FileDialog",
    "open_file_dialog",
    "save_file_dialog",
    "select_folder_dialog",
    "parse_file_filters",
    "filter_matches_filename",
    "extract_default_extension",
    "resolve_save_path",
    "format_file_size",
    "format_file_mtime",
    "classify_entry_type",
    "discover_places",
    "resolve_file_dialog_i18n",
]
