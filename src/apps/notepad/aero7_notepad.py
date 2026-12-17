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
import locale
import os
import re
import stat
import sys
import tempfile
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
    Aero7AboutWindowsDialog,
    Aero7AppWindow,
    Aero7DialogWindow,
    BaseI18n,
    DYNAMIC_GLASS_CSS_PRIORITY,
    Win32MenuBarController,
    Win32MenuPopover,
    make_color_icon,
    open_file_dialog,
    save_file_dialog,
    show_about_windows_dialog,
)

APP_ID = "org.aero7.Notepad"
APP_ICON = "org.gnome.TextEditor"
CSS_PATH = Path(__file__).resolve().parent / "notepad.css"
PREFS_PATH = Path.home() / ".config/aero7-notepad/prefs.json"

DEFAULT_FONT_FAMILY = "Consolas"
DEFAULT_FONT_STYLE = "regular"
DEFAULT_FONT_SIZE = 10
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
INSERT_CHUNK_CHARS = 40_000
CJK_SCORE_SAMPLE_CHARS = 65_536

STATUS_ENCODINGS = ["UTF-8", "UTF-8-BOM", "UTF-16 LE", "UTF-16 BE", "GBK", "Shift-JIS", "Latin-1"]
DIALOG_ENCODING_OPTIONS: list[tuple[str, str]] = [
    ("UTF-8", "UTF-8"),
    ("UTF-8-BOM", "UTF-8 with BOM"),
    ("UTF-16 LE", "UTF-16 LE"),
    ("UTF-16 BE", "UTF-16 BE"),
    ("Latin-1", "ANSI / Latin-1"),
]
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
        "view.zoom": "Zoom",
        "view.zoom_in": "Zoom In",
        "view.zoom_out": "Zoom Out",
        "view.zoom_reset": "Restore Default Zoom",
        "view.status_bar": "Status Bar",
        "help.view_help": "View Help",
        "help.about": "About Aero7 Notepad",
        "help.dialog_title": "Notepad Help",
        "help.dialog_body": (
            "Aero7 Notepad Quick Reference:\n\n"
            "• .LOG Auto-Timestamp: Start a file with .LOG on line 1 to append the current time and date every time it is opened.\n"
            "• Time/Date (F5): Insert the locale-formatted time and date at the cursor.\n"
            "• Find / Replace / Go To: Ctrl+F, Ctrl+H, F3 / Shift+F3, Ctrl+G.\n"
            "• Zoom: Ctrl++ / Ctrl+- / Ctrl+0 or Ctrl + Mouse Wheel.\n"
            "• Encoding & Line Endings: Right-click the status bar or use Save As."
        ),
        "status.ln_col": "Ln {line}, Col {col}",
        "status.eol_lf": "Unix (LF)",
        "status.eol_crlf": "Windows (CRLF)",
        "status.eol_cr": "Macintosh (CR)",
        "status.encoding": "Encoding",
        "status.line_ending": "Line Ending",
        "status.tooltip": "Encoding: {enc} | Line ending: {eol} | Zoom: {zoom}%",
        "dlg.open_title": "Open",
        "dlg.save_title": "Save As",
        "save_as.folder": "Save in:",
        "save_as.filename": "File name:",
        "save_as.browse": "Browse...",
        "save_as.encoding": "Encoding:",
        "save_as.line_ending": "Line ending:",
        "save_as.save": "Save",
        "pagesetup.title": "Page Setup",
        "pagesetup.paper": "Paper",
        "pagesetup.size": "Size:",
        "pagesetup.source": "Source:",
        "pagesetup.source_auto": "Automatically Select",
        "pagesetup.orientation": "Orientation",
        "pagesetup.portrait": "Portrait",
        "pagesetup.landscape": "Landscape",
        "pagesetup.margins": "Margins (millimeters)",
        "pagesetup.left": "Left:",
        "pagesetup.right": "Right:",
        "pagesetup.top": "Top:",
        "pagesetup.bottom": "Bottom:",
        "pagesetup.header": "Header:",
        "pagesetup.footer": "Footer:",
        "pagesetup.preview": "Preview",
        "pagesetup.default_footer": "Page &p",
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
        "warn.encoding_loss": "This file contains characters that cannot be represented in {encoding}.\nSave as UTF-8 instead to preserve all characters?",
        "btn.save_utf8": "Save as UTF-8",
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
        "menu.file": "文件(F)",
        "menu.edit": "编辑(E)",
        "menu.format": "格式(O)",
        "menu.view": "查看(V)",
        "menu.help": "帮助(H)",
        "file.new": "新建(N)",
        "file.new_window": "新窗口(W)",
        "file.open": "打开(O)...",
        "file.save": "保存(S)",
        "file.save_as": "另存为(A)...",
        "file.page_setup": "页面设置(U)...",
        "file.print": "打印(P)...",
        "file.exit": "退出(X)",
        "edit.undo": "撤销(U)",
        "edit.redo": "重做(R)",
        "edit.cut": "剪切(T)",
        "edit.copy": "复制(C)",
        "edit.paste": "粘贴(P)",
        "edit.delete": "删除(L)",
        "edit.find": "查找(F)...",
        "edit.find_next": "查找下一个(N)",
        "edit.replace": "替换(R)...",
        "edit.goto": "转到(G)...",
        "edit.select_all": "全选(A)",
        "edit.time_date": "时间/日期(D)",
        "format.word_wrap": "自动换行(W)",
        "format.font": "字体(F)...",
        "view.zoom": "缩放(Z)",
        "view.zoom_in": "放大(I)",
        "view.zoom_out": "缩小(O)",
        "view.zoom_reset": "恢复默认缩放",
        "view.status_bar": "状态栏(S)",
        "help.view_help": "查看帮助(H)",
        "help.about": "关于 Aero7 记事本(A)",
        "help.dialog_title": "记事本帮助",
        "help.dialog_body": (
            "Aero7 记事本快捷参考：\n\n"
            "• .LOG 自动时间戳：在文档第一行单独写入 .LOG，每次重新打开时会自动在末尾追加当前时间与日期。\n"
            "• 时间/日期 (F5)：在光标位置插入按区域格式化的时间与日期。\n"
            "• 查找 / 替换 / 转到：Ctrl+F、Ctrl+H、F3 / Shift+F3、Ctrl+G。\n"
            "• 缩放：Ctrl++ / Ctrl+- / Ctrl+0 或按住 Ctrl 滚动鼠标滚轮。\n"
            "• 编码与换行符：右键点击状态栏或通过「另存为」快速切换。"
        ),
        "status.ln_col": "第 {line} 行，第 {col} 列",
        "status.eol_lf": "Unix (LF)",
        "status.eol_crlf": "Windows (CRLF)",
        "status.eol_cr": "Macintosh (CR)",
        "status.encoding": "编码",
        "status.line_ending": "换行符",
        "status.tooltip": "编码：{enc} | 换行符：{eol} | 缩放：{zoom}%",
        "dlg.open_title": "打开",
        "dlg.save_title": "另存为",
        "save_as.folder": "保存位置(I):",
        "save_as.filename": "文件名(N):",
        "save_as.browse": "浏览(B)...",
        "save_as.encoding": "编码(E):",
        "save_as.line_ending": "换行符(L):",
        "save_as.save": "保存(S)",
        "pagesetup.title": "页面设置",
        "pagesetup.paper": "纸张",
        "pagesetup.size": "大小(Z):",
        "pagesetup.source": "来源(S):",
        "pagesetup.source_auto": "自动选择",
        "pagesetup.orientation": "方向",
        "pagesetup.portrait": "纵向(O)",
        "pagesetup.landscape": "横向(A)",
        "pagesetup.margins": "页边距(毫米)",
        "pagesetup.left": "左(L):",
        "pagesetup.right": "右(R):",
        "pagesetup.top": "上(T):",
        "pagesetup.bottom": "下(B):",
        "pagesetup.header": "页眉(H):",
        "pagesetup.footer": "页脚(F):",
        "pagesetup.preview": "预览",
        "pagesetup.default_footer": "第 &p 页",
        "filter.txt": "文本文档 (*.txt)",
        "filter.all": "所有文件 (*)",
        "save_prompt.heading": "是否将更改保存到 {name}？",
        "save_prompt.save": "保存(S)",
        "save_prompt.dont_save": "不保存(N)",
        "btn.cancel": "取消",
        "btn.ok": "确定",
        "find.title": "查找",
        "find.what": "查找内容(N):",
        "find.match_case": "区分大小写(C)",
        "find.direction": "方向",
        "find.up": "向上(U)",
        "find.down": "向下(D)",
        "find.next": "查找下一个(F)",
        "find.not_found": '找不到 "{query}"',
        "replace.title": "替换",
        "replace.with": "替换为(P):",
        "replace.one": "替换(R)",
        "replace.all": "全部替换(A)",
        "goto.title": "转到指定行",
        "goto.label": "行号(L):",
        "goto.btn": "转到",
        "goto.invalid": "行号超过了总行数 ({max})。",
        "goto.nan": "请输入有效的正整数行号。",
        "font.title": "字体",
        "font.family": "字体(F):",
        "font.style": "字形(Y):",
        "font.size": "大小(S):",
        "font.sample": "示例",
        "font.sample_text": "AaBbYyZz 示例文字",
        "font.style_regular": "常规",
        "font.style_italic": "倾斜",
        "font.style_bold": "粗体",
        "font.style_bold_italic": "粗偏斜体",
        "err.open_failed": "无法打开文件：\n{error}",
        "err.save_failed": "无法保存文件：\n{error}",
        "warn.encoding_loss": "此文件包含无法以 {encoding} 编码表示的字符。\n是否改用 UTF-8 编码保存以保留所有字符？",
        "btn.save_utf8": "以 UTF-8 保存",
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
        "menu.file": "檔案(F)",
        "menu.edit": "編輯(E)",
        "menu.format": "格式(O)",
        "menu.view": "檢視(V)",
        "menu.help": "說明(H)",
        "file.new": "新增(N)",
        "file.new_window": "新視窗(W)",
        "file.open": "開啟舊檔(O)...",
        "file.save": "儲存檔案(S)",
        "file.save_as": "另存新檔(A)...",
        "file.page_setup": "版面設定(U)...",
        "file.print": "列印(P)...",
        "file.exit": "結束(X)",
        "edit.undo": "復原(U)",
        "edit.redo": "取消復原(R)",
        "edit.cut": "剪下(T)",
        "edit.copy": "複製(C)",
        "edit.paste": "貼上(P)",
        "edit.delete": "刪除(L)",
        "edit.find": "尋找(F)...",
        "edit.find_next": "找下一個(N)",
        "edit.replace": "取代(R)...",
        "edit.goto": "移至(G)...",
        "edit.select_all": "全選(A)",
        "edit.time_date": "時間/日期(D)",
        "format.word_wrap": "自動換行(W)",
        "format.font": "字型(F)...",
        "view.zoom": "縮放(Z)",
        "view.zoom_in": "放大(I)",
        "view.zoom_out": "縮小(O)",
        "view.zoom_reset": "還原預設縮放",
        "view.status_bar": "狀態列(S)",
        "help.view_help": "檢視說明(H)",
        "help.about": "關於 Aero7 記事本(A)",
        "help.dialog_title": "記事本說明",
        "help.dialog_body": (
            "Aero7 記事本快速參考：\n\n"
            "• .LOG 自動時間戳記：在檔案第一行單獨輸入 .LOG，每次重新開啟時會自動於檔尾附加目前時間與日期。\n"
            "• 時間/日期 (F5)：於游標處插入依地區格式化的時間與日期。\n"
            "• 尋找 / 取代 / 移至：Ctrl+F、Ctrl+H、F3 / Shift+F3、Ctrl+G。\n"
            "• 縮放：Ctrl++ / Ctrl+- / Ctrl+0 或按住 Ctrl 滾動滑鼠滾輪。\n"
            "• 編碼與換行字元：右鍵點擊狀態列或於「另存新檔」切換。"
        ),
        "status.ln_col": "第 {line} 行，第 {col} 欄",
        "status.eol_lf": "Unix (LF)",
        "status.eol_crlf": "Windows (CRLF)",
        "status.eol_cr": "Macintosh (CR)",
        "status.encoding": "編碼",
        "status.line_ending": "換行符號",
        "status.tooltip": "編碼：{enc} | 換行符號：{eol} | 縮放：{zoom}%",
        "dlg.open_title": "開啟",
        "dlg.save_title": "另存新檔",
        "save_as.folder": "儲存位置(I):",
        "save_as.filename": "檔案名稱(N):",
        "save_as.browse": "瀏覽(B)...",
        "save_as.encoding": "編碼(E):",
        "save_as.line_ending": "換行符號(L):",
        "save_as.save": "儲存(S)",
        "pagesetup.title": "版面設定",
        "pagesetup.paper": "紙張",
        "pagesetup.size": "大小(Z):",
        "pagesetup.source": "來源(S):",
        "pagesetup.source_auto": "自動選取",
        "pagesetup.orientation": "方向",
        "pagesetup.portrait": "直印(O)",
        "pagesetup.landscape": "橫印(A)",
        "pagesetup.margins": "邊界 (公釐)",
        "pagesetup.left": "左(L):",
        "pagesetup.right": "右(R):",
        "pagesetup.top": "上(T):",
        "pagesetup.bottom": "下(B):",
        "pagesetup.header": "頁首(H):",
        "pagesetup.footer": "頁尾(F):",
        "pagesetup.preview": "預覽",
        "pagesetup.default_footer": "第 &p 頁",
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
        "warn.encoding_loss": "此檔案包含無法以 {encoding} 編碼表示的字元。\n是否改用 UTF-8 編碼儲存以保留所有字元？",
        "btn.save_utf8": "以 UTF-8 儲存",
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
        "menu.file": "ファイル(F)",
        "menu.edit": "編集(E)",
        "menu.format": "書式(O)",
        "menu.view": "表示(V)",
        "menu.help": "ヘルプ(H)",
        "file.new": "新規(N)",
        "file.new_window": "新しいウィンドウ(W)",
        "file.open": "開く(O)...",
        "file.save": "上書き保存(S)",
        "file.save_as": "名前を付けて保存(A)...",
        "file.page_setup": "ページ設定(U)...",
        "file.print": "印刷(P)...",
        "file.exit": "メモ帳の終了(X)",
        "edit.undo": "元に戻す(U)",
        "edit.redo": "やり直し(R)",
        "edit.cut": "切り取り(T)",
        "edit.copy": "コピー(C)",
        "edit.paste": "貼り付け(P)",
        "edit.delete": "削除(L)",
        "edit.find": "検索(F)...",
        "edit.find_next": "次を検索(N)",
        "edit.replace": "置換(R)...",
        "edit.goto": "行へ移動(G)...",
        "edit.select_all": "すべて選択(A)",
        "edit.time_date": "日付と時刻(D)",
        "format.word_wrap": "右端で折り返す(W)",
        "format.font": "フォント(F)...",
        "view.zoom": "ズーム(Z)",
        "view.zoom_in": "拡大(I)",
        "view.zoom_out": "縮小(O)",
        "view.zoom_reset": "既定の倍率に戻す",
        "view.status_bar": "ステータス バー(S)",
        "help.view_help": "ヘルプの表示(H)",
        "help.about": "Aero7 メモ帳のバージョン情報(A)",
        "help.dialog_title": "メモ帳のヘルプ",
        "help.dialog_body": (
            "Aero7 メモ帳 クイック リファレンス:\n\n"
            "• .LOG 自動タイムスタンプ: 1 行目に .LOG と記述すると、ファイルを開くたびに末尾へ現在の日時を自動追記します。\n"
            "• 日付と時刻 (F5): カーソル位置にロケール形式の日時を挿入します。\n"
            "• 検索 / 置換 / 行へ移動: Ctrl+F、Ctrl+H、F3 / Shift+F3、Ctrl+G。\n"
            "• 拡大/縮小: Ctrl++ / Ctrl+- / Ctrl+0 または Ctrl + マウスホイール。\n"
            "• 文字コードと改行: ステータス バーの右クリックまたは「名前を付けて保存」で変更できます。"
        ),
        "status.ln_col": "{line} 行、{col} 列",
        "status.eol_lf": "Unix (LF)",
        "status.eol_crlf": "Windows (CRLF)",
        "status.eol_cr": "Macintosh (CR)",
        "status.encoding": "文字コード",
        "status.line_ending": "改行コード",
        "status.tooltip": "文字コード: {enc} | 改行: {eol} | ズーム: {zoom}%",
        "dlg.open_title": "開く",
        "dlg.save_title": "名前を付けて保存",
        "save_as.folder": "保存場所(I):",
        "save_as.filename": "ファイル名(N):",
        "save_as.browse": "参照(B)...",
        "save_as.encoding": "文字コード(E):",
        "save_as.line_ending": "改行コード(L):",
        "save_as.save": "保存(S)",
        "pagesetup.title": "ページ設定",
        "pagesetup.paper": "用紙",
        "pagesetup.size": "サイズ(Z):",
        "pagesetup.source": "給紙方法(S):",
        "pagesetup.source_auto": "自動選択",
        "pagesetup.orientation": "印刷の向き",
        "pagesetup.portrait": "縦(O)",
        "pagesetup.landscape": "横(A)",
        "pagesetup.margins": "余白 (ミリメートル)",
        "pagesetup.left": "左(L):",
        "pagesetup.right": "右(R):",
        "pagesetup.top": "上(T):",
        "pagesetup.bottom": "下(B):",
        "pagesetup.header": "ヘッダー(H):",
        "pagesetup.footer": "フッター(F):",
        "pagesetup.preview": "プレビュー",
        "pagesetup.default_footer": "&p ページ",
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
        "warn.encoding_loss": "このファイルには {encoding} で表現できない文字が含まれています。\nすべての文字を保持するため UTF-8 として保存しますか？",
        "btn.save_utf8": "UTF-8 で保存",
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
        "menu.file": "파일(F)",
        "menu.edit": "편집(E)",
        "menu.format": "서식(O)",
        "menu.view": "보기(V)",
        "menu.help": "도움말(H)",
        "file.new": "새로 만들기(N)",
        "file.new_window": "새 창(W)",
        "file.open": "열기(O)...",
        "file.save": "저장(S)",
        "file.save_as": "다른 이름으로 저장(A)...",
        "file.page_setup": "페이지 설정(U)...",
        "file.print": "인쇄(P)...",
        "file.exit": "끝내기(X)",
        "edit.undo": "실행 취소(U)",
        "edit.redo": "다시 실행(R)",
        "edit.cut": "잘라내기(T)",
        "edit.copy": "복사(C)",
        "edit.paste": "붙여넣기(P)",
        "edit.delete": "삭제(L)",
        "edit.find": "찾기(F)...",
        "edit.find_next": "다음 찾기(N)",
        "edit.replace": "바꾸기(R)...",
        "edit.goto": "이동(G)...",
        "edit.select_all": "모두 선택(A)",
        "edit.time_date": "시간/날짜(D)",
        "format.word_wrap": "자동 줄 바꿈(W)",
        "format.font": "글꼴(F)...",
        "view.zoom": "확대/축소(Z)",
        "view.zoom_in": "확대(I)",
        "view.zoom_out": "축소(O)",
        "view.zoom_reset": "기본 확대/축소 복원",
        "view.status_bar": "상태 표시줄(S)",
        "help.view_help": "도움말 보기(H)",
        "help.about": "Aero7 메모장 정보(A)",
        "help.dialog_title": "메모장 도움말",
        "help.dialog_body": (
            "Aero7 메모장 빠른 안내:\n\n"
            "• .LOG 자동 타임스탬프: 첫 줄에 .LOG 만 입력하면 파일을 열 때마다 문서 끝에 현재 시간과 날짜가 자동 추가됩니다.\n"
            "• 시간/날짜 (F5): 커서 위치에 로캘 형식의 시간과 날짜를 삽입합니다.\n"
            "• 찾기 / 바꾸기 / 이동: Ctrl+F, Ctrl+H, F3 / Shift+F3, Ctrl+G.\n"
            "• 확대/축소: Ctrl++ / Ctrl+- / Ctrl+0 또는 Ctrl + 마우스 휠.\n"
            "• 인코딩 및 줄 바꿈: 상태 표시줄 우클릭 또는 다른 이름으로 저장에서 변경할 수 있습니다."
        ),
        "status.ln_col": "줄 {line}, 열 {col}",
        "status.eol_lf": "Unix (LF)",
        "status.eol_crlf": "Windows (CRLF)",
        "status.eol_cr": "Macintosh (CR)",
        "status.encoding": "인코딩",
        "status.line_ending": "줄 끝 문자",
        "status.tooltip": "인코딩: {enc} | 줄 끝: {eol} | 확대/축소: {zoom}%",
        "dlg.open_title": "열기",
        "dlg.save_title": "다른 이름으로 저장",
        "save_as.folder": "저장 위치(I):",
        "save_as.filename": "파일 이름(N):",
        "save_as.browse": "찾아보기(B)...",
        "save_as.encoding": "인코딩(E):",
        "save_as.line_ending": "줄 끝 문자(L):",
        "save_as.save": "저장(S)",
        "pagesetup.title": "페이지 설정",
        "pagesetup.paper": "용지",
        "pagesetup.size": "크기(Z):",
        "pagesetup.source": "원본(S):",
        "pagesetup.source_auto": "자동 선택",
        "pagesetup.orientation": "방향",
        "pagesetup.portrait": "세로(O)",
        "pagesetup.landscape": "가로(A)",
        "pagesetup.margins": "여백 (밀리미터)",
        "pagesetup.left": "왼쪽(L):",
        "pagesetup.right": "오른쪽(R):",
        "pagesetup.top": "위쪽(T):",
        "pagesetup.bottom": "아래쪽(B):",
        "pagesetup.header": "머리글(H):",
        "pagesetup.footer": "바닥글(F):",
        "pagesetup.preview": "미리 보기",
        "pagesetup.default_footer": "&p 페이지",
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
        "warn.encoding_loss": "이 파일에는 {encoding} 인코딩으로 표현할 수 없는 문자가 포함되어 있습니다.\n모든 문자를 유지하기 위해 UTF-8로 저장하시겠습니까?",
        "btn.save_utf8": "UTF-8로 저장",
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


def _find_first_non_ascii(text: str) -> int:
    """Return index of the first non-ASCII character in text, or -1 if pure ASCII."""
    n = len(text)
    pos = 0
    step = CJK_SCORE_SAMPLE_CHARS
    while pos < n:
        end = min(n, pos + step)
        if not text[pos:end].isascii():
            for idx in range(pos, end):
                if ord(text[idx]) >= 0x80:
                    return idx
        pos = end
    return -1


def _score_cjk_decode(text: str, is_sjis: bool) -> int:
    start = _find_first_non_ascii(text)
    if start < 0:
        return 0
    score = 0
    for ch in text[start : start + CJK_SCORE_SAMPLE_CHARS]:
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


def decode_with_encoding(raw: bytes, encoding_label: str) -> tuple[str, str]:
    """Decode raw bytes using an explicitly selected Win7 Open dialog encoding."""
    if encoding_label == "UTF-8-BOM":
        return raw.decode("utf-8-sig", errors="replace"), "UTF-8-BOM"
    if encoding_label == "UTF-16 LE":
        data = raw[2:] if raw.startswith(b"\xff\xfe") else raw
        return data.decode("utf-16-le", errors="replace"), "UTF-16 LE"
    if encoding_label == "UTF-16 BE":
        data = raw[2:] if raw.startswith(b"\xfe\xff") else raw
        return data.decode("utf-16-be", errors="replace"), "UTF-16 BE"
    if encoding_label == "Latin-1":
        return raw.decode("latin-1"), "Latin-1"
    if encoding_label == "GBK":
        return raw.decode("gbk", errors="replace"), "GBK"
    if encoding_label == "Shift-JIS":
        return raw.decode("cp932", errors="replace"), "Shift-JIS"
    return raw.decode("utf-8", errors="replace"), "UTF-8"


def parse_print_header_footer_zones(
    template: str,
    *,
    doc_name: str,
    page_num: int,
    now: datetime,
) -> tuple[str, str, str]:
    """
    Single-pass Windows 7 Notepad header/footer parser splitting `&l` (left),
    `&c` (center), and `&r` (right) zones while expanding `&f`, `&p`, `&d`,
    `&t`, and `&&` without re-expanding substitutions embedded in `doc_name`.

    Per Windows Notepad specification, text before any `&l`/`&c`/`&r` directive
    belongs to the center zone.
    """
    date_str = now.strftime("%Y-%m-%d")
    time_str = now.strftime("%H:%M")
    zones: dict[str, list[str]] = {"l": [], "c": [], "r": []}
    cur = "c"
    i = 0
    n = len(template)
    while i < n:
        ch = template[i]
        if ch == "&" and i + 1 < n:
            code = template[i + 1]
            low = code.lower()
            if low in ("l", "c", "r"):
                cur = low
                i += 2
                continue
            if code == "&":
                zones[cur].append("&")
                i += 2
                continue
            if low == "f":
                zones[cur].append(doc_name)
                i += 2
                continue
            if low == "p":
                zones[cur].append(str(page_num))
                i += 2
                continue
            if low == "d":
                zones[cur].append(date_str)
                i += 2
                continue
            if low == "t":
                zones[cur].append(time_str)
                i += 2
                continue
        zones[cur].append(ch)
        i += 1
    return ("".join(zones["l"]), "".join(zones["c"]), "".join(zones["r"]))


def detect_line_ending(text: str) -> str:
    crlf = text.count("\r\n")
    cr_only = text.count("\r") - crlf
    lf_only = text.count("\n") - crlf
    if crlf == 0 and cr_only == 0 and lf_only == 0:
        return "LF"
    if crlf > 0 and crlf >= lf_only and crlf >= cr_only:
        return "CRLF"
    if cr_only > lf_only:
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


def format_win7_time_date(now: datetime | None = None, *, lang: str | None = None) -> str:
    """Format a Windows 7 Notepad locale-aware time/date stamp (HH:MM YYYY/MM/DD or %H:%M %x)."""
    dt = now if now is not None else datetime.now()
    if lang in ("zh-CN", "zh-TW", "ja", "ko"):
        return dt.strftime("%H:%M %Y/%m/%d")
    try:
        loc_name = locale.getlocale(locale.LC_TIME)[0] or ""
    except Exception:
        loc_name = ""
    loc_low = loc_name.lower()
    if (
        not loc_name
        or loc_low in ("c", "posix")
        or loc_low.startswith(("zh", "ja", "ko", "chinese", "japanese", "korean"))
    ):
        return dt.strftime("%H:%M %Y/%m/%d")
    try:
        formatted = dt.strftime("%H:%M %x")
        if formatted and "%" not in formatted:
            return formatted
    except Exception:
        pass
    return dt.strftime("%H:%M %Y/%m/%d")


def apply_dot_log_if_needed(
    text: str,
    now: datetime | None = None,
    *,
    lang: str | None = None,
) -> tuple[str, bool]:
    """
    Classic Windows 7 Notepad `.LOG` auto-timestamp behavior.

    When the first line of `text` is strictly `.LOG` (case-sensitive), appends a
    newline + locale-formatted time/date stamp + trailing newline at EOF and returns
    `(updated_text, True)`. Otherwise returns `(text, False)` unchanged.
    """
    if not text:
        return text, False
    nl_idx = text.find("\n")
    first_line = text if nl_idx == -1 else text[:nl_idx]
    if first_line.endswith("\r"):
        first_line = first_line[:-1]
    if first_line != ".LOG":
        return text, False
    stamp = format_win7_time_date(now=now, lang=lang)
    return f"{text}\n{stamp}\n", True


def encode_text(text: str, encoding_label: str, *, strict: bool = False) -> tuple[bytes, str]:
    """Encode text using the chosen label; raises UnicodeEncodeError when strict=True."""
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
        if strict:
            raise
    return text.encode("utf-8"), "UTF-8"


def can_encode_text(text: str, encoding_label: str) -> bool:
    """Return True if text can be losslessly represented in encoding_label."""
    try:
        encode_text(text, encoding_label, strict=True)
        return True
    except UnicodeEncodeError:
        return False


def _atomic_write_bytes(path: Path, payload: bytes) -> None:
    """Atomically write bytes via a sibling temp file, fsync, preserve mode, and os.replace()."""
    orig_mode: int | None = None
    try:
        orig_mode = stat.S_IMODE(path.stat().st_mode)
    except OSError:
        orig_mode = None

    fd, tmp_name = tempfile.mkstemp(
        dir=str(path.parent),
        prefix=".aero7-notepad-",
        suffix=".tmp",
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(payload)
            fh.flush()
            try:
                os.fsync(fh.fileno())
            except OSError:
                pass
        if orig_mode is not None:
            try:
                os.chmod(tmp_path, orig_mode)
            except OSError:
                pass
        os.replace(tmp_path, path)
    except BaseException:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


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
# Authentic Windows 7 Aero Glass Popups (Directly Reusing common.Aero7DialogWindow)
# ---------------------------------------------------------------------------


def _make_win32_groupbox(title: str) -> tuple[Gtk.Frame, Gtk.Label, Gtk.Box]:
    """Build an authentic Win32 etched GroupBox using Gtk.Frame with top-border caption."""
    frame = Gtk.Frame()
    frame.add_css_class("cp-win7-groupbox")
    frame.add_css_class("notepad-win32-groupbox")
    lbl = Gtk.Label(label=title, xalign=0.0)
    lbl.add_css_class("notepad-group-title")
    frame.set_label_widget(lbl)

    inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    inner.add_css_class("notepad-group-inner")
    frame.set_child(inner)
    return frame, lbl, inner


def show_info_dialog(
    parent: Gtk.Window,
    i18n: BaseI18n,
    title: str,
    message: str,
    icon_name: str = "dialog-information",
) -> None:
    dlg = Aero7DialogWindow(
        parent,
        title=title,
        icon_name=APP_ICON,
        width=360,
        modal=True,
        white_client=False,
    )
    dlg.client_box.add_css_class("notepad-dialog-client")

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
    on_closed: Callable[[], None] | None = None,
) -> None:
    dlg = Aero7DialogWindow(
        parent,
        title=i18n.t("app.title"),
        icon_name=APP_ICON,
        width=336,
        modal=True,
        white_client=False,
    )
    dlg.client_box.add_css_class("notepad-dialog-client")
    if on_closed is not None:
        dlg.connect("destroy", lambda *_a: on_closed())

    body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    body.add_css_class("notepad-dialog-body")
    body.add_css_class("notepad-save-prompt-body")

    heading = Gtk.Label(
        label=i18n.t("save_prompt.heading", name=doc_name),
        xalign=0.0,
    )
    heading.add_css_class("notepad-dialog-heading")
    heading.set_wrap(True)
    heading.set_max_width_chars(44)
    body.append(heading)
    dlg.client_box.append(body)

    def _choose_save() -> None:
        dlg.close()
        on_save()

    def _choose_dont() -> None:
        dlg.close()
        on_dont_save()

    btns = dlg.add_footer_buttons([
        (i18n.t("save_prompt.save"), _choose_save, True),
        (i18n.t("save_prompt.dont_save"), _choose_dont, False),
        (i18n.t("btn.cancel"), dlg.close, False),
    ])
    dlg.present()
    btns[0].grab_focus()


def show_encoding_loss_dialog(
    parent: Gtk.Window,
    i18n: BaseI18n,
    encoding_label: str,
    on_save_utf8: Callable[[], None],
) -> None:
    dlg = Aero7DialogWindow(
        parent,
        title=i18n.t("app.title"),
        icon_name=APP_ICON,
        width=420,
        modal=True,
        white_client=False,
    )
    dlg.client_box.add_css_class("notepad-dialog-client")

    body = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
    body.add_css_class("notepad-dialog-body")
    body.set_valign(Gtk.Align.CENTER)

    icon = make_color_icon("dialog-warning", 32, "aero7-app-icon")
    icon.set_valign(Gtk.Align.START)
    body.append(icon)

    lbl = Gtk.Label(
        label=i18n.t("warn.encoding_loss", encoding=encoding_label),
        xalign=0.0,
    )
    lbl.add_css_class("notepad-dialog-label")
    lbl.set_wrap(True)
    lbl.set_max_width_chars(44)
    lbl.set_hexpand(True)
    body.append(lbl)
    dlg.client_box.append(body)

    def _choose_utf8() -> None:
        dlg.close()
        on_save_utf8()

    btns = dlg.add_footer_buttons([
        (i18n.t("btn.save_utf8"), _choose_utf8, True),
        (i18n.t("btn.cancel"), dlg.close, False),
    ])
    dlg.present()
    btns[0].grab_focus()


class Aero7FindDialog(Aero7DialogWindow):
    """Authentic Windows 7 Non-Modal Find Popup (#F0F0F0 + Direction GroupBox)."""

    def __init__(self, editor: Aero7NotepadWindow) -> None:
        super().__init__(
            editor,
            title=editor.i18n.t("find.title"),
            icon_name=APP_ICON,
            width=414,
            modal=False,
            white_client=False,
        )
        self.client_box.add_css_class("notepad-dialog-client")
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

        opts_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        opts_row.set_valign(Gtk.Align.END)

        self.chk_case = Gtk.CheckButton(label=i18n.t("find.match_case"))
        self.chk_case.add_css_class("notepad-check")
        self.chk_case.set_active(self.editor.match_case)
        self.chk_case.set_valign(Gtk.Align.END)
        self.chk_case.set_hexpand(True)
        self.chk_case.connect("toggled", self._on_case_toggled)
        opts_row.append(self.chk_case)

        dir_frame, self.lbl_dir, dir_inner = _make_win32_groupbox(i18n.t("find.direction"))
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
        dir_inner.append(radios)
        opts_row.append(dir_frame)
        left.append(opts_row)

        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        right.set_valign(Gtk.Align.START)

        self.btn_next = Gtk.Button(label=i18n.t("find.next"))
        self.btn_next.add_css_class("aero7-win7-btn")
        self.btn_next.add_css_class("notepad-dlg-side-btn")
        self.btn_next.add_css_class("primary")
        self.btn_next.connect("clicked", lambda _b: self._do_find())
        right.append(self.btn_next)

        self.btn_cancel = Gtk.Button(label=i18n.t("btn.cancel"))
        self.btn_cancel.add_css_class("aero7-win7-btn")
        self.btn_cancel.add_css_class("notepad-dlg-side-btn")
        self.btn_cancel.connect("clicked", lambda _b: self.close())
        right.append(self.btn_cancel)
        outer.append(right)

        self.set_default_widget(self.btn_next)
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
    """Authentic Windows 7 Non-Modal Replace Popup (#F0F0F0)."""

    def __init__(self, editor: Aero7NotepadWindow) -> None:
        super().__init__(
            editor,
            title=editor.i18n.t("replace.title"),
            icon_name=APP_ICON,
            width=436,
            modal=False,
            white_client=False,
        )
        self.client_box.add_css_class("notepad-dialog-client")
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
        self.btn_next.add_css_class("notepad-dlg-side-btn")
        self.btn_next.add_css_class("primary")
        self.btn_next.connect("clicked", lambda _b: self._do_find_next())
        right.append(self.btn_next)

        self.btn_replace = Gtk.Button(label=i18n.t("replace.one"))
        self.btn_replace.add_css_class("aero7-win7-btn")
        self.btn_replace.add_css_class("notepad-dlg-side-btn")
        self.btn_replace.connect("clicked", lambda _b: self._do_replace())
        right.append(self.btn_replace)

        self.btn_replace_all = Gtk.Button(label=i18n.t("replace.all"))
        self.btn_replace_all.add_css_class("aero7-win7-btn")
        self.btn_replace_all.add_css_class("notepad-dlg-side-btn")
        self.btn_replace_all.connect("clicked", lambda _b: self._do_replace_all())
        right.append(self.btn_replace_all)

        self.btn_cancel = Gtk.Button(label=i18n.t("btn.cancel"))
        self.btn_cancel.add_css_class("aero7-win7-btn")
        self.btn_cancel.add_css_class("notepad-dlg-side-btn")
        self.btn_cancel.connect("clicked", lambda _b: self.close())
        right.append(self.btn_cancel)
        outer.append(right)

        self.set_default_widget(self.btn_next)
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
    """Authentic Windows 7 Go To Line Dialog (#F0F0F0)."""

    def __init__(self, editor: Aero7NotepadWindow) -> None:
        super().__init__(
            editor,
            title=editor.i18n.t("goto.title"),
            icon_name=APP_ICON,
            width=286,
            modal=True,
            white_client=False,
        )
        self.client_box.add_css_class("notepad-dialog-client")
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

        self.add_footer_buttons([
            (i18n.t("goto.btn"), self._submit, True),
            (i18n.t("btn.cancel"), self.close, False),
        ])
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
    """Authentic Windows 7 Font Picker (#F0F0F0 Family / Style / Size + Etched Sample)."""

    def __init__(self, editor: Aero7NotepadWindow) -> None:
        super().__init__(
            editor,
            title=editor.i18n.t("font.title"),
            icon_name=APP_ICON,
            width=470,
            height=414,
            modal=True,
            white_client=False,
        )
        self.client_box.add_css_class("notepad-dialog-client")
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
                DYNAMIC_GLASS_CSS_PRIORITY,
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

        # Live Sample Etched Win32 GroupBox
        sample_group, _sample_title, sample_inner = _make_win32_groupbox(i18n.t("font.sample"))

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
        sample_inner.append(sample_frame)
        body.append(sample_group)

        # Full-Width Win7 Dialog Footer
        self.add_footer_buttons([
            (i18n.t("btn.ok"), self._apply_and_close, True),
            (i18n.t("btn.cancel"), self.close, False),
        ])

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


_PAPER_SIZES: list[tuple[str, str, float, float]] = [
    ("iso_a4", "A4 (210 x 297 mm)", 210.0, 297.0),
    ("na_letter", "Letter (8.5 x 11 in)", 215.9, 279.4),
    ("na_legal", "Legal (8.5 x 14 in)", 215.9, 355.6),
    ("iso_a5", "A5 (148 x 210 mm)", 148.0, 210.0),
    ("iso_b5", "B5 (176 x 250 mm)", 176.0, 250.0),
]


class Aero7PageSetupDialog(Aero7DialogWindow):
    """Authentic Windows 7 Notepad Page Setup Dialog (#F0F0F0 + Live Cairo Page Preview)."""

    def __init__(self, editor: Aero7NotepadWindow) -> None:
        i18n = editor.i18n
        super().__init__(
            editor,
            title=i18n.t("pagesetup.title"),
            icon_name=APP_ICON,
            width=516,
            modal=True,
            white_client=False,
        )
        self.client_box.add_css_class("notepad-dialog-client")
        self.editor = editor
        self._build_ui()
        self.present()

    def _build_ui(self) -> None:
        i18n = self.editor.i18n

        outer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        outer.add_css_class("notepad-dialog-body")
        self.client_box.append(outer)

        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=9)
        left.set_hexpand(True)
        outer.append(left)

        # 1. Paper GroupBox
        paper_grp, _paper_lbl, paper_in = _make_win32_groupbox(i18n.t("pagesetup.paper"))
        paper_grid = Gtk.Grid()
        paper_grid.set_row_spacing(6)
        paper_grid.set_column_spacing(10)

        lbl_sz = Gtk.Label(label=i18n.t("pagesetup.size"), xalign=0.0)
        lbl_sz.add_css_class("notepad-dialog-label")
        self.dd_paper = Gtk.DropDown.new_from_strings([label for _k, label, _w, _h in _PAPER_SIZES])
        self.dd_paper.set_hexpand(True)
        sel_idx = 0
        for idx, (key, _lbl, _w, _h) in enumerate(_PAPER_SIZES):
            if key == self.editor._page_paper_key:
                sel_idx = idx
                break
        self.dd_paper.set_selected(sel_idx)
        self.dd_paper.connect("notify::selected", lambda *_a: self.preview_area.queue_draw())

        lbl_src = Gtk.Label(label=i18n.t("pagesetup.source"), xalign=0.0)
        lbl_src.add_css_class("notepad-dialog-label")
        self.dd_source = Gtk.DropDown.new_from_strings([i18n.t("pagesetup.source_auto")])
        self.dd_source.set_hexpand(True)
        self.dd_source.set_sensitive(False)

        paper_grid.attach(lbl_sz, 0, 0, 1, 1)
        paper_grid.attach(self.dd_paper, 1, 0, 1, 1)
        paper_grid.attach(lbl_src, 0, 1, 1, 1)
        paper_grid.attach(self.dd_source, 1, 1, 1, 1)
        paper_in.append(paper_grid)
        left.append(paper_grp)

        # 2. Orientation + Margins Row
        mid_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)

        orient_grp, _orient_lbl, orient_in = _make_win32_groupbox(i18n.t("pagesetup.orientation"))
        self.rad_portrait = Gtk.CheckButton(label=i18n.t("pagesetup.portrait"))
        self.rad_portrait.add_css_class("notepad-check")
        self.rad_landscape = Gtk.CheckButton(label=i18n.t("pagesetup.landscape"))
        self.rad_landscape.add_css_class("notepad-check")
        self.rad_landscape.set_group(self.rad_portrait)
        if self.editor._page_landscape:
            self.rad_landscape.set_active(True)
        else:
            self.rad_portrait.set_active(True)
        self.rad_portrait.connect("toggled", lambda *_a: self.preview_area.queue_draw())
        self.rad_landscape.connect("toggled", lambda *_a: self.preview_area.queue_draw())
        orient_in.append(self.rad_portrait)
        orient_in.append(self.rad_landscape)
        mid_row.append(orient_grp)

        margin_grp, _margin_lbl, margin_in = _make_win32_groupbox(i18n.t("pagesetup.margins"))
        margin_grp.set_hexpand(True)
        mgrid = Gtk.Grid()
        mgrid.set_row_spacing(5)
        mgrid.set_column_spacing(8)

        self._margin_entries: dict[str, Gtk.Entry] = {}
        margin_specs = [
            ("left", "pagesetup.left", 0, 0),
            ("right", "pagesetup.right", 2, 0),
            ("top", "pagesetup.top", 0, 1),
            ("bottom", "pagesetup.bottom", 2, 1),
        ]
        for key, i18n_key, col, row in margin_specs:
            mlbl = Gtk.Label(label=i18n.t(i18n_key), xalign=0.0)
            mlbl.add_css_class("notepad-dialog-label")
            ment = Gtk.Entry()
            ment.add_css_class("notepad-entry")
            ment.set_width_chars(6)
            val = self.editor._page_margins_mm.get(key, 20.0)
            ment.set_text(f"{val:g}")
            ment.connect("changed", lambda *_a: self.preview_area.queue_draw())
            self._margin_entries[key] = ment
            mgrid.attach(mlbl, col, row, 1, 1)
            mgrid.attach(ment, col + 1, row, 1, 1)
        margin_in.append(mgrid)
        mid_row.append(margin_grp)
        left.append(mid_row)

        # 3. Header & Footer Entries
        hf_grid = Gtk.Grid()
        hf_grid.set_row_spacing(6)
        hf_grid.set_column_spacing(8)

        lbl_h = Gtk.Label(label=i18n.t("pagesetup.header"), xalign=0.0)
        lbl_h.add_css_class("notepad-dialog-label")
        self.ent_header = Gtk.Entry()
        self.ent_header.add_css_class("notepad-entry")
        self.ent_header.set_hexpand(True)
        self.ent_header.set_text(self.editor._page_header)

        lbl_f = Gtk.Label(label=i18n.t("pagesetup.footer"), xalign=0.0)
        lbl_f.add_css_class("notepad-dialog-label")
        self.ent_footer = Gtk.Entry()
        self.ent_footer.add_css_class("notepad-entry")
        self.ent_footer.set_hexpand(True)
        initial_footer = (
            i18n.t("pagesetup.default_footer")
            if self.editor._page_footer is None
            else self.editor._page_footer
        )
        self.ent_footer.set_text(initial_footer)

        hf_grid.attach(lbl_h, 0, 0, 1, 1)
        hf_grid.attach(self.ent_header, 1, 0, 1, 1)
        hf_grid.attach(lbl_f, 0, 1, 1, 1)
        hf_grid.attach(self.ent_footer, 1, 1, 1, 1)
        left.append(hf_grid)

        # 4. Right Preview GroupBox
        prev_grp, _prev_lbl, prev_in = _make_win32_groupbox(i18n.t("pagesetup.preview"))
        self.preview_area = Gtk.DrawingArea()
        self.preview_area.set_content_width(130)
        self.preview_area.set_content_height(186)
        self.preview_area.set_draw_func(self._draw_preview)
        prev_in.append(self.preview_area)
        outer.append(prev_grp)

        self.add_footer_buttons([
            (i18n.t("btn.ok"), self._apply_and_close, True),
            (i18n.t("btn.cancel"), self.close, False),
        ])

    def _read_margin(self, key: str, default: float) -> float:
        try:
            v = float(self._margin_entries[key].get_text().strip())
            return max(0.0, min(80.0, v))
        except (KeyError, ValueError):
            return default

    def _draw_preview(self, _area: Gtk.DrawingArea, cr: Any, w: int, h: int) -> None:
        landscape = self.rad_landscape.get_active()
        idx = int(self.dd_paper.get_selected())
        if 0 <= idx < len(_PAPER_SIZES):
            _k, _lbl, pw_mm, ph_mm = _PAPER_SIZES[idx]
        else:
            pw_mm, ph_mm = 210.0, 297.0
        if landscape:
            pw_mm, ph_mm = ph_mm, pw_mm

        avail_w = max(40.0, w - 20.0)
        avail_h = max(40.0, h - 20.0)
        scale = min(avail_w / pw_mm, avail_h / ph_mm)
        sheet_w = pw_mm * scale
        sheet_h = ph_mm * scale
        ox = round((w - sheet_w) / 2.0) + 0.5
        oy = round((h - sheet_h) / 2.0) + 0.5

        # Crisp Win7 drop shadow + white page sheet
        cr.set_source_rgba(0.0, 0.0, 0.0, 0.24)
        cr.rectangle(ox + 2.5, oy + 2.5, sheet_w, sheet_h)
        cr.fill()

        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.rectangle(ox, oy, sheet_w, sheet_h)
        cr.fill()
        cr.set_source_rgb(0.45, 0.50, 0.56)
        cr.set_line_width(1.0)
        cr.rectangle(ox, oy, sheet_w, sheet_h)
        cr.stroke()

        ml = self._read_margin("left", 20.0) * scale
        mr = self._read_margin("right", 20.0) * scale
        mt = self._read_margin("top", 25.0) * scale
        mb = self._read_margin("bottom", 25.0) * scale

        ix = ox + ml
        iy = oy + mt
        iw = max(8.0, sheet_w - ml - mr)
        ih = max(12.0, sheet_h - mt - mb)

        # Dashed margin guide
        cr.save()
        cr.set_source_rgb(0.62, 0.68, 0.76)
        cr.set_line_width(0.8)
        cr.set_dash([2.0, 2.0])
        cr.rectangle(ix, iy, iw, ih)
        cr.stroke()
        cr.restore()

        # Miniature Greeked text lines
        cr.set_source_rgb(0.54, 0.58, 0.64)
        cr.set_line_width(1.0)
        y = iy + 5.0
        line_idx = 0
        while y < iy + ih - 4.0:
            frac = 0.72 if (line_idx % 4 == 3) else 0.94
            cr.move_to(ix + 2.0, y)
            cr.line_to(ix + 2.0 + max(4.0, (iw - 4.0) * frac), y)
            cr.stroke()
            y += 4.5
            line_idx += 1

    def _apply_and_close(self) -> None:
        idx = int(self.dd_paper.get_selected())
        if 0 <= idx < len(_PAPER_SIZES):
            self.editor._page_paper_key = _PAPER_SIZES[idx][0]
        self.editor._page_landscape = self.rad_landscape.get_active()
        for key, default in (("left", 20.0), ("right", 20.0), ("top", 25.0), ("bottom", 25.0)):
            self.editor._page_margins_mm[key] = self._read_margin(key, default)
        self.editor._page_header = self.ent_header.get_text()
        self.editor._page_footer = self.ent_footer.get_text()
        self.editor._sync_gtk_page_setup()
        self.close()


class Aero7SaveAsDialog(Aero7DialogWindow):
    """Authentic Windows 7 Save As Options Dialog preserving Encoding & Line Ending."""

    def __init__(
        self,
        editor: Aero7NotepadWindow,
        on_saved: Callable[[], None] | None = None,
    ) -> None:
        i18n = editor.i18n
        super().__init__(
            editor,
            title=i18n.t("dlg.save_title"),
            icon_name=APP_ICON,
            width=456,
            modal=True,
            white_client=False,
        )
        self.client_box.add_css_class("notepad-dialog-client")
        self.editor = editor
        self._on_saved = on_saved
        self._folder = (
            editor.current_path.parent
            if (editor.current_path is not None and editor.current_path.parent.is_dir())
            else Path.home()
        )
        self._build_ui()
        self.present()
        self.ent_name.grab_focus()
        self.ent_name.select_region(0, -1)

    def _build_ui(self) -> None:
        i18n = self.editor.i18n
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        body.add_css_class("notepad-dialog-body")
        self.client_box.append(body)

        grid = Gtk.Grid()
        grid.set_row_spacing(8)
        grid.set_column_spacing(8)

        lbl_dir = Gtk.Label(label=i18n.t("save_as.folder"), xalign=0.0)
        lbl_dir.add_css_class("notepad-dialog-label")
        dir_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        dir_row.set_hexpand(True)
        self.ent_dir = Gtk.Entry()
        self.ent_dir.add_css_class("notepad-entry")
        self.ent_dir.set_hexpand(True)
        self.ent_dir.set_text(str(self._folder))
        dir_row.append(self.ent_dir)

        btn_browse = Gtk.Button(label=i18n.t("save_as.browse"))
        btn_browse.add_css_class("aero7-win7-btn")
        btn_browse.connect("clicked", lambda _b: self._browse_target())
        dir_row.append(btn_browse)

        lbl_name = Gtk.Label(label=i18n.t("save_as.filename"), xalign=0.0)
        lbl_name.add_css_class("notepad-dialog-label")
        self.ent_name = Gtk.Entry()
        self.ent_name.add_css_class("notepad-entry")
        self.ent_name.set_hexpand(True)
        init_name = (
            self.editor.current_path.name
            if self.editor.current_path is not None
            else f"{i18n.t('doc.untitled')}.txt"
        )
        self.ent_name.set_text(init_name)
        self.ent_name.connect("activate", lambda _e: self._do_save())

        lbl_enc = Gtk.Label(label=i18n.t("save_as.encoding"), xalign=0.0)
        lbl_enc.add_css_class("notepad-dialog-label")
        self.dd_enc = Gtk.DropDown.new_from_strings(STATUS_ENCODINGS)
        self.dd_enc.set_hexpand(True)
        try:
            self.dd_enc.set_selected(STATUS_ENCODINGS.index(self.editor.encoding))
        except ValueError:
            self.dd_enc.set_selected(0)

        lbl_eol = Gtk.Label(label=i18n.t("save_as.line_ending"), xalign=0.0)
        lbl_eol.add_css_class("notepad-dialog-label")
        self._eol_codes = ["LF", "CRLF"]
        self.dd_eol = Gtk.DropDown.new_from_strings(
            [i18n.t("status.eol_lf"), i18n.t("status.eol_crlf")]
        )
        self.dd_eol.set_hexpand(True)
        self.dd_eol.set_selected(1 if self.editor.line_ending == "CRLF" else 0)

        grid.attach(lbl_dir, 0, 0, 1, 1)
        grid.attach(dir_row, 1, 0, 1, 1)
        grid.attach(lbl_name, 0, 1, 1, 1)
        grid.attach(self.ent_name, 1, 1, 1, 1)
        grid.attach(lbl_enc, 0, 2, 1, 1)
        grid.attach(self.dd_enc, 1, 2, 1, 1)
        grid.attach(lbl_eol, 0, 3, 1, 1)
        grid.attach(self.dd_eol, 1, 3, 1, 1)
        body.append(grid)

        self.add_footer_buttons([
            (i18n.t("save_as.save"), self._do_save, True),
            (i18n.t("btn.cancel"), self.close, False),
        ])

    def _browse_target(self) -> None:
        i18n = self.editor.i18n
        cur_dir = Path(self.ent_dir.get_text().strip() or str(Path.home())).expanduser()
        if not cur_dir.is_dir():
            cur_dir = Path.home()
        cur_name = self.ent_name.get_text().strip()
        enc_idx = int(self.dd_enc.get_selected())
        cur_enc = STATUS_ENCODINGS[enc_idx] if 0 <= enc_idx < len(STATUS_ENCODINGS) else "UTF-8"
        extra_default = 0
        for idx, (eid, _lbl) in enumerate(DIALOG_ENCODING_OPTIONS):
            if eid == cur_enc:
                extra_default = idx
                break

        def _on_selected(path_str: str, chosen_enc: str | None = None) -> None:
            p = Path(path_str)
            self.ent_dir.set_text(str(p.parent))
            self.ent_name.set_text(p.name)
            if chosen_enc and chosen_enc in STATUS_ENCODINGS:
                self.dd_enc.set_selected(STATUS_ENCODINGS.index(chosen_enc))

        save_file_dialog(
            self,
            title=i18n.t("dlg.save_title"),
            initial_dir=cur_dir,
            initial_name=cur_name,
            filters=self.editor._file_dialog_filters(),
            extra_label=i18n.t("save_as.encoding"),
            extra_options=DIALOG_ENCODING_OPTIONS,
            extra_default=extra_default,
            on_select=_on_selected,
            confirm_overwrite=False,
            i18n=i18n,
        )

    def _do_save(self) -> None:
        folder_txt = self.ent_dir.get_text().strip()
        name_txt = self.ent_name.get_text().strip()
        if not name_txt:
            self.ent_name.grab_focus()
            return
        folder = Path(folder_txt).expanduser() if folder_txt else Path.home()
        target = Path(name_txt).expanduser() if Path(name_txt).is_absolute() else (folder / name_txt)

        chosen_enc = self.editor.encoding
        enc_idx = int(self.dd_enc.get_selected())
        if 0 <= enc_idx < len(STATUS_ENCODINGS):
            chosen_enc = STATUS_ENCODINGS[enc_idx]
        chosen_eol = self.editor.line_ending
        eol_idx = int(self.dd_eol.get_selected())
        if 0 <= eol_idx < len(self._eol_codes):
            chosen_eol = self._eol_codes[eol_idx]

        def _after_save() -> None:
            self.close()
            if self._on_saved is not None:
                self._on_saved()

        self.editor._write_to_path(
            target,
            encoding=chosen_enc,
            line_ending=chosen_eol,
            on_saved=_after_save,
            dialog_parent=self,
        )


class Aero7AboutDialog(Aero7DialogWindow):
    """Authentic Windows 7 About Aero7 Notepad Dialog (#F0F0F0)."""

    def __init__(self, editor: Aero7NotepadWindow) -> None:
        i18n = editor.i18n
        super().__init__(
            editor,
            title=i18n.t("about.title"),
            icon_name=APP_ICON,
            width=420,
            modal=True,
            white_client=False,
        )
        self.client_box.add_css_class("notepad-dialog-client")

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

        btns = self.add_footer_buttons([(i18n.t("btn.ok"), self.close, True)])
        self.present()
        btns[0].grab_focus()


# ---------------------------------------------------------------------------
# Main Aero7 Notepad Window
# ---------------------------------------------------------------------------


def resolve_notepad_word_wrap_state(word_wrap: bool, statusbar_pref: bool) -> dict[str, bool]:
    """
    Classic Win7 `notepad.exe` Word Wrap / Status Bar / Go To state machine:
      - When `word_wrap` is ON: Status Bar is hidden, View->Status Bar is disabled, Edit->Go To... is disabled.
      - When `word_wrap` is OFF: Status Bar restores `statusbar_pref`, and both menu items are re-enabled.
    """
    wrap = bool(word_wrap)
    pref = bool(statusbar_pref)
    return {
        "statusbar_visible": False if wrap else pref,
        "statusbar_sensitive": not wrap,
        "goto_sensitive": not wrap,
    }


class Aero7NotepadWindow(Aero7AppWindow):
    """1:1 Windows 7 Ultimate notepad.exe window."""

    def __init__(
        self,
        app: Gtk.Application,
        initial_path: Path | None = None,
        initial_dialog: str | None = None,
    ) -> None:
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
        self.set_size_request(360, 240)

        self.i18n = BaseI18n(STRINGS, self.gsettings)
        self._prefs = load_prefs()

        self.current_path: Path | None = None
        self.encoding: str = "UTF-8"
        self.line_ending: str = "LF"
        self.word_wrap: bool = bool(self._prefs["word_wrap"])
        self._statusbar_pref: bool = bool(self._prefs["show_statusbar"])
        self.show_statusbar: bool = resolve_notepad_word_wrap_state(
            self.word_wrap, self._statusbar_pref
        )["statusbar_visible"]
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
        self._closing_prompt_open: bool = False
        self._open_menu_btn: Gtk.Button | None = None
        self._active_win32_menu: Win32MenuPopover | None = None

        # Session print & classic Page Setup persistence
        self._print_settings: Gtk.PrintSettings | None = None
        self._page_setup: Gtk.PageSetup | None = None
        self._page_paper_key: str = "iso_a4"
        self._page_landscape: bool = False
        self._page_margins_mm: dict[str, float] = {
            "left": 20.0,
            "right": 20.0,
            "top": 25.0,
            "bottom": 25.0,
        }
        self._page_header: str = "&f"
        self._page_footer: str | None = None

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
                DYNAMIC_GLASS_CSS_PRIORITY,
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

        self.connect_gsettings_signal(
            "changed::theme-language",
            self._on_theme_language_changed,
        )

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

        if initial_dialog:
            GLib.timeout_add(160, self._open_initial_dialog_once, initial_dialog)

    def _open_initial_dialog_once(self, dialog_name: str) -> bool:
        self.open_dialog_by_name(dialog_name)
        return False

    def open_dialog_by_name(self, dialog_name: str) -> None:
        key = (dialog_name or "").strip().lower()
        if key == "find":
            self.action_find()
        elif key == "replace":
            self.action_replace()
        elif key == "goto":
            self.action_goto()
        elif key == "font":
            self.action_font()
        elif key in ("page-setup", "pagesetup"):
            self.action_page_setup()
        elif key == "about":
            self.action_about()

    # ------------------------------------------------------------------
    # UI Construction
    # ------------------------------------------------------------------

    def _build_menubar(self) -> None:
        self.menubar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        self.menubar.add_css_class("aero7-menubar")
        self.menubar.add_css_class("notepad-menubar")

        self._menu_btns: dict[str, Gtk.Button] = {}
        self.menu_bar_ctrl = Win32MenuBarController(menubar=self.menubar, window=self)
        menu_specs = [
            ("file", "menu.file", self._build_file_menu),
            ("edit", "menu.edit", self._build_edit_menu),
            ("format", "menu.format", self._build_format_menu),
            ("view", "menu.view", self._build_view_menu),
            ("help", "menu.help", self._build_help_menu),
        ]
        for key, i18n_key, builder in menu_specs:
            btn = Gtk.Button(label=self.i18n.t(i18n_key))
            btn.add_css_class("aero7-menu-btn")
            self.menubar.append(btn)
            self._menu_btns[key] = btn
            self.menu_bar_ctrl.register(btn, builder)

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

        # Replace GTK4 stock TextView context menu with authentic Win32MenuPopover
        editor_rclick = Gtk.GestureClick(button=3)
        editor_rclick.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        editor_rclick.connect("pressed", self._on_editor_context_menu)
        self.text_view.add_controller(editor_rclick)

        self.scrolled = Gtk.ScrolledWindow()
        self.scrolled.add_css_class("notepad-scroll")
        self.scrolled.set_overlay_scrolling(False)
        self.scrolled.set_hexpand(True)
        self.scrolled.set_vexpand(True)
        self.scrolled.set_child(self.text_view)
        self.client_box.append(self.scrolled)

    def _build_statusbar(self) -> None:
        """1:1 Windows 7 minimal 22px #F0F0F0 status bar: left groove + divider + Ln/Col + dotted grip."""
        self.statusbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        self.statusbar.add_css_class("aero7-statusbar")
        self.statusbar.add_css_class("notepad-statusbar")

        self.status_groove = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        self.status_groove.add_css_class("notepad-status-groove")
        self.status_groove.set_hexpand(True)
        self.statusbar.append(self.status_groove)

        self.lbl_cursor = Gtk.Label(label="Ln 1, Col 1", xalign=0.0)
        self.lbl_cursor.add_css_class("notepad-status-cell")
        self.lbl_cursor.add_css_class("notepad-status-cursor")
        self.lbl_cursor.set_size_request(192, -1)
        self.statusbar.append(self.lbl_cursor)

        # Classic Win7 3-row diagonal dotted resize grip (SBARS_SIZEGRIP)
        self.status_grip = Gtk.DrawingArea()
        self.status_grip.add_css_class("notepad-status-grip")
        self.status_grip.set_content_width(14)
        self.status_grip.set_content_height(19)
        self.status_grip.set_valign(Gtk.Align.END)
        self.status_grip.set_draw_func(self._draw_status_grip)

        grip_drag = Gtk.GestureClick(button=1)
        grip_drag.connect("pressed", self._on_grip_pressed)
        self.status_grip.add_controller(grip_drag)
        self.statusbar.append(self.status_grip)

        # Right-click context menu on status bar for optional quick Encoding/EOL switching
        sb_rclick = Gtk.GestureClick(button=3)
        sb_rclick.connect("pressed", self._on_statusbar_context_menu)
        self.statusbar.add_controller(sb_rclick)

        self.client_box.append(self.statusbar)

    def _draw_status_grip(self, _area: Gtk.DrawingArea, cr: Any, w: int, h: int) -> None:
        # 3-row lower-right diagonal Win7 status bar grip dots (6 embossed 2x2 dots)
        step = 4
        base_x = w - 4
        base_y = h - 4
        coords = [
            (base_x, base_y),
            (base_x - step, base_y),
            (base_x - 2 * step, base_y),
            (base_x, base_y - step),
            (base_x - step, base_y - step),
            (base_x, base_y - 2 * step),
        ]
        for dx, dy in coords:
            cr.set_source_rgb(0.62, 0.62, 0.62)
            cr.rectangle(dx - 1, dy - 1, 2, 2)
            cr.fill()
            cr.set_source_rgb(1.0, 1.0, 1.0)
            cr.rectangle(dx, dy, 1, 1)
            cr.fill()

    def _on_grip_pressed(self, gesture: Gtk.GestureClick, _n: int, _x: float, _y: float) -> None:
        native = self.get_native()
        surface = native.get_surface() if native is not None else None
        if surface is not None and isinstance(surface, Gdk.Toplevel):
            ev = gesture.get_current_event()
            dev = ev.get_device() if ev is not None else None
            ts = ev.get_time() if ev is not None else Gdk.CURRENT_TIME
            if dev is not None:
                try:
                    surface.begin_resize(Gdk.SurfaceEdge.SOUTH_EAST, dev, 1, 0.0, 0.0, ts)
                except Exception:
                    pass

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
    # Win32MenuPopover Dropdown & Context Menu Helpers
    # ------------------------------------------------------------------

    def _close_active_win32_menu(self) -> None:
        if self._open_menu_btn is not None:
            self._open_menu_btn.remove_css_class("menu-open")
            self._open_menu_btn = None
        if self._active_win32_menu is not None:
            pop = self._active_win32_menu
            self._active_win32_menu = None
            try:
                pop.close_submenus()
                pop.popdown()
            except Exception:
                pass
            try:
                if pop.get_parent() is not None:
                    pop.unparent()
            except Exception:
                pass

    def _begin_menu(self, anchor: Gtk.Widget, *, min_width: int = 196) -> Win32MenuPopover:
        self._close_active_win32_menu()
        pop = Win32MenuPopover(anchor, min_width=min_width)
        pop.set_position(Gtk.PositionType.BOTTOM)
        self._active_win32_menu = pop

        if isinstance(anchor, Gtk.Button) and anchor.has_css_class("aero7-menu-btn"):
            anchor.add_css_class("menu-open")
            self._open_menu_btn = anchor

            def _on_closed(_p: Gtk.Popover, btn: Gtk.Button = anchor) -> None:
                btn.remove_css_class("menu-open")
                if self._open_menu_btn is btn:
                    self._open_menu_btn = None

            pop.connect("closed", _on_closed)
        return pop

    def _build_file_menu(self, anchor: Gtk.Widget) -> Win32MenuPopover:
        self._close_active_win32_menu()
        pop = Win32MenuPopover(anchor, min_width=220)
        pop.set_position(Gtk.PositionType.BOTTOM)
        t = self.i18n.t
        can_save = (not self._loading_active) and (not self._read_only)
        can_act = not self._loading_active
        pop.add_item(t("file.new"), self.action_new, shortcut="Ctrl+N")
        pop.add_item(t("file.new_window"), self.action_new_window, shortcut="Ctrl+Shift+N")
        pop.add_item(t("file.open"), self.action_open, shortcut="Ctrl+O")
        pop.add_item(t("file.save"), self.action_save, shortcut="Ctrl+S", sensitive=can_save)
        pop.add_item(t("file.save_as"), self.action_save_as, shortcut="Ctrl+Shift+S", sensitive=can_act)
        pop.add_separator()
        pop.add_item(t("file.page_setup"), self.action_page_setup, sensitive=can_act)
        pop.add_item(t("file.print"), self.action_print, shortcut="Ctrl+P", sensitive=can_act)
        pop.add_separator()
        pop.add_item(t("file.exit"), self.close, shortcut="Ctrl+Q")
        return pop

    def _open_file_menu(self, _anchor: Gtk.Widget | None = None) -> None:
        self.menu_bar_ctrl.open_index(0, focus_first=False)

    def _build_edit_menu(self, anchor: Gtk.Widget) -> Win32MenuPopover:
        self._close_active_win32_menu()
        pop = Win32MenuPopover(anchor, min_width=216)
        pop.set_position(Gtk.PositionType.BOTTOM)
        t = self.i18n.t
        editable = (not self._loading_active) and (not self._read_only)
        can_undo = editable and self.buffer.get_can_undo()
        can_redo = editable and self.buffer.get_can_redo()
        has_sel = self.buffer.get_has_selection()
        has_text = (not self._loading_active) and (self.buffer.get_char_count() > 0)

        pop.add_item(t("edit.undo"), self.action_undo, shortcut="Ctrl+Z", sensitive=can_undo)
        pop.add_item(t("edit.redo"), self.action_redo, shortcut="Ctrl+Y", sensitive=can_redo)
        pop.add_separator()
        pop.add_item(t("edit.cut"), self.action_cut, shortcut="Ctrl+X", sensitive=(editable and has_sel))
        pop.add_item(t("edit.copy"), self.action_copy, shortcut="Ctrl+C", sensitive=has_sel)
        pop.add_item(t("edit.paste"), self.action_paste, shortcut="Ctrl+V", sensitive=editable)
        pop.add_item(t("edit.delete"), self.action_delete, shortcut="Del", sensitive=(editable and has_sel))
        pop.add_separator()
        pop.add_item(t("edit.find"), self.action_find, shortcut="Ctrl+F", sensitive=has_text)
        pop.add_item(t("edit.find_next"), self.action_find_next, shortcut="F3", sensitive=has_text)
        pop.add_item(t("edit.replace"), self.action_replace, shortcut="Ctrl+H", sensitive=editable)
        pop.add_item(
            t("edit.goto"),
            self.action_goto,
            shortcut="Ctrl+G",
            sensitive=(not self._loading_active and not self.word_wrap),
        )
        pop.add_separator()
        pop.add_item(t("edit.select_all"), self.action_select_all, shortcut="Ctrl+A", sensitive=(not self._loading_active))
        pop.add_item(t("edit.time_date"), self.action_time_date, shortcut="F5", sensitive=editable)
        return pop

    def _open_edit_menu(self, _anchor: Gtk.Widget | None = None) -> None:
        self.menu_bar_ctrl.open_index(1, focus_first=False)

    def _build_format_menu(self, anchor: Gtk.Widget) -> Win32MenuPopover:
        self._close_active_win32_menu()
        pop = Win32MenuPopover(anchor, min_width=184)
        pop.set_position(Gtk.PositionType.BOTTOM)
        t = self.i18n.t
        pop.add_item(t("format.word_wrap"), self.action_toggle_word_wrap, checked=self.word_wrap)
        pop.add_item(t("format.font"), self.action_font)
        return pop

    def _open_format_menu(self, _anchor: Gtk.Widget | None = None) -> None:
        self.menu_bar_ctrl.open_index(2, focus_first=False)

    def _build_view_menu(self, anchor: Gtk.Widget) -> Win32MenuPopover:
        self._close_active_win32_menu()
        pop = Win32MenuPopover(anchor, min_width=192)
        pop.set_position(Gtk.PositionType.BOTTOM)
        t = self.i18n.t

        def _build_zoom(sub: Win32MenuPopover) -> None:
            sub.add_item(
                t("view.zoom_in"),
                self.zoom_in,
                shortcut="Ctrl+Plus",
                sensitive=self.zoom_percent < ZOOM_MAX,
            )
            sub.add_item(
                t("view.zoom_out"),
                self.zoom_out,
                shortcut="Ctrl+Minus",
                sensitive=self.zoom_percent > ZOOM_MIN,
            )
            sub.add_item(
                t("view.zoom_reset"),
                self.zoom_reset,
                shortcut="Ctrl+0",
                sensitive=self.zoom_percent != 100,
            )

        pop.add_submenu(t("view.zoom"), _build_zoom)
        pop.add_separator()
        pop.add_item(
            t("view.status_bar"),
            self.action_toggle_statusbar,
            checked=(self.show_statusbar and not self.word_wrap),
            sensitive=(not self.word_wrap),
        )
        return pop

    def _open_view_menu(self, _anchor: Gtk.Widget | None = None) -> None:
        self.menu_bar_ctrl.open_index(3, focus_first=False)

    def _build_help_menu(self, anchor: Gtk.Widget) -> Win32MenuPopover:
        self._close_active_win32_menu()
        pop = Win32MenuPopover(anchor, min_width=196)
        pop.set_position(Gtk.PositionType.BOTTOM)
        pop.add_item(self.i18n.t("help.view_help"), self.action_view_help, shortcut="F1")
        pop.add_separator()
        pop.add_item(self.i18n.t("help.about"), self.action_about)
        return pop

    def _open_help_menu(self, _anchor: Gtk.Widget | None = None) -> None:
        self.menu_bar_ctrl.open_index(4, focus_first=False)

    def _open_editor_context_menu(self, x: float | None = None, y: float | None = None) -> None:
        """Open authentic Windows 7 Win32MenuPopover right-click menu for the text editor."""
        pop = self._begin_menu(self.text_view, min_width=196)
        t = self.i18n.t
        editable = (not self._loading_active) and (not self._read_only)
        can_undo = editable and self.buffer.get_can_undo()
        has_sel = self.buffer.get_has_selection()
        has_text = (not self._loading_active) and (self.buffer.get_char_count() > 0)

        pop.add_item(t("edit.undo"), self.action_undo, shortcut="Ctrl+Z", sensitive=can_undo)
        pop.add_separator()
        pop.add_item(t("edit.cut"), self.action_cut, shortcut="Ctrl+X", sensitive=(editable and has_sel))
        pop.add_item(t("edit.copy"), self.action_copy, shortcut="Ctrl+C", sensitive=has_sel)
        pop.add_item(t("edit.paste"), self.action_paste, shortcut="Ctrl+V", sensitive=editable)
        pop.add_item(t("edit.delete"), self.action_delete, shortcut="Del", sensitive=(editable and has_sel))
        pop.add_separator()
        pop.add_item(t("edit.select_all"), self.action_select_all, shortcut="Ctrl+A", sensitive=has_text)
        pop.popup_at(x, y)

    def _on_editor_context_menu(
        self,
        gesture: Gtk.GestureClick,
        _n: int,
        x: float,
        y: float,
    ) -> None:
        gesture.set_state(Gtk.EventSequenceState.CLAIMED)
        self.text_view.grab_focus()
        self._open_editor_context_menu(x, y)

    def _on_statusbar_context_menu(self, _gesture: Gtk.GestureClick, _n: int, x: float, y: float) -> None:
        pop = self._begin_menu(self.statusbar, min_width=184)
        pop.set_position(Gtk.PositionType.TOP)
        t = self.i18n.t

        def _build_enc(sub: Win32MenuPopover) -> None:
            for enc in STATUS_ENCODINGS:
                sub.add_item(
                    enc,
                    lambda e=enc: self._set_encoding(e),
                    checked=(self.encoding == enc),
                    radio=True,
                )

        def _build_eol(sub: Win32MenuPopover) -> None:
            for code, key in (("LF", "status.eol_lf"), ("CRLF", "status.eol_crlf")):
                sub.add_item(
                    t(key),
                    lambda c=code: self._set_line_ending(c),
                    checked=(self.line_ending == code),
                    radio=True,
                )

        pop.add_submenu(t("status.encoding"), _build_enc)
        pop.add_submenu(t("status.line_ending"), _build_eol)
        pop.popup_at(x, y)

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
            if keyval == Gdk.KEY_F1 and not shift:
                self.action_view_help()
                return True
            if keyval == Gdk.KEY_F3:
                self.action_find_next(reverse=shift)
                return True
            if keyval == Gdk.KEY_F5 and not shift:
                self.action_time_date()
                return True
            if keyval == Gdk.KEY_Menu or (keyval == Gdk.KEY_F10 and shift):
                self._open_editor_context_menu()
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
                    if not self.word_wrap:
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

    def _confirm_unsaved(
        self,
        on_proceed: Callable[[], None],
        *,
        on_closed: Callable[[], None] | None = None,
    ) -> None:
        if not self.buffer.get_modified():
            if on_closed is not None:
                on_closed()
            on_proceed()
            return
        show_save_changes_dialog(
            self,
            self.i18n,
            self._display_doc_name(),
            on_save=lambda: self.action_save(on_saved=on_proceed),
            on_dont_save=on_proceed,
            on_closed=on_closed,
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

    def _file_dialog_filters(self) -> list[tuple[str, list[str]]]:
        t = self.i18n.t
        return [
            (
                t("filter.text"),
                [
                    "*.txt",
                    "*.log",
                    "*.md",
                    "*.ini",
                    "*.cfg",
                    "*.conf",
                    "*.json",
                    "*.py",
                    "*.sh",
                    "*.xml",
                    "*.yaml",
                    "*.yml",
                    "*.csv",
                ],
            ),
            (t("filter.all"), ["*"]),
        ]

    def action_open(self) -> None:
        self._confirm_unsaved(self._open_file_dialog)

    def _open_file_dialog(self) -> None:
        init_dir = (
            self.current_path.parent
            if (self.current_path is not None and self.current_path.parent.is_dir())
            else Path.home()
        )
        default_idx = 0
        for idx, (eid, _lbl) in enumerate(DIALOG_ENCODING_OPTIONS):
            if eid == self.encoding:
                default_idx = idx
                break

        def _on_selected(path_str: str, chosen_enc: str | None = None) -> None:
            forced = chosen_enc if (chosen_enc and chosen_enc != "UTF-8") else None
            self.load_file(Path(path_str), forced_encoding=forced)

        open_file_dialog(
            self,
            title=self.i18n.t("dlg.open_title"),
            initial_dir=init_dir,
            filters=self._file_dialog_filters(),
            extra_label=self.i18n.t("save_as.encoding"),
            extra_options=DIALOG_ENCODING_OPTIONS,
            extra_default=default_idx,
            on_select=_on_selected,
            i18n=self.i18n,
        )

    def load_file(self, path: Path, *, forced_encoding: str | None = None) -> None:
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
            self._load_large_file_async(path, st.st_size, forced_encoding=forced_encoding)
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

        if forced_encoding:
            text, encoding = decode_with_encoding(raw, forced_encoding)
        else:
            text, encoding = detect_and_decode(raw, prefer_ja=(self.i18n.lang == "ja"))
        eol = detect_line_ending(text)
        normalized = normalize_to_lf(text)
        normalized, dot_log_applied = apply_dot_log_if_needed(normalized, lang=self.i18n.lang)

        self._large_file_mode = False
        self._large_file_size = 0
        self._large_wrap_auto_off = False
        self.info_bar.set_visible(False)
        self._set_read_only(False)

        self.buffer.begin_irreversible_action()
        self.buffer.set_text(normalized)
        self.buffer.end_irreversible_action()
        if dot_log_applied:
            self.buffer.place_cursor(self.buffer.get_end_iter())
            self.text_view.scroll_mark_onscreen(self.buffer.get_insert())
            self.buffer.set_modified(True)
        else:
            self.buffer.place_cursor(self.buffer.get_start_iter())
            self.buffer.set_modified(False)

        self.current_path = path
        self.encoding = encoding
        self.line_ending = eol
        self._update_title()
        self._update_status_all()
        self.text_view.grab_focus()

    def _load_large_file_async(
        self,
        path: Path,
        file_size: int,
        *,
        forced_encoding: str | None = None,
    ) -> None:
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
                if forced_encoding:
                    text, encoding = decode_with_encoding(raw, forced_encoding)
                else:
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

        self._chunk_idle_id = GLib.idle_add(_insert_slice, priority=GLib.PRIORITY_LOW)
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

    def _sync_gtk_page_setup(self) -> None:
        try:
            ps = self._page_setup or Gtk.PageSetup()
            ps.set_paper_size(Gtk.PaperSize.new(self._page_paper_key))
            ps.set_orientation(
                Gtk.PageOrientation.LANDSCAPE
                if self._page_landscape
                else Gtk.PageOrientation.PORTRAIT
            )
            ps.set_left_margin(self._page_margins_mm.get("left", 20.0), Gtk.Unit.MM)
            ps.set_right_margin(self._page_margins_mm.get("right", 20.0), Gtk.Unit.MM)
            ps.set_top_margin(self._page_margins_mm.get("top", 25.0), Gtk.Unit.MM)
            ps.set_bottom_margin(self._page_margins_mm.get("bottom", 25.0), Gtk.Unit.MM)
            self._page_setup = ps
        except Exception:
            pass

    def action_page_setup(self) -> None:
        if self._loading_active:
            return
        Aero7PageSetupDialog(self)

    def _build_print_font_desc(self) -> Pango.FontDescription:
        desc = Pango.FontDescription()
        desc.set_family(self.font_family)
        desc.set_size(int(max(6, min(72, self.font_size)) * Pango.SCALE))
        if "bold" in self.font_style:
            desc.set_weight(Pango.Weight.BOLD)
        if "italic" in self.font_style:
            desc.set_style(Pango.Style.ITALIC)
        return desc

    @staticmethod
    def _parse_print_zones(
        template: str,
        *,
        doc_name: str,
        page_num: int,
        now: datetime,
    ) -> tuple[str, str, str]:
        """Parse `&l` (left), `&c` (center), `&r` (right) header/footer zones in one pass."""
        return parse_print_header_footer_zones(
            template,
            doc_name=doc_name,
            page_num=page_num,
            now=now,
        )

    @staticmethod
    def _expand_print_tokens(
        template: str,
        *,
        doc_name: str,
        page_num: int,
        now: datetime,
    ) -> str:
        """Single-pass Windows Notepad print header/footer token substitution."""
        left, center, right = parse_print_header_footer_zones(
            template,
            doc_name=doc_name,
            page_num=page_num,
            now=now,
        )
        parts = [p for p in (left, center, right) if p]
        return " ".join(parts) if len(parts) > 1 else (parts[0] if parts else "")

    def action_print(self) -> None:
        if self._loading_active:
            return
        start, end = self.buffer.get_bounds()
        full_text = self.buffer.get_text(start, end, True)
        doc_name = self._display_doc_name()
        print_now = datetime.now()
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

            def _draw_aligned_zones(
                zones: tuple[str, str, str],
                y_pos: float,
                ellipsize_center: bool = False,
            ) -> None:
                cr.set_source_rgb(0.22, 0.26, 0.32)
                for text_val, align in (
                    (zones[0], Pango.Alignment.LEFT),
                    (zones[1], Pango.Alignment.CENTER),
                    (zones[2], Pango.Alignment.RIGHT),
                ):
                    if not text_val:
                        continue
                    lay = context.create_pango_layout()
                    lay.set_font_description(hf_font)
                    lay.set_width(int(max(36.0, page_w) * Pango.SCALE))
                    if ellipsize_center and align == Pango.Alignment.CENTER:
                        lay.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
                    lay.set_alignment(align)
                    lay.set_text(text_val, -1)
                    cr.move_to(0.0, y_pos)
                    PangoCairo.show_layout(cr, lay)

            # 1. Classic top 3-zone (&l / &c / &r) header + hairline divider
            hdr_tpl = self._page_header if self._page_header is not None else "&f"
            hdr_zones = self._parse_print_zones(
                hdr_tpl,
                doc_name=doc_name,
                page_num=page_nr + 1,
                now=print_now,
            )
            _draw_aligned_zones(hdr_zones, 0.0, ellipsize_center=True)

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

            # 3. Classic bottom 3-zone (&l / &c / &r) footer + hairline divider
            ftr_rule_y = page_h - footer_h - 5.0
            cr.set_source_rgb(0.72, 0.77, 0.82)
            cr.set_line_width(0.5)
            cr.move_to(0.0, ftr_rule_y)
            cr.line_to(page_w, ftr_rule_y)
            cr.stroke()

            if self._page_footer is not None:
                ftr_zones = self._parse_print_zones(
                    self._page_footer,
                    doc_name=doc_name,
                    page_num=page_nr + 1,
                    now=print_now,
                )
            else:
                ftr_zones = ("", self.i18n.t("print.page_footer", page=page_nr + 1, total=len(pages)), "")
            _draw_aligned_zones(ftr_zones, page_h - footer_h)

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
        self._write_to_path(self.current_path, on_saved=on_saved)

    def action_save_as(self, on_saved: Callable[[], None] | None = None) -> None:
        if self._loading_active:
            return
        init_dir = (
            self.current_path.parent
            if (self.current_path is not None and self.current_path.parent.is_dir())
            else Path.home()
        )
        init_name = (
            self.current_path.name
            if self.current_path is not None
            else f"{self.i18n.t('doc.untitled')}.txt"
        )
        default_idx = 0
        for idx, (eid, _lbl) in enumerate(DIALOG_ENCODING_OPTIONS):
            if eid == self.encoding:
                default_idx = idx
                break

        def _on_selected(path_str: str, chosen_enc: str | None = None) -> None:
            enc = chosen_enc or self.encoding
            self._write_to_path(Path(path_str), encoding=enc, on_saved=on_saved)

        save_file_dialog(
            self,
            title=self.i18n.t("dlg.save_title"),
            initial_dir=init_dir,
            initial_name=init_name,
            filters=self._file_dialog_filters(),
            extra_label=self.i18n.t("save_as.encoding"),
            extra_options=DIALOG_ENCODING_OPTIONS,
            extra_default=default_idx,
            on_select=_on_selected,
            i18n=self.i18n,
        )

    def _write_to_path(
        self,
        path: Path,
        *,
        encoding: str | None = None,
        line_ending: str | None = None,
        on_saved: Callable[[], None] | None = None,
        allow_utf8_fallback: bool = False,
        dialog_parent: Gtk.Window | None = None,
    ) -> bool:
        start, end = self.buffer.get_bounds()
        text = self.buffer.get_text(start, end, True)
        target_enc = encoding if encoding is not None else self.encoding
        target_eol = line_ending if line_ending is not None else self.line_ending
        with_eol = apply_line_ending(text, target_eol)
        parent_win = dialog_parent if dialog_parent is not None else self

        try:
            payload, actual_enc = encode_text(
                with_eol,
                target_enc,
                strict=not allow_utf8_fallback,
            )
        except UnicodeEncodeError:
            show_encoding_loss_dialog(
                parent_win,
                self.i18n,
                target_enc,
                on_save_utf8=lambda: self._write_to_path(
                    path,
                    encoding="UTF-8",
                    line_ending=target_eol,
                    on_saved=on_saved,
                    allow_utf8_fallback=True,
                    dialog_parent=dialog_parent,
                ),
            )
            return False

        try:
            _atomic_write_bytes(path, payload)
        except OSError as exc:
            show_info_dialog(
                parent_win,
                self.i18n,
                self.i18n.t("app.title"),
                self.i18n.t("err.save_failed", error=str(exc)),
                icon_name="dialog-error",
            )
            return False

        self.current_path = path
        self.encoding = actual_enc
        self.line_ending = target_eol
        self.buffer.set_modified(False)
        self._update_title()
        self._update_status_all()
        if on_saved is not None:
            on_saved()
        return True

    def _on_close_request(self, _win: Gtk.Window) -> bool:
        if self._force_close or not self.buffer.get_modified():
            return False
        if self._closing_prompt_open:
            return True
        self._closing_prompt_open = True

        def _on_prompt_closed() -> None:
            self._closing_prompt_open = False

        def _finish_close() -> None:
            self._closing_prompt_open = False
            self._force_close = True
            self.close()

        self._confirm_unsaved(_finish_close, on_closed=_on_prompt_closed)
        return True

    def _on_window_destroy(self, _win: Gtk.Widget) -> None:
        self._close_active_win32_menu()
        if hasattr(self, "menu_bar_ctrl"):
            self.menu_bar_ctrl.close_all()
        self._cancel_active_load(restore_empty=False)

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
        stamp = format_win7_time_date(lang=self.i18n.lang)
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
        if self._loading_active or self.word_wrap:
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
        st = resolve_notepad_word_wrap_state(self.word_wrap, getattr(self, "_statusbar_pref", True))
        self.show_statusbar = st["statusbar_visible"]
        if hasattr(self, "statusbar") and self.statusbar is not None:
            self.statusbar.set_visible(self.show_statusbar)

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
        if self.word_wrap:
            return
        self._statusbar_pref = not self._statusbar_pref
        self.show_statusbar = self._statusbar_pref
        self.statusbar.set_visible(self.show_statusbar)
        self._prefs["show_statusbar"] = self._statusbar_pref
        save_prefs(self._prefs)

    def action_view_help(self) -> None:
        show_info_dialog(
            self,
            self.i18n,
            self.i18n.t("help.dialog_title"),
            self.i18n.t("help.dialog_body"),
            icon_name="dialog-information",
        )

    def action_about(self) -> None:
        show_about_windows_dialog(self, i18n=self.i18n)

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

    def _update_status_tooltip(self) -> None:
        if not hasattr(self, "statusbar"):
            return
        eol_key = {
            "LF": "status.eol_lf",
            "CRLF": "status.eol_crlf",
            "CR": "status.eol_cr",
        }.get(self.line_ending, "status.eol_lf")
        tip = self.i18n.t(
            "status.tooltip",
            enc=self.encoding,
            eol=self.i18n.t(eol_key),
            zoom=self.zoom_percent,
        )
        self.statusbar.set_tooltip_text(tip)
        self.lbl_cursor.set_tooltip_text(tip)

    def _update_status_zoom(self) -> None:
        self._update_status_tooltip()

    def _update_status_eol(self) -> None:
        self._update_status_tooltip()

    def _update_status_encoding(self) -> None:
        self._update_status_tooltip()

    def _update_status_all(self) -> None:
        self._update_status_cursor()
        self._update_status_tooltip()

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


_CLI_DIALOG_ALIASES: dict[str, str] = {
    "find": "find",
    "replace": "replace",
    "goto": "goto",
    "font": "font",
    "page-setup": "page-setup",
    "pagesetup": "page-setup",
    "about": "about",
}


def _parse_cli_args(argv: list[str]) -> tuple[list[str], str | None]:
    file_args: list[str] = []
    dialog: str | None = None
    i = 0
    while i < len(argv):
        arg = argv[i].strip()
        if arg.startswith("--dialog="):
            val = arg.split("=", 1)[1].strip().lower()
            if val in _CLI_DIALOG_ALIASES:
                dialog = _CLI_DIALOG_ALIASES[val]
        elif arg == "--dialog" and i + 1 < len(argv):
            val = argv[i + 1].strip().lower()
            if val in _CLI_DIALOG_ALIASES:
                dialog = _CLI_DIALOG_ALIASES[val]
            i += 1
        elif not arg.startswith("-"):
            file_args.append(argv[i])
        i += 1
    return file_args, dialog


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
        raw_files, dialog = _parse_cli_args(argv)
        targets: list[Path] = []
        for arg in raw_files:
            try:
                gfile = command_line.create_file_for_arg(arg)
                local_path = gfile.get_path()
                if local_path:
                    targets.append(Path(local_path))
            except Exception:
                targets.append(Path(arg).expanduser())

        if not targets:
            win = Aero7NotepadWindow(self, initial_dialog=dialog)
            win.present()
        else:
            for idx, path in enumerate(targets):
                win = Aero7NotepadWindow(
                    self,
                    initial_path=path,
                    initial_dialog=(dialog if idx == 0 else None),
                )
                win.present()
        return 0


def main() -> int:
    app = Aero7NotepadApp()
    return app.run(sys.argv)


if __name__ == "__main__":
    raise SystemExit(main())
