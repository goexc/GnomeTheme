#!/usr/bin/env python3
"""
Aero7 Notepad - 1:1 Native GTK 4.16 Windows 7 Ultimate notepad.exe for AlmaLinux 10

Architecture:
  - Inherits Aero7AppWindow & BaseI18n from src/apps/common/aero7_window.py
  - Authentic single-row Windows 7 menubar (File / Edit / Format / View / Help)
  - Pure-white crisp Gtk.TextView with full Gtk.TextBuffer undo/redo & file drag-and-drop
  - Non-modal Win7 Find & Replace popups, modal Go To Line & Win7 Font Picker dialogs
  - Auto-detection of UTF-8 / UTF-8-BOM / UTF-16 / GBK / Shift-JIS / Latin-1 and LF / CRLF
  - Live 5-language (en, zh-CN, zh-TW, ja, ko) sync via Aero7 Glass GSettings
"""

from __future__ import annotations

import json
import sys
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gio", "2.0")
gi.require_version("PangoCairo", "1.0")

from gi.repository import Gdk, Gio, GLib, Gtk, Pango, PangoCairo  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from common.aero7_window import (  # noqa: E402
    Aero7AppWindow,
    Aero7DialogWindow as _SharedAero7DialogWindow,
    BaseI18n,
    make_color_icon,
)

APP_ID = "org.aero7.Notepad"
APP_ICON = "org.gnome.TextEditor"
CSS_PATH = Path(__file__).resolve().parent / "notepad.css"
PREFS_PATH = Path.home() / ".config/aero7-notepad/prefs.json"

DEFAULT_FONT_FAMILY = "Consolas"
DEFAULT_FONT_STYLE = "regular"
DEFAULT_FONT_SIZE = 11
CLASSIC_FONT_SIZES = [8, 9, 10, 11, 12, 14, 16, 18, 20, 22, 24, 26, 28, 36, 48, 72]

FONT_STYLE_DEFS: list[tuple[str, str, str, int]] = [
    ("regular", "font.style_regular", "normal", 400),
    ("italic", "font.style_italic", "italic", 400),
    ("bold", "font.style_bold", "normal", 700),
    ("bold_italic", "font.style_bold_italic", "italic", 700),
]

ZOOM_MIN = 10
ZOOM_MAX = 500
ZOOM_STEP = 10

LARGE_FILE_THRESHOLD = 2 * 1024 * 1024  # 2 MiB
INSERT_CHUNK_CHARS = 160_000
CJK_SCORE_SAMPLE_CHARS = 65_536

STATUS_ENCODINGS = ["UTF-8", "UTF-8-BOM", "GBK", "Shift-JIS", "Latin-1"]
_WIN_COUNTER = 0

STRINGS: dict[str, dict[str, str]] = {
    "en": {
        "app.title": "Notepad",
        "doc.untitled": "Untitled",
        "menu.file": "File",
        "menu.edit": "Edit",
        "menu.format": "Format",
        "menu.view": "View",
        "menu.help": "Help",
        "file.new": "New",
        "file.new_window": "New Window",
        "file.open": "Open...",
        "file.save": "Save",
        "file.save_as": "Save As...",
        "file.page_setup": "Page Setup...",
        "file.print": "Print...",
        "file.exit": "Exit",
        "edit.undo": "Undo",
        "edit.redo": "Redo",
        "edit.cut": "Cut",
        "edit.copy": "Copy",
        "edit.paste": "Paste",
        "edit.delete": "Delete",
        "edit.find": "Find...",
        "edit.find_next": "Find Next",
        "edit.replace": "Replace...",
        "edit.goto": "Go To...",
        "edit.select_all": "Select All",
        "edit.time_date": "Time/Date",
        "format.word_wrap": "Word Wrap",
        "format.font": "Font...",
        "view.zoom_in": "Zoom In",
        "view.zoom_out": "Zoom Out",
        "view.zoom_reset": "Restore Default Zoom",
        "view.status_bar": "Status Bar",
        "help.about": "About Aero7 Notepad",
        "status.ln_col": "Ln {line}, Col {col}",
        "status.eol_lf": "Unix (LF)",
        "status.eol_crlf": "Windows (CRLF)",
        "status.eol_cr": "Macintosh (CR)",
        "dlg.open_title": "Open",
        "dlg.save_title": "Save As",
        "filter.txt": "Text Documents (*.txt)",
        "filter.all": "All Files (*)",
        "save_prompt.heading": "Do you want to save changes to {name}?",
        "save_prompt.save": "Save",
        "save_prompt.dont_save": "Don't Save",
        "btn.cancel": "Cancel",
        "btn.ok": "OK",
        "find.title": "Find",
        "find.what": "Find what:",
        "find.match_case": "Match case",
        "find.direction": "Direction",
        "find.up": "Up",
        "find.down": "Down",
        "find.next": "Find Next",
        "find.not_found": 'Cannot find "{query}"',
        "replace.title": "Replace",
        "replace.with": "Replace with:",
        "replace.one": "Replace",
        "replace.all": "Replace All",
        "goto.title": "Go To Line",
        "goto.label": "Line number:",
        "goto.btn": "Go To",
        "goto.invalid": "The line number is beyond the total number of lines ({max}).",
        "goto.nan": "Please enter a valid positive line number.",
        "font.title": "Font",
        "font.family": "Font:",
        "font.style": "Font style:",
        "font.size": "Size:",
        "font.sample": "Sample",
        "font.sample_text": "AaBbYyZz",
        "font.style_regular": "Regular",
        "font.style_italic": "Italic",
        "font.style_bold": "Bold",
        "font.style_bold_italic": "Bold Italic",
        "err.open_failed": "Could not open file:\n{error}",
        "err.save_failed": "Could not save file:\n{error}",
        "err.print_failed": "Could not print document:\n{error}",
        "print.page_footer": "Page {page} of {total}",
        "title.read_only": "[Read-Only]",
        "large.loading": 'Loading large file "{name}" ({size})...',
        "large.inserting": 'Loading "{name}" ({pct}%)...',
        "large.banner_wrap_off": "Large file ({size}): opened in Read-Only mode with Word Wrap disabled for responsiveness.",
        "large.banner_readonly": "Large file ({size}): opened in Read-Only mode for responsiveness.",
        "large.enable_edit": "Enable Editing",
        "large.dismiss": "Dismiss",
        "about.title": "About Aero7 Notepad",
        "about.heading": "Aero7 Notepad",
        "about.version": "Windows 7 Ultimate Edition \u2022 Native GTK 4.16",
        "about.desc": (
            "Authentic Windows 7 Aero Glass plain-text editor for AlmaLinux 10.\n"
            "Supports UTF-8, UTF-8-BOM, GBK, Shift-JIS, Latin-1, Find & Replace, "
            "Go To Line, and live Aero7 language sync."
        ),
    },
    "zh-CN": {
        "app.title": "记事本",
        "doc.untitled": "无标题",
        "menu.file": "文件",
        "menu.edit": "编辑",
        "menu.format": "格式",
        "menu.view": "查看",
        "menu.help": "帮助",
        "file.new": "新建",
        "file.new_window": "新窗口",
        "file.open": "打开...",
        "file.save": "保存",
        "file.save_as": "另存为...",
        "file.page_setup": "页面设置...",
        "file.print": "打印...",
        "file.exit": "退出",
        "edit.undo": "撤销",
        "edit.redo": "重做",
        "edit.cut": "剪切",
        "edit.copy": "复制",
        "edit.paste": "粘贴",
        "edit.delete": "删除",
        "edit.find": "查找...",
        "edit.find_next": "查找下一个",
        "edit.replace": "替换...",
        "edit.goto": "转到...",
        "edit.select_all": "全选",
        "edit.time_date": "时间/日期",
        "format.word_wrap": "自动换行",
        "format.font": "字体...",
        "view.zoom_in": "放大",
        "view.zoom_out": "缩小",
        "view.zoom_reset": "恢复默认缩放",
        "view.status_bar": "状态栏",
        "help.about": "关于 Aero7 记事本",
        "status.ln_col": "第 {line} 行，第 {col} 列",
        "status.eol_lf": "Unix (LF)",
        "status.eol_crlf": "Windows (CRLF)",
        "status.eol_cr": "Macintosh (CR)",
        "dlg.open_title": "打开",
        "dlg.save_title": "另存为",
        "filter.txt": "文本文档 (*.txt)",
        "filter.all": "所有文件 (*)",
        "save_prompt.heading": "是否将更改保存到 {name}？",
        "save_prompt.save": "保存",
        "save_prompt.dont_save": "不保存",
        "btn.cancel": "取消",
        "btn.ok": "确定",
        "find.title": "查找",
        "find.what": "查找内容:",
        "find.match_case": "区分大小写",
        "find.direction": "方向",
        "find.up": "向上",
        "find.down": "向下",
        "find.next": "查找下一个",
        "find.not_found": '找不到 "{query}"',
        "replace.title": "替换",
        "replace.with": "替换为:",
        "replace.one": "替换",
        "replace.all": "全部替换",
        "goto.title": "转到指定行",
        "goto.label": "行号:",
        "goto.btn": "转到",
        "goto.invalid": "行号超过了总行数 ({max})。",
        "goto.nan": "请输入有效的正整数行号。",
        "font.title": "字体",
        "font.family": "字体:",
        "font.style": "字形:",
        "font.size": "大小:",
        "font.sample": "示例",
        "font.sample_text": "AaBbYyZz 示例文字",
        "font.style_regular": "常规",
        "font.style_italic": "倾斜",
        "font.style_bold": "粗体",
        "font.style_bold_italic": "粗偏斜体",
        "err.open_failed": "无法打开文件：\n{error}",
        "err.save_failed": "无法保存文件：\n{error}",
        "err.print_failed": "无法打印文档：\n{error}",
        "print.page_footer": "第 {page} 页，共 {total} 页",
        "title.read_only": "[只读]",
        "large.loading": "正在后台加载大文件“{name}” ({size})...",
        "large.inserting": "正在分块载入“{name}” ({pct}%)...",
        "large.banner_wrap_off": "大文件 ({size})：已以只读模式打开并关闭自动换行以保持流畅。",
        "large.banner_readonly": "大文件 ({size})：已以只读模式打开以保持流畅。",
        "large.enable_edit": "启用编辑",
        "large.dismiss": "关闭提示",
        "about.title": "关于 Aero7 记事本",
        "about.heading": "Aero7 记事本",
        "about.version": "Windows 7 旗舰版风格 \u2022 原生 GTK 4.16",
        "about.desc": (
            "适用于 AlmaLinux 10 的 Windows 7 Aero 毛玻璃风格原生纯文本编辑器。\n"
            "支持 UTF-8 / UTF-8-BOM / GBK / Shift-JIS / Latin-1 自动识别、查找与替换、"
            "转到指定行以及 Aero7 主题语言实时同步。"
        ),
    },
    "zh-TW": {
        "app.title": "記事本",
        "doc.untitled": "未命名",
        "menu.file": "檔案",
        "menu.edit": "編輯",
        "menu.format": "格式",
        "menu.view": "檢視",
        "menu.help": "說明",
        "file.new": "新增",
        "file.new_window": "新視窗",
        "file.open": "開啟舊檔...",
        "file.save": "儲存檔案",
        "file.save_as": "另存新檔...",
        "file.page_setup": "版面設定...",
        "file.print": "列印...",
        "file.exit": "結束",
        "edit.undo": "復原",
        "edit.redo": "取消復原",
        "edit.cut": "剪下",
        "edit.copy": "複製",
        "edit.paste": "貼上",
        "edit.delete": "刪除",
        "edit.find": "尋找...",
        "edit.find_next": "找下一個",
        "edit.replace": "取代...",
        "edit.goto": "移至...",
        "edit.select_all": "全選",
        "edit.time_date": "時間/日期",
        "format.word_wrap": "自動換行",
        "format.font": "字型...",
        "view.zoom_in": "放大",
        "view.zoom_out": "縮小",
        "view.zoom_reset": "還原預設縮放",
        "view.status_bar": "狀態列",
        "help.about": "關於 Aero7 記事本",
        "status.ln_col": "第 {line} 行，第 {col} 欄",
        "status.eol_lf": "Unix (LF)",
        "status.eol_crlf": "Windows (CRLF)",
        "status.eol_cr": "Macintosh (CR)",
        "dlg.open_title": "開啟",
        "dlg.save_title": "另存新檔",
        "filter.txt": "文字文件 (*.txt)",
        "filter.all": "所有檔案 (*)",
        "save_prompt.heading": "要儲存變更到 {name} 嗎？",
        "save_prompt.save": "儲存",
        "save_prompt.dont_save": "不要儲存",
        "btn.cancel": "取消",
        "btn.ok": "確定",
        "find.title": "尋找",
        "find.what": "尋找目標:",
        "find.match_case": "大小寫須相符",
        "find.direction": "方向",
        "find.up": "向上",
        "find.down": "向下",
        "find.next": "找下一個",
        "find.not_found": '找不到 "{query}"',
        "replace.title": "取代",
        "replace.with": "取代為:",
        "replace.one": "取代",
        "replace.all": "全部取代",
        "goto.title": "移至行",
        "goto.label": "行號:",
        "goto.btn": "移至",
        "goto.invalid": "行號超過總行數 ({max})。",
        "goto.nan": "請輸入有效的正整數行號。",
        "font.title": "字型",
        "font.family": "字型:",
        "font.style": "字型樣式:",
        "font.size": "大小:",
        "font.sample": "範例",
        "font.sample_text": "AaBbYyZz 範例文字",
        "font.style_regular": "標準",
        "font.style_italic": "斜體",
        "font.style_bold": "粗體",
        "font.style_bold_italic": "粗斜體",
        "err.open_failed": "無法開啟檔案：\n{error}",
        "err.save_failed": "無法儲存檔案：\n{error}",
        "err.print_failed": "無法列印文件：\n{error}",
        "print.page_footer": "第 {page} 頁，共 {total} 頁",
        "title.read_only": "[唯讀]",
        "large.loading": "正在背景載入大型檔案「{name}」({size})...",
        "large.inserting": "正在分段載入「{name}」({pct}%)...",
        "large.banner_wrap_off": "大型檔案 ({size})：已以唯讀模式開啟並關閉自動換行以維持流暢。",
        "large.banner_readonly": "大型檔案 ({size})：已以唯讀模式開啟以維持流暢。",
        "large.enable_edit": "啟用編輯",
        "large.dismiss": "關閉提示",
        "about.title": "關於 Aero7 記事本",
        "about.heading": "Aero7 記事本",
        "about.version": "Windows 7 旗艦版風格 \u2022 原生 GTK 4.16",
        "about.desc": (
            "適用於 AlmaLinux 10 的 Windows 7 Aero 玻璃風格原生純文字編輯器。\n"
            "支援 UTF-8 / UTF-8-BOM / GBK / Shift-JIS / Latin-1 自動偵測、尋找與取代、"
            "移至指定行與 Aero7 主題語言即時同步。"
        ),
    },
    "ja": {
        "app.title": "メモ帳",
        "doc.untitled": "無題",
        "menu.file": "ファイル",
        "menu.edit": "編集",
        "menu.format": "書式",
        "menu.view": "表示",
        "menu.help": "ヘルプ",
        "file.new": "新規",
        "file.new_window": "新しいウィンドウ",
        "file.open": "開く...",
        "file.save": "上書き保存",
        "file.save_as": "名前を付けて保存...",
        "file.page_setup": "ページ設定...",
        "file.print": "印刷...",
        "file.exit": "メモ帳の終了",
        "edit.undo": "元に戻す",
        "edit.redo": "やり直し",
        "edit.cut": "切り取り",
        "edit.copy": "コピー",
        "edit.paste": "貼り付け",
        "edit.delete": "削除",
        "edit.find": "検索...",
        "edit.find_next": "次を検索",
        "edit.replace": "置換...",
        "edit.goto": "行へ移動...",
        "edit.select_all": "すべて選択",
        "edit.time_date": "日付と時刻",
        "format.word_wrap": "右端で折り返す",
        "format.font": "フォント...",
        "view.zoom_in": "拡大",
        "view.zoom_out": "縮小",
        "view.zoom_reset": "既定の倍率に戻す",
        "view.status_bar": "ステータス バー",
        "help.about": "Aero7 メモ帳のバージョン情報",
        "status.ln_col": "{line} 行、{col} 列",
        "status.eol_lf": "Unix (LF)",
        "status.eol_crlf": "Windows (CRLF)",
        "status.eol_cr": "Macintosh (CR)",
        "dlg.open_title": "開く",
        "dlg.save_title": "名前を付けて保存",
        "filter.txt": "テキスト文書 (*.txt)",
        "filter.all": "すべてのファイル (*)",
        "save_prompt.heading": "{name} への変更内容を保存しますか?",
        "save_prompt.save": "保存する",
        "save_prompt.dont_save": "保存しない",
        "btn.cancel": "キャンセル",
        "btn.ok": "OK",
        "find.title": "検索",
        "find.what": "検索する文字列:",
        "find.match_case": "大文字と小文字を区別する",
        "find.direction": "検索する方向",
        "find.up": "上へ",
        "find.down": "下へ",
        "find.next": "次を検索",
        "find.not_found": '"{query}" が見つかりません。',
        "replace.title": "置換",
        "replace.with": "置換後の文字列:",
        "replace.one": "置換して次に",
        "replace.all": "すべて置換",
        "goto.title": "指定行へ移動",
        "goto.label": "行番号:",
        "goto.btn": "移動",
        "goto.invalid": "行番号が合計行数を超えています ({max})。",
        "goto.nan": "有効な正の整数を入力してください。",
        "font.title": "フォント",
        "font.family": "フォント名:",
        "font.style": "スタイル:",
        "font.size": "サイズ:",
        "font.sample": "サンプル",
        "font.sample_text": "AaBbYyZz あア亜",
        "font.style_regular": "標準",
        "font.style_italic": "斜体",
        "font.style_bold": "太字",
        "font.style_bold_italic": "太字 斜体",
        "err.open_failed": "ファイルを開けませんでした:\n{error}",
        "err.save_failed": "ファイルを保存できませんでした:\n{error}",
        "err.print_failed": "ドキュメントを印刷できませんでした:\n{error}",
        "print.page_footer": "{page} / {total} ページ",
        "title.read_only": "[読み取り専用]",
        "large.loading": '大きなファイル "{name}" ({size}) を読み込み中...',
        "large.inserting": '"{name}" を挿入中 ({pct}%)...',
        "large.banner_wrap_off": "大きなファイル ({size}): 応答性を維持するため読み取り専用・折り返しオフで開きました。",
        "large.banner_readonly": "大きなファイル ({size}): 応答性を維持するため読み取り専用で開きました。",
        "large.enable_edit": "編集を有効にする",
        "large.dismiss": "閉じる",
        "about.title": "Aero7 メモ帳のバージョン情報",
        "about.heading": "Aero7 メモ帳",
        "about.version": "Windows 7 Ultimate スタイル \u2022 ネイティブ GTK 4.16",
        "about.desc": (
            "AlmaLinux 10 向けの Windows 7 Aero ガラス スタイル純テキスト エディター。\n"
            "UTF-8 / UTF-8-BOM / GBK / Shift-JIS / Latin-1 の自動判定、検索と置換、"
            "指定行への移動、Aero7 テーマ言語のリアルタイム同期に対応しています。"
        ),
    },
    "ko": {
        "app.title": "메모장",
        "doc.untitled": "제목 없음",
        "menu.file": "파일",
        "menu.edit": "편집",
        "menu.format": "서식",
        "menu.view": "보기",
        "menu.help": "도움말",
        "file.new": "새로 만들기",
        "file.new_window": "새 창",
        "file.open": "열기...",
        "file.save": "저장",
        "file.save_as": "다른 이름으로 저장...",
        "file.page_setup": "페이지 설정...",
        "file.print": "인쇄...",
        "file.exit": "끝내기",
        "edit.undo": "실행 취소",
        "edit.redo": "다시 실행",
        "edit.cut": "잘라내기",
        "edit.copy": "복사",
        "edit.paste": "붙여넣기",
        "edit.delete": "삭제",
        "edit.find": "찾기...",
        "edit.find_next": "다음 찾기",
        "edit.replace": "바꾸기...",
        "edit.goto": "이동...",
        "edit.select_all": "모두 선택",
        "edit.time_date": "시간/날짜",
        "format.word_wrap": "자동 줄 바꿈",
        "format.font": "글꼴...",
        "view.zoom_in": "확대",
        "view.zoom_out": "축소",
        "view.zoom_reset": "기본 확대/축소 복원",
        "view.status_bar": "상태 표시줄",
        "help.about": "Aero7 메모장 정보",
        "status.ln_col": "줄 {line}, 열 {col}",
        "status.eol_lf": "Unix (LF)",
        "status.eol_crlf": "Windows (CRLF)",
        "status.eol_cr": "Macintosh (CR)",
        "dlg.open_title": "열기",
        "dlg.save_title": "다른 이름으로 저장",
        "filter.txt": "텍스트 문서 (*.txt)",
        "filter.all": "모든 파일 (*)",
        "save_prompt.heading": "변경 내용을 {name}에 저장하시겠습니까?",
        "save_prompt.save": "저장",
        "save_prompt.dont_save": "저장 안 함",
        "btn.cancel": "취소",
        "btn.ok": "확인",
        "find.title": "찾기",
        "find.what": "찾을 내용:",
        "find.match_case": "대/소문자 구분",
        "find.direction": "방향",
        "find.up": "위로",
        "find.down": "아래로",
        "find.next": "다음 찾기",
        "find.not_found": '"{query}"을(를) 찾을 수 없습니다.',
        "replace.title": "바꾸기",
        "replace.with": "바꿀 내용:",
        "replace.one": "바꾸기",
        "replace.all": "모두 바꾸기",
        "goto.title": "줄 이동",
        "goto.label": "줄 번호:",
        "goto.btn": "이동",
        "goto.invalid": "줄 번호가 전체 줄 수({max})를 초과했습니다.",
        "goto.nan": "올바른 양의 정수 줄 번호를 입력하십시오.",
        "font.title": "글꼴",
        "font.family": "글꼴:",
        "font.style": "글꼴 스타일:",
        "font.size": "크기:",
        "font.sample": "보기",
        "font.sample_text": "AaBbYyZz 한글",
        "font.style_regular": "보통",
        "font.style_italic": "기울임꼴",
        "font.style_bold": "굵게",
        "font.style_bold_italic": "굵은 기울임꼴",
        "err.open_failed": "파일을 열 수 없습니다:\n{error}",
        "err.save_failed": "파일을 저장할 수 없습니다:\n{error}",
        "err.print_failed": "문서를 인쇄할 수 없습니다:\n{error}",
        "print.page_footer": "{page} / {total} 페이지",
        "title.read_only": "[읽기 전용]",
        "large.loading": '대용량 파일 "{name}" ({size}) 불러오는 중...',
        "large.inserting": '"{name}" 불러오는 중 ({pct}%)...',
        "large.banner_wrap_off": "대용량 파일 ({size}): 응답성을 위해 읽기 전용 및 자동 줄 바꿈 해제로 열었습니다.",
        "large.banner_readonly": "대용량 파일 ({size}): 응답성을 위해 읽기 전용으로 열었습니다.",
        "large.enable_edit": "편집 사용",
        "large.dismiss": "닫기",
        "about.title": "Aero7 메모장 정보",
        "about.heading": "Aero7 메모장",
        "about.version": "Windows 7 Ultimate 스타일 \u2022 네이티브 GTK 4.16",
        "about.desc": (
            "AlmaLinux 10용 Windows 7 에어로 글래스 스타일 네이티브 텍스트 편집기입니다.\n"
            "UTF-8 / UTF-8-BOM / GBK / Shift-JIS / Latin-1 자동 감지, 찾기 및 바꾸기, "
            "줄 이동 및 Aero7 테마 언어 실시간 동기화를 지원합니다."
        ),
    },
}


# ---------------------------------------------------------------------------
# Encoding, Line-Ending, CSS & Preference Helpers
# ---------------------------------------------------------------------------


def _format_file_size(nbytes: int) -> str:
    if nbytes < 1024:
        return f"{nbytes} B"
    val = float(nbytes)
    for unit in ("KB", "MB", "GB"):
        val /= 1024.0
        if val < 1024.0 or unit == "GB":
            return f"{val:.1f} {unit}"
    return f"{nbytes} B"


def _score_cjk_decode(text: str, is_sjis: bool) -> int:
    score = 0
    for ch in text[:CJK_SCORE_SAMPLE_CHARS]:
        cp = ord(ch)
        if cp < 0x80:
            continue
        if 0x3040 <= cp <= 0x30FF:  # Full-width Hiragana & Katakana
            score += 5 if is_sjis else 1
        elif 0x4E00 <= cp <= 0x9FFF:  # CJK Unified Ideographs
            score += 3
        elif (0x3000 <= cp <= 0x303F) or (0xFF01 <= cp <= 0xFF5E):
            score += 2
        elif 0xFF61 <= cp <= 0xFF9F:  # Half-width katakana (frequent false positive in cp932)
            score -= 3
        else:
            score -= 1
    return score


def detect_and_decode(raw: bytes, prefer_ja: bool = False) -> tuple[str, str]:
    """Auto-detect UTF-8-BOM / UTF-16 / UTF-8 / GBK / Shift-JIS / Latin-1."""
    if not raw:
        return "", "UTF-8"

    if raw.startswith(b"\xef\xbb\xbf"):
        return raw.decode("utf-8-sig", errors="replace"), "UTF-8-BOM"
    if raw.startswith(b"\xff\xfe"):
        return raw.decode("utf-16", errors="replace"), "UTF-16 LE"
    if raw.startswith(b"\xfe\xff"):
        return raw.decode("utf-16", errors="replace"), "UTF-16 BE"

    try:
        return raw.decode("utf-8"), "UTF-8"
    except UnicodeDecodeError:
        pass

    gbk_text: str | None = None
    sjis_text: str | None = None
    try:
        gbk_text = raw.decode("gbk")
    except UnicodeDecodeError:
        pass
    try:
        sjis_text = raw.decode("cp932")
    except UnicodeDecodeError:
        pass

    gbk_score = _score_cjk_decode(gbk_text, False) if gbk_text is not None else -(10**9)
    sjis_score = _score_cjk_decode(sjis_text, True) if sjis_text is not None else -(10**9)

    if sjis_text is not None and gbk_text is None:
        if sjis_score > 0:
            return sjis_text, "Shift-JIS"
    elif gbk_text is not None and sjis_text is None:
        if gbk_score > 0:
            return gbk_text, "GBK"
    elif gbk_text is not None and sjis_text is not None:
        if max(gbk_score, sjis_score) > 0:
            if sjis_score > gbk_score or (sjis_score == gbk_score and prefer_ja):
                return sjis_text, "Shift-JIS"
            return gbk_text, "GBK"

    return raw.decode("latin-1"), "Latin-1"


def detect_line_ending(text: str) -> str:
    crlf = text.count("\r\n")
    cr = text.count("\r") - crlf
    lf = text.count("\n") - crlf
    if crlf > 0 and crlf >= lf:
        return "CRLF"
    if cr > 0 and lf == 0 and crlf == 0:
        return "CR"
    return "LF"


def normalize_to_lf(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def apply_line_ending(text: str, eol: str) -> str:
    clean = normalize_to_lf(text)
    if eol == "CRLF":
        return clean.replace("\n", "\r\n")
    if eol == "CR":
        return clean.replace("\n", "\r")
    return clean


def encode_text(text: str, encoding_label: str) -> tuple[bytes, str]:
    """Encode text using the chosen label; falls back to UTF-8 if chars don't fit."""
    try:
        if encoding_label == "UTF-8":
            return text.encode("utf-8"), "UTF-8"
        if encoding_label == "UTF-8-BOM":
            return text.encode("utf-8-sig"), "UTF-8-BOM"
        if encoding_label == "UTF-16 LE":
            return b"\xff\xfe" + text.encode("utf-16-le"), "UTF-16 LE"
        if encoding_label == "UTF-16 BE":
            return b"\xfe\xff" + text.encode("utf-16-be"), "UTF-16 BE"
        if encoding_label == "GBK":
            return text.encode("gbk"), "GBK"
        if encoding_label == "Shift-JIS":
            return text.encode("cp932"), "Shift-JIS"
        if encoding_label == "Latin-1":
            return text.encode("latin-1"), "Latin-1"
    except UnicodeEncodeError:
        pass
    return text.encode("utf-8"), "UTF-8"


def load_css_string(provider: Gtk.CssProvider, css: str) -> None:
    if hasattr(provider, "load_from_string"):
        provider.load_from_string(css)
    else:
        provider.load_from_data(css.encode("utf-8"))


def format_css_font_family(family: str) -> str:
    clean = family.strip()
    if not clean or clean.lower() in ("consolas", "monospace"):
        return '"Consolas", "Liberation Mono", "DejaVu Sans Mono", monospace'
    escaped = clean.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def style_key_to_css(style_key: str) -> tuple[str, int]:
    for key, _i18n_key, css_style, css_weight in FONT_STYLE_DEFS:
        if key == style_key:
            return css_style, css_weight
    return "normal", 400


def load_prefs() -> dict[str, Any]:
    defaults: dict[str, Any] = {
        "word_wrap": True,
        "show_statusbar": True,
        "font_family": DEFAULT_FONT_FAMILY,
        "font_style": DEFAULT_FONT_STYLE,
        "font_size": DEFAULT_FONT_SIZE,
    }
    try:
        if PREFS_PATH.is_file():
            raw = json.loads(PREFS_PATH.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                if isinstance(raw.get("word_wrap"), bool):
                    defaults["word_wrap"] = raw["word_wrap"]
                if isinstance(raw.get("show_statusbar"), bool):
                    defaults["show_statusbar"] = raw["show_statusbar"]
                if isinstance(raw.get("font_family"), str) and raw["font_family"].strip():
                    defaults["font_family"] = raw["font_family"].strip()
                if raw.get("font_style") in ("regular", "italic", "bold", "bold_italic"):
                    defaults["font_style"] = raw["font_style"]
                size = raw.get("font_size")
                if isinstance(size, int) and 6 <= size <= 96:
                    defaults["font_size"] = size
    except Exception:
        pass
    return defaults


def save_prefs(prefs: dict[str, Any]) -> None:
    try:
        PREFS_PATH.parent.mkdir(parents=True, exist_ok=True)
        PREFS_PATH.write_text(json.dumps(prefs, indent=2), encoding="utf-8")
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Authentic Windows 7 Aero Glass Dialog Base & Popups
# ---------------------------------------------------------------------------


class Aero7DialogWindow(_SharedAero7DialogWindow):
    """Notepad-scoped wrapper over the unified Aero7DialogWindow base."""

    def __init__(
        self,
        parent: Gtk.Window,
        title: str,
        icon_name: str = APP_ICON,
        width: int = 380,
        height: int = -1,
        modal: bool = True,
        resizable: bool = False,
    ) -> None:
        super().__init__(
            parent,
            title=title,
            icon_name=icon_name,
            width=width,
            height=height,
            modal=modal,
            resizable=resizable,
            white_client=False,
        )
        self.client_box.add_css_class("notepad-dialog-client")


def show_info_dialog(
    parent: Gtk.Window,
    i18n: BaseI18n,
    title: str,
    message: str,
    icon_name: str = "dialog-information",
) -> None:
    dlg = Aero7DialogWindow(parent, title=title, icon_name=APP_ICON, width=360, modal=True)

    body = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
    body.add_css_class("notepad-dialog-body")
    body.set_valign(Gtk.Align.CENTER)

    icon = make_color_icon(icon_name, 32, "aero7-app-icon")
    icon.set_valign(Gtk.Align.START)
    body.append(icon)

    lbl = Gtk.Label(label=message, xalign=0.0)
    lbl.add_css_class("notepad-dialog-label")
    lbl.set_wrap(True)
    lbl.set_max_width_chars(40)
    lbl.set_hexpand(True)
    body.append(lbl)
    dlg.client_box.append(body)

    btns = dlg.add_footer_buttons([(i18n.t("btn.ok"), dlg.close, True)])
    dlg.present()
    btns[0].grab_focus()


def show_save_changes_dialog(
    parent: Gtk.Window,
    i18n: BaseI18n,
    doc_name: str,
    on_save: Callable[[], None],
    on_dont_save: Callable[[], None],
) -> None:
    dlg = Aero7DialogWindow(
        parent,
        title=i18n.t("app.title"),
        icon_name=APP_ICON,
        width=400,
        modal=True,
    )

    body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    body.add_css_class("notepad-dialog-body")
    body.set_margin_top(6)
    body.set_margin_bottom(6)

    heading = Gtk.Label(
        label=i18n.t("save_prompt.heading", name=doc_name),
        xalign=0.0,
    )
    heading.add_css_class("notepad-dialog-heading")
    heading.set_wrap(True)
    heading.set_max_width_chars(44)
    body.append(heading)
    dlg.client_box.append(body)

    footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    footer.add_css_class("aero7-dialog-footer")

    spacer = Gtk.Box()
    spacer.set_hexpand(True)
    footer.append(spacer)

    btn_save = Gtk.Button(label=i18n.t("save_prompt.save"))
    btn_save.add_css_class("aero7-win7-btn")
    btn_save.add_css_class("primary")

    btn_dont = Gtk.Button(label=i18n.t("save_prompt.dont_save"))
    btn_dont.add_css_class("aero7-win7-btn")

    btn_cancel = Gtk.Button(label=i18n.t("btn.cancel"))
    btn_cancel.add_css_class("aero7-win7-btn")

    def _choose_save(_b: Gtk.Button) -> None:
        dlg.close()
        on_save()

    def _choose_dont(_b: Gtk.Button) -> None:
        dlg.close()
        on_dont_save()

    btn_save.connect("clicked", _choose_save)
    btn_dont.connect("clicked", _choose_dont)
    btn_cancel.connect("clicked", lambda _b: dlg.close())

    footer.append(btn_save)
    footer.append(btn_dont)
    footer.append(btn_cancel)
    dlg.client_box.append(footer)
    dlg.set_default_widget(btn_save)
    dlg.present()
    btn_save.grab_focus()


class Aero7FindDialog(Aero7DialogWindow):
    """Authentic Windows 7 Non-Modal Find Popup."""

    def __init__(self, editor: Aero7NotepadWindow) -> None:
        super().__init__(
            editor,
            title=editor.i18n.t("find.title"),
            icon_name=APP_ICON,
            width=418,
            modal=False,
        )
        self.editor = editor
        self._build_ui()

    def _build_ui(self) -> None:
        i18n = self.editor.i18n

        outer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        outer.add_css_class("notepad-dialog-body")
        self.client_box.append(outer)

        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        left.set_hexpand(True)
        outer.append(left)

        find_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.lbl_what = Gtk.Label(label=i18n.t("find.what"), xalign=0.0)
        self.lbl_what.add_css_class("notepad-dialog-label")
        find_row.append(self.lbl_what)

        self.entry_find = Gtk.Entry()
        self.entry_find.add_css_class("notepad-entry")
        self.entry_find.set_hexpand(True)
        self.entry_find.set_text(self.editor.find_text)
        self.entry_find.connect("changed", self._on_find_changed)
        self.entry_find.connect("activate", lambda _e: self._do_find())
        find_row.append(self.entry_find)
        left.append(find_row)

        opts_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        opts_row.set_valign(Gtk.Align.END)

        self.chk_case = Gtk.CheckButton(label=i18n.t("find.match_case"))
        self.chk_case.add_css_class("notepad-check")
        self.chk_case.set_active(self.editor.match_case)
        self.chk_case.set_valign(Gtk.Align.END)
        self.chk_case.set_hexpand(True)
        self.chk_case.connect("toggled", self._on_case_toggled)
        opts_row.append(self.chk_case)

        dir_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        dir_box.add_css_class("notepad-group-box")

        self.lbl_dir = Gtk.Label(label=i18n.t("find.direction"), xalign=0.0)
        self.lbl_dir.add_css_class("notepad-group-title")
        dir_box.append(self.lbl_dir)

        radios = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        self.rad_up = Gtk.CheckButton(label=i18n.t("find.up"))
        self.rad_up.add_css_class("notepad-check")
        self.rad_down = Gtk.CheckButton(label=i18n.t("find.down"))
        self.rad_down.add_css_class("notepad-check")
        self.rad_down.set_group(self.rad_up)
        if self.editor.find_down:
            self.rad_down.set_active(True)
        else:
            self.rad_up.set_active(True)
        self.rad_up.connect("toggled", self._on_dir_toggled)
        self.rad_down.connect("toggled", self._on_dir_toggled)
        radios.append(self.rad_up)
        radios.append(self.rad_down)
        dir_box.append(radios)
        opts_row.append(dir_box)
        left.append(opts_row)

        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        right.set_valign(Gtk.Align.START)

        self.btn_next = Gtk.Button(label=i18n.t("find.next"))
        self.btn_next.add_css_class("aero7-win7-btn")
        self.btn_next.add_css_class("primary")
        self.btn_next.connect("clicked", lambda _b: self._do_find())
        right.append(self.btn_next)

        self.btn_cancel = Gtk.Button(label=i18n.t("btn.cancel"))
        self.btn_cancel.add_css_class("aero7-win7-btn")
        self.btn_cancel.connect("clicked", lambda _b: self.close())
        right.append(self.btn_cancel)
        outer.append(right)

        self._sync_sensitivity()

    def _on_find_changed(self, entry: Gtk.Entry) -> None:
        self.editor.find_text = entry.get_text()
        self._sync_sensitivity()

    def _on_case_toggled(self, btn: Gtk.CheckButton) -> None:
        self.editor.match_case = btn.get_active()

    def _on_dir_toggled(self, _btn: Gtk.CheckButton) -> None:
        self.editor.find_down = self.rad_down.get_active()

    def _sync_sensitivity(self) -> None:
        self.btn_next.set_sensitive(bool(self.entry_find.get_text()))

    def _do_find(self) -> None:
        query = self.entry_find.get_text()
        if not query:
            return
        self.editor.find_text = query
        self.editor.match_case = self.chk_case.get_active()
        self.editor.find_down = self.rad_down.get_active()
        self.editor.execute_find(down=self.editor.find_down, dialog_parent=self)

    def prefill(self, text: str) -> None:
        if text:
            self.entry_find.set_text(text)
        else:
            self.entry_find.set_text(self.editor.find_text)
        self.chk_case.set_active(self.editor.match_case)
        if self.editor.find_down:
            self.rad_down.set_active(True)
        else:
            self.rad_up.set_active(True)
        self.entry_find.grab_focus()
        self.entry_find.select_region(0, -1)

    def refresh_i18n(self) -> None:
        i18n = self.editor.i18n
        self.set_dialog_title(i18n.t("find.title"))
        self.lbl_what.set_text(i18n.t("find.what"))
        self.chk_case.set_label(i18n.t("find.match_case"))
        self.lbl_dir.set_text(i18n.t("find.direction"))
        self.rad_up.set_label(i18n.t("find.up"))
        self.rad_down.set_label(i18n.t("find.down"))
        self.btn_next.set_label(i18n.t("find.next"))
        self.btn_cancel.set_label(i18n.t("btn.cancel"))


class Aero7ReplaceDialog(Aero7DialogWindow):
    """Authentic Windows 7 Non-Modal Replace Popup."""

    def __init__(self, editor: Aero7NotepadWindow) -> None:
        super().__init__(
            editor,
            title=editor.i18n.t("replace.title"),
            icon_name=APP_ICON,
            width=436,
            modal=False,
        )
        self.editor = editor
        self._build_ui()

    def _build_ui(self) -> None:
        i18n = self.editor.i18n

        outer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        outer.add_css_class("notepad-dialog-body")
        self.client_box.append(outer)

        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        left.set_hexpand(True)
        outer.append(left)

        grid = Gtk.Grid()
        grid.set_row_spacing(8)
        grid.set_column_spacing(8)

        self.lbl_what = Gtk.Label(label=i18n.t("find.what"), xalign=0.0)
        self.lbl_what.add_css_class("notepad-dialog-label")
        grid.attach(self.lbl_what, 0, 0, 1, 1)

        self.entry_find = Gtk.Entry()
        self.entry_find.add_css_class("notepad-entry")
        self.entry_find.set_hexpand(True)
        self.entry_find.set_text(self.editor.find_text)
        self.entry_find.connect("changed", self._on_find_changed)
        self.entry_find.connect("activate", lambda _e: self._do_find_next())
        grid.attach(self.entry_find, 1, 0, 1, 1)

        self.lbl_with = Gtk.Label(label=i18n.t("replace.with"), xalign=0.0)
        self.lbl_with.add_css_class("notepad-dialog-label")
        grid.attach(self.lbl_with, 0, 1, 1, 1)

        self.entry_replace = Gtk.Entry()
        self.entry_replace.add_css_class("notepad-entry")
        self.entry_replace.set_hexpand(True)
        self.entry_replace.set_text(self.editor.replace_text)
        self.entry_replace.connect("changed", self._on_replace_changed)
        self.entry_replace.connect("activate", lambda _e: self._do_replace())
        grid.attach(self.entry_replace, 1, 1, 1, 1)

        left.append(grid)

        self.chk_case = Gtk.CheckButton(label=i18n.t("find.match_case"))
        self.chk_case.add_css_class("notepad-check")
        self.chk_case.set_active(self.editor.match_case)
        self.chk_case.set_margin_top(6)
        self.chk_case.connect("toggled", self._on_case_toggled)
        left.append(self.chk_case)

        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        right.set_valign(Gtk.Align.START)

        self.btn_next = Gtk.Button(label=i18n.t("find.next"))
        self.btn_next.add_css_class("aero7-win7-btn")
        self.btn_next.add_css_class("primary")
        self.btn_next.connect("clicked", lambda _b: self._do_find_next())
        right.append(self.btn_next)

        self.btn_replace = Gtk.Button(label=i18n.t("replace.one"))
        self.btn_replace.add_css_class("aero7-win7-btn")
        self.btn_replace.connect("clicked", lambda _b: self._do_replace())
        right.append(self.btn_replace)

        self.btn_replace_all = Gtk.Button(label=i18n.t("replace.all"))
        self.btn_replace_all.add_css_class("aero7-win7-btn")
        self.btn_replace_all.connect("clicked", lambda _b: self._do_replace_all())
        right.append(self.btn_replace_all)

        self.btn_cancel = Gtk.Button(label=i18n.t("btn.cancel"))
        self.btn_cancel.add_css_class("aero7-win7-btn")
        self.btn_cancel.connect("clicked", lambda _b: self.close())
        right.append(self.btn_cancel)
        outer.append(right)

        self._sync_sensitivity()

    def _on_find_changed(self, entry: Gtk.Entry) -> None:
        self.editor.find_text = entry.get_text()
        self._sync_sensitivity()

    def _on_replace_changed(self, entry: Gtk.Entry) -> None:
        self.editor.replace_text = entry.get_text()

    def _on_case_toggled(self, btn: Gtk.CheckButton) -> None:
        self.editor.match_case = btn.get_active()

    def _sync_sensitivity(self) -> None:
        has_q = bool(self.entry_find.get_text())
        self.btn_next.set_sensitive(has_q)
        self.btn_replace.set_sensitive(has_q)
        self.btn_replace_all.set_sensitive(has_q)

    def _do_find_next(self) -> None:
        query = self.entry_find.get_text()
        if not query:
            return
        self.editor.find_text = query
        self.editor.replace_text = self.entry_replace.get_text()
        self.editor.match_case = self.chk_case.get_active()
        self.editor.execute_find(down=True, dialog_parent=self)

    def _do_replace(self) -> None:
        query = self.entry_find.get_text()
        if not query:
            return
        self.editor.find_text = query
        self.editor.replace_text = self.entry_replace.get_text()
        self.editor.match_case = self.chk_case.get_active()
        self.editor.execute_replace_one(dialog_parent=self)

    def _do_replace_all(self) -> None:
        query = self.entry_find.get_text()
        if not query:
            return
        self.editor.find_text = query
        self.editor.replace_text = self.entry_replace.get_text()
        self.editor.match_case = self.chk_case.get_active()
        self.editor.execute_replace_all()

    def prefill(self, text: str) -> None:
        if text:
            self.entry_find.set_text(text)
        else:
            self.entry_find.set_text(self.editor.find_text)
        self.entry_replace.set_text(self.editor.replace_text)
        self.chk_case.set_active(self.editor.match_case)
        self.entry_find.grab_focus()
        self.entry_find.select_region(0, -1)

    def refresh_i18n(self) -> None:
        i18n = self.editor.i18n
        self.set_dialog_title(i18n.t("replace.title"))
        self.lbl_what.set_text(i18n.t("find.what"))
        self.lbl_with.set_text(i18n.t("replace.with"))
        self.chk_case.set_label(i18n.t("find.match_case"))
        self.btn_next.set_label(i18n.t("find.next"))
        self.btn_replace.set_label(i18n.t("replace.one"))
        self.btn_replace_all.set_label(i18n.t("replace.all"))
        self.btn_cancel.set_label(i18n.t("btn.cancel"))


class Aero7GoToDialog(Aero7DialogWindow):
    """Authentic Windows 7 Go To Line Dialog."""

    def __init__(self, editor: Aero7NotepadWindow) -> None:
        super().__init__(
            editor,
            title=editor.i18n.t("goto.title"),
            icon_name=APP_ICON,
            width=286,
            modal=True,
        )
        self.editor = editor
        i18n = editor.i18n

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        body.add_css_class("notepad-dialog-body")

        lbl = Gtk.Label(label=i18n.t("goto.label"), xalign=0.0)
        lbl.add_css_class("notepad-dialog-label")
        body.append(lbl)

        cur_line = editor.get_cursor_line_col()[0]
        self.entry = Gtk.Entry()
        self.entry.add_css_class("notepad-entry")
        self.entry.set_text(str(cur_line))
        self.entry.connect("activate", lambda _e: self._submit())
        self.entry.connect("changed", lambda _e: self.err_lbl.set_visible(False))
        body.append(self.entry)

        self.err_lbl = Gtk.Label(label="", xalign=0.0)
        self.err_lbl.add_css_class("notepad-error-hint")
        self.err_lbl.set_wrap(True)
        self.err_lbl.set_visible(False)
        body.append(self.err_lbl)
        self.client_box.append(body)

        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        footer.add_css_class("aero7-dialog-footer")
        footer.set_halign(Gtk.Align.END)

        btn_go = Gtk.Button(label=i18n.t("goto.btn"))
        btn_go.add_css_class("aero7-win7-btn")
        btn_go.add_css_class("primary")
        btn_go.connect("clicked", lambda _b: self._submit())
        footer.append(btn_go)

        btn_cancel = Gtk.Button(label=i18n.t("btn.cancel"))
        btn_cancel.add_css_class("aero7-win7-btn")
        btn_cancel.connect("clicked", lambda _b: self.close())
        footer.append(btn_cancel)
        self.client_box.append(footer)

        self.set_default_widget(btn_go)
        self.present()
        self.entry.grab_focus()
        self.entry.select_region(0, -1)

    def _submit(self) -> None:
        raw = self.entry.get_text().strip()
        try:
            line_num = int(raw)
        except ValueError:
            self.err_lbl.set_text(self.editor.i18n.t("goto.nan"))
            self.err_lbl.set_visible(True)
            self.entry.grab_focus()
            self.entry.select_region(0, -1)
            return

        total_lines = max(1, self.editor.buffer.get_line_count())
        if line_num < 1 or line_num > total_lines:
            self.err_lbl.set_text(self.editor.i18n.t("goto.invalid", max=total_lines))
            self.err_lbl.set_visible(True)
            self.entry.grab_focus()
            self.entry.select_region(0, -1)
            return

        self.editor.goto_line(line_num)
        self.close()


class Aero7FontDialog(Aero7DialogWindow):
    """Authentic Windows 7 Font Picker (Family / Style / Size + Live Sample)."""

    def __init__(self, editor: Aero7NotepadWindow) -> None:
        super().__init__(
            editor,
            title=editor.i18n.t("font.title"),
            icon_name=APP_ICON,
            width=470,
            height=410,
            modal=True,
        )
        self.editor = editor
        self._selected_family = editor.font_family
        self._selected_style = editor.font_style
        self._selected_size = editor.font_size
        self._syncing = False

        self._preview_class = f"notepad-font-sample-{id(self)}"
        self._preview_provider = Gtk.CssProvider()
        display = Gdk.Display.get_default()
        if display is not None:
            Gtk.StyleContext.add_provider_for_display(
                display,
                self._preview_provider,
                Gtk.STYLE_PROVIDER_PRIORITY_USER + 25,
            )
        self.connect("destroy", self._on_destroy)

        self._families = self._collect_families()
        self._build_ui()
        self._select_initial()
        self._update_sample_css()
        self.present()

    def _on_destroy(self, _w: Gtk.Widget) -> None:
        display = Gdk.Display.get_default()
        if display is not None:
            try:
                Gtk.StyleContext.remove_provider_for_display(display, self._preview_provider)
            except Exception:
                pass

    def _collect_families(self) -> list[str]:
        found: set[str] = set()
        try:
            pango_ctx = self.editor.get_pango_context()
            for fam in pango_ctx.list_families():
                name = fam.get_name()
                if name:
                    found.add(name)
        except Exception:
            pass
        found.add("Consolas")
        found.add("Monospace")
        return sorted(found, key=lambda s: s.lower())

    def _build_ui(self) -> None:
        i18n = self.editor.i18n

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        body.add_css_class("notepad-dialog-body")
        body.set_vexpand(True)
        self.client_box.append(body)

        cols = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        cols.set_vexpand(True)
        body.append(cols)

        # Column 1: Font Family
        fam_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        fam_col.set_hexpand(True)
        fam_lbl = Gtk.Label(label=i18n.t("font.family"), xalign=0.0)
        fam_lbl.add_css_class("notepad-dialog-label")
        fam_col.append(fam_lbl)

        self.entry_family = Gtk.Entry()
        self.entry_family.add_css_class("notepad-entry")
        self.entry_family.connect("changed", self._on_family_entry_changed)
        fam_col.append(self.entry_family)

        fam_scroll = Gtk.ScrolledWindow()
        fam_scroll.add_css_class("notepad-list-scroll")
        fam_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        fam_scroll.set_overlay_scrolling(False)
        fam_scroll.set_vexpand(True)
        fam_scroll.set_min_content_width(180)
        fam_scroll.set_min_content_height(145)

        self.list_family = Gtk.ListBox()
        self.list_family.add_css_class("notepad-font-list")
        self.list_family.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self._family_rows: list[tuple[str, Gtk.ListBoxRow]] = []
        for fam in self._families:
            row = Gtk.ListBoxRow()
            lbl = Gtk.Label(label=fam, xalign=0.0)
            lbl.set_ellipsize(Pango.EllipsizeMode.END)
            row.set_child(lbl)
            self.list_family.append(row)
            self._family_rows.append((fam, row))
        self.list_family.connect("row-selected", self._on_family_row_selected)
        fam_scroll.set_child(self.list_family)
        fam_col.append(fam_scroll)
        cols.append(fam_col)

        # Column 2: Font Style
        style_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        style_lbl = Gtk.Label(label=i18n.t("font.style"), xalign=0.0)
        style_lbl.add_css_class("notepad-dialog-label")
        style_col.append(style_lbl)

        self.entry_style = Gtk.Entry()
        self.entry_style.add_css_class("notepad-entry")
        self.entry_style.set_editable(False)
        self.entry_style.set_width_chars(13)
        style_col.append(self.entry_style)

        style_scroll = Gtk.ScrolledWindow()
        style_scroll.add_css_class("notepad-list-scroll")
        style_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        style_scroll.set_overlay_scrolling(False)
        style_scroll.set_vexpand(True)
        style_scroll.set_min_content_width(126)

        self.list_style = Gtk.ListBox()
        self.list_style.add_css_class("notepad-font-list")
        self.list_style.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self._style_rows: list[tuple[str, str, Gtk.ListBoxRow]] = []
        for key, i18n_key, _css_st, _css_wt in FONT_STYLE_DEFS:
            text = i18n.t(i18n_key)
            row = Gtk.ListBoxRow()
            lbl = Gtk.Label(label=text, xalign=0.0)
            row.set_child(lbl)
            self.list_style.append(row)
            self._style_rows.append((key, text, row))
        self.list_style.connect("row-selected", self._on_style_row_selected)
        style_scroll.set_child(self.list_style)
        style_col.append(style_scroll)
        cols.append(style_col)

        # Column 3: Size
        size_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        size_lbl = Gtk.Label(label=i18n.t("font.size"), xalign=0.0)
        size_lbl.add_css_class("notepad-dialog-label")
        size_col.append(size_lbl)

        self.entry_size = Gtk.Entry()
        self.entry_size.add_css_class("notepad-entry")
        self.entry_size.set_width_chars(6)
        self.entry_size.connect("changed", self._on_size_entry_changed)
        size_col.append(self.entry_size)

        size_scroll = Gtk.ScrolledWindow()
        size_scroll.add_css_class("notepad-list-scroll")
        size_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        size_scroll.set_overlay_scrolling(False)
        size_scroll.set_vexpand(True)
        size_scroll.set_min_content_width(68)

        self.list_size = Gtk.ListBox()
        self.list_size.add_css_class("notepad-font-list")
        self.list_size.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self._size_rows: list[tuple[int, Gtk.ListBoxRow]] = []
        for sz in CLASSIC_FONT_SIZES:
            row = Gtk.ListBoxRow()
            lbl = Gtk.Label(label=str(sz), xalign=0.0)
            row.set_child(lbl)
            self.list_size.append(row)
            self._size_rows.append((sz, row))
        self.list_size.connect("row-selected", self._on_size_row_selected)
        size_scroll.set_child(self.list_size)
        size_col.append(size_scroll)
        cols.append(size_col)

        # Live Sample Group Box
        sample_group = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        sample_group.add_css_class("notepad-group-box")

        sample_title = Gtk.Label(label=i18n.t("font.sample"), xalign=0.0)
        sample_title.add_css_class("notepad-group-title")
        sample_group.append(sample_title)

        sample_frame = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        sample_frame.add_css_class("notepad-sample-frame")
        sample_frame.set_hexpand(True)

        self.lbl_sample = Gtk.Label(label=i18n.t("font.sample_text"))
        self.lbl_sample.add_css_class("notepad-sample-text")
        self.lbl_sample.add_css_class(self._preview_class)
        self.lbl_sample.set_hexpand(True)
        self.lbl_sample.set_halign(Gtk.Align.CENTER)
        self.lbl_sample.set_valign(Gtk.Align.CENTER)
        self.lbl_sample.set_ellipsize(Pango.EllipsizeMode.END)
        sample_frame.append(self.lbl_sample)
        sample_group.append(sample_frame)
        body.append(sample_group)

        # Win7 Dialog Footer
        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        footer.add_css_class("aero7-dialog-footer")
        footer.set_halign(Gtk.Align.END)

        btn_ok = Gtk.Button(label=i18n.t("btn.ok"))
        btn_ok.add_css_class("aero7-win7-btn")
        btn_ok.add_css_class("primary")
        btn_ok.connect("clicked", lambda _b: self._apply_and_close())
        footer.append(btn_ok)

        btn_cancel = Gtk.Button(label=i18n.t("btn.cancel"))
        btn_cancel.add_css_class("aero7-win7-btn")
        btn_cancel.connect("clicked", lambda _b: self.close())
        footer.append(btn_cancel)
        self.client_box.append(footer)
        self.set_default_widget(btn_ok)

    def _select_initial(self) -> None:
        self._syncing = True
        try:
            self.entry_family.set_text(self._selected_family)
            for fam, row in self._family_rows:
                if fam.lower() == self._selected_family.lower():
                    self.list_family.select_row(row)
                    break

            for key, text, row in self._style_rows:
                if key == self._selected_style:
                    self.entry_style.set_text(text)
                    self.list_style.select_row(row)
                    break

            self.entry_size.set_text(str(self._selected_size))
            for sz, row in self._size_rows:
                if sz == self._selected_size:
                    self.list_size.select_row(row)
                    break
        finally:
            self._syncing = False

    def _on_family_entry_changed(self, entry: Gtk.Entry) -> None:
        if self._syncing:
            return
        query = entry.get_text().strip().lower()
        exact_row: Gtk.ListBoxRow | None = None
        for fam, row in self._family_rows:
            match = (not query) or (query in fam.lower())
            row.set_visible(match)
            if fam.lower() == query:
                exact_row = row
                self._selected_family = fam
        if exact_row is not None:
            self._syncing = True
            self.list_family.select_row(exact_row)
            self._syncing = False
            self._update_sample_css()

    def _on_family_row_selected(self, _lb: Gtk.ListBox, row: Gtk.ListBoxRow | None) -> None:
        if self._syncing or row is None:
            return
        for fam, r in self._family_rows:
            if r is row:
                self._selected_family = fam
                self._syncing = True
                self.entry_family.set_text(fam)
                self._syncing = False
                self._update_sample_css()
                break

    def _on_style_row_selected(self, _lb: Gtk.ListBox, row: Gtk.ListBoxRow | None) -> None:
        if self._syncing or row is None:
            return
        for key, text, r in self._style_rows:
            if r is row:
                self._selected_style = key
                self._syncing = True
                self.entry_style.set_text(text)
                self._syncing = False
                self._update_sample_css()
                break

    def _on_size_entry_changed(self, entry: Gtk.Entry) -> None:
        if self._syncing:
            return
        raw = entry.get_text().strip()
        try:
            val = int(raw)
        except ValueError:
            return
        if 6 <= val <= 96:
            self._selected_size = val
            self._syncing = True
            matched = False
            for sz, row in self._size_rows:
                if sz == val:
                    self.list_size.select_row(row)
                    matched = True
                    break
            if not matched:
                self.list_size.unselect_all()
            self._syncing = False
            self._update_sample_css()

    def _on_size_row_selected(self, _lb: Gtk.ListBox, row: Gtk.ListBoxRow | None) -> None:
        if self._syncing or row is None:
            return
        for sz, r in self._size_rows:
            if r is row:
                self._selected_size = sz
                self._syncing = True
                self.entry_size.set_text(str(sz))
                self._syncing = False
                self._update_sample_css()
                break

    def _update_sample_css(self) -> None:
        css_family = format_css_font_family(self._selected_family)
        css_style, css_weight = style_key_to_css(self._selected_style)
        preview_pt = min(self._selected_size, 32)
        css = (
            f"label.{self._preview_class} {{\n"
            f"  font-family: {css_family};\n"
            f"  font-style: {css_style};\n"
            f"  font-weight: {css_weight};\n"
            f"  font-size: {preview_pt}pt;\n"
            f"}}\n"
        )
        load_css_string(self._preview_provider, css)

    def _apply_and_close(self) -> None:
        raw_sz = self.entry_size.get_text().strip()
        try:
            parsed = int(raw_sz)
            if 6 <= parsed <= 96:
                self._selected_size = parsed
        except ValueError:
            pass
        self.editor.apply_font(
            self._selected_family,
            self._selected_style,
            self._selected_size,
            persist=True,
        )
        self.close()


class Aero7AboutDialog(Aero7DialogWindow):
    """Authentic Windows 7 About Aero7 Notepad Dialog."""

    def __init__(self, editor: Aero7NotepadWindow) -> None:
        i18n = editor.i18n
        super().__init__(
            editor,
            title=i18n.t("about.title"),
            icon_name=APP_ICON,
            width=420,
            modal=True,
        )

        banner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        banner.add_css_class("notepad-about-banner")

        icon = make_color_icon(APP_ICON, 48, "aero7-app-icon")
        icon.set_valign(Gtk.Align.CENTER)
        banner.append(icon)

        title_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        title_col.set_valign(Gtk.Align.CENTER)

        heading = Gtk.Label(label=i18n.t("about.heading"), xalign=0.0)
        heading.add_css_class("notepad-dialog-heading")
        title_col.append(heading)

        ver = Gtk.Label(label=i18n.t("about.version"), xalign=0.0)
        ver.add_css_class("notepad-dialog-sub")
        title_col.append(ver)
        banner.append(title_col)
        self.client_box.append(banner)

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        body.add_css_class("notepad-dialog-body")
        desc = Gtk.Label(label=i18n.t("about.desc"), xalign=0.0)
        desc.add_css_class("notepad-dialog-label")
        desc.set_wrap(True)
        desc.set_max_width_chars(48)
        body.append(desc)
        self.client_box.append(body)

        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        footer.add_css_class("aero7-dialog-footer")
        footer.set_halign(Gtk.Align.END)

        ok_btn = Gtk.Button(label=i18n.t("btn.ok"))
        ok_btn.add_css_class("aero7-win7-btn")
        ok_btn.add_css_class("primary")
        ok_btn.connect("clicked", lambda _b: self.close())
        footer.append(ok_btn)
        self.client_box.append(footer)

        self.set_default_widget(ok_btn)
        self.present()
        ok_btn.grab_focus()


# ---------------------------------------------------------------------------
# Main Aero7 Notepad Window
# ---------------------------------------------------------------------------


class Aero7NotepadWindow(Aero7AppWindow):
    """1:1 Windows 7 Ultimate notepad.exe window."""

    def __init__(self, app: Gtk.Application, initial_path: Path | None = None) -> None:
        global _WIN_COUNTER
        _WIN_COUNTER += 1
        self._win_id = _WIN_COUNTER

        super().__init__(
            app,
            title="Untitled - Notepad",
            icon_name=APP_ICON,
            width=860,
            height=580,
            show_min=True,
            show_max=True,
            white_client=True,
            extra_css=CSS_PATH,
        )
        self.add_css_class("aero7-notepad-window")

        self.i18n = BaseI18n(STRINGS, self.gsettings)
        self._prefs = load_prefs()

        self.current_path: Path | None = None
        self.encoding: str = "UTF-8"
        self.line_ending: str = "LF"
        self.word_wrap: bool = bool(self._prefs["word_wrap"])
        self.show_statusbar: bool = bool(self._prefs["show_statusbar"])
        self.font_family: str = str(self._prefs["font_family"])
        self.font_style: str = str(self._prefs["font_style"])
        self.font_size: int = int(self._prefs["font_size"])
        self.zoom_percent: int = 100

        # Shared Find & Replace state
        self.find_text: str = ""
        self.replace_text: str = ""
        self.match_case: bool = False
        self.find_down: bool = True
        self._find_dialog: Aero7FindDialog | None = None
        self._replace_dialog: Aero7ReplaceDialog | None = None
        self._force_close: bool = False
        self._open_menu_btn: Gtk.Button | None = None

        # Session print settings persistence
        self._print_settings: Gtk.PrintSettings | None = None
        self._page_setup: Gtk.PageSetup | None = None

        # Large-file (>2 MiB) async loading & read-only protection state
        self._load_gen: int = 0
        self._loading_active: bool = False
        self._loading_name: str = ""
        self._loading_size: int = 0
        self._chunk_idle_id: int = 0
        self._pulse_timer_id: int = 0
        self._read_only: bool = False
        self._large_file_mode: bool = False
        self._large_file_size: int = 0
        self._large_wrap_auto_off: bool = False

        # Per-window live CSS provider for Font & Zoom
        self._view_css_class = f"notepad-view-{self._win_id}"
        self._font_provider = Gtk.CssProvider()
        display = Gdk.Display.get_default()
        if display is not None:
            Gtk.StyleContext.add_provider_for_display(
                display,
                self._font_provider,
                Gtk.STYLE_PROVIDER_PRIORITY_USER + 20,
            )

        self._build_menubar()
        self._build_large_file_banner()
        self._build_editor()
        self._build_statusbar()
        self._setup_shortcuts()
        self._setup_drop_target()

        self.apply_font(self.font_family, self.font_style, self.font_size, persist=False)
        self._apply_word_wrap()
        self.statusbar.set_visible(self.show_statusbar)

        self._lang_handler_id: int | None = None
        if self.gsettings is not None:
            try:
                self._lang_handler_id = self.gsettings.connect(
                    "changed::theme-language",
                    self._on_theme_language_changed,
                )
            except Exception:
                self._lang_handler_id = None

        self.connect("close-request", self._on_close_request)
        self.connect("destroy", self._on_window_destroy)

        if initial_path is not None:
            if initial_path.is_file():
                self.load_file(initial_path)
            else:
                self.current_path = initial_path

        self._update_title()
        self._update_status_all()
        self.text_view.grab_focus()

    # ------------------------------------------------------------------
    # UI Construction
    # ------------------------------------------------------------------

    def _build_menubar(self) -> None:
        self.menubar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        self.menubar.add_css_class("aero7-menubar")
        self.menubar.add_css_class("notepad-menubar")

        self._menu_btns: dict[str, Gtk.Button] = {}
        menu_specs = [
            ("file", "menu.file", self._open_file_menu),
            ("edit", "menu.edit", self._open_edit_menu),
            ("format", "menu.format", self._open_format_menu),
            ("view", "menu.view", self._open_view_menu),
            ("help", "menu.help", self._open_help_menu),
        ]
        for key, i18n_key, handler in menu_specs:
            btn = Gtk.Button(label=self.i18n.t(i18n_key))
            btn.add_css_class("aero7-menu-btn")
            btn.connect("clicked", lambda b, fn=handler: fn(b))
            self.menubar.append(btn)
            self._menu_btns[key] = btn

        self.client_box.append(self.menubar)

    def _build_large_file_banner(self) -> None:
        """Win7 notification/progress banner for >2 MiB async loading and read-only advisory."""
        self.info_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.info_bar.add_css_class("notepad-infobar")
        self.info_bar.set_visible(False)

        self.info_icon = make_color_icon("dialog-information", 16, "aero7-app-icon")
        self.info_icon.set_valign(Gtk.Align.CENTER)
        self.info_bar.append(self.info_icon)

        self.info_lbl = Gtk.Label(xalign=0.0)
        self.info_lbl.add_css_class("notepad-infobar-label")
        self.info_lbl.set_ellipsize(Pango.EllipsizeMode.END)
        self.info_lbl.set_hexpand(True)
        self.info_bar.append(self.info_lbl)

        self.load_progress = Gtk.ProgressBar()
        self.load_progress.add_css_class("notepad-load-progress")
        self.load_progress.set_size_request(140, 12)
        self.load_progress.set_valign(Gtk.Align.CENTER)
        self.load_progress.set_visible(False)
        self.info_bar.append(self.load_progress)

        self.btn_info_enable_edit = Gtk.Button(label=self.i18n.t("large.enable_edit"))
        self.btn_info_enable_edit.add_css_class("aero7-win7-btn")
        self.btn_info_enable_edit.add_css_class("notepad-infobar-btn")
        self.btn_info_enable_edit.connect("clicked", lambda _b: self._enable_editing_from_banner())
        self.btn_info_enable_edit.set_visible(False)
        self.info_bar.append(self.btn_info_enable_edit)

        self.btn_info_cancel = Gtk.Button(label=self.i18n.t("btn.cancel"))
        self.btn_info_cancel.add_css_class("aero7-win7-btn")
        self.btn_info_cancel.add_css_class("notepad-infobar-btn")
        self.btn_info_cancel.connect("clicked", lambda _b: self._cancel_active_load(restore_empty=True))
        self.btn_info_cancel.set_visible(False)
        self.info_bar.append(self.btn_info_cancel)

        self.btn_info_dismiss = Gtk.Button(label="\u00d7")
        self.btn_info_dismiss.add_css_class("notepad-infobar-close")
        self.btn_info_dismiss.set_tooltip_text(self.i18n.t("large.dismiss"))
        self.btn_info_dismiss.connect("clicked", lambda _b: self.info_bar.set_visible(False))
        self.btn_info_dismiss.set_visible(False)
        self.info_bar.append(self.btn_info_dismiss)

        self.client_box.append(self.info_bar)

    def _build_editor(self) -> None:
        self.buffer = Gtk.TextBuffer(enable_undo=True)
        self.buffer.connect("modified-changed", lambda _buf: self._update_title())
        self.buffer.connect("changed", lambda _buf: self._update_status_cursor())
        self.buffer.connect("notify::cursor-position", lambda _buf, _ps: self._update_status_cursor())
        self.buffer.connect("mark-set", lambda _buf, _it, _mk: self._update_status_cursor())

        self.text_view = Gtk.TextView.new_with_buffer(self.buffer)
        self.text_view.add_css_class("notepad-editor")
        self.text_view.add_css_class(self._view_css_class)
        self.text_view.set_left_margin(2)
        self.text_view.set_right_margin(2)
        self.text_view.set_top_margin(1)
        self.text_view.set_bottom_margin(1)
        self.text_view.set_hexpand(True)
        self.text_view.set_vexpand(True)

        scroll_ctrl = Gtk.EventControllerScroll.new(Gtk.EventControllerScrollFlags.VERTICAL)
        scroll_ctrl.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        scroll_ctrl.connect("scroll", self._on_editor_scroll)
        self.text_view.add_controller(scroll_ctrl)

        self.scrolled = Gtk.ScrolledWindow()
        self.scrolled.add_css_class("notepad-scroll")
        self.scrolled.set_overlay_scrolling(False)
        self.scrolled.set_hexpand(True)
        self.scrolled.set_vexpand(True)
        self.scrolled.set_child(self.text_view)
        self.client_box.append(self.scrolled)

    def _build_statusbar(self) -> None:
        self.statusbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        self.statusbar.add_css_class("aero7-statusbar")
        self.statusbar.add_css_class("notepad-statusbar")

        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        self.statusbar.append(spacer)

        self.lbl_cursor = Gtk.Label(label="Ln 1, Col 1", xalign=0.0)
        self.lbl_cursor.add_css_class("notepad-status-cell")
        self.lbl_cursor.set_width_chars(16)
        self.statusbar.append(self.lbl_cursor)

        self.lbl_zoom = Gtk.Label(label="100%", xalign=0.0)
        self.lbl_zoom.add_css_class("notepad-status-cell")
        self.lbl_zoom.set_width_chars(6)
        self.statusbar.append(self.lbl_zoom)

        self.lbl_eol = Gtk.Label(label="Unix (LF)", xalign=0.0)
        self.lbl_eol.add_css_class("notepad-status-cell")
        self.lbl_eol.add_css_class("clickable")
        self.lbl_eol.set_width_chars(15)
        eol_click = Gtk.GestureClick()
        eol_click.connect("released", lambda _g, _n, _x, _y: self._open_eol_menu(self.lbl_eol))
        self.lbl_eol.add_controller(eol_click)
        self.statusbar.append(self.lbl_eol)

        self.lbl_encoding = Gtk.Label(label="UTF-8", xalign=0.0)
        self.lbl_encoding.add_css_class("notepad-status-cell")
        self.lbl_encoding.add_css_class("clickable")
        self.lbl_encoding.set_width_chars(11)
        enc_click = Gtk.GestureClick()
        enc_click.connect("released", lambda _g, _n, _x, _y: self._open_encoding_menu(self.lbl_encoding))
        self.lbl_encoding.add_controller(enc_click)
        self.statusbar.append(self.lbl_encoding)

        self.client_box.append(self.statusbar)

    def _setup_shortcuts(self) -> None:
        key_ctrl = Gtk.EventControllerKey()
        key_ctrl.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        key_ctrl.connect("key-pressed", self._on_key_pressed)
        self.add_controller(key_ctrl)

    def _setup_drop_target(self) -> None:
        drop = Gtk.DropTarget.new(Gio.File, Gdk.DragAction.COPY)
        drop.set_gtypes([Gdk.FileList, Gio.File])
        drop.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        drop.connect("drop", self._on_file_drop)
        self.text_view.add_controller(drop)

    # ------------------------------------------------------------------
    # Popover Menu Helpers
    # ------------------------------------------------------------------

    def _begin_menu(self, anchor: Gtk.Widget) -> tuple[Gtk.Popover, Gtk.Box]:
        if self._open_menu_btn is not None:
            self._open_menu_btn.remove_css_class("menu-open")
            self._open_menu_btn = None

        pop = self.make_popover(anchor)
        pop.set_position(Gtk.PositionType.BOTTOM)
        pop.set_halign(Gtk.Align.START)

        if isinstance(anchor, Gtk.Button) and anchor.has_css_class("aero7-menu-btn"):
            anchor.add_css_class("menu-open")
            self._open_menu_btn = anchor

            def _on_closed(_p: Gtk.Popover, btn: Gtk.Button = anchor) -> None:
                btn.remove_css_class("menu-open")
                if self._open_menu_btn is btn:
                    self._open_menu_btn = None

            pop.connect("closed", _on_closed)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        pop.set_child(box)
        return pop, box

    def _add_menu_item(
        self,
        box: Gtk.Box,
        label: str,
        callback: Callable[[], Any],
        pop: Gtk.Popover,
        shortcut: str = "",
        checked: bool | None = None,
        sensitive: bool = True,
    ) -> None:
        btn = Gtk.Button()
        btn.add_css_class("aero7-menu-row")
        btn.set_sensitive(sensitive)

        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        prefix = ""
        if checked is True:
            prefix = "\u2713 "
        elif checked is False:
            prefix = "   "
        lbl = Gtk.Label(label=f"{prefix}{label}", xalign=0.0)
        lbl.set_hexpand(True)
        row.append(lbl)

        if shortcut:
            sl = Gtk.Label(label=shortcut, xalign=1.0)
            sl.add_css_class("aero7-menu-shortcut")
            row.append(sl)

        btn.set_child(row)
        if sensitive:
            btn.connect("clicked", lambda _b: (pop.popdown(), callback()))
        box.append(btn)

    def _add_menu_sep(self, box: Gtk.Box) -> None:
        sep = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
        sep.add_css_class("notepad-menu-sep")
        box.append(sep)

    def _open_file_menu(self, anchor: Gtk.Widget) -> None:
        pop, box = self._begin_menu(anchor)
        t = self.i18n.t
        can_save = (not self._loading_active) and (not self._read_only)
        can_act = not self._loading_active
        self._add_menu_item(box, t("file.new"), self.action_new, pop, "Ctrl+N")
        self._add_menu_item(box, t("file.new_window"), self.action_new_window, pop, "Ctrl+Shift+N")
        self._add_menu_item(box, t("file.open"), self.action_open, pop, "Ctrl+O")
        self._add_menu_item(box, t("file.save"), self.action_save, pop, "Ctrl+S", sensitive=can_save)
        self._add_menu_item(box, t("file.save_as"), self.action_save_as, pop, "Ctrl+Shift+S", sensitive=can_act)
        self._add_menu_sep(box)
        self._add_menu_item(box, t("file.page_setup"), self.action_page_setup, pop, sensitive=can_act)
        self._add_menu_item(box, t("file.print"), self.action_print, pop, "Ctrl+P", sensitive=can_act)
        self._add_menu_sep(box)
        self._add_menu_item(box, t("file.exit"), self.close, pop, "Ctrl+Q")
        pop.popup()

    def _open_edit_menu(self, anchor: Gtk.Widget) -> None:
        pop, box = self._begin_menu(anchor)
        t = self.i18n.t
        editable = (not self._loading_active) and (not self._read_only)
        can_undo = editable and self.buffer.get_can_undo()
        can_redo = editable and self.buffer.get_can_redo()
        has_sel = self.buffer.get_has_selection()
        has_text = (not self._loading_active) and (self.buffer.get_char_count() > 0)

        self._add_menu_item(box, t("edit.undo"), self.action_undo, pop, "Ctrl+Z", sensitive=can_undo)
        self._add_menu_item(box, t("edit.redo"), self.action_redo, pop, "Ctrl+Y", sensitive=can_redo)
        self._add_menu_sep(box)
        self._add_menu_item(box, t("edit.cut"), self.action_cut, pop, "Ctrl+X", sensitive=(editable and has_sel))
        self._add_menu_item(box, t("edit.copy"), self.action_copy, pop, "Ctrl+C", sensitive=has_sel)
        self._add_menu_item(box, t("edit.paste"), self.action_paste, pop, "Ctrl+V", sensitive=editable)
        self._add_menu_item(box, t("edit.delete"), self.action_delete, pop, "Del", sensitive=(editable and has_sel))
        self._add_menu_sep(box)
        self._add_menu_item(box, t("edit.find"), self.action_find, pop, "Ctrl+F", sensitive=has_text)
        self._add_menu_item(box, t("edit.find_next"), self.action_find_next, pop, "F3", sensitive=has_text)
        self._add_menu_item(box, t("edit.replace"), self.action_replace, pop, "Ctrl+H", sensitive=editable)
        self._add_menu_item(box, t("edit.goto"), self.action_goto, pop, "Ctrl+G", sensitive=(not self._loading_active))
        self._add_menu_sep(box)
        self._add_menu_item(box, t("edit.select_all"), self.action_select_all, pop, "Ctrl+A", sensitive=(not self._loading_active))
        self._add_menu_item(box, t("edit.time_date"), self.action_time_date, pop, "F5", sensitive=editable)
        pop.popup()

    def _open_format_menu(self, anchor: Gtk.Widget) -> None:
        pop, box = self._begin_menu(anchor)
        t = self.i18n.t
        self._add_menu_item(
            box,
            t("format.word_wrap"),
            self.action_toggle_word_wrap,
            pop,
            checked=self.word_wrap,
        )
        self._add_menu_item(box, t("format.font"), self.action_font, pop)
        pop.popup()

    def _open_view_menu(self, anchor: Gtk.Widget) -> None:
        pop, box = self._begin_menu(anchor)
        t = self.i18n.t
        self._add_menu_item(
            box,
            t("view.zoom_in"),
            self.zoom_in,
            pop,
            "Ctrl+Plus",
            sensitive=self.zoom_percent < ZOOM_MAX,
        )
        self._add_menu_item(
            box,
            t("view.zoom_out"),
            self.zoom_out,
            pop,
            "Ctrl+Minus",
            sensitive=self.zoom_percent > ZOOM_MIN,
        )
        self._add_menu_item(
            box,
            t("view.zoom_reset"),
            self.zoom_reset,
            pop,
            "Ctrl+0",
            sensitive=self.zoom_percent != 100,
        )
        self._add_menu_sep(box)
        self._add_menu_item(
            box,
            t("view.status_bar"),
            self.action_toggle_statusbar,
            pop,
            checked=self.show_statusbar,
        )
        pop.popup()

    def _open_help_menu(self, anchor: Gtk.Widget) -> None:
        pop, box = self._begin_menu(anchor)
        self._add_menu_item(box, self.i18n.t("help.about"), self.action_about, pop)
        pop.popup()

    def _open_eol_menu(self, anchor: Gtk.Widget) -> None:
        pop, box = self._begin_menu(anchor)
        pop.set_position(Gtk.PositionType.TOP)
        for code, key in (("LF", "status.eol_lf"), ("CRLF", "status.eol_crlf")):
            self._add_menu_item(
                box,
                self.i18n.t(key),
                lambda c=code: self._set_line_ending(c),
                pop,
                checked=(self.line_ending == code),
            )
        pop.popup()

    def _open_encoding_menu(self, anchor: Gtk.Widget) -> None:
        pop, box = self._begin_menu(anchor)
        pop.set_position(Gtk.PositionType.TOP)
        for enc in STATUS_ENCODINGS:
            self._add_menu_item(
                box,
                enc,
                lambda e=enc: self._set_encoding(e),
                pop,
                checked=(self.encoding == enc),
            )
        pop.popup()

    # ------------------------------------------------------------------
    # Keyboard, Scroll & Drag-and-Drop Handlers
    # ------------------------------------------------------------------

    def _on_key_pressed(
        self,
        _ctrl: Gtk.EventControllerKey,
        keyval: int,
        _keycode: int,
        state: Gdk.ModifierType,
    ) -> bool:
        mods = state & (
            Gdk.ModifierType.CONTROL_MASK
            | Gdk.ModifierType.SHIFT_MASK
            | Gdk.ModifierType.ALT_MASK
        )
        ctrl = bool(mods & Gdk.ModifierType.CONTROL_MASK)
        shift = bool(mods & Gdk.ModifierType.SHIFT_MASK)
        alt = bool(mods & Gdk.ModifierType.ALT_MASK)
        key = Gdk.keyval_to_lower(keyval)

        if not ctrl and not alt:
            if keyval == Gdk.KEY_F3:
                self.action_find_next(reverse=shift)
                return True
            if keyval == Gdk.KEY_F5 and not shift:
                self.action_time_date()
                return True

        if alt and not ctrl and not shift:
            alt_map = {
                Gdk.KEY_f: ("file", self._open_file_menu),
                Gdk.KEY_e: ("edit", self._open_edit_menu),
                Gdk.KEY_o: ("format", self._open_format_menu),
                Gdk.KEY_v: ("view", self._open_view_menu),
                Gdk.KEY_h: ("help", self._open_help_menu),
            }
            if key in alt_map:
                mkey, fn = alt_map[key]
                fn(self._menu_btns[mkey])
                return True

        if ctrl and not alt:
            if keyval in (Gdk.KEY_plus, Gdk.KEY_equal, Gdk.KEY_KP_Add):
                self.zoom_in()
                return True
            if keyval in (Gdk.KEY_minus, Gdk.KEY_underscore, Gdk.KEY_KP_Subtract):
                self.zoom_out()
                return True
            if not shift and keyval in (Gdk.KEY_0, Gdk.KEY_KP_0):
                self.zoom_reset()
                return True

            if shift:
                if key == Gdk.KEY_n:
                    self.action_new_window()
                    return True
                if key == Gdk.KEY_s:
                    self.action_save_as()
                    return True
                if key == Gdk.KEY_z:
                    self.action_redo()
                    return True
            else:
                if key == Gdk.KEY_n:
                    self.action_new()
                    return True
                if key == Gdk.KEY_o:
                    self.action_open()
                    return True
                if key == Gdk.KEY_s:
                    self.action_save()
                    return True
                if key == Gdk.KEY_p:
                    self.action_print()
                    return True
                if key == Gdk.KEY_q:
                    self.close()
                    return True
                if key == Gdk.KEY_y:
                    self.action_redo()
                    return True
                if key == Gdk.KEY_f:
                    self.action_find()
                    return True
                if key == Gdk.KEY_h:
                    self.action_replace()
                    return True
                if key == Gdk.KEY_g:
                    self.action_goto()
                    return True

        return False

    def _on_editor_scroll(
        self,
        ctrl: Gtk.EventControllerScroll,
        _dx: float,
        dy: float,
    ) -> bool:
        state = ctrl.get_current_event_state()
        if state & Gdk.ModifierType.CONTROL_MASK:
            if dy < 0:
                self.zoom_in()
            elif dy > 0:
                self.zoom_out()
            return True
        return False

    def _on_file_drop(
        self,
        _target: Gtk.DropTarget,
        value: Any,
        _x: float,
        _y: float,
    ) -> bool:
        gfile: Gio.File | None = None
        if isinstance(value, Gio.File):
            gfile = value
        elif isinstance(value, Gdk.FileList):
            files = value.get_files()
            if files:
                gfile = files[0]
        if gfile is None:
            return False

        local_path = gfile.get_path()
        if not local_path:
            return False
        path = Path(local_path)
        if not path.is_file():
            return False

        self._confirm_unsaved(lambda p=path: self.load_file(p))
        return True

    # ------------------------------------------------------------------
    # Document & File Operations
    # ------------------------------------------------------------------

    def _display_doc_name(self) -> str:
        if self.current_path is not None:
            return self.current_path.name
        return self.i18n.t("doc.untitled")

    def _update_title(self) -> None:
        star = "*" if self.buffer.get_modified() else ""
        ro = f" {self.i18n.t('title.read_only')}" if self._read_only and not self._loading_active else ""
        title = f"{star}{self._display_doc_name()}{ro} - {self.i18n.t('app.title')}"
        self.set_aero_title(title)

    def _set_read_only(self, read_only: bool) -> None:
        self._read_only = read_only
        self.text_view.set_editable(not read_only)
        self._update_title()

    def _enable_editing_from_banner(self) -> None:
        self._set_read_only(False)
        self.info_bar.set_visible(False)
        self.text_view.grab_focus()

    def _show_loading_banner(self, name: str, size: int) -> None:
        self.info_bar.remove_css_class("advisory")
        self.info_bar.add_css_class("loading")
        self.info_lbl.set_text(self.i18n.t("large.loading", name=name, size=_format_file_size(size)))
        self.load_progress.set_fraction(0.0)
        self.load_progress.set_visible(True)
        self.btn_info_enable_edit.set_visible(False)
        self.btn_info_cancel.set_label(self.i18n.t("btn.cancel"))
        self.btn_info_cancel.set_visible(True)
        self.btn_info_dismiss.set_visible(False)
        self.info_bar.set_visible(True)

    def _show_large_advisory_banner(self) -> None:
        self.info_bar.remove_css_class("loading")
        self.info_bar.add_css_class("advisory")
        size_txt = _format_file_size(self._large_file_size)
        msg_key = "large.banner_wrap_off" if self._large_wrap_auto_off else "large.banner_readonly"
        self.info_lbl.set_text(self.i18n.t(msg_key, size=size_txt))
        self.load_progress.set_visible(False)
        self.btn_info_enable_edit.set_label(self.i18n.t("large.enable_edit"))
        self.btn_info_enable_edit.set_visible(self._read_only)
        self.btn_info_cancel.set_visible(False)
        self.btn_info_dismiss.set_tooltip_text(self.i18n.t("large.dismiss"))
        self.btn_info_dismiss.set_visible(True)
        self.info_bar.set_visible(True)

    def _cancel_active_load(self, restore_empty: bool = False) -> None:
        self._load_gen += 1
        if self._chunk_idle_id:
            try:
                GLib.source_remove(self._chunk_idle_id)
            except Exception:
                pass
            self._chunk_idle_id = 0
        if self._pulse_timer_id:
            try:
                GLib.source_remove(self._pulse_timer_id)
            except Exception:
                pass
            self._pulse_timer_id = 0
        was_loading = self._loading_active
        self._loading_active = False
        self._loading_name = ""
        self._loading_size = 0
        self.buffer.set_enable_undo(True)
        if restore_empty and was_loading:
            self._reset_document()

    def _confirm_unsaved(self, on_proceed: Callable[[], None]) -> None:
        if not self.buffer.get_modified():
            on_proceed()
            return
        show_save_changes_dialog(
            self,
            self.i18n,
            self._display_doc_name(),
            on_save=lambda: self.action_save(on_saved=on_proceed),
            on_dont_save=on_proceed,
        )

    def action_new(self) -> None:
        self._confirm_unsaved(self._reset_document)

    def _reset_document(self) -> None:
        self._cancel_active_load(restore_empty=False)
        self._large_file_mode = False
        self._large_file_size = 0
        self._large_wrap_auto_off = False
        self.info_bar.set_visible(False)
        self.word_wrap = bool(self._prefs["word_wrap"])
        self._apply_word_wrap()
        self._set_read_only(False)
        self.buffer.begin_irreversible_action()
        self.buffer.set_text("")
        self.buffer.end_irreversible_action()
        self.buffer.set_modified(False)
        self.current_path = None
        self.encoding = "UTF-8"
        self.line_ending = "LF"
        self._update_title()
        self._update_status_all()
        self.text_view.grab_focus()

    def action_new_window(self) -> None:
        app = self.get_application()
        if app is not None:
            win = Aero7NotepadWindow(app)
            win.present()

    def _make_file_filters(self) -> tuple[Gio.ListStore, Gtk.FileFilter]:
        store = Gio.ListStore.new(Gtk.FileFilter)

        f_all = Gtk.FileFilter()
        f_all.set_name(self.i18n.t("filter.all"))
        f_all.add_pattern("*")
        store.append(f_all)

        f_txt = Gtk.FileFilter()
        f_txt.set_name(self.i18n.t("filter.txt"))
        f_txt.add_pattern("*.txt")
        f_txt.add_mime_type("text/plain")
        store.append(f_txt)

        return store, f_all

    def action_open(self) -> None:
        self._confirm_unsaved(self._open_file_dialog)

    def _open_file_dialog(self) -> None:
        dlg = Gtk.FileDialog()
        dlg.set_title(self.i18n.t("dlg.open_title"))
        dlg.set_modal(True)
        filters, default_filter = self._make_file_filters()
        dlg.set_filters(filters)
        dlg.set_default_filter(default_filter)
        if self.current_path is not None and self.current_path.parent.is_dir():
            dlg.set_initial_folder(Gio.File.new_for_path(str(self.current_path.parent)))

        def _done(source: Gtk.FileDialog, res: Gio.AsyncResult) -> None:
            try:
                gfile = source.open_finish(res)
            except GLib.Error:
                return
            if gfile is None:
                return
            local_path = gfile.get_path()
            if local_path:
                self.load_file(Path(local_path))

        dlg.open(self, None, _done)

    def load_file(self, path: Path) -> None:
        try:
            st = path.stat()
        except OSError as exc:
            show_info_dialog(
                self,
                self.i18n,
                self.i18n.t("app.title"),
                self.i18n.t("err.open_failed", error=str(exc)),
                icon_name="dialog-error",
            )
            return

        if st.st_size > LARGE_FILE_THRESHOLD:
            self._load_large_file_async(path, st.st_size)
            return

        self._cancel_active_load(restore_empty=False)
        try:
            raw = path.read_bytes()
        except OSError as exc:
            show_info_dialog(
                self,
                self.i18n,
                self.i18n.t("app.title"),
                self.i18n.t("err.open_failed", error=str(exc)),
                icon_name="dialog-error",
            )
            return

        text, encoding = detect_and_decode(raw, prefer_ja=(self.i18n.lang == "ja"))
        eol = detect_line_ending(text)
        normalized = normalize_to_lf(text)

        self._large_file_mode = False
        self._large_file_size = 0
        self._large_wrap_auto_off = False
        self.info_bar.set_visible(False)
        self._set_read_only(False)

        self.buffer.begin_irreversible_action()
        self.buffer.set_text(normalized)
        self.buffer.end_irreversible_action()
        self.buffer.place_cursor(self.buffer.get_start_iter())
        self.buffer.set_modified(False)

        self.current_path = path
        self.encoding = encoding
        self.line_ending = eol
        self._update_title()
        self._update_status_all()
        self.text_view.grab_focus()

    def _load_large_file_async(self, path: Path, file_size: int) -> None:
        """Decode >2 MiB files in a background thread and insert chunks asynchronously."""
        self._cancel_active_load(restore_empty=False)
        gen = self._load_gen
        prefer_ja = self.i18n.lang == "ja"
        auto_disabled_wrap = self.word_wrap
        if auto_disabled_wrap:
            # Disable wrap temporarily before chunk insertion to avoid O(N) layout stalls
            self.word_wrap = False
            self._apply_word_wrap()

        self._loading_active = True
        self._loading_name = path.name
        self._loading_size = file_size
        self._set_read_only(True)

        self.buffer.set_enable_undo(False)
        self.buffer.set_text("")
        self.buffer.set_modified(False)
        self._show_loading_banner(path.name, file_size)

        def _pulse() -> bool:
            if not self._loading_active or gen != self._load_gen:
                self._pulse_timer_id = 0
                return False
            self.load_progress.pulse()
            return True

        self._pulse_timer_id = GLib.timeout_add(80, _pulse)

        def _worker() -> None:
            try:
                raw = path.read_bytes()
                if gen != self._load_gen:
                    return
                text, encoding = detect_and_decode(raw, prefer_ja=prefer_ja)
                if gen != self._load_gen:
                    return
                eol = detect_line_ending(text)
                normalized = normalize_to_lf(text)
                if gen != self._load_gen:
                    return
                GLib.idle_add(
                    self._begin_chunked_insert,
                    gen,
                    path,
                    file_size,
                    normalized,
                    encoding,
                    eol,
                    auto_disabled_wrap,
                )
            except Exception as exc:
                GLib.idle_add(self._on_async_load_error, gen, str(exc))

        threading.Thread(target=_worker, name="aero7-notepad-loader", daemon=True).start()

    def _on_async_load_error(self, gen: int, error_msg: str) -> bool:
        if gen != self._load_gen:
            return False
        self._cancel_active_load(restore_empty=True)
        show_info_dialog(
            self,
            self.i18n,
            self.i18n.t("app.title"),
            self.i18n.t("err.open_failed", error=error_msg),
            icon_name="dialog-error",
        )
        return False

    def _begin_chunked_insert(
        self,
        gen: int,
        path: Path,
        file_size: int,
        normalized: str,
        encoding: str,
        eol: str,
        auto_disabled_wrap: bool,
    ) -> bool:
        if gen != self._load_gen:
            return False
        if self._pulse_timer_id:
            try:
                GLib.source_remove(self._pulse_timer_id)
            except Exception:
                pass
            self._pulse_timer_id = 0

        total_len = len(normalized)
        offset = [0]

        def _insert_slice() -> bool:
            if gen != self._load_gen:
                self._chunk_idle_id = 0
                return False
            start = offset[0]
            if start >= total_len:
                self._chunk_idle_id = 0
                self._finish_large_file_load(path, file_size, encoding, eol, auto_disabled_wrap)
                return False

            end = min(total_len, start + INSERT_CHUNK_CHARS)
            if end < total_len:
                nl = normalized.find("\n", end, min(total_len, end + 4096))
                if nl != -1:
                    end = nl + 1

            chunk = normalized[start:end]
            end_iter = self.buffer.get_end_iter()
            self.buffer.insert(end_iter, chunk)
            offset[0] = end

            frac = min(1.0, float(end) / max(1.0, float(total_len)))
            pct = int(round(frac * 100.0))
            self.load_progress.set_fraction(frac)
            self.info_lbl.set_text(self.i18n.t("large.inserting", name=path.name, pct=pct))

            if end >= total_len:
                self._chunk_idle_id = 0
                self._finish_large_file_load(path, file_size, encoding, eol, auto_disabled_wrap)
                return False
            return True

        self._chunk_idle_id = GLib.idle_add(_insert_slice)
        return False

    def _finish_large_file_load(
        self,
        path: Path,
        file_size: int,
        encoding: str,
        eol: str,
        auto_disabled_wrap: bool,
    ) -> None:
        self._loading_active = False
        self._loading_name = ""
        self._loading_size = 0
        self.buffer.set_enable_undo(True)
        self.buffer.place_cursor(self.buffer.get_start_iter())
        self.buffer.set_modified(False)

        self.current_path = path
        self.encoding = encoding
        self.line_ending = eol
        self._large_file_mode = True
        self._large_file_size = file_size
        self._large_wrap_auto_off = auto_disabled_wrap
        self._set_read_only(True)
        self._show_large_advisory_banner()
        self._update_status_all()
        self.text_view.grab_focus()

    # ------------------------------------------------------------------
    # Classic Paginated Printing (Gtk.PrintOperation + PangoCairo)
    # ------------------------------------------------------------------

    def action_page_setup(self) -> None:
        if self._loading_active:
            return
        try:
            settings = self._print_settings or Gtk.PrintSettings()
            self._page_setup = Gtk.print_run_page_setup_dialog(self, self._page_setup, settings)
        except Exception as exc:
            show_info_dialog(
                self,
                self.i18n,
                self.i18n.t("app.title"),
                self.i18n.t("err.print_failed", error=str(exc)),
                icon_name="dialog-error",
            )

    def _build_print_font_desc(self) -> Pango.FontDescription:
        desc = Pango.FontDescription()
        desc.set_family(self.font_family)
        desc.set_size(int(max(6, min(72, self.font_size)) * Pango.SCALE))
        if "bold" in self.font_style:
            desc.set_weight(Pango.Weight.BOLD)
        if "italic" in self.font_style:
            desc.set_style(Pango.Style.ITALIC)
        return desc

    def action_print(self) -> None:
        if self._loading_active:
            return
        start, end = self.buffer.get_bounds()
        full_text = self.buffer.get_text(start, end, True)
        doc_name = self._display_doc_name()
        body_font = self._build_print_font_desc()
        hf_font = Pango.FontDescription.from_string("Sans 9")

        op = Gtk.PrintOperation()
        op.set_job_name(doc_name)
        op.set_unit(Gtk.Unit.POINTS)
        op.set_use_full_page(False)
        op.set_embed_page_setup(True)
        op.set_show_progress(True)
        if self._print_settings is not None:
            op.set_print_settings(self._print_settings)
        if self._page_setup is not None:
            op.set_default_page_setup(self._page_setup)

        state: dict[str, Any] = {
            "pages": [[]],
            "header_h": 14.0,
            "footer_h": 14.0,
            "body_top": 28.0,
        }

        def _on_begin_print(_print_op: Gtk.PrintOperation, context: Gtk.PrintContext) -> None:
            page_w = max(72.0, float(context.get_width()))
            page_h = max(120.0, float(context.get_height()))

            probe = context.create_pango_layout()
            probe.set_font_description(hf_font)
            probe.set_text("Ag", -1)
            _w, hf_h = probe.get_pixel_size()
            header_h = max(12.0, float(hf_h))
            footer_h = header_h

            body_top = header_h + 12.0
            body_bottom = page_h - footer_h - 12.0
            body_avail_h = max(36.0, body_bottom - body_top)

            measure = context.create_pango_layout()
            measure.set_font_description(body_font)
            measure.set_text("Ag", -1)
            _bw, ref_h = measure.get_pixel_size()
            default_line_h = max(8.0, float(ref_h))

            measure.set_width(int(page_w * Pango.SCALE))
            measure.set_wrap(Pango.WrapMode.WORD_CHAR)

            pages: list[list[tuple[str, float]]] = []
            cur_page: list[tuple[str, float]] = []
            cur_h = 0.0

            paragraphs = normalize_to_lf(full_text).split("\n")
            for para in paragraphs:
                if not para:
                    if cur_h + default_line_h > body_avail_h and cur_page:
                        pages.append(cur_page)
                        cur_page = []
                        cur_h = 0.0
                    cur_page.append(("", default_line_h))
                    cur_h += default_line_h
                    continue

                measure.set_text(para, -1)
                raw_utf8 = para.encode("utf-8")
                n_lines = measure.get_line_count()
                for li in range(n_lines):
                    pline = measure.get_line_readonly(li)
                    if pline is None:
                        continue
                    _ink, log_rect = pline.get_extents()
                    lh = max(default_line_h, float(log_rect.height) / Pango.SCALE)
                    start_b = getattr(pline, "start_index", 0)
                    len_b = getattr(pline, "length", len(raw_utf8))
                    line_txt = raw_utf8[start_b : start_b + len_b].decode("utf-8", errors="replace")
                    if cur_h + lh > body_avail_h and cur_page:
                        pages.append(cur_page)
                        cur_page = []
                        cur_h = 0.0
                    cur_page.append((line_txt, lh))
                    cur_h += lh

            if cur_page or not pages:
                pages.append(cur_page)

            state["pages"] = pages
            state["header_h"] = header_h
            state["footer_h"] = footer_h
            state["body_top"] = body_top
            _print_op.set_n_pages(len(pages))

        def _on_draw_page(_print_op: Gtk.PrintOperation, context: Gtk.PrintContext, page_nr: int) -> None:
            pages: list[list[tuple[str, float]]] = state["pages"]
            if page_nr < 0 or page_nr >= len(pages):
                return
            cr = context.get_cairo_context()
            page_w = float(context.get_width())
            page_h = float(context.get_height())
            header_h: float = state["header_h"]
            footer_h: float = state["footer_h"]
            body_top: float = state["body_top"]

            # 1. Classic top filename header + hairline divider
            hdr_layout = context.create_pango_layout()
            hdr_layout.set_font_description(hf_font)
            hdr_layout.set_width(int(max(36.0, page_w) * Pango.SCALE))
            hdr_layout.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
            hdr_layout.set_alignment(Pango.Alignment.CENTER)
            hdr_layout.set_text(doc_name, -1)
            cr.set_source_rgb(0.22, 0.26, 0.32)
            cr.move_to(0.0, 0.0)
            PangoCairo.show_layout(cr, hdr_layout)

            cr.set_source_rgb(0.72, 0.77, 0.82)
            cr.set_line_width(0.5)
            cr.move_to(0.0, header_h + 4.0)
            cr.line_to(page_w, header_h + 4.0)
            cr.stroke()

            # 2. Body lines via PangoCairo
            body_layout = context.create_pango_layout()
            body_layout.set_font_description(body_font)
            body_layout.set_width(-1)
            cr.set_source_rgb(0.0, 0.0, 0.0)
            y = body_top
            for line_txt, lh in pages[page_nr]:
                if line_txt:
                    body_layout.set_text(line_txt, -1)
                    cr.move_to(0.0, y)
                    PangoCairo.show_layout(cr, body_layout)
                y += lh

            # 3. Classic bottom page-number footer + hairline divider
            ftr_rule_y = page_h - footer_h - 5.0
            cr.set_source_rgb(0.72, 0.77, 0.82)
            cr.set_line_width(0.5)
            cr.move_to(0.0, ftr_rule_y)
            cr.line_to(page_w, ftr_rule_y)
            cr.stroke()

            ftr_text = self.i18n.t("print.page_footer", page=page_nr + 1, total=len(pages))
            ftr_layout = context.create_pango_layout()
            ftr_layout.set_font_description(hf_font)
            ftr_layout.set_width(int(max(36.0, page_w) * Pango.SCALE))
            ftr_layout.set_alignment(Pango.Alignment.CENTER)
            ftr_layout.set_text(ftr_text, -1)
            cr.set_source_rgb(0.22, 0.26, 0.32)
            cr.move_to(0.0, page_h - footer_h)
            PangoCairo.show_layout(cr, ftr_layout)

        op.connect("begin-print", _on_begin_print)
        op.connect("draw-page", _on_draw_page)

        try:
            res = op.run(Gtk.PrintOperationAction.PRINT_DIALOG, self)
            if res == Gtk.PrintOperationResult.APPLY:
                self._print_settings = op.get_print_settings()
                self._page_setup = op.get_default_page_setup()
            elif res == Gtk.PrintOperationResult.ERROR:
                show_info_dialog(
                    self,
                    self.i18n,
                    self.i18n.t("app.title"),
                    self.i18n.t("err.print_failed", error="Print operation error"),
                    icon_name="dialog-error",
                )
        except GLib.Error as exc:
            show_info_dialog(
                self,
                self.i18n,
                self.i18n.t("app.title"),
                self.i18n.t("err.print_failed", error=str(exc)),
                icon_name="dialog-error",
            )
        except Exception as exc:
            show_info_dialog(
                self,
                self.i18n,
                self.i18n.t("app.title"),
                self.i18n.t("err.print_failed", error=str(exc)),
                icon_name="dialog-error",
            )

    def action_save(self, on_saved: Callable[[], None] | None = None) -> None:
        if self._loading_active or self._read_only:
            return
        if self.current_path is None:
            self.action_save_as(on_saved=on_saved)
            return
        if self._write_to_path(self.current_path) and on_saved is not None:
            on_saved()

    def action_save_as(self, on_saved: Callable[[], None] | None = None) -> None:
        if self._loading_active:
            return
        dlg = Gtk.FileDialog()
        dlg.set_title(self.i18n.t("dlg.save_title"))
        dlg.set_modal(True)
        filters, default_filter = self._make_file_filters()
        dlg.set_filters(filters)
        dlg.set_default_filter(default_filter)

        if self.current_path is not None:
            if self.current_path.parent.is_dir():
                dlg.set_initial_folder(Gio.File.new_for_path(str(self.current_path.parent)))
            dlg.set_initial_name(self.current_path.name)
        else:
            dlg.set_initial_name(f"{self.i18n.t('doc.untitled')}.txt")

        def _done(source: Gtk.FileDialog, res: Gio.AsyncResult) -> None:
            try:
                gfile = source.save_finish(res)
            except GLib.Error:
                return
            if gfile is None:
                return
            local_path = gfile.get_path()
            if not local_path:
                return
            target = Path(local_path)
            if self._write_to_path(target) and on_saved is not None:
                on_saved()

        dlg.save(self, None, _done)

    def _write_to_path(self, path: Path) -> bool:
        start, end = self.buffer.get_bounds()
        text = self.buffer.get_text(start, end, True)
        with_eol = apply_line_ending(text, self.line_ending)
        payload, actual_enc = encode_text(with_eol, self.encoding)

        try:
            path.write_bytes(payload)
        except OSError as exc:
            show_info_dialog(
                self,
                self.i18n,
                self.i18n.t("app.title"),
                self.i18n.t("err.save_failed", error=str(exc)),
                icon_name="dialog-error",
            )
            return False

        self.current_path = path
        self.encoding = actual_enc
        self.buffer.set_modified(False)
        self._update_title()
        self._update_status_all()
        return True

    def _on_close_request(self, _win: Gtk.Window) -> bool:
        if self._force_close or not self.buffer.get_modified():
            return False

        def _finish_close() -> None:
            self._force_close = True
            self.close()

        self._confirm_unsaved(_finish_close)
        return True

    def _on_window_destroy(self, _win: Gtk.Widget) -> None:
        self._cancel_active_load(restore_empty=False)
        if self.gsettings is not None and self._lang_handler_id is not None:
            try:
                self.gsettings.disconnect(self._lang_handler_id)
            except Exception:
                pass
            self._lang_handler_id = None

        display = Gdk.Display.get_default()
        if display is not None:
            try:
                Gtk.StyleContext.remove_provider_for_display(display, self._font_provider)
            except Exception:
                pass

    # ------------------------------------------------------------------
    # Edit, Find, Replace & Go To Actions
    # ------------------------------------------------------------------

    def action_undo(self) -> None:
        if not self._read_only and not self._loading_active and self.buffer.get_can_undo():
            self.buffer.undo()

    def action_redo(self) -> None:
        if not self._read_only and not self._loading_active and self.buffer.get_can_redo():
            self.buffer.redo()

    def action_cut(self) -> None:
        if not self._read_only and not self._loading_active:
            self.buffer.cut_clipboard(self.text_view.get_clipboard(), True)

    def action_copy(self) -> None:
        self.buffer.copy_clipboard(self.text_view.get_clipboard())

    def action_paste(self) -> None:
        if not self._read_only and not self._loading_active:
            self.buffer.paste_clipboard(self.text_view.get_clipboard(), None, True)

    def action_delete(self) -> None:
        if not self._read_only and not self._loading_active:
            self.buffer.delete_selection(True, True)

    def action_select_all(self) -> None:
        if self._loading_active:
            return
        start, end = self.buffer.get_bounds()
        self.buffer.select_range(start, end)
        self.text_view.grab_focus()

    def action_time_date(self) -> None:
        if self._read_only or self._loading_active:
            return
        stamp = datetime.now().strftime("%H:%M %Y/%m/%d")
        self.buffer.begin_user_action()
        self.buffer.delete_selection(True, True)
        ins = self.buffer.get_iter_at_mark(self.buffer.get_insert())
        self.buffer.insert(ins, stamp)
        self.buffer.end_user_action()
        self.text_view.scroll_mark_onscreen(self.buffer.get_insert())
        self.text_view.grab_focus()

    def _single_line_selection(self) -> str:
        bounds = self.buffer.get_selection_bounds()
        if not bounds:
            return ""
        text = self.buffer.get_text(bounds[0], bounds[1], False)
        if "\n" in text or len(text) > 120:
            return ""
        return text

    def action_find(self) -> None:
        if self._loading_active:
            return
        sel = self._single_line_selection()
        if self._find_dialog is None:
            self._find_dialog = Aero7FindDialog(self)
            self._find_dialog.connect("close-request", self._on_find_dialog_closed)
        self._find_dialog.prefill(sel)
        self._find_dialog.present()

    def _on_find_dialog_closed(self, _dlg: Gtk.Window) -> bool:
        self._find_dialog = None
        return False

    def action_find_next(self, reverse: bool = False) -> None:
        if not self.find_text:
            self.action_find()
            return
        down = (not self.find_down) if reverse else self.find_down
        self.execute_find(down=down, dialog_parent=self)

    def action_replace(self) -> None:
        if self._read_only or self._loading_active:
            return
        sel = self._single_line_selection()
        if self._replace_dialog is None:
            self._replace_dialog = Aero7ReplaceDialog(self)
            self._replace_dialog.connect("close-request", self._on_replace_dialog_closed)
        self._replace_dialog.prefill(sel)
        self._replace_dialog.present()

    def _on_replace_dialog_closed(self, _dlg: Gtk.Window) -> bool:
        self._replace_dialog = None
        return False

    def _search_flags(self) -> Gtk.TextSearchFlags:
        if self.match_case:
            return Gtk.TextSearchFlags(0)
        return Gtk.TextSearchFlags.CASE_INSENSITIVE

    def execute_find(
        self,
        down: bool = True,
        dialog_parent: Gtk.Window | None = None,
        silent: bool = False,
    ) -> bool:
        query = self.find_text
        if not query:
            return False

        flags = self._search_flags()
        bounds = self.buffer.get_selection_bounds()

        if down:
            start_it = bounds[1] if bounds else self.buffer.get_iter_at_mark(self.buffer.get_insert())
            found = start_it.forward_search(query, flags, None)
        else:
            start_it = bounds[0] if bounds else self.buffer.get_iter_at_mark(self.buffer.get_insert())
            found = start_it.backward_search(query, flags, None)

        if found is None:
            if not silent:
                show_info_dialog(
                    dialog_parent or self,
                    self.i18n,
                    self.i18n.t("app.title"),
                    self.i18n.t("find.not_found", query=query),
                )
            return False

        m_start, m_end = found
        self.buffer.select_range(m_start, m_end)
        self.text_view.scroll_to_iter(m_start, 0.15, False, 0.0, 0.5)
        self._update_status_cursor()
        return True

    def execute_replace_one(self, dialog_parent: Gtk.Window | None = None) -> None:
        if self._read_only or self._loading_active:
            return
        query = self.find_text
        if not query:
            return

        bounds = self.buffer.get_selection_bounds()
        if bounds:
            sel_text = self.buffer.get_text(bounds[0], bounds[1], False)
            matches = (sel_text == query) if self.match_case else (sel_text.lower() == query.lower())
            if matches:
                start_off = bounds[0].get_offset()
                self.buffer.begin_user_action()
                self.buffer.delete(bounds[0], bounds[1])
                ins = self.buffer.get_iter_at_offset(start_off)
                self.buffer.insert(ins, self.replace_text)
                self.buffer.end_user_action()
                after_it = self.buffer.get_iter_at_offset(start_off + len(self.replace_text))
                self.buffer.place_cursor(after_it)

        self.execute_find(down=True, dialog_parent=dialog_parent)

    def execute_replace_all(self) -> int:
        if self._read_only or self._loading_active:
            return 0
        query = self.find_text
        if not query:
            return 0

        flags = self._search_flags()
        repl = self.replace_text
        offset = 0
        count = 0

        self.buffer.begin_user_action()
        try:
            while True:
                it = self.buffer.get_iter_at_offset(offset)
                found = it.forward_search(query, flags, None)
                if found is None:
                    break
                m_start, m_end = found
                start_off = m_start.get_offset()
                self.buffer.delete(m_start, m_end)
                ins = self.buffer.get_iter_at_offset(start_off)
                self.buffer.insert(ins, repl)
                offset = start_off + len(repl)
                count += 1
        finally:
            self.buffer.end_user_action()

        self._update_status_cursor()
        return count

    def action_goto(self) -> None:
        if self._loading_active:
            return
        Aero7GoToDialog(self)

    def goto_line(self, line_1based: int) -> None:
        target_idx = max(0, min(line_1based - 1, max(0, self.buffer.get_line_count() - 1)))
        res = self.buffer.get_iter_at_line(target_idx)
        it = res[1] if isinstance(res, tuple) else res
        self.buffer.place_cursor(it)
        self.text_view.scroll_to_iter(it, 0.2, False, 0.0, 0.5)
        self.text_view.grab_focus()
        self._update_status_cursor()

    # ------------------------------------------------------------------
    # Format, View, Status & Live Language Sync
    # ------------------------------------------------------------------

    def action_toggle_word_wrap(self) -> None:
        self.word_wrap = not self.word_wrap
        self._apply_word_wrap()
        self._prefs["word_wrap"] = self.word_wrap
        save_prefs(self._prefs)

    def _apply_word_wrap(self) -> None:
        if self.word_wrap:
            self.text_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
            self.scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        else:
            self.text_view.set_wrap_mode(Gtk.WrapMode.NONE)
            self.scrolled.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)

    def action_font(self) -> None:
        Aero7FontDialog(self)

    def apply_font(
        self,
        family: str,
        style: str,
        size: int,
        persist: bool = False,
    ) -> None:
        self.font_family = family
        self.font_style = style
        self.font_size = max(6, min(96, int(size)))
        self._refresh_editor_font_css()
        if persist:
            self._prefs["font_family"] = self.font_family
            self._prefs["font_style"] = self.font_style
            self._prefs["font_size"] = self.font_size
            save_prefs(self._prefs)

    def _refresh_editor_font_css(self) -> None:
        css_family = format_css_font_family(self.font_family)
        css_style, css_weight = style_key_to_css(self.font_style)
        eff_pt = max(4.0, round(self.font_size * (self.zoom_percent / 100.0), 2))
        css = (
            f"textview.{self._view_css_class} {{\n"
            f"  font-family: {css_family};\n"
            f"  font-style: {css_style};\n"
            f"  font-weight: {css_weight};\n"
            f"  font-size: {eff_pt}pt;\n"
            f"}}\n"
        )
        load_css_string(self._font_provider, css)

    def zoom_in(self) -> None:
        if self.zoom_percent < ZOOM_MAX:
            self.zoom_percent = min(ZOOM_MAX, self.zoom_percent + ZOOM_STEP)
            self._refresh_editor_font_css()
            self._update_status_zoom()

    def zoom_out(self) -> None:
        if self.zoom_percent > ZOOM_MIN:
            self.zoom_percent = max(ZOOM_MIN, self.zoom_percent - ZOOM_STEP)
            self._refresh_editor_font_css()
            self._update_status_zoom()

    def zoom_reset(self) -> None:
        if self.zoom_percent != 100:
            self.zoom_percent = 100
            self._refresh_editor_font_css()
            self._update_status_zoom()

    def action_toggle_statusbar(self) -> None:
        self.show_statusbar = not self.show_statusbar
        self.statusbar.set_visible(self.show_statusbar)
        self._prefs["show_statusbar"] = self.show_statusbar
        save_prefs(self._prefs)

    def action_about(self) -> None:
        Aero7AboutDialog(self)

    def _set_line_ending(self, eol: str) -> None:
        if self.line_ending != eol:
            self.line_ending = eol
            self.buffer.set_modified(True)
            self._update_status_eol()

    def _set_encoding(self, encoding: str) -> None:
        if self.encoding != encoding:
            self.encoding = encoding
            self.buffer.set_modified(True)
            self._update_status_encoding()

    def get_cursor_line_col(self) -> tuple[int, int]:
        ins = self.buffer.get_iter_at_mark(self.buffer.get_insert())
        return ins.get_line() + 1, ins.get_line_offset() + 1

    def _update_status_cursor(self) -> None:
        if not hasattr(self, "lbl_cursor"):
            return
        line, col = self.get_cursor_line_col()
        self.lbl_cursor.set_text(self.i18n.t("status.ln_col", line=line, col=col))

    def _update_status_zoom(self) -> None:
        self.lbl_zoom.set_text(f"{self.zoom_percent}%")

    def _update_status_eol(self) -> None:
        eol_key = {
            "LF": "status.eol_lf",
            "CRLF": "status.eol_crlf",
            "CR": "status.eol_cr",
        }.get(self.line_ending, "status.eol_lf")
        self.lbl_eol.set_text(self.i18n.t(eol_key))

    def _update_status_encoding(self) -> None:
        self.lbl_encoding.set_text(self.encoding)

    def _update_status_all(self) -> None:
        self._update_status_cursor()
        self._update_status_zoom()
        self._update_status_eol()
        self._update_status_encoding()

    def _on_theme_language_changed(self, _settings: Gio.Settings, _key: str) -> None:
        self.i18n.refresh()
        self._menu_btns["file"].set_label(self.i18n.t("menu.file"))
        self._menu_btns["edit"].set_label(self.i18n.t("menu.edit"))
        self._menu_btns["format"].set_label(self.i18n.t("menu.format"))
        self._menu_btns["view"].set_label(self.i18n.t("menu.view"))
        self._menu_btns["help"].set_label(self.i18n.t("menu.help"))
        self._update_title()
        self._update_status_all()
        if self.info_bar.get_visible():
            if self._loading_active:
                self._show_loading_banner(self._loading_name, self._loading_size)
            elif self._large_file_mode:
                self._show_large_advisory_banner()
        if self._find_dialog is not None:
            self._find_dialog.refresh_i18n()
        if self._replace_dialog is not None:
            self._replace_dialog.refresh_i18n()


# ---------------------------------------------------------------------------
# Application Entrypoint
# ---------------------------------------------------------------------------


class Aero7NotepadApp(Gtk.Application):
    def __init__(self) -> None:
        super().__init__(
            application_id=APP_ID,
            flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE,
        )

    def do_activate(self) -> None:
        win = Aero7NotepadWindow(self)
        win.present()

    def do_command_line(self, command_line: Gio.ApplicationCommandLine) -> int:
        argv = command_line.get_arguments()[1:]
        targets: list[Path] = []
        for arg in argv:
            if arg.startswith("-"):
                continue
            try:
                gfile = command_line.create_file_for_arg(arg)
                local_path = gfile.get_path()
                if local_path:
                    targets.append(Path(local_path))
            except Exception:
                targets.append(Path(arg).expanduser())

        if not targets:
            win = Aero7NotepadWindow(self)
            win.present()
        else:
            for path in targets:
                win = Aero7NotepadWindow(self, initial_path=path)
                win.present()
        return 0


def main() -> int:
    app = Aero7NotepadApp()
    return app.run(sys.argv)


if __name__ == "__main__":
    raise SystemExit(main())
