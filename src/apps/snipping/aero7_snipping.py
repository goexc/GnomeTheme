#!/usr/bin/env python3
"""
Aero7 Snipping Tool - 1:1 Native GTK4 Windows 7 Ultimate SnippingTool.exe for AlmaLinux 10

Features:
  - Authentic Aero7AppWindow 4-sided crystal glass frame + 36px titlebar (ADR-0003 Win7 125%)
  - Two authentic states inside one smooth window:
      1. Compact Capture Launcher (348x120, Minimize + Close chrome):
         Win7 ice-blue gloss toolbar (New split button with 4 capture modes,
         Delay 0s/1s/2s/3s/5s, Cancel, Options) + crisp pure-white two-line
         instruction strip with live delay countdown and classic Win7 blue
         circular ? help button.
      2. Annotation Editor (auto-expands cleanly to fit image, e.g. 860x580,
         with Maximize enabled):
         Win7 Menubar (File/Edit/Tools/Help), Ice-Blue Gloss Annotation Toolbar
         (New, Save Snip, Copy, Pen with Red/Blue/Black + 2px/4px/7px widths,
         Translucent Yellow Flat-Tip Highlighter, Stroke Eraser, Undo),
         and #eef3fa scrolled Cairo canvas with drop shadow + optional selection ink border.
  - Real Wayland Screen Capture Engine via org.freedesktop.portal.Screenshot D-Bus portal:
      * Rectangular Snip (portal full-screen -> borderless fullscreen Cairo crop overlay
        with authentic Win7 milky-white veil, #ff1e1e 2px selection border, live W x H badge)
      * Free-form Snip (portal full-screen -> borderless fullscreen Cairo polygon crop overlay)
      * Window / Area Snip (portal interactive=True native GNOME selector)
      * Full-screen Snip (portal interactive=False straight into Editor)
  - Direct file opening via CLI ([image_path], --open=<path>, --mode=compact|editor)
    and Gtk.DropTarget drag-and-drop (Gdk.FileList, Gio.File).
  - Live 5-language support (en, zh-CN, zh-TW, ja, ko) synced to Aero7 GSettings.
"""

from __future__ import annotations

import base64
import datetime
import email.utils
import html
import io
import json
import math
import os
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import urllib.parse
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

import cairo
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gio", "2.0")
gi.require_version("GdkPixbuf", "2.0")

from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk, Pango  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from common.aero7_pixbuf import pixbuf_to_cairo_surface  # noqa: E402
from common.aero7_window import (  # noqa: E402
    Aero7AppWindow,
    Aero7DialogWindow,
    Aero7PropertySheetDialog,
    BaseI18n,
    Win32MenuBarController,
    Win32MenuPopover,
    Win32SplitButton,
    make_color_icon,
    open_file_dialog,
    save_file_dialog,
    snap_logical_dimension,
)

APP_ID = "org.aero7.SnippingTool"
COMPACT_W = 348
COMPACT_H = 120
COMPACT_COLLAPSED_H = 78
EDITOR_DEFAULT_W = 860
EDITOR_DEFAULT_H = 580
MAX_UNDO_STACK = 100

MODE_RECT = "rect"
MODE_FREEFORM = "freeform"
MODE_WINDOW = "window"
MODE_FULLSCREEN = "fullscreen"

CAPTURE_MODES = (MODE_RECT, MODE_FREEFORM, MODE_WINDOW, MODE_FULLSCREEN)
DELAY_OPTIONS = (0, 1, 2, 3, 5)
PORTAL_RESPONSE_TIMEOUT_SEC = 30

PEN_COLORS: dict[str, tuple[float, float, float]] = {
    "red": (0xE0 / 255.0, 0x1E / 255.0, 0x1E / 255.0),
    "blue": (0x14 / 255.0, 0x64 / 255.0, 0xD6 / 255.0),
    "black": (0x14 / 255.0, 0x14 / 255.0, 0x14 / 255.0),
}

EXTENDED_PALETTE: tuple[tuple[str, tuple[float, float, float]], ...] = (
    ("#E01E1E", (0xE0 / 255.0, 0x1E / 255.0, 0x1E / 255.0)),
    ("#F07814", (0xF0 / 255.0, 0x78 / 255.0, 0x14 / 255.0)),
    ("#E6B800", (0xE6 / 255.0, 0xB8 / 255.0, 0x00 / 255.0)),
    ("#189E3C", (0x18 / 255.0, 0x9E / 255.0, 0x3C / 255.0)),
    ("#0097A7", (0x00 / 255.0, 0x97 / 255.0, 0xA7 / 255.0)),
    ("#1464D6", (0x14 / 255.0, 0x64 / 255.0, 0xD6 / 255.0)),
    ("#7E3AF2", (0x7E / 255.0, 0x3A / 255.0, 0xF2 / 255.0)),
    ("#D81B60", (0xD8 / 255.0, 0x1B / 255.0, 0x60 / 255.0)),
    ("#141414", (0x14 / 255.0, 0x14 / 255.0, 0x14 / 255.0)),
    ("#607080", (0x60 / 255.0, 0x70 / 255.0, 0x80 / 255.0)),
    ("#795548", (0x79 / 255.0, 0x55 / 255.0, 0x48 / 255.0)),
    ("#FFFFFF", (1.0, 1.0, 1.0)),
)

BORDER_COLORS: dict[str, tuple[float, float, float]] = {
    "red": (0xFF / 255.0, 0x1A / 255.0, 0x1A / 255.0),
    "blue": (0x14 / 255.0, 0x64 / 255.0, 0xD6 / 255.0),
    "black": (0x14 / 255.0, 0x14 / 255.0, 0x14 / 255.0),
}

PEN_WIDTHS = (2, 4, 7)
PEN_TIPS = ("round", "chisel")

HIGHLIGHTER_RGB = (1.0, 0xEB / 255.0, 0.0)
HIGHLIGHTER_ALPHA = 0.42
HIGHLIGHTER_WIDTH = 16.0

CONFIG_PATH = Path.home() / ".config/aero7-snipping/settings.json"


# ---------------------------------------------------------------------------
# 5-Language Localization Table (en, zh-CN, zh-TW, ja, ko)
# ---------------------------------------------------------------------------

STRINGS: dict[str, dict[str, str]] = {
    "en": {
        "app.title": "Snipping Tool",
        "tb.new": "New",
        "tb.delay": "Delay",
        "tb.delay_val": "Delay ({sec}s)",
        "tb.cancel": "Cancel",
        "tb.options": "Options",
        "tb.save": "Save Snip",
        "tb.copy": "Copy",
        "tb.pen": "Pen",
        "tb.rect": "Rectangle",
        "tb.arrow": "Arrow",
        "tb.highlighter": "Highlighter",
        "tb.eraser": "Eraser",
        "tb.undo": "Undo",
        "tb.redo": "Redo",
        "mode.rect": "Rectangular Snip",
        "mode.freeform": "Free-form Snip",
        "mode.window": "Window / Area Snip",
        "mode.fullscreen": "Full-screen Snip",
        "delay.0": "No Delay (0s)",
        "delay.n": "{sec} seconds",
        "delay.1": "1 second",
        "menu.file": "File",
        "menu.edit": "Edit",
        "menu.tools": "Tools",
        "menu.help": "Help",
        "menu.new_snip": "New Snip",
        "menu.open_image": "Open Image...",
        "menu.save_as": "Save As...",
        "menu.send_email": "Send To E-mail Recipient...",
        "menu.print": "Print...",
        "menu.exit": "Exit",
        "menu.copy": "Copy",
        "menu.undo": "Undo",
        "menu.redo": "Redo",
        "menu.clear_ink": "Clear Annotations",
        "menu.pen_red": "Red Pen",
        "menu.pen_blue": "Blue Pen",
        "menu.pen_black": "Black Pen",
        "menu.rect": "Rectangle",
        "menu.arrow": "Arrow",
        "menu.custom_color": "Custom Color...",
        "menu.highlighter": "Highlighter",
        "menu.eraser": "Eraser",
        "menu.options": "Options...",
        "menu.about": "About Snipping Tool",
        "pen.hdr_color": "Quick Colors",
        "pen.hdr_palette": "Extended Palette",
        "pen.hdr_width": "Tip Thickness",
        "pen.w2": "Thin (2 px)",
        "pen.w4": "Medium (4 px)",
        "pen.w7": "Thick (7 px)",
        "pen.hdr_tip": "Tip Shape",
        "pen.tip_round": "Round tip",
        "pen.tip_chisel": "Chisel tip",
        "color.red": "Red",
        "color.blue": "Blue",
        "color.black": "Black",
        "instr.idle": "Select a snip type from the menu,\nor click New to capture the screen.",
        "instr.mode_line": "Mode: {mode}  ·  Delay: {delay}",
        "instr.countdown": "Capturing in {sec} seconds...",
        "instr.countdown_1": "Capturing in 1 second...",
        "instr.capturing": "Capturing screen...",
        "instr.cancelled": "Snip cancelled. Click New to try again.",
        "instr.portal_err": "Screen capture unavailable: {detail}",
        "instr.portal_timeout": "Screenshot portal timed out after 30 seconds",
        "instr.load_err": "Could not open image: {detail}",
        "editor.empty_title": "Snipping Tool Editor",
        "editor.empty_sub": "Click New to capture the screen, or drop an image file here to annotate.",
        "editor.empty_capture": "New Snip",
        "editor.empty_open": "Open Image...",
        "crop.hint_rect": "Drag to select a rectangular region  ·  Press Esc or right-click to cancel",
        "crop.hint_freeform": "Draw a free-form shape around an object  ·  Press Esc or right-click to cancel",
        "crop.hint_window": "Click a highlighted window to capture it (or drag a rectangle)  ·  Press Esc or right-click to cancel",
        "opt.title": "Snipping Tool Options",
        "opt.sec_app": "Application",
        "opt.hide_instr": "Hide instruction text",
        "opt.auto_copy": "Always copy snips to the Clipboard",
        "opt.prompt_save": "Prompt to save snips before exiting",
        "opt.sec_sel": "Selection",
        "opt.show_border": "Show selection ink after snips are captured",
        "opt.ink_color": "Ink color:",
        "opt.pen_tip": "Pen tip:",
        "opt.ok": "OK",
        "opt.cancel": "Cancel",
        "dlg.save_title": "Save Snip As",
        "dlg.open_title": "Open Image for Annotation",
        "dlg.color_title": "Choose Stroke Color",
        "dlg.color_hex": "Hex color (#RRGGBB):",
        "dlg.color_invalid": "Please enter a valid #RRGGBB color.",
        "dlg.default_name": "Capture",
        "dlg.unsaved_title": "Snipping Tool",
        "dlg.unsaved_heading": "Do you want to save changes to the snip?",
        "dlg.unsaved_body": "Your current snip or annotations have not been saved yet.",
        "dlg.unsaved_yes": "Yes",
        "dlg.unsaved_no": "No",
        "filter.png": "PNG Image (*.png)",
        "filter.jpeg": "JPEG Image (*.jpg, *.jpeg)",
        "filter.gif": "GIF Image (*.gif)",
        "filter.html": "Single File HTML (*.html, *.htm)",
        "filter.mht": "Single File Web Archive (*.mht)",
        "filter.images": "Image Files (*.png, *.jpg, *.webp, *.bmp)",
        "filter.all": "All Files",
        "dlg.about_title": "About Snipping Tool",
        "dlg.about_body": (
            "Aero7 Snipping Tool (Windows 7 Ultimate Edition)\n"
            "Native GTK4 + Cairo screen capture and ink annotation tool for AlmaLinux 10.\n\n"
            "Shortcuts:\n"
            "  Ctrl+N — New Snip   ·   Ctrl+O — Open Image\n"
            "  Ctrl+S — Save As    ·   Ctrl+C — Copy   ·   Ctrl+P — Print\n"
            "  Ctrl+Z / Ctrl+Y — Undo / Redo\n"
            "  1 / 2 / 3 — Pen / Highlighter / Eraser\n"
            "  4 / 5 — Rectangle / Arrow   ·   Esc — Cancel"
        ),
        "toast.copied": "Copied snip to Clipboard",
        "toast.auto_copied": "Snip captured and copied to Clipboard",
        "toast.saved": "Saved: {name}",
        "toast.cleared": "Annotations cleared",
        "toast.printed": "Sent snip to printer",
        "toast.print_err": "Could not print snip: {detail}",
        "toast.email_launched": "Opened e-mail client with attached snip",
        "toast.email_err": "Could not launch e-mail client: {detail}",
        "toast.save_err": "Failed to save image: {detail}",
        "toast.copy_err": "Failed to copy to Clipboard: {detail}",
        "toast.countdown_esc": "Capturing in {sec}s... (Esc to cancel)",
        "status.no_img": "No image",
        "status.strokes": "{n} strokes",
        "status.tool_pen": "Pen ({color}, {w}px)",
        "status.tool_rect": "Rectangle ({color}, {w}px)",
        "status.tool_arrow": "Arrow ({color}, {w}px)",
        "status.tool_hl": "Highlighter (16px)",
        "status.tool_eraser": "Stroke Eraser",
        "tip.new": "Start a new snip (Ctrl+N)",
        "tip.new_mode": "Choose capture mode",
        "tip.delay": "Set capture delay",
        "tip.cancel": "Cancel current snip or delay (Esc)",
        "tip.options": "Snipping Tool Options",
        "tip.save": "Save Snip (Ctrl+S)",
        "tip.copy": "Copy to Clipboard (Ctrl+C)",
        "tip.send_email": "Send Snip via E-mail",
        "tip.print": "Print Snip (Ctrl+P)",
        "tip.pen": "Pen tool (1)",
        "tip.pen_menu": "Pen color and thickness",
        "tip.rect": "Rectangle annotation (4)",
        "tip.arrow": "Arrow annotation (5)",
        "tip.color": "Choose stroke color & thickness",
        "tip.highlighter": "Yellow Highlighter (2)",
        "tip.eraser": "Stroke Eraser (3)",
        "tip.undo": "Undo last action (Ctrl+Z)",
        "tip.redo": "Redo last undone action (Ctrl+Y)",
        "tip.help": "Snipping Tool Help & Shortcuts (F1)",
    },
    "zh-CN": {
        "app.title": "截图工具",
        "tb.new": "新建(N)",
        "tb.delay": "延迟",
        "tb.delay_val": "延迟 ({sec}秒)",
        "tb.cancel": "取消",
        "tb.options": "选项(O)",
        "tb.save": "保存截图",
        "tb.copy": "复制",
        "tb.pen": "笔",
        "tb.rect": "矩形",
        "tb.arrow": "箭头",
        "tb.highlighter": "荧光笔",
        "tb.eraser": "橡皮擦",
        "tb.undo": "撤销",
        "tb.redo": "重做",
        "mode.rect": "矩形截图",
        "mode.freeform": "任意格式截图",
        "mode.window": "窗口/区域选择",
        "mode.fullscreen": "全屏幕截图",
        "delay.0": "无延迟 (0s)",
        "delay.n": "{sec} 秒",
        "delay.1": "1 秒",
        "menu.file": "文件(F)",
        "menu.edit": "编辑(E)",
        "menu.tools": "工具(T)",
        "menu.help": "帮助(H)",
        "menu.new_snip": "新建截图",
        "menu.open_image": "打开图片...",
        "menu.save_as": "另存为...",
        "menu.send_email": "发送到电子邮件收件人...",
        "menu.print": "打印...",
        "menu.exit": "退出",
        "menu.copy": "复制",
        "menu.undo": "撤销",
        "menu.redo": "重做",
        "menu.clear_ink": "清空批注",
        "menu.pen_red": "红色笔",
        "menu.pen_blue": "蓝色笔",
        "menu.pen_black": "黑色笔",
        "menu.rect": "矩形标注",
        "menu.arrow": "箭头标注",
        "menu.custom_color": "自定义颜色...",
        "menu.highlighter": "荧光笔",
        "menu.eraser": "橡皮擦",
        "menu.options": "选项...",
        "menu.about": "关于截图工具",
        "pen.hdr_color": "快捷颜色",
        "pen.hdr_palette": "扩展色板",
        "pen.hdr_width": "笔尖粗细",
        "pen.w2": "细 (2 px)",
        "pen.w4": "中 (4 px)",
        "pen.w7": "粗 (7 px)",
        "pen.hdr_tip": "笔尖形状",
        "pen.tip_round": "圆头笔尖",
        "pen.tip_chisel": "扁头笔尖",
        "color.red": "红色",
        "color.blue": "蓝色",
        "color.black": "黑色",
        "instr.idle": "请选择截图模式，或单击「新建」按钮\n开始捕获屏幕。",
        "instr.mode_line": "当前模式: {mode}  ·  延迟: {delay}",
        "instr.countdown": "将在 {sec} 秒后捕获...",
        "instr.countdown_1": "将在 1 秒后捕获...",
        "instr.capturing": "正在捕获屏幕...",
        "instr.cancelled": "已取消截图。单击「新建」重新捕获。",
        "instr.portal_err": "无法捕获屏幕: {detail}",
        "instr.portal_timeout": "截图服务响应超时（30 秒）",
        "instr.load_err": "无法打开图片: {detail}",
        "editor.empty_title": "截图工具批注编辑器",
        "editor.empty_sub": "单击「新建」捕获屏幕，或将图片拖放到此处进行批注。",
        "editor.empty_capture": "新建截图",
        "editor.empty_open": "打开图片...",
        "crop.hint_rect": "拖动鼠标选择矩形截图区域  ·  按 Esc 或右键取消",
        "crop.hint_freeform": "拖动鼠标绘制任意形状截图区域  ·  按 Esc 或右键取消",
        "crop.hint_window": "单击红框高亮的窗口即可截图（或拖动选择矩形）  ·  按 Esc 或右键取消",
        "opt.title": "截图工具选项",
        "opt.sec_app": "应用程序",
        "opt.hide_instr": "隐藏说明文本",
        "opt.auto_copy": "自动复制到剪贴板",
        "opt.prompt_save": "退出前提示保存截图",
        "opt.sec_sel": "选择",
        "opt.show_border": "截图周围显示选择墨迹边框",
        "opt.ink_color": "墨迹颜色:",
        "opt.pen_tip": "笔尖形状:",
        "opt.ok": "确定",
        "opt.cancel": "取消",
        "dlg.save_title": "另存为",
        "dlg.open_title": "打开图片进行批注",
        "dlg.color_title": "选择笔触颜色",
        "dlg.color_hex": "十六进制颜色 (#RRGGBB):",
        "dlg.color_invalid": "请输入有效的 #RRGGBB 颜色值。",
        "dlg.default_name": "捕获",
        "dlg.unsaved_title": "截图工具",
        "dlg.unsaved_heading": "是否要保存对截图所做的更改？",
        "dlg.unsaved_body": "当前的截图或批注尚未保存。",
        "dlg.unsaved_yes": "是(Y)",
        "dlg.unsaved_no": "否(N)",
        "filter.png": "PNG 图像 (*.png)",
        "filter.jpeg": "JPEG 图像 (*.jpg, *.jpeg)",
        "filter.gif": "GIF 图像 (*.gif)",
        "filter.html": "单个文件 HTML (*.html, *.htm)",
        "filter.mht": "单个文件 Web 存档 (*.mht)",
        "filter.images": "图像文件 (*.png, *.jpg, *.webp, *.bmp)",
        "filter.all": "所有文件",
        "dlg.about_title": "关于截图工具",
        "dlg.about_body": (
            "Aero7 截图工具（Windows 7 旗舰版风格）\n"
            "面向 AlmaLinux 10 的原生 GTK4 + Cairo 屏幕捕获与墨迹批注工具。\n\n"
            "快捷键:\n"
            "  Ctrl+N — 新建截图   ·   Ctrl+O — 打开图片\n"
            "  Ctrl+S — 另存为     ·   Ctrl+C — 复制   ·   Ctrl+P — 打印\n"
            "  Ctrl+Z / Ctrl+Y — 撤销 / 重做\n"
            "  1 / 2 / 3 — 笔 / 荧光笔 / 橡皮擦\n"
            "  4 / 5 — 矩形 / 箭头   ·   Esc — 取消"
        ),
        "toast.copied": "已将截图复制到剪贴板",
        "toast.auto_copied": "截图完成，已自动复制到剪贴板",
        "toast.saved": "已保存: {name}",
        "toast.cleared": "已清空所有批注",
        "toast.printed": "已发送截图至打印机",
        "toast.print_err": "无法打印截图: {detail}",
        "toast.email_launched": "已打开电子邮件客户端并附加截图",
        "toast.email_err": "无法启动电子邮件客户端: {detail}",
        "toast.save_err": "保存图片失败: {detail}",
        "toast.copy_err": "复制到剪贴板失败: {detail}",
        "toast.countdown_esc": "将在 {sec} 秒后捕获... (按 Esc 取消)",
        "status.no_img": "无图像",
        "status.strokes": "{n} 条批注",
        "status.tool_pen": "笔 ({color}, {w}px)",
        "status.tool_rect": "矩形 ({color}, {w}px)",
        "status.tool_arrow": "箭头 ({color}, {w}px)",
        "status.tool_hl": "荧光笔 (16px)",
        "status.tool_eraser": "笔画橡皮擦",
        "tip.new": "开始新建截图 (Ctrl+N)",
        "tip.new_mode": "选择截图模式",
        "tip.delay": "设置捕获延迟",
        "tip.cancel": "取消当前截图或延迟 (Esc)",
        "tip.options": "截图工具选项",
        "tip.save": "保存截图 (Ctrl+S)",
        "tip.copy": "复制到剪贴板 (Ctrl+C)",
        "tip.send_email": "通过电子邮件发送截图",
        "tip.print": "打印截图 (Ctrl+P)",
        "tip.pen": "笔工具 (1)",
        "tip.pen_menu": "选择笔颜色与粗细",
        "tip.rect": "矩形标注 (4)",
        "tip.arrow": "箭头标注 (5)",
        "tip.color": "选择笔触颜色与粗细",
        "tip.highlighter": "黄色荧光笔 (2)",
        "tip.eraser": "笔画橡皮擦 (3)",
        "tip.undo": "撤销上一步操作 (Ctrl+Z)",
        "tip.redo": "重做上一步撤销的操作 (Ctrl+Y)",
        "tip.help": "截图工具帮助与快捷键 (F1)",
    },
    "zh-TW": {
        "app.title": "剪取工具",
        "tb.new": "新增(N)",
        "tb.delay": "延遲",
        "tb.delay_val": "延遲 ({sec}秒)",
        "tb.cancel": "取消",
        "tb.options": "選項(O)",
        "tb.save": "儲存剪取",
        "tb.copy": "複製",
        "tb.pen": "畫筆",
        "tb.rect": "矩形",
        "tb.arrow": "箭頭",
        "tb.highlighter": "螢光筆",
        "tb.eraser": "橡皮擦",
        "tb.undo": "復原",
        "tb.redo": "重做",
        "mode.rect": "矩形剪取",
        "mode.freeform": "任意格式剪取",
        "mode.window": "視窗/區域選取",
        "mode.fullscreen": "全螢幕剪取",
        "delay.0": "無延遲 (0s)",
        "delay.n": "{sec} 秒",
        "delay.1": "1 秒",
        "menu.file": "檔案(F)",
        "menu.edit": "編輯(E)",
        "menu.tools": "工具(T)",
        "menu.help": "說明(H)",
        "menu.new_snip": "新增剪取",
        "menu.open_image": "開啟圖片...",
        "menu.save_as": "另存新檔...",
        "menu.send_email": "傳送至電子郵件收件者...",
        "menu.print": "列印...",
        "menu.exit": "結束",
        "menu.copy": "複製",
        "menu.undo": "復原",
        "menu.redo": "重做",
        "menu.clear_ink": "清除筆跡",
        "menu.pen_red": "紅色畫筆",
        "menu.pen_blue": "藍色畫筆",
        "menu.pen_black": "黑色畫筆",
        "menu.rect": "矩形標記",
        "menu.arrow": "箭頭標記",
        "menu.custom_color": "自訂色彩...",
        "menu.highlighter": "螢光筆",
        "menu.eraser": "橡皮擦",
        "menu.options": "選項...",
        "menu.about": "關於剪取工具",
        "pen.hdr_color": "快捷色彩",
        "pen.hdr_palette": "擴充色盤",
        "pen.hdr_width": "筆尖粗細",
        "pen.w2": "細 (2 px)",
        "pen.w4": "中 (4 px)",
        "pen.w7": "粗 (7 px)",
        "pen.hdr_tip": "筆尖形狀",
        "pen.tip_round": "圓頭筆尖",
        "pen.tip_chisel": "扁頭筆尖",
        "color.red": "紅色",
        "color.blue": "藍色",
        "color.black": "黑色",
        "instr.idle": "請選取剪取模式，或按一下「新增」按鈕\n開始擷取螢幕。",
        "instr.mode_line": "目前模式: {mode}  ·  延遲: {delay}",
        "instr.countdown": "將於 {sec} 秒後擷取...",
        "instr.countdown_1": "將於 1 秒後擷取...",
        "instr.capturing": "正在擷取螢幕...",
        "instr.cancelled": "已取消剪取。按一下「新增」重新開始。",
        "instr.portal_err": "無法擷取螢幕: {detail}",
        "instr.portal_timeout": "螢幕擷取服務回應逾時（30 秒）",
        "instr.load_err": "無法開啟圖片: {detail}",
        "editor.empty_title": "剪取工具標記編輯器",
        "editor.empty_sub": "按一下「新增」擷取螢幕，或將圖片拖放至此處進行標記。",
        "editor.empty_capture": "新增剪取",
        "editor.empty_open": "開啟圖片...",
        "crop.hint_rect": "拖曳滑鼠選取矩形區域  ·  按 Esc 或右鍵取消",
        "crop.hint_freeform": "拖曳滑鼠繪製任意形狀區域  ·  按 Esc 或右鍵取消",
        "crop.hint_window": "按一下紅框反白的視窗以擷取（或拖曳選取矩形）  ·  按 Esc 或右鍵取消",
        "opt.title": "剪取工具選項",
        "opt.sec_app": "應用程式",
        "opt.hide_instr": "隱藏指示文字",
        "opt.auto_copy": "永遠將剪取複製到剪貼簿",
        "opt.prompt_save": "結束前提示儲存剪取",
        "opt.sec_sel": "選取項目",
        "opt.show_border": "擷取剪取後顯示選取筆跡邊框",
        "opt.ink_color": "筆跡色彩:",
        "opt.pen_tip": "筆尖形狀:",
        "opt.ok": "確定",
        "opt.cancel": "取消",
        "dlg.save_title": "另存新檔",
        "dlg.open_title": "開啟圖片進行標記",
        "dlg.color_title": "選擇筆觸色彩",
        "dlg.color_hex": "十六進位色彩 (#RRGGBB):",
        "dlg.color_invalid": "請輸入有效的 #RRGGBB 色彩值。",
        "dlg.default_name": "擷取",
        "dlg.unsaved_title": "剪取工具",
        "dlg.unsaved_heading": "是否要儲存對剪取所做的變更？",
        "dlg.unsaved_body": "目前的剪取或筆跡尚未儲存。",
        "dlg.unsaved_yes": "是(Y)",
        "dlg.unsaved_no": "否(N)",
        "filter.png": "PNG 影像 (*.png)",
        "filter.jpeg": "JPEG 影像 (*.jpg, *.jpeg)",
        "filter.gif": "GIF 影像 (*.gif)",
        "filter.html": "單一檔案 HTML (*.html, *.htm)",
        "filter.mht": "單一檔案 Web 封存 (*.mht)",
        "filter.images": "影像檔案 (*.png, *.jpg, *.webp, *.bmp)",
        "filter.all": "所有檔案",
        "dlg.about_title": "關於剪取工具",
        "dlg.about_body": (
            "Aero7 剪取工具（Windows 7 旗艦版風格）\n"
            "專為 AlmaLinux 10 打造的原生 GTK4 + Cairo 螢幕擷取與標記工具。\n\n"
            "快速鍵:\n"
            "  Ctrl+N — 新增剪取   ·   Ctrl+O — 開啟圖片\n"
            "  Ctrl+S — 另存新檔   ·   Ctrl+C — 複製   ·   Ctrl+P — 列印\n"
            "  Ctrl+Z / Ctrl+Y — 復原 / 重做\n"
            "  1 / 2 / 3 — 畫筆 / 螢光筆 / 橡皮擦\n"
            "  4 / 5 — 矩形 / 箭頭   ·   Esc — 取消"
        ),
        "toast.copied": "已將剪取複製到剪貼簿",
        "toast.auto_copied": "擷取完成，已自動複製到剪貼簿",
        "toast.saved": "已儲存: {name}",
        "toast.cleared": "已清除所有筆跡",
        "toast.printed": "已將剪取送出至印表機",
        "toast.print_err": "無法列印剪取: {detail}",
        "toast.email_launched": "已開啟電子郵件用戶端並附加剪取",
        "toast.email_err": "無法啟動電子郵件用戶端: {detail}",
        "toast.save_err": "儲存圖片失敗: {detail}",
        "toast.copy_err": "複製到剪貼簿失敗: {detail}",
        "toast.countdown_esc": "將於 {sec} 秒後擷取... (按 Esc 取消)",
        "status.no_img": "無影像",
        "status.strokes": "{n} 筆標記",
        "status.tool_pen": "畫筆 ({color}, {w}px)",
        "status.tool_rect": "矩形 ({color}, {w}px)",
        "status.tool_arrow": "箭頭 ({color}, {w}px)",
        "status.tool_hl": "螢光筆 (16px)",
        "status.tool_eraser": "筆劃橡皮擦",
        "tip.new": "開始新的剪取 (Ctrl+N)",
        "tip.new_mode": "選取剪取模式",
        "tip.delay": "設定擷取延遲",
        "tip.cancel": "取消目前剪取或延遲 (Esc)",
        "tip.options": "剪取工具選項",
        "tip.save": "儲存剪取 (Ctrl+S)",
        "tip.copy": "複製到剪貼簿 (Ctrl+C)",
        "tip.send_email": "透過電子郵件傳送剪取",
        "tip.print": "列印剪取 (Ctrl+P)",
        "tip.pen": "畫筆工具 (1)",
        "tip.pen_menu": "選擇畫筆色彩與粗細",
        "tip.rect": "矩形標記 (4)",
        "tip.arrow": "箭頭標記 (5)",
        "tip.color": "選擇筆觸色彩與粗細",
        "tip.highlighter": "黃色螢光筆 (2)",
        "tip.eraser": "筆劃橡皮擦 (3)",
        "tip.undo": "復原上一個動作 (Ctrl+Z)",
        "tip.redo": "重做上一個復原的動作 (Ctrl+Y)",
        "tip.help": "剪取工具說明與快速鍵 (F1)",
    },
    "ja": {
        "app.title": "Snipping Tool",
        "tb.new": "新規作成(N)",
        "tb.delay": "遅延",
        "tb.delay_val": "遅延 ({sec}秒)",
        "tb.cancel": "キャンセル",
        "tb.options": "オプション(O)",
        "tb.save": "保存",
        "tb.copy": "コピー",
        "tb.pen": "ペン",
        "tb.rect": "四角形",
        "tb.arrow": "矢印",
        "tb.highlighter": "蛍光ペン",
        "tb.eraser": "消しゴム",
        "tb.undo": "元に戻す",
        "tb.redo": "やり直し",
        "mode.rect": "四角形の領域切り取り",
        "mode.freeform": "自由形式の領域切り取り",
        "mode.window": "ウィンドウ/領域選択",
        "mode.fullscreen": "全画面領域切り取り",
        "delay.0": "遅延なし (0s)",
        "delay.n": "{sec} 秒",
        "delay.1": "1 秒",
        "menu.file": "ファイル(F)",
        "menu.edit": "編集(E)",
        "menu.tools": "ツール(T)",
        "menu.help": "ヘルプ(H)",
        "menu.new_snip": "新規切り取り",
        "menu.open_image": "画像を開く...",
        "menu.save_as": "名前を付けて保存...",
        "menu.send_email": "電子メールの受信者へ送信...",
        "menu.print": "印刷...",
        "menu.exit": "終了",
        "menu.copy": "コピー",
        "menu.undo": "元に戻す",
        "menu.redo": "やり直し",
        "menu.clear_ink": "注釈をすべて消去",
        "menu.pen_red": "赤のペン",
        "menu.pen_blue": "青のペン",
        "menu.pen_black": "黒のペン",
        "menu.rect": "四角形",
        "menu.arrow": "矢印",
        "menu.custom_color": "カスタムの色...",
        "menu.highlighter": "蛍光ペン",
        "menu.eraser": "消しゴム",
        "menu.options": "オプション...",
        "menu.about": "Snipping Tool のバージョン情報",
        "pen.hdr_color": "クイック カラー",
        "pen.hdr_palette": "拡張パレット",
        "pen.hdr_width": "ペンの太さ",
        "pen.w2": "細 (2 px)",
        "pen.w4": "中 (4 px)",
        "pen.w7": "太 (7 px)",
        "pen.hdr_tip": "ペン先の形状",
        "pen.tip_round": "丸いペン先",
        "pen.tip_chisel": "平ペン先",
        "color.red": "赤",
        "color.blue": "青",
        "color.black": "黒",
        "instr.idle": "切り取りモードを選択するか、[新規作成] を\nクリックして画面をキャプチャします。",
        "instr.mode_line": "モード: {mode}  ·  遅延: {delay}",
        "instr.countdown": "{sec} 秒後にキャプチャします...",
        "instr.countdown_1": "1 秒後にキャプチャします...",
        "instr.capturing": "画面をキャプチャしています...",
        "instr.cancelled": "切り取りをキャンセルしました。",
        "instr.portal_err": "画面キャプチャを利用できません: {detail}",
        "instr.portal_timeout": "スクリーンショットの応答がタイムアウトしました（30秒）",
        "instr.load_err": "画像を開けませんでした: {detail}",
        "editor.empty_title": "Snipping Tool エディター",
        "editor.empty_sub": "[新規作成] で画面をキャプチャするか、画像ファイルをここにドロップしてください。",
        "editor.empty_capture": "新規切り取り",
        "editor.empty_open": "画像を開く...",
        "crop.hint_rect": "ドラッグして四角形の領域を選択  ·  Esc キーまたは右クリックでキャンセル",
        "crop.hint_freeform": "ドラッグして自由な形を描画  ·  Esc キーまたは右クリックでキャンセル",
        "crop.hint_window": "赤枠で強調されたウィンドウをクリックしてキャプチャ（またはドラッグ）  ·  Esc キーまたは右クリックでキャンセル",
        "opt.title": "Snipping Tool オプション",
        "opt.sec_app": "アプリケーション",
        "opt.hide_instr": "説明テキストを非表示にする",
        "opt.auto_copy": "切り取り領域を常にクリップボードにコピーする",
        "opt.prompt_save": "終了する前に切り取り領域を保存するかどうかを確認する",
        "opt.sec_sel": "選択",
        "opt.show_border": "切り取り後に選択インクの枠線を表示する",
        "opt.ink_color": "インクの色:",
        "opt.pen_tip": "ペン先:",
        "opt.ok": "OK",
        "opt.cancel": "キャンセル",
        "dlg.save_title": "名前を付けて保存",
        "dlg.open_title": "注釈を付ける画像を開く",
        "dlg.color_title": "線の色を選択",
        "dlg.color_hex": "16 進数カラー (#RRGGBB):",
        "dlg.color_invalid": "有効な #RRGGBB 形式の色を入力してください。",
        "dlg.default_name": "キャプチャ",
        "dlg.unsaved_title": "Snipping Tool",
        "dlg.unsaved_heading": "切り取り領域への変更を保存しますか？",
        "dlg.unsaved_body": "現在の切り取り領域または注釈はまだ保存されていません。",
        "dlg.unsaved_yes": "はい(Y)",
        "dlg.unsaved_no": "いいえ(N)",
        "filter.png": "PNG 画像 (*.png)",
        "filter.jpeg": "JPEG 画像 (*.jpg, *.jpeg)",
        "filter.gif": "GIF 画像 (*.gif)",
        "filter.html": "単一ファイル HTML (*.html, *.htm)",
        "filter.mht": "単一ファイル Web アーカイブ (*.mht)",
        "filter.images": "画像ファイル (*.png, *.jpg, *.webp, *.bmp)",
        "filter.all": "すべてのファイル",
        "dlg.about_title": "Snipping Tool について",
        "dlg.about_body": (
            "Aero7 Snipping Tool（Windows 7 Ultimate スタイル）\n"
            "AlmaLinux 10 向けネイティブ GTK4 + Cairo 画面キャプチャ＆注釈ツール。\n\n"
            "ショートカット:\n"
            "  Ctrl+N — 新規切り取り   ·   Ctrl+O — 画像を開く\n"
            "  Ctrl+S — 保存   ·   Ctrl+C — コピー   ·   Ctrl+P — 印刷\n"
            "  Ctrl+Z / Ctrl+Y — 元に戻す / やり直し\n"
            "  1 / 2 / 3 — ペン / 蛍光ペン / 消しゴム\n"
            "  4 / 5 — 四角形 / 矢印   ·   Esc — キャンセル"
        ),
        "toast.copied": "クリップボードにコピーしました",
        "toast.auto_copied": "キャプチャしてクリップボードにコピーしました",
        "toast.saved": "保存しました: {name}",
        "toast.cleared": "注釈をすべて消去しました",
        "toast.printed": "切り取り領域をプリンターに送信しました",
        "toast.print_err": "印刷できませんでした: {detail}",
        "toast.email_launched": "画像を添付してメール クライアントを開きました",
        "toast.email_err": "メール クライアントを起動できませんでした: {detail}",
        "toast.save_err": "保存に失敗しました: {detail}",
        "toast.copy_err": "コピーに失敗しました: {detail}",
        "toast.countdown_esc": "{sec} 秒後にキャプチャ... (Esc でキャンセル)",
        "status.no_img": "画像なし",
        "status.strokes": "{n} ストローク",
        "status.tool_pen": "ペン ({color}, {w}px)",
        "status.tool_rect": "四角形 ({color}, {w}px)",
        "status.tool_arrow": "矢印 ({color}, {w}px)",
        "status.tool_hl": "蛍光ペン (16px)",
        "status.tool_eraser": "ストローク消しゴム",
        "tip.new": "新規切り取りを開始 (Ctrl+N)",
        "tip.new_mode": "切り取りモードを選択",
        "tip.delay": "キャプチャ遅延を設定",
        "tip.cancel": "キャンセル (Esc)",
        "tip.options": "Snipping Tool オプション",
        "tip.save": "切り取り領域を保存 (Ctrl+S)",
        "tip.copy": "クリップボードにコピー (Ctrl+C)",
        "tip.send_email": "切り取り領域をメールで送信",
        "tip.print": "切り取り領域を印刷 (Ctrl+P)",
        "tip.pen": "ペン (1)",
        "tip.pen_menu": "ペンの色と太さを変更",
        "tip.rect": "四角形注釈 (4)",
        "tip.arrow": "矢印注釈 (5)",
        "tip.color": "線の色と太さを選択",
        "tip.highlighter": "蛍光ペン (2)",
        "tip.eraser": "消しゴム (3)",
        "tip.undo": "元に戻す (Ctrl+Z)",
        "tip.redo": "やり直し (Ctrl+Y)",
        "tip.help": "Snipping Tool のヘルプとショートカット (F1)",
    },
    "ko": {
        "app.title": "캡처 도구",
        "tb.new": "새로 만들기(N)",
        "tb.delay": "지연",
        "tb.delay_val": "지연 ({sec}초)",
        "tb.cancel": "취소",
        "tb.options": "옵션(O)",
        "tb.save": "저장",
        "tb.copy": "복사",
        "tb.pen": "펜",
        "tb.rect": "사각형",
        "tb.arrow": "화살표",
        "tb.highlighter": "형광펜",
        "tb.eraser": "지우개",
        "tb.undo": "실행 취소",
        "tb.redo": "다시 실행",
        "mode.rect": "사각형 캡처",
        "mode.freeform": "자유형 캡처",
        "mode.window": "창/영역 선택 캡처",
        "mode.fullscreen": "전체 화면 캡처",
        "delay.0": "지연 없음 (0s)",
        "delay.n": "{sec}초",
        "delay.1": "1초",
        "menu.file": "파일(F)",
        "menu.edit": "편집(E)",
        "menu.tools": "도구(T)",
        "menu.help": "도움말(H)",
        "menu.new_snip": "새 캡처",
        "menu.open_image": "이미지 열기...",
        "menu.save_as": "다른 이름으로 저장...",
        "menu.send_email": "전자 메일 받는 사람으로 보내기...",
        "menu.print": "인쇄...",
        "menu.exit": "끝내기",
        "menu.copy": "복사",
        "menu.undo": "실행 취소",
        "menu.redo": "다시 실행",
        "menu.clear_ink": "모든 주석 지우기",
        "menu.pen_red": "빨간색 펜",
        "menu.pen_blue": "파란색 펜",
        "menu.pen_black": "검은색 펜",
        "menu.rect": "사각형",
        "menu.arrow": "화살표",
        "menu.custom_color": "사용자 지정 색...",
        "menu.highlighter": "형광펜",
        "menu.eraser": "지우개",
        "menu.options": "옵션...",
        "menu.about": "캡처 도구 정보",
        "pen.hdr_color": "빠른 색",
        "pen.hdr_palette": "확장 팔레트",
        "pen.hdr_width": "펜 굵기",
        "pen.w2": "얇게 (2 px)",
        "pen.w4": "보통 (4 px)",
        "pen.w7": "굵게 (7 px)",
        "pen.hdr_tip": "펜촉 모양",
        "pen.tip_round": "둥근 펜촉",
        "pen.tip_chisel": "납작한 펜촉",
        "color.red": "빨간색",
        "color.blue": "파란색",
        "color.black": "검은색",
        "instr.idle": "캡처 모드를 선택하거나 [새로 만들기]를\n클릭하여 화면을 캡처하세요.",
        "instr.mode_line": "모드: {mode}  ·  지연: {delay}",
        "instr.countdown": "{sec}초 후에 캡처합니다...",
        "instr.countdown_1": "1초 후에 캡처합니다...",
        "instr.capturing": "화면 캡처 중...",
        "instr.cancelled": "캡처가 취소되었습니다.",
        "instr.portal_err": "화면 캡처를 사용할 수 없습니다: {detail}",
        "instr.portal_timeout": "스크린샷 포털 응답 시간이 초과되었습니다(30초)",
        "instr.load_err": "이미지를 열 수 없습니다: {detail}",
        "editor.empty_title": "캡처 도구 주석 편집기",
        "editor.empty_sub": "[새로 만들기]로 화면을 캡처하거나 이미지 파일을 여기에 끌어다 놓으세요.",
        "editor.empty_capture": "새 캡처",
        "editor.empty_open": "이미지 열기...",
        "crop.hint_rect": "드래그하여 사각형 영역 선택  ·  Esc 또는 오른쪽 클릭으로 취소",
        "crop.hint_freeform": "드래그하여 자유형 영역 그리기  ·  Esc 또는 오른쪽 클릭으로 취소",
        "crop.hint_window": "빨간 테두리로 강조된 창을 클릭하여 캡처(또는 드래그)  ·  Esc 또는 오른쪽 클릭으로 취소",
        "opt.title": "캡처 도구 옵션",
        "opt.sec_app": "응용 프로그램",
        "opt.hide_instr": "설명 텍스트 숨기기",
        "opt.auto_copy": "항상 캡처를 클립보드에 복사",
        "opt.prompt_save": "끝내기 전에 캡처를 저장할지 확인",
        "opt.sec_sel": "선택",
        "opt.show_border": "캡처 후 주위에 선택 잉크 테두리 표시",
        "opt.ink_color": "잉크 색:",
        "opt.pen_tip": "펜촉:",
        "opt.ok": "확인",
        "opt.cancel": "취소",
        "dlg.save_title": "다른 이름으로 저장",
        "dlg.open_title": "주석을 달 이미지 열기",
        "dlg.color_title": "선 색 선택",
        "dlg.color_hex": "16진수 색상 (#RRGGBB):",
        "dlg.color_invalid": "올바른 #RRGGBB 색상을 입력하세요.",
        "dlg.default_name": "캡처",
        "dlg.unsaved_title": "캡처 도구",
        "dlg.unsaved_heading": "캡처의 변경 내용을 저장하시겠습니까?",
        "dlg.unsaved_body": "현재 캡처 또는 주석이 아직 저장되지 않았습니다.",
        "dlg.unsaved_yes": "예(Y)",
        "dlg.unsaved_no": "아니요(N)",
        "filter.png": "PNG 이미지 (*.png)",
        "filter.jpeg": "JPEG 이미지 (*.jpg, *.jpeg)",
        "filter.gif": "GIF 이미지 (*.gif)",
        "filter.html": "단일 파일 HTML (*.html, *.htm)",
        "filter.mht": "단일 파일 웹 보관 (*.mht)",
        "filter.images": "이미지 파일 (*.png, *.jpg, *.webp, *.bmp)",
        "filter.all": "모든 파일",
        "dlg.about_title": "캡처 도구 정보",
        "dlg.about_body": (
            "Aero7 캡처 도구 (Windows 7 Ultimate 스타일)\n"
            "AlmaLinux 10용 네이티브 GTK4 + Cairo 화면 캡처 및 잉크 주석 도구입니다.\n\n"
            "단축키:\n"
            "  Ctrl+N — 새 캡처   ·   Ctrl+O — 이미지 열기\n"
            "  Ctrl+S — 저장   ·   Ctrl+C — 복사   ·   Ctrl+P — 인쇄\n"
            "  Ctrl+Z / Ctrl+Y — 실행 취소 / 다시 실행\n"
            "  1 / 2 / 3 — 펜 / 형광펜 / 지우개\n"
            "  4 / 5 — 사각형 / 화살표   ·   Esc — 취소"
        ),
        "toast.copied": "캡처를 클립보드에 복사했습니다",
        "toast.auto_copied": "캡처 완료, 클립보드에 자동 복사됨",
        "toast.saved": "저장됨: {name}",
        "toast.cleared": "모든 주석을 지웠습니다",
        "toast.printed": "캡처를 프린터로 보냈습니다",
        "toast.print_err": "캡처를 인쇄할 수 없습니다: {detail}",
        "toast.email_launched": "캡처를 첨부하여 전자 메일 클라이언트를 열었습니다",
        "toast.email_err": "전자 메일 클라이언트를 실행할 수 없습니다: {detail}",
        "toast.save_err": "이미지 저장 실패: {detail}",
        "toast.copy_err": "클립보드 복사 실패: {detail}",
        "toast.countdown_esc": "{sec}초 후 캡처... (Esc로 취소)",
        "status.no_img": "이미지 없음",
        "status.strokes": "주석 {n}개",
        "status.tool_pen": "펜 ({color}, {w}px)",
        "status.tool_rect": "사각형 ({color}, {w}px)",
        "status.tool_arrow": "화살표 ({color}, {w}px)",
        "status.tool_hl": "형광펜 (16px)",
        "status.tool_eraser": "획 지우개",
        "tip.new": "새 캡처 시작 (Ctrl+N)",
        "tip.new_mode": "캡처 모드 선택",
        "tip.delay": "캡처 지연 시간 설정",
        "tip.cancel": "현재 캡처 또는 지연 취소 (Esc)",
        "tip.options": "캡처 도구 옵션",
        "tip.save": "캡처 저장 (Ctrl+S)",
        "tip.copy": "클립보드에 복사 (Ctrl+C)",
        "tip.send_email": "전자 메일로 캡처 보내기",
        "tip.print": "캡처 인쇄 (Ctrl+P)",
        "tip.pen": "펜 도구 (1)",
        "tip.pen_menu": "펜 색 및 굵기 선택",
        "tip.rect": "사각형 주석 (4)",
        "tip.arrow": "화살표 주석 (5)",
        "tip.color": "선 색 및 굵기 선택",
        "tip.highlighter": "노란색 형광펜 (2)",
        "tip.eraser": "획 지우개 (3)",
        "tip.undo": "마지막 작업 실행 취소 (Ctrl+Z)",
        "tip.redo": "다시 실행 (Ctrl+Y)",
        "tip.help": "캡처 도구 도움말 및 단축키 (F1)",
    },
}


# ---------------------------------------------------------------------------
# Vector Stroke Model & Geometry Helpers
# ---------------------------------------------------------------------------


@dataclass
class Stroke:
    kind: str  # "pen" | "highlighter" | "rect" | "arrow"
    color: tuple[float, float, float]
    alpha: float
    width: float
    points: list[tuple[float, float]] = field(default_factory=list)
    tip: str = "round"  # "round" | "chisel" (for pen strokes)


def _rgb_to_hex(rgb: tuple[float, float, float]) -> str:
    r = max(0, min(255, int(round(rgb[0] * 255.0))))
    g = max(0, min(255, int(round(rgb[1] * 255.0))))
    b = max(0, min(255, int(round(rgb[2] * 255.0))))
    return f"#{r:02X}{g:02X}{b:02X}"


def _hex_to_rgb(hex_str: str) -> tuple[float, float, float] | None:
    s = hex_str.strip().lstrip("#")
    if len(s) != 6:
        return None
    try:
        r = int(s[0:2], 16) / 255.0
        g = int(s[2:4], 16) / 255.0
        b = int(s[4:6], 16) / 255.0
        return (r, g, b)
    except ValueError:
        return None


def _arrow_geometry(
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    width: float,
) -> tuple[tuple[float, float], tuple[float, float], tuple[float, float]]:
    """Compute (shaft_end, left_barb, right_barb) for an arrow from (x0,y0) to (x1,y1)."""
    dx = x1 - x0
    dy = y1 - y0
    length = math.hypot(dx, dy)
    if length < 1e-6:
        return (x1, y1), (x1, y1), (x1, y1)
    angle = math.atan2(dy, dx)
    head_len = min(length * 0.45, max(12.0, width * 3.8))
    spread = math.radians(26.0)
    shaft_end = (
        x1 - head_len * 0.72 * math.cos(angle),
        y1 - head_len * 0.72 * math.sin(angle),
    )
    left_barb = (
        x1 - head_len * math.cos(angle - spread),
        y1 - head_len * math.sin(angle - spread),
    )
    right_barb = (
        x1 - head_len * math.cos(angle + spread),
        y1 - head_len * math.sin(angle + spread),
    )
    return shaft_end, left_barb, right_barb


def _point_to_segment_dist(
    px: float,
    py: float,
    ax: float,
    ay: float,
    bx: float,
    by: float,
) -> float:
    dx = bx - ax
    dy = by - ay
    len_sq = dx * dx + dy * dy
    if len_sq <= 1e-9:
        return math.hypot(px - ax, py - ay)
    t = ((px - ax) * dx + (py - ay) * dy) / len_sq
    t = max(0.0, min(1.0, t))
    proj_x = ax + t * dx
    proj_y = ay + t * dy
    return math.hypot(px - proj_x, py - proj_y)


def _ccw(ax: float, ay: float, bx: float, by: float, cx: float, cy: float) -> float:
    return (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)


def _segments_intersect(
    a1x: float,
    a1y: float,
    a2x: float,
    a2y: float,
    b1x: float,
    b1y: float,
    b2x: float,
    b2y: float,
) -> bool:
    # Fast bounding box reject
    if (
        max(a1x, a2x) < min(b1x, b2x)
        or max(b1x, b2x) < min(a1x, a2x)
        or max(a1y, a2y) < min(b1y, b2y)
        or max(b1y, b2y) < min(a1y, a2y)
    ):
        return False
    d1 = _ccw(a1x, a1y, a2x, a2y, b1x, b1y)
    d2 = _ccw(a1x, a1y, a2x, a2y, b2x, b2y)
    d3 = _ccw(b1x, b1y, b2x, b2y, a1x, a1y)
    d4 = _ccw(b1x, b1y, b2x, b2y, a2x, a2y)
    return (d1 * d2 <= 0.0) and (d3 * d4 <= 0.0)


def _segment_to_segment_dist(
    a1x: float,
    a1y: float,
    a2x: float,
    a2y: float,
    b1x: float,
    b1y: float,
    b2x: float,
    b2y: float,
) -> float:
    if _segments_intersect(a1x, a1y, a2x, a2y, b1x, b1y, b2x, b2y):
        return 0.0
    return min(
        _point_to_segment_dist(a1x, a1y, b1x, b1y, b2x, b2y),
        _point_to_segment_dist(a2x, a2y, b1x, b1y, b2x, b2y),
        _point_to_segment_dist(b1x, b1y, a1x, a1y, a2x, a2y),
        _point_to_segment_dist(b2x, b2y, a1x, a1y, a2x, a2y),
    )


def stroke_hit_test(
    stroke: Stroke,
    x1: float,
    y1: float,
    x2: float,
    y2: float,
) -> bool:
    """Return True if eraser segment (x1,y1)-(x2,y2) hits any part of stroke."""
    pts = stroke.points
    if not pts:
        return False
    threshold = max(stroke.width * 0.5, 4.0) + 6.0

    if stroke.kind == "rect" and len(pts) >= 2:
        ax, ay = pts[0]
        bx, by = pts[-1]
        left, right = min(ax, bx), max(ax, bx)
        top, bottom = min(ay, by), max(ay, by)
        edges = (
            (left, top, right, top),
            (right, top, right, bottom),
            (right, bottom, left, bottom),
            (left, bottom, left, top),
        )
        for ex1, ey1, ex2, ey2 in edges:
            if _segment_to_segment_dist(x1, y1, x2, y2, ex1, ey1, ex2, ey2) <= threshold:
                return True
        return False

    if stroke.kind == "arrow" and len(pts) >= 2:
        ax, ay = pts[0]
        bx, by = pts[-1]
        _shaft_end, left_b, right_b = _arrow_geometry(ax, ay, bx, by, stroke.width)
        segs = (
            (ax, ay, bx, by),
            (bx, by, left_b[0], left_b[1]),
            (bx, by, right_b[0], right_b[1]),
            (left_b[0], left_b[1], right_b[0], right_b[1]),
        )
        for sx1, sy1, sx2, sy2 in segs:
            if _segment_to_segment_dist(x1, y1, x2, y2, sx1, sy1, sx2, sy2) <= threshold:
                return True
        return False

    if len(pts) == 1:
        return _point_to_segment_dist(pts[0][0], pts[0][1], x1, y1, x2, y2) <= threshold
    for i in range(len(pts) - 1):
        ax, ay = pts[i]
        bx, by = pts[i + 1]
        if _segment_to_segment_dist(x1, y1, x2, y2, ax, ay, bx, by) <= threshold:
            return True
    return False


def draw_stroke(cr: cairo.Context, stroke: Stroke) -> None:
    """Render a smooth anti-aliased Win7 Pen, Highlighter, Rectangle, or Arrow annotation."""
    pts = stroke.points
    if not pts:
        return
    r, g, b = stroke.color
    cr.save()
    cr.set_source_rgba(r, g, b, stroke.alpha)
    cr.set_line_width(stroke.width)

    if stroke.kind == "rect":
        if len(pts) >= 2:
            x0, y0 = pts[0]
            x1, y1 = pts[-1]
            rx, ry = min(x0, x1), min(y0, y1)
            rw, rh = abs(x1 - x0), abs(y1 - y0)
            cr.set_line_cap(cairo.LINE_CAP_SQUARE)
            cr.set_line_join(cairo.LINE_JOIN_MITER)
            cr.rectangle(rx, ry, rw, rh)
            cr.stroke()
    elif stroke.kind == "arrow":
        if len(pts) >= 2:
            x0, y0 = pts[0]
            x1, y1 = pts[-1]
            if math.hypot(x1 - x0, y1 - y0) < 1.5:
                cr.arc(x0, y0, stroke.width * 0.5, 0.0, 2.0 * math.pi)
                cr.fill()
            else:
                shaft_end, left_b, right_b = _arrow_geometry(x0, y0, x1, y1, stroke.width)
                cr.set_line_cap(cairo.LINE_CAP_ROUND)
                cr.set_line_join(cairo.LINE_JOIN_ROUND)
                cr.move_to(x0, y0)
                cr.line_to(shaft_end[0], shaft_end[1])
                cr.stroke()
                cr.move_to(x1, y1)
                cr.line_to(left_b[0], left_b[1])
                cr.line_to(right_b[0], right_b[1])
                cr.close_path()
                cr.fill()
    elif stroke.kind == "highlighter":
        op_mul = getattr(cairo, "OPERATOR_MULTIPLY", None)
        if op_mul is not None:
            cr.set_operator(op_mul)
        cr.set_line_cap(cairo.LINE_CAP_SQUARE)
        cr.set_line_join(cairo.LINE_JOIN_ROUND)
        if len(pts) == 1:
            px, py = pts[0]
            half = stroke.width * 0.5
            cr.rectangle(px - half, py - half, stroke.width, stroke.width)
            cr.fill()
        else:
            cr.move_to(pts[0][0], pts[0][1])
            for px, py in pts[1:]:
                cr.line_to(px, py)
            cr.stroke()
    else:
        is_chisel = getattr(stroke, "tip", "round") == "chisel"
        if is_chisel:
            if len(pts) == 1:
                cr.translate(pts[0][0], pts[0][1])
                cr.rotate(-math.pi / 4.0)
                w_major = stroke.width * 1.55
                w_minor = max(1.2, stroke.width * 0.42)
                cr.rectangle(-w_major * 0.5, -w_minor * 0.5, w_major, w_minor)
                cr.fill()
            else:
                cr.move_to(pts[0][0], pts[0][1])
                if len(pts) == 2:
                    cr.line_to(pts[1][0], pts[1][1])
                else:
                    for i in range(1, len(pts) - 1):
                        cx, cy = pts[i]
                        nx, ny = pts[i + 1]
                        mx = 0.5 * (cx + nx)
                        my = 0.5 * (cy + ny)
                        px, py = (
                            (0.5 * (pts[i - 1][0] + cx), 0.5 * (pts[i - 1][1] + cy))
                            if i > 1
                            else pts[0]
                        )
                        c1x = px + (2.0 / 3.0) * (cx - px)
                        c1y = py + (2.0 / 3.0) * (cy - py)
                        c2x = mx + (2.0 / 3.0) * (cx - mx)
                        c2y = my + (2.0 / 3.0) * (cy - my)
                        cr.curve_to(c1x, c1y, c2x, c2y, mx, my)
                    cr.line_to(pts[-1][0], pts[-1][1])
                # Anisotropic 45-degree calligraphy nib matrix applied at stroke time
                cr.rotate(-math.pi / 4.0)
                cr.scale(1.0, 0.28)
                cr.set_line_width(stroke.width * 1.55)
                cr.set_line_cap(cairo.LINE_CAP_SQUARE)
                cr.set_line_join(getattr(cairo, "LINE_JOIN_BEVEL", cairo.LINE_JOIN_MITER))
                cr.stroke()
        else:
            cr.set_line_cap(cairo.LINE_CAP_ROUND)
            cr.set_line_join(cairo.LINE_JOIN_ROUND)
            if len(pts) == 1:
                cr.arc(pts[0][0], pts[0][1], stroke.width * 0.5, 0.0, 2.0 * math.pi)
                cr.fill()
            elif len(pts) == 2:
                cr.move_to(pts[0][0], pts[0][1])
                cr.line_to(pts[1][0], pts[1][1])
                cr.stroke()
            else:
                # Quadratic midpoint smoothing converted to cubic Bezier for crisp Win7 ink
                cr.move_to(pts[0][0], pts[0][1])
                for i in range(1, len(pts) - 1):
                    cx, cy = pts[i]
                    nx, ny = pts[i + 1]
                    mx = 0.5 * (cx + nx)
                    my = 0.5 * (cy + ny)
                    px, py = (
                        (0.5 * (pts[i - 1][0] + cx), 0.5 * (pts[i - 1][1] + cy))
                        if i > 1
                        else pts[0]
                    )
                    c1x = px + (2.0 / 3.0) * (cx - px)
                    c1y = py + (2.0 / 3.0) * (cy - py)
                    c2x = mx + (2.0 / 3.0) * (cx - mx)
                    c2y = my + (2.0 / 3.0) * (cy - my)
                    cr.curve_to(c1x, c1y, c2x, c2y, mx, my)
                cr.line_to(pts[-1][0], pts[-1][1])
                cr.stroke()
    cr.restore()


# ---------------------------------------------------------------------------
# Pure Cairo / GdkPixbuf / Texture Utilities (Zero External Dependencies)
# ---------------------------------------------------------------------------


def cairo_surface_to_png_bytes(surface: cairo.ImageSurface) -> bytes:
    buf = io.BytesIO()
    surface.write_to_png(buf)
    return buf.getvalue()


def cairo_surface_to_rgba_bytes(surface: cairo.ImageSurface) -> tuple[int, int, bytes]:
    """Extract un-premultiplied tightly packed RGBA8 bytes from a Cairo ARGB32 surface."""
    surface.flush()
    w = int(surface.get_width())
    h = int(surface.get_height())
    stride = int(surface.get_stride())
    if w <= 0 or h <= 0:
        return 0, 0, b""
    raw = memoryview(surface.get_data())
    out = bytearray(w * h * 4)
    little_endian = sys.byteorder == "little"
    dst = 0
    for y in range(h):
        row_off = y * stride
        for x in range(w):
            p = row_off + x * 4
            if little_endian:
                b, g, r, a = raw[p], raw[p + 1], raw[p + 2], raw[p + 3]
            else:
                a, r, g, b = raw[p], raw[p + 1], raw[p + 2], raw[p + 3]
            if 0 < a < 255:
                half = a >> 1
                r = min(255, (r * 255 + half) // a)
                g = min(255, (g * 255 + half) // a)
                b = min(255, (b * 255 + half) // a)
            elif a == 0:
                r = g = b = 0
            out[dst] = r
            out[dst + 1] = g
            out[dst + 2] = b
            out[dst + 3] = a
            dst += 4
    return w, h, bytes(out)


def _build_web_gray_palette() -> tuple[bytes, list[int]]:
    """
    Build a 256-entry RGB palette:
      - 0..215:   6x6x6 web-safe RGB cube (levels 0, 51, 102, 153, 204, 255)
      - 216..254: 39-step grayscale ramp (for crisp Win7 UI text & chrome)
      - 255:      transparent key slot
    Returns `(palette_768_bytes, gray_lut_256)`.
    """
    pal = bytearray(256 * 3)
    idx = 0
    for r in (0, 51, 102, 153, 204, 255):
        for g in (0, 51, 102, 153, 204, 255):
            for b in (0, 51, 102, 153, 204, 255):
                pal[idx * 3] = r
                pal[idx * 3 + 1] = g
                pal[idx * 3 + 2] = b
                idx += 1
    gray_entries: list[tuple[int, int]] = []
    # Include the 6 cube grays too for nearest-gray lookup
    for ci, gv in enumerate((0, 51, 102, 153, 204, 255)):
        gray_entries.append((ci * 43, gv))
    for gi in range(39):
        gv = int(round((gi + 1) * 255.0 / 40.0))
        p_idx = 216 + gi
        pal[p_idx * 3] = gv
        pal[p_idx * 3 + 1] = gv
        pal[p_idx * 3 + 2] = gv
        gray_entries.append((p_idx, gv))
    gray_lut = [0] * 256
    for v in range(256):
        best_idx = 0
        best_d = 999
        for p_idx, gv in gray_entries:
            d = abs(v - gv)
            if d < best_d:
                best_d = d
                best_idx = p_idx
        gray_lut[v] = best_idx
    return bytes(pal), gray_lut


_GIF_WEB_PALETTE, _GIF_GRAY_LUT = _build_web_gray_palette()
_GIF_CUBE_LUT = tuple((v * 5 + 127) // 255 for v in range(256))


def _gif_lzw_encode(indices: bytes | bytearray, min_code_size: int = 8) -> bytes:
    """Standard GIF89a LSB-first variable-width LZW encoder (9..12-bit codes + CLEAR/EOI)."""
    clear_code = 1 << min_code_size
    eoi_code = clear_code + 1
    code_size = min_code_size + 1
    next_code = eoi_code + 1

    stream = bytearray()
    bit_buf = 0
    bit_count = 0

    def _emit(code: int, size: int) -> None:
        nonlocal bit_buf, bit_count
        bit_buf |= code << bit_count
        bit_count += size
        while bit_count >= 8:
            stream.append(bit_buf & 0xFF)
            bit_buf >>= 8
            bit_count -= 8

    _emit(clear_code, code_size)
    if indices:
        table: dict[int, int] = {}
        prefix = indices[0]
        for k in indices[1:]:
            key = (prefix << 8) | k
            hit = table.get(key)
            if hit is not None:
                prefix = hit
            else:
                _emit(prefix, code_size)
                if next_code < 4096:
                    if next_code == (1 << code_size):
                        code_size += 1
                    table[key] = next_code
                    next_code += 1
                else:
                    _emit(clear_code, code_size)
                    table.clear()
                    code_size = min_code_size + 1
                    next_code = eoi_code + 1
                prefix = k
        _emit(prefix, code_size)
        if next_code == (1 << code_size) and code_size < 12:
            code_size += 1
    _emit(eoi_code, code_size)
    if bit_count > 0:
        stream.append(bit_buf & 0xFF)

    # Pack into GIF sub-blocks (<= 255 bytes each) + zero terminator
    out = bytearray()
    out.append(min_code_size)
    pos = 0
    n = len(stream)
    while pos < n:
        chunk_len = min(255, n - pos)
        out.append(chunk_len)
        out.extend(stream[pos : pos + chunk_len])
        pos += chunk_len
    out.append(0)
    return bytes(out)


def encode_rgba_gif89a(
    width: int,
    height: int,
    rgba_bytes: bytes | bytearray | memoryview,
) -> bytes:
    """
    Pure-Python stdlib RGBA -> GIF89a encoder (zero third-party deps).
    Uses exact palette when <= 255 distinct opaque RGB colors exist, otherwise
    quantizes cleanly with the 6x6x6 web cube + 39-step grayscale ramp (255=transparent).
    """
    if width <= 0 or height <= 0:
        raise ValueError("GIF dimensions must be positive")
    if width > 65535 or height > 65535:
        raise ValueError("GIF dimensions exceed 65535")
    expected = width * height * 4
    buf = memoryview(rgba_bytes)
    if len(buf) < expected:
        raise ValueError(f"Expected at least {expected} RGBA bytes, got {len(buf)}")

    npix = width * height
    exact_map: dict[int, int] = {}
    has_transparent = False
    use_exact = True
    for i in range(0, expected, 4):
        if buf[i + 3] < 128:
            has_transparent = True
            continue
        rgb = (buf[i] << 16) | (buf[i + 1] << 8) | buf[i + 2]
        if rgb not in exact_map:
            if len(exact_map) >= 255:
                use_exact = False
                break
            exact_map[rgb] = len(exact_map)

    indices = bytearray(npix)
    trans_idx = 255
    if use_exact:
        pal = bytearray(256 * 3)
        for rgb, idx in exact_map.items():
            pal[idx * 3] = (rgb >> 16) & 0xFF
            pal[idx * 3 + 1] = (rgb >> 8) & 0xFF
            pal[idx * 3 + 2] = rgb & 0xFF
        palette_bytes = bytes(pal)
        p_idx = 0
        for i in range(0, expected, 4):
            if buf[i + 3] < 128:
                indices[p_idx] = trans_idx
            else:
                rgb = (buf[i] << 16) | (buf[i + 1] << 8) | buf[i + 2]
                indices[p_idx] = exact_map[rgb]
            p_idx += 1
    else:
        palette_bytes = _GIF_WEB_PALETTE
        cube_lut = _GIF_CUBE_LUT
        gray_lut = _GIF_GRAY_LUT
        p_idx = 0
        for i in range(0, expected, 4):
            a = buf[i + 3]
            if a < 128:
                has_transparent = True
                indices[p_idx] = trans_idx
            else:
                r, g, b = buf[i], buf[i + 1], buf[i + 2]
                hi = r if r >= g else g
                if b > hi:
                    hi = b
                lo = r if r <= g else g
                if b < lo:
                    lo = b
                if hi - lo <= 8:
                    indices[p_idx] = gray_lut[(r + g + b) // 3]
                else:
                    indices[p_idx] = cube_lut[r] * 36 + cube_lut[g] * 6 + cube_lut[b]
            p_idx += 1

    out = bytearray()
    # 1. GIF89a Header
    out.extend(b"GIF89a")
    # 2. Logical Screen Descriptor (GCT=1, ColorRes=7, Sort=0, GCTSize=7 -> 256 colors)
    bg_idx = trans_idx if has_transparent else 0
    out.extend(struct.pack("<HHBBB", width, height, 0xF7, bg_idx, 0))
    # 3. Global Color Table (768 bytes)
    out.extend(palette_bytes)
    # 4. Graphic Control Extension
    gce_packed = 0x01 if has_transparent else 0x00
    out.extend(struct.pack("<BBBBHBB", 0x21, 0xF9, 0x04, gce_packed, 0, trans_idx, 0x00))
    # 5. Image Descriptor
    out.extend(struct.pack("<BHHHHB", 0x2C, 0, 0, width, height, 0x00))
    # 6. LZW Image Data
    out.extend(_gif_lzw_encode(indices, min_code_size=8))
    # 7. GIF Trailer
    out.append(0x3B)
    return bytes(out)


def build_single_file_html(png_bytes: bytes, title: str = "Snip") -> bytes:
    """Build a self-contained UTF-8 HTML5 document embedding `png_bytes` as a base64 data URI."""
    safe_title = html.escape((title or "Snip").strip() or "Snip", quote=True)
    b64 = base64.b64encode(png_bytes).decode("ascii")
    doc = (
        "<!DOCTYPE html>\n"
        "<html lang=\"en\">\n"
        "<head>\n"
        "  <meta charset=\"utf-8\">\n"
        f"  <title>{safe_title}</title>\n"
        "  <style>\n"
        "    body { margin: 0; padding: 16px; background: #eef3fa; "
        "font-family: 'Segoe UI', sans-serif; display: flex; justify-content: center; }\n"
        "    img { max-width: 100%; height: auto; box-shadow: 0 2px 8px rgba(0,0,0,0.18); "
        "background: #ffffff; }\n"
        "  </style>\n"
        "</head>\n"
        "<body>\n"
        f"  <img src=\"data:image/png;base64,{b64}\" alt=\"{safe_title}\">\n"
        "</body>\n"
        "</html>\n"
    )
    return doc.encode("utf-8")


def build_mhtml_document(png_bytes: bytes, title: str = "Snip") -> bytes:
    """Build a standards-compliant RFC 2557 Single File Web Archive (.mht) embedding `png_bytes`."""
    clean_title = " ".join(((title or "Snip").strip() or "Snip").splitlines())
    safe_title = html.escape(clean_title, quote=True)
    boundary = "----=_NextPart_Aero7Snip_01DC0001"
    date_hdr = email.utils.formatdate(usegmt=True)

    html_body = (
        "<!DOCTYPE html>\r\n"
        "<html>\r\n"
        "<head>\r\n"
        "<meta charset=\"utf-8\">\r\n"
        f"<title>{safe_title}</title>\r\n"
        "</head>\r\n"
        "<body style=\"margin:0;padding:16px;background:#eef3fa;\">\r\n"
        f"<img src=\"cid:snip-image@aero7\" alt=\"{safe_title}\">\r\n"
        "</body>\r\n"
        "</html>\r\n"
    )
    raw_html_b64 = base64.b64encode(html_body.encode("utf-8")).decode("ascii")
    html_b64 = "\r\n".join(raw_html_b64[i : i + 76] for i in range(0, len(raw_html_b64), 76))
    raw_png_b64 = base64.b64encode(png_bytes).decode("ascii")
    png_b64 = "\r\n".join(raw_png_b64[i : i + 76] for i in range(0, len(raw_png_b64), 76))

    parts = [
        "From: <Saved by Aero7 Snipping Tool>",
        f"Subject: {clean_title}",
        f"Date: {date_hdr}",
        "MIME-Version: 1.0",
        f'Content-Type: multipart/related; type="text/html"; boundary="{boundary}"',
        "",
        "This is a multi-part message in MIME format.",
        "",
        f"--{boundary}",
        'Content-Type: text/html; charset="utf-8"',
        "Content-Transfer-Encoding: base64",
        "Content-Location: http://aero7.local/snip.html",
        "",
        html_b64,
        "",
        f"--{boundary}",
        "Content-Type: image/png",
        "Content-Transfer-Encoding: base64",
        "Content-ID: <snip-image@aero7>",
        "Content-Location: http://aero7.local/snip.png",
        "",
        png_b64,
        "",
        f"--{boundary}--",
        "",
    ]
    return "\r\n".join(parts).encode("utf-8")


def cairo_surface_to_pixbuf(surface: cairo.ImageSurface) -> GdkPixbuf.Pixbuf:
    png_data = cairo_surface_to_png_bytes(surface)
    loader = GdkPixbuf.PixbufLoader.new_with_type("png")
    loader.write(png_data)
    loader.close()
    pb = loader.get_pixbuf()
    if pb is None:
        raise RuntimeError("GdkPixbufLoader returned None")
    return pb


def _has_writable_pixbuf_format(fmt_name: str) -> bool:
    try:
        for fmt in GdkPixbuf.Pixbuf.get_formats():
            if fmt.get_name() == fmt_name and fmt.is_writable():
                return True
    except Exception:
        pass
    return False


def uri_to_local_path(uri: str) -> Path | None:
    if not uri:
        return None
    try:
        gf = Gio.File.new_for_uri(uri)
        p = gf.get_path()
        if p:
            return Path(p)
    except Exception:
        pass
    try:
        parsed = urllib.parse.urlparse(uri)
        if parsed.scheme in ("file", ""):
            raw = urllib.parse.unquote(parsed.path)
            if raw:
                return Path(raw)
    except Exception:
        pass
    return None


def get_session_bus(app: Gtk.Application | None) -> Gio.DBusConnection:
    if app is not None:
        conn = app.get_dbus_connection()
        if conn is not None:
            return conn
    return Gio.bus_get_sync(Gio.BusType.SESSION, None)


# ---------------------------------------------------------------------------
# Authentic 125% DPI SnippingTool.exe Toolbar Sprite Loader + Cairo Fallback
# ---------------------------------------------------------------------------

SNIP_SPRITE_FILES: dict[str, str] = {
    "new": "snip-new.png",
    "new_ed": "snip-new-ed.png",
    "cancel": "snip-cancel.png",
    "options": "snip-options.png",
    "save": "snip-save.png",
    "copy": "snip-copy.png",
    "send_email": "snip-email.png",
    "email": "snip-email.png",
    "pen": "snip-pen.png",
    "highlighter": "snip-highlighter.png",
    "eraser": "snip-eraser.png",
}

_SNIP_SPRITE_CACHE: dict[str, cairo.ImageSurface | None] = {}


def find_snip_sprite(kind: str) -> Path | None:
    """Locate an optional local BYOA 125% DPI `SnippingTool.exe` PNG sprite."""
    fname = SNIP_SPRITE_FILES.get(kind, kind if kind.endswith(".png") else "")
    if not fname:
        return None
    here = Path(__file__).resolve()
    candidates = [
        here.parent / "assets" / fname,
        Path.home() / ".local" / "share" / "aero7-apps" / "snipping" / "assets" / fname,
    ]
    for up in (2, 3):
        if len(here.parents) > up:
            candidates.append(here.parents[up] / "local-assets" / "ui" / "snipping" / fname)
    for cand in candidates:
        try:
            if cand.is_file():
                return cand
        except OSError:
            continue
    return None


def _load_snip_sprite_surface(kind: str) -> cairo.ImageSurface | None:
    if kind in _SNIP_SPRITE_CACHE:
        return _SNIP_SPRITE_CACHE[kind]
    path = find_snip_sprite(kind)
    surf: cairo.ImageSurface | None = None
    if path is not None:
        try:
            surf = cairo.ImageSurface.create_from_png(str(path))
        except Exception:
            surf = None
    _SNIP_SPRITE_CACHE[kind] = surf
    return surf


def make_snip_toolbar_icon(
    kind: str,
    width: int = 16,
    height: int = 16,
    color_cb: Callable[[], tuple[float, float, float]] | None = None,
) -> Gtk.DrawingArea:
    """
    Build a Snipping Tool toolbar icon using authentic extracted `SnippingTool.exe`
    125% DPI sprites (`assets/snip-*.png`) when present locally, falling back cleanly
    to clean-room Cairo vector artwork (`make_snip_glyph()`) when absent.
    """
    surf = _load_snip_sprite_surface(kind)
    if surf is None and kind == "new_ed":
        surf = _load_snip_sprite_surface("new")
    if surf is None:
        fallback_kind = "new" if kind == "new_ed" else kind
        return make_snip_glyph(fallback_kind, width, height, color_cb=color_cb)

    area = Gtk.DrawingArea()
    area.add_css_class("sn-sprite-icon")
    area.set_content_width(width)
    area.set_content_height(height)
    area.set_halign(Gtk.Align.CENTER)
    area.set_valign(Gtk.Align.CENTER)

    def _draw(_area: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        sw = float(surf.get_width())
        sh = float(surf.get_height())
        if sw <= 0 or sh <= 0 or w <= 0 or h <= 0:
            return
        scale = min(float(w) / sw, float(h) / sh)
        dw = sw * scale
        dh = sh * scale
        ox = (float(w) - dw) * 0.5
        oy = (float(h) - dh) * 0.5
        cr.save()
        cr.translate(ox, oy)
        cr.scale(scale, scale)
        cr.set_source_surface(surf, 0.0, 0.0)
        if hasattr(cairo, "FILTER_BEST"):
            cr.get_source().set_filter(cairo.FILTER_BEST)
        cr.paint()
        cr.restore()
        # Show active pen color indicator bar beneath the sprite when color_cb is provided
        if color_cb is not None:
            r, g, b = color_cb()
            cr.save()
            cr.set_source_rgb(r, g, b)
            cr.rectangle(1.0, max(0.0, float(h) - 2.5), max(2.0, float(w) - 2.0), 2.5)
            cr.fill()
            cr.restore()

    area.set_draw_func(_draw)
    return area


# ---------------------------------------------------------------------------
# aero7-dwm Portal IPC Screen Capture Helper (`aero7-dwm-portal.sock`)
# ---------------------------------------------------------------------------


def default_dwm_portal_socket(env: Mapping[str, str] | None = None) -> Path:
    """Return `$XDG_RUNTIME_DIR/aero7-dwm-portal.sock` (falling back to `/tmp`)."""
    src = env if env is not None else os.environ
    rt = (src.get("XDG_RUNTIME_DIR") or "").strip() or "/tmp"
    return Path(rt) / "aero7-dwm-portal.sock"


def is_aero7_dwm_session(
    env: Mapping[str, str] | None = None,
    socket_path: Path | None = None,
) -> bool:
    """Return True when running under the standalone `aero7-dwm` compositor."""
    src = env if env is not None else os.environ
    desktop = (src.get("XDG_CURRENT_DESKTOP") or "").lower()
    session = (src.get("DESKTOP_SESSION") or "").lower()
    if "aero7dwm" in desktop or "aero7-dwm" in desktop or "aero7-dwm" in session:
        return True
    sock = socket_path if socket_path is not None else default_dwm_portal_socket(src)
    try:
        return sock.exists()
    except OSError:
        return False


def resolve_capture_strategy(capture_mode: str, *, dwm_active: bool) -> dict[str, Any]:
    """
    Pure capture policy resolving backend & overlay mode:
      - Under `aero7-dwm`: captures lossless full frame via `aero7-dwm-portal.sock`
        (`capture_frame` IPC) with non-interactive portal fallback, and ALWAYS presents
        the authentic Win7 frosted red-bordered overlay for Rect, Free-form, and Window snips
        (never breaking out into GNOME dark Portal UI).
      - Under GNOME: uses non-interactive portal + Win7 frosted red-bordered overlay for
        Rect/Free-form/Full-screen, and falls back to non-interactive + Win7 overlay if
        Window interactive portal is unavailable.
    """
    overlay_mode = (
        MODE_FREEFORM
        if capture_mode == MODE_FREEFORM
        else (MODE_WINDOW if capture_mode == MODE_WINDOW else MODE_RECT)
    )
    if dwm_active:
        use_overlay = capture_mode in (MODE_RECT, MODE_FREEFORM, MODE_WINDOW)
        return {
            "backend": "aero7_dwm_ipc",
            "portal_interactive": False,
            "use_win7_overlay": use_overlay,
            "overlay_mode": overlay_mode,
        }
    return {
        "backend": "xdg_portal",
        "portal_interactive": capture_mode == MODE_WINDOW,
        "use_win7_overlay": capture_mode in (MODE_RECT, MODE_FREEFORM),
        "overlay_mode": overlay_mode,
    }


def capture_frame_via_dwm_portal(
    socket_path: Path | None = None,
    *,
    timeout_sec: float = 4.0,
) -> tuple[int, int, int, bytes] | None:
    """
    Request an on-demand lossless RGBA frame from `aero7-dwm` over Unix socket IPC
    (`{"id":1,"cmd":"capture_frame","out_path":"..."}`). Returns `(width, height, stride, rgba)`
    or `None` cleanly if unavailable or timed out.
    """
    if not hasattr(socket, "AF_UNIX"):
        return None
    sock_path = socket_path if socket_path is not None else default_dwm_portal_socket()
    if not sock_path.exists():
        return None

    fd, tmp_name = tempfile.mkstemp(prefix="aero7-snip-frame-", suffix=".rgba")
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        req_line = json.dumps({"id": 1, "cmd": "capture_frame", "out_path": str(tmp_path)}) + "\n"
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as cli:
            cli.settimeout(max(0.5, float(timeout_sec)))
            cli.connect(str(sock_path))
            cli.sendall(req_line.encode("utf-8"))
            chunks: list[bytes] = []
            while True:
                data = cli.recv(4096)
                if not data:
                    break
                chunks.append(data)
                if b"\n" in data:
                    break
        raw_reply = b"".join(chunks).decode("utf-8", errors="replace").splitlines()
        if not raw_reply:
            return None
        reply = json.loads(raw_reply[0])
        if not reply.get("ok"):
            return None
        width = int(reply.get("width", 0))
        height = int(reply.get("height", 0))
        stride = int(reply.get("stride", width * 4))
        out_path = Path(str(reply.get("path") or tmp_path))
        if width <= 0 or height <= 0 or stride < width * 4 or not out_path.is_file():
            return None
        rgba = out_path.read_bytes()
        if len(rgba) < stride * height:
            return None
        return (width, height, stride, rgba[: stride * height])
    except Exception:
        return None
    finally:
        try:
            if tmp_path.exists():
                tmp_path.unlink()
        except OSError:
            pass


def _normalize_window_rects(raw_windows: Any) -> list[dict[str, Any]]:
    """Filter and normalize compositor window rect records for Hover-Window Snip."""
    if not isinstance(raw_windows, list):
        return []
    out: list[dict[str, Any]] = []
    for item in raw_windows:
        if not isinstance(item, Mapping):
            continue
        if bool(item.get("minimized", False)):
            continue
        title = str(item.get("title") or "")
        app_id = str(item.get("app_id") or "")
        if title.strip().lower() == "aero7 snip selection" or app_id.strip().lower() == APP_ID.lower():
            continue
        try:
            x = int(round(float(item.get("x", 0))))
            y = int(round(float(item.get("y", 0))))
            w = int(round(float(item.get("w", 0))))
            h = int(round(float(item.get("h", 0))))
        except (TypeError, ValueError):
            continue
        if w < 4 or h < 4:
            continue
        out.append(
            {
                "id": item.get("id"),
                "title": title,
                "app_id": app_id,
                "x": x,
                "y": y,
                "w": w,
                "h": h,
                "focused": bool(item.get("focused", False)),
                "minimized": False,
            }
        )
    return out


def query_window_rects_via_dwm_portal(
    socket_path: Path | None = None,
    *,
    timeout_sec: float = 1.5,
) -> list[dict[str, Any]]:
    """Query visible window rects from `aero7-dwm` over `$XDG_RUNTIME_DIR/aero7-dwm-portal.sock`."""
    if not hasattr(socket, "AF_UNIX"):
        return []
    sock_path = socket_path if socket_path is not None else default_dwm_portal_socket()
    try:
        if not sock_path.exists():
            return []
        req_line = json.dumps({"id": 1, "cmd": "list_window_rects"}) + "\n"
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as cli:
            cli.settimeout(max(0.3, float(timeout_sec)))
            cli.connect(str(sock_path))
            cli.sendall(req_line.encode("utf-8"))
            chunks: list[bytes] = []
            while True:
                data = cli.recv(8192)
                if not data:
                    break
                chunks.append(data)
                if b"\n" in data:
                    break
        raw_lines = b"".join(chunks).decode("utf-8", errors="replace").splitlines()
        if not raw_lines:
            return []
        reply = json.loads(raw_lines[0])
        if not isinstance(reply, dict) or not reply.get("ok"):
            return []
        return _normalize_window_rects(reply.get("windows"))
    except Exception:
        return []


def query_window_rects_via_shell_bridge() -> list[dict[str, Any]]:
    """Query visible window rects from GNOME `org.aero7.ShellBridge.ListWindowRects()`."""
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        res = bus.call_sync(
            "org.aero7.ShellBridge",
            "/org/aero7/ShellBridge",
            "org.aero7.ShellBridge",
            "ListWindowRects",
            None,
            GLib.VariantType.new("(s)"),
            Gio.DBusCallFlags.NONE,
            1200,
            None,
        )
        raw_json = res.unpack()[0] if res is not None else ""
        if not raw_json:
            return []
        parsed = json.loads(raw_json)
        if isinstance(parsed, dict):
            return _normalize_window_rects(parsed.get("windows"))
        return _normalize_window_rects(parsed)
    except Exception:
        return []


def query_visible_window_rects(socket_path: Path | None = None) -> list[dict[str, Any]]:
    """Query visible top-level window rects from `aero7-dwm` portal socket or GNOME ShellBridge."""
    rects = query_window_rects_via_dwm_portal(socket_path=socket_path)
    if rects:
        return rects
    return query_window_rects_via_shell_bridge()


def hit_test_window_rect(
    px: float,
    py: float,
    windows: Sequence[Mapping[str, Any]],
) -> dict[str, Any] | None:
    """
    Return the topmost visible non-minimized window rect containing desktop point `(px, py)`.
    Prefers focused window when overlapping windows share hit-test priority; otherwise first
    matching entry in compositor stacking order.
    """
    matches: list[dict[str, Any]] = []
    for win in _normalize_window_rects(list(windows)):
        x, y, w, h = win["x"], win["y"], win["w"], win["h"]
        if x <= px < x + w and y <= py < y + h:
            matches.append(win)
    if not matches:
        return None
    for m in matches:
        if m.get("focused"):
            return m
    return matches[0]


# ---------------------------------------------------------------------------
# Authentic Windows 7 Cairo Vector Glyphs for Snipping Tool
# ---------------------------------------------------------------------------


def make_snip_glyph(
    kind: str,
    width: int = 16,
    height: int = 16,
    color_cb: Callable[[], tuple[float, float, float]] | None = None,
) -> Gtk.DrawingArea:
    """Crisp subpixel Cairo vector icons matching Windows 7 SnippingTool.exe."""
    area = Gtk.DrawingArea()
    area.set_content_width(width)
    area.set_content_height(height)
    area.set_halign(Gtk.Align.CENTER)
    area.set_valign(Gtk.Align.CENTER)

    def _draw(widget: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        alpha = 1.0 if widget.is_sensitive() else 0.42
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.set_line_join(cairo.LINE_JOIN_ROUND)
        scaled_16 = kind not in ("chevron", "swatch", "help")
        if scaled_16 and (w != 16 or h != 16) and w > 0 and h > 0:
            cr.save()
            sc = min(w, h) / 16.0
            cr.translate((w - 16.0 * sc) * 0.5, (h - 16.0 * sc) * 0.5)
            cr.scale(sc, sc)

        if kind == "new":
            # Iconic Win7 Snipping Tool: red-rimmed white selection oval + silver blades + blue handles
            cr.save()
            cr.translate(7.4, 6.2)
            cr.rotate(-0.22)
            cr.scale(1.0, 0.72)
            cr.arc(0.0, 0.0, 5.4, 0.0, math.tau)
            oval_bg = cairo.LinearGradient(0.0, -5.4, 0.0, 5.4)
            oval_bg.add_color_stop_rgba(0.0, 1.0, 1.0, 1.0, 0.98 * alpha)
            oval_bg.add_color_stop_rgba(1.0, 0.88, 0.93, 0.99, 0.96 * alpha)
            cr.set_source(oval_bg)
            cr.fill_preserve()
            cr.set_source_rgba(0.90, 0.16, 0.14, 0.96 * alpha)
            cr.set_line_width(1.35)
            cr.stroke()
            cr.restore()

            # Silver steel scissor blades angled up-left
            cr.set_source_rgba(0.36, 0.44, 0.54, 0.98 * alpha)
            cr.set_line_width(1.65)
            cr.move_to(9.8, 10.6)
            cr.line_to(3.8, 4.2)
            cr.move_to(11.4, 9.0)
            cr.line_to(6.2, 2.8)
            cr.stroke()
            cr.set_source_rgba(0.94, 0.97, 1.0, 0.86 * alpha)
            cr.set_line_width(0.65)
            cr.move_to(9.0, 9.6)
            cr.line_to(4.6, 4.8)
            cr.stroke()
            # Pivot screw
            cr.arc(8.1, 7.6, 0.95, 0, math.tau)
            cr.set_source_rgba(0.20, 0.28, 0.38, 0.96 * alpha)
            cr.fill()
            # Glossy Win7 sapphire-blue finger loops
            for lx, ly in ((9.8, 12.6), (13.2, 10.6)):
                cr.arc(lx, ly, 2.15, 0, math.tau)
                cr.set_source_rgba(0.10, 0.52, 0.88, 0.98 * alpha)
                cr.set_line_width(1.55)
                cr.stroke()

        elif kind == "delay":
            # Win7 glossy stopwatch / timer
            cx, cy, r = 8.0, 8.8, 5.4
            cr.move_to(6.2, 2.0)
            cr.line_to(9.8, 2.0)
            cr.set_source_rgba(0.22, 0.42, 0.64, 0.95 * alpha)
            cr.set_line_width(1.6)
            cr.stroke()
            cr.move_to(8.0, 2.0)
            cr.line_to(8.0, 3.5)
            cr.stroke()

            face = cairo.RadialGradient(cx - 1.4, cy - 1.6, 0.5, cx, cy, r)
            face.add_color_stop_rgba(0.0, 1.0, 1.0, 1.0, 0.98 * alpha)
            face.add_color_stop_rgba(1.0, 0.78, 0.90, 1.0, 0.96 * alpha)
            cr.arc(cx, cy, r, 0, 2 * math.pi)
            cr.set_source(face)
            cr.fill_preserve()
            cr.set_source_rgba(0.16, 0.38, 0.64, 0.95 * alpha)
            cr.set_line_width(1.3)
            cr.stroke()

            # Clock hands (navy hour + crimson second)
            cr.move_to(cx, cy)
            cr.line_to(cx, cy - 3.3)
            cr.set_source_rgba(0.12, 0.28, 0.48, 0.96 * alpha)
            cr.set_line_width(1.35)
            cr.stroke()
            cr.move_to(cx, cy)
            cr.line_to(cx + 2.8, cy + 1.3)
            cr.set_source_rgba(0.84, 0.16, 0.16, 0.96 * alpha)
            cr.set_line_width(1.15)
            cr.stroke()

        elif kind == "cancel":
            # Classic Win7 Snipping Tool Cancel icon: crisp white page + bold crimson X
            cr.move_to(3.0, 1.8)
            cr.line_to(10.2, 1.8)
            cr.line_to(13.0, 4.6)
            cr.line_to(13.0, 14.2)
            cr.line_to(3.0, 14.2)
            cr.close_path()
            pg = cairo.LinearGradient(0.0, 1.8, 0.0, 14.2)
            pg.add_color_stop_rgba(0.0, 1.0, 1.0, 1.0, 0.98 * alpha)
            pg.add_color_stop_rgba(1.0, 0.90, 0.93, 0.97, 0.96 * alpha)
            cr.set_source(pg)
            cr.fill_preserve()
            cr.set_source_rgba(0.50, 0.58, 0.68, 0.92 * alpha)
            cr.set_line_width(1.0)
            cr.stroke()
            # Folded corner
            cr.move_to(10.0, 1.9)
            cr.line_to(10.0, 4.7)
            cr.line_to(12.9, 4.7)
            cr.set_source_rgba(0.62, 0.69, 0.78, 0.85 * alpha)
            cr.set_line_width(0.9)
            cr.stroke()
            # Bold glossy Win7 crimson X centered on sheet
            x_grad = cairo.LinearGradient(0.0, 5.0, 0.0, 12.4)
            x_grad.add_color_stop_rgba(0.0, 0.94, 0.34, 0.32, 0.98 * alpha)
            x_grad.add_color_stop_rgba(1.0, 0.64, 0.08, 0.08, 0.98 * alpha)
            cr.set_source(x_grad)
            cr.set_line_width(2.15)
            cr.move_to(5.2, 5.4)
            cr.line_to(10.8, 11.2)
            cr.move_to(10.8, 5.4)
            cr.line_to(5.2, 11.2)
            cr.stroke()

        elif kind == "options":
            # Crisp glossy Win7 blue-silver gear
            cx, cy = 8.0, 8.0
            cr.set_source_rgba(0.20, 0.42, 0.66, 0.95 * alpha)
            cr.set_line_width(2.0)
            for i in range(8):
                ang = i * math.pi / 4.0
                cr.move_to(cx + math.cos(ang) * 4.2, cy + math.sin(ang) * 4.2)
                cr.line_to(cx + math.cos(ang) * 6.3, cy + math.sin(ang) * 6.3)
            cr.stroke()
            gear = cairo.LinearGradient(0, 3, 0, 13)
            gear.add_color_stop_rgba(0.0, 0.92, 0.96, 1.0, 0.98 * alpha)
            gear.add_color_stop_rgba(1.0, 0.60, 0.76, 0.92, 0.98 * alpha)
            cr.arc(cx, cy, 4.7, 0, 2 * math.pi)
            cr.set_source(gear)
            cr.fill_preserve()
            cr.set_source_rgba(0.16, 0.36, 0.58, 0.95 * alpha)
            cr.set_line_width(1.2)
            cr.stroke()
            cr.arc(cx, cy, 2.0, 0, 2 * math.pi)
            cr.set_source_rgba(0.95, 0.98, 1.0, 0.98 * alpha)
            cr.fill_preserve()
            cr.set_source_rgba(0.18, 0.38, 0.60, 0.90 * alpha)
            cr.set_line_width(0.95)
            cr.stroke()

        elif kind == "save":
            # Classic Win7 purple-indigo floppy disk matching SnippingTool.exe toolbar
            cr.rectangle(2.0, 1.8, 12.0, 12.4)
            body = cairo.LinearGradient(0, 1.8, 0, 14.2)
            body.add_color_stop_rgba(0.0, 0.56, 0.44, 0.82, 0.98 * alpha)
            body.add_color_stop_rgba(1.0, 0.34, 0.24, 0.62, 0.98 * alpha)
            cr.set_source(body)
            cr.fill_preserve()
            cr.set_source_rgba(0.24, 0.16, 0.46, 0.96 * alpha)
            cr.set_line_width(1.05)
            cr.stroke()
            # Upper white paper label with faint rule lines
            cr.rectangle(3.6, 2.2, 8.8, 5.6)
            cr.set_source_rgba(0.98, 0.99, 1.0, 0.98 * alpha)
            cr.fill()
            cr.set_source_rgba(0.68, 0.72, 0.80, 0.85 * alpha)
            cr.set_line_width(0.8)
            for ly in (3.8, 5.4, 6.8):
                cr.move_to(4.6, ly)
                cr.line_to(11.4, ly)
            cr.stroke()
            # Lower silver sliding metal shutter
            cr.rectangle(4.4, 9.2, 6.8, 4.6)
            cr.set_source_rgba(0.90, 0.93, 0.97, 0.98 * alpha)
            cr.fill_preserve()
            cr.set_source_rgba(0.32, 0.36, 0.46, 0.88 * alpha)
            cr.set_line_width(0.85)
            cr.stroke()
            cr.rectangle(5.6, 10.0, 1.7, 3.0)
            cr.set_source_rgba(0.36, 0.26, 0.62, 0.92 * alpha)
            cr.fill()

        elif kind == "copy":
            # Twin overlapping Win7 document pages
            for ox, oy in ((2.0, 1.6), (5.4, 4.4)):
                cr.rectangle(ox, oy, 8.2, 9.8)
                pg = cairo.LinearGradient(ox, oy, ox, oy + 9.8)
                pg.add_color_stop_rgba(0.0, 1.0, 1.0, 1.0, 0.98 * alpha)
                pg.add_color_stop_rgba(1.0, 0.84, 0.91, 0.98, 0.98 * alpha)
                cr.set_source(pg)
                cr.fill_preserve()
                cr.set_source_rgba(0.24, 0.44, 0.68, 0.94 * alpha)
                cr.set_line_width(1.1)
                cr.stroke()
            cr.set_source_rgba(0.32, 0.56, 0.82, 0.88 * alpha)
            cr.set_line_width(0.9)
            for ly in (7.0, 9.2, 11.4):
                cr.move_to(7.1, ly)
                cr.line_to(11.9, ly)
            cr.stroke()

        elif kind == "pen":
            # Dynamic colored angled Win7 pen nib + ink stroke tail
            pr, pg, pb = color_cb() if color_cb else PEN_COLORS["red"]
            # Tiny ink wave under nib
            cr.move_to(2.0, 13.8)
            cr.curve_to(4.2, 12.4, 6.2, 14.8, 8.8, 13.4)
            cr.set_source_rgba(pr, pg, pb, 0.95 * alpha)
            cr.set_line_width(1.6)
            cr.stroke()
            # Pen barrel (angled diagonal)
            cr.move_to(4.0, 11.8)
            cr.line_to(5.6, 8.4)
            cr.line_to(11.8, 2.2)
            cr.line_to(14.0, 4.4)
            cr.line_to(7.8, 10.6)
            cr.close_path()
            cr.set_source_rgba(pr, pg, pb, 0.96 * alpha)
            cr.fill_preserve()
            cr.set_source_rgba(0.14, 0.18, 0.24, 0.85 * alpha)
            cr.set_line_width(0.95)
            cr.stroke()
            # Silver grip tip
            cr.move_to(3.2, 12.6)
            cr.line_to(5.6, 8.4)
            cr.line_to(7.8, 10.6)
            cr.close_path()
            cr.set_source_rgba(0.94, 0.96, 0.99, 0.96 * alpha)
            cr.fill_preserve()
            cr.set_source_rgba(0.24, 0.30, 0.38, 0.90 * alpha)
            cr.set_line_width(0.8)
            cr.stroke()

        elif kind == "highlighter":
            # Classic Win7 yellow flat-tip highlighter + yellow glow swatch
            cr.rectangle(2.0, 11.8, 12.0, 3.0)
            cr.set_source_rgba(1.0, 0.92, 0.0, 0.82 * alpha)
            cr.fill()
            # Marker body
            cr.move_to(4.2, 11.2)
            cr.line_to(6.0, 7.8)
            cr.line_to(11.4, 2.0)
            cr.line_to(14.2, 4.8)
            cr.line_to(8.8, 10.6)
            cr.close_path()
            body = cairo.LinearGradient(6, 2, 14, 10)
            body.add_color_stop_rgba(0.0, 1.0, 0.96, 0.42, 0.98 * alpha)
            body.add_color_stop_rgba(1.0, 0.92, 0.78, 0.04, 0.98 * alpha)
            cr.set_source(body)
            cr.fill_preserve()
            cr.set_source_rgba(0.46, 0.38, 0.06, 0.92 * alpha)
            cr.set_line_width(1.0)
            cr.stroke()
            # Chisel yellow tip
            cr.move_to(3.4, 11.8)
            cr.line_to(6.0, 7.8)
            cr.line_to(8.8, 10.6)
            cr.line_to(6.2, 12.0)
            cr.close_path()
            cr.set_source_rgba(1.0, 0.94, 0.16, 0.98 * alpha)
            cr.fill_preserve()
            cr.set_source_rgba(0.48, 0.40, 0.08, 0.88 * alpha)
            cr.set_line_width(0.85)
            cr.stroke()

        elif kind == "eraser":
            # Classic Win7 pink-and-blue rubber eraser block
            cr.save()
            # Pink lower half
            cr.move_to(2.4, 10.2)
            cr.line_to(6.8, 5.8)
            cr.line_to(10.8, 9.8)
            cr.line_to(7.0, 13.6)
            cr.line_to(4.0, 13.6)
            cr.close_path()
            cr.set_source_rgba(0.96, 0.66, 0.72, 0.98 * alpha)
            cr.fill_preserve()
            cr.set_source_rgba(0.56, 0.28, 0.34, 0.92 * alpha)
            cr.set_line_width(1.0)
            cr.stroke()
            # Blue upper half
            cr.move_to(6.8, 5.8)
            cr.line_to(10.2, 2.4)
            cr.line_to(14.2, 6.4)
            cr.line_to(10.8, 9.8)
            cr.close_path()
            cr.set_source_rgba(0.44, 0.72, 0.96, 0.98 * alpha)
            cr.fill_preserve()
            cr.set_source_rgba(0.18, 0.40, 0.66, 0.94 * alpha)
            cr.set_line_width(1.0)
            cr.stroke()
            # Eraser baseline
            cr.move_to(2.0, 13.8)
            cr.line_to(13.8, 13.8)
            cr.set_source_rgba(0.44, 0.56, 0.70, 0.65 * alpha)
            cr.set_line_width(1.0)
            cr.stroke()
            cr.restore()

        elif kind == "rect":
            # Crisp colored rectangle annotation glyph
            sr, sg, sb = color_cb() if color_cb else (0.88, 0.12, 0.12)
            cr.rectangle(2.5, 3.5, 11.0, 9.0)
            cr.set_source_rgba(sr, sg, sb, 0.14 * alpha)
            cr.fill_preserve()
            cr.set_source_rgba(sr, sg, sb, 0.96 * alpha)
            cr.set_line_width(1.8)
            cr.stroke()

        elif kind == "arrow":
            # Crisp diagonal colored arrow annotation glyph
            sr, sg, sb = color_cb() if color_cb else (0.88, 0.12, 0.12)
            cr.set_source_rgba(sr, sg, sb, 0.96 * alpha)
            cr.set_line_width(2.0)
            cr.move_to(2.8, 13.0)
            cr.line_to(10.8, 5.0)
            cr.stroke()
            cr.move_to(13.6, 2.4)
            cr.line_to(7.8, 3.6)
            cr.line_to(12.2, 8.0)
            cr.close_path()
            cr.fill()

        elif kind == "undo":
            # Curved sapphire-blue Win7 Undo arrow
            cr.set_source_rgba(0.14, 0.44, 0.78, 0.96 * alpha)
            cr.set_line_width(2.0)
            cr.move_to(4.4, 6.4)
            cr.curve_to(8.8, 4.2, 13.4, 6.2, 13.0, 10.2)
            cr.curve_to(12.6, 12.6, 10.2, 13.6, 7.2, 13.4)
            cr.stroke()
            # Arrowhead
            cr.move_to(2.4, 6.6)
            cr.line_to(6.8, 3.6)
            cr.line_to(6.4, 8.8)
            cr.close_path()
            cr.fill()

        elif kind == "redo":
            # Mirrored curved sapphire-blue Win7 Redo arrow
            cr.set_source_rgba(0.14, 0.44, 0.78, 0.96 * alpha)
            cr.set_line_width(2.0)
            cr.move_to(11.6, 6.4)
            cr.curve_to(7.2, 4.2, 2.6, 6.2, 3.0, 10.2)
            cr.curve_to(3.4, 12.6, 5.8, 13.6, 8.8, 13.4)
            cr.stroke()
            # Arrowhead
            cr.move_to(13.6, 6.6)
            cr.line_to(9.2, 3.6)
            cr.line_to(9.6, 8.8)
            cr.close_path()
            cr.fill()

        elif kind == "chevron":
            # Micro dark-navy dropdown chevron
            cx, cy = w / 2.0, h / 2.0
            cr.move_to(cx - 3.0, cy - 1.4)
            cr.line_to(cx + 3.0, cy - 1.4)
            cr.line_to(cx, cy + 2.4)
            cr.close_path()
            cr.set_source_rgba(0.12, 0.28, 0.48, 0.94 * alpha)
            cr.fill()

        elif kind == "swatch":
            sr, sg, sb = color_cb() if color_cb else (0.88, 0.12, 0.12)
            cr.rectangle(1.5, 1.5, w - 3.0, h - 3.0)
            cr.set_source_rgba(sr, sg, sb, 0.98 * alpha)
            cr.fill_preserve()
            cr.set_source_rgba(0.16, 0.24, 0.34, 0.75 * alpha)
            cr.set_line_width(1.0)
            cr.stroke()

        elif kind == "help":
            # Classic Windows 7 glossy sapphire-blue circular '?' help orb (shell32 #24)
            cx, cy = w * 0.5, h * 0.5
            r = min(w, h) * 0.44
            s = r / 8.8

            # Soft drop shadow under orb
            cr.save()
            cr.arc(cx, cy + 0.65 * s, r, 0.0, math.tau)
            cr.set_source_rgba(0.03, 0.15, 0.34, 0.24 * alpha)
            cr.fill()
            cr.restore()

            # 3D glossy sapphire sphere
            cr.save()
            cr.arc(cx, cy, r, 0.0, math.tau)
            sphere = cairo.LinearGradient(cx, cy - r, cx, cy + r)
            sphere.add_color_stop_rgba(0.00, 0.48, 0.84, 1.00, 0.99 * alpha)
            sphere.add_color_stop_rgba(0.45, 0.14, 0.54, 0.90, 0.99 * alpha)
            sphere.add_color_stop_rgba(0.50, 0.05, 0.34, 0.72, 0.99 * alpha)
            sphere.add_color_stop_rgba(1.00, 0.18, 0.64, 0.96, 0.99 * alpha)
            cr.set_source(sphere)
            cr.fill_preserve()
            cr.clip()

            # Bottom cyan subsurface glow
            glow = cairo.RadialGradient(cx, cy + r * 0.72, 0.4 * s, cx, cy + r * 0.72, r * 0.95)
            glow.add_color_stop_rgba(0.0, 0.58, 0.94, 1.00, 0.72 * alpha)
            glow.add_color_stop_rgba(1.0, 0.14, 0.60, 0.95, 0.0)
            cr.set_source(glow)
            cr.paint()

            # Curved white upper-dome specular highlight
            cr.save()
            cr.translate(cx, cy - r * 0.44)
            cr.scale(1.0, 0.62)
            cr.arc(0.0, 0.0, r * 0.86, 0.0, math.tau)
            dome = cairo.LinearGradient(0.0, -r * 0.86, 0.0, r * 0.86)
            dome.add_color_stop_rgba(0.0, 1.0, 1.0, 1.0, 0.86 * alpha)
            dome.add_color_stop_rgba(1.0, 1.0, 1.0, 1.0, 0.08 * alpha)
            cr.set_source(dome)
            cr.fill()
            cr.restore()
            cr.restore()

            # Crisp deep sapphire outer rim + luminous inner highlight rim
            cr.arc(cx, cy, r - 0.35, 0.0, math.tau)
            cr.set_source_rgba(0.04, 0.24, 0.52, 0.92 * alpha)
            cr.set_line_width(1.0)
            cr.stroke()

            cr.arc(cx, cy, r - 1.25, 0.0, math.tau)
            cr.set_source_rgba(1.0, 1.0, 1.0, 0.48 * alpha)
            cr.set_line_width(0.8)
            cr.stroke()

            # Bold crisp pure-white '?' glyph with subtle drop shadow
            def _trace_q(dy: float) -> None:
                cr.move_to(cx - 2.35 * s, cy - 2.25 * s + dy)
                cr.curve_to(
                    cx - 2.25 * s,
                    cy - 4.75 * s + dy,
                    cx + 2.45 * s,
                    cy - 4.75 * s + dy,
                    cx + 2.45 * s,
                    cy - 2.15 * s + dy,
                )
                cr.curve_to(
                    cx + 2.45 * s,
                    cy - 0.55 * s + dy,
                    cx + 0.05 * s,
                    cy - 0.25 * s + dy,
                    cx + 0.05 * s,
                    cy + 1.35 * s + dy,
                )

            cr.set_line_width(2.05 * s)
            _trace_q(0.75 * s)
            cr.set_source_rgba(0.02, 0.10, 0.24, 0.62 * alpha)
            cr.stroke()
            cr.arc(cx + 0.05 * s, cy + 4.15 * s + 0.75 * s, 1.15 * s, 0.0, math.tau)
            cr.fill()

            _trace_q(0.0)
            cr.set_source_rgba(1.0, 1.0, 1.0, 0.98 * alpha)
            cr.stroke()
            cr.arc(cx + 0.05 * s, cy + 4.15 * s, 1.15 * s, 0.0, math.tau)
            cr.fill()

        elif kind == "send_email":
            # Classic Win7 Aero glossy cream/blue envelope
            env = cairo.LinearGradient(1.5, 3.0, 1.5, 13.5)
            env.add_color_stop_rgba(0.0, 1.0, 0.99, 0.94, 0.99 * alpha)
            env.add_color_stop_rgba(1.0, 0.86, 0.92, 0.98, 0.99 * alpha)
            cr.rectangle(1.5, 3.0, 13.0, 10.0)
            cr.set_source(env)
            cr.fill_preserve()
            cr.set_source_rgba(0.24, 0.44, 0.68, 0.95 * alpha)
            cr.set_line_width(1.1)
            cr.stroke()

            # Envelope bottom diagonals & upper flap
            cr.set_source_rgba(0.52, 0.66, 0.82, 0.78 * alpha)
            cr.set_line_width(0.95)
            cr.move_to(2.0, 12.5)
            cr.line_to(6.2, 8.2)
            cr.move_to(14.0, 12.5)
            cr.line_to(9.8, 8.2)
            cr.stroke()

            cr.move_to(1.8, 3.3)
            cr.line_to(8.0, 9.0)
            cr.line_to(14.2, 3.3)
            cr.set_source_rgba(0.18, 0.40, 0.66, 0.96 * alpha)
            cr.set_line_width(1.15)
            cr.stroke()

        elif kind == "print":
            # Classic Win7 silver-blue desktop printer + crisp white paper sheet
            cr.rectangle(4.0, 1.5, 8.0, 4.5)
            cr.set_source_rgba(0.98, 0.99, 1.0, 0.98 * alpha)
            cr.fill_preserve()
            cr.set_source_rgba(0.42, 0.52, 0.64, 0.95 * alpha)
            cr.set_line_width(0.9)
            cr.stroke()

            body_grad = cairo.LinearGradient(1.5, 5.5, 1.5, 11.8)
            body_grad.add_color_stop_rgba(0.0, 0.88, 0.93, 0.98, 0.99 * alpha)
            body_grad.add_color_stop_rgba(0.5, 0.70, 0.79, 0.89, 0.99 * alpha)
            body_grad.add_color_stop_rgba(1.0, 0.56, 0.66, 0.78, 0.99 * alpha)
            cr.rectangle(1.5, 5.5, 13.0, 6.2)
            cr.set_source(body_grad)
            cr.fill_preserve()
            cr.set_source_rgba(0.24, 0.36, 0.50, 0.96 * alpha)
            cr.set_line_width(1.0)
            cr.stroke()

            # Green status LED
            cr.arc(12.3, 7.6, 0.95, 0.0, math.tau)
            cr.set_source_rgba(0.18, 0.78, 0.32, 0.98 * alpha)
            cr.fill()

            # Output paper tray
            cr.rectangle(4.2, 9.8, 7.6, 4.7)
            cr.set_source_rgba(1.0, 1.0, 1.0, 0.99 * alpha)
            cr.fill_preserve()
            cr.set_source_rgba(0.36, 0.48, 0.62, 0.95 * alpha)
            cr.set_line_width(0.95)
            cr.stroke()

            cr.set_source_rgba(0.46, 0.56, 0.68, 0.85 * alpha)
            cr.set_line_width(0.8)
            cr.move_to(5.6, 11.4)
            cr.line_to(10.4, 11.4)
            cr.move_to(5.6, 12.9)
            cr.line_to(9.4, 12.9)
            cr.stroke()

        if scaled_16 and (w != 16 or h != 16) and w > 0 and h > 0:
            cr.restore()

    area.set_draw_func(_draw)
    return area


# ---------------------------------------------------------------------------
# Fullscreen Borderless Cairo Crop Overlay (Rectangular & Free-form Snip)
# ---------------------------------------------------------------------------


class Aero7CropOverlay(Gtk.Window):
    """
    Borderless fullscreen overlay showing the frozen desktop veiled with
    authentic Windows 7 translucent milky-white haze (rgba(255,255,255,0.44)).
    Clears the selected rectangle or free-form polygon to 100% vivid crystal
    clarity using Cairo FILL_RULE_EVEN_ODD, draws a crisp #ff1e1e 2px border
    and live W x H pixel badge, and crops exact pixels on mouse release.
    """

    def __init__(
        self,
        app: Gtk.Application,
        full_pixbuf: GdkPixbuf.Pixbuf,
        full_surface: cairo.ImageSurface,
        mode: str,
        hint_text: str,
        on_complete: Callable[[cairo.ImageSurface, list[tuple[float, float]] | None], None],
        on_cancel: Callable[[], None],
        target_monitor: Gdk.Monitor | None = None,
        window_rects: list[dict[str, Any]] | None = None,
    ) -> None:
        super().__init__(application=app)
        self.add_css_class("sn-crop-overlay")
        self.set_decorated(False)
        self.set_title("Aero7 Snip Selection")

        self._full_pixbuf = full_pixbuf
        self._full_surface = full_surface
        self._pb_w = full_pixbuf.get_width()
        self._pb_h = full_pixbuf.get_height()
        self._target_monitor = target_monitor
        self._src_x = 0
        self._src_y = 0
        self._src_w = self._pb_w
        self._src_h = self._pb_h
        self._mode = mode  # MODE_RECT | MODE_FREEFORM | MODE_WINDOW
        self._hint_text = hint_text
        self._on_complete = on_complete
        self._on_cancel = on_cancel
        self._finished = False
        self._window_rects: list[dict[str, Any]] = (
            _normalize_window_rects(window_rects)
            if window_rects is not None
            else (query_visible_window_rects() if mode == MODE_WINDOW else [])
        )
        self._hover_win_rect: dict[str, Any] | None = None

        # Selection state (logical overlay coordinates)
        self._dragging = False
        self._start_x = 0.0
        self._start_y = 0.0
        self._cur_x = 0.0
        self._cur_y = 0.0
        self._free_pts: list[tuple[float, float]] = []

        self.area = Gtk.DrawingArea()
        self.area.set_hexpand(True)
        self.area.set_vexpand(True)
        self.area.set_focusable(True)
        self.area.set_draw_func(self._draw)
        self.set_child(self.area)

        # Crosshair cursor (or pointer in Window picker mode when window list is available)
        cursor_name = "default" if (self._mode == MODE_WINDOW and self._window_rects) else "crosshair"
        try:
            self.set_cursor_from_name(cursor_name)
            self.area.set_cursor_from_name(cursor_name)
        except Exception:
            pass

        # Pointer hover tracking for Win7 Hover-Window Red-Border Picker
        if self._mode == MODE_WINDOW and self._window_rects:
            motion = Gtk.EventControllerMotion()
            motion.connect("motion", self._on_window_hover_motion)
            motion.connect("leave", self._on_window_hover_leave)
            self.area.add_controller(motion)

        # Left-button drag selection
        drag = Gtk.GestureDrag()
        drag.set_button(1)
        drag.connect("drag-begin", self._on_drag_begin)
        drag.connect("drag-update", self._on_drag_update)
        drag.connect("drag-end", self._on_drag_end)
        self.area.add_controller(drag)

        # Right-click cancels cleanly
        rclick = Gtk.GestureClick()
        rclick.set_button(3)
        rclick.connect("pressed", lambda *_a: self._cancel())
        self.area.add_controller(rclick)

        # Escape cancels cleanly
        key_ctrl = Gtk.EventControllerKey()
        key_ctrl.connect("key-pressed", self._on_key_pressed)
        self.add_controller(key_ctrl)

        self.connect("close-request", self._on_close_request)
        self.connect("map", self._on_overlay_mapped)
        self._update_monitor_region()
        if target_monitor is not None and hasattr(self, "fullscreen_on_monitor"):
            try:
                self.fullscreen_on_monitor(target_monitor)
            except Exception:
                self.fullscreen()
        else:
            self.fullscreen()

    def _on_overlay_mapped(self, _w: Gtk.Widget) -> None:
        self._update_monitor_region()
        self.area.grab_focus()
        self.area.queue_draw()

    def _update_monitor_region(self) -> None:
        """Map stitched multi-monitor portal screenshots to the active monitor sub-region."""
        if self._pb_w <= 0 or self._pb_h <= 0:
            return
        self._src_x = 0
        self._src_y = 0
        self._src_w = self._pb_w
        self._src_h = self._pb_h

        try:
            display = self.get_display() or Gdk.Display.get_default()
            if display is None:
                return
            monitors_model = display.get_monitors()
            n_mon = monitors_model.get_n_items() if monitors_model is not None else 0
            if n_mon <= 1:
                return

            monitors: list[Gdk.Monitor] = []
            for idx in range(n_mon):
                mon = monitors_model.get_item(idx)
                if mon is not None:
                    monitors.append(mon)
            if len(monitors) <= 1:
                return

            active_mon: Gdk.Monitor | None = None
            native_surf = self.get_surface()
            if native_surf is not None:
                try:
                    active_mon = display.get_monitor_at_surface(native_surf)
                except Exception:
                    active_mon = None
            if active_mon is None and self._target_monitor is not None and self._target_monitor in monitors:
                active_mon = self._target_monitor
            if active_mon is None:
                active_mon = monitors[0]

            geoms = [m.get_geometry() for m in monitors]
            min_x = min(g.x for g in geoms)
            min_y = min(g.y for g in geoms)
            max_x = max(g.x + g.width for g in geoms)
            max_y = max(g.y + g.height for g in geoms)
            total_w = max_x - min_x
            total_h = max_y - min_y

            ag = active_mon.get_geometry()
            if total_w <= 0 or total_h <= 0 or ag.width <= 0 or ag.height <= 0:
                return
            if total_w == ag.width and total_h == ag.height:
                return

            mon_scale = 1.0
            try:
                mon_scale = float(active_mon.get_scale()) if hasattr(active_mon, "get_scale") else float(active_mon.get_scale_factor())
            except Exception:
                mon_scale = 1.0
            mon_scale = max(1.0, mon_scale)
            mon_phys_w = ag.width * mon_scale
            mon_phys_h = ag.height * mon_scale

            img_aspect = self._pb_w / float(self._pb_h)
            total_aspect = total_w / float(total_h)
            mon_aspect = ag.width / float(ag.height)

            is_multi_desktop_capture = (
                self._pb_w > mon_phys_w * 1.15
                or self._pb_h > mon_phys_h * 1.15
                or (
                    abs(img_aspect - total_aspect) < abs(img_aspect - mon_aspect)
                    and abs(img_aspect - total_aspect) / max(total_aspect, 1e-6) < 0.12
                )
            )
            if not is_multi_desktop_capture:
                return

            rel_x = (ag.x - min_x) / float(total_w)
            rel_y = (ag.y - min_y) / float(total_h)
            rel_w = ag.width / float(total_w)
            rel_h = ag.height / float(total_h)

            sx = max(0, min(self._pb_w - 1, int(round(rel_x * self._pb_w))))
            sy = max(0, min(self._pb_h - 1, int(round(rel_y * self._pb_h))))
            sw = max(1, min(self._pb_w - sx, int(round(rel_w * self._pb_w))))
            sh = max(1, min(self._pb_h - sy, int(round(rel_h * self._pb_h))))

            self._src_x = sx
            self._src_y = sy
            self._src_w = sw
            self._src_h = sh
        except Exception:
            self._src_x = 0
            self._src_y = 0
            self._src_w = self._pb_w
            self._src_h = self._pb_h

    def dismiss_silently(self) -> None:
        """Close the overlay without queueing an asynchronous cancel callback."""
        if self._finished:
            return
        self._finished = True
        try:
            self.close()
        except Exception:
            pass

    def _on_key_pressed(
        self,
        _ctrl: Gtk.EventControllerKey,
        keyval: int,
        _keycode: int,
        _state: Gdk.ModifierType,
    ) -> bool:
        if keyval == Gdk.KEY_Escape:
            self._cancel()
            return True
        return False

    def _on_close_request(self, *_args) -> bool:
        if not self._finished:
            self._finished = True
            GLib.idle_add(self._on_cancel)
        return False

    def _cancel(self) -> None:
        if self._finished:
            return
        self._finished = True
        self.close()
        GLib.idle_add(self._on_cancel)

    def _on_window_hover_motion(self, _ctrl: Any, x: float, y: float) -> None:
        if self._dragging or not self._window_rects:
            return
        w = max(1, self.area.get_width())
        h = max(1, self.area.get_height())
        scale_x = self._src_w / float(w)
        scale_y = self._src_h / float(h)
        desk_x = self._src_x + x * scale_x
        desk_y = self._src_y + y * scale_y
        hit = hit_test_window_rect(desk_x, desk_y, self._window_rects)
        if hit != self._hover_win_rect:
            self._hover_win_rect = hit
            self.area.queue_draw()

    def _on_window_hover_leave(self, _ctrl: Any) -> None:
        if self._hover_win_rect is not None:
            self._hover_win_rect = None
            self.area.queue_draw()

    def _crop_desktop_rect(self, rx: int, ry: int, rw: int, rh: int) -> None:
        sx, sy, sw, sh = self._src_x, self._src_y, self._src_w, self._src_h
        x1 = max(sx, min(sx + sw - 1, int(rx)))
        y1 = max(sy, min(sy + sh - 1, int(ry)))
        x2 = max(x1 + 1, min(sx + sw, int(rx + rw)))
        y2 = max(y1 + 1, min(sy + sh, int(ry + rh)))
        pw = x2 - x1
        ph = y2 - y1
        if pw < 2 or ph < 2:
            self._cancel()
            return
        cropped_pb = self._full_pixbuf.new_subpixbuf(x1, y1, pw, ph).copy()
        surf = pixbuf_to_cairo_surface(cropped_pb)
        if surf is None:
            self._cancel()
            return
        self._finish_with(surf, None)

    def _on_drag_begin(self, _gesture: Gtk.GestureDrag, start_x: float, start_y: float) -> None:
        self._dragging = True
        self._start_x = start_x
        self._start_y = start_y
        self._cur_x = start_x
        self._cur_y = start_y
        if self._mode == MODE_FREEFORM:
            self._free_pts = [(start_x, start_y)]
        self.area.queue_draw()

    def _on_drag_update(self, _gesture: Gtk.GestureDrag, offset_x: float, offset_y: float) -> None:
        if not self._dragging:
            return
        w = max(1, self.area.get_width())
        h = max(1, self.area.get_height())
        nx = max(0.0, min(float(w), self._start_x + offset_x))
        ny = max(0.0, min(float(h), self._start_y + offset_y))
        self._cur_x = nx
        self._cur_y = ny
        if self._mode == MODE_FREEFORM:
            if not self._free_pts or math.hypot(nx - self._free_pts[-1][0], ny - self._free_pts[-1][1]) >= 2.0:
                self._free_pts.append((nx, ny))
        self.area.queue_draw()

    def _on_drag_end(self, _gesture: Gtk.GestureDrag, offset_x: float, offset_y: float) -> None:
        if not self._dragging:
            return
        self._dragging = False
        w = max(1, self.area.get_width())
        h = max(1, self.area.get_height())
        nx = max(0.0, min(float(w), self._start_x + offset_x))
        ny = max(0.0, min(float(h), self._start_y + offset_y))
        self._cur_x = nx
        self._cur_y = ny

        sx, sy, sw, sh = self._src_x, self._src_y, self._src_w, self._src_h
        scale_x = sw / float(w)
        scale_y = sh / float(h)

        if self._mode in (MODE_RECT, MODE_WINDOW):
            x1 = min(self._start_x, nx)
            y1 = min(self._start_y, ny)
            x2 = max(self._start_x, nx)
            y2 = max(self._start_y, ny)
            if (x2 - x1) < 4.0 or (y2 - y1) < 4.0:
                if self._mode == MODE_WINDOW and self._window_rects:
                    desk_x = sx + self._start_x * scale_x
                    desk_y = sy + self._start_y * scale_y
                    hit = self._hover_win_rect or hit_test_window_rect(desk_x, desk_y, self._window_rects)
                    if hit is not None:
                        self._crop_desktop_rect(hit["x"], hit["y"], hit["w"], hit["h"])
                        return
                self.area.queue_draw()
                return
            px = max(sx, min(sx + sw - 1, sx + int(round(x1 * scale_x))))
            py = max(sy, min(sy + sh - 1, sy + int(round(y1 * scale_y))))
            pw = max(1, min(sx + sw - px, int(round((x2 - x1) * scale_x))))
            ph = max(1, min(sy + sh - py, int(round((y2 - y1) * scale_y))))
            cropped_pb = self._full_pixbuf.new_subpixbuf(px, py, pw, ph).copy()
            surf = pixbuf_to_cairo_surface(cropped_pb)
            if surf is None:
                self._cancel()
                return
            self._finish_with(surf, None)
        else:
            if not self._free_pts or math.hypot(nx - self._free_pts[-1][0], ny - self._free_pts[-1][1]) >= 1.5:
                self._free_pts.append((nx, ny))
            if len(self._free_pts) < 3:
                self._free_pts.clear()
                self.area.queue_draw()
                return
            img_pts = [
                (
                    max(float(sx), min(float(sx + sw), sx + px * scale_x)),
                    max(float(sy), min(float(sy + sh), sy + py * scale_y)),
                )
                for (px, py) in self._free_pts
            ]
            min_x = max(sx, int(math.floor(min(p[0] for p in img_pts))))
            min_y = max(sy, int(math.floor(min(p[1] for p in img_pts))))
            max_x = min(sx + sw, int(math.ceil(max(p[0] for p in img_pts))))
            max_y = min(sy + sh, int(math.ceil(max(p[1] for p in img_pts))))
            pw = max_x - min_x
            ph = max_y - min_y
            if pw < 4 or ph < 4:
                self._free_pts.clear()
                self.area.queue_draw()
                return
            out_surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, pw, ph)
            cr = cairo.Context(out_surf)
            rel_pts = [(p[0] - min_x, p[1] - min_y) for p in img_pts]
            cr.move_to(rel_pts[0][0], rel_pts[0][1])
            for rx, ry in rel_pts[1:]:
                cr.line_to(rx, ry)
            cr.close_path()
            cr.clip()
            cr.set_source_surface(self._full_surface, -min_x, -min_y)
            cr.paint()
            self._finish_with(out_surf, rel_pts)

    def _finish_with(
        self,
        surface: cairo.ImageSurface,
        poly: list[tuple[float, float]] | None,
    ) -> None:
        if self._finished:
            return
        self._finished = True
        self.close()
        GLib.idle_add(self._on_complete, surface, poly)

    def _draw_rounded_rect(self, cr: cairo.Context, x: float, y: float, w: float, h: float, r: float) -> None:
        cr.new_sub_path()
        cr.arc(x + w - r, y + r, r, -math.pi / 2.0, 0.0)
        cr.arc(x + w - r, y + h - r, r, 0.0, math.pi / 2.0)
        cr.arc(x + r, y + h - r, r, math.pi / 2.0, math.pi)
        cr.arc(x + r, y + r, r, math.pi, 1.5 * math.pi)
        cr.close_path()

    def _draw(self, _widget: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        if w <= 0 or h <= 0 or self._src_w <= 0 or self._src_h <= 0:
            return

        sx, sy, sw, sh = self._src_x, self._src_y, self._src_w, self._src_h

        # 1. Paint frozen desktop slice for the active monitor at full screen
        cr.save()
        cr.scale(w / float(sw), h / float(sh))
        cr.set_source_surface(self._full_surface, -sx, -sy)
        cr.get_source().set_filter(cairo.FILTER_BILINEAR)
        cr.paint()
        cr.restore()

        scale_x = sw / float(w)
        scale_y = sh / float(h)

        # 2. Paint Win7 milky-white veil rgba(255,255,255,0.44), punching clear hole in selection
        cr.save()
        cr.set_fill_rule(cairo.FILL_RULE_EVEN_ODD)
        cr.rectangle(0, 0, w, h)

        has_rect = (
            self._dragging
            and self._mode in (MODE_RECT, MODE_WINDOW)
            and abs(self._cur_x - self._start_x) >= 2.0
            and abs(self._cur_y - self._start_y) >= 2.0
        )
        has_free = self._dragging and self._mode == MODE_FREEFORM and len(self._free_pts) >= 3
        hover_box: tuple[float, float, float, float] | None = None
        if not has_rect and self._mode == MODE_WINDOW and self._hover_win_rect is not None:
            hw = self._hover_win_rect
            hx = max(0.0, (hw["x"] - sx) / scale_x)
            hy = max(0.0, (hw["y"] - sy) / scale_y)
            hx2 = min(float(w), (hw["x"] + hw["w"] - sx) / scale_x)
            hy2 = min(float(h), (hw["y"] + hw["h"] - sy) / scale_y)
            if hx2 - hx >= 2.0 and hy2 - hy >= 2.0:
                hover_box = (hx, hy, hx2 - hx, hy2 - hy)

        if has_rect:
            rx = min(self._start_x, self._cur_x)
            ry = min(self._start_y, self._cur_y)
            rw = abs(self._cur_x - self._start_x)
            rh = abs(self._cur_y - self._start_y)
            cr.rectangle(rx, ry, rw, rh)
        elif hover_box is not None:
            cr.rectangle(*hover_box)
        elif has_free:
            cr.move_to(self._free_pts[0][0], self._free_pts[0][1])
            for px, py in self._free_pts[1:]:
                cr.line_to(px, py)
            cr.close_path()

        cr.set_source_rgba(1.0, 1.0, 1.0, 0.44)
        cr.fill()
        cr.restore()

        # 3. Crisp #ff1e1e 2px-3px red border + live W x H pixel badge
        badge_text = ""
        badge_anchor_x = 0.0
        badge_anchor_y = 0.0

        if has_rect:
            rx = round(min(self._start_x, self._cur_x))
            ry = round(min(self._start_y, self._cur_y))
            rw = round(abs(self._cur_x - self._start_x))
            rh = round(abs(self._cur_y - self._start_y))
            cr.save()
            cr.rectangle(rx, ry, rw, rh)
            cr.set_source_rgba(1.0, 0x1E / 255.0, 0x1E / 255.0, 0.98)
            cr.set_line_width(2.0)
            cr.stroke()
            cr.restore()

            px_w = max(1, int(round(rw * scale_x)))
            px_h = max(1, int(round(rh * scale_y)))
            badge_text = f"{px_w} × {px_h}"
            badge_anchor_x = rx
            badge_anchor_y = ry - 26.0 if ry >= 30.0 else ry + rh + 6.0

        elif hover_box is not None and self._hover_win_rect is not None:
            rx, ry, rw, rh = (round(v) for v in hover_box)
            cr.save()
            cr.rectangle(rx + 1.5, ry + 1.5, max(1.0, rw - 3.0), max(1.0, rh - 3.0))
            cr.set_source_rgba(1.0, 0x1E / 255.0, 0x1E / 255.0, 0.98)
            cr.set_line_width(3.0)
            cr.stroke()
            cr.restore()

            w_title = str(self._hover_win_rect.get("title") or "").strip()
            dim_txt = f"{self._hover_win_rect['w']} × {self._hover_win_rect['h']}"
            badge_text = f"{w_title}  ({dim_txt})" if w_title else dim_txt
            badge_anchor_x = rx
            badge_anchor_y = ry - 26.0 if ry >= 30.0 else ry + 6.0

        elif self._dragging and self._mode == MODE_FREEFORM and len(self._free_pts) >= 2:
            cr.save()
            cr.set_line_cap(cairo.LINE_CAP_ROUND)
            cr.set_line_join(cairo.LINE_JOIN_ROUND)
            cr.move_to(self._free_pts[0][0], self._free_pts[0][1])
            for px, py in self._free_pts[1:]:
                cr.line_to(px, py)
            cr.set_source_rgba(1.0, 0x1E / 255.0, 0x1E / 255.0, 0.96)
            cr.set_line_width(2.0)
            cr.stroke()
            # Subtle dashed closing guide line
            cr.set_dash([4.0, 4.0])
            cr.set_source_rgba(1.0, 0x1E / 255.0, 0x1E / 255.0, 0.65)
            cr.set_line_width(1.4)
            cr.move_to(self._free_pts[-1][0], self._free_pts[-1][1])
            cr.line_to(self._free_pts[0][0], self._free_pts[0][1])
            cr.stroke()
            cr.restore()

            xs = [p[0] for p in self._free_pts]
            ys = [p[1] for p in self._free_pts]
            px_w = max(1, int(round((max(xs) - min(xs)) * scale_x)))
            px_h = max(1, int(round((max(ys) - min(ys)) * scale_y)))
            badge_text = f"{px_w} × {px_h}"
            badge_anchor_x = self._cur_x + 14.0
            badge_anchor_y = self._cur_y + 14.0

        if badge_text:
            cr.save()
            cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
            cr.set_font_size(12.0)
            ext = cr.text_extents(badge_text)
            bw = ext.width + 16.0
            bh = 22.0
            bx = max(8.0, min(w - bw - 8.0, badge_anchor_x))
            by = max(8.0, min(h - bh - 8.0, badge_anchor_y))
            self._draw_rounded_rect(cr, bx, by, bw, bh, 4.0)
            cr.set_source_rgba(0.08, 0.14, 0.22, 0.86)
            cr.fill_preserve()
            cr.set_source_rgba(1.0, 1.0, 1.0, 0.42)
            cr.set_line_width(1.0)
            cr.stroke()
            cr.set_source_rgba(1.0, 1.0, 1.0, 0.98)
            cr.move_to(bx + 8.0, by + 15.0)
            cr.show_text(badge_text)
            cr.restore()

        # 4. Top-center translucent Aero instruction hint (before user drags)
        if not self._dragging and self._hint_text:
            cr.save()
            cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
            cr.set_font_size(12.5)
            ext = cr.text_extents(self._hint_text)
            pw = ext.width + 26.0
            ph = 28.0
            px = (w - pw) * 0.5
            py = 18.0
            self._draw_rounded_rect(cr, px, py, pw, ph, 5.0)
            grad = cairo.LinearGradient(0, py, 0, py + ph)
            grad.add_color_stop_rgba(0.0, 0.98, 0.99, 1.0, 0.94)
            grad.add_color_stop_rgba(1.0, 0.87, 0.93, 0.99, 0.94)
            cr.set_source(grad)
            cr.fill_preserve()
            cr.set_source_rgba(0.32, 0.54, 0.78, 0.88)
            cr.set_line_width(1.0)
            cr.stroke()
            cr.set_source_rgba(0.08, 0.20, 0.34, 0.98)
            cr.move_to(px + 13.0, py + 18.5)
            cr.show_text(self._hint_text)
            cr.restore()


# ---------------------------------------------------------------------------
# Main Aero7 Snipping Tool Window (Compact Launcher + Annotation Editor)
# ---------------------------------------------------------------------------


class Aero7SnippingWindow(Aero7AppWindow):
    def __init__(
        self,
        app: Gtk.Application,
        initial_path: Path | None = None,
        initial_mode: str | None = None,
    ) -> None:
        # Load saved options first
        self.opt_hide_instruction = False
        self.opt_auto_copy = True
        self.opt_prompt_save = True
        self.opt_show_border = True
        self.opt_border_color = "red"
        self.pen_color_key = "red"  # "red" | "blue" | "black" | "custom"
        self.pen_custom_rgb: tuple[float, float, float] = PEN_COLORS["red"]
        self.pen_width = 4  # 2 | 4 | 7
        self.pen_tip = "round"  # "round" | "chisel"
        self._load_user_options()

        # Core application state
        self.window_mode = "editor" if (initial_path is not None or initial_mode == "editor") else "compact"
        self.capture_mode = MODE_RECT
        self.delay_seconds = 0

        # Active annotation tool state
        self.active_tool = "pen"  # "pen" | "rect" | "arrow" | "highlighter" | "eraser"
        self._syncing_tools = False

        # Captured / opened image + vector strokes
        self._base_surface: cairo.ImageSurface | None = None
        self._img_w = 0
        self._img_h = 0
        self._source_path: Path | None = None
        self._freeform_poly: list[tuple[float, float]] | None = None
        self.strokes: list[Stroke] = []
        self._active_stroke: Stroke | None = None
        self._ink_cache_surface: cairo.ImageSurface | None = None
        self._ink_cache_dirty: bool = True
        self._undo_stack: list[tuple[Any, ...]] = []
        self._redo_stack: list[tuple[Any, ...]] = []
        self._dirty_snip: bool = False
        self._save_prompt_open: bool = False
        self._force_closing: bool = False
        self._print_settings: Gtk.PrintSettings | None = None
        self._page_setup: Gtk.PageSetup | None = None

        # Canvas drag tracking (image coordinates)
        self._drag_start_x = 0.0
        self._drag_start_y = 0.0
        self._eraser_prev: tuple[float, float] | None = None
        self._eraser_drag_removed: list[tuple[int, Stroke]] = []
        self._img_origin_x = 0.0
        self._img_origin_y = 0.0

        # Async capture / countdown / portal / toast state
        self._countdown_timer = 0
        self._countdown_remaining = 0
        self._capture_delay_timer = 0
        self._toast_timer = 0
        self._capture_in_progress = False
        self._capture_seq = 0
        self._portal_active_seq = 0
        self._portal_timeout_id = 0
        self._portal_sub_id = 0
        self._portal_conn: Gio.DBusConnection | None = None
        self._portal_req_path: str | None = None
        self._capture_monitor: Gdk.Monitor | None = None
        self._crop_overlay: Aero7CropOverlay | None = None
        self._compact_status_key = "instr.idle"
        self._compact_status_kwargs: dict[str, Any] = {}
        self._compact_status_style = ""  # "" | "countdown" | "warn"

        init_w = EDITOR_DEFAULT_W if self.window_mode == "editor" else COMPACT_W
        compact_h = COMPACT_COLLAPSED_H if self.opt_hide_instruction else COMPACT_H
        init_h = EDITOR_DEFAULT_H if self.window_mode == "editor" else compact_h

        super().__init__(
            app=app,
            title="Snipping Tool",
            icon_name="accessories-screenshot",
            width=init_w,
            height=init_h,
            show_min=True,
            show_max=False,
            white_client=False,
            extra_css=Path(__file__).resolve().parent / "snipping.css",
        )
        self.add_css_class("aero7-snipping-window")

        self.i18n = BaseI18n(STRINGS, self.gsettings)
        self._lang_sig_id = 0
        if self.gsettings is not None:
            try:
                self._lang_sig_id = self.gsettings.connect(
                    "changed::theme-language",
                    self._on_lang_changed,
                )
            except Exception:
                self._lang_sig_id = 0

        # Inject dynamic Maximize caption button into Aero7AppWindow's titlebar capsule
        # (hidden in Compact mode, visible in Editor mode!)
        self.btn_cap_max: Gtk.Button | None = None
        self._cap_max_icon: Gtk.Image | None = None
        self._install_dynamic_max_button()
        self.connect("notify::maximized", self._on_maximized_changed)

        # Build Compact Launcher View & Annotation Editor View inside client_box
        self._build_compact_view()
        self._build_editor_view()

        # Global drag-and-drop onto the entire window client area (works in both states!)
        drop_target = Gtk.DropTarget(actions=Gdk.DragAction.COPY)
        drop_target.set_gtypes([Gdk.FileList, Gio.File])
        drop_target.connect("drop", self._on_file_drop)
        self.client_box.add_controller(drop_target)

        # Keyboard shortcuts & cleanup hook (CAPTURE phase ensures Ctrl+Z/Y/C/S/N always trigger)
        key_ctrl = Gtk.EventControllerKey()
        key_ctrl.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        key_ctrl.connect("key-pressed", self._on_key_pressed)
        self.add_controller(key_ctrl)
        self.connect("close-request", self._on_close_request)

        # Apply initial state & localized text
        self._set_active_tool(self.active_tool)
        self._apply_window_mode(self.window_mode, resize=False)
        self._apply_i18n()
        self._sync_ui_state()

        if initial_path is not None:
            self.open_image_file(initial_path)

    # ------------------------------------------------------------------
    # Persistent User Options
    # ------------------------------------------------------------------

    def _load_user_options(self) -> None:
        try:
            if CONFIG_PATH.is_file():
                data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    self.opt_hide_instruction = bool(data.get("hide_instruction", False))
                    self.opt_auto_copy = bool(data.get("auto_copy", True))
                    self.opt_prompt_save = bool(data.get("prompt_save", True))
                    self.opt_show_border = bool(data.get("show_border", True))
                    bc = str(data.get("border_color", "red"))
                    if bc in BORDER_COLORS:
                        self.opt_border_color = bc
                    pk = str(data.get("pen_color_key", "red"))
                    if pk in PEN_COLORS or pk == "custom":
                        self.pen_color_key = pk
                    chex = str(data.get("pen_custom_hex", ""))
                    parsed_rgb = _hex_to_rgb(chex)
                    if parsed_rgb is not None:
                        self.pen_custom_rgb = parsed_rgb
                    pw = int(data.get("pen_width", 4))
                    if pw in PEN_WIDTHS:
                        self.pen_width = pw
                    pt = str(data.get("pen_tip", "round"))
                    if pt in PEN_TIPS:
                        self.pen_tip = pt
        except Exception:
            pass

    def _save_user_options(self) -> None:
        try:
            CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
            CONFIG_PATH.write_text(
                json.dumps(
                    {
                        "hide_instruction": self.opt_hide_instruction,
                        "auto_copy": self.opt_auto_copy,
                        "prompt_save": self.opt_prompt_save,
                        "show_border": self.opt_show_border,
                        "border_color": self.opt_border_color,
                        "pen_color_key": self.pen_color_key,
                        "pen_custom_hex": _rgb_to_hex(self.pen_custom_rgb),
                        "pen_width": self.pen_width,
                        "pen_tip": self.pen_tip,
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )
        except Exception:
            pass

    # ------------------------------------------------------------------
    # Dynamic Maximize Caption Button (Compact vs Editor Window Chrome)
    # ------------------------------------------------------------------

    def _install_dynamic_max_button(self) -> None:
        cap_wrap: Gtk.Box | None = getattr(self, "caption_wrap", None)
        if not isinstance(cap_wrap, Gtk.Box):
            cap_wrap = None
            container = getattr(self, "titlebar_overlay", None) or self.titlebar_handle.get_child()
            if container is not None:
                child = container.get_first_child()
                while child is not None:
                    if child.has_css_class("aero7-caption-wrap") and isinstance(child, Gtk.Box):
                        cap_wrap = child
                        break
                    child = child.get_next_sibling()
        if cap_wrap is None:
            return
        first_btn = cap_wrap.get_first_child()
        if first_btn is None:
            return
        btn_max = Gtk.Button()
        btn_max.add_css_class("aero7-cap-btn")
        btn_max.add_css_class("mid")
        img = Gtk.Image.new_from_icon_name("window-maximize-symbolic")
        btn_max.set_child(img)
        btn_max.connect(
            "clicked",
            lambda _b: self.unmaximize() if self.is_maximized() else self.maximize(),
        )
        cap_wrap.insert_child_after(btn_max, first_btn)
        self.btn_cap_max = btn_max
        self._cap_max_icon = img

    def _on_maximized_changed(self, *_args) -> None:
        if self._cap_max_icon is not None:
            icon = "window-restore-symbolic" if self.is_maximized() else "window-maximize-symbolic"
            self._cap_max_icon.set_from_icon_name(icon)

    # ------------------------------------------------------------------
    # UI Construction: Compact Capture Launcher State (~348x120)
    # ------------------------------------------------------------------

    def _build_compact_view(self) -> None:
        self.compact_view = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.compact_view.set_hexpand(True)
        self.compact_view.set_vexpand(True)

        # Win7 Ice-Blue Gloss Single-Row Compact Snipping Toolbar (New(N) ▾  Delay ▾  Cancel  Options(O))
        tb = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        tb.add_css_class("sn-toolbar")
        tb.add_css_class("sn-toolbar-compact")

        # Split Button via shared Win32SplitButton: [✂ New(N)] | [▾]
        self.split_compact_new = Win32SplitButton(
            label="",
            on_clicked=self.start_capture,
            menu_builder=self._populate_mode_menu,
            menu_min_width=192,
            extra_class="sn-split-group",
            button_style="flat",
        )
        self.btn_compact_new = self.split_compact_new.main_button
        self.btn_compact_new.add_css_class("sn-tb-btn")
        self.btn_compact_new.add_css_class("sn-split-main")
        self.btn_compact_new.set_focus_on_click(False)
        new_inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        new_inner.append(make_snip_toolbar_icon("new", 16, 16))
        self.lbl_compact_new = Gtk.Label()
        new_inner.append(self.lbl_compact_new)
        self.btn_compact_new.set_child(new_inner)

        self.btn_compact_new_arrow = self.split_compact_new.drop_button
        self.btn_compact_new_arrow.add_css_class("sn-tb-btn")
        self.btn_compact_new_arrow.add_css_class("sn-split-arrow")
        self.btn_compact_new_arrow.set_focus_on_click(False)
        self.btn_compact_new_arrow.set_child(make_snip_glyph("chevron", 7, 11))
        tb.append(self.split_compact_new)

        # Delay dropdown button: [⏱ Delay ▾]
        self.btn_compact_delay = Gtk.Button()
        self.btn_compact_delay.add_css_class("sn-tb-btn")
        self.btn_compact_delay.set_focus_on_click(False)
        delay_inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=3)
        delay_inner.append(make_snip_glyph("delay", 15, 15))
        self.lbl_compact_delay = Gtk.Label()
        delay_inner.append(self.lbl_compact_delay)
        delay_inner.append(make_snip_glyph("chevron", 7, 11))
        self.btn_compact_delay.set_child(delay_inner)
        self.btn_compact_delay.connect("clicked", self._show_delay_popover)
        tb.append(self.btn_compact_delay)

        # Cancel button: [✖ Cancel]
        self.btn_compact_cancel = Gtk.Button()
        self.btn_compact_cancel.add_css_class("sn-tb-btn")
        self.btn_compact_cancel.set_focus_on_click(False)
        cancel_inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        cancel_inner.append(make_snip_toolbar_icon("cancel", 15, 15))
        self.lbl_compact_cancel = Gtk.Label()
        cancel_inner.append(self.lbl_compact_cancel)
        self.btn_compact_cancel.set_child(cancel_inner)
        self.btn_compact_cancel.connect("clicked", lambda _b: self.cancel_capture())
        tb.append(self.btn_compact_cancel)

        # Options button: [⚙ Options(O)]
        self.btn_compact_options = Gtk.Button()
        self.btn_compact_options.add_css_class("sn-tb-btn")
        self.btn_compact_options.set_focus_on_click(False)
        opt_inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        opt_inner.append(make_snip_toolbar_icon("options", 15, 15))
        self.lbl_compact_options = Gtk.Label()
        opt_inner.append(self.lbl_compact_options)
        self.btn_compact_options.set_child(opt_inner)
        self.btn_compact_options.connect("clicked", lambda _b: self._show_options_dialog())
        tb.append(self.btn_compact_options)

        self.compact_view.append(tb)

        # Crisp pure-white balanced 2-line instruction strip + classic Win7 16px blue circular '?' orb
        strip = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        strip.add_css_class("sn-instruction-strip")
        strip.set_hexpand(True)
        strip.set_vexpand(True)
        strip.set_valign(Gtk.Align.FILL)
        self.compact_instruction_strip = strip

        self.lbl_instruction = Gtk.Label(xalign=0.0)
        self.lbl_instruction.add_css_class("sn-instruction-text")
        self.lbl_instruction.set_hexpand(True)
        self.lbl_instruction.set_valign(Gtk.Align.CENTER)
        self.lbl_instruction.set_wrap(True)
        self.lbl_instruction.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
        self.lbl_instruction.set_lines(2)
        self.lbl_instruction.set_max_width_chars(34)
        strip.append(self.lbl_instruction)

        self.btn_compact_help = Gtk.Button()
        self.btn_compact_help.add_css_class("sn-help-orb-btn")
        self.btn_compact_help.set_halign(Gtk.Align.END)
        self.btn_compact_help.set_valign(Gtk.Align.END)
        self.btn_compact_help.set_focus_on_click(False)
        self.btn_compact_help.set_child(make_snip_glyph("help", 16, 16))
        self.btn_compact_help.connect("clicked", lambda _b: self._show_about_dialog())
        strip.append(self.btn_compact_help)

        self.compact_view.append(strip)
        self.client_box.append(self.compact_view)

    # ------------------------------------------------------------------
    # UI Construction: Annotation Editor State (860x580, Maximize Enabled)
    # ------------------------------------------------------------------

    def _build_editor_view(self) -> None:
        self.editor_view = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.editor_view.set_hexpand(True)
        self.editor_view.set_vexpand(True)

        # 1. Authentic Win7 Menubar (.aero7-menubar + Win32MenuBarController)
        menubar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        menubar.add_css_class("aero7-menubar")
        menubar.add_css_class("sn-menubar")

        self.mb_file = Gtk.Button()
        self.mb_file.add_css_class("aero7-menu-btn")
        menubar.append(self.mb_file)

        self.mb_edit = Gtk.Button()
        self.mb_edit.add_css_class("aero7-menu-btn")
        menubar.append(self.mb_edit)

        self.mb_tools = Gtk.Button()
        self.mb_tools.add_css_class("aero7-menu-btn")
        menubar.append(self.mb_tools)

        self.mb_help = Gtk.Button()
        self.mb_help.add_css_class("aero7-menu-btn")
        menubar.append(self.mb_help)

        self.editor_menu_ctrl = Win32MenuBarController(menubar=menubar, window=self)
        self.editor_menu_ctrl.register(self.mb_file, self._build_file_menu)
        self.editor_menu_ctrl.register(self.mb_edit, self._build_edit_menu)
        self.editor_menu_ctrl.register(self.mb_tools, self._build_tools_menu)
        self.editor_menu_ctrl.register(self.mb_help, self._build_help_menu)

        self.editor_view.append(menubar)

        # 2. Authentic Win7 Ice-Blue Gloss Annotation Toolbar (compact 31px)
        etb = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=1)
        etb.add_css_class("sn-toolbar")
        etb.add_css_class("sn-toolbar-editor")

        # Split Button via shared Win32SplitButton: [✂ New] | [▾]
        self.split_ed_new = Win32SplitButton(
            label="",
            on_clicked=self.start_capture,
            menu_builder=self._populate_mode_menu,
            menu_min_width=192,
            extra_class="sn-split-group",
            button_style="flat",
        )
        self.btn_ed_new = self.split_ed_new.main_button
        self.btn_ed_new.add_css_class("sn-tb-btn")
        self.btn_ed_new.add_css_class("sn-split-main")
        ed_new_inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        ed_new_inner.append(make_snip_toolbar_icon("new_ed", 16, 16))
        self.lbl_ed_new = Gtk.Label()
        ed_new_inner.append(self.lbl_ed_new)
        self.btn_ed_new.set_child(ed_new_inner)

        self.btn_ed_new_arrow = self.split_ed_new.drop_button
        self.btn_ed_new_arrow.add_css_class("sn-tb-btn")
        self.btn_ed_new_arrow.add_css_class("sn-split-arrow")
        self.btn_ed_new_arrow.set_child(make_snip_glyph("chevron", 8, 12))
        etb.append(self.split_ed_new)

        # Save Snip
        self.btn_save = Gtk.Button()
        self.btn_save.add_css_class("sn-tb-btn")
        save_inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        save_inner.append(make_snip_toolbar_icon("save", 16, 16))
        self.lbl_save = Gtk.Label()
        save_inner.append(self.lbl_save)
        self.btn_save.set_child(save_inner)
        self.btn_save.connect("clicked", lambda _b: self.save_snip_dialog())
        etb.append(self.btn_save)

        # Copy
        self.btn_copy = Gtk.Button()
        self.btn_copy.add_css_class("sn-tb-btn")
        copy_inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        copy_inner.append(make_snip_toolbar_icon("copy", 16, 16))
        self.lbl_copy = Gtk.Label()
        copy_inner.append(self.lbl_copy)
        self.btn_copy.set_child(copy_inner)
        self.btn_copy.connect("clicked", lambda _b: self.copy_to_clipboard(show_toast=True))
        etb.append(self.btn_copy)

        # Send Snip (E-mail)
        self.btn_send_email = Gtk.Button()
        self.btn_send_email.add_css_class("sn-tb-btn")
        self.btn_send_email.set_focus_on_click(False)
        self.btn_send_email.set_child(make_snip_toolbar_icon("send_email", 16, 16))
        self.btn_send_email.connect("clicked", lambda _b: self.send_snip_email())
        etb.append(self.btn_send_email)

        # Print Snip (Ctrl+P)
        self.btn_print = Gtk.Button()
        self.btn_print.add_css_class("sn-tb-btn")
        self.btn_print.set_focus_on_click(False)
        self.btn_print.set_child(make_snip_glyph("print", 16, 16))
        self.btn_print.connect("clicked", lambda _b: self.print_snip())
        etb.append(self.btn_print)

        # Separator
        sep1 = Gtk.Box()
        sep1.add_css_class("sn-tb-sep")
        etb.append(sep1)

        # Pen Split Toggle: [✒ Pen] | [▾]
        pen_group = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        pen_group.add_css_class("sn-split-group")

        self.btn_tool_pen = Gtk.ToggleButton()
        self.btn_tool_pen.add_css_class("sn-tb-btn")
        self.btn_tool_pen.add_css_class("sn-split-main")
        pen_inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        self.pen_glyph = make_snip_toolbar_icon(
            "pen",
            16,
            16,
            color_cb=self._current_pen_rgb,
        )
        pen_inner.append(self.pen_glyph)
        self.lbl_pen = Gtk.Label()
        pen_inner.append(self.lbl_pen)
        self.btn_tool_pen.set_child(pen_inner)
        self.btn_tool_pen.connect("toggled", self._on_tool_toggled, "pen")
        pen_group.append(self.btn_tool_pen)

        self.btn_pen_arrow = Gtk.Button()
        self.btn_pen_arrow.add_css_class("sn-tb-btn")
        self.btn_pen_arrow.add_css_class("sn-split-arrow")
        self.btn_pen_arrow.set_child(make_snip_glyph("chevron", 8, 12))
        self.btn_pen_arrow.connect("clicked", self._show_pen_popover)
        pen_group.append(self.btn_pen_arrow)
        etb.append(pen_group)

        # Rectangle Annotation Toggle
        self.btn_tool_rect = Gtk.ToggleButton()
        self.btn_tool_rect.add_css_class("sn-tb-btn")
        rect_inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        self.rect_glyph = make_snip_glyph("rect", 16, 16, color_cb=self._current_pen_rgb)
        rect_inner.append(self.rect_glyph)
        self.lbl_rect = Gtk.Label()
        rect_inner.append(self.lbl_rect)
        self.btn_tool_rect.set_child(rect_inner)
        self.btn_tool_rect.connect("toggled", self._on_tool_toggled, "rect")
        etb.append(self.btn_tool_rect)

        # Arrow Annotation Toggle
        self.btn_tool_arrow = Gtk.ToggleButton()
        self.btn_tool_arrow.add_css_class("sn-tb-btn")
        arrow_inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        self.arrow_glyph = make_snip_glyph("arrow", 16, 16, color_cb=self._current_pen_rgb)
        arrow_inner.append(self.arrow_glyph)
        self.lbl_arrow = Gtk.Label()
        arrow_inner.append(self.lbl_arrow)
        self.btn_tool_arrow.set_child(arrow_inner)
        self.btn_tool_arrow.connect("toggled", self._on_tool_toggled, "arrow")
        etb.append(self.btn_tool_arrow)

        # Highlighter Toggle
        self.btn_tool_hl = Gtk.ToggleButton()
        self.btn_tool_hl.add_css_class("sn-tb-btn")
        hl_inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        hl_inner.append(make_snip_toolbar_icon("highlighter", 16, 16))
        self.lbl_hl = Gtk.Label()
        hl_inner.append(self.lbl_hl)
        self.btn_tool_hl.set_child(hl_inner)
        self.btn_tool_hl.connect("toggled", self._on_tool_toggled, "highlighter")
        etb.append(self.btn_tool_hl)

        # Eraser Toggle
        self.btn_tool_eraser = Gtk.ToggleButton()
        self.btn_tool_eraser.add_css_class("sn-tb-btn")
        er_inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        er_inner.append(make_snip_toolbar_icon("eraser", 16, 16))
        self.lbl_eraser = Gtk.Label()
        er_inner.append(self.lbl_eraser)
        self.btn_tool_eraser.set_child(er_inner)
        self.btn_tool_eraser.connect("toggled", self._on_tool_toggled, "eraser")
        etb.append(self.btn_tool_eraser)

        # Stroke Color Picker Button (Quick Red/Blue/Black + Extended Palette + Custom Color)
        self.btn_color_picker = Gtk.Button()
        self.btn_color_picker.add_css_class("sn-tb-btn")
        self.btn_color_picker.add_css_class("sn-color-picker-btn")
        col_inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        self.color_swatch_glyph = make_snip_glyph("swatch", 14, 14, color_cb=self._current_pen_rgb)
        col_inner.append(self.color_swatch_glyph)
        col_inner.append(make_snip_glyph("chevron", 8, 12))
        self.btn_color_picker.set_child(col_inner)
        self.btn_color_picker.connect("clicked", self._show_pen_popover)
        etb.append(self.btn_color_picker)

        sep2 = Gtk.Box()
        sep2.add_css_class("sn-tb-sep")
        etb.append(sep2)

        # Undo
        self.btn_undo = Gtk.Button()
        self.btn_undo.add_css_class("sn-tb-btn")
        undo_inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        undo_inner.append(make_snip_glyph("undo", 16, 16))
        self.lbl_undo = Gtk.Label()
        undo_inner.append(self.lbl_undo)
        self.btn_undo.set_child(undo_inner)
        self.btn_undo.connect("clicked", lambda _b: self.undo())
        etb.append(self.btn_undo)

        # Redo
        self.btn_redo = Gtk.Button()
        self.btn_redo.add_css_class("sn-tb-btn")
        redo_inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        redo_inner.append(make_snip_glyph("redo", 16, 16))
        self.lbl_redo = Gtk.Label()
        redo_inner.append(self.lbl_redo)
        self.btn_redo.set_child(redo_inner)
        self.btn_redo.connect("clicked", lambda _b: self.redo())
        etb.append(self.btn_redo)

        self.editor_view.append(etb)

        # 3. Center Crisp #eef3fa Canvas Stage (ScrolledWindow + DrawingArea + Overlays)
        self.stage_overlay = Gtk.Overlay()
        self.stage_overlay.add_css_class("sn-editor-stage")
        self.stage_overlay.set_hexpand(True)
        self.stage_overlay.set_vexpand(True)

        self.canvas_scroll = Gtk.ScrolledWindow()
        self.canvas_scroll.add_css_class("sn-canvas-scroll")
        self.canvas_scroll.set_hexpand(True)
        self.canvas_scroll.set_vexpand(True)
        self.canvas_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)

        self.canvas = Gtk.DrawingArea()
        self.canvas.set_hexpand(True)
        self.canvas.set_vexpand(True)
        self.canvas.set_focusable(True)
        self.canvas.set_draw_func(self._draw_editor_canvas)

        # Real-time ink / highlighter / stroke-eraser drag controller
        canvas_drag = Gtk.GestureDrag()
        canvas_drag.set_button(1)
        canvas_drag.connect("drag-begin", self._on_canvas_drag_begin)
        canvas_drag.connect("drag-update", self._on_canvas_drag_update)
        canvas_drag.connect("drag-end", self._on_canvas_drag_end)
        self.canvas.add_controller(canvas_drag)

        self.canvas_scroll.set_child(self.canvas)
        self.stage_overlay.set_child(self.canvas_scroll)

        # Clean placeholder card shown only if launched directly into --mode=editor without image
        self.empty_editor_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.empty_editor_card.add_css_class("sn-empty-editor-card")
        self.empty_editor_card.set_halign(Gtk.Align.CENTER)
        self.empty_editor_card.set_valign(Gtk.Align.CENTER)

        empty_ico = make_color_icon("accessories-screenshot", 48, "aero7-app-icon")
        empty_ico.set_halign(Gtk.Align.CENTER)
        self.empty_editor_card.append(empty_ico)

        self.lbl_empty_title = Gtk.Label()
        self.lbl_empty_title.add_css_class("sn-empty-title")
        self.empty_editor_card.append(self.lbl_empty_title)

        self.lbl_empty_sub = Gtk.Label()
        self.lbl_empty_sub.add_css_class("sn-empty-sub")
        self.lbl_empty_sub.set_wrap(True)
        self.lbl_empty_sub.set_justify(Gtk.Justification.CENTER)
        self.empty_editor_card.append(self.lbl_empty_sub)

        empty_btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        empty_btns.set_halign(Gtk.Align.CENTER)
        empty_btns.set_margin_top(4)

        self.btn_empty_capture = Gtk.Button()
        self.btn_empty_capture.add_css_class("aero7-win7-btn")
        self.btn_empty_capture.add_css_class("primary")
        self.btn_empty_capture.connect("clicked", lambda _b: self.start_capture())
        empty_btns.append(self.btn_empty_capture)

        self.btn_empty_open = Gtk.Button()
        self.btn_empty_open.add_css_class("aero7-win7-btn")
        self.btn_empty_open.connect("clicked", lambda _b: self._open_image_dialog())
        empty_btns.append(self.btn_empty_open)

        self.empty_editor_card.append(empty_btns)
        self.stage_overlay.add_overlay(self.empty_editor_card)

        # Floating Win7 Toast Notification
        self.toast_lbl = Gtk.Label()
        self.toast_lbl.add_css_class("sn-toast")
        self.toast_lbl.set_halign(Gtk.Align.CENTER)
        self.toast_lbl.set_valign(Gtk.Align.START)
        self.toast_lbl.set_visible(False)
        self.stage_overlay.add_overlay(self.toast_lbl)

        self.editor_view.append(self.stage_overlay)

        # 4. Slim Classic Win7 Status Bar (.aero7-statusbar + compact sn-statusbar)
        sb = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        sb.add_css_class("aero7-statusbar")
        sb.add_css_class("sn-statusbar")

        self.sb_dims = Gtk.Label(xalign=0.0)
        self.sb_dims.set_hexpand(True)
        sb.append(self.sb_dims)

        self.sb_tool = Gtk.Label(xalign=0.0)
        self.sb_tool.add_css_class("aero7-status-cell")
        sb.append(self.sb_tool)

        self.sb_strokes = Gtk.Label(xalign=1.0)
        self.sb_strokes.add_css_class("aero7-status-cell")
        sb.append(self.sb_strokes)

        self.editor_view.append(sb)
        self.client_box.append(self.editor_view)

    # ------------------------------------------------------------------
    # Smooth Two-State Window Switching (Compact 348x120 <-> Editor 860x580, Win7 125%)
    # ------------------------------------------------------------------

    def _compute_editor_window_size(self) -> tuple[int, int]:
        if self._base_surface is None or self._img_w <= 0 or self._img_h <= 0:
            return (EDITOR_DEFAULT_W, EDITOR_DEFAULT_H)

        max_w = 960
        max_h = 620
        try:
            display = Gdk.Display.get_default()
            if display is not None:
                monitors = display.get_monitors()
                if monitors.get_n_items() > 0:
                    mon = monitors.get_item(0)
                    if mon is not None:
                        geom = mon.get_geometry()
                        max_w = max(580, min(1040, int(geom.width * 0.82)))
                        max_h = max(380, min(700, int(geom.height * 0.82)))
        except Exception:
            pass

        pad_w = 70
        pad_h = 136
        w = max(540, min(max_w, self._img_w + pad_w))
        h = max(380, min(max_h, self._img_h + pad_h))
        return (snap_logical_dimension(w), snap_logical_dimension(h))

    def _apply_window_mode(self, mode: str, resize: bool = True) -> None:
        self.window_mode = mode
        is_editor = mode == "editor"

        if not is_editor and self.is_maximized():
            self.unmaximize()

        self.compact_view.set_visible(not is_editor)
        self.editor_view.set_visible(is_editor)

        if self.btn_cap_max is not None:
            self.btn_cap_max.set_visible(is_editor)

        mask_fn = getattr(self, "set_dwm_caption_button_mask", None)
        if callable(mask_fn):
            try:
                mask_fn(show_min=True, show_max=is_editor, show_close=True)
            except Exception:
                pass

        if is_editor:
            self.compact_view.set_size_request(-1, -1)
            self.set_resizable(True)
            if resize and not self.is_maximized():
                tw, th = self._compute_editor_window_size()
                self.set_default_size(tw, th)
        else:
            self.set_resizable(False)
            self._apply_instruction_visibility(resize=resize)

        self._update_canvas_cursor()
        self._sync_ui_state()

    def _apply_instruction_visibility(self, resize: bool = True) -> None:
        hide = bool(self.opt_hide_instruction)
        self.compact_instruction_strip.set_visible(not hide)
        if self.window_mode == "compact":
            target_h = COMPACT_COLLAPSED_H if hide else COMPACT_H
            if hide:
                self.compact_view.set_size_request(COMPACT_W - 20, -1)
            else:
                self.compact_view.set_size_request(COMPACT_W - 20, COMPACT_H - 46)
            if resize:
                self.set_default_size(COMPACT_W, target_h)

    # ------------------------------------------------------------------
    # Win32MenuPopover Dropdowns & Classic Win7 Menus
    # ------------------------------------------------------------------

    def _close_popover(self) -> None:
        if self._active_popover is not None:
            try:
                if hasattr(self._active_popover, "close_submenus"):
                    self._active_popover.close_submenus()  # type: ignore[union-attr]
                self._active_popover.popdown()
                self._active_popover.unparent()
            except Exception:
                pass
            self._active_popover = None

    def _make_win32_menu(
        self,
        anchor: Gtk.Widget,
        *,
        min_width: int = 186,
        extra_class: str = "",
    ) -> Win32MenuPopover:
        self._close_popover()
        pop = Win32MenuPopover(anchor, min_width=min_width, extra_class=extra_class)
        self._active_popover = pop
        return pop

    def _add_win32_swatch_item(
        self,
        pop: Win32MenuPopover,
        label: str,
        rgb: tuple[float, float, float],
        callback: Callable[[], Any],
        *,
        checked: bool = False,
        radio: bool = False,
        shortcut: str = "",
    ) -> Gtk.Button:
        btn = Gtk.Button()
        btn.add_css_class("aero7-menu-row")
        btn.add_css_class("aero7-win32-menu-row")
        if checked:
            btn.add_css_class("active-mode")
        btn.set_focus_on_click(False)

        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        gutter = pop._build_gutter(checked=checked, radio=radio)
        if not checked:
            swatch = make_snip_glyph("swatch", 12, 12, color_cb=lambda c=rgb: c)
            swatch.set_hexpand(True)
            swatch.set_halign(Gtk.Align.CENTER)
            swatch.set_valign(Gtk.Align.CENTER)
            gutter.append(swatch)
        row.append(gutter)

        if checked:
            sw = make_snip_glyph("swatch", 12, 12, color_cb=lambda c=rgb: c)
            sw.set_margin_start(8)
            sw.set_valign(Gtk.Align.CENTER)
            row.append(sw)

        lbl = Gtk.Label(label=label, xalign=0.0)
        lbl.add_css_class("aero7-menu-label")
        if checked:
            lbl.set_margin_start(5)
        lbl.set_hexpand(True)
        row.append(lbl)

        if shortcut:
            sl = Gtk.Label(label=shortcut, xalign=1.0)
            sl.add_css_class("aero7-menu-shortcut")
            row.append(sl)

        btn.set_child(row)

        mot = Gtk.EventControllerMotion()
        mot.connect("enter", lambda *_a: pop.close_submenus())
        btn.add_controller(mot)

        def _on_clicked(_b: Gtk.Button, cb: Callable[[], Any] = callback) -> None:
            pop._dismiss_hierarchy()
            cb()

        btn.connect("clicked", _on_clicked)
        pop.menu_box.append(btn)
        return btn

    def _populate_mode_menu(self, pop: Win32MenuPopover) -> None:
        t = self.i18n.t
        for m in CAPTURE_MODES:
            pop.add_item(
                t(f"mode.{m}"),
                lambda mode=m: self._select_capture_mode(mode),
                checked=(self.capture_mode == m),
                radio=True,
                bold=(self.capture_mode == m),
            )
        if self.window_mode == "editor":
            pop.add_separator()

            def _build_delay_sub(sub: Win32MenuPopover) -> None:
                for sec in DELAY_OPTIONS:
                    sub.add_item(
                        self._format_delay_label(sec),
                        lambda s=sec: self._select_delay(s),
                        checked=(self.delay_seconds == sec),
                        radio=True,
                        bold=(self.delay_seconds == sec),
                    )

            pop.add_submenu(t("tb.delay"), _build_delay_sub)

    def _show_mode_popover(self, anchor: Gtk.Widget) -> None:
        pop = self._make_win32_menu(anchor, min_width=192)
        self._populate_mode_menu(pop)
        pop.popup()

    def _show_delay_popover(self, anchor: Gtk.Widget) -> None:
        pop = self._make_win32_menu(anchor, min_width=164)
        for sec in DELAY_OPTIONS:
            pop.add_item(
                self._format_delay_label(sec),
                lambda s=sec: self._select_delay(s),
                checked=(self.delay_seconds == sec),
                radio=True,
                bold=(self.delay_seconds == sec),
            )
        pop.popup()

    def _show_pen_popover(self, anchor: Gtk.Widget) -> None:
        t = self.i18n.t
        pop = self._make_win32_menu(anchor, min_width=218)

        hdr1 = Gtk.Label(label=t("pen.hdr_color"), xalign=0.0)
        hdr1.add_css_class("sn-pop-header")
        pop.menu_box.append(hdr1)

        cur_hex = _rgb_to_hex(self._current_pen_rgb())
        for key, label_key in (
            ("red", "menu.pen_red"),
            ("blue", "menu.pen_blue"),
            ("black", "menu.pen_black"),
        ):
            self._add_win32_swatch_item(
                pop,
                t(label_key),
                PEN_COLORS[key],
                lambda k=key: self._select_pen_color(k),
                checked=(self.pen_color_key == key),
                radio=True,
            )

        pop.add_separator()

        hdr_pal = Gtk.Label(label=t("pen.hdr_palette"), xalign=0.0)
        hdr_pal.add_css_class("sn-pop-header")
        pop.menu_box.append(hdr_pal)

        pal_grid = Gtk.Grid(column_spacing=4, row_spacing=4)
        pal_grid.add_css_class("sn-palette-grid")
        for idx, (hex_code, rgb) in enumerate(EXTENDED_PALETTE):
            tile = Gtk.Button()
            tile.add_css_class("sn-palette-tile")
            tile.set_focus_on_click(False)
            if hex_code.upper() == cur_hex.upper():
                tile.add_css_class("selected")
            tile.set_tooltip_text(hex_code)
            tile.set_child(make_snip_glyph("swatch", 14, 14, color_cb=lambda c=rgb: c))
            tile.connect(
                "clicked",
                lambda _b, c=rgb, p=pop: (p._dismiss_hierarchy(), self._select_custom_rgb(c)),
            )
            pal_grid.attach(tile, idx % 6, idx // 6, 1, 1)
        pop.menu_box.append(pal_grid)

        self._add_win32_swatch_item(
            pop,
            t("menu.custom_color"),
            self._current_pen_rgb(),
            self._open_custom_color_dialog,
            checked=(self.pen_color_key == "custom"),
            radio=True,
        )

        pop.add_separator()

        hdr2 = Gtk.Label(label=t("pen.hdr_width"), xalign=0.0)
        hdr2.add_css_class("sn-pop-header")
        pop.menu_box.append(hdr2)

        for w in PEN_WIDTHS:
            pop.add_item(
                t(f"pen.w{w}"),
                lambda width=w: self._select_pen_width(width),
                checked=(self.pen_width == w),
                radio=True,
                bold=(self.pen_width == w),
            )

        pop.add_separator()

        hdr3 = Gtk.Label(label=t("pen.hdr_tip"), xalign=0.0)
        hdr3.add_css_class("sn-pop-header")
        pop.menu_box.append(hdr3)

        for tip in PEN_TIPS:
            pop.add_item(
                t(f"pen.tip_{tip}"),
                lambda tp=tip: self._select_pen_tip(tp),
                checked=(self.pen_tip == tip),
                radio=True,
                bold=(self.pen_tip == tip),
            )

        pop.popup()

    def _build_file_menu(self, anchor: Gtk.Widget) -> Win32MenuPopover:
        t = self.i18n.t
        has_img = self._base_surface is not None
        self._close_popover()
        pop = Win32MenuPopover(anchor, min_width=220)
        pop.set_position(Gtk.PositionType.BOTTOM)
        pop.add_item(
            t("menu.new_snip"),
            self.start_capture,
            icon_name="accessories-screenshot",
            shortcut="Ctrl+N",
        )
        pop.add_item(
            t("menu.open_image"),
            self._open_image_dialog,
            icon_name="document-open",
            shortcut="Ctrl+O",
        )
        pop.add_item(
            t("menu.save_as"),
            self.save_snip_dialog,
            icon_name="document-save-as",
            shortcut="Ctrl+S",
            sensitive=has_img,
        )
        pop.add_item(
            t("menu.send_email"),
            self.send_snip_email,
            icon_name="mail-send",
            sensitive=has_img,
        )
        pop.add_item(
            t("menu.print"),
            self.print_snip,
            icon_name="document-print",
            shortcut="Ctrl+P",
            sensitive=has_img,
        )
        pop.add_separator()
        pop.add_item(
            t("menu.exit"),
            self.close,
            icon_name="application-exit",
            shortcut="Ctrl+Q",
        )
        return pop

    def _show_file_menu(self, _anchor: Gtk.Widget | None = None) -> None:
        self.editor_menu_ctrl.open_index(0, focus_first=False)

    def _build_edit_menu(self, anchor: Gtk.Widget) -> Win32MenuPopover:
        t = self.i18n.t
        has_img = self._base_surface is not None
        self._close_popover()
        pop = Win32MenuPopover(anchor, min_width=196)
        pop.set_position(Gtk.PositionType.BOTTOM)
        pop.add_item(
            t("menu.copy"),
            lambda: self.copy_to_clipboard(show_toast=True),
            icon_name="edit-copy",
            shortcut="Ctrl+C",
            sensitive=has_img,
        )
        pop.add_separator()
        pop.add_item(
            t("menu.undo"),
            self.undo,
            icon_name="edit-undo",
            shortcut="Ctrl+Z",
            sensitive=bool(self._undo_stack),
        )
        pop.add_item(
            t("menu.redo"),
            self.redo,
            icon_name="edit-redo",
            shortcut="Ctrl+Y",
            sensitive=bool(self._redo_stack),
        )
        pop.add_item(
            t("menu.clear_ink"),
            self.clear_annotations,
            icon_name="edit-clear",
            sensitive=bool(self.strokes),
        )
        return pop

    def _show_edit_menu(self, _anchor: Gtk.Widget | None = None) -> None:
        self.editor_menu_ctrl.open_index(1, focus_first=False)

    def _build_tools_menu(self, anchor: Gtk.Widget) -> Win32MenuPopover:
        t = self.i18n.t
        self._close_popover()
        pop = Win32MenuPopover(anchor, min_width=204)
        pop.set_position(Gtk.PositionType.BOTTOM)
        for key, lkey in (("red", "menu.pen_red"), ("blue", "menu.pen_blue"), ("black", "menu.pen_black")):
            self._add_win32_swatch_item(
                pop,
                t(lkey),
                PEN_COLORS[key],
                lambda k=key: self._select_pen_color(k, force_pen=True),
                checked=(self.active_tool == "pen" and self.pen_color_key == key),
                radio=True,
            )
        self._add_win32_swatch_item(
            pop,
            t("menu.custom_color"),
            self._current_pen_rgb(),
            self._open_custom_color_dialog,
            checked=(self.active_tool == "pen" and self.pen_color_key == "custom"),
            radio=True,
        )
        pop.add_separator()
        pop.add_item(
            t("menu.rect"),
            lambda: self._set_active_tool("rect"),
            checked=(self.active_tool == "rect"),
            radio=True,
            shortcut="4",
        )
        pop.add_item(
            t("menu.arrow"),
            lambda: self._set_active_tool("arrow"),
            checked=(self.active_tool == "arrow"),
            radio=True,
            shortcut="5",
        )
        pop.add_item(
            t("menu.highlighter"),
            lambda: self._set_active_tool("highlighter"),
            checked=(self.active_tool == "highlighter"),
            radio=True,
            shortcut="2",
        )
        pop.add_item(
            t("menu.eraser"),
            lambda: self._set_active_tool("eraser"),
            checked=(self.active_tool == "eraser"),
            radio=True,
            shortcut="3",
        )
        pop.add_separator()
        pop.add_item(
            t("menu.options"),
            self._show_options_dialog,
            icon_name="preferences-system",
        )
        return pop

    def _show_tools_menu(self, _anchor: Gtk.Widget | None = None) -> None:
        self.editor_menu_ctrl.open_index(2, focus_first=False)

    def _build_help_menu(self, anchor: Gtk.Widget) -> Win32MenuPopover:
        t = self.i18n.t
        self._close_popover()
        pop = Win32MenuPopover(anchor, min_width=196)
        pop.set_position(Gtk.PositionType.BOTTOM)
        pop.add_item(
            t("menu.about"),
            self._show_about_dialog,
            icon_name="help-about",
            shortcut="F1",
        )
        return pop

    def _show_help_menu(self, _anchor: Gtk.Widget | None = None) -> None:
        self.editor_menu_ctrl.open_index(3, focus_first=False)

    # ------------------------------------------------------------------
    # Mode, Delay & Annotation Tool Selection
    # ------------------------------------------------------------------

    def _select_capture_mode(self, mode: str) -> None:
        if mode in CAPTURE_MODES:
            self.capture_mode = mode
            self._set_compact_status("instr.idle")
            self._update_compact_labels()

    def _select_delay(self, sec: int) -> None:
        if sec in DELAY_OPTIONS:
            self.delay_seconds = sec
            self._update_compact_labels()

    def _on_tool_toggled(self, btn: Gtk.ToggleButton, tool: str) -> None:
        if self._syncing_tools:
            return
        if not btn.get_active():
            self._syncing_tools = True
            btn.set_active(True)
            self._syncing_tools = False
            return
        self._set_active_tool(tool)

    def _current_pen_rgb(self) -> tuple[float, float, float]:
        if self.pen_color_key in PEN_COLORS:
            return PEN_COLORS[self.pen_color_key]
        return self.pen_custom_rgb

    def _current_pen_color_label(self) -> str:
        if self.pen_color_key in PEN_COLORS:
            return self.i18n.t(f"color.{self.pen_color_key}")
        return _rgb_to_hex(self.pen_custom_rgb)

    def _refresh_stroke_color_glyphs(self) -> None:
        for glyph in (self.pen_glyph, self.rect_glyph, self.arrow_glyph, self.color_swatch_glyph):
            glyph.queue_draw()

    def _set_active_tool(self, tool: str) -> None:
        self.active_tool = tool
        self._syncing_tools = True
        self.btn_tool_pen.set_active(tool == "pen")
        self.btn_tool_rect.set_active(tool == "rect")
        self.btn_tool_arrow.set_active(tool == "arrow")
        self.btn_tool_hl.set_active(tool == "highlighter")
        self.btn_tool_eraser.set_active(tool == "eraser")
        self._syncing_tools = False
        self._update_canvas_cursor()
        self._update_editor_status()

    def _select_pen_color(self, color_key: str, force_pen: bool = False) -> None:
        if color_key in PEN_COLORS:
            self.pen_color_key = color_key
            self.pen_custom_rgb = PEN_COLORS[color_key]
            if force_pen or self.active_tool not in ("pen", "rect", "arrow"):
                self._set_active_tool("pen")
            self._refresh_stroke_color_glyphs()
            self._save_user_options()
            self._update_editor_status()

    def _select_custom_rgb(self, rgb: tuple[float, float, float]) -> None:
        matched_key: str | None = None
        target_hex = _rgb_to_hex(rgb)
        for key, preset_rgb in PEN_COLORS.items():
            if _rgb_to_hex(preset_rgb) == target_hex:
                matched_key = key
                break
        if matched_key is not None:
            self.pen_color_key = matched_key
            self.pen_custom_rgb = PEN_COLORS[matched_key]
        else:
            self.pen_color_key = "custom"
            self.pen_custom_rgb = (
                max(0.0, min(1.0, float(rgb[0]))),
                max(0.0, min(1.0, float(rgb[1]))),
                max(0.0, min(1.0, float(rgb[2]))),
            )
        if self.active_tool not in ("pen", "rect", "arrow"):
            self._set_active_tool("pen")
        self._refresh_stroke_color_glyphs()
        self._save_user_options()
        self._update_editor_status()

    def _open_custom_color_dialog(self) -> None:
        """Open native GTK4 ColorDialog (with Aero7 hex picker fallback)."""
        if hasattr(Gtk, "ColorDialog"):
            try:
                dlg = Gtk.ColorDialog()
                dlg.set_title(self.i18n.t("dlg.color_title"))
                dlg.set_with_alpha(False)
                cur = self._current_pen_rgb()
                rgba = Gdk.RGBA()
                rgba.red, rgba.green, rgba.blue, rgba.alpha = cur[0], cur[1], cur[2], 1.0

                def _on_chosen(source: Gtk.ColorDialog, res: Gio.AsyncResult) -> None:
                    try:
                        picked = source.choose_rgba_finish(res)
                    except GLib.Error:
                        return
                    if picked is not None:
                        self._select_custom_rgb((picked.red, picked.green, picked.blue))

                dlg.choose_rgba(self, rgba, None, _on_chosen)
                return
            except Exception:
                pass
        self._show_hex_color_dialog()

    def _show_hex_color_dialog(self) -> None:
        t = self.i18n.t
        dlg = Aero7DialogWindow(
            self,
            title=t("dlg.color_title"),
            icon_name="preferences-color",
            width=360,
            modal=True,
            resizable=False,
            white_client=True,
        )
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        body.add_css_class("aero7-dialog-body")
        body.set_vexpand(True)

        lbl = Gtk.Label(label=t("dlg.color_hex"), xalign=0.0)
        lbl.add_css_class("aero7-dialog-message")
        body.append(lbl)

        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        preview_rgb = [self._current_pen_rgb()]
        preview = make_snip_glyph("swatch", 22, 22, color_cb=lambda: preview_rgb[0])
        row.append(preview)

        entry = Gtk.Entry()
        entry.add_css_class("aero7-dialog-entry")
        entry.set_hexpand(True)
        entry.set_text(_rgb_to_hex(preview_rgb[0]))
        row.append(entry)
        body.append(row)

        err_lbl = Gtk.Label(label="", xalign=0.0)
        err_lbl.add_css_class("sn-instruction-text")
        err_lbl.add_css_class("warn")
        err_lbl.set_visible(False)
        body.append(err_lbl)
        dlg.client_box.append(body)

        def _on_changed(_e: Gtk.Entry) -> None:
            parsed = _hex_to_rgb(entry.get_text())
            if parsed is not None:
                preview_rgb[0] = parsed
                preview.queue_draw()
                err_lbl.set_visible(False)

        def _apply(*_a: Any) -> None:
            parsed = _hex_to_rgb(entry.get_text())
            if parsed is None:
                err_lbl.set_text(t("dlg.color_invalid"))
                err_lbl.set_visible(True)
                entry.grab_focus()
                return
            dlg.close()
            self._select_custom_rgb(parsed)

        entry.connect("changed", _on_changed)
        entry.connect("activate", _apply)
        dlg.add_footer_buttons([(t("opt.ok"), _apply, True), (t("opt.cancel"), dlg.close, False)])
        dlg.present()
        entry.grab_focus()

    def _select_pen_width(self, width: int) -> None:
        if width in PEN_WIDTHS:
            self.pen_width = width
            if self.active_tool not in ("pen", "rect", "arrow"):
                self._set_active_tool("pen")
            self._save_user_options()
            self._update_editor_status()

    def _select_pen_tip(self, tip: str) -> None:
        if tip in PEN_TIPS:
            self.pen_tip = tip
            if self.active_tool != "pen":
                self._set_active_tool("pen")
            self._save_user_options()
            self._update_editor_status()

    def _update_canvas_cursor(self) -> None:
        try:
            if self._base_surface is None:
                self.canvas.set_cursor_from_name("default")
            elif self.active_tool == "eraser":
                self.canvas.set_cursor_from_name("cell")
            else:
                self.canvas.set_cursor_from_name("crosshair")
        except Exception:
            pass

    # ------------------------------------------------------------------
    # Real Wayland Screen Capture Engine (org.freedesktop.portal.Screenshot)
    # ------------------------------------------------------------------

    def start_capture(self) -> None:
        if self._capture_in_progress:
            return
        if self._confirm_discard_unsaved_snip(self._start_capture_direct):
            return
        self._start_capture_direct()

    def _start_capture_direct(self) -> None:
        if self._capture_in_progress:
            return
        self._cancel_countdown_only()
        if self.delay_seconds > 0:
            self._countdown_remaining = self.delay_seconds
            self._update_countdown_feedback()
            self._sync_ui_state()
            self._countdown_timer = GLib.timeout_add(1000, self._on_countdown_tick)
        else:
            self._begin_portal_capture()

    def _on_countdown_tick(self) -> bool:
        self._countdown_remaining -= 1
        if self._countdown_remaining <= 0:
            self._countdown_timer = 0
            self._begin_portal_capture()
            return False
        self._update_countdown_feedback()
        return True

    def _update_countdown_feedback(self) -> None:
        sec = self._countdown_remaining
        if self.window_mode == "compact":
            if sec == 1:
                self._set_compact_status("instr.countdown_1", style="countdown")
            else:
                self._set_compact_status("instr.countdown", {"sec": sec}, style="countdown")
        else:
            self._show_toast(self.i18n.t("toast.countdown_esc", sec=sec), duration_ms=1100)

    def _cancel_countdown_only(self) -> None:
        if self._countdown_timer:
            try:
                GLib.source_remove(self._countdown_timer)
            except Exception:
                pass
            self._countdown_timer = 0
        self._countdown_remaining = 0

    def cancel_capture(self) -> None:
        was_active = (
            self._countdown_timer != 0
            or self._capture_delay_timer != 0
            or self._capture_in_progress
            or self._crop_overlay is not None
        )
        # Advance sequence immediately so any queued idle/async callbacks from the aborted capture become no-ops
        self._capture_seq += 1
        self._cancel_countdown_only()

        if self._capture_delay_timer:
            try:
                GLib.source_remove(self._capture_delay_timer)
            except Exception:
                pass
            self._capture_delay_timer = 0

        if self._crop_overlay is not None:
            ov = self._crop_overlay
            self._crop_overlay = None
            ov.dismiss_silently()

        self._abort_portal_request()
        self._capture_in_progress = False
        self.set_visible(True)
        self.present()

        if was_active:
            self._set_compact_status("instr.cancelled")
            if self.window_mode == "editor":
                self._show_toast(self.i18n.t("instr.cancelled"))
        self._sync_ui_state()

    def _abort_portal_request(self) -> None:
        conn = self._portal_conn
        req_path = self._portal_req_path
        self._cleanup_portal_state()
        if conn is not None and req_path:
            try:
                conn.call(
                    "org.freedesktop.portal.Desktop",
                    req_path,
                    "org.freedesktop.portal.Request",
                    "Close",
                    None,
                    None,
                    Gio.DBusCallFlags.NONE,
                    2000,
                    None,
                    None,
                )
            except Exception:
                pass

    def _begin_portal_capture(self) -> None:
        self._capture_seq += 1
        capture_seq = self._capture_seq
        self._capture_in_progress = True
        self._set_compact_status("instr.capturing", style="countdown")
        self._sync_ui_state()

        # Record the monitor our window is currently on before hiding for capture
        self._capture_monitor = None
        try:
            display = self.get_display()
            native_surf = self.get_surface()
            if display is not None and native_surf is not None:
                self._capture_monitor = display.get_monitor_at_surface(native_surf)
        except Exception:
            self._capture_monitor = None

        # Dismiss any active popover before hiding
        if self._active_popover is not None:
            try:
                self._active_popover.popdown()
            except Exception:
                pass

        # Hide Snipping window briefly so Mutter commits a clean desktop frame without us
        self.set_visible(False)

        def _fire_dbus() -> bool:
            self._capture_delay_timer = 0
            if capture_seq != self._capture_seq or not self._capture_in_progress:
                return False
            dwm_active = is_aero7_dwm_session()
            strategy = resolve_capture_strategy(self.capture_mode, dwm_active=dwm_active)
            if strategy["backend"] == "aero7_dwm_ipc":
                self._invoke_dwm_ipc_capture(capture_seq, strategy)
            else:
                self._invoke_screenshot_portal(
                    capture_seq,
                    interactive_override=bool(strategy["portal_interactive"]),
                    force_win7_overlay=bool(strategy["use_win7_overlay"]),
                )
            return False

        self._capture_delay_timer = GLib.timeout_add(220, _fire_dbus)

    def _invoke_dwm_ipc_capture(self, capture_seq: int, strategy: dict[str, Any]) -> None:
        """Capture full desktop via `aero7-dwm-portal.sock` on a worker thread (non-blocking)."""
        def _worker() -> None:
            frame = capture_frame_via_dwm_portal()
            GLib.idle_add(self._on_dwm_ipc_capture_done, capture_seq, frame, strategy)

        threading.Thread(target=_worker, name="aero7-snip-dwm-ipc", daemon=True).start()

    def _on_dwm_ipc_capture_done(
        self,
        capture_seq: int,
        frame: tuple[int, int, int, bytes] | None,
        strategy: dict[str, Any],
    ) -> bool:
        if capture_seq != self._capture_seq or not self._capture_in_progress:
            return False
        if frame is not None:
            w, h, stride, rgba = frame
            try:
                pb = GdkPixbuf.Pixbuf.new_from_bytes(
                    GLib.Bytes.new(rgba),
                    GdkPixbuf.Colorspace.RGB,
                    True,
                    8,
                    w,
                    h,
                    stride,
                )
                surf = pixbuf_to_cairo_surface(pb) if pb is not None else None
                if pb is not None and surf is not None:
                    self._handle_captured_surface(
                        pb,
                        surf,
                        capture_seq,
                        use_overlay=bool(strategy["use_win7_overlay"]),
                        overlay_mode=str(strategy["overlay_mode"]),
                    )
                    return False
            except Exception:
                pass
        # Graceful fallback to non-interactive XDG Screenshot Portal + Win7 frosted overlay
        self._invoke_screenshot_portal(
            capture_seq,
            interactive_override=False,
            force_win7_overlay=bool(strategy["use_win7_overlay"]),
        )
        return False

    def _invoke_screenshot_portal(
        self,
        capture_seq: int | None = None,
        *,
        interactive_override: bool | None = None,
        force_win7_overlay: bool | None = None,
    ) -> None:
        if capture_seq is None:
            self._capture_seq += 1
            capture_seq = self._capture_seq

        try:
            conn = get_session_bus(self.get_application())
            unique_name = conn.get_unique_name() or ""
            sender_token = unique_name.lstrip(":").replace(".", "_")
            if not sender_token:
                raise RuntimeError("No D-Bus unique name")
        except Exception as exc:
            self._finish_capture_error(str(exc))
            return

        token = f"aero7_snip_{os.getpid()}_{capture_seq}"
        expected_path = f"/org/freedesktop/portal/desktop/request/{sender_token}/{token}"
        if interactive_override is not None:
            interactive = bool(interactive_override)
        else:
            interactive = (self.capture_mode == MODE_WINDOW) and (not is_aero7_dwm_session())
        use_win7_overlay = (
            bool(force_win7_overlay)
            if force_win7_overlay is not None
            else (self.capture_mode in (MODE_RECT, MODE_FREEFORM) or (self.capture_mode == MODE_WINDOW and not interactive))
        )

        self._cleanup_portal_state()
        self._portal_conn = conn
        self._portal_req_path = expected_path
        self._portal_active_seq = capture_seq

        handled = False
        call_finished = False
        early_responses: dict[str, GLib.Variant] = {}

        def _dispatch_portal_response(params: GLib.Variant) -> None:
            nonlocal handled
            if handled or self._portal_active_seq != capture_seq:
                return
            handled = True
            early_responses.clear()
            self._cleanup_portal_state()
            try:
                code, results = params.unpack()
            except Exception as exc:
                self._finish_capture_error(str(exc))
                return

            if code == 0 and isinstance(results, dict):
                uri = results.get("uri", "")
                local_path = uri_to_local_path(str(uri))
                if local_path is not None and local_path.is_file():
                    self._handle_portal_image(local_path, capture_seq, force_overlay=use_win7_overlay)
                else:
                    self._finish_capture_error(f"Missing screenshot URI: {uri}")
            elif code == 1:
                self._finish_capture_cancelled()
            elif interactive:
                # Interactive portal unavailable/failed -> fall back to non-interactive + Win7 frosted red-border overlay
                self._invoke_screenshot_portal(
                    capture_seq,
                    interactive_override=False,
                    force_win7_overlay=True,
                )
            else:
                self._finish_capture_error(f"portal response code {code}")

        def _on_portal_response(
            _c: Gio.DBusConnection,
            _sender: str,
            obj_path: str,
            _iface: str,
            _signal: str,
            params: GLib.Variant,
        ) -> None:
            if handled or self._portal_active_seq != capture_seq:
                return
            if obj_path == self._portal_req_path:
                _dispatch_portal_response(params)
            elif not call_finished and obj_path:
                # Buffer an early Response on a legacy portal's alternate request path until call_finish reports actual_path
                early_responses[obj_path] = params

        def _on_portal_response_timeout() -> bool:
            nonlocal handled
            self._portal_timeout_id = 0
            if handled or self._portal_active_seq != capture_seq:
                return False
            handled = True
            early_responses.clear()
            self._abort_portal_request()
            self._finish_capture_error(self.i18n.t("instr.portal_timeout"))
            return False

        # Subscribe BEFORE calling Screenshot (object_path=None catches both expected_path and legacy alternate paths)
        self._portal_sub_id = conn.signal_subscribe(
            "org.freedesktop.portal.Desktop",
            "org.freedesktop.portal.Request",
            "Response",
            None,
            None,
            Gio.DBusSignalFlags.NONE,
            _on_portal_response,
        )
        self._portal_timeout_id = GLib.timeout_add_seconds(
            PORTAL_RESPONSE_TIMEOUT_SEC,
            _on_portal_response_timeout,
        )

        options: dict[str, GLib.Variant] = {
            "handle_token": GLib.Variant("s", token),
            "interactive": GLib.Variant("b", interactive),
            "modal": GLib.Variant("b", True),
        }

        def _on_call_done(source: Gio.DBusConnection, res: Gio.AsyncResult) -> None:
            nonlocal handled, call_finished
            call_finished = True
            if handled or self._portal_active_seq != capture_seq:
                early_responses.clear()
                return
            try:
                ret = source.call_finish(res)
                if ret is not None:
                    actual_path = ret.unpack()[0]
                    if actual_path and actual_path != self._portal_req_path:
                        self._portal_req_path = actual_path
                    if actual_path and actual_path in early_responses:
                        cached = early_responses.pop(actual_path)
                        early_responses.clear()
                        _dispatch_portal_response(cached)
                        return
                early_responses.clear()
            except Exception as exc:
                if handled or self._portal_active_seq != capture_seq:
                    return
                handled = True
                early_responses.clear()
                self._cleanup_portal_state()
                self._finish_capture_error(str(exc))

        try:
            conn.call(
                "org.freedesktop.portal.Desktop",
                "/org/freedesktop/portal/desktop",
                "org.freedesktop.portal.Screenshot",
                "Screenshot",
                GLib.Variant("(sa{sv})", ("", options)),
                GLib.VariantType.new("(o)"),
                Gio.DBusCallFlags.NONE,
                PORTAL_RESPONSE_TIMEOUT_SEC * 1000,
                None,
                _on_call_done,
            )
        except Exception as exc:
            if not handled and self._portal_active_seq == capture_seq:
                handled = True
                early_responses.clear()
                self._cleanup_portal_state()
                self._finish_capture_error(str(exc))

    def _cleanup_portal_state(self) -> None:
        if self._portal_timeout_id:
            try:
                GLib.source_remove(self._portal_timeout_id)
            except Exception:
                pass
            self._portal_timeout_id = 0
        if self._portal_conn is not None and self._portal_sub_id:
            try:
                self._portal_conn.signal_unsubscribe(self._portal_sub_id)
            except Exception:
                pass
        self._portal_sub_id = 0
        self._portal_req_path = None
        self._portal_conn = None
        self._portal_active_seq = 0

    def _cleanup_portal_sub(self) -> None:
        self._cleanup_portal_state()

    def _handle_portal_image(
        self,
        img_path: Path,
        capture_seq: int | None = None,
        *,
        force_overlay: bool | None = None,
    ) -> None:
        if capture_seq is not None and capture_seq != self._capture_seq:
            return
        try:
            pb = GdkPixbuf.Pixbuf.new_from_file(str(img_path))
            if pb is None:
                raise RuntimeError("Failed to decode screenshot")
            pb = pb.apply_embedded_orientation() or pb
            surf = pixbuf_to_cairo_surface(pb)
            if surf is None:
                raise RuntimeError("Failed to create Cairo surface")
        except Exception as exc:
            self._finish_capture_error(str(exc))
            return

        use_overlay = (
            bool(force_overlay)
            if force_overlay is not None
            else (self.capture_mode in (MODE_RECT, MODE_FREEFORM))
        )
        overlay_mode = (
            MODE_FREEFORM
            if self.capture_mode == MODE_FREEFORM
            else (MODE_WINDOW if self.capture_mode == MODE_WINDOW else MODE_RECT)
        )
        self._handle_captured_surface(
            pb,
            surf,
            capture_seq,
            use_overlay=use_overlay,
            overlay_mode=overlay_mode,
        )

    def _handle_captured_surface(
        self,
        pb: GdkPixbuf.Pixbuf,
        surf: cairo.ImageSurface,
        capture_seq: int | None = None,
        *,
        use_overlay: bool = True,
        overlay_mode: str = MODE_RECT,
    ) -> None:
        if capture_seq is not None and capture_seq != self._capture_seq:
            return
        if use_overlay:
            hint_key = (
                "crop.hint_freeform"
                if overlay_mode == MODE_FREEFORM
                else ("crop.hint_window" if overlay_mode == MODE_WINDOW else "crop.hint_rect")
            )
            hint = self.i18n.t(hint_key)
            app = self.get_application()
            if app is None:
                self._finish_capture_error("No active Gtk.Application")
                return

            active_seq = self._capture_seq

            def _on_crop_done(
                cropped_surface: cairo.ImageSurface,
                poly: list[tuple[float, float]] | None,
            ) -> bool:
                if active_seq != self._capture_seq:
                    return False
                self._crop_overlay = None
                self._complete_capture_surface(cropped_surface, poly)
                return False

            def _on_crop_cancel() -> bool:
                if active_seq != self._capture_seq:
                    return False
                self._crop_overlay = None
                self._finish_capture_cancelled()
                return False

            self._crop_overlay = Aero7CropOverlay(
                app=app,
                full_pixbuf=pb,
                full_surface=surf,
                mode=overlay_mode,
                hint_text=hint,
                on_complete=_on_crop_done,
                on_cancel=_on_crop_cancel,
                target_monitor=self._capture_monitor,
            )
            self._crop_overlay.present()
        else:
            # Full-screen or Interactive Portal Window/Area snip -> straight into Editor
            self._complete_capture_surface(surf, None)

    def _complete_capture_surface(
        self,
        surface: cairo.ImageSurface,
        poly: list[tuple[float, float]] | None,
    ) -> None:
        self._capture_in_progress = False
        self._load_surface_into_editor(surface, source_path=None, freeform_poly=poly)
        self.set_visible(True)
        self.present()

        if self.opt_auto_copy:
            ok = self.copy_to_clipboard(show_toast=False)
            if ok:
                self._show_toast(self.i18n.t("toast.auto_copied"))

    def _finish_capture_cancelled(self) -> None:
        self._capture_in_progress = False
        self._set_compact_status("instr.cancelled")
        self.set_visible(True)
        self.present()
        if self.window_mode == "editor":
            self._show_toast(self.i18n.t("instr.cancelled"))
        self._sync_ui_state()

    def _finish_capture_error(self, detail: str) -> None:
        self._capture_in_progress = False
        self._set_compact_status("instr.portal_err", {"detail": detail}, style="warn")
        self.set_visible(True)
        self.present()
        if self.window_mode == "editor":
            self._show_toast(self.i18n.t("instr.portal_err", detail=detail), duration_ms=3600)
        self._sync_ui_state()

    # ------------------------------------------------------------------
    # Image Loading, Flattening, Save & Wayland Clipboard Copy
    # ------------------------------------------------------------------

    def open_image_file(self, raw_path: Path) -> bool:
        try:
            target = raw_path.expanduser().resolve()
        except Exception:
            target = raw_path
        try:
            pb = GdkPixbuf.Pixbuf.new_from_file(str(target))
            if pb is None:
                raise RuntimeError("Unreadable image")
            pb = pb.apply_embedded_orientation() or pb
            surf = pixbuf_to_cairo_surface(pb)
            if surf is None:
                raise RuntimeError("Failed to convert image to Cairo surface")
        except Exception as exc:
            self._set_compact_status("instr.load_err", {"detail": str(exc)}, style="warn")
            if self.window_mode == "editor":
                self._show_toast(self.i18n.t("instr.load_err", detail=str(exc)), duration_ms=3200)
            return False

        self._load_surface_into_editor(surf, source_path=target, freeform_poly=None)
        return True

    def _load_surface_into_editor(
        self,
        surface: cairo.ImageSurface,
        source_path: Path | None,
        freeform_poly: list[tuple[float, float]] | None,
    ) -> None:
        self._base_surface = surface
        self._img_w = surface.get_width()
        self._img_h = surface.get_height()
        self._source_path = source_path
        self._freeform_poly = freeform_poly
        self.strokes.clear()
        self._active_stroke = None
        self._eraser_drag_removed.clear()
        self._ink_cache_surface = None
        self._ink_cache_dirty = True
        self._undo_stack.clear()
        self._redo_stack.clear()
        # Newly captured snips (source_path is None) start dirty; opened files start clean until annotated
        self._dirty_snip = source_path is None

        self.canvas.set_content_width(self._img_w + 48)
        self.canvas.set_content_height(self._img_h + 48)

        self._apply_window_mode("editor", resize=True)
        self._set_active_tool(self.active_tool)
        self._update_window_title()
        self._update_editor_status()
        self.canvas.queue_draw()

    def _render_flattened_surface(self, opaque_white_bg: bool = False) -> cairo.ImageSurface | None:
        if self._base_surface is None or self._img_w <= 0 or self._img_h <= 0:
            return None

        add_rect_border = self.opt_show_border and self._freeform_poly is None
        pad = 1 if add_rect_border else 0
        out_w = self._img_w + pad * 2
        out_h = self._img_h + pad * 2

        fmt = cairo.FORMAT_RGB24 if opaque_white_bg else cairo.FORMAT_ARGB32
        out = cairo.ImageSurface(fmt, out_w, out_h)
        cr = cairo.Context(out)

        if opaque_white_bg:
            cr.set_source_rgb(1.0, 1.0, 1.0)
            cr.paint()

        # Paint base screenshot + vector ink clipped to image bounds
        cr.save()
        cr.translate(pad, pad)
        cr.rectangle(0, 0, self._img_w, self._img_h)
        cr.clip()
        cr.set_source_surface(self._base_surface, 0, 0)
        cr.paint()
        for st in self.strokes:
            draw_stroke(cr, st)
        cr.restore()

        # Optional authentic Win7 selection ink border
        if self.opt_show_border:
            br, bg, bb = BORDER_COLORS.get(self.opt_border_color, BORDER_COLORS["red"])
            cr.save()
            cr.set_source_rgba(br, bg, bb, 0.96)
            if self._freeform_poly and len(self._freeform_poly) >= 3:
                cr.set_line_width(1.5)
                cr.set_line_join(cairo.LINE_JOIN_ROUND)
                cr.move_to(self._freeform_poly[0][0], self._freeform_poly[0][1])
                for px, py in self._freeform_poly[1:]:
                    cr.line_to(px, py)
                cr.close_path()
                cr.stroke()
            else:
                cr.set_line_width(1.0)
                cr.rectangle(0.5, 0.5, out_w - 1.0, out_h - 1.0)
                cr.stroke()
            cr.restore()

        return out

    def copy_to_clipboard(self, show_toast: bool = True) -> bool:
        surf = self._render_flattened_surface(opaque_white_bg=False)
        if surf is None:
            return False
        display = Gdk.Display.get_default()
        if display is None:
            return False
        try:
            png_bytes = cairo_surface_to_png_bytes(surf)
            texture = Gdk.Texture.new_from_bytes(GLib.Bytes.new(png_bytes))
            display.get_clipboard().set_texture(texture)
            if show_toast:
                self._show_toast(self.i18n.t("toast.copied"))
            return True
        except Exception as exc:
            if show_toast:
                self._show_toast(self.i18n.t("toast.copy_err", detail=str(exc)), duration_ms=3000)
            return False

    def save_snip_dialog(self, on_saved: Callable[[], None] | None = None) -> None:
        if self._base_surface is None:
            return
        t = self.i18n.t
        init_dir = Path.home()
        try:
            pics = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_PICTURES)
            if pics and Path(pics).is_dir():
                init_dir = Path(pics)
            if self._source_path is not None and self._source_path.parent.is_dir():
                init_dir = self._source_path.parent
        except Exception:
            pass

        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        if self._source_path is not None:
            default_name = f"{self._source_path.stem}_annotated.png"
        else:
            default_name = f"{t('dlg.default_name')}_{stamp}.png"

        save_filters: list[tuple[str, list[str]]] = [
            (t("filter.png"), ["*.png"]),
            (t("filter.jpeg"), ["*.jpg", "*.jpeg"]),
            (t("filter.gif"), ["*.gif"]),
            (t("filter.html"), ["*.html", "*.htm"]),
            (t("filter.mht"), ["*.mht"]),
        ]
        if _has_writable_pixbuf_format("bmp"):
            save_filters.append(("BMP Image (*.bmp)", ["*.bmp"]))
        if _has_writable_pixbuf_format("webp"):
            save_filters.append(("WebP Image (*.webp)", ["*.webp"]))
        save_filters.append((t("filter.all"), ["*"]))

        def _on_selected(path_str: str) -> None:
            try:
                dest = self._save_snip_to_path(Path(path_str))
                if dest is None:
                    return
                self._source_path = dest
                self._dirty_snip = False
                self._update_window_title()
                self._show_toast(t("toast.saved", name=dest.name))
                if on_saved is not None:
                    on_saved()
            except Exception as exc:
                self._show_toast(t("toast.save_err", detail=str(exc)), duration_ms=3200)

        save_file_dialog(
            self,
            title=t("dlg.save_title"),
            initial_dir=init_dir,
            initial_name=default_name,
            filters=save_filters,
            on_select=_on_selected,
            i18n=self.i18n,
        )

    def print_snip(self) -> None:
        """Print the flattened annotated snip via native GTK4 Gtk.PrintOperation."""
        surf = self._render_flattened_surface(opaque_white_bg=True)
        if surf is None:
            return
        t = self.i18n.t
        iw = surf.get_width()
        ih = surf.get_height()
        if iw <= 0 or ih <= 0:
            return
        job_name = self._source_path.name if self._source_path is not None else t("app.title")

        op = Gtk.PrintOperation()
        op.set_job_name(job_name)
        op.set_n_pages(1)
        op.set_use_full_page(False)
        op.set_unit(Gtk.Unit.POINTS)
        op.set_embed_page_setup(True)
        op.set_show_progress(True)

        if self._print_settings is not None:
            op.set_print_settings(self._print_settings)
        if self._page_setup is not None:
            op.set_default_page_setup(self._page_setup)
        elif iw > ih:
            setup = Gtk.PageSetup()
            setup.set_orientation(Gtk.PageOrientation.LANDSCAPE)
            op.set_default_page_setup(setup)

        def _on_draw_page(
            _print_op: Gtk.PrintOperation,
            context: Gtk.PrintContext,
            _page_nr: int,
        ) -> None:
            cr = context.get_cairo_context()
            page_w = float(context.get_width())
            page_h = float(context.get_height())
            if page_w <= 0.0 or page_h <= 0.0:
                return
            scale = min(page_w / float(iw), page_h / float(ih))
            draw_w = iw * scale
            draw_h = ih * scale
            x0 = (page_w - draw_w) * 0.5
            y0 = (page_h - draw_h) * 0.5
            cr.save()
            cr.translate(x0, y0)
            cr.scale(scale, scale)
            cr.set_source_surface(surf, 0.0, 0.0)
            cr.get_source().set_filter(cairo.FILTER_BEST)
            cr.paint()
            cr.restore()

        op.connect("draw-page", _on_draw_page)
        try:
            res = op.run(Gtk.PrintOperationAction.PRINT_DIALOG, self)
            if res == Gtk.PrintOperationResult.APPLY:
                self._print_settings = op.get_print_settings()
                self._page_setup = op.get_default_page_setup()
                self._show_toast(t("toast.printed"))
            elif res == Gtk.PrintOperationResult.ERROR:
                self._show_toast(t("toast.print_err", detail="Print operation error"), duration_ms=3200)
        except GLib.Error as exc:
            self._show_toast(t("toast.print_err", detail=str(exc)), duration_ms=3200)
        except Exception as exc:
            self._show_toast(t("toast.print_err", detail=str(exc)), duration_ms=3200)

    def send_snip_email(self) -> bool:
        """Export flattened snip PNG to a temp attachment and launch xdg-email --attach."""
        surf = self._render_flattened_surface(opaque_white_bg=False)
        if surf is None:
            return False
        t = self.i18n.t
        xdg_email = shutil.which("xdg-email")
        if not xdg_email:
            self._show_toast(t("toast.email_err", detail="xdg-email not found"), duration_ms=3200)
            return False
        try:
            stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            tmp_dir = Path(tempfile.gettempdir()) / "aero7-snipping-email"
            tmp_dir.mkdir(parents=True, exist_ok=True)
            attach_path = tmp_dir / f"{t('dlg.default_name')}_{stamp}.png"
            surf.write_to_png(str(attach_path))
            subject = self._source_path.name if self._source_path is not None else t("app.title")
            subprocess.Popen(
                [xdg_email, "--subject", subject, "--attach", str(attach_path)],
                start_new_session=True,
            )
            self._show_toast(t("toast.email_launched"))
            return True
        except Exception as exc:
            self._show_toast(t("toast.email_err", detail=str(exc)), duration_ms=3200)
            return False

    def _confirm_discard_unsaved_snip(self, on_continue: Callable[[], None]) -> bool:
        """Prompt to save unsaved snip before closing/discarding when opt_prompt_save is enabled."""
        if (
            not self.__dict__.get("opt_prompt_save", True)
            or not self.__dict__.get("_dirty_snip", False)
            or self._base_surface is None
            or self.__dict__.get("_save_prompt_open", False)
        ):
            return False
        t = self.i18n.t
        self._save_prompt_open = True
        dlg = Aero7DialogWindow(
            self,
            title=t("dlg.unsaved_title"),
            icon_name="accessories-screenshot",
            width=430,
            modal=True,
            resizable=False,
            white_client=True,
        )

        body = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        body.add_css_class("aero7-dialog-body")
        body.set_vexpand(True)

        ico = make_color_icon("dialog-warning", 42, "aero7-app-icon")
        ico.set_valign(Gtk.Align.START)
        body.append(ico)

        text_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        text_col.set_hexpand(True)
        text_col.set_valign(Gtk.Align.CENTER)

        hdr = Gtk.Label(label=t("dlg.unsaved_heading"), xalign=0.0)
        hdr.add_css_class("aero7-dialog-heading")
        hdr.set_wrap(True)
        hdr.set_max_width_chars(42)
        text_col.append(hdr)

        sub = Gtk.Label(label=t("dlg.unsaved_body"), xalign=0.0)
        sub.add_css_class("aero7-dialog-sub")
        sub.set_wrap(True)
        sub.set_max_width_chars(44)
        text_col.append(sub)

        body.append(text_col)
        dlg.client_box.append(body)

        done = [False]

        def _clear_flag() -> None:
            self._save_prompt_open = False

        def _do_yes() -> None:
            if done[0]:
                return
            done[0] = True
            _clear_flag()
            dlg.close()
            self.save_snip_dialog(on_saved=on_continue)

        def _do_no() -> None:
            if done[0]:
                return
            done[0] = True
            _clear_flag()
            dlg.close()
            self._dirty_snip = False
            on_continue()

        def _do_cancel() -> None:
            if done[0]:
                return
            done[0] = True
            _clear_flag()
            dlg.close()

        dlg.connect("destroy", lambda *_a: _clear_flag())
        btns = dlg.add_footer_buttons(
            [
                (t("dlg.unsaved_yes"), _do_yes, True),
                (t("dlg.unsaved_no"), _do_no, False),
                (t("opt.cancel"), _do_cancel, False),
            ]
        )

        kc = Gtk.EventControllerKey()

        def _on_prompt_key(
            _c: Gtk.EventControllerKey,
            kv: int,
            _kc: int,
            st: Gdk.ModifierType,
        ) -> bool:
            mods = st & (
                Gdk.ModifierType.CONTROL_MASK
                | Gdk.ModifierType.ALT_MASK
                | Gdk.ModifierType.SUPER_MASK
            )
            if mods:
                return False
            if kv in (Gdk.KEY_y, Gdk.KEY_Y):
                _do_yes()
                return True
            if kv in (Gdk.KEY_n, Gdk.KEY_N):
                _do_no()
                return True
            return False

        kc.connect("key-pressed", _on_prompt_key)
        dlg.add_controller(kc)

        dlg.present()
        btns[0].grab_focus()
        return True

    def _save_snip_to_path(self, dest: Path) -> Path | None:
        """Dispatch real format encoding for PNG, JPEG, GIF89a, HTML, MHT, BMP, and WebP."""
        ext = dest.suffix.lower()
        if not ext:
            dest = dest.with_suffix(".png")
            ext = ".png"

        if ext in (".jpg", ".jpeg"):
            surf = self._render_flattened_surface(opaque_white_bg=True)
            if surf is None:
                return None
            pb = cairo_surface_to_pixbuf(surf)
            pb.savev(str(dest), "jpeg", ["quality"], ["95"])
            return dest

        if ext == ".gif":
            surf = self._render_flattened_surface(opaque_white_bg=False)
            if surf is None:
                return None
            w, h, rgba = cairo_surface_to_rgba_bytes(surf)
            gif_bytes = encode_rgba_gif89a(w, h, rgba)
            dest.write_bytes(gif_bytes)
            return dest

        if ext in (".html", ".htm"):
            surf = self._render_flattened_surface(opaque_white_bg=False)
            if surf is None:
                return None
            png_bytes = cairo_surface_to_png_bytes(surf)
            dest.write_bytes(build_single_file_html(png_bytes, title=dest.stem))
            return dest

        if ext in (".mht", ".mhtml"):
            surf = self._render_flattened_surface(opaque_white_bg=False)
            if surf is None:
                return None
            png_bytes = cairo_surface_to_png_bytes(surf)
            dest.write_bytes(build_mhtml_document(png_bytes, title=dest.stem))
            return dest

        if ext == ".bmp":
            if _has_writable_pixbuf_format("bmp"):
                surf = self._render_flattened_surface(opaque_white_bg=True)
                if surf is None:
                    return None
                pb = cairo_surface_to_pixbuf(surf)
                pb.savev(str(dest), "bmp", [], [])
                return dest
            dest = dest.with_suffix(".png")
            ext = ".png"

        if ext == ".webp":
            if _has_writable_pixbuf_format("webp"):
                surf = self._render_flattened_surface(opaque_white_bg=False)
                if surf is None:
                    return None
                pb = cairo_surface_to_pixbuf(surf)
                try:
                    pb.savev(str(dest), "webp", ["quality"], ["92"])
                except Exception:
                    pb.savev(str(dest), "webp", [], [])
                return dest
            dest = dest.with_suffix(".png")
            ext = ".png"

        if ext != ".png":
            dest = dest.with_name(f"{dest.name}.png")

        surf = self._render_flattened_surface(opaque_white_bg=False)
        if surf is None:
            return None
        surf.write_to_png(str(dest))
        return dest

    def _open_image_dialog(self) -> None:
        if self._confirm_discard_unsaved_snip(self._open_image_dialog_direct):
            return
        self._open_image_dialog_direct()

    def _open_image_dialog_direct(self) -> None:
        t = self.i18n.t
        init_dir = (
            self._source_path.parent
            if (self._source_path is not None and self._source_path.parent.is_dir())
            else Path.home()
        )
        open_file_dialog(
            self,
            title=t("dlg.open_title"),
            initial_dir=init_dir,
            filters=[
                (t("filter.images"), ["*.png", "*.jpg", "*.jpeg", "*.webp", "*.bmp", "*.gif"]),
                (t("filter.all"), ["*"]),
            ],
            on_select=lambda path_str: self.open_image_file(Path(path_str)),
            i18n=self.i18n,
        )

    def _on_file_drop(self, _target: Gtk.DropTarget, value: object, _x: float, _y: float) -> bool:
        path: Path | None = None
        if isinstance(value, Gdk.FileList):
            files = value.get_files()
            if files:
                p = files[0].get_path()
                if p:
                    path = Path(p)
        elif isinstance(value, Gio.File):
            p = value.get_path()
            if p:
                path = Path(p)
        if path is not None and path.is_file():
            if self._confirm_discard_unsaved_snip(lambda p=path: self.open_image_file(p)):
                return True
            return self.open_image_file(path)
        return False

    # ------------------------------------------------------------------
    # Editor Canvas Rendering & Real-Time Vector Annotation / Stroke Eraser
    # ------------------------------------------------------------------

    def _invalidate_ink_cache(self) -> None:
        self._ink_cache_dirty = True

    def _ensure_ink_cache(self) -> cairo.ImageSurface | None:
        """Render completed strokes once to an offscreen ARGB32 surface until invalidated."""
        if self._img_w <= 0 or self._img_h <= 0 or not self.strokes:
            self._ink_cache_surface = None
            self._ink_cache_dirty = False
            return None
        if (
            not self._ink_cache_dirty
            and self._ink_cache_surface is not None
            and self._ink_cache_surface.get_width() == self._img_w
            and self._ink_cache_surface.get_height() == self._img_h
        ):
            return self._ink_cache_surface
        surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, self._img_w, self._img_h)
        icr = cairo.Context(surf)
        for st in self.strokes:
            draw_stroke(icr, st)
        self._ink_cache_surface = surf
        self._ink_cache_dirty = False
        return surf

    def _push_undo(self, entry: tuple[Any, ...]) -> None:
        self._undo_stack.append(entry)
        if len(self._undo_stack) > MAX_UNDO_STACK:
            del self._undo_stack[:-MAX_UNDO_STACK]

    def _push_redo(self, entry: tuple[Any, ...]) -> None:
        self._redo_stack.append(entry)
        if len(self._redo_stack) > MAX_UNDO_STACK:
            del self._redo_stack[:-MAX_UNDO_STACK]

    def _commit_eraser_batch(self) -> None:
        if self._eraser_drag_removed:
            self._push_undo(("erase_batch", list(self._eraser_drag_removed)))
            self._eraser_drag_removed.clear()

    def _draw_editor_canvas(self, _widget: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        # Soft Win7 ice-blue workspace background (#eef3fa)
        cr.set_source_rgb(0xEE / 255.0, 0xF3 / 255.0, 0xFA / 255.0)
        cr.paint()

        if self._base_surface is None or self._img_w <= 0 or self._img_h <= 0:
            return

        img_x = float(max(24, round((w - self._img_w) * 0.5)))
        img_y = float(max(24, round((h - self._img_h) * 0.5)))
        self._img_origin_x = img_x
        self._img_origin_y = img_y

        # Subtle layered Win7 drop shadow behind snip
        cr.save()
        for spread, alpha in ((5.0, 0.05), (3.0, 0.08), (1.0, 0.13)):
            cr.rectangle(
                img_x - spread + 1.0,
                img_y - spread + 2.0,
                self._img_w + spread * 2.0,
                self._img_h + spread * 2.0,
            )
            cr.set_source_rgba(0.05, 0.14, 0.26, alpha)
            cr.fill()
        cr.restore()

        # White backing for free-form / transparent images (authentic Win7 Snipping paper feel)
        cr.save()
        cr.rectangle(img_x, img_y, self._img_w, self._img_h)
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.fill()
        cr.restore()

        # Base screenshot + cached completed ink + live active stroke clipped to image bounds
        cr.save()
        cr.translate(img_x, img_y)
        cr.rectangle(0, 0, self._img_w, self._img_h)
        cr.clip()
        cr.set_source_surface(self._base_surface, 0, 0)
        cr.paint()

        ink_cache = self._ensure_ink_cache()
        if ink_cache is not None:
            cr.set_source_surface(ink_cache, 0, 0)
            cr.paint()
        if self._active_stroke is not None:
            draw_stroke(cr, self._active_stroke)
        cr.restore()

        # Crisp 2px Win7 selection ink border (or subtle hairline edge when disabled)
        cr.save()
        if self.opt_show_border:
            br, bg, bb = BORDER_COLORS.get(self.opt_border_color, BORDER_COLORS["red"])
            cr.set_source_rgba(br, bg, bb, 0.96)
            if self._freeform_poly and len(self._freeform_poly) >= 3:
                cr.translate(img_x, img_y)
                cr.set_line_width(2.0)
                cr.set_line_join(cairo.LINE_JOIN_ROUND)
                cr.move_to(self._freeform_poly[0][0], self._freeform_poly[0][1])
                for px, py in self._freeform_poly[1:]:
                    cr.line_to(px, py)
                cr.close_path()
                cr.stroke()
            else:
                cr.set_line_width(2.0)
                cr.rectangle(img_x - 1.0, img_y - 1.0, self._img_w + 2.0, self._img_h + 2.0)
                cr.stroke()
        else:
            cr.set_source_rgba(0.68, 0.76, 0.85, 0.85)
            cr.set_line_width(1.0)
            cr.rectangle(img_x - 0.5, img_y - 0.5, self._img_w + 1.0, self._img_h + 1.0)
            cr.stroke()
        cr.restore()

    def _widget_to_image(self, wx: float, wy: float) -> tuple[float, float]:
        return (wx - self._img_origin_x, wy - self._img_origin_y)

    def _inside_image_margin(self, ix: float, iy: float, margin: float = 12.0) -> bool:
        return (
            -margin <= ix <= self._img_w + margin
            and -margin <= iy <= self._img_h + margin
        )

    def _clamp_to_image(self, ix: float, iy: float) -> tuple[float, float]:
        return (
            max(0.0, min(float(self._img_w), ix)),
            max(0.0, min(float(self._img_h), iy)),
        )

    def _mark_snip_dirty(self) -> None:
        self._dirty_snip = True
        i18n = self.__dict__.get("i18n")
        if i18n is not None and hasattr(i18n, "t"):
            self._update_window_title()

    def _on_canvas_drag_begin(self, _gesture: Gtk.GestureDrag, start_x: float, start_y: float) -> None:
        if self._base_surface is None:
            return
        self._drag_start_x = start_x
        self._drag_start_y = start_y
        ix, iy = self._widget_to_image(start_x, start_y)

        if self.active_tool == "eraser":
            self._eraser_drag_removed = []
            self._eraser_prev = (ix, iy)
            self._erase_strokes_along(ix, iy, ix, iy)
            return

        if not self._inside_image_margin(ix, iy):
            self._active_stroke = None
            return

        cx, cy = self._clamp_to_image(ix, iy)
        if self.active_tool == "highlighter":
            self._active_stroke = Stroke(
                kind="highlighter",
                color=HIGHLIGHTER_RGB,
                alpha=HIGHLIGHTER_ALPHA,
                width=HIGHLIGHTER_WIDTH,
                points=[(cx, cy)],
            )
        elif self.active_tool in ("rect", "arrow"):
            self._active_stroke = Stroke(
                kind=self.active_tool,
                color=self._current_pen_rgb(),
                alpha=1.0,
                width=float(self.pen_width),
                points=[(cx, cy), (cx, cy)],
            )
        else:
            self._active_stroke = Stroke(
                kind="pen",
                color=self._current_pen_rgb(),
                alpha=1.0,
                width=float(self.pen_width),
                points=[(cx, cy)],
                tip=self.__dict__.get("pen_tip", "round"),
            )
        self.canvas.queue_draw()

    def _on_canvas_drag_update(self, _gesture: Gtk.GestureDrag, offset_x: float, offset_y: float) -> None:
        if self._base_surface is None:
            return
        wx = self._drag_start_x + offset_x
        wy = self._drag_start_y + offset_y
        ix, iy = self._widget_to_image(wx, wy)

        if self.active_tool == "eraser":
            prev = self._eraser_prev or (ix, iy)
            self._erase_strokes_along(prev[0], prev[1], ix, iy)
            self._eraser_prev = (ix, iy)
            return

        if self._active_stroke is None:
            return

        cx, cy = self._clamp_to_image(ix, iy)
        if self._active_stroke.kind in ("rect", "arrow"):
            self._active_stroke.points[1] = (cx, cy)
            self.canvas.queue_draw()
            return

        last_x, last_y = self._active_stroke.points[-1]
        if math.hypot(cx - last_x, cy - last_y) >= 1.2:
            self._active_stroke.points.append((cx, cy))
            self.canvas.queue_draw()

    def _on_canvas_drag_end(self, _gesture: Gtk.GestureDrag, offset_x: float, offset_y: float) -> None:
        if self.active_tool == "eraser":
            self._eraser_prev = None
            if self._eraser_drag_removed:
                self._commit_eraser_batch()
                self._sync_ui_state()
                self._update_editor_status()
            return

        if self._active_stroke is None:
            return

        wx = self._drag_start_x + offset_x
        wy = self._drag_start_y + offset_y
        ix, iy = self._widget_to_image(wx, wy)
        cx, cy = self._clamp_to_image(ix, iy)
        finished = self._active_stroke
        self._active_stroke = None

        if finished.kind in ("rect", "arrow"):
            finished.points[1] = (cx, cy)
            x0, y0 = finished.points[0]
            if math.hypot(cx - x0, cy - y0) < 3.0:
                self.canvas.queue_draw()
                return
        else:
            last_x, last_y = finished.points[-1]
            if math.hypot(cx - last_x, cy - last_y) >= 0.8:
                finished.points.append((cx, cy))

        self.strokes.append(finished)
        self._invalidate_ink_cache()
        self._push_undo(("add", finished))
        self._redo_stack.clear()
        self._mark_snip_dirty()
        self._sync_ui_state()
        self._update_editor_status()
        self.canvas.queue_draw()

    def _erase_strokes_along(self, x1: float, y1: float, x2: float, y2: float) -> None:
        erased_any = False
        for idx in range(len(self.strokes) - 1, -1, -1):
            st = self.strokes[idx]
            if stroke_hit_test(st, x1, y1, x2, y2):
                removed = self.strokes.pop(idx)
                self._eraser_drag_removed.append((idx, removed))
                self._redo_stack.clear()
                erased_any = True
        if erased_any:
            self._invalidate_ink_cache()
            self._mark_snip_dirty()
            self._sync_ui_state()
            self._update_editor_status()
            self.canvas.queue_draw()

    # ------------------------------------------------------------------
    # Undo / Redo / Clear Annotations
    # ------------------------------------------------------------------

    def undo(self) -> None:
        self._commit_eraser_batch()
        if not self._undo_stack:
            return
        action = self._undo_stack.pop()
        kind = action[0]
        if kind == "add":
            st: Stroke = action[1]
            try:
                idx = self.strokes.index(st)
                self.strokes.pop(idx)
            except ValueError:
                if self.strokes:
                    self.strokes.pop()
            self._push_redo(("add", st))
        elif kind == "erase":
            idx, st = action[1], action[2]
            insert_at = max(0, min(len(self.strokes), idx))
            self.strokes.insert(insert_at, st)
            self._push_redo(("erase", insert_at, st))
        elif kind == "erase_batch":
            batch: list[tuple[int, Stroke]] = action[1]
            for idx, st in reversed(batch):
                insert_at = max(0, min(len(self.strokes), idx))
                self.strokes.insert(insert_at, st)
            self._push_redo(("erase_batch", list(batch)))
        elif kind == "clear":
            old_strokes: list[Stroke] = action[1]
            self.strokes = list(old_strokes)
            self._push_redo(("clear", list(old_strokes)))

        self._invalidate_ink_cache()
        self._mark_snip_dirty()
        self._sync_ui_state()
        self._update_editor_status()
        self.canvas.queue_draw()

    def redo(self) -> None:
        if not self._redo_stack:
            return
        action = self._redo_stack.pop()
        kind = action[0]
        if kind == "add":
            st: Stroke = action[1]
            self.strokes.append(st)
            self._push_undo(("add", st))
        elif kind == "erase":
            idx, st = action[1], action[2]
            try:
                cur_idx = self.strokes.index(st)
                self.strokes.pop(cur_idx)
                self._push_undo(("erase", cur_idx, st))
            except ValueError:
                pass
        elif kind == "erase_batch":
            batch: list[tuple[int, Stroke]] = action[1]
            re_removed: list[tuple[int, Stroke]] = []
            for _idx, st in batch:
                try:
                    cur_idx = self.strokes.index(st)
                    self.strokes.pop(cur_idx)
                    re_removed.append((cur_idx, st))
                except ValueError:
                    pass
            if re_removed:
                self._push_undo(("erase_batch", re_removed))
        elif kind == "clear":
            old = list(self.strokes)
            self.strokes.clear()
            self._push_undo(("clear", old))

        self._invalidate_ink_cache()
        self._mark_snip_dirty()
        self._sync_ui_state()
        self._update_editor_status()
        self.canvas.queue_draw()

    def clear_annotations(self) -> None:
        self._commit_eraser_batch()
        if not self.strokes:
            return
        old = list(self.strokes)
        self.strokes.clear()
        self._invalidate_ink_cache()
        self._push_undo(("clear", old))
        self._redo_stack.clear()
        self._mark_snip_dirty()
        self._sync_ui_state()
        self._update_editor_status()
        self.canvas.queue_draw()
        self._show_toast(self.i18n.t("toast.cleared"))

    # ------------------------------------------------------------------
    # Authentic Windows 7 Options & About Dialogs
    # ------------------------------------------------------------------

    def _show_options_dialog(self) -> None:
        t = self.i18n.t
        dlg = Aero7DialogWindow(
            self,
            title=t("opt.title"),
            icon_name="accessories-screenshot",
            width=418,
            modal=True,
            resizable=False,
            white_client=False,
        )

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        body.add_css_class("aero7-dialog-body")
        body.add_css_class("gray-bg")
        body.set_vexpand(True)

        # Group 1: Application (classic #F0F0F0 Win32 GroupBox)
        grp_app_outer, grp_app = Aero7PropertySheetDialog.make_groupbox(t("opt.sec_app"))
        app_frame = grp_app_outer.get_first_child()
        if isinstance(app_frame, Gtk.Frame):
            app_frame.add_css_class("sn-win7-groupbox")

        chk_hide_instr = Gtk.CheckButton(label=t("opt.hide_instr"))
        chk_hide_instr.set_active(self.opt_hide_instruction)
        grp_app.append(chk_hide_instr)

        chk_auto_copy = Gtk.CheckButton(label=t("opt.auto_copy"))
        chk_auto_copy.set_active(self.opt_auto_copy)
        grp_app.append(chk_auto_copy)

        chk_prompt_save = Gtk.CheckButton(label=t("opt.prompt_save"))
        chk_prompt_save.set_active(self.opt_prompt_save)
        grp_app.append(chk_prompt_save)
        body.append(grp_app_outer)

        # Group 2: Selection Ink Border & Pen Tip (classic #F0F0F0 Win32 GroupBox)
        grp_sel_outer, grp_sel = Aero7PropertySheetDialog.make_groupbox(t("opt.sec_sel"))
        sel_frame = grp_sel_outer.get_first_child()
        if isinstance(sel_frame, Gtk.Frame):
            sel_frame.add_css_class("sn-win7-groupbox")

        chk_border = Gtk.CheckButton(label=t("opt.show_border"))
        chk_border.set_active(self.opt_show_border)
        grp_sel.append(chk_border)

        color_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        color_row.set_margin_start(22)
        color_row.set_margin_top(2)
        lbl_col = Gtk.Label(label=t("opt.ink_color"), xalign=0.0)
        lbl_col.add_css_class("sn-opt-label")
        color_row.append(lbl_col)

        chosen_color = [self.opt_border_color]
        chips: dict[str, Gtk.ToggleButton] = {}
        syncing_chips = [False]

        def _on_chip_toggled(btn: Gtk.ToggleButton, ckey: str) -> None:
            if syncing_chips[0]:
                return
            if not btn.get_active():
                syncing_chips[0] = True
                btn.set_active(True)
                syncing_chips[0] = False
                return
            chosen_color[0] = ckey
            syncing_chips[0] = True
            for k, other in chips.items():
                if k != ckey:
                    other.set_active(False)
            syncing_chips[0] = False

        for ckey in ("red", "blue", "black"):
            chip = Gtk.ToggleButton()
            chip.add_css_class("sn-color-chip")
            chip.set_focus_on_click(False)
            inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
            inner.append(make_snip_glyph("swatch", 12, 12, color_cb=lambda c=BORDER_COLORS[ckey]: c))
            inner.append(Gtk.Label(label=t(f"color.{ckey}")))
            chip.set_child(inner)
            chip.set_active(ckey == self.opt_border_color)
            chip.connect("toggled", _on_chip_toggled, ckey)
            chips[ckey] = chip
            color_row.append(chip)

        def _sync_color_sensitivity(*_a) -> None:
            color_row.set_sensitive(chk_border.get_active())

        chk_border.connect("toggled", _sync_color_sensitivity)
        _sync_color_sensitivity()

        grp_sel.append(color_row)

        tip_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        tip_row.set_margin_top(6)
        lbl_tip = Gtk.Label(label=t("opt.pen_tip"), xalign=0.0)
        lbl_tip.add_css_class("sn-opt-label")
        tip_row.append(lbl_tip)

        chosen_tip = [self.pen_tip]
        tip_chips: dict[str, Gtk.ToggleButton] = {}
        syncing_tips = [False]

        def _on_tip_toggled(btn: Gtk.ToggleButton, tkey: str) -> None:
            if syncing_tips[0]:
                return
            if not btn.get_active():
                syncing_tips[0] = True
                btn.set_active(True)
                syncing_tips[0] = False
                return
            chosen_tip[0] = tkey
            syncing_tips[0] = True
            for k, other in tip_chips.items():
                if k != tkey:
                    other.set_active(False)
            syncing_tips[0] = False

        for tkey in PEN_TIPS:
            tchip = Gtk.ToggleButton(label=t(f"pen.tip_{tkey}"))
            tchip.add_css_class("sn-color-chip")
            tchip.set_focus_on_click(False)
            tchip.set_active(tkey == self.pen_tip)
            tchip.connect("toggled", _on_tip_toggled, tkey)
            tip_chips[tkey] = tchip
            tip_row.append(tchip)

        grp_sel.append(tip_row)
        body.append(grp_sel_outer)
        dlg.client_box.append(body)

        def _apply_and_close(*_a) -> None:
            self.opt_hide_instruction = chk_hide_instr.get_active()
            self.opt_auto_copy = chk_auto_copy.get_active()
            self.opt_prompt_save = chk_prompt_save.get_active()
            self.opt_show_border = chk_border.get_active()
            self.opt_border_color = chosen_color[0]
            self.pen_tip = chosen_tip[0]
            self._save_user_options()
            self._apply_instruction_visibility(resize=True)
            self._update_editor_status()
            self.canvas.queue_draw()
            dlg.close()

        btns = dlg.add_footer_buttons(
            [
                (t("opt.ok"), _apply_and_close, True),
                (t("opt.cancel"), dlg.close, False),
            ]
        )

        kc = Gtk.EventControllerKey()
        kc.connect(
            "key-pressed",
            lambda _c, kv, _kc, _st: (
                (_apply_and_close() or True)
                if kv in (Gdk.KEY_Return, Gdk.KEY_KP_Enter)
                else False
            ),
        )
        dlg.add_controller(kc)

        dlg.present()
        btns[0].grab_focus()

    def _show_about_dialog(self) -> None:
        t = self.i18n.t
        dlg = Aero7DialogWindow(
            self,
            title=t("dlg.about_title"),
            icon_name="accessories-screenshot",
            width=460,
            modal=True,
            resizable=False,
            white_client=True,
        )

        body = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        body.add_css_class("aero7-dialog-about-banner")
        body.set_vexpand(True)

        ico = make_color_icon("accessories-screenshot", 48, "aero7-app-icon")
        ico.set_valign(Gtk.Align.START)
        body.append(ico)

        lbl = Gtk.Label(label=t("dlg.about_body"), xalign=0.0)
        lbl.add_css_class("aero7-dialog-message")
        lbl.set_wrap(True)
        lbl.set_max_width_chars(46)
        lbl.set_hexpand(True)
        body.append(lbl)
        dlg.client_box.append(body)

        btns = dlg.add_footer_buttons([(t("opt.ok"), dlg.close, True)])
        dlg.present()
        btns[0].grab_focus()

    # ------------------------------------------------------------------
    # Keyboard Shortcuts, Toast & Window Cleanup
    # ------------------------------------------------------------------

    def _on_key_pressed(
        self,
        _ctrl: Gtk.EventControllerKey,
        keyval: int,
        _keycode: int,
        state: Gdk.ModifierType,
    ) -> bool:
        ctrl = bool(state & Gdk.ModifierType.CONTROL_MASK)
        shift = bool(state & Gdk.ModifierType.SHIFT_MASK)
        alt = bool(state & Gdk.ModifierType.ALT_MASK)
        key = Gdk.keyval_to_lower(keyval)

        if keyval == Gdk.KEY_F1 and not ctrl and not alt:
            self._show_about_dialog()
            return True

        if keyval == Gdk.KEY_Escape:
            if self._active_popover is not None and self._active_popover.is_visible():
                self._active_popover.popdown()
                return True
            if self._active_stroke is not None:
                self._active_stroke = None
                self.canvas.queue_draw()
                return True
            if self._countdown_timer or self._capture_in_progress:
                self.cancel_capture()
                return True
            return False

        if alt and not ctrl:
            if self.window_mode == "compact":
                if key == Gdk.KEY_n and not (self._countdown_timer or self._capture_in_progress):
                    self.start_capture()
                    return True
                if key == Gdk.KEY_o:
                    self._show_options_dialog()
                    return True
            else:
                if key == Gdk.KEY_f:
                    self._show_file_menu(self.mb_file)
                    return True
                if key == Gdk.KEY_e:
                    self._show_edit_menu(self.mb_edit)
                    return True
                if key == Gdk.KEY_t:
                    self._show_tools_menu(self.mb_tools)
                    return True
                if key == Gdk.KEY_h:
                    self._show_help_menu(self.mb_help)
                    return True

        if ctrl and not alt:
            if key == Gdk.KEY_n:
                if not (self._countdown_timer or self._capture_in_progress):
                    self.start_capture()
                return True

            if key == Gdk.KEY_o:
                self._open_image_dialog()
                return True

            if key == Gdk.KEY_s:
                if self._base_surface is not None:
                    self.save_snip_dialog()
                return True

            if key == Gdk.KEY_p:
                if self._base_surface is not None:
                    self.print_snip()
                return True

            if key == Gdk.KEY_c:
                if self._base_surface is not None:
                    self.copy_to_clipboard(show_toast=True)
                return True

            if shift and key == Gdk.KEY_z:
                if self._base_surface is not None:
                    self._active_stroke = None
                    self.redo()
                return True

            if key == Gdk.KEY_z:
                if self._base_surface is not None:
                    self._active_stroke = None
                    self.undo()
                return True

            if key == Gdk.KEY_y:
                if self._base_surface is not None:
                    self._active_stroke = None
                    self.redo()
                return True

            if key == Gdk.KEY_q:
                self.close()
                return True

        if not ctrl and not alt and self.window_mode == "editor" and self._base_surface is not None:
            if keyval == Gdk.KEY_1:
                self._set_active_tool("pen")
                return True
            if keyval == Gdk.KEY_2:
                self._set_active_tool("highlighter")
                return True
            if keyval == Gdk.KEY_3:
                self._set_active_tool("eraser")
                return True
            if keyval == Gdk.KEY_4:
                self._set_active_tool("rect")
                return True
            if keyval == Gdk.KEY_5:
                self._set_active_tool("arrow")
                return True

        return False

    def _show_toast(self, message: str, duration_ms: int = 2300) -> None:
        if self._toast_timer:
            try:
                GLib.source_remove(self._toast_timer)
            except Exception:
                pass
            self._toast_timer = 0
        self.toast_lbl.set_text(message)
        self.toast_lbl.set_visible(True)

        def _hide() -> bool:
            self._toast_timer = 0
            self.toast_lbl.set_visible(False)
            return False

        self._toast_timer = GLib.timeout_add(duration_ms, _hide)

    def _on_close_request(self, *_args) -> bool:
        if not self.__dict__.get("_force_closing", False):
            def _finish_close() -> None:
                self._force_closing = True
                self._dirty_snip = False
                self.close()

            if self._confirm_discard_unsaved_snip(_finish_close):
                return True

        self._cancel_countdown_only()
        if self._capture_delay_timer:
            try:
                GLib.source_remove(self._capture_delay_timer)
            except Exception:
                pass
            self._capture_delay_timer = 0
        if self._toast_timer:
            try:
                GLib.source_remove(self._toast_timer)
            except Exception:
                pass
            self._toast_timer = 0
        if self._crop_overlay is not None:
            try:
                self._crop_overlay._finished = True
                self._crop_overlay.close()
            except Exception:
                pass
            self._crop_overlay = None
        self._abort_portal_request()
        self._close_popover()
        if hasattr(self, "editor_menu_ctrl"):
            self.editor_menu_ctrl.close_all()
        self._ink_cache_surface = None
        self._ink_cache_dirty = True
        if self.gsettings is not None and self._lang_sig_id:
            try:
                self.gsettings.disconnect(self._lang_sig_id)
            except Exception:
                pass
            self._lang_sig_id = 0
        return False

    # ------------------------------------------------------------------
    # I18n, Status Readouts & Control Sensitivity Sync
    # ------------------------------------------------------------------

    def _format_delay_label(self, sec: int) -> str:
        t = self.i18n.t
        if sec == 0:
            return t("delay.0")
        if sec == 1:
            return t("delay.1")
        return t("delay.n", sec=sec)

    def _set_compact_status(
        self,
        key: str,
        kwargs: dict[str, Any] | None = None,
        style: str = "",
    ) -> None:
        self._compact_status_key = key
        self._compact_status_kwargs = kwargs or {}
        self._compact_status_style = style
        self._update_compact_labels()

    def _update_compact_labels(self) -> None:
        t = self.i18n.t
        if self.delay_seconds > 0:
            self.lbl_compact_delay.set_text(t("tb.delay_val", sec=self.delay_seconds))
        else:
            self.lbl_compact_delay.set_text(t("tb.delay"))

        self.lbl_instruction.set_text(t(self._compact_status_key, **self._compact_status_kwargs))
        for cls in ("countdown", "warn"):
            self.lbl_instruction.remove_css_class(cls)
        if self._compact_status_style:
            self.lbl_instruction.add_css_class(self._compact_status_style)

        mode_summary = t(
            "instr.mode_line",
            mode=t(f"mode.{self.capture_mode}"),
            delay=self._format_delay_label(self.delay_seconds),
        )
        self.btn_compact_new_arrow.set_tooltip_text(f"{t('tip.new_mode')} — {mode_summary}")
        self.btn_compact_delay.set_tooltip_text(f"{t('tip.delay')} — {mode_summary}")

    def _update_window_title(self) -> None:
        t = self.i18n.t
        dirty = "*" if (self.__dict__.get("_dirty_snip", False) and self._base_surface is not None) else ""
        if self.window_mode == "editor" and self._source_path is not None:
            self.set_aero_title(f"{dirty}{self._source_path.name} - {t('app.title')}")
        elif self.window_mode == "editor" and dirty:
            self.set_aero_title(f"{dirty}{t('app.title')}")
        else:
            self.set_aero_title(t("app.title"))

    def _update_editor_status(self) -> None:
        t = self.i18n.t
        if self._base_surface is None:
            self.sb_dims.set_text(t("status.no_img"))
        else:
            self.sb_dims.set_text(f"{self._img_w} × {self._img_h} px")

        if self.active_tool == "highlighter":
            tool_txt = t("status.tool_hl")
        elif self.active_tool == "eraser":
            tool_txt = t("status.tool_eraser")
        elif self.active_tool == "rect":
            tool_txt = t(
                "status.tool_rect",
                color=self._current_pen_color_label(),
                w=self.pen_width,
            )
        elif self.active_tool == "arrow":
            tool_txt = t(
                "status.tool_arrow",
                color=self._current_pen_color_label(),
                w=self.pen_width,
            )
        else:
            base_pen = t(
                "status.tool_pen",
                color=self._current_pen_color_label(),
                w=self.pen_width,
            )
            tip_key = self.__dict__.get("pen_tip", "round")
            tool_txt = f"{base_pen} · {t(f'pen.tip_{tip_key}')}"
        self.sb_tool.set_text(tool_txt)
        self.sb_strokes.set_text(t("status.strokes", n=len(self.strokes)))

    def _sync_ui_state(self) -> None:
        has_img = self._base_surface is not None
        busy = self._countdown_timer != 0 or self._capture_in_progress

        self.btn_compact_new.set_sensitive(not busy)
        self.btn_compact_new_arrow.set_sensitive(not busy)
        self.btn_compact_delay.set_sensitive(not busy)
        self.btn_compact_cancel.set_sensitive(busy)

        self.btn_ed_new.set_sensitive(not busy)
        self.btn_ed_new_arrow.set_sensitive(not busy)
        self.btn_save.set_sensitive(has_img)
        self.btn_copy.set_sensitive(has_img)
        self.btn_send_email.set_sensitive(has_img)
        self.btn_print.set_sensitive(has_img)
        self.btn_tool_pen.set_sensitive(has_img)
        self.btn_pen_arrow.set_sensitive(has_img)
        self.btn_tool_rect.set_sensitive(has_img)
        self.btn_tool_arrow.set_sensitive(has_img)
        self.btn_tool_hl.set_sensitive(has_img)
        self.btn_tool_eraser.set_sensitive(has_img)
        self.btn_color_picker.set_sensitive(has_img)
        self.btn_undo.set_sensitive(bool(self._undo_stack))
        self.btn_redo.set_sensitive(bool(self._redo_stack))

        self.empty_editor_card.set_visible(not has_img)

    def _apply_i18n(self) -> None:
        t = self.i18n.t

        # Compact toolbar
        self.lbl_compact_new.set_text(t("tb.new"))
        self.lbl_compact_cancel.set_text(t("tb.cancel"))
        self.lbl_compact_options.set_text(t("tb.options"))
        self.btn_compact_new.set_tooltip_text(t("tip.new"))
        self.btn_compact_new_arrow.set_tooltip_text(t("tip.new_mode"))
        self.btn_compact_delay.set_tooltip_text(t("tip.delay"))
        self.btn_compact_cancel.set_tooltip_text(t("tip.cancel"))
        self.btn_compact_options.set_tooltip_text(t("tip.options"))
        self.btn_compact_help.set_tooltip_text(t("tip.help"))

        # Editor menubar
        self.mb_file.set_label(t("menu.file"))
        self.mb_edit.set_label(t("menu.edit"))
        self.mb_tools.set_label(t("menu.tools"))
        self.mb_help.set_label(t("menu.help"))

        # Editor toolbar
        self.lbl_ed_new.set_text(t("tb.new"))
        self.lbl_save.set_text(t("tb.save"))
        self.lbl_copy.set_text(t("tb.copy"))
        self.lbl_pen.set_text(t("tb.pen"))
        self.lbl_rect.set_text(t("tb.rect"))
        self.lbl_arrow.set_text(t("tb.arrow"))
        self.lbl_hl.set_text(t("tb.highlighter"))
        self.lbl_eraser.set_text(t("tb.eraser"))
        self.lbl_undo.set_text(t("tb.undo"))
        self.lbl_redo.set_text(t("tb.redo"))

        self.btn_ed_new.set_tooltip_text(t("tip.new"))
        self.btn_ed_new_arrow.set_tooltip_text(t("tip.new_mode"))
        self.btn_save.set_tooltip_text(t("tip.save"))
        self.btn_copy.set_tooltip_text(t("tip.copy"))
        self.btn_send_email.set_tooltip_text(t("tip.send_email"))
        self.btn_print.set_tooltip_text(t("tip.print"))
        self.btn_tool_pen.set_tooltip_text(t("tip.pen"))
        self.btn_pen_arrow.set_tooltip_text(t("tip.pen_menu"))
        self.btn_tool_rect.set_tooltip_text(t("tip.rect"))
        self.btn_tool_arrow.set_tooltip_text(t("tip.arrow"))
        self.btn_tool_hl.set_tooltip_text(t("tip.highlighter"))
        self.btn_tool_eraser.set_tooltip_text(t("tip.eraser"))
        self.btn_color_picker.set_tooltip_text(t("tip.color"))
        self.btn_undo.set_tooltip_text(t("tip.undo"))
        self.btn_redo.set_tooltip_text(t("tip.redo"))

        # Editor empty state
        self.lbl_empty_title.set_text(t("editor.empty_title"))
        self.lbl_empty_sub.set_text(t("editor.empty_sub"))
        self.btn_empty_capture.set_label(t("editor.empty_capture"))
        self.btn_empty_open.set_label(t("editor.empty_open"))

        self._update_compact_labels()
        self._update_window_title()
        self._update_editor_status()

    def _on_lang_changed(self, *_args) -> None:
        self.i18n.refresh()
        self._apply_i18n()


# ---------------------------------------------------------------------------
# GTK4 Application Entry Point (HANDLES_COMMAND_LINE)
# ---------------------------------------------------------------------------


class Aero7SnippingApp(Gtk.Application):
    def __init__(self) -> None:
        super().__init__(
            application_id=APP_ID,
            flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE,
        )

    def _resolve_arg_path(self, command_line: Gio.ApplicationCommandLine, raw: str) -> Path:
        try:
            gf = command_line.create_file_for_arg(raw)
            local_p = gf.get_path()
            if local_p:
                return Path(local_p)
        except Exception:
            pass
        return Path(raw).expanduser()

    def do_activate(self) -> None:
        existing = self.get_windows()
        if existing:
            existing[0].present()
            return
        win = Aero7SnippingWindow(self)
        win.present()

    def do_command_line(self, command_line: Gio.ApplicationCommandLine) -> int:
        argv = command_line.get_arguments()[1:]
        open_path: Path | None = None
        requested_mode: str | None = None
        requested_dialog: str | None = None

        i = 0
        while i < len(argv):
            arg = argv[i]
            if arg.startswith("--open="):
                val = arg.split("=", 1)[1].strip()
                if val:
                    open_path = self._resolve_arg_path(command_line, val)
            elif arg == "--open" and i + 1 < len(argv):
                i += 1
                open_path = self._resolve_arg_path(command_line, argv[i])
            elif arg.startswith("--mode="):
                mval = arg.split("=", 1)[1].strip().lower()
                if mval in ("compact", "editor"):
                    requested_mode = mval
            elif arg == "--mode" and i + 1 < len(argv):
                i += 1
                mval = argv[i].strip().lower()
                if mval in ("compact", "editor"):
                    requested_mode = mval
            elif arg.startswith("--dialog="):
                dval = arg.split("=", 1)[1].strip().lower()
                if dval in ("options", "about"):
                    requested_dialog = dval
            elif arg == "--dialog" and i + 1 < len(argv):
                i += 1
                dval = argv[i].strip().lower()
                if dval in ("options", "about"):
                    requested_dialog = dval
            elif not arg.startswith("-"):
                open_path = self._resolve_arg_path(command_line, arg)
            i += 1

        existing = [w for w in self.get_windows() if isinstance(w, Aero7SnippingWindow)]
        if existing:
            win = existing[0]
            if open_path is not None:
                win.open_image_file(open_path)
            elif requested_mode in ("compact", "editor"):
                win._apply_window_mode(requested_mode, resize=True)
            win.present()
            if requested_dialog == "options":
                GLib.idle_add(win._show_options_dialog)
            elif requested_dialog == "about":
                GLib.idle_add(win._show_about_dialog)
            return 0

        win = Aero7SnippingWindow(
            self,
            initial_path=open_path,
            initial_mode=requested_mode,
        )
        win.present()
        if requested_dialog == "options":
            GLib.idle_add(win._show_options_dialog)
        elif requested_dialog == "about":
            GLib.idle_add(win._show_about_dialog)
        return 0


def main() -> int:
    app = Aero7SnippingApp()
    return app.run(sys.argv)


if __name__ == "__main__":
    raise SystemExit(main())
