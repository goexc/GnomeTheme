#!/usr/bin/env python3
"""
Aero7 Photo Viewer - 1:1 Native GTK4 Windows 7 Ultimate Photo Viewer for AlmaLinux 10

Features:
  - Authentic Aero7AppWindow 4-sided crystal glass frame + 36px titlebar (ADR-0003 Win7 125%)
  - 36px Windows 7 Ice-Blue Gloss Command Bar (File, Open, Rotate, Info, Slideshow, Help)
  - Soft-ice-blue (#eef3fa) high-quality Cairo photo canvas supporting PNG, JPEG, WebP,
    GIF, BMP, SVG, TIFF, ICO with Win7 drop shadow, EXIF auto-orientation, fit-to-window,
    cursor-centered mouse-wheel zoom (10%-800%), click-and-drag panning, real 90° rotation,
    and automatic natural-sorted sibling folder browsing
  - Iconic 54px Windows 7 bottom floating frosted-glass control capsule with protruding
    44x44 crystal-blue circular Play Slideshow orb, vertical Win7 zoom slider popover
    (10%-400% + Actual Size 1:1 + Fit to Window), Prev/Next, Rotate CCW/CW, Delete to Trash
  - Fullscreen dark (#080c12) Slideshow Mode with 3.5s auto-advance, smooth cross-fade,
    auto-hiding dark glass HUD, and Escape exit
  - Live 5-language support (en, zh-CN, zh-TW, ja, ko) synced to Aero7 GSettings
"""

from __future__ import annotations

import datetime
import io
import math
import os
import random
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import cairo
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gio", "2.0")
gi.require_version("GdkPixbuf", "2.0")

from gi.repository import Gdk, GdkPixbuf, Gio, GLib, GObject, Gtk, Pango  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from common.aero7_pixbuf import pixbuf_to_cairo_surface  # noqa: E402
from common.aero7_window import (  # noqa: E402
    Aero7AppWindow,
    Aero7DialogWindow,
    Aero7PropertySheetDialog,
    BaseI18n,
    Win32MenuBarController,
    Win32MenuPopover,
    make_color_icon,
    open_file_dialog,
    save_file_dialog,
    show_aero7_confirm_dialog,
)

APP_ID = "org.aero7.PhotoViewer"
MIN_ZOOM = 0.10
MAX_ZOOM = 16.00
SLIDER_MIN_PCT = 10.0
SLIDER_MAX_PCT = 1600.0


def slider_pos_to_zoom_pct(pos: float) -> float:
    """
    Windows 7 Photo Viewer piecewise logarithmic vertical zoom slider mapping:
      0.0 -> 10%, 0.5 -> 100%, 1.0 -> 1600%.
    """
    p = max(0.0, min(1.0, float(pos)))
    if p <= 0.5:
        return SLIDER_MIN_PCT * (10.0 ** (p / 0.5))
    return 100.0 * (16.0 ** ((p - 0.5) / 0.5))


def zoom_pct_to_slider_pos(pct: float) -> float:
    """Inverse of `slider_pos_to_zoom_pct`: maps 10%..1600% to 0.0..1.0 with 100% at 0.5."""
    v = max(SLIDER_MIN_PCT, min(SLIDER_MAX_PCT, float(pct)))
    if v <= 100.0:
        return 0.5 * math.log(v / SLIDER_MIN_PCT, 10.0)
    return 0.5 + 0.5 * math.log(v / 100.0, 16.0)
SLIDESHOW_INTERVAL_MS = 3500
SLIDESHOW_SPEED_SLOW_MS = 6000
SLIDESHOW_SPEED_MEDIUM_MS = 3500
SLIDESHOW_SPEED_FAST_MS = 1500
FADE_STEPS = 10
FADE_FRAME_MS = 16
HUD_HIDE_MS = 2600
PRELOAD_RADIUS = 2
PRELOAD_CACHE_MAX = 7
PRELOAD_MAX_BYTES = 64 * 1024 * 1024
PRELOAD_MAX_DECODED_BYTES = 256 * 1024 * 1024
PRELOAD_SINGLE_MAX_DECODED_BYTES = 128 * 1024 * 1024
CROP_HANDLE_RADIUS = 7.0
CROP_MIN_PX = 4

IMAGE_EXTENSIONS = {
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".gif",
    ".bmp",
    ".svg",
    ".svgz",
    ".tif",
    ".tiff",
    ".ico",
    ".avif",
    ".jxl",
}

FORMAT_LABELS = {
    ".png": "PNG",
    ".jpg": "JPEG",
    ".jpeg": "JPEG",
    ".webp": "WebP",
    ".gif": "GIF",
    ".bmp": "BMP",
    ".svg": "SVG",
    ".svgz": "SVG",
    ".tif": "TIFF",
    ".tiff": "TIFF",
    ".ico": "ICO",
    ".avif": "AVIF",
    ".jxl": "JPEG XL",
}

STRINGS: dict[str, dict[str, str]] = {
    "en": {
        "app.title": "Windows Photo Viewer",
        "cmd.file": "File ▾",
        "cmd.open": "Open ▾",
        "cmd.rot_ccw": "Rotate Left",
        "cmd.rot_cw": "Rotate Right",
        "cmd.crop": "Crop",
        "cmd.print": "Print ▾",
        "cmd.info": "Info",
        "cmd.slideshow": "Slideshow",
        "menu.open_file": "Open...",
        "menu.open_folder": "Open containing folder",
        "menu.copy_image": "Copy",
        "menu.copy_path": "Copy image path",
        "menu.set_wallpaper": "Set as desktop background",
        "menu.crop": "Crop & Save As...",
        "menu.print": "Print...",
        "menu.page_setup": "Page Setup...",
        "menu.save_rotated": "Save rotated copy...",
        "menu.save_copy": "Save a Copy...",
        "menu.delete": "Delete",
        "menu.properties": "Properties",
        "menu.exit": "Exit",
        "menu.open_default": "Default application",
        "menu.open_gimp": "GIMP",
        "menu.open_explorer": "Aero7 Explorer",
        "menu.zoom_in": "Zoom In",
        "menu.zoom_out": "Zoom Out",
        "menu.actual_size": "Actual Size (1:1)",
        "menu.fit_window": "Fit to Window",
        "menu.prev": "Previous",
        "menu.next": "Next",
        "menu.rot_ccw": "Rotate Counter-Clockwise",
        "menu.rot_cw": "Rotate Clockwise",
        "menu.slideshow": "Play Slideshow",
        "ss.pause": "Pause",
        "ss.resume": "Play",
        "ss.speed": "Slide Show Speed",
        "ss.speed_slow": "Slow (6s)",
        "ss.speed_medium": "Medium (3.5s)",
        "ss.speed_fast": "Fast (1.5s)",
        "ss.shuffle": "Shuffle",
        "ss.loop": "Loop",
        "ss.exit": "Exit",
        "tip.zoom": "Change image size (Mouse Wheel / + / -)",
        "tip.actual": "Actual Size (1:1)",
        "tip.fit": "Fit to Window (0)",
        "tip.prev": "Previous (Left Arrow)",
        "tip.next": "Next (Right Arrow)",
        "tip.play": "Play Slideshow (F11)",
        "tip.pause": "Pause Slideshow (Space)",
        "tip.resume": "Resume Slideshow (Space)",
        "tip.exit_slideshow": "Exit Slideshow (Esc)",
        "tip.rot_ccw": "Rotate Counter-Clockwise (Ctrl+,)",
        "tip.rot_cw": "Rotate Clockwise (Ctrl+.)",
        "tip.crop": "Non-destructive Crop & Save As (Ctrl+Shift+X)",
        "tip.print": "Print current image (Ctrl+P)",
        "tip.delete": "Delete to Trash (Del)",
        "tip.help": "About & Keyboard Shortcuts",
        "crop.hint": "Drag on photo to adjust crop box · Enter to export · Esc to cancel",
        "crop.size": "Crop: {w} × {h} px",
        "crop.reset": "Reset",
        "crop.save_as": "Save Cropped As...",
        "crop.cancel": "Cancel",
        "empty.title": "Windows Photo Viewer",
        "empty.subtitle": "Open an image to view, zoom, rotate, or play a slideshow.",
        "empty.open_btn": "Open Image...",
        "status.ready": "No image open",
        "dlg.open_title": "Open Image",
        "dlg.save_title": "Save Rotated Copy",
        "dlg.crop_save_title": "Save Cropped Image As",
        "filter.images": "Image Files (PNG, JPEG, WebP, GIF, BMP, SVG)",
        "filter.export_png": "PNG Image (*.png)",
        "filter.export_jpeg": "JPEG Image (*.jpg, *.jpeg)",
        "filter.export_webp": "WebP Image (*.webp)",
        "filter.all": "All Files",
        "info.title": "Image Information",
        "info.filename": "File name:",
        "info.folder": "Folder:",
        "info.dimensions": "Dimensions:",
        "info.format": "Format:",
        "info.size": "File size:",
        "info.modified": "Date modified:",
        "info.rotation": "Rotation:",
        "info.zoom": "Zoom:",
        "info.path": "Full path:",
        "info.more_props": "Properties...",
        "exif.section": "Camera & EXIF",
        "exif.make": "Camera maker:",
        "exif.model": "Camera model:",
        "exif.date_taken": "Date taken:",
        "exif.exposure": "Exposure time:",
        "exif.fnumber": "F-stop:",
        "exif.iso": "ISO speed:",
        "exif.focal_length": "Focal length:",
        "dlg.props_title": "{name} Properties",
        "dlg.delete_title": "Delete File",
        "dlg.delete_body": "Are you sure you want to move \"{name}\" to the Trash?",
        "dlg.delete_btn": "Move to Trash",
        "dlg.perm_delete_title": "Delete File Permanently",
        "dlg.perm_delete_body": "Are you sure you want to permanently delete \"{name}\"?\nThis action cannot be undone.",
        "dlg.perm_delete_btn": "Delete Permanently",
        "dlg.rot_unsaved_title": "Unsaved Rotation",
        "dlg.rot_unsaved_heading": "Do you want to save the rotated copy of \"{name}\"?",
        "dlg.rot_unsaved_body": "This image has been rotated by {deg}°. Your rotation will be lost if you don't save a copy.",
        "dlg.rot_save": "Save Copy...",
        "dlg.rot_discard": "Don't Save",
        "dlg.cancel": "Cancel",
        "dlg.ok": "OK",
        "dlg.about_title": "About Windows Photo Viewer",
        "dlg.about_body": (
            "Aero7 Photo Viewer (Windows 7 Ultimate Edition)\n"
            "Native GTK4 + Cairo photo viewer for AlmaLinux 10.\n\n"
            "Shortcuts:\n"
            "  Left / Right — Previous / Next photo\n"
            "  Mouse Wheel / Ctrl++ / Ctrl+- — Zoom (10%–800%)\n"
            "  Ctrl+0 / 1 — Fit to Window / Actual Size (1:1)\n"
            "  Ctrl+, / Ctrl+. — Rotate Left / Right   ·   Ctrl+S — Save Copy\n"
            "  Ctrl+C — Copy Image   ·   Ctrl+Shift+X — Crop   ·   Ctrl+P — Print\n"
            "  F11 — Slideshow   ·   Del / Shift+Del — Trash / Permanent Delete"
        ),
        "toast.copied": "Copied image path to clipboard",
        "toast.copied_image": "Copied image to clipboard",
        "toast.wallpaper_set": "Set \"{name}\" as desktop background",
        "toast.saved": "Saved rotated copy: {name}",
        "toast.crop_saved": "Saved cropped image: {name}",
        "toast.printed": "Sent \"{name}\" to printer",
        "toast.trashed": "Moved \"{name}\" to Trash",
        "toast.perm_deleted": "Permanently deleted \"{name}\"",
        "toast.no_gimp": "GIMP is not installed on this system",
        "toast.no_images": "No supported images found in folder",
        "err.load_failed": "Windows Photo Viewer can't open this picture:\n{name}\n{detail}",
        "err.trash_failed": "Could not move file to Trash: {detail}",
        "err.perm_delete_failed": "Could not permanently delete file: {detail}",
        "err.save_failed": "Could not save rotated copy: {detail}",
        "err.copy_failed": "Could not copy image to clipboard: {detail}",
        "err.wallpaper_failed": "Could not set desktop background: {detail}",
        "err.crop_too_small": "Selected crop region is too small",
        "err.crop_save_failed": "Could not save cropped image: {detail}",
        "err.webp_unsupported": "WebP export requires gdk-pixbuf WebP support or cwebp/ffmpeg",
        "err.print_failed": "Could not print image: {detail}",
        "err.open_failed": "Could not launch application: {detail}",
        "page.indicator": "Page {cur} / {total}",
        "page.prev": "Previous Page (Ctrl+Page Up)",
        "page.next": "Next Page (Ctrl+Page Down)",
        "print.title": "Print Pictures",
        "print.layout_heading": "Choose a print layout:",
        "print.layout.full_page": "Full page photo",
        "print.layout.10x15": "10 x 15 cm (2)",
        "print.layout.13x18": "13 x 18 cm (2)",
        "print.layout.wallet": "Wallet (9)",
        "print.layout.contact_sheet": "Contact sheet (35)",
        "print.fit_frame": "Fit picture to frame",
        "print.copies": "Copies of each picture:",
        "print.btn_print": "Print",
        "print.btn_page_setup": "Options...",
        "print.preview_caption": "{layout} ({count} per page)",
    },
    "zh-CN": {
        "app.title": "Windows 照片查看器",
        "cmd.file": "文件(F) ▾",
        "cmd.open": "打开(O) ▾",
        "cmd.rot_ccw": "向左旋转",
        "cmd.rot_cw": "向右旋转",
        "cmd.crop": "裁剪(C)",
        "cmd.print": "打印(P) ▾",
        "cmd.info": "信息(I)",
        "cmd.slideshow": "幻灯片放映",
        "menu.open_file": "打开...",
        "menu.open_folder": "打开所在文件夹",
        "menu.copy_image": "复制",
        "menu.copy_path": "复制图片路径",
        "menu.set_wallpaper": "设为桌面背景",
        "menu.crop": "裁剪并另存为...",
        "menu.print": "打印...",
        "menu.page_setup": "页面设置...",
        "menu.save_rotated": "保存旋转后的副本...",
        "menu.save_copy": "保存副本...",
        "menu.delete": "删除",
        "menu.properties": "属性",
        "menu.exit": "退出",
        "menu.open_default": "默认应用程序",
        "menu.open_gimp": "GIMP",
        "menu.open_explorer": "Aero7 资源管理器",
        "menu.zoom_in": "放大",
        "menu.zoom_out": "缩小",
        "menu.actual_size": "实际大小 (1:1)",
        "menu.fit_window": "适应窗口",
        "menu.prev": "上一张",
        "menu.next": "下一张",
        "menu.rot_ccw": "逆时针旋转",
        "menu.rot_cw": "顺时针旋转",
        "menu.slideshow": "播放幻灯片",
        "ss.pause": "暂停",
        "ss.resume": "播放",
        "ss.speed": "幻灯片放映速度",
        "ss.speed_slow": "慢 (6 秒)",
        "ss.speed_medium": "中 (3.5 秒)",
        "ss.speed_fast": "快 (1.5 秒)",
        "ss.shuffle": "无序播放",
        "ss.loop": "循环播放",
        "ss.exit": "退出",
        "tip.zoom": "更改图像大小 (滚轮 / + / -)",
        "tip.actual": "实际大小 (1:1)",
        "tip.fit": "适应窗口 (0)",
        "tip.prev": "上一张 (左方向键)",
        "tip.next": "下一张 (右方向键)",
        "tip.play": "播放幻灯片 (F11)",
        "tip.pause": "暂停幻灯片 (空格)",
        "tip.resume": "继续幻灯片 (空格)",
        "tip.exit_slideshow": "退出幻灯片 (Esc)",
        "tip.rot_ccw": "逆时针旋转 (Ctrl+,)",
        "tip.rot_cw": "顺时针旋转 (Ctrl+.)",
        "tip.crop": "非破坏性裁剪并另存为 (Ctrl+Shift+X)",
        "tip.print": "打印当前图片 (Ctrl+P)",
        "tip.delete": "移至回收站 (Del)",
        "tip.help": "关于与快捷键",
        "crop.hint": "在图片上拖拽调整裁剪框 · Enter 导出 · Esc 取消",
        "crop.size": "裁剪区域: {w} × {h} px",
        "crop.reset": "重置选区",
        "crop.save_as": "裁剪并另存为...",
        "crop.cancel": "取消",
        "empty.title": "Windows 照片查看器",
        "empty.subtitle": "打开图片以查看、缩放、旋转或播放幻灯片。",
        "empty.open_btn": "打开图片...",
        "status.ready": "未打开图片",
        "dlg.open_title": "打开图片",
        "dlg.save_title": "保存旋转后的副本",
        "dlg.crop_save_title": "裁剪并另存为",
        "filter.images": "图像文件 (PNG, JPEG, WebP, GIF, BMP, SVG)",
        "filter.export_png": "PNG 图像 (*.png)",
        "filter.export_jpeg": "JPEG 图像 (*.jpg, *.jpeg)",
        "filter.export_webp": "WebP 图像 (*.webp)",
        "filter.all": "所有文件",
        "info.title": "图像信息",
        "info.filename": "文件名:",
        "info.folder": "文件夹:",
        "info.dimensions": "尺寸:",
        "info.format": "格式:",
        "info.size": "文件大小:",
        "info.modified": "修改日期:",
        "info.rotation": "旋转角度:",
        "info.zoom": "缩放比例:",
        "info.path": "完整路径:",
        "info.more_props": "属性...",
        "exif.section": "相机与 EXIF 信息",
        "exif.make": "照相机制造商:",
        "exif.model": "照相机型号:",
        "exif.date_taken": "拍摄日期:",
        "exif.exposure": "曝光时间:",
        "exif.fnumber": "光圈值:",
        "exif.iso": "ISO 速度:",
        "exif.focal_length": "焦距:",
        "dlg.props_title": "{name} 属性",
        "dlg.delete_title": "删除文件",
        "dlg.delete_body": "确定要将“{name}”移至回收站吗？",
        "dlg.delete_btn": "移至回收站",
        "dlg.perm_delete_title": "永久删除文件",
        "dlg.perm_delete_body": "确定要永久删除“{name}”吗？\n此操作无法撤销。",
        "dlg.perm_delete_btn": "永久删除",
        "dlg.rot_unsaved_title": "未保存的旋转更改",
        "dlg.rot_unsaved_heading": "是否要保存“{name}”旋转后的副本？",
        "dlg.rot_unsaved_body": "此图片已旋转 {deg}°。如果不保存副本，当前的旋转更改将会丢失。",
        "dlg.rot_save": "保存副本...",
        "dlg.rot_discard": "不保存",
        "dlg.cancel": "取消",
        "dlg.ok": "确定",
        "dlg.about_title": "关于 Windows 照片查看器",
        "dlg.about_body": (
            "Aero7 照片查看器（Windows 7 旗舰版风格）\n"
            "面向 AlmaLinux 10 的原生 GTK4 + Cairo 照片查看器。\n\n"
            "快捷键:\n"
            "  ← / → — 上一张 / 下一张\n"
            "  滚轮 / Ctrl++ / Ctrl+- — 缩放 (10%–800%)\n"
            "  Ctrl+0 / 1 — 适应窗口 / 实际大小 (1:1)\n"
            "  Ctrl+, / Ctrl+. — 向左 / 向右旋转   ·   Ctrl+S — 保存副本\n"
            "  Ctrl+C — 复制图片   ·   Ctrl+Shift+X — 裁剪   ·   Ctrl+P — 打印\n"
            "  F11 — 幻灯片放映   ·   Del / Shift+Del — 回收站 / 永久删除"
        ),
        "toast.copied": "已复制图片路径到剪贴板",
        "toast.copied_image": "已复制图片到剪贴板",
        "toast.wallpaper_set": "已将“{name}”设为桌面背景",
        "toast.saved": "已保存旋转后的副本: {name}",
        "toast.crop_saved": "已保存裁剪图片: {name}",
        "toast.printed": "已发送“{name}”至打印机",
        "toast.trashed": "已将“{name}”移至回收站",
        "toast.perm_deleted": "已永久删除“{name}”",
        "toast.no_gimp": "当前系统未安装 GIMP",
        "toast.no_images": "该文件夹中没有受支持的图片",
        "err.load_failed": "Windows 照片查看器无法打开此图片:\n{name}\n{detail}",
        "err.trash_failed": "无法移至回收站: {detail}",
        "err.perm_delete_failed": "无法永久删除文件: {detail}",
        "err.save_failed": "无法保存旋转后的副本: {detail}",
        "err.copy_failed": "无法复制图片到剪贴板: {detail}",
        "err.wallpaper_failed": "无法设置桌面背景: {detail}",
        "err.crop_too_small": "所选裁剪区域过小",
        "err.crop_save_failed": "无法保存裁剪图片: {detail}",
        "err.webp_unsupported": "当前环境缺少 WebP 编码支持（需 gdk-pixbuf WebP 模块或 cwebp/ffmpeg）",
        "err.print_failed": "无法打印图片: {detail}",
        "err.open_failed": "无法启动应用程序: {detail}",
        "page.indicator": "第 {cur} / {total} 页",
        "page.prev": "上一页 (Ctrl+Page Up)",
        "page.next": "下一页 (Ctrl+Page Down)",
        "print.title": "打印图片",
        "print.layout_heading": "选择打印布局:",
        "print.layout.full_page": "整页照片",
        "print.layout.10x15": "10 x 15 厘米 (2)",
        "print.layout.13x18": "13 x 18 厘米 (2)",
        "print.layout.wallet": "钱包大小 (9)",
        "print.layout.contact_sheet": "缩略图印样 (35)",
        "print.fit_frame": "适应边框打印",
        "print.copies": "每张图片份数:",
        "print.btn_print": "打印",
        "print.btn_page_setup": "选项...",
        "print.preview_caption": "{layout}（每页 {count} 张）",
    },
    "zh-TW": {
        "app.title": "Windows 相片檢視器",
        "cmd.file": "檔案(F) ▾",
        "cmd.open": "開啟(O) ▾",
        "cmd.rot_ccw": "向左旋轉",
        "cmd.rot_cw": "向右旋轉",
        "cmd.crop": "裁剪(C)",
        "cmd.print": "列印(P) ▾",
        "cmd.info": "資訊(I)",
        "cmd.slideshow": "投影片放映",
        "menu.open_file": "開啟...",
        "menu.open_folder": "開啟所在資料夾",
        "menu.copy_image": "複製",
        "menu.copy_path": "複製圖片路徑",
        "menu.set_wallpaper": "設成桌面背景",
        "menu.crop": "裁剪並另存新檔...",
        "menu.print": "列印...",
        "menu.page_setup": "設定列印格式...",
        "menu.save_rotated": "儲存旋轉後的複本...",
        "menu.save_copy": "儲存複本...",
        "menu.delete": "刪除",
        "menu.properties": "內容",
        "menu.exit": "結束",
        "menu.open_default": "預設應用程式",
        "menu.open_gimp": "GIMP",
        "menu.open_explorer": "Aero7 檔案總管",
        "menu.zoom_in": "放大",
        "menu.zoom_out": "縮小",
        "menu.actual_size": "實際大小 (1:1)",
        "menu.fit_window": "符合視窗",
        "menu.prev": "上一張",
        "menu.next": "下一張",
        "menu.rot_ccw": "逆時針旋轉",
        "menu.rot_cw": "順時針旋轉",
        "menu.slideshow": "播放投影片",
        "ss.pause": "暫停",
        "ss.resume": "播放",
        "ss.speed": "投影片放映速度",
        "ss.speed_slow": "慢 (6 秒)",
        "ss.speed_medium": "中 (3.5 秒)",
        "ss.speed_fast": "快 (1.5 秒)",
        "ss.shuffle": "隨機播放",
        "ss.loop": "循環播放",
        "ss.exit": "結束",
        "tip.zoom": "變更影像大小 (滾輪 / + / -)",
        "tip.actual": "實際大小 (1:1)",
        "tip.fit": "符合視窗 (0)",
        "tip.prev": "上一張 (左方向鍵)",
        "tip.next": "下一張 (右方向鍵)",
        "tip.play": "播放投影片 (F11)",
        "tip.pause": "暫停投影片 (空白鍵)",
        "tip.resume": "繼續投影片 (空白鍵)",
        "tip.exit_slideshow": "結束投影片 (Esc)",
        "tip.rot_ccw": "逆時針旋轉 (Ctrl+,)",
        "tip.rot_cw": "順時針旋轉 (Ctrl+.)",
        "tip.crop": "非破壞性裁剪並另存新檔 (Ctrl+Shift+X)",
        "tip.print": "列印目前圖片 (Ctrl+P)",
        "tip.delete": "移至資源回收筒 (Del)",
        "tip.help": "關於與快速鍵",
        "crop.hint": "在圖片上拖曳調整裁剪框 · Enter 匯出 · Esc 取消",
        "crop.size": "裁剪區域: {w} × {h} px",
        "crop.reset": "重設選取",
        "crop.save_as": "裁剪並另存新檔...",
        "crop.cancel": "取消",
        "empty.title": "Windows 相片檢視器",
        "empty.subtitle": "開啟圖片以檢視、縮放、旋轉或播放投影片。",
        "empty.open_btn": "開啟圖片...",
        "status.ready": "未開啟圖片",
        "dlg.open_title": "開啟圖片",
        "dlg.save_title": "儲存旋轉後的複本",
        "dlg.crop_save_title": "裁剪並另存新檔",
        "filter.images": "影像檔案 (PNG, JPEG, WebP, GIF, BMP, SVG)",
        "filter.export_png": "PNG 影像 (*.png)",
        "filter.export_jpeg": "JPEG 影像 (*.jpg, *.jpeg)",
        "filter.export_webp": "WebP 影像 (*.webp)",
        "filter.all": "所有檔案",
        "info.title": "影像資訊",
        "info.filename": "檔案名稱:",
        "info.folder": "資料夾:",
        "info.dimensions": "尺寸:",
        "info.format": "格式:",
        "info.size": "檔案大小:",
        "info.modified": "修改日期:",
        "info.rotation": "旋轉角度:",
        "info.zoom": "縮放比例:",
        "info.path": "完整路徑:",
        "info.more_props": "內容...",
        "exif.section": "相機與 EXIF 資訊",
        "exif.make": "相機製造商:",
        "exif.model": "相機型號:",
        "exif.date_taken": "拍攝日期:",
        "exif.exposure": "曝光時間:",
        "exif.fnumber": "光圈值:",
        "exif.iso": "ISO 速度:",
        "exif.focal_length": "焦距:",
        "dlg.props_title": "{name} 內容",
        "dlg.delete_title": "刪除檔案",
        "dlg.delete_body": "確定要將「{name}」移至資源回收筒嗎？",
        "dlg.delete_btn": "移至資源回收筒",
        "dlg.perm_delete_title": "永久刪除檔案",
        "dlg.perm_delete_body": "確定要永久刪除「{name}」嗎？\n此動作無法復原。",
        "dlg.perm_delete_btn": "永久刪除",
        "dlg.rot_unsaved_title": "未儲存的旋轉變更",
        "dlg.rot_unsaved_heading": "是否要儲存「{name}」旋轉後的複本？",
        "dlg.rot_unsaved_body": "此圖片已旋轉 {deg}°。如果不儲存複本，目前的旋轉變更將會遺失。",
        "dlg.rot_save": "儲存複本...",
        "dlg.rot_discard": "不儲存",
        "dlg.cancel": "取消",
        "dlg.ok": "確定",
        "dlg.about_title": "關於 Windows 相片檢視器",
        "dlg.about_body": (
            "Aero7 相片檢視器（Windows 7 旗艦版風格）\n"
            "專為 AlmaLinux 10 打造的原生 GTK4 + Cairo 相片檢視器。\n\n"
            "快速鍵:\n"
            "  ← / → — 上一張 / 下一張\n"
            "  滾輪 / Ctrl++ / Ctrl+- — 縮放 (10%–800%)\n"
            "  Ctrl+0 / 1 — 符合視窗 / 實際大小 (1:1)\n"
            "  Ctrl+, / Ctrl+. — 向左 / 向右旋轉   ·   Ctrl+S — 儲存複本\n"
            "  Ctrl+C — 複製圖片   ·   Ctrl+Shift+X — 裁剪   ·   Ctrl+P — 列印\n"
            "  F11 — 投影片放映   ·   Del / Shift+Del — 回收筒 / 永久刪除"
        ),
        "toast.copied": "已複製圖片路徑至剪貼簿",
        "toast.copied_image": "已複製圖片至剪貼簿",
        "toast.wallpaper_set": "已將「{name}」設成桌面背景",
        "toast.saved": "已儲存旋轉後的複本: {name}",
        "toast.crop_saved": "已儲存裁剪圖片: {name}",
        "toast.printed": "已將「{name}」送出至印表機",
        "toast.trashed": "已將「{name}」移至資源回收筒",
        "toast.perm_deleted": "已永久刪除「{name}」",
        "toast.no_gimp": "系統未安裝 GIMP",
        "toast.no_images": "此資料夾中找不到受支援的圖片",
        "err.load_failed": "Windows 相片檢視器無法開啟這張圖片:\n{name}\n{detail}",
        "err.trash_failed": "無法移至資源回收筒: {detail}",
        "err.perm_delete_failed": "無法永久刪除檔案: {detail}",
        "err.save_failed": "無法儲存旋轉後的複本: {detail}",
        "err.copy_failed": "無法複製圖片至剪貼簿: {detail}",
        "err.wallpaper_failed": "無法設定桌面背景: {detail}",
        "err.crop_too_small": "選取的裁剪區域過小",
        "err.crop_save_failed": "無法儲存裁剪圖片: {detail}",
        "err.webp_unsupported": "目前環境缺少 WebP 編碼支援（需 gdk-pixbuf WebP 模組或 cwebp/ffmpeg）",
        "err.print_failed": "無法列印圖片: {detail}",
        "err.open_failed": "無法啟動應用程式: {detail}",
        "page.indicator": "第 {cur} / {total} 頁",
        "page.prev": "上一頁 (Ctrl+Page Up)",
        "page.next": "下一頁 (Ctrl+Page Down)",
        "print.title": "列印圖片",
        "print.layout_heading": "選擇列印版面配置:",
        "print.layout.full_page": "整頁相片",
        "print.layout.10x15": "10 x 15 公分 (2)",
        "print.layout.13x18": "13 x 18 公分 (2)",
        "print.layout.wallet": "皮夾大小 (9)",
        "print.layout.contact_sheet": "縮圖目錄 (35)",
        "print.fit_frame": "符合框架大小",
        "print.copies": "每張圖片的份數:",
        "print.btn_print": "列印",
        "print.btn_page_setup": "選項...",
        "print.preview_caption": "{layout}（每頁 {count} 張）",
    },
    "ja": {
        "app.title": "Windows フォト ビューアー",
        "cmd.file": "ファイル(F) ▾",
        "cmd.open": "開く(O) ▾",
        "cmd.rot_ccw": "左に回転",
        "cmd.rot_cw": "右に回転",
        "cmd.crop": "トリミング(C)",
        "cmd.print": "印刷(P) ▾",
        "cmd.info": "情報(I)",
        "cmd.slideshow": "スライド ショー",
        "menu.open_file": "開く...",
        "menu.open_folder": "保存先のフォルダーを開く",
        "menu.copy_image": "コピー",
        "menu.copy_path": "画像のパスをコピー",
        "menu.set_wallpaper": "デスクトップの背景として設定",
        "menu.crop": "トリミングして保存...",
        "menu.print": "印刷...",
        "menu.page_setup": "ページ設定...",
        "menu.save_rotated": "回転したコピーを保存...",
        "menu.save_copy": "コピーを保存...",
        "menu.delete": "削除",
        "menu.properties": "プロパティ",
        "menu.exit": "終了",
        "menu.open_default": "既定のアプリ",
        "menu.open_gimp": "GIMP",
        "menu.open_explorer": "Aero7 エクスプローラー",
        "menu.zoom_in": "拡大",
        "menu.zoom_out": "縮小",
        "menu.actual_size": "実際のサイズ (1:1)",
        "menu.fit_window": "ウィンドウに合わせる",
        "menu.prev": "前へ",
        "menu.next": "次へ",
        "menu.rot_ccw": "反時計回りに回転",
        "menu.rot_cw": "時計回りに回転",
        "menu.slideshow": "スライド ショーの再生",
        "ss.pause": "一時停止",
        "ss.resume": "再生",
        "ss.speed": "スライド ショーの速度",
        "ss.speed_slow": "遅い (6 秒)",
        "ss.speed_medium": "普通 (3.5 秒)",
        "ss.speed_fast": "速い (1.5 秒)",
        "ss.shuffle": "シャッフル",
        "ss.loop": "繰り返し",
        "ss.exit": "終了",
        "tip.zoom": "画像のサイズを変更 (ホイール / + / -)",
        "tip.actual": "実際のサイズ (1:1)",
        "tip.fit": "ウィンドウに合わせる (0)",
        "tip.prev": "前へ (左矢印キー)",
        "tip.next": "次へ (右矢印キー)",
        "tip.play": "スライド ショーの再生 (F11)",
        "tip.pause": "スライド ショーを一時停止 (Space)",
        "tip.resume": "スライド ショーを再開 (Space)",
        "tip.exit_slideshow": "スライド ショーを終了 (Esc)",
        "tip.rot_ccw": "反時計回りに回転 (Ctrl+,)",
        "tip.rot_cw": "時計回りに回転 (Ctrl+.)",
        "tip.crop": "非破壊トリミングして保存 (Ctrl+Shift+X)",
        "tip.print": "現在の画像を印刷 (Ctrl+P)",
        "tip.delete": "ごみ箱へ移動 (Del)",
        "tip.help": "バージョン情報とショートカット",
        "crop.hint": "画像上でドラッグして範囲を調整 · Enter で保存 · Esc でキャンセル",
        "crop.size": "選択範囲: {w} × {h} px",
        "crop.reset": "リセット",
        "crop.save_as": "切り抜いて保存...",
        "crop.cancel": "キャンセル",
        "empty.title": "Windows フォト ビューアー",
        "empty.subtitle": "画像を開いて表示・拡大・回転・スライド ショーを行えます。",
        "empty.open_btn": "画像を開く...",
        "status.ready": "画像が開かれていません",
        "dlg.open_title": "画像を開く",
        "dlg.save_title": "回転したコピーを保存",
        "dlg.crop_save_title": "トリミングした画像を保存",
        "filter.images": "画像ファイル (PNG, JPEG, WebP, GIF, BMP, SVG)",
        "filter.export_png": "PNG 画像 (*.png)",
        "filter.export_jpeg": "JPEG 画像 (*.jpg, *.jpeg)",
        "filter.export_webp": "WebP 画像 (*.webp)",
        "filter.all": "すべてのファイル",
        "info.title": "画像情報",
        "info.filename": "ファイル名:",
        "info.folder": "フォルダー:",
        "info.dimensions": "大きさ:",
        "info.format": "形式:",
        "info.size": "サイズ:",
        "info.modified": "更新日時:",
        "info.rotation": "回転:",
        "info.zoom": "拡大率:",
        "info.path": "フル パス:",
        "info.more_props": "プロパティ...",
        "exif.section": "カメラと EXIF 情報",
        "exif.make": "カメラの製造元:",
        "exif.model": "カメラのモデル:",
        "exif.date_taken": "撮影日時:",
        "exif.exposure": "露出時間:",
        "exif.fnumber": "絞り値:",
        "exif.iso": "ISO 速度:",
        "exif.focal_length": "焦点距離:",
        "dlg.props_title": "{name} のプロパティ",
        "dlg.delete_title": "ファイルの削除",
        "dlg.delete_body": "「{name}」をごみ箱に移動しますか？",
        "dlg.delete_btn": "ごみ箱へ移動",
        "dlg.perm_delete_title": "ファイルの完全な削除",
        "dlg.perm_delete_body": "「{name}」を完全に削除しますか？\nこの操作は元に戻せません。",
        "dlg.perm_delete_btn": "完全に削除",
        "dlg.rot_unsaved_title": "未保存の回転変更",
        "dlg.rot_unsaved_heading": "「{name}」の回転したコピーを保存しますか？",
        "dlg.rot_unsaved_body": "この画像は {deg}° 回転されています。コピーを保存しないと回転の変更は失われます。",
        "dlg.rot_save": "コピーを保存...",
        "dlg.rot_discard": "保存しない",
        "dlg.cancel": "キャンセル",
        "dlg.ok": "OK",
        "dlg.about_title": "Windows フォト ビューアーについて",
        "dlg.about_body": (
            "Aero7 フォト ビューアー（Windows 7 Ultimate スタイル）\n"
            "AlmaLinux 10 向けネイティブ GTK4 + Cairo フォト ビューアー。\n\n"
            "ショートカット:\n"
            "  ← / → — 前 / 次の画像\n"
            "  ホイール / Ctrl++ / Ctrl+- — 拡大・縮小 (10%–800%)\n"
            "  Ctrl+0 / 1 — ウィンドウに合わせる / 実際のサイズ (1:1)\n"
            "  Ctrl+, / Ctrl+. — 左 / 右に回転   ·   Ctrl+S — コピーを保存\n"
            "  Ctrl+C — 画像をコピー   ·   Ctrl+Shift+X — トリミング   ·   Ctrl+P — 印刷\n"
            "  F11 — スライド ショー   ·   Del / Shift+Del — ごみ箱 / 完全削除"
        ),
        "toast.copied": "画像のパスをクリップボードにコピーしました",
        "toast.copied_image": "画像をクリップボードにコピーしました",
        "toast.wallpaper_set": "「{name}」をデスクトップの背景に設定しました",
        "toast.saved": "回転したコピーを保存しました: {name}",
        "toast.crop_saved": "トリミング画像を保存しました: {name}",
        "toast.printed": "「{name}」をプリンターに送信しました",
        "toast.trashed": "「{name}」をごみ箱に移動しました",
        "toast.perm_deleted": "「{name}」を完全に削除しました",
        "toast.no_gimp": "GIMP がインストールされていません",
        "toast.no_images": "フォルダー内に対応画像が見つかりません",
        "err.load_failed": "Windows フォト ビューアーでこの画像を開けません:\n{name}\n{detail}",
        "err.trash_failed": "ごみ箱へ移動できませんでした: {detail}",
        "err.perm_delete_failed": "ファイルを完全に削除できませんでした: {detail}",
        "err.save_failed": "コピーを保存できませんでした: {detail}",
        "err.copy_failed": "画像をクリップボードにコピーできませんでした: {detail}",
        "err.wallpaper_failed": "デスクトップの背景を設定できませんでした: {detail}",
        "err.crop_too_small": "選択されたトリミング範囲が小さすぎます",
        "err.crop_save_failed": "トリミング画像を保存できませんでした: {detail}",
        "err.webp_unsupported": "WebP 書き出しには gdk-pixbuf WebP または cwebp/ffmpeg が必要です",
        "err.print_failed": "画像を印刷できませんでした: {detail}",
        "err.open_failed": "アプリを起動できませんでした: {detail}",
        "page.indicator": "ページ {cur} / {total}",
        "page.prev": "前のページ (Ctrl+Page Up)",
        "page.next": "次のページ (Ctrl+Page Down)",
        "print.title": "画像の印刷",
        "print.layout_heading": "印刷レイアウトを選択:",
        "print.layout.full_page": "フル ページ写真",
        "print.layout.10x15": "10 x 15 cm (2)",
        "print.layout.13x18": "13 x 18 cm (2)",
        "print.layout.wallet": "財布サイズ (9)",
        "print.layout.contact_sheet": "コンタクト シート (35)",
        "print.fit_frame": "写真をフレームに合わせる",
        "print.copies": "各画像の部数:",
        "print.btn_print": "印刷",
        "print.btn_page_setup": "オプション...",
        "print.preview_caption": "{layout}（1 ページに {count} 枚）",
    },
    "ko": {
        "app.title": "Windows 사진 뷰어",
        "cmd.file": "파일(F) ▾",
        "cmd.open": "열기(O) ▾",
        "cmd.rot_ccw": "왼쪽으로 회전",
        "cmd.rot_cw": "오른쪽으로 회전",
        "cmd.crop": "자르기(C)",
        "cmd.print": "인쇄(P) ▾",
        "cmd.info": "정보(I)",
        "cmd.slideshow": "슬라이드 쇼",
        "menu.open_file": "열기...",
        "menu.open_folder": "포함된 폴더 열기",
        "menu.copy_image": "복사",
        "menu.copy_path": "이미지 경로 복사",
        "menu.set_wallpaper": "바탕 화면 배경으로 설정",
        "menu.crop": "자르기 및 다른 이름으로 저장...",
        "menu.print": "인쇄...",
        "menu.page_setup": "페이지 설정...",
        "menu.save_rotated": "회전된 사본 저장...",
        "menu.save_copy": "사본 저장...",
        "menu.delete": "삭제",
        "menu.properties": "속성",
        "menu.exit": "끝내기",
        "menu.open_default": "기본 응용 프로그램",
        "menu.open_gimp": "GIMP",
        "menu.open_explorer": "Aero7 탐색기",
        "menu.zoom_in": "확대",
        "menu.zoom_out": "축소",
        "menu.actual_size": "실제 크기 (1:1)",
        "menu.fit_window": "창에 맞춤",
        "menu.prev": "이전",
        "menu.next": "다음",
        "menu.rot_ccw": "시계 반대 방향으로 회전",
        "menu.rot_cw": "시계 방향으로 회전",
        "menu.slideshow": "슬라이드 쇼 재생",
        "ss.pause": "일시 정지",
        "ss.resume": "재생",
        "ss.speed": "슬라이드 쇼 속도",
        "ss.speed_slow": "느리게 (6초)",
        "ss.speed_medium": "보통 (3.5초)",
        "ss.speed_fast": "빠르게 (1.5초)",
        "ss.shuffle": "순서 섞기",
        "ss.loop": "반복",
        "ss.exit": "끝내기",
        "tip.zoom": "이미지 크기 변경 (마우스 휠 / + / -)",
        "tip.actual": "실제 크기 (1:1)",
        "tip.fit": "창에 맞춤 (0)",
        "tip.prev": "이전 (왼쪽 화살표)",
        "tip.next": "다음 (오른쪽 화살표)",
        "tip.play": "슬라이드 쇼 재생 (F11)",
        "tip.pause": "슬라이드 쇼 일시 정지 (Space)",
        "tip.resume": "슬라이드 쇼 다시 시작 (Space)",
        "tip.exit_slideshow": "슬라이드 쇼 종료 (Esc)",
        "tip.rot_ccw": "시계 반대 방향으로 회전 (Ctrl+,)",
        "tip.rot_cw": "시계 방향으로 회전 (Ctrl+.)",
        "tip.crop": "비파괴 자르기 및 다른 이름으로 저장 (Ctrl+Shift+X)",
        "tip.print": "현재 이미지 인쇄 (Ctrl+P)",
        "tip.delete": "휴지통으로 이동 (Del)",
        "tip.help": "정보 및 단축키",
        "crop.hint": "사진 위에서 드래그해 자르기 영역 조정 · Enter 저장 · Esc 취소",
        "crop.size": "자르기 영역: {w} × {h} px",
        "crop.reset": "초기화",
        "crop.save_as": "자른 이미지 저장...",
        "crop.cancel": "취소",
        "empty.title": "Windows 사진 뷰어",
        "empty.subtitle": "이미지를 열어 보기, 확대/축소, 회전 또는 슬라이드 쇼를 재생하세요.",
        "empty.open_btn": "이미지 열기...",
        "status.ready": "열린 이미지 없음",
        "dlg.open_title": "이미지 열기",
        "dlg.save_title": "회전된 사본 저장",
        "dlg.crop_save_title": "자른 이미지 다른 이름으로 저장",
        "filter.images": "이미지 파일 (PNG, JPEG, WebP, GIF, BMP, SVG)",
        "filter.export_png": "PNG 이미지 (*.png)",
        "filter.export_jpeg": "JPEG 이미지 (*.jpg, *.jpeg)",
        "filter.export_webp": "WebP 이미지 (*.webp)",
        "filter.all": "모든 파일",
        "info.title": "이미지 정보",
        "info.filename": "파일 이름:",
        "info.folder": "폴더:",
        "info.dimensions": "크기:",
        "info.format": "형식:",
        "info.size": "파일 크기:",
        "info.modified": "수정한 날짜:",
        "info.rotation": "회전:",
        "info.zoom": "배율:",
        "info.path": "전체 경로:",
        "info.more_props": "속성...",
        "exif.section": "카메라 및 EXIF 정보",
        "exif.make": "카메라 제조업체:",
        "exif.model": "카메라 모델:",
        "exif.date_taken": "찍은 날짜:",
        "exif.exposure": "노출 시간:",
        "exif.fnumber": "조리개 값:",
        "exif.iso": "ISO 감도:",
        "exif.focal_length": "초점 거리:",
        "dlg.props_title": "{name} 속성",
        "dlg.delete_title": "파일 삭제",
        "dlg.delete_body": "\"{name}\" 파일을 휴지통으로 이동하시겠습니까?",
        "dlg.delete_btn": "휴지통으로 이동",
        "dlg.perm_delete_title": "파일 영구 삭제",
        "dlg.perm_delete_body": "\"{name}\" 파일을 영구적으로 삭제하시겠습니까?\n이 작업은 실행 취소할 수 없습니다.",
        "dlg.perm_delete_btn": "영구 삭제",
        "dlg.rot_unsaved_title": "저장되지 않은 회전 변경 사항",
        "dlg.rot_unsaved_heading": "\"{name}\"의 회전된 사본을 저장하시겠습니까?",
        "dlg.rot_unsaved_body": "이 이미지가 {deg}° 회전되었습니다. 사본을 저장하지 않으면 회전 변경 사항이 손실됩니다.",
        "dlg.rot_save": "사본 저장...",
        "dlg.rot_discard": "저장 안 함",
        "dlg.cancel": "취소",
        "dlg.ok": "확인",
        "dlg.about_title": "Windows 사진 뷰어 정보",
        "dlg.about_body": (
            "Aero7 사진 뷰어 (Windows 7 Ultimate 스타일)\n"
            "AlmaLinux 10용 네이티브 GTK4 + Cairo 사진 뷰어입니다.\n\n"
            "단축키:\n"
            "  ← / → — 이전 / 다음 사진\n"
            "  마우스 휠 / Ctrl++ / Ctrl+- — 확대/축소 (10%–800%)\n"
            "  Ctrl+0 / 1 — 창에 맞춤 / 실제 크기 (1:1)\n"
            "  Ctrl+, / Ctrl+. — 왼쪽 / 오른쪽 회전   ·   Ctrl+S — 사본 저장\n"
            "  Ctrl+C — 이미지 복사   ·   Ctrl+Shift+X — 자르기   ·   Ctrl+P — 인쇄\n"
            "  F11 — 슬라이드 쇼   ·   Del / Shift+Del — 휴지통 / 영구 삭제"
        ),
        "toast.copied": "이미지 경로를 클립보드에 복사했습니다",
        "toast.copied_image": "이미지를 클립보드에 복사했습니다",
        "toast.wallpaper_set": "\"{name}\"을(를) 바탕 화면 배경으로 설정했습니다",
        "toast.saved": "회전된 사본을 저장했습니다: {name}",
        "toast.crop_saved": "자른 이미지를 저장했습니다: {name}",
        "toast.printed": "\"{name}\" 인쇄 작업을 보냈습니다",
        "toast.trashed": "\"{name}\" 파일을 휴지통으로 이동했습니다",
        "toast.perm_deleted": "\"{name}\" 파일을 영구적으로 삭제했습니다",
        "toast.no_gimp": "시스템에 GIMP가 설치되어 있지 않습니다",
        "toast.no_images": "폴더에 지원하는 이미지가 없습니다",
        "err.load_failed": "Windows 사진 뷰어에서 이 사진을 열 수 없습니다:\n{name}\n{detail}",
        "err.trash_failed": "휴지통으로 이동할 수 없습니다: {detail}",
        "err.perm_delete_failed": "파일을 영구적으로 삭제할 수 없습니다: {detail}",
        "err.save_failed": "회전된 사본을 저장할 수 없습니다: {detail}",
        "err.copy_failed": "이미지를 클립보드에 복사할 수 없습니다: {detail}",
        "err.wallpaper_failed": "바탕 화면 배경을 설정할 수 없습니다: {detail}",
        "err.crop_too_small": "선택한 자르기 영역이 너무 작습니다",
        "err.crop_save_failed": "자른 이미지를 저장할 수 없습니다: {detail}",
        "err.webp_unsupported": "WebP 내보내기는 gdk-pixbuf WebP 지원 또는 cwebp/ffmpeg가 필요합니다",
        "err.print_failed": "이미지를 인쇄할 수 없습니다: {detail}",
        "err.open_failed": "응용 프로그램을 실행할 수 없습니다: {detail}",
        "page.indicator": "페이지 {cur} / {total}",
        "page.prev": "이전 페이지 (Ctrl+Page Up)",
        "page.next": "다음 페이지 (Ctrl+Page Down)",
        "print.title": "사진 인쇄",
        "print.layout_heading": "인쇄 레이아웃 선택:",
        "print.layout.full_page": "전체 페이지 사진",
        "print.layout.10x15": "10 x 15 cm (2)",
        "print.layout.13x18": "13 x 18 cm (2)",
        "print.layout.wallet": "지갑 크기 (9)",
        "print.layout.contact_sheet": "밀착 인화지 (35)",
        "print.fit_frame": "프레임에 사진 맞추기",
        "print.copies": "각 사진의 인쇄 매수:",
        "print.btn_print": "인쇄",
        "print.btn_page_setup": "옵션...",
        "print.preview_caption": "{layout} (페이지당 {count}장)",
    },
}


# ---------------------------------------------------------------------------
# Pure Utilities & Pixbuf -> Cairo Conversion
# ---------------------------------------------------------------------------


def _natural_sort_key(path: Path) -> list[tuple[int, object]]:
    parts = re.split(r"(\d+)", path.name.lower())
    out: list[tuple[int, object]] = []
    for p in parts:
        if p.isdigit():
            out.append((0, int(p)))
        else:
            out.append((1, p))
    return out


def _format_size(nbytes: int) -> str:
    if nbytes < 1024:
        return f"{nbytes} B"
    val = float(nbytes)
    for unit in ("KB", "MB", "GB", "TB"):
        val /= 1024.0
        if val < 1024.0 or unit == "TB":
            return f"{val:.1f} {unit}" if val < 100.0 else f"{val:.0f} {unit}"
    return f"{nbytes} B"


def _format_mtime(ts: float) -> str:
    try:
        return datetime.datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M")
    except Exception:
        return "—"


_ISOBMFF_IMAGE_BRANDS = frozenset({
    b"avif",
    b"avis",
    b"heic",
    b"heix",
    b"hevc",
    b"hevx",
    b"heim",
    b"heis",
    b"hevm",
    b"hevs",
    b"mif1",
    b"msf1",
})


def sniff_image_format(path: Path | str) -> str | None:
    """Fast 32-byte magic header check for real image formats (rejects MP4/MKV/text/etc.)."""
    try:
        with open(path, "rb") as fh:
            hdr = fh.read(32)
    except OSError:
        return None
    if len(hdr) < 4:
        return None
    if hdr.startswith(b"\xff\xd8\xff"):
        return "JPEG"
    if hdr.startswith(b"\x89PNG\r\n\x1a\n"):
        return "PNG"
    if hdr.startswith((b"GIF87a", b"GIF89a")):
        return "GIF"
    if len(hdr) >= 12 and hdr[:4] == b"RIFF" and hdr[8:12] == b"WEBP":
        return "WEBP"
    if hdr.startswith(b"BM"):
        return "BMP"
    if hdr.startswith((b"II*\x00", b"MM\x00*")):
        return "TIFF"
    if hdr.startswith(b"\x00\x00\x01\x00"):
        return "ICO"
    if hdr.startswith(b"\xff\x0a") or hdr.startswith(b"\x00\x00\x00\x0cJXL \x0d\x0a\x87\x0a"):
        return "JXL"
    if len(hdr) >= 12 and hdr[4:8] == b"ftyp":
        major = hdr[8:12]
        if major in _ISOBMFF_IMAGE_BRANDS:
            return "AVIF" if major in (b"avif", b"avis") else "HEIF"
        for off in range(16, len(hdr) - 3, 4):
            brand = hdr[off : off + 4]
            if brand in _ISOBMFF_IMAGE_BRANDS:
                return "AVIF" if brand in (b"avif", b"avis") else "HEIF"
        return None
    if hdr.lstrip().startswith(b"<"):
        try:
            with open(path, "rb") as fh:
                head = fh.read(512).lower()
            if b"<svg" in head:
                return "SVG"
        except OSError:
            pass
    return None


def _detect_format(path: Path) -> str:
    magic = sniff_image_format(path)
    if magic:
        return magic
    try:
        info = GdkPixbuf.Pixbuf.get_file_info(str(path))
        if info and info[0] is not None:
            name = info[0].get_name()
            if name:
                return name.upper()
    except Exception:
        pass
    return FORMAT_LABELS.get(path.suffix.lower(), path.suffix.lstrip(".").upper() or "IMAGE")


_EXIF_TYPE_SIZES: dict[int, int] = {
    1: 1,   # BYTE
    2: 1,   # ASCII
    3: 2,   # SHORT
    4: 4,   # LONG
    5: 8,   # RATIONAL
    7: 1,   # UNDEFINED
    9: 4,   # SLONG
    10: 8,  # SRATIONAL
}


def inspect_tiff_pages(source: Path | str | bytes) -> list[int]:
    """
    Pure-stdlib TIFF IFD chain walker returning byte offsets of every page/IFD.
    Supports both little-endian (`II`) and big-endian (`MM`) classic 32-bit TIFFs.
    Returns an empty list for non-TIFF or malformed inputs.
    """
    try:
        if isinstance(source, (bytes, bytearray, memoryview)):
            data = bytes(source)
        else:
            p = Path(source)
            if not p.is_file():
                return []
            data = p.read_bytes()
    except OSError:
        return []

    n = len(data)
    if n < 8:
        return []
    bom = data[0:2]
    if bom == b"II":
        endian = "<"
    elif bom == b"MM":
        endian = ">"
    else:
        return []
    magic, ifd_off = struct.unpack_from(endian + "HI", data, 2)
    if magic != 42:
        return []

    offsets: list[int] = []
    visited: set[int] = set()
    while 0 < ifd_off < n and ifd_off not in visited and len(offsets) < 4096:
        if ifd_off + 2 > n:
            break
        visited.add(ifd_off)
        offsets.append(ifd_off)
        count = struct.unpack_from(endian + "H", data, ifd_off)[0]
        next_ptr_off = ifd_off + 2 + count * 12
        if next_ptr_off + 4 > n:
            break
        ifd_off = struct.unpack_from(endian + "I", data, next_ptr_off)[0]
    return offsets


def count_tiff_pages(source: Path | str | bytes) -> int:
    """Return the number of pages (IFDs) in a TIFF file/buffer, or 0 if not a TIFF."""
    return len(inspect_tiff_pages(source))


def extract_tiff_page_bytes(data: bytes, page_index: int) -> bytes:
    """
    Return a single-page TIFF byte buffer pointing directly at IFD `page_index`,
    allowing GdkPixbufLoader to decode any page of a multi-page TIFF with zero pip deps.
    """
    offsets = inspect_tiff_pages(data)
    if not offsets:
        return data
    idx = max(0, min(len(offsets) - 1, int(page_index)))
    endian = "<" if data[0:2] == b"II" else ">"
    target_off = offsets[idx]
    buf = bytearray(data)
    struct.pack_into(endian + "I", buf, 4, target_off)
    if target_off + 2 <= len(buf):
        count = struct.unpack_from(endian + "H", buf, target_off)[0]
        next_ptr_off = target_off + 2 + count * 12
        if next_ptr_off + 4 <= len(buf):
            struct.pack_into(endian + "I", buf, next_ptr_off, 0)
    return bytes(buf)


def _decode_pixbuf_from_bytes(raw: bytes) -> GdkPixbuf.Pixbuf | None:
    """Decode raw image bytes into an oriented GdkPixbuf via PixbufLoader."""
    loader = GdkPixbuf.PixbufLoader()
    try:
        loader.write(raw)
        loader.close()
        pb = loader.get_pixbuf()
        if pb is not None:
            oriented = pb.apply_embedded_orientation()
            if oriented is not None:
                pb = oriented
        return pb
    except Exception:
        try:
            loader.close()
        except Exception:
            pass
        return None


# Classic Windows 7 Print Pictures layouts: (id, i18n_key, cols, rows, per_page, aspect_w_mm, aspect_h_mm)
PRINT_LAYOUTS: tuple[tuple[str, str, int, int, int, float, float], ...] = (
    ("full_page", "print.layout.full_page", 1, 1, 1, 210.0, 297.0),
    ("10x15", "print.layout.10x15", 1, 2, 2, 150.0, 100.0),
    ("13x18", "print.layout.13x18", 1, 2, 2, 180.0, 130.0),
    ("wallet", "print.layout.wallet", 3, 3, 9, 63.5, 88.9),
    ("contact_sheet", "print.layout.contact_sheet", 5, 7, 35, 36.0, 36.0),
)

_PRINT_LAYOUT_MAP = {spec[0]: spec for spec in PRINT_LAYOUTS}


def compute_print_layout_rects(
    layout_id: str,
    page_w: float,
    page_h: float,
    img_w: float,
    img_h: float,
    *,
    fit_to_frame: bool = True,
    margin_ratio: float = 0.04,
) -> list[tuple[float, float, float, float]]:
    """
    Pure geometry calculator returning `(x, y, w, h)` placement slots on a page for
    any Windows 7 Print Pictures layout (`full_page`, `10x15`, `13x18`, `wallet`, `contact_sheet`).
    """
    if page_w <= 0.0 or page_h <= 0.0 or img_w <= 0.0 or img_h <= 0.0:
        return []
    spec = _PRINT_LAYOUT_MAP.get(layout_id, PRINT_LAYOUTS[0])
    _, _, cols, rows, _, _aw, _ah = spec
    if page_w > page_h and rows > cols:
        cols, rows = rows, cols

    pad_x = page_w * margin_ratio
    pad_y = page_h * margin_ratio
    gap_x = page_w * (0.015 if cols > 1 else 0.0)
    gap_y = page_h * (0.015 if rows > 1 else 0.0)
    usable_w = max(1.0, page_w - 2.0 * pad_x - gap_x * max(0, cols - 1))
    usable_h = max(1.0, page_h - 2.0 * pad_y - gap_y * max(0, rows - 1))
    cell_w = usable_w / float(cols)
    cell_h = usable_h / float(rows)

    rects: list[tuple[float, float, float, float]] = []
    for r in range(rows):
        for c in range(cols):
            cx = pad_x + c * (cell_w + gap_x)
            cy = pad_y + r * (cell_h + gap_y)
            if fit_to_frame:
                rects.append((cx, cy, cell_w, cell_h))
            else:
                scale = min(cell_w / img_w, cell_h / img_h)
                dw = img_w * scale
                dh = img_h * scale
                rects.append((cx + (cell_w - dw) * 0.5, cy + (cell_h - dh) * 0.5, dw, dh))
    return rects


def compute_print_image_placement(
    rx: float,
    ry: float,
    rw: float,
    rh: float,
    img_w: float,
    img_h: float,
    *,
    fit_to_frame: bool = True,
) -> tuple[float, float, float, float, float]:
    """
    Unified Win7 Print Pictures image crop/fit placement shared by Print Preview
    and `_print_current_image` across all 5 layouts (including `full_page`).

    Returns `(draw_x, draw_y, draw_w, draw_h, scale)` relative to the slot `(rx, ry, rw, rh)`.
    """
    if rw <= 0.0 or rh <= 0.0 or img_w <= 0.0 or img_h <= 0.0:
        return rx, ry, 0.0, 0.0, 0.0
    if fit_to_frame:
        scale = max(rw / img_w, rh / img_h)
    else:
        scale = min(rw / img_w, rh / img_h)
    draw_w = img_w * scale
    draw_h = img_h * scale
    draw_x = rx + (rw - draw_w) * 0.5
    draw_y = ry + (rh - draw_h) * 0.5
    return draw_x, draw_y, draw_w, draw_h, scale


def _read_tiff_ifd(tiff: bytes, endian: str, offset: int, wanted: set[int]) -> dict[int, object]:
    """Safely parse selected tags from a single TIFF/EXIF IFD inside ``tiff``."""
    out: dict[int, object] = {}
    n_bytes = len(tiff)
    if offset < 0 or offset + 2 > n_bytes:
        return out
    entry_count = struct.unpack_from(endian + "H", tiff, offset)[0]
    max_entries = min(entry_count, (n_bytes - offset - 2) // 12)
    for idx in range(max_entries):
        entry_off = offset + 2 + idx * 12
        tag, typ, cnt = struct.unpack_from(endian + "HHI", tiff, entry_off)
        if tag not in wanted or cnt <= 0:
            continue
        unit = _EXIF_TYPE_SIZES.get(typ)
        if unit is None:
            continue
        byte_len = cnt * unit
        if byte_len > 65536:
            continue
        val_field = tiff[entry_off + 8 : entry_off + 12]
        if byte_len <= 4:
            raw = val_field[:byte_len]
        else:
            val_off = struct.unpack_from(endian + "I", val_field, 0)[0]
            if val_off < 0 or val_off + byte_len > n_bytes:
                continue
            raw = tiff[val_off : val_off + byte_len]
        if typ == 2:
            txt = raw.split(b"\x00", 1)[0].decode("utf-8", errors="replace").strip()
            if txt:
                out[tag] = txt
        elif typ == 3:
            vals = struct.unpack_from(endian + f"{cnt}H", raw, 0)
            out[tag] = vals[0] if cnt == 1 else vals
        elif typ == 4:
            vals = struct.unpack_from(endian + f"{cnt}I", raw, 0)
            out[tag] = vals[0] if cnt == 1 else vals
        elif typ == 5:
            vals = [struct.unpack_from(endian + "II", raw, i * 8) for i in range(cnt)]
            out[tag] = vals[0] if cnt == 1 else vals
        elif typ == 9:
            vals = struct.unpack_from(endian + f"{cnt}i", raw, 0)
            out[tag] = vals[0] if cnt == 1 else vals
        elif typ == 10:
            vals = [struct.unpack_from(endian + "ii", raw, i * 8) for i in range(cnt)]
            out[tag] = vals[0] if cnt == 1 else vals
    return out


def _format_exif_exposure(val: object) -> str:
    if not isinstance(val, tuple) or len(val) != 2:
        return ""
    num, den = val
    if not isinstance(num, int) or not isinstance(den, int) or den == 0 or num <= 0:
        return ""
    sec = num / den
    if sec < 0.5:
        inv = round(den / num)
        if inv >= 2 and abs((1.0 / inv) - sec) / sec < 0.03:
            return f"1/{inv} s"
        return f"{sec:.3g} s"
    if abs(sec - round(sec)) < 1e-4:
        return f"{int(round(sec))} s"
    return f"{round(sec, 2):g} s"


def _format_exif_fnumber(val: object) -> str:
    if not isinstance(val, tuple) or len(val) != 2:
        return ""
    num, den = val
    if not isinstance(num, int) or not isinstance(den, int) or den == 0 or num <= 0:
        return ""
    return f"f/{round(num / den, 1):g}"


def _format_exif_focal(val: object) -> str:
    if not isinstance(val, tuple) or len(val) != 2:
        return ""
    num, den = val
    if not isinstance(num, int) or not isinstance(den, int) or den == 0 or num <= 0:
        return ""
    return f"{round(num / den, 1):g} mm"


def _format_exif_datetime(raw: str) -> str:
    s = raw.strip()
    if re.match(r"^\d{4}:\d{2}:\d{2}\s", s):
        return s[:4] + "-" + s[5:7] + "-" + s[8:]
    return s


def parse_jpeg_exif(path: Path | str) -> dict[str, str]:
    """Pure-stdlib JPEG APP1 Exif IFD parser returning human-readable camera metadata."""
    result: dict[str, str] = {}
    try:
        p = Path(path)
        if not p.is_file():
            return result
        with p.open("rb") as fh:
            if fh.read(2) != b"\xff\xd8":
                return result
            tiff_data: bytes | None = None
            while True:
                b = fh.read(1)
                if not b or b != b"\xff":
                    break
                while b == b"\xff":
                    b = fh.read(1)
                    if not b:
                        break
                if not b:
                    break
                marker = b[0]
                if marker in (0xD9, 0xDA):  # EOI / SOS
                    break
                if marker in (0x00, 0x01) or (0xD0 <= marker <= 0xD7):
                    continue
                len_bytes = fh.read(2)
                if len(len_bytes) < 2:
                    break
                seg_len = struct.unpack(">H", len_bytes)[0]
                if seg_len < 2:
                    break
                payload_len = seg_len - 2
                if marker == 0xE1:
                    payload = fh.read(payload_len)
                    if payload.startswith(b"Exif\x00\x00"):
                        tiff_data = payload[6:]
                        break
                else:
                    fh.seek(payload_len, os.SEEK_CUR)
    except Exception:
        return result

    if not tiff_data or len(tiff_data) < 8:
        return result

    order = tiff_data[:2]
    if order == b"II":
        endian = "<"
    elif order == b"MM":
        endian = ">"
    else:
        return result

    try:
        magic, ifd0_off = struct.unpack_from(endian + "HI", tiff_data, 2)
        if magic != 42:
            return result
        ifd0 = _read_tiff_ifd(tiff_data, endian, ifd0_off, {0x010F, 0x0110, 0x0132, 0x8769})
        make = ifd0.get(0x010F)
        if isinstance(make, str) and make:
            result["Make"] = make
        model = ifd0.get(0x0110)
        if isinstance(model, str) and model:
            result["Model"] = model

        exif_off = ifd0.get(0x8769)
        exif_ifd: dict[int, object] = {}
        if isinstance(exif_off, int):
            exif_ifd = _read_tiff_ifd(
                tiff_data,
                endian,
                exif_off,
                {0x9003, 0x829A, 0x829D, 0x8827, 0x920A},
            )

        dt_orig = exif_ifd.get(0x9003) or ifd0.get(0x0132)
        if isinstance(dt_orig, str) and dt_orig:
            result["DateTimeOriginal"] = _format_exif_datetime(dt_orig)

        exp = _format_exif_exposure(exif_ifd.get(0x829A))
        if exp:
            result["ExposureTime"] = exp

        fnum = _format_exif_fnumber(exif_ifd.get(0x829D))
        if fnum:
            result["FNumber"] = fnum

        iso_raw = exif_ifd.get(0x8827)
        if isinstance(iso_raw, tuple) and iso_raw:
            iso_raw = iso_raw[0]
        if isinstance(iso_raw, int) and iso_raw > 0:
            result["ISOSpeedRatings"] = f"ISO {iso_raw}"

        focal = _format_exif_focal(exif_ifd.get(0x920A))
        if focal:
            result["FocalLength"] = focal
    except Exception:
        pass
    return result


def _rotate_pixbuf_by_deg(pb: GdkPixbuf.Pixbuf, deg: int) -> GdkPixbuf.Pixbuf:
    rot_deg = deg % 360
    if rot_deg == 0:
        return pb
    rot_map = {
        90: GdkPixbuf.PixbufRotation.CLOCKWISE,
        180: GdkPixbuf.PixbufRotation.UPSIDEDOWN,
        270: GdkPixbuf.PixbufRotation.COUNTERCLOCKWISE,
    }
    angle = rot_map.get(rot_deg)
    if angle is None:
        return pb
    out = pb.rotate_simple(angle)
    return out if out is not None else pb


@dataclass
class _DecodedImage:
    pixbuf: GdkPixbuf.Pixbuf
    img_w: int
    img_h: int
    has_alpha: bool
    file_size: int
    file_mtime: float
    mtime_ns: int
    file_format: str
    decoded_bytes: int


def _decode_image_bundle(path: Path) -> _DecodedImage:
    """Decode an image file into an EXIF-oriented GdkPixbuf (thread-safe; Cairo surface built lazily)."""
    st = path.stat()
    pb = GdkPixbuf.Pixbuf.new_from_file(str(path))
    if pb is None:
        raise RuntimeError("Empty image buffer")
    try:
        oriented = pb.apply_embedded_orientation()
        if oriented is not None:
            pb = oriented
    except Exception:
        pass
    img_w = pb.get_width()
    img_h = pb.get_height()
    return _DecodedImage(
        pixbuf=pb,
        img_w=img_w,
        img_h=img_h,
        has_alpha=bool(pb.get_has_alpha()),
        file_size=st.st_size,
        file_mtime=st.st_mtime,
        mtime_ns=st.st_mtime_ns,
        file_format=_detect_format(path),
        decoded_bytes=max(1, img_w * img_h * 4),
    )


def _flatten_pixbuf_for_jpeg(pb: GdkPixbuf.Pixbuf) -> GdkPixbuf.Pixbuf:
    """Composite an alpha Pixbuf onto opaque white so JPEG export never produces black fringes."""
    if not pb.get_has_alpha():
        return pb
    w = pb.get_width()
    h = pb.get_height()
    bg = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, False, 8, w, h)
    if bg is None:
        return pb
    bg.fill(0xFFFFFFFF)
    pb.composite(
        bg,
        0,
        0,
        w,
        h,
        0.0,
        0.0,
        1.0,
        1.0,
        GdkPixbuf.InterpType.NEAREST,
        255,
    )
    return bg


def _has_writable_pixbuf_format(fmt_name: str) -> bool:
    try:
        for fmt in GdkPixbuf.Pixbuf.get_formats():
            if fmt.get_name() == fmt_name and fmt.is_writable():
                return True
    except Exception:
        pass
    return False


def _save_pixbuf_as_format(
    pb: GdkPixbuf.Pixbuf,
    dest: Path,
    webp_unsupported_msg: str,
) -> None:
    """Atomically export a GdkPixbuf as PNG, JPEG, WebP, or BMP with zero third-party Python dependencies."""
    ext_low = dest.suffix.lower()
    orig_mode: int | None = None
    try:
        orig_mode = dest.stat().st_mode & 0o7777
    except OSError:
        orig_mode = None

    fd, tmp_dest_name = tempfile.mkstemp(
        dir=str(dest.parent),
        prefix=f".aero7-pv-{dest.stem[:24]}-",
        suffix=ext_low or ".png",
    )
    os.close(fd)
    tmp_dest = Path(tmp_dest_name)
    replaced = False

    try:
        if ext_low in (".jpg", ".jpeg"):
            rgb = _flatten_pixbuf_for_jpeg(pb)
            rgb.savev(str(tmp_dest), "jpeg", ["quality"], ["95"])
        elif ext_low == ".bmp":
            pb.savev(str(tmp_dest), "bmp", [], [])
        elif ext_low == ".webp":
            saved_webp = False
            if _has_writable_pixbuf_format("webp"):
                for opts, vals in ((["quality"], ["92"]), ([], [])):
                    try:
                        pb.savev(str(tmp_dest), "webp", opts, vals)
                        saved_webp = True
                        break
                    except Exception:
                        continue
            if not saved_webp:
                cwebp = shutil.which("cwebp")
                ffmpeg = shutil.which("ffmpeg")
                magick = shutil.which("magick") or shutil.which("convert")
                if not (cwebp or ffmpeg or magick):
                    raise RuntimeError(webp_unsupported_msg)
                tmp_png: str | None = None
                try:
                    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tf:
                        tmp_png = tf.name
                    pb.savev(tmp_png, "png", [], [])
                    if cwebp:
                        cmd = [cwebp, "-quiet", "-q", "92", tmp_png, "-o", str(tmp_dest)]
                    elif ffmpeg:
                        cmd = [ffmpeg, "-y", "-loglevel", "error", "-i", tmp_png, "-quality", "92", str(tmp_dest)]
                    else:
                        cmd = [magick, tmp_png, "-quality", "92", str(tmp_dest)]
                    proc = subprocess.run(cmd, capture_output=True, text=True)
                    if proc.returncode != 0 or not tmp_dest.is_file() or tmp_dest.stat().st_size == 0:
                        err_msg = (proc.stderr or proc.stdout or f"exit {proc.returncode}").strip()
                        raise RuntimeError(err_msg)
                finally:
                    if tmp_png:
                        try:
                            os.unlink(tmp_png)
                        except OSError:
                            pass
        else:
            pb.savev(str(tmp_dest), "png", [], [])

        if orig_mode is not None:
            try:
                os.chmod(tmp_dest, orig_mode)
            except OSError:
                pass
        os.replace(tmp_dest, dest)
        replaced = True
    finally:
        if not replaced:
            try:
                tmp_dest.unlink(missing_ok=True)
            except OSError:
                pass


class PhotoPreloadCache:
    """
    Thread-safe LRU cache with background asynchronous preloading for +/-2 adjacent
    sibling images, bounded by both entry count and total decoded RGBA byte budget.
    Automatically invalidates stale files, deletions, and directory changes.
    """

    def __init__(
        self,
        max_entries: int = PRELOAD_CACHE_MAX,
        max_decoded_bytes: int = PRELOAD_MAX_DECODED_BYTES,
        single_max_decoded_bytes: int = PRELOAD_SINGLE_MAX_DECODED_BYTES,
    ) -> None:
        self._max_entries = max(3, max_entries)
        self._max_decoded_bytes = max(16 * 1024 * 1024, max_decoded_bytes)
        self._single_max_decoded_bytes = min(
            self._max_decoded_bytes,
            max(8 * 1024 * 1024, single_max_decoded_bytes),
        )
        self._total_decoded_bytes = 0
        self._lock = threading.Lock()
        self._cache: OrderedDict[Path, _DecodedImage] = OrderedDict()
        self._inflight: set[Path] = set()
        self._gen: int = 0
        self._closed: bool = False
        self._executor = ThreadPoolExecutor(
            max_workers=2,
            thread_name_prefix="aero7-pv-preload",
        )

    def get(self, path: Path) -> _DecodedImage | None:
        try:
            st = path.stat()
        except OSError:
            self.evict(path)
            return None
        with self._lock:
            entry = self._cache.get(path)
            if entry is None:
                return None
            if entry.mtime_ns != st.st_mtime_ns or entry.file_size != st.st_size:
                popped = self._cache.pop(path, None)
                if popped is not None:
                    self._total_decoded_bytes = max(0, self._total_decoded_bytes - popped.decoded_bytes)
                return None
            self._cache.move_to_end(path)
            return entry

    def put(self, path: Path, entry: _DecodedImage, expected_gen: int | None = None) -> None:
        with self._lock:
            if self._closed:
                return
            if expected_gen is not None and expected_gen != self._gen:
                return
            prev = self._cache.pop(path, None)
            if prev is not None:
                self._total_decoded_bytes = max(0, self._total_decoded_bytes - prev.decoded_bytes)
            if entry.decoded_bytes > self._single_max_decoded_bytes or entry.decoded_bytes > self._max_decoded_bytes:
                return
            self._cache[path] = entry
            self._total_decoded_bytes += entry.decoded_bytes
            self._cache.move_to_end(path)
            while self._cache and (
                len(self._cache) > self._max_entries
                or self._total_decoded_bytes > self._max_decoded_bytes
            ):
                _, evicted = self._cache.popitem(last=False)
                self._total_decoded_bytes = max(0, self._total_decoded_bytes - evicted.decoded_bytes)

    def evict(self, path: Path) -> None:
        with self._lock:
            popped = self._cache.pop(path, None)
            if popped is not None:
                self._total_decoded_bytes = max(0, self._total_decoded_bytes - popped.decoded_bytes)
            self._inflight.discard(path)

    def prune(self, valid_paths: set[Path]) -> None:
        with self._lock:
            stale = [p for p in self._cache if p not in valid_paths]
            for p in stale:
                popped = self._cache.pop(p, None)
                if popped is not None:
                    self._total_decoded_bytes = max(0, self._total_decoded_bytes - popped.decoded_bytes)

    def invalidate_all(self) -> None:
        with self._lock:
            self._gen += 1
            self._cache.clear()
            self._total_decoded_bytes = 0
            self._inflight.clear()

    def schedule_neighbors(
        self,
        siblings: list[Path],
        current_index: int,
        radius: int = PRELOAD_RADIUS,
    ) -> None:
        total = len(siblings)
        if total <= 1 or current_index < 0:
            return

        targets: list[Path] = []
        seen: set[Path] = {siblings[current_index]}
        for dist in range(1, radius + 1):
            for offset in (dist, -dist):
                cand = siblings[(current_index + offset) % total]
                if cand not in seen:
                    seen.add(cand)
                    targets.append(cand)

        for target in targets:
            # Skip SVG/SVGZ background decoding: librsvg/Pango/Fontconfig is not thread-safe
            if target.suffix.lower() in (".svg", ".svgz"):
                continue
            try:
                st = target.stat()
            except OSError:
                self.evict(target)
                continue
            if st.st_size > PRELOAD_MAX_BYTES:
                continue

            with self._lock:
                if self._closed:
                    return
                existing = self._cache.get(target)
                if (
                    existing is not None
                    and existing.mtime_ns == st.st_mtime_ns
                    and existing.file_size == st.st_size
                ):
                    self._cache.move_to_end(target)
                    continue
                if target in self._inflight:
                    continue
                self._inflight.add(target)
                gen = self._gen

            try:
                self._executor.submit(self._worker_decode, target, gen)
            except RuntimeError:
                with self._lock:
                    self._inflight.discard(target)
                return

    def _worker_decode(self, path: Path, gen: int) -> None:
        try:
            # Never invoke librsvg/Pango/Fontconfig on background worker threads
            ext_low = path.suffix.lower()
            if ext_low in (".svg", ".svgz"):
                return
            with self._lock:
                if self._closed or gen != self._gen:
                    return
            # For non-standard extensions (e.g. .original), reject videos/non-images & SVG via 32B magic
            if ext_low not in IMAGE_EXTENSIONS:
                magic_fmt = sniff_image_format(path)
                if magic_fmt is None or magic_fmt == "SVG":
                    return
            # Fast header-only dimension pre-check so ultra-high-MP images skip full background decode
            try:
                _fmt, hdr_w, hdr_h = GdkPixbuf.Pixbuf.get_file_info(str(path))
                if hdr_w > 0 and hdr_h > 0 and (hdr_w * hdr_h * 4) > self._single_max_decoded_bytes:
                    return
            except Exception:
                pass
            bundle = _decode_image_bundle(path)
            self.put(path, bundle, expected_gen=gen)
        except Exception:
            pass
        finally:
            with self._lock:
                self._inflight.discard(path)

    def shutdown(self) -> None:
        with self._lock:
            self._closed = True
            self._gen += 1
            self._cache.clear()
            self._total_decoded_bytes = 0
            self._inflight.clear()
        try:
            self._executor.shutdown(wait=False, cancel_futures=True)
        except TypeError:
            self._executor.shutdown(wait=False)
        except Exception:
            pass


def _make_checker_pattern(dark: bool) -> cairo.SurfacePattern:
    tile = 10
    surf = cairo.ImageSurface(cairo.FORMAT_RGB24, tile * 2, tile * 2)
    cr = cairo.Context(surf)
    if dark:
        c1, c2 = (0.10, 0.13, 0.18), (0.15, 0.19, 0.25)
    else:
        c1, c2 = (1.00, 1.00, 1.00), (0.92, 0.95, 0.98)
    cr.set_source_rgb(*c1)
    cr.rectangle(0, 0, tile * 2, tile * 2)
    cr.fill()
    cr.set_source_rgb(*c2)
    cr.rectangle(tile, 0, tile, tile)
    cr.rectangle(0, tile, tile, tile)
    cr.fill()
    pat = cairo.SurfacePattern(surf)
    pat.set_extend(cairo.EXTEND_REPEAT)
    pat.set_filter(cairo.FILTER_NEAREST)
    return pat


# ---------------------------------------------------------------------------
# Authentic Windows 7 PhotoViewer.dll 4-State Sprite Loader + Cairo Fallback
# ---------------------------------------------------------------------------

_PV_SPRITE_CACHE: dict[str, cairo.ImageSurface | None] = {}


def _find_pv_sprite_dir() -> Path | None:
    here = Path(__file__).resolve()
    cands = [
        here.parent / "assets" / "toolbar",
        Path.home() / ".local" / "share" / "aero7-apps" / "photoviewer" / "assets" / "toolbar",
    ]
    for up in (2, 3):
        if len(here.parents) > up:
            cands.append(here.parents[up] / "local-assets" / "ui" / "photoviewer")
    for c in cands:
        if (c / "pv-play-orb.png").is_file():
            return c
    return None


def _load_pv_sprite(filename: str) -> cairo.ImageSurface | None:
    if filename in _PV_SPRITE_CACHE:
        return _PV_SPRITE_CACHE[filename]
    sdir = _find_pv_sprite_dir()
    surf: cairo.ImageSurface | None = None
    if sdir is not None:
        fpath = sdir / filename
        if fpath.is_file():
            try:
                surf = cairo.ImageSurface.create_from_png(str(fpath))
            except Exception:
                surf = None
    _PV_SPRITE_CACHE[filename] = surf
    return surf


def load_pv_chrome_sprites() -> dict[str, cairo.ImageSurface | None]:
    """Load optional authentic PhotoViewer.dll capsule wing & orb-collar sprites."""
    return {
        "wing_left": _load_pv_sprite("pv-wing-left.png"),
        "wing_mid": _load_pv_sprite("pv-wing-mid.png"),
        "wing_right": _load_pv_sprite("pv-wing-right.png"),
        "wing_sep": _load_pv_sprite("pv-wing-sep.png"),
        "orb_collar": _load_pv_sprite("pv-orb-collar.png"),
    }


def _make_pv_capsule_backdrop(sprites: dict[str, cairo.ImageSurface | None]) -> Gtk.DrawingArea | None:
    """Render authentic PhotoViewer.dll 3-piece glass capsule wings behind the bottom toolbar."""
    wl = sprites.get("wing_left")
    wm = sprites.get("wing_mid")
    wr = sprites.get("wing_right")
    if wl is None or wm is None or wr is None:
        return None
    area = Gtk.DrawingArea()
    area.add_css_class("pv-wing-backdrop")
    area.set_can_target(False)
    area.set_hexpand(True)
    area.set_vexpand(False)
    area.set_valign(Gtk.Align.CENTER)
    area.set_content_height(33)

    def _draw(_widget: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        if w <= 0 or h <= 0:
            return
        lw = float(wl.get_width())
        lh = float(wl.get_height())
        rw = float(wr.get_width())
        mw = float(wm.get_width())
        if lw <= 0 or lh <= 0 or rw <= 0 or mw <= 0:
            return
        scale_y = min(1.0, float(h) / lh) if lh > float(h) else (float(h) / lh)
        draw_h = lh * scale_y
        oy = (float(h) - draw_h) * 0.5
        draw_lw = lw * scale_y
        draw_rw = rw * scale_y
        mid_w = max(0.0, float(w) - draw_lw - draw_rw)

        cr.save()
        cr.translate(0.0, oy)
        cr.scale(scale_y, scale_y)
        cr.set_source_surface(wl, 0.0, 0.0)
        cr.get_source().set_filter(cairo.FILTER_BEST)
        cr.paint()
        cr.restore()

        if mid_w > 0.0:
            cr.save()
            cr.translate(draw_lw, oy)
            cr.scale(mid_w / mw, scale_y)
            cr.set_source_surface(wm, 0.0, 0.0)
            cr.get_source().set_filter(cairo.FILTER_BEST)
            cr.paint()
            cr.restore()

        cr.save()
        cr.translate(float(w) - draw_rw, oy)
        cr.scale(scale_y, scale_y)
        cr.set_source_surface(wr, 0.0, 0.0)
        cr.get_source().set_filter(cairo.FILTER_BEST)
        cr.paint()
        cr.restore()

    area.set_draw_func(_draw)
    return area


def _make_pv_orb_collar_sprite(collar_surf: cairo.ImageSurface | None) -> Gtk.DrawingArea | None:
    """Render authentic PhotoViewer.dll circular Play-orb collar sprite (pv-orb-collar.png)."""
    if collar_surf is None:
        return None
    area = Gtk.DrawingArea()
    area.add_css_class("pv-orb-collar-sprite")
    area.set_can_target(False)
    area.set_halign(Gtk.Align.CENTER)
    area.set_valign(Gtk.Align.CENTER)
    area.set_content_width(48)
    area.set_content_height(50)

    def _draw(_widget: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        sw = float(collar_surf.get_width())
        sh = float(collar_surf.get_height())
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
        cr.set_source_surface(collar_surf, 0.0, 0.0)
        cr.get_source().set_filter(cairo.FILTER_BEST)
        cr.paint()
        cr.restore()

    area.set_draw_func(_draw)
    return area


class Aero7PrintPicturesDialog(Aero7DialogWindow):
    """Authentic Windows 7 Print Pictures layout dialog with live Cairo page preview."""

    def __init__(
        self,
        parent: Gtk.Window,
        i18n: BaseI18n,
        surface: cairo.ImageSurface | None,
        img_w: int,
        img_h: int,
        on_print: Callable[[str, bool, int], None],
        on_page_setup: Callable[[], None] | None = None,
        initial_layout: str = "full_page",
    ) -> None:
        t = i18n.t
        super().__init__(
            parent,
            title=t("print.title"),
            icon_name="document-print",
            width=660,
            height=456,
            modal=True,
            resizable=False,
            white_client=False,
        )
        self.add_css_class("pv-print-dialog")
        self._i18n = i18n
        self._surface = surface
        self._img_w = max(1, int(img_w))
        self._img_h = max(1, int(img_h))
        self._on_print = on_print
        self._on_page_setup = on_page_setup
        self.selected_layout: str = initial_layout if initial_layout in _PRINT_LAYOUT_MAP else "full_page"
        self.fit_to_frame: bool = True
        self.copies: int = 1

        body = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        body.add_css_class("aero7-dialog-body")
        body.add_css_class("gray-bg")
        body.set_vexpand(True)

        # Left column: live white paper preview + caption + bottom controls
        left_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        left_col.set_hexpand(True)
        left_col.set_vexpand(True)

        self.preview_area = Gtk.DrawingArea()
        self.preview_area.add_css_class("pv-print-preview")
        self.preview_area.set_hexpand(True)
        self.preview_area.set_vexpand(True)
        self.preview_area.set_size_request(340, 290)
        self.preview_area.set_draw_func(self._draw_preview)
        left_col.append(self.preview_area)

        self.preview_caption = Gtk.Label(xalign=0.5)
        self.preview_caption.add_css_class("pv-print-caption")
        left_col.append(self.preview_caption)

        opts_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        self.chk_fit = Gtk.CheckButton(label=t("print.fit_frame"))
        self.chk_fit.set_active(True)
        self.chk_fit.connect("toggled", self._on_fit_toggled)
        opts_row.append(self.chk_fit)

        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        opts_row.append(spacer)

        copies_lbl = Gtk.Label(label=t("print.copies"))
        opts_row.append(copies_lbl)
        self.spin_copies = Gtk.SpinButton.new_with_range(1, 99, 1)
        self.spin_copies.set_value(1)
        self.spin_copies.set_width_chars(3)
        self.spin_copies.connect("value-changed", self._on_copies_changed)
        opts_row.append(self.spin_copies)
        left_col.append(opts_row)
        body.append(left_col)

        # Right column: classic Win7 Print Pictures layout selector list
        right_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        right_col.add_css_class("pv-print-layout-pane")
        right_col.set_size_request(224, -1)

        hdr = Gtk.Label(label=t("print.layout_heading"), xalign=0.0)
        hdr.add_css_class("pv-info-title")
        right_col.append(hdr)

        self.layout_list = Gtk.ListBox()
        self.layout_list.add_css_class("pv-print-layout-list")
        self.layout_list.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self._row_to_layout: dict[Gtk.ListBoxRow, str] = {}
        first_selected: Gtk.ListBoxRow | None = None
        for lid, lkey, _c, _r, _n, _aw, _ah in PRINT_LAYOUTS:
            row = Gtk.ListBoxRow()
            row.add_css_class("pv-print-layout-row")
            lbl = Gtk.Label(label=t(lkey), xalign=0.0)
            lbl.set_margin_start(8)
            lbl.set_margin_end(8)
            lbl.set_margin_top(6)
            lbl.set_margin_bottom(6)
            row.set_child(lbl)
            self._row_to_layout[row] = lid
            self.layout_list.append(row)
            if lid == self.selected_layout:
                first_selected = row
        self.layout_list.connect("row-selected", self._on_layout_selected)
        if first_selected is not None:
            self.layout_list.select_row(first_selected)
        right_col.append(self.layout_list)

        if self._on_page_setup is not None:
            btn_opt = Gtk.Button(label=t("print.btn_page_setup"))
            btn_opt.add_css_class("aero7-win7-btn")
            btn_opt.set_halign(Gtk.Align.START)
            btn_opt.connect("clicked", lambda _b: self._on_page_setup())
            right_col.append(btn_opt)

        body.append(right_col)
        self.client_box.append(body)

        self._update_caption()
        btns = self.add_footer_buttons(
            [
                (t("print.btn_print"), self._do_print, True),
                (t("dlg.cancel"), self.close, False),
            ]
        )
        btns[0].grab_focus()

    def _update_caption(self) -> None:
        t = self._i18n.t
        spec = _PRINT_LAYOUT_MAP.get(self.selected_layout, PRINT_LAYOUTS[0])
        self.preview_caption.set_text(
            t("print.preview_caption", layout=t(spec[1]), count=spec[4])
        )

    def _on_layout_selected(self, _lb: Gtk.ListBox, row: Gtk.ListBoxRow | None) -> None:
        if row is None:
            return
        lid = self._row_to_layout.get(row)
        if lid:
            self.selected_layout = lid
            self._update_caption()
            self.preview_area.queue_draw()

    def _on_fit_toggled(self, chk: Gtk.CheckButton) -> None:
        self.fit_to_frame = bool(chk.get_active())
        self.preview_area.queue_draw()

    def _on_copies_changed(self, spin: Gtk.SpinButton) -> None:
        self.copies = max(1, int(spin.get_value_as_int()))

    def _do_print(self) -> None:
        lid = self.selected_layout
        fit = self.fit_to_frame
        copies = self.copies
        self.close()
        self._on_print(lid, fit, copies)

    def _draw_preview(self, _area: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        if w <= 2 or h <= 2:
            return
        # Soft Win7 print-stage backdrop
        cr.set_source_rgb(0.88, 0.91, 0.95)
        cr.rectangle(0, 0, w, h)
        cr.fill()

        # Portrait letter/A4 sheet proportions centered in stage
        pad = 14.0
        sheet_aspect = 210.0 / 297.0
        avail_w = max(40.0, float(w) - 2.0 * pad)
        avail_h = max(40.0, float(h) - 2.0 * pad)
        if avail_w / avail_h > sheet_aspect:
            sheet_h = avail_h
            sheet_w = sheet_h * sheet_aspect
        else:
            sheet_w = avail_w
            sheet_h = sheet_w / sheet_aspect
        sx = (float(w) - sheet_w) * 0.5
        sy = (float(h) - sheet_h) * 0.5

        # Drop shadow + paper sheet
        cr.set_source_rgba(0.05, 0.12, 0.24, 0.22)
        cr.rectangle(sx + 3.0, sy + 4.0, sheet_w, sheet_h)
        cr.fill()
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.rectangle(sx, sy, sheet_w, sheet_h)
        cr.fill()
        cr.set_source_rgb(0.68, 0.74, 0.82)
        cr.set_line_width(1.0)
        cr.rectangle(sx + 0.5, sy + 0.5, sheet_w - 1.0, sheet_h - 1.0)
        cr.stroke()

        rects = compute_print_layout_rects(
            self.selected_layout,
            sheet_w,
            sheet_h,
            float(self._img_w),
            float(self._img_h),
            fit_to_frame=self.fit_to_frame,
        )
        for rx, ry, rw, rh in rects:
            cr.save()
            cr.rectangle(sx + rx, sy + ry, rw, rh)
            cr.clip()
            if self._surface is not None:
                dx, dy, _dw, _dh, sc = compute_print_image_placement(
                    sx + rx,
                    sy + ry,
                    rw,
                    rh,
                    float(self._img_w),
                    float(self._img_h),
                    fit_to_frame=self.fit_to_frame,
                )
                cr.translate(dx, dy)
                cr.scale(sc, sc)
                cr.set_source_surface(self._surface, 0.0, 0.0)
                cr.get_source().set_filter(cairo.FILTER_BILINEAR)
                cr.paint()
            else:
                cr.set_source_rgb(0.76, 0.86, 0.96)
                cr.paint()
            cr.restore()
            cr.set_source_rgba(0.55, 0.64, 0.76, 0.65)
            cr.set_line_width(0.75)
            cr.rectangle(sx + rx + 0.5, sy + ry + 0.5, max(1.0, rw - 1.0), max(1.0, rh - 1.0))
            cr.stroke()


def attach_win7_sprite_button(
    btn: Gtk.Button,
    sprite_file: str,
    width: int,
    height: int,
    alt_sprite_file: str | None = None,
    use_alt_cb: Callable[[], bool] | None = None,
    src_y_crop: tuple[int, int] | None = None,
) -> Gtk.DrawingArea | None:
    """Mount a 4-slot (Disabled|Normal|Hover|Pressed) Win7 PhotoViewer.dll sprite strip on a Gtk.Button."""
    primary = _load_pv_sprite(sprite_file)
    if primary is None:
        return None
    secondary = _load_pv_sprite(alt_sprite_file) if alt_sprite_file else None

    btn.add_css_class("pv-sprite-btn")
    area = Gtk.DrawingArea()
    area.set_content_width(width)
    area.set_content_height(height)
    area.set_halign(Gtk.Align.CENTER)
    area.set_valign(Gtk.Align.CENTER)

    def _draw(_widget: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        surf = secondary if (secondary is not None and use_alt_cb is not None and use_alt_cb()) else primary
        if surf is None:
            return
        sw, sh = surf.get_width(), surf.get_height()
        slot_w = sw / 4.0
        if slot_w <= 0 or sh <= 0:
            return
        y0 = 0.0
        eff_sh = float(sh)
        if src_y_crop is not None:
            cy0, cy1 = src_y_crop
            cy0 = max(0, min(sh - 1, int(cy0)))
            cy1 = max(cy0 + 1, min(sh, int(cy1)))
            y0 = float(cy0)
            eff_sh = float(cy1 - cy0)
        flags = btn.get_state_flags()
        if not btn.is_sensitive() or (flags & Gtk.StateFlags.INSENSITIVE):
            slot = 0
        elif flags & Gtk.StateFlags.ACTIVE:
            slot = 3
        elif flags & Gtk.StateFlags.PRELIGHT:
            slot = 2
        else:
            slot = 1

        scale = min(w / slot_w, h / eff_sh)
        draw_w = slot_w * scale
        draw_h = eff_sh * scale
        ox = (w - draw_w) * 0.5
        oy = (h - draw_h) * 0.5

        cr.save()
        cr.rectangle(ox, oy, draw_w, draw_h)
        cr.clip()
        cr.translate(ox - slot * draw_w, oy - y0 * scale)
        cr.scale(scale, scale)
        cr.set_source_surface(surf, 0, 0)
        cr.get_source().set_filter(cairo.FILTER_BEST)
        cr.paint()
        cr.restore()

    area.set_draw_func(_draw)
    btn.set_child(area)
    btn.connect("state-flags-changed", lambda *_a: area.queue_draw())
    btn.connect("notify::sensitive", lambda *_a: area.queue_draw())
    return area


def make_win7_glyph(
    kind: str,
    width: int = 18,
    height: int = 16,
    state_cb: Callable[[], bool] | None = None,
) -> Gtk.DrawingArea:
    """Crisp subpixel Cairo vector icons matching Windows 7 Photo Viewer exactly."""
    area = Gtk.DrawingArea()
    area.set_content_width(width)
    area.set_content_height(height)
    area.set_halign(Gtk.Align.CENTER)
    area.set_valign(Gtk.Align.CENTER)

    def _draw(widget: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        alpha = 1.0 if widget.is_sensitive() else 0.42
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.set_line_join(cairo.LINE_JOIN_ROUND)

        if kind == "zoom":
            # Win7 glossy magnifying glass + micro dropdown chevron
            cx, cy, r = 6.8, 6.6, 4.5
            lens = cairo.RadialGradient(cx - 1.5, cy - 1.6, 0.6, cx, cy, r)
            lens.add_color_stop_rgba(0.0, 1.0, 1.0, 1.0, 0.95 * alpha)
            lens.add_color_stop_rgba(0.55, 0.78, 0.92, 1.0, 0.85 * alpha)
            lens.add_color_stop_rgba(1.0, 0.56, 0.78, 0.96, 0.88 * alpha)
            cr.arc(cx, cy, r, 0, 2 * math.pi)
            cr.set_source(lens)
            cr.fill_preserve()
            cr.set_source_rgba(0.14, 0.34, 0.56, 0.95 * alpha)
            cr.set_line_width(1.35)
            cr.stroke()
            # Handle
            cr.move_to(cx + 3.4, cy + 3.4)
            cr.line_to(cx + 6.9, cy + 6.9)
            cr.set_source_rgba(0.12, 0.30, 0.52, 0.95 * alpha)
            cr.set_line_width(2.1)
            cr.stroke()
            # Micro dropdown triangle
            cr.move_to(16.0, 7.0)
            cr.line_to(20.6, 7.0)
            cr.line_to(18.3, 10.0)
            cr.close_path()
            cr.set_source_rgba(0.14, 0.32, 0.52, 0.92 * alpha)
            cr.fill()

        elif kind == "actual_fit":
            # Picture frame that shows 1:1 expand when in Fit mode, or inward fit arrows when zoomed
            is_fit = state_cb() if state_cb else True
            cr.rectangle(2.5, 2.5, w - 5.0, h - 5.0)
            bg = cairo.LinearGradient(0, 2.5, 0, h - 2.5)
            bg.add_color_stop_rgba(0.0, 0.96, 0.99, 1.0, 0.95 * alpha)
            bg.add_color_stop_rgba(1.0, 0.74, 0.88, 0.99, 0.92 * alpha)
            cr.set_source(bg)
            cr.fill_preserve()
            cr.set_source_rgba(0.16, 0.38, 0.62, 0.94 * alpha)
            cr.set_line_width(1.25)
            cr.stroke()

            cr.set_source_rgba(0.10, 0.34, 0.60, 0.96 * alpha)
            cr.set_line_width(1.3)
            if is_fit:
                # Draw subtle crisp "1:1" bars inside frame
                for bx in (6.2, 11.8):
                    cr.move_to(bx, 5.2)
                    cr.line_to(bx, 10.8)
                    cr.stroke()
                for by in (6.8, 9.4):
                    cr.arc(9.0, by, 0.75, 0, 2 * math.pi)
                    cr.fill()
            else:
                # Draw 4 inward corner brackets ("Fit to Window")
                cr.move_to(5.0, 5.2)
                cr.line_to(7.5, 7.5)
                cr.move_to(w - 5.0, 5.2)
                cr.line_to(w - 7.5, 7.5)
                cr.move_to(5.0, h - 5.2)
                cr.line_to(7.5, h - 7.5)
                cr.move_to(w - 5.0, h - 5.2)
                cr.line_to(w - 7.5, h - 7.5)
                cr.stroke()

        elif kind in ("prev", "next"):
            # Iconic Win7 sculpted sapphire-slate horizontal arrow
            pts_left = [
                (2.2, 8.0),
                (8.2, 3.0),
                (8.2, 5.9),
                (13.6, 5.9),
                (13.6, 10.1),
                (8.2, 10.1),
                (8.2, 13.0),
            ]
            pts = pts_left if kind == "prev" else [(w - x, y) for (x, y) in pts_left]

            # Subtle white etched bevel underneath
            cr.save()
            cr.translate(0.0, 0.9)
            cr.move_to(*pts[0])
            for px, py in pts[1:]:
                cr.line_to(px, py)
            cr.close_path()
            cr.set_source_rgba(1.0, 1.0, 1.0, 0.75 * alpha)
            cr.fill()
            cr.restore()

            # Deep sapphire-navy glossy gradient arrow fill
            grad = cairo.LinearGradient(0, 3.0, 0, 13.0)
            grad.add_color_stop_rgba(0.0, 0.24, 0.48, 0.76, 0.98 * alpha)
            grad.add_color_stop_rgba(0.5, 0.11, 0.31, 0.56, 0.98 * alpha)
            grad.add_color_stop_rgba(1.0, 0.08, 0.22, 0.44, 0.98 * alpha)
            cr.move_to(*pts[0])
            for px, py in pts[1:]:
                cr.line_to(px, py)
            cr.close_path()
            cr.set_source(grad)
            cr.fill()

        elif kind == "play_orb":
            # Windows 7 Crystal-Blue Play Orb upper crescent specular gloss,
            # lower aqua caustic bounce glow, and luminous white Play/Pause glyph
            cx, cy = w / 2.0, h / 2.0
            rad = min(w, h) / 2.0 - 0.6

            cr.save()
            cr.arc(cx, cy, rad, 0, 2 * math.pi)
            cr.clip()

            # Upper curved white crescent glass reflection
            cr.save()
            cr.translate(cx, cy * 0.52)
            cr.scale(rad * 0.84, rad * 0.48)
            cr.arc(0, 0, 1.0, 0, 2 * math.pi)
            cr.restore()
            cres = cairo.LinearGradient(0, 1.0, 0, cy + 1.0)
            cres.add_color_stop_rgba(0.0, 1.0, 1.0, 1.0, 0.90)
            cres.add_color_stop_rgba(0.58, 0.92, 0.98, 1.0, 0.40)
            cres.add_color_stop_rgba(1.0, 0.84, 0.96, 1.0, 0.05)
            cr.set_source(cres)
            cr.fill()

            # Lower bright cyan caustic bounce glow
            caustic = cairo.RadialGradient(cx, h - 3.5, 1.0, cx, h - 3.5, rad * 0.78)
            caustic.add_color_stop_rgba(0.0, 0.76, 0.98, 1.0, 0.68)
            caustic.add_color_stop_rgba(0.55, 0.40, 0.88, 1.0, 0.26)
            caustic.add_color_stop_rgba(1.0, 0.20, 0.72, 1.0, 0.0)
            cr.set_source(caustic)
            cr.rectangle(0, 0, w, h)
            cr.fill()

            # Subtle crystal inner ring
            cr.arc(cx, cy, rad - 0.8, 0, 2 * math.pi)
            cr.set_source_rgba(1.0, 1.0, 1.0, 0.36)
            cr.set_line_width(1.0)
            cr.stroke()
            cr.restore()

            playing = state_cb() if state_cb else False
            if playing:
                # Crisp glowing Pause bars
                for bx in (cx - 4.8, cx + 1.8):
                    cr.rectangle(bx, cy - 6.0 + 0.9, 3.2, 12.0)
                    cr.set_source_rgba(0.0, 0.14, 0.36, 0.56)
                    cr.fill()
                    cr.rectangle(bx, cy - 6.0, 3.2, 12.0)
                    cr.set_source_rgba(1.0, 1.0, 1.0, 0.98)
                    cr.fill()
            else:
                # Crisp glowing Play triangle (optically centered)
                tri = [(cx - 4.2, cy - 7.4), (cx + 7.8, cy), (cx - 4.2, cy + 7.4)]
                # Deep sapphire drop shadow
                cr.save()
                cr.translate(0.0, 1.0)
                cr.move_to(*tri[0])
                cr.line_to(*tri[1])
                cr.line_to(*tri[2])
                cr.close_path()
                cr.set_source_rgba(0.0, 0.14, 0.38, 0.62)
                cr.fill()
                cr.restore()
                # Subtle cyan halo
                cr.move_to(*tri[0])
                cr.line_to(*tri[1])
                cr.line_to(*tri[2])
                cr.close_path()
                cr.set_source_rgba(0.76, 0.96, 1.0, 0.50)
                cr.set_line_width(2.0)
                cr.stroke_preserve()
                # Pure white luminous triangle
                cr.set_source_rgba(1.0, 1.0, 1.0, 0.99 * alpha)
                cr.fill()

        elif kind in ("rot_ccw", "rot_cw"):
            # Authentic Win7 rotate icon: miniature sky-blue photo card + curved blue arrow
            flip = -1.0 if kind == "rot_cw" else 1.0
            cr.save()
            cr.translate(w / 2.0, h / 2.0)
            cr.scale(flip, 1.0)
            cr.translate(-w / 2.0, -h / 2.0)

            # Small photo card on right-bottom
            cr.rectangle(8.5, 6.0, 7.2, 7.2)
            card_grad = cairo.LinearGradient(8.5, 6.0, 8.5, 13.2)
            card_grad.add_color_stop_rgba(0.0, 0.94, 0.98, 1.0, 0.95 * alpha)
            card_grad.add_color_stop_rgba(1.0, 0.68, 0.85, 0.98, 0.95 * alpha)
            cr.set_source(card_grad)
            cr.fill_preserve()
            cr.set_source_rgba(0.18, 0.42, 0.68, 0.92 * alpha)
            cr.set_line_width(1.1)
            cr.stroke()

            # Curved counter-clockwise arrow swooping from top-right to mid-left
            cr.set_source_rgba(0.10, 0.42, 0.78, 0.98 * alpha)
            cr.set_line_width(1.75)
            cr.arc_negative(9.5, 8.2, 5.4, -0.45 * math.pi, 0.92 * math.pi)
            cr.stroke()
            # Arrowhead pointing down-left
            cr.move_to(2.0, 8.6)
            cr.line_to(4.6, 11.4)
            cr.line_to(6.6, 8.2)
            cr.close_path()
            cr.fill()
            cr.restore()

        elif kind == "delete":
            # Crisp Win7 crimson-tinted X delete glyph
            pad = 4.2
            cr.move_to(pad, pad)
            cr.line_to(w - pad, h - pad)
            cr.move_to(w - pad, pad)
            cr.line_to(pad, h - pad)
            cr.set_source_rgba(0.74, 0.22, 0.22, 0.95 * alpha)
            cr.set_line_width(2.05)
            cr.stroke()

        elif kind in ("hud_prev", "hud_next"):
            pts_left = [(3.0, 8.0), (10.5, 3.0), (10.5, 13.0)]
            pts = pts_left if kind == "hud_prev" else [(w - x, y) for (x, y) in pts_left]
            cr.move_to(*pts[0])
            cr.line_to(*pts[1])
            cr.line_to(*pts[2])
            cr.close_path()
            cr.set_source_rgba(0.95, 0.98, 1.0, 0.94 * alpha)
            cr.fill()

        elif kind == "hud_play":
            paused = state_cb() if state_cb else False
            cx, cy = w / 2.0, h / 2.0
            cr.set_source_rgba(1.0, 1.0, 1.0, 0.98)
            if paused:
                cr.move_to(cx - 3.5, cy - 6.0)
                cr.line_to(cx + 6.5, cy)
                cr.line_to(cx - 3.5, cy + 6.0)
                cr.close_path()
                cr.fill()
            else:
                cr.rectangle(cx - 4.4, cy - 5.5, 2.9, 11.0)
                cr.rectangle(cx + 1.5, cy - 5.5, 2.9, 11.0)
                cr.fill()

        elif kind == "hud_exit":
            pad = 4.2
            cr.move_to(pad, pad)
            cr.line_to(w - pad, h - pad)
            cr.move_to(w - pad, pad)
            cr.line_to(pad, h - pad)
            cr.set_source_rgba(0.96, 0.98, 1.0, 0.92 * alpha)
            cr.set_line_width(1.8)
            cr.stroke()

        elif kind == "help":
            # Authentic Windows 7 18px glossy sapphire-blue circular '?' help orb
            cx, cy = w * 0.5, h * 0.5
            r = min(w, h) * 0.46
            s = r / 8.5

            # Soft drop shadow under orb
            cr.save()
            cr.arc(cx, cy + 0.55 * s, r, 0.0, math.tau)
            cr.set_source_rgba(0.03, 0.14, 0.34, 0.24 * alpha)
            cr.fill()
            cr.restore()

            # 3D glossy sapphire sphere
            cr.save()
            cr.arc(cx, cy, r, 0.0, math.tau)
            sphere = cairo.LinearGradient(cx, cy - r, cx, cy + r)
            sphere.add_color_stop_rgba(0.00, 0.50, 0.84, 1.00, 0.99 * alpha)
            sphere.add_color_stop_rgba(0.45, 0.14, 0.52, 0.88, 0.99 * alpha)
            sphere.add_color_stop_rgba(0.50, 0.05, 0.32, 0.72, 0.99 * alpha)
            sphere.add_color_stop_rgba(1.00, 0.18, 0.62, 0.96, 0.99 * alpha)
            cr.set_source(sphere)
            cr.fill_preserve()
            cr.clip()

            glow = cairo.RadialGradient(cx, cy + r * 0.72, 0.4 * s, cx, cy + r * 0.72, r * 0.95)
            glow.add_color_stop_rgba(0.0, 0.60, 0.94, 1.00, 0.72 * alpha)
            glow.add_color_stop_rgba(1.0, 0.14, 0.60, 0.95, 0.0)
            cr.set_source(glow)
            cr.paint()

            cr.save()
            cr.translate(cx, cy - r * 0.44)
            cr.scale(1.0, 0.60)
            cr.arc(0.0, 0.0, r * 0.86, 0.0, math.tau)
            dome = cairo.LinearGradient(0.0, -r * 0.86, 0.0, r * 0.86)
            dome.add_color_stop_rgba(0.0, 1.0, 1.0, 1.0, 0.88 * alpha)
            dome.add_color_stop_rgba(1.0, 1.0, 1.0, 1.0, 0.08 * alpha)
            cr.set_source(dome)
            cr.fill()
            cr.restore()
            cr.restore()

            cr.arc(cx, cy, r - 0.35, 0.0, math.tau)
            cr.set_source_rgba(0.04, 0.24, 0.52, 0.94 * alpha)
            cr.set_line_width(1.0)
            cr.stroke()

            cr.arc(cx, cy, r - 1.15, 0.0, math.tau)
            cr.set_source_rgba(1.0, 1.0, 1.0, 0.46 * alpha)
            cr.set_line_width(0.75)
            cr.stroke()

            def _trace_q(dy: float) -> None:
                cr.move_to(cx - 2.25 * s, cy - 2.15 * s + dy)
                cr.curve_to(
                    cx - 2.15 * s,
                    cy - 4.60 * s + dy,
                    cx + 2.35 * s,
                    cy - 4.60 * s + dy,
                    cx + 2.35 * s,
                    cy - 2.05 * s + dy,
                )
                cr.curve_to(
                    cx + 2.35 * s,
                    cy - 0.50 * s + dy,
                    cx + 0.05 * s,
                    cy - 0.20 * s + dy,
                    cx + 0.05 * s,
                    cy + 1.30 * s + dy,
                )

            cr.set_line_width(1.95 * s)
            _trace_q(0.70 * s)
            cr.set_source_rgba(0.02, 0.10, 0.24, 0.60 * alpha)
            cr.stroke()
            cr.arc(cx + 0.05 * s, cy + 4.00 * s + 0.70 * s, 1.10 * s, 0.0, math.tau)
            cr.fill()

            _trace_q(0.0)
            cr.set_source_rgba(1.0, 1.0, 1.0, 0.98 * alpha)
            cr.stroke()
            cr.arc(cx + 0.05 * s, cy + 4.00 * s, 1.10 * s, 0.0, math.tau)
            cr.fill()

    area.set_draw_func(_draw)
    return area


# ---------------------------------------------------------------------------
# Main Aero7 Photo Viewer Window
# ---------------------------------------------------------------------------


class Aero7PhotoViewerWindow(Aero7AppWindow):
    def __init__(
        self,
        app: Gtk.Application,
        initial_path: Path | None = None,
        start_slideshow: bool = False,
        defer_load: bool = False,
    ) -> None:
        super().__init__(
            app=app,
            title="Windows Photo Viewer",
            icon_name="aero7-photoviewer",
            width=1040,
            height=700,
            show_min=True,
            show_max=True,
            extra_css=Path(__file__).resolve().parent / "photoviewer.css",
            dwm_extended_margins=(9, 9, 36, 56),
        )
        self.add_css_class("aero7-pv-window")
        self.set_size_request(560, 420)

        self.i18n = BaseI18n(STRINGS, self.gsettings)
        if self.gsettings is not None:
            try:
                self.gsettings.connect("changed::theme-language", self._on_lang_changed)
            except Exception:
                pass

        # Photo & viewport state
        self.siblings: list[Path] = []
        self.current_index: int = -1
        self.current_path: Path | None = None
        self._pixbuf: GdkPixbuf.Pixbuf | None = None
        self._cairo_surface: cairo.ImageSurface | None = None
        self._img_w: int = 0
        self._img_h: int = 0
        self._has_alpha: bool = False
        self._file_size: int = 0
        self._file_mtime: float = 0.0
        self._file_format: str = ""
        self._exif_data: dict[str, str] = {}
        self.rotation_deg: int = 0
        self._rotation_dirty: bool = False
        self._rot_prompt_open: bool = False
        self._force_closing: bool = False

        # Multi-frame animation playback (GIF / WebP) & multi-page TIFF navigation
        self._anim: GdkPixbuf.PixbufAnimation | None = None
        self._anim_iter: GdkPixbuf.PixbufAnimationIter | None = None
        self._anim_timer: int = 0
        self._tiff_raw_bytes: bytes | None = None
        self._page_count: int = 1
        self._page_index: int = 0
        self._last_print_layout: str = "full_page"

        self.fit_mode: bool = True
        self.zoom: float = 1.0
        self.pan_x: float = 0.0
        self.pan_y: float = 0.0
        self._hover_x: float = 0.0
        self._hover_y: float = 0.0
        self._drag_start_pan: tuple[float, float] = (0.0, 0.0)
        self._last_reported_pct: int = -1
        self._syncing_slider: bool = False

        # Background asynchronous LRU preload cache for +/-2 sibling photos
        self._preload_cache = PhotoPreloadCache(max_entries=PRELOAD_CACHE_MAX)
        self._cache_dir: Path | None = None
        self._load_gen: int = 0
        self._sibling_scan_gen: int = 0
        # Scaled display surface cache keyed by (surface_id, draw_w, draw_h)
        self._display_cache: OrderedDict[tuple[int, int, int], cairo.ImageSurface] = OrderedDict()

        # Non-destructive interactive crop mode state (in image pixel coordinates)
        self.crop_mode: bool = False
        self._crop_rect: list[float] | None = None
        self._crop_drag_mode: str | None = None
        self._crop_drag_start_w: tuple[float, float] = (0.0, 0.0)
        self._crop_drag_anchor_img: tuple[float, float] = (0.0, 0.0)
        self._crop_drag_start_rect: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)
        self._syncing_crop_toggle: bool = False

        # Session print settings persistence
        self._print_settings: Gtk.PrintSettings | None = None
        self._page_setup: Gtk.PageSetup | None = None

        # Checkerboard patterns for transparent images
        self._checker_light = _make_checker_pattern(dark=False)
        self._checker_dark = _make_checker_pattern(dark=True)

        # Slideshow & animation state
        self.slideshow_active: bool = False
        self.slideshow_paused: bool = False
        self.slideshow_interval_ms: int = SLIDESHOW_INTERVAL_MS
        self.slideshow_shuffle: bool = False
        self.slideshow_loop: bool = True
        self._slideshow_order: list[int] = []
        self._slideshow_timer: int = 0
        self._hud_hide_timer: int = 0
        self._toast_timer: int = 0
        self._fade_timer: int = 0
        self._fade_alpha: float = 1.0
        self._fade_from_surface: cairo.ImageSurface | None = None
        self._fade_from_size: tuple[int, int, bool] = (0, 0, False)

        # Build UI regions
        self._build_command_bar()
        self._build_crop_bar()
        self._build_canvas_area()
        self._build_footer_bar()
        self._bind_shortcuts()

        self.connect("close-request", self._on_close_request)
        self.connect("notify::fullscreened", self._on_fullscreen_changed)

        self._apply_i18n()
        self._sync_controls()

        if initial_path is not None:
            if defer_load:
                self._begin_deferred_initial_load(initial_path, start_slideshow)
            else:
                loaded = self.load_path(initial_path, rescan=True)
                if loaded and start_slideshow:
                    GLib.idle_add(self._start_slideshow)

    # ------------------------------------------------------------------
    # UI Construction
    # ------------------------------------------------------------------

    def _build_command_bar(self) -> None:
        # 1:1 Windows 7 Photo Viewer top ice-blue command bar (36px outer height @ Win7 125%)
        self.cmd_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        self.cmd_bar.add_css_class("pv-command-bar")

        self.btn_file = Gtk.Button()
        self.btn_file.add_css_class("pv-cmd-btn")
        self.btn_file.set_focus_on_click(False)
        self.cmd_bar.append(self.btn_file)

        self.btn_print = Gtk.Button()
        self.btn_print.add_css_class("pv-cmd-btn")
        self.btn_print.set_focus_on_click(False)
        self.cmd_bar.append(self.btn_print)

        self.btn_open_with = Gtk.Button()
        self.btn_open_with.add_css_class("pv-cmd-btn")
        self.btn_open_with.set_focus_on_click(False)
        self.cmd_bar.append(self.btn_open_with)

        # Authentic Win32 hover-switching & Left/Right arrow switching across File / Print / Open
        self.menu_bar_ctrl = Win32MenuBarController(menubar=self.cmd_bar, window=self)
        self.menu_bar_ctrl.register(self.btn_file, self._build_file_popover)
        self.menu_bar_ctrl.register(self.btn_print, self._build_print_popover)
        self.menu_bar_ctrl.register(self.btn_open_with, self._build_open_popover)

        sep2 = Gtk.Box()
        sep2.add_css_class("pv-cmd-sep")
        self.cmd_bar.append(sep2)

        self.btn_cmd_crop = Gtk.ToggleButton()
        self.btn_cmd_crop.add_css_class("pv-cmd-btn")
        self.btn_cmd_crop.set_focus_on_click(False)
        self.btn_cmd_crop.connect("toggled", self._on_crop_toggled)
        self.cmd_bar.append(self.btn_cmd_crop)

        self.btn_info = Gtk.Button()
        self.btn_info.add_css_class("pv-cmd-btn")
        self.btn_info.set_focus_on_click(False)
        self.btn_info.connect("clicked", self._show_info_popover)
        self.cmd_bar.append(self.btn_info)

        # Multi-page TIFF page navigation controls (visible only on multi-page TIFFs)
        self.tiff_page_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=3)
        self.tiff_page_box.add_css_class("pv-tiff-page-box")
        self.tiff_page_box.set_valign(Gtk.Align.CENTER)
        self.tiff_page_box.set_visible(False)

        self.btn_page_prev = Gtk.Button(label="◀")
        self.btn_page_prev.add_css_class("pv-cmd-btn")
        self.btn_page_prev.add_css_class("pv-page-btn")
        self.btn_page_prev.set_focus_on_click(False)
        self.btn_page_prev.connect("clicked", lambda _b: self.go_prev_page())
        self.tiff_page_box.append(self.btn_page_prev)

        self.tiff_page_lbl = Gtk.Label(label="")
        self.tiff_page_lbl.add_css_class("pv-page-indicator")
        self.tiff_page_box.append(self.tiff_page_lbl)

        self.btn_page_next = Gtk.Button(label="▶")
        self.btn_page_next.add_css_class("pv-cmd-btn")
        self.btn_page_next.add_css_class("pv-page-btn")
        self.btn_page_next.set_focus_on_click(False)
        self.btn_page_next.connect("clicked", lambda _b: self.go_next_page())
        self.tiff_page_box.append(self.btn_page_next)
        self.cmd_bar.append(self.tiff_page_box)

        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        self.cmd_bar.append(spacer)

        self.btn_help = Gtk.Button()
        self.btn_help.add_css_class("pv-help-orb")
        self.btn_help.set_valign(Gtk.Align.CENTER)
        self.btn_help.set_focus_on_click(False)
        self.btn_help.set_child(make_win7_glyph("help", 16, 16))
        self.btn_help.connect("clicked", lambda _b: self._show_about_dialog())
        self.cmd_bar.append(self.btn_help)

        self.client_box.append(self.cmd_bar)

    def _build_crop_bar(self) -> None:
        """Contextual Win7 ice-blue sub-bar shown only during non-destructive Crop mode."""
        self.crop_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.crop_bar.add_css_class("pv-crop-bar")
        self.crop_bar.set_visible(False)

        self.crop_size_lbl = Gtk.Label(xalign=0.0)
        self.crop_size_lbl.add_css_class("pv-crop-size")
        self.crop_bar.append(self.crop_size_lbl)

        self.crop_hint_lbl = Gtk.Label(xalign=0.0)
        self.crop_hint_lbl.add_css_class("pv-crop-hint")
        self.crop_hint_lbl.set_ellipsize(Pango.EllipsizeMode.END)
        self.crop_hint_lbl.set_hexpand(True)
        self.crop_bar.append(self.crop_hint_lbl)

        self.btn_crop_reset = Gtk.Button()
        self.btn_crop_reset.add_css_class("aero7-win7-btn")
        self.btn_crop_reset.add_css_class("pv-crop-action")
        self.btn_crop_reset.connect("clicked", lambda _b: self._reset_crop_rect())
        self.crop_bar.append(self.btn_crop_reset)

        self.btn_crop_save = Gtk.Button()
        self.btn_crop_save.add_css_class("aero7-win7-btn")
        self.btn_crop_save.add_css_class("primary")
        self.btn_crop_save.add_css_class("pv-crop-action")
        self.btn_crop_save.connect("clicked", lambda _b: self._save_cropped_copy_dialog())
        self.crop_bar.append(self.btn_crop_save)

        self.btn_crop_cancel = Gtk.Button()
        self.btn_crop_cancel.add_css_class("aero7-win7-btn")
        self.btn_crop_cancel.add_css_class("pv-crop-action")
        self.btn_crop_cancel.connect("clicked", lambda _b: self._exit_crop_mode())
        self.crop_bar.append(self.btn_crop_cancel)

        self.client_box.append(self.crop_bar)

    def _build_canvas_area(self) -> None:
        self.stage_overlay = Gtk.Overlay()
        self.stage_overlay.add_css_class("pv-canvas-stage")
        self.stage_overlay.set_hexpand(True)
        self.stage_overlay.set_vexpand(True)

        # Primary Cairo Photo Canvas
        self.canvas = Gtk.DrawingArea()
        self.canvas.set_hexpand(True)
        self.canvas.set_vexpand(True)
        self.canvas.set_focusable(True)
        self.canvas.set_draw_func(self._draw_canvas)
        self.stage_overlay.set_child(self.canvas)

        # Mouse wheel zoom (10%-800%)
        scroll_ctrl = Gtk.EventControllerScroll.new(Gtk.EventControllerScrollFlags.VERTICAL)
        scroll_ctrl.connect("scroll", self._on_canvas_scroll)
        self.canvas.add_controller(scroll_ctrl)

        # Hover cursor tracking & slideshow HUD auto-show
        motion_ctrl = Gtk.EventControllerMotion()
        motion_ctrl.connect("motion", self._on_canvas_motion)
        self.canvas.add_controller(motion_ctrl)

        # Click-and-drag panning when zoomed
        drag_ctrl = Gtk.GestureDrag()
        drag_ctrl.set_button(1)
        drag_ctrl.connect("drag-begin", self._on_drag_begin)
        drag_ctrl.connect("drag-update", self._on_drag_update)
        drag_ctrl.connect("drag-end", self._on_drag_end)
        self.canvas.add_controller(drag_ctrl)

        # Double-click fit/1:1 toggle (or exit slideshow)
        click_left = Gtk.GestureClick()
        click_left.set_button(1)
        click_left.connect("pressed", self._on_canvas_left_click)
        self.canvas.add_controller(click_left)

        # Right-click context menu
        click_right = Gtk.GestureClick()
        click_right.set_button(3)
        click_right.connect("pressed", self._on_canvas_right_click)
        self.canvas.add_controller(click_right)

        # Drag-and-drop image files from Explorer/desktop
        drop_target = Gtk.DropTarget(actions=Gdk.DragAction.COPY)
        drop_target.set_gtypes([Gdk.FileList, Gio.File])
        drop_target.connect("drop", self._on_file_drop)
        self.canvas.add_controller(drop_target)

        # Pure #EEF3FA cardless Win7 centered Empty prompt (no white box / no drop shadow)
        self.empty_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.empty_card.add_css_class("pv-empty-prompt")
        self.empty_card.set_halign(Gtk.Align.CENTER)
        self.empty_card.set_valign(Gtk.Align.CENTER)

        self.empty_title_lbl = Gtk.Label()
        self.empty_title_lbl.add_css_class("pv-empty-title")
        self.empty_title_lbl.set_justify(Gtk.Justification.CENTER)
        self.empty_card.append(self.empty_title_lbl)

        self.empty_sub_lbl = Gtk.Label()
        self.empty_sub_lbl.add_css_class("pv-empty-sub")
        self.empty_sub_lbl.set_wrap(True)
        self.empty_sub_lbl.set_max_width_chars(54)
        self.empty_sub_lbl.set_justify(Gtk.Justification.CENTER)
        self.empty_card.append(self.empty_sub_lbl)

        self.btn_empty_open = Gtk.Button()
        self.btn_empty_open.add_css_class("cp-win7-link")
        self.btn_empty_open.add_css_class("pv-empty-open-link")
        self.btn_empty_open.set_halign(Gtk.Align.CENTER)
        self.btn_empty_open.set_margin_top(4)
        self.btn_empty_open.set_focus_on_click(False)
        self.btn_empty_open.connect("clicked", lambda _b: self._open_file_dialog())
        self.empty_card.append(self.btn_empty_open)

        self.stage_overlay.add_overlay(self.empty_card)

        # Pure #EEF3FA cardless Win7 centered Error text (no white box / no warning icon card)
        self.error_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.error_card.add_css_class("pv-error-prompt")
        self.error_card.set_halign(Gtk.Align.CENTER)
        self.error_card.set_valign(Gtk.Align.CENTER)
        self.error_card.set_visible(False)

        self.error_lbl = Gtk.Label()
        self.error_lbl.add_css_class("pv-error-text")
        self.error_lbl.set_wrap(True)
        self.error_lbl.set_max_width_chars(58)
        self.error_lbl.set_justify(Gtk.Justification.CENTER)
        self.error_card.append(self.error_lbl)

        self.stage_overlay.add_overlay(self.error_card)

        # Subtle Win7 top-center toast notification
        self.toast_lbl = Gtk.Label()
        self.toast_lbl.add_css_class("pv-toast")
        self.toast_lbl.set_halign(Gtk.Align.CENTER)
        self.toast_lbl.set_valign(Gtk.Align.START)
        self.toast_lbl.set_visible(False)
        self.stage_overlay.add_overlay(self.toast_lbl)

        # Slideshow Floating Dark Glass HUD
        self.slideshow_hud = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.slideshow_hud.add_css_class("pv-slideshow-hud")
        self.slideshow_hud.set_halign(Gtk.Align.CENTER)
        self.slideshow_hud.set_valign(Gtk.Align.END)
        self.slideshow_hud.set_visible(False)

        self.btn_hud_prev = Gtk.Button()
        self.btn_hud_prev.add_css_class("pv-hud-btn")
        self.btn_hud_prev.set_child(make_win7_glyph("hud_prev", 14, 16))
        self.btn_hud_prev.connect("clicked", lambda _b: self.go_prev())
        self.slideshow_hud.append(self.btn_hud_prev)

        self.btn_hud_play = Gtk.Button()
        self.btn_hud_play.add_css_class("pv-hud-play")
        self.hud_play_glyph = make_win7_glyph("hud_play", 18, 18, state_cb=lambda: self.slideshow_paused)
        self.btn_hud_play.set_child(self.hud_play_glyph)
        self.btn_hud_play.connect("clicked", lambda _b: self._toggle_slideshow_pause())
        self.slideshow_hud.append(self.btn_hud_play)

        self.btn_hud_next = Gtk.Button()
        self.btn_hud_next.add_css_class("pv-hud-btn")
        self.btn_hud_next.set_child(make_win7_glyph("hud_next", 14, 16))
        self.btn_hud_next.connect("clicked", lambda _b: self.go_next())
        self.slideshow_hud.append(self.btn_hud_next)

        hud_sep1 = Gtk.Box()
        hud_sep1.add_css_class("pv-hud-sep")
        self.slideshow_hud.append(hud_sep1)

        self.hud_counter_lbl = Gtk.Label(label="")
        self.hud_counter_lbl.add_css_class("pv-hud-counter")
        self.slideshow_hud.append(self.hud_counter_lbl)

        hud_sep2 = Gtk.Box()
        hud_sep2.add_css_class("pv-hud-sep")
        self.slideshow_hud.append(hud_sep2)

        self.btn_hud_exit = Gtk.Button()
        self.btn_hud_exit.add_css_class("pv-hud-btn")
        self.btn_hud_exit.set_child(make_win7_glyph("hud_exit", 16, 16))
        self.btn_hud_exit.connect("clicked", lambda _b: self._stop_slideshow())
        self.slideshow_hud.append(self.btn_hud_exit)

        self.stage_overlay.add_overlay(self.slideshow_hud)

        self.client_box.append(self.stage_overlay)

    def _build_footer_bar(self) -> None:
        """Iconic 54px Windows 7 Bottom Pale Ice-Blue Aero Glass Control Bar (Win7 125%)."""
        self.footer_bar = Gtk.CenterBox()
        self.footer_bar.add_css_class("pv-footer")

        # Left compact status readout (e.g. "3 / 12 · 1920 × 1080 · 100%")
        self.status_lbl = Gtk.Label(xalign=0.0)
        self.status_lbl.add_css_class("pv-status-label")
        self.status_lbl.set_ellipsize(Pango.EllipsizeMode.END)
        self.status_lbl.set_max_width_chars(30)
        self.status_lbl.set_valign(Gtk.Align.CENTER)
        self.footer_bar.set_start_widget(self.status_lbl)

        # Centerpiece: Symmetric 30px Sculpted Silver-Wing Capsule + Centered 44px Protruding Play Orb
        chrome_sprites = load_pv_chrome_sprites()
        wing_backdrop = _make_pv_capsule_backdrop(chrome_sprites)
        collar_sprite = _make_pv_orb_collar_sprite(chrome_sprites.get("orb_collar"))

        capsule_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        capsule_row.add_css_class("pv-capsule-row")
        if wing_backdrop is not None:
            capsule_row.add_css_class("pv-has-wing-sprites")
        capsule_row.set_halign(Gtk.Align.CENTER)
        capsule_row.set_valign(Gtk.Align.CENTER)

        # Left wing: Zoom Popover (🔍▾) + Actual Size / Fit toggle
        cap_left = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        cap_left.add_css_class("pv-cap-left")
        cap_left.set_valign(Gtk.Align.CENTER)

        self.btn_zoom_pop = Gtk.Button()
        self.btn_zoom_pop.add_css_class("pv-cap-tool")
        self.btn_zoom_pop.set_focus_on_click(False)
        if attach_win7_sprite_button(self.btn_zoom_pop, "pv-zoom.png", 32, 22) is None:
            self.btn_zoom_pop.set_child(make_win7_glyph("zoom", 18, 14))
        self.btn_zoom_pop.connect("clicked", self._show_zoom_popover)
        cap_left.append(self.btn_zoom_pop)

        self.btn_fit_toggle = Gtk.Button()
        self.btn_fit_toggle.add_css_class("pv-cap-tool")
        self.btn_fit_toggle.set_focus_on_click(False)
        self.fit_glyph = attach_win7_sprite_button(
            self.btn_fit_toggle,
            "pv-actual.png",
            24,
            22,
            alt_sprite_file="pv-fit.png",
            use_alt_cb=lambda: not self.fit_mode,
        )
        if self.fit_glyph is None:
            self.fit_glyph = make_win7_glyph("actual_fit", 15, 14, state_cb=lambda: self.fit_mode)
            self.btn_fit_toggle.set_child(self.fit_glyph)
        self.btn_fit_toggle.connect("clicked", lambda _b: self.toggle_actual_fit())
        cap_left.append(self.btn_fit_toggle)
        capsule_row.append(cap_left)

        # Center Trio Overlay: symmetric [◀ | gap | ▶] + sculpted collar + dead-centered 36px Play Orb
        trio_overlay = Gtk.Overlay()
        trio_overlay.add_css_class("pv-trio-overlay")
        trio_overlay.set_valign(Gtk.Align.CENTER)

        cap_mid = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        cap_mid.add_css_class("pv-cap-mid")
        cap_mid.set_valign(Gtk.Align.CENTER)

        has_nav_sprites = _load_pv_sprite("pv-play-orb.png") is not None

        self.btn_prev = Gtk.Button()
        self.btn_prev.add_css_class("pv-nav-prev")
        self.btn_prev.set_focus_on_click(False)
        if attach_win7_sprite_button(self.btn_prev, "pv-prev.png", 44, 22) is None:
            self.btn_prev.set_child(make_win7_glyph("prev", 14, 14))
        self.btn_prev.connect("clicked", lambda _b: self.go_prev())
        cap_mid.append(self.btn_prev)

        orb_gap = Gtk.Box()
        orb_gap.add_css_class("pv-orb-gap")
        if has_nav_sprites:
            orb_gap.add_css_class("pv-sprite-gap")
        cap_mid.append(orb_gap)

        self.btn_next = Gtk.Button()
        self.btn_next.add_css_class("pv-nav-next")
        self.btn_next.set_focus_on_click(False)
        if attach_win7_sprite_button(self.btn_next, "pv-next.png", 44, 22) is None:
            self.btn_next.set_child(make_win7_glyph("next", 14, 14))
        self.btn_next.connect("clicked", lambda _b: self.go_next())
        cap_mid.append(self.btn_next)

        trio_overlay.set_child(cap_mid)

        # Sculpted circular silver-glass outer collar wrapping the protruding 36px Play Orb
        if collar_sprite is not None:
            trio_overlay.add_overlay(collar_sprite)
        else:
            orb_collar = Gtk.Box()
            orb_collar.add_css_class("pv-orb-collar")
            orb_collar.set_halign(Gtk.Align.CENTER)
            orb_collar.set_valign(Gtk.Align.CENTER)
            orb_collar.set_can_target(False)
            trio_overlay.add_overlay(orb_collar)

        # Oversized Protruding Crystal-Blue Play Slideshow Orb (36px, strictly vertically centered)
        self.btn_play_orb = Gtk.Button()
        self.btn_play_orb.add_css_class("pv-play-orb")
        self.btn_play_orb.set_halign(Gtk.Align.CENTER)
        self.btn_play_orb.set_valign(Gtk.Align.CENTER)
        self.btn_play_orb.set_focus_on_click(False)
        self.play_orb_glyph = attach_win7_sprite_button(
            self.btn_play_orb,
            "pv-play-orb.png",
            36,
            37,
            src_y_crop=(5, 57),
        )
        if self.play_orb_glyph is None:
            self.play_orb_glyph = make_win7_glyph(
                "play_orb",
                34,
                34,
                state_cb=lambda: self.slideshow_active and not self.slideshow_paused,
            )
            self.btn_play_orb.set_child(self.play_orb_glyph)
        self.btn_play_orb.connect("clicked", lambda _b: self._toggle_slideshow())
        trio_overlay.add_overlay(self.btn_play_orb)
        capsule_row.append(trio_overlay)

        # Right wing: Rotate CCW, Rotate CW | Red Delete (single thin Win7 divider before X)
        cap_right = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        cap_right.add_css_class("pv-cap-right")
        cap_right.set_valign(Gtk.Align.CENTER)

        self.btn_rot_ccw = Gtk.Button()
        self.btn_rot_ccw.add_css_class("pv-cap-tool")
        self.btn_rot_ccw.set_focus_on_click(False)
        if attach_win7_sprite_button(self.btn_rot_ccw, "pv-rot-ccw.png", 23, 22) is None:
            self.btn_rot_ccw.set_child(make_win7_glyph("rot_ccw", 15, 14))
        self.btn_rot_ccw.connect("clicked", lambda _b: self.rotate_ccw())
        cap_right.append(self.btn_rot_ccw)

        self.btn_rot_cw = Gtk.Button()
        self.btn_rot_cw.add_css_class("pv-cap-tool")
        self.btn_rot_cw.set_focus_on_click(False)
        if attach_win7_sprite_button(self.btn_rot_cw, "pv-rot-cw.png", 23, 22) is None:
            self.btn_rot_cw.set_child(make_win7_glyph("rot_cw", 15, 14))
        self.btn_rot_cw.connect("clicked", lambda _b: self.rotate_cw())
        cap_right.append(self.btn_rot_cw)

        div_r2 = Gtk.Box()
        div_r2.add_css_class("pv-capsule-div")
        cap_right.append(div_r2)

        self.btn_delete = Gtk.Button()
        self.btn_delete.add_css_class("pv-cap-tool")
        self.btn_delete.add_css_class("pv-cap-delete")
        self.btn_delete.set_focus_on_click(False)
        if attach_win7_sprite_button(self.btn_delete, "pv-delete.png", 23, 22) is None:
            self.btn_delete.set_child(make_win7_glyph("delete", 14, 14))
        self.btn_delete.connect("clicked", lambda _b: self._confirm_trash_current())
        cap_right.append(self.btn_delete)
        capsule_row.append(cap_right)

        if wing_backdrop is not None:
            capsule_overlay = Gtk.Overlay()
            capsule_overlay.add_css_class("pv-capsule-overlay")
            capsule_overlay.set_halign(Gtk.Align.CENTER)
            capsule_overlay.set_valign(Gtk.Align.CENTER)
            capsule_overlay.set_child(wing_backdrop)
            capsule_overlay.add_overlay(capsule_row)
            self.footer_bar.set_center_widget(capsule_overlay)
        else:
            self.footer_bar.set_center_widget(capsule_row)

        # Right subtle metadata readout (format + size)
        self.meta_lbl = Gtk.Label(xalign=1.0)
        self.meta_lbl.add_css_class("pv-meta-label")
        self.meta_lbl.set_ellipsize(Pango.EllipsizeMode.END)
        self.meta_lbl.set_max_width_chars(24)
        self.meta_lbl.set_valign(Gtk.Align.CENTER)
        self.footer_bar.set_end_widget(self.meta_lbl)

        self.client_box.append(self.footer_bar)

    # ------------------------------------------------------------------
    # Keyboard Shortcuts & Window Lifecycle
    # ------------------------------------------------------------------

    def _bind_shortcuts(self) -> None:
        key_ctrl = Gtk.EventControllerKey()
        key_ctrl.connect("key-pressed", self._on_key_pressed)
        self.add_controller(key_ctrl)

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

        if keyval == Gdk.KEY_Escape:
            if self._active_popover is not None and self._active_popover.is_visible():
                self._active_popover.popdown()
                return True
            if self.crop_mode:
                self._exit_crop_mode()
                return True
            if self.slideshow_active or self.is_fullscreen():
                self._stop_slideshow()
                return True
            self.close()
            return True

        if self.crop_mode and keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter) and not alt and not ctrl:
            self._save_cropped_copy_dialog()
            return True

        if keyval == Gdk.KEY_F11:
            self._toggle_slideshow()
            return True

        if ctrl and keyval in (Gdk.KEY_o, Gdk.KEY_O):
            self._open_file_dialog()
            return True

        if ctrl and keyval in (Gdk.KEY_p, Gdk.KEY_P):
            if self._cairo_surface is not None:
                self._show_print_pictures_dialog()
            return True

        if ctrl and keyval == Gdk.KEY_Page_Up and self._page_count > 1:
            self.go_prev_page()
            return True

        if ctrl and keyval == Gdk.KEY_Page_Down and self._page_count > 1:
            self.go_next_page()
            return True

        if ctrl and shift and keyval in (Gdk.KEY_x, Gdk.KEY_X):
            if self._cairo_surface is not None:
                if self.crop_mode:
                    self._exit_crop_mode()
                else:
                    self._enter_crop_mode()
            return True

        if ctrl and keyval in (Gdk.KEY_q, Gdk.KEY_Q):
            self.close()
            return True

        if ctrl and keyval in (Gdk.KEY_s, Gdk.KEY_S):
            if self._pixbuf is not None and self.current_path is not None:
                if self.crop_mode:
                    self._save_cropped_copy_dialog()
                else:
                    self._save_rotated_copy_dialog()
            return True

        if ctrl and keyval in (Gdk.KEY_c, Gdk.KEY_C):
            self._copy_current_image()
            return True

        if ctrl and alt and keyval in (Gdk.KEY_0, Gdk.KEY_KP_0):
            self.set_fit_mode()
            return True

        if ctrl and not alt and keyval in (Gdk.KEY_0, Gdk.KEY_KP_0):
            self.set_actual_size()
            return True

        if ctrl and keyval in (Gdk.KEY_plus, Gdk.KEY_equal, Gdk.KEY_KP_Add):
            self.zoom_step(1.25)
            return True

        if ctrl and keyval in (Gdk.KEY_minus, Gdk.KEY_underscore, Gdk.KEY_KP_Subtract):
            self.zoom_step(0.80)
            return True

        if alt and not ctrl and not self.slideshow_active:
            low = Gdk.keyval_to_lower(keyval)
            if low == Gdk.KEY_f:
                self._show_file_popover(self.btn_file)
                return True
            if low == Gdk.KEY_p and self.btn_print.get_sensitive():
                self._show_print_popover(self.btn_print)
                return True
            if low == Gdk.KEY_o and self.btn_open_with.get_sensitive():
                self._show_open_popover(self.btn_open_with)
                return True
            if low == Gdk.KEY_i and self.btn_info.get_sensitive():
                self._show_info_popover(self.btn_info)
                return True

        if alt and keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            if self.current_path:
                self._show_properties_dialog()
            return True

        if self.crop_mode and keyval in (
            Gdk.KEY_Left,
            Gdk.KEY_Right,
            Gdk.KEY_Page_Up,
            Gdk.KEY_Page_Down,
            Gdk.KEY_Home,
            Gdk.KEY_End,
            Gdk.KEY_Delete,
            Gdk.KEY_KP_Delete,
        ):
            return True

        if keyval in (Gdk.KEY_Left, Gdk.KEY_Page_Up):
            self.go_prev()
            return True

        if keyval in (Gdk.KEY_Right, Gdk.KEY_Page_Down):
            self.go_next()
            return True

        if keyval == Gdk.KEY_Home and self.siblings:
            self._request_sibling_index(0)
            return True

        if keyval == Gdk.KEY_End and self.siblings:
            self._request_sibling_index(len(self.siblings) - 1)
            return True

        if keyval == Gdk.KEY_space and self.slideshow_active:
            self._toggle_slideshow_pause()
            return True

        if keyval in (Gdk.KEY_plus, Gdk.KEY_equal, Gdk.KEY_KP_Add):
            self.zoom_step(1.25)
            return True

        if keyval in (Gdk.KEY_minus, Gdk.KEY_underscore, Gdk.KEY_KP_Subtract):
            self.zoom_step(0.80)
            return True

        if keyval in (Gdk.KEY_0, Gdk.KEY_KP_0):
            self.set_fit_mode()
            return True

        if keyval in (Gdk.KEY_1, Gdk.KEY_KP_1):
            self.set_actual_size()
            return True

        if ctrl and keyval == Gdk.KEY_comma:
            self.rotate_ccw()
            return True

        if ctrl and keyval == Gdk.KEY_period:
            self.rotate_cw()
            return True

        if shift and not ctrl and not alt and keyval in (Gdk.KEY_Delete, Gdk.KEY_KP_Delete):
            if self.current_path and not self.slideshow_active:
                self._confirm_permanent_delete_current()
            return True

        if not shift and keyval in (Gdk.KEY_Delete, Gdk.KEY_KP_Delete):
            if self.current_path and not self.slideshow_active:
                self._confirm_trash_current()
            return True

        return False

    def _cancel_timer(self, attr: str) -> None:
        tid = getattr(self, attr, 0)
        if tid:
            try:
                GLib.source_remove(tid)
            except Exception:
                pass
            setattr(self, attr, 0)

    def _on_close_request(self, *_args) -> bool:
        if not self._force_closing and self._rotation_dirty and self._pixbuf is not None:
            def _finish_close() -> None:
                self._force_closing = True
                self._rotation_dirty = False
                self.close()

            if self._confirm_unsaved_rotation(_finish_close):
                return True

        self._stop_animation()
        self._load_gen += 1
        self._sibling_scan_gen += 1
        self._cancel_timer("_slideshow_timer")
        self._cancel_timer("_hud_hide_timer")
        self._cancel_timer("_toast_timer")
        self._cancel_timer("_fade_timer")
        self._display_cache.clear()
        self._preload_cache.shutdown()
        self._close_popover()
        if hasattr(self, "menu_bar_ctrl"):
            self.menu_bar_ctrl.close_all()
        return False

    def _on_fullscreen_changed(self, *_args) -> None:
        # Restore normal chrome if user/WM exited fullscreen externally
        if not self.is_fullscreen() and self.slideshow_active:
            self._stop_slideshow(call_unfullscreen=False)

    # ------------------------------------------------------------------
    # Image Loading, Sibling Scanning & Rotation
    # ------------------------------------------------------------------

    def _scan_siblings(self, target: Path) -> list[Path]:
        try:
            resolved = target.expanduser().resolve()
        except Exception:
            resolved = target
        folder = resolved.parent
        include_hidden = resolved.name.startswith(".")
        target_ext = resolved.suffix.lower()
        # Support non-standard / extensionless image collections (e.g. PhotoGallery `*.original`)
        # with zero startup lag by matching same-extension siblings when `target` sniffs as an image.
        match_same_ext = (
            target_ext not in IMAGE_EXTENSIONS
            and resolved.is_file()
            and sniff_image_format(resolved) is not None
        )
        found: list[Path] = []
        try:
            with os.scandir(folder) as it:
                for entry in it:
                    if not entry.is_file():
                        continue
                    name = entry.name
                    if not include_hidden and name.startswith("."):
                        continue
                    dot = name.rfind(".")
                    ext_low = name[dot:].lower() if dot > 0 else ""
                    if ext_low in IMAGE_EXTENSIONS or (match_same_ext and ext_low == target_ext):
                        if entry.is_symlink():
                            try:
                                found.append(Path(entry.path).resolve())
                            except Exception:
                                found.append(folder / name)
                        else:
                            found.append(folder / name)
        except OSError:
            pass
        if resolved.is_file() and resolved not in found:
            found.append(resolved)
        found.sort(key=_natural_sort_key)
        return found

    def _start_sibling_prune_if_needed(self) -> None:
        """Quietly prune non-image same-extension siblings (e.g. MP4 `.original` files) off the main thread."""
        candidates = [p for p in self.siblings if p.suffix.lower() not in IMAGE_EXTENSIONS]
        if len(candidates) <= 1:
            return
        self._sibling_scan_gen += 1
        gen = self._sibling_scan_gen
        target_dir = self._cache_dir

        def _worker() -> None:
            non_images: set[Path] = set()
            for cand in candidates:
                if gen != self._sibling_scan_gen:
                    return
                if sniff_image_format(cand) is None:
                    non_images.add(cand)
            if not non_images or gen != self._sibling_scan_gen:
                return

            def _apply_prune() -> bool:
                if gen != self._sibling_scan_gen or self._cache_dir != target_dir:
                    return False
                before = len(self.siblings)
                if before <= 1:
                    return False
                active = self.current_path
                filtered = [p for p in self.siblings if p == active or p not in non_images]
                if len(filtered) == before:
                    return False
                self.siblings = filtered
                for bad in non_images:
                    if bad != active:
                        self._preload_cache.evict(bad)
                if active is not None:
                    try:
                        self.current_index = self.siblings.index(active)
                    except ValueError:
                        self.current_index = 0 if self.siblings else -1
                self._update_status_only()
                self._sync_controls()
                return False

            GLib.idle_add(_apply_prune)

        threading.Thread(target=_worker, name="aero7-pv-sib-prune", daemon=True).start()

    def _begin_deferred_initial_load(self, raw_path: Path, start_slideshow: bool = False) -> None:
        """Present the Aero7 window immediately while decoding large initial photos off the main thread."""
        try:
            target = raw_path.expanduser().resolve()
        except Exception:
            target = raw_path

        # Directories or SVGs (librsvg is main-thread only) run on idle right after window presentation
        if target.is_dir() or target.suffix.lower() in (".svg", ".svgz"):
            self.empty_card.set_visible(False)
            self.error_card.set_visible(False)

            def _idle_dir_load() -> bool:
                loaded = self.load_path(target, rescan=True)
                if loaded and start_slideshow:
                    self._start_slideshow()
                return False

            GLib.idle_add(_idle_dir_load)
            return

        # Fast (<2ms) sibling scan & title update so window chrome & Prev/Next appear ready immediately
        self._load_gen += 1
        gen = self._load_gen
        self._cache_dir = target.parent
        self.siblings = self._scan_siblings(target)
        try:
            self.current_index = self.siblings.index(target)
        except ValueError:
            self.current_index = 0 if self.siblings else -1
        self.current_path = target
        self.empty_card.set_visible(False)
        self.error_card.set_visible(False)
        self._update_title_and_status()
        self._sync_controls()
        self._start_sibling_prune_if_needed()

        magic_fmt = sniff_image_format(target)
        if magic_fmt == "SVG":
            def _idle_svg_load() -> bool:
                if gen != self._load_gen:
                    return False
                loaded = self.load_path(target, rescan=False)
                if loaded and start_slideshow:
                    self._start_slideshow()
                return False

            GLib.idle_add(_idle_svg_load)
            return

        def _worker() -> None:
            bundle: _DecodedImage | None = None
            err: Exception | None = None
            try:
                bundle = _decode_image_bundle(target)
            except Exception as exc:
                err = exc

            def _finish() -> bool:
                if gen != self._load_gen:
                    return False
                if bundle is not None:
                    self._preload_cache.put(target, bundle)
                loaded = self.load_path(target, rescan=False, predecoded=bundle)
                if not loaded and err is not None:
                    self.error_lbl.set_text(
                        self.i18n.t("err.load_failed", name=target.name, detail=str(err))
                    )
                if loaded and start_slideshow:
                    self._start_slideshow()
                return False

            GLib.idle_add(_finish)

        threading.Thread(target=_worker, name="aero7-pv-init-decode", daemon=True).start()

    def _stop_animation(self) -> None:
        self._cancel_timer("_anim_timer")
        self._anim = None
        self._anim_iter = None

    def _schedule_next_anim_frame(self) -> None:
        self._cancel_timer("_anim_timer")
        if self._anim_iter is None:
            return
        try:
            delay_ms = int(self._anim_iter.get_delay_time())
        except Exception:
            self._stop_animation()
            return
        if delay_ms < 0:
            return
        delay_ms = max(20, min(delay_ms, 60_000))
        self._anim_timer = GLib.timeout_add(delay_ms, self._on_anim_frame_tick)

    def _on_anim_frame_tick(self) -> bool:
        self._anim_timer = 0
        if self._anim_iter is None:
            return False
        try:
            changed = self._anim_iter.advance(None)
            if changed:
                raw_pb = self._anim_iter.get_pixbuf()
                if raw_pb is not None:
                    pb = raw_pb.copy() if hasattr(raw_pb, "copy") else raw_pb
                    if self.rotation_deg:
                        pb = _rotate_pixbuf_by_deg(pb, self.rotation_deg)
                    surf = pixbuf_to_cairo_surface(pb)
                    if surf is not None:
                        self._pixbuf = pb
                        self._cairo_surface = surf
                        self._img_w = pb.get_width()
                        self._img_h = pb.get_height()
                        self._display_cache.clear()
                        self.canvas.queue_draw()
        except Exception:
            self._stop_animation()
            return False
        self._schedule_next_anim_frame()
        return False

    def load_path(
        self,
        raw_path: Path,
        rescan: bool = True,
        animate_fade: bool = False,
        predecoded: _DecodedImage | None = None,
    ) -> bool:
        self._load_gen += 1
        self._stop_animation()
        if self.crop_mode:
            self._exit_crop_mode()
        try:
            target = raw_path.expanduser().resolve()
        except Exception:
            target = raw_path

        if target.is_dir():
            imgs: list[Path] = []
            other_files: list[Path] = []
            try:
                with os.scandir(target) as it:
                    for entry in it:
                        if entry.is_file() and not entry.name.startswith("."):
                            name = entry.name
                            dot = name.rfind(".")
                            ext_low = name[dot:].lower() if dot > 0 else ""
                            p = Path(entry.path).resolve() if entry.is_symlink() else (target / name)
                            if ext_low in IMAGE_EXTENSIONS:
                                imgs.append(p)
                            else:
                                other_files.append(p)
            except OSError:
                pass
            imgs.sort(key=_natural_sort_key)
            if imgs:
                self.siblings = imgs
                self.current_index = 0
                target = imgs[0]
                rescan = False
            else:
                other_files.sort(key=_natural_sort_key)
                first_magic: Path | None = None
                for cand in other_files:
                    if sniff_image_format(cand) is not None:
                        first_magic = cand
                        break
                if first_magic is None:
                    self._show_toast(self.i18n.t("toast.no_images"))
                    return False
                target = first_magic
                rescan = True

        # Invalidate LRU preload cache immediately whenever directory changes
        target_dir = target.parent
        if self._cache_dir is not None and self._cache_dir != target_dir:
            self._preload_cache.invalidate_all()
            self._sibling_scan_gen += 1
        self._cache_dir = target_dir

        if rescan:
            self.siblings = self._scan_siblings(target)
            self._preload_cache.prune(set(self.siblings))
            try:
                self.current_index = self.siblings.index(target)
            except ValueError:
                self.current_index = 0 if self.siblings else -1
            self._start_sibling_prune_if_needed()

        prev_surface = self._cairo_surface
        prev_meta = (self._img_w, self._img_h, self._has_alpha)

        bundle = predecoded if predecoded is not None else self._preload_cache.get(target)
        anim: GdkPixbuf.PixbufAnimation | None = None
        anim_iter: GdkPixbuf.PixbufAnimationIter | None = None
        try:
            if bundle is None:
                bundle = _decode_image_bundle(target)
                self._preload_cache.put(target, bundle)
            pb = bundle.pixbuf
            img_w = bundle.img_w
            img_h = bundle.img_h
            has_alpha = bundle.has_alpha

            # Detect animated GIF / WebP multi-frame streams via format or suffix
            if bundle.file_format in ("GIF", "WEBP") or target.suffix.lower() in (".gif", ".webp"):
                try:
                    cand = GdkPixbuf.PixbufAnimation.new_from_file(str(target))
                    if cand is not None and not cand.is_static_image():
                        cand_iter = cand.get_iter(None)
                        raw_frame = cand_iter.get_pixbuf() if cand_iter is not None else None
                        if raw_frame is not None:
                            anim = cand
                            anim_iter = cand_iter
                            pb = raw_frame.copy() if hasattr(raw_frame, "copy") else raw_frame
                            img_w = pb.get_width()
                            img_h = pb.get_height()
                            has_alpha = bool(pb.get_has_alpha())
                except Exception:
                    anim = None
                    anim_iter = None

            surface = pixbuf_to_cairo_surface(pb)
            if surface is None:
                raise RuntimeError("Failed to create Cairo surface")
        except Exception as exc:
            self._preload_cache.evict(target)
            self._stop_animation()
            self.current_path = target
            self._pixbuf = None
            self._cairo_surface = None
            self._img_w = 0
            self._img_h = 0
            self._has_alpha = False
            self._exif_data = {}
            self.rotation_deg = 0
            self._rotation_dirty = False
            self.empty_card.set_visible(False)
            self.error_lbl.set_text(
                self.i18n.t("err.load_failed", name=target.name, detail=str(exc))
            )
            self.error_card.set_visible(True)
            self._update_title_and_status()
            self._sync_controls()
            self.canvas.queue_draw()
            return False

        self.current_path = target
        self._pixbuf = pb
        self._cairo_surface = surface
        self._img_w = img_w
        self._img_h = img_h
        self._has_alpha = has_alpha
        self._exif_data = (
            parse_jpeg_exif(target)
            if (bundle.file_format == "JPEG" or target.suffix.lower() in (".jpg", ".jpeg"))
            else {}
        )
        self.rotation_deg = 0
        self._rotation_dirty = False
        self.fit_mode = True
        self.zoom = 1.0
        self.pan_x = 0.0
        self.pan_y = 0.0
        self._last_reported_pct = -1
        self._file_size = bundle.file_size
        self._file_mtime = bundle.file_mtime
        self._file_format = bundle.file_format

        self.empty_card.set_visible(False)
        self.error_card.set_visible(False)

        if animate_fade and prev_surface is not None and prev_meta[0] > 0:
            keep_ids = {id(prev_surface), id(surface)}
            for k in [k for k in self._display_cache if k[0] not in keep_ids]:
                self._display_cache.pop(k, None)
            self._start_fade_transition(prev_surface, prev_meta)
        else:
            self._cancel_timer("_fade_timer")
            self._fade_from_surface = None
            self._fade_alpha = 1.0
            self._display_cache.clear()

        if anim is not None and anim_iter is not None:
            self._anim = anim
            self._anim_iter = anim_iter
            self._schedule_next_anim_frame()

        self._tiff_raw_bytes = None
        self._page_count = 1
        self._page_index = 0
        if bundle.file_format == "TIFF" or target.suffix.lower() in (".tif", ".tiff"):
            try:
                raw_tiff = target.read_bytes()
                page_offsets = inspect_tiff_pages(raw_tiff)
                if len(page_offsets) > 1:
                    self._tiff_raw_bytes = raw_tiff
                    self._page_count = len(page_offsets)
                    self._page_index = 0
            except OSError:
                pass

        self._update_title_and_status()
        self._sync_controls()
        self._update_canvas_cursor()
        self.canvas.queue_draw()
        self._preload_cache.schedule_neighbors(self.siblings, self.current_index, radius=PRELOAD_RADIUS)
        return True

    def load_tiff_page(self, page_index: int) -> bool:
        """Decode and display a specific 0-based page from the active multi-page TIFF."""
        if self._tiff_raw_bytes is None or self._page_count <= 1:
            return False
        idx = max(0, min(self._page_count - 1, int(page_index)))
        page_bytes = extract_tiff_page_bytes(self._tiff_raw_bytes, idx)
        pb = _decode_pixbuf_from_bytes(page_bytes)
        if pb is None:
            return False
        if self.rotation_deg:
            pb = _rotate_pixbuf_by_deg(pb, self.rotation_deg)
        surf = pixbuf_to_cairo_surface(pb)
        if surf is None:
            return False
        self._page_index = idx
        self._pixbuf = pb
        self._cairo_surface = surf
        self._img_w = pb.get_width()
        self._img_h = pb.get_height()
        self._has_alpha = bool(pb.get_has_alpha())
        self._display_cache.clear()
        self.pan_x = 0.0
        self.pan_y = 0.0
        self._update_title_and_status()
        self._sync_controls()
        self.canvas.queue_draw()
        return True

    def go_prev_page(self) -> None:
        if self._page_count > 1 and self._page_index > 0:
            self.load_tiff_page(self._page_index - 1)

    def go_next_page(self) -> None:
        if self._page_count > 1 and self._page_index < self._page_count - 1:
            self.load_tiff_page(self._page_index + 1)

    def _clear_to_empty(self) -> None:
        self._stop_animation()
        self._load_gen += 1
        self._sibling_scan_gen += 1
        self._cancel_timer("_fade_timer")
        if self.crop_mode:
            self._exit_crop_mode()
        self._preload_cache.invalidate_all()
        self._cache_dir = None
        self.siblings = []
        self.current_index = -1
        self.current_path = None
        self._pixbuf = None
        self._cairo_surface = None
        self._fade_from_surface = None
        self._display_cache.clear()
        self._img_w = 0
        self._img_h = 0
        self._has_alpha = False
        self._file_size = 0
        self._file_mtime = 0.0
        self._file_format = ""
        self._exif_data = {}
        self._tiff_raw_bytes = None
        self._page_count = 1
        self._page_index = 0
        self.rotation_deg = 0
        self._rotation_dirty = False
        self.fit_mode = True
        self.zoom = 1.0
        self.pan_x = 0.0
        self.pan_y = 0.0
        self.error_card.set_visible(False)
        self.empty_card.set_visible(True)
        if self.slideshow_active:
            self._stop_slideshow()
        self._update_title_and_status()
        self._sync_controls()
        self._update_canvas_cursor()
        self.canvas.queue_draw()

    def _confirm_unsaved_rotation(self, on_continue: Callable[[], None]) -> bool:
        """If the current photo has an unsaved rotation, offer Save Copy / Don't Save / Cancel."""
        if (
            not self._rotation_dirty
            or self._pixbuf is None
            or self.current_path is None
            or self._rot_prompt_open
        ):
            return False
        t = self.i18n.t
        self._rot_prompt_open = True
        dlg = Aero7DialogWindow(
            self,
            title=t("dlg.rot_unsaved_title"),
            icon_name="object-rotate-right",
            width=448,
            modal=True,
            resizable=False,
            white_client=True,
        )

        body = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        body.add_css_class("aero7-dialog-body")
        body.set_vexpand(True)

        icon = make_color_icon("dialog-warning", 42, "aero7-app-icon")
        icon.set_valign(Gtk.Align.START)
        body.append(icon)

        text_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        text_col.set_hexpand(True)
        text_col.set_valign(Gtk.Align.CENTER)

        hdr = Gtk.Label(
            label=t("dlg.rot_unsaved_heading", name=self.current_path.name),
            xalign=0.0,
        )
        hdr.add_css_class("aero7-dialog-heading")
        hdr.set_wrap(True)
        hdr.set_max_width_chars(44)
        text_col.append(hdr)

        msg = Gtk.Label(
            label=t("dlg.rot_unsaved_body", deg=self.rotation_deg),
            xalign=0.0,
        )
        msg.add_css_class("aero7-dialog-sub")
        msg.set_wrap(True)
        msg.set_max_width_chars(46)
        text_col.append(msg)

        body.append(text_col)
        dlg.client_box.append(body)

        done = [False]

        def _finish_prompt() -> None:
            self._rot_prompt_open = False

        def _do_save() -> None:
            if done[0]:
                return
            done[0] = True
            _finish_prompt()
            dlg.close()
            self._save_rotated_copy_dialog(on_saved=on_continue)

        def _do_discard() -> None:
            if done[0]:
                return
            done[0] = True
            _finish_prompt()
            dlg.close()
            self._rotation_dirty = False
            on_continue()

        def _do_cancel() -> None:
            if done[0]:
                return
            done[0] = True
            _finish_prompt()
            dlg.close()

        dlg.connect("destroy", lambda *_a: _finish_prompt())
        btns = dlg.add_footer_buttons(
            [
                (t("dlg.rot_save"), _do_save, True),
                (t("dlg.rot_discard"), _do_discard, False),
                (t("dlg.cancel"), _do_cancel, False),
            ]
        )
        dlg.present()
        btns[0].grab_focus()
        return True

    def _load_sibling_index(self, idx: int, animate_fade: bool = False, step: int = 1) -> None:
        if not self.siblings:
            return
        step_dir = -1 if step < 0 else 1
        pruned_any = False
        idx = idx % len(self.siblings)
        guard = len(self.siblings)
        while guard > 0 and self.siblings:
            guard -= 1
            cand = self.siblings[idx]
            if cand.suffix.lower() not in IMAGE_EXTENSIONS and sniff_image_format(cand) is None:
                self._preload_cache.evict(cand)
                self.siblings.pop(idx)
                pruned_any = True
                if idx < self.current_index:
                    self.current_index -= 1
                if not self.siblings:
                    self._clear_to_empty()
                    return
                if len(self.siblings) == 1 and self.current_path == self.siblings[0]:
                    self.current_index = 0
                    self._update_status_only()
                    self._sync_controls()
                    return
                if step_dir > 0:
                    idx %= len(self.siblings)
                else:
                    idx = (idx - 1) % len(self.siblings)
                continue
            self.current_index = idx
            self.load_path(cand, rescan=False, animate_fade=animate_fade)
            return
        if pruned_any:
            self._update_status_only()
            self._sync_controls()

    def _request_sibling_index(self, idx: int, animate_fade: bool = False) -> None:
        if not self.siblings:
            return
        target_idx = idx % len(self.siblings)
        step_dir = -1 if idx >= len(self.siblings) - 1 and idx > 0 else 1
        if target_idx == self.current_index and self._pixbuf is not None:
            return

        def _do() -> None:
            self._load_sibling_index(target_idx, animate_fade=animate_fade, step=step_dir)

        if not self.slideshow_active and self._confirm_unsaved_rotation(_do):
            return
        _do()

    def _step_sibling(self, delta: int) -> None:
        """Advance to the previous (-1) or next (+1) sibling, auto-skipping non-image blobs (e.g. MP4 `.original`)."""
        if len(self.siblings) <= 1:
            return
        step = -1 if delta < 0 else 1

        def _do() -> None:
            if len(self.siblings) <= 1:
                self._update_status_only()
                self._sync_controls()
                return
            self._load_sibling_index(self.current_index + step, animate_fade=self.slideshow_active, step=step)
            if self.slideshow_active and not self.slideshow_paused:
                self._reset_slideshow_timer()

        if not self.slideshow_active and self._confirm_unsaved_rotation(_do):
            return
        _do()

    def go_prev(self) -> None:
        self._step_sibling(-1)

    def go_next(self) -> None:
        self._step_sibling(1)

    def rotate_ccw(self) -> None:
        self._apply_rotation(GdkPixbuf.PixbufRotation.COUNTERCLOCKWISE, -90)

    def rotate_cw(self) -> None:
        self._apply_rotation(GdkPixbuf.PixbufRotation.CLOCKWISE, 90)

    def _apply_rotation(self, angle: GdkPixbuf.PixbufRotation, delta_deg: int) -> None:
        if self._pixbuf is None:
            return
        rotated = self._pixbuf.rotate_simple(angle)
        if rotated is None:
            return
        surf = pixbuf_to_cairo_surface(rotated)
        if surf is None:
            return
        self._pixbuf = rotated
        self._cairo_surface = surf
        self._display_cache.clear()
        self._img_w = rotated.get_width()
        self._img_h = rotated.get_height()
        self.rotation_deg = (self.rotation_deg + delta_deg) % 360
        self._rotation_dirty = self.rotation_deg != 0
        self.pan_x = 0.0
        self.pan_y = 0.0
        self._last_reported_pct = -1
        if self.crop_mode:
            self._reset_crop_rect()
        self._update_title_and_status()
        self._update_canvas_cursor()
        self.canvas.queue_draw()

    # ------------------------------------------------------------------
    # Cairo Photo Rendering, Zoom & Pan
    # ------------------------------------------------------------------

    def _compute_fit_scale(self, vw: float, vh: float, img_w: int | None = None, img_h: int | None = None) -> float:
        iw = img_w if img_w is not None else self._img_w
        ih = img_h if img_h is not None else self._img_h
        if iw <= 0 or ih <= 0 or vw <= 1 or vh <= 1:
            return 1.0
        margin = 0.0 if self.slideshow_active else 28.0
        avail_w = max(24.0, vw - 2.0 * margin)
        avail_h = max(24.0, vh - 2.0 * margin)
        raw = min(avail_w / iw, avail_h / ih)
        if self.slideshow_active:
            # In slideshow, fill viewport for standard photos; don't blow up tiny icons
            return min(raw, 1.0) if max(iw, ih) < 256 else raw
        # Classic Windows 7 Photo Viewer: shrink large images to fit, keep small ones crisp at 100%
        return min(1.0, raw)

    def _current_scale(self) -> float:
        vw = float(self.canvas.get_width() or 860)
        vh = float(self.canvas.get_height() or 500)
        if self.fit_mode:
            return self._compute_fit_scale(vw, vh)
        return self.zoom

    def _clamp_pan(self, vw: float, vh: float, scale: float) -> None:
        if self._img_w <= 0 or self._img_h <= 0:
            self.pan_x = 0.0
            self.pan_y = 0.0
            return
        draw_w = self._img_w * scale
        draw_h = self._img_h * scale
        max_px = max(0.0, (draw_w - vw) / 2.0 + 24.0) if draw_w > vw else 0.0
        max_py = max(0.0, (draw_h - vh) / 2.0 + 24.0) if draw_h > vh else 0.0
        self.pan_x = max(-max_px, min(max_px, self.pan_x))
        self.pan_y = max(-max_py, min(max_py, self.pan_y))

    def _image_viewport_rect(
        self,
        vw: float,
        vh: float,
        scale: float,
        iw: int | None = None,
        ih: int | None = None,
        pan_x: float | None = None,
        pan_y: float | None = None,
    ) -> tuple[float, float, float, float]:
        w_img = iw if iw is not None else self._img_w
        h_img = ih if ih is not None else self._img_h
        px = self.pan_x if pan_x is None else pan_x
        py = self.pan_y if pan_y is None else pan_y
        draw_w = w_img * scale
        draw_h = h_img * scale
        x0 = vw / 2.0 + px - draw_w / 2.0
        y0 = vh / 2.0 + py - draw_h / 2.0
        if scale <= 1.01:
            x0 = round(x0)
            y0 = round(y0)
        return x0, y0, draw_w, draw_h

    def _get_scaled_display_surface(
        self,
        surf: cairo.ImageSurface,
        iw: int,
        ih: int,
        draw_w: int,
        draw_h: int,
        scale: float,
    ) -> cairo.ImageSurface | None:
        """Cache a high-quality downscaled ImageSurface keyed by (surface_id, draw_w, draw_h)."""
        if draw_w <= 0 or draw_h <= 0 or iw <= 0 or ih <= 0:
            return None
        if scale >= 0.999 or draw_w > 4096 or draw_h > 4096:
            return None
        surf_id = id(surf)
        key = (surf_id, draw_w, draw_h)
        cached = self._display_cache.get(key)
        if cached is not None:
            self._display_cache.move_to_end(key)
            return cached
        # Evict any stale target size for this same source surface
        for old_k in [k for k in self._display_cache if k[0] == surf_id]:
            self._display_cache.pop(old_k, None)
        try:
            # Progressive 2x mipmap downscale with FILTER_BILINEAR: ~73x faster than
            # Cairo FILTER_BEST (~13ms vs ~973ms on 16MP photos) with crisp anti-aliasing.
            cur = surf
            cw, ch = iw, ih
            while cw > draw_w * 2 and ch > draw_h * 2:
                nw = max(draw_w, cw // 2)
                nh = max(draw_h, ch // 2)
                step = cairo.ImageSurface(cairo.FORMAT_ARGB32, nw, nh)
                sctx = cairo.Context(step)
                sctx.scale(float(nw) / float(cw), float(nh) / float(ch))
                sctx.set_source_surface(cur, 0.0, 0.0)
                sctx.get_source().set_filter(cairo.FILTER_BILINEAR)
                sctx.paint()
                cur, cw, ch = step, nw, nh
            scaled = cairo.ImageSurface(cairo.FORMAT_ARGB32, draw_w, draw_h)
            sctx = cairo.Context(scaled)
            sctx.scale(float(draw_w) / float(cw), float(draw_h) / float(ch))
            sctx.set_source_surface(cur, 0.0, 0.0)
            sctx.get_source().set_filter(cairo.FILTER_BILINEAR)
            sctx.paint()
        except Exception:
            return None
        self._display_cache[key] = scaled
        while len(self._display_cache) > 2:
            self._display_cache.popitem(last=False)
        return scaled

    def _paint_photo_surface(
        self,
        cr: cairo.Context,
        surf: cairo.ImageSurface,
        iw: int,
        ih: int,
        has_alpha: bool,
        scale: float,
        pan_x: float,
        pan_y: float,
        vw: int,
        vh: int,
        alpha: float,
        draw_frame: bool,
    ) -> None:
        x0, y0, draw_w, draw_h = self._image_viewport_rect(
            float(vw), float(vh), scale, iw=iw, ih=ih, pan_x=pan_x, pan_y=pan_y
        )

        # Classic Windows 7 soft multi-layer drop shadow on #eef3fa canvas
        if draw_frame and alpha > 0.25:
            shadow_passes = (
                (7.0, 0.032),
                (4.0, 0.052),
                (2.0, 0.082),
                (1.0, 0.115),
            )
            for spread, sa in shadow_passes:
                cr.rectangle(
                    x0 - spread,
                    y0 - spread + 2.0,
                    draw_w + spread * 2.0,
                    draw_h + spread * 2.0,
                )
                cr.set_source_rgba(0.07, 0.17, 0.30, sa * alpha)
                cr.fill()

        cr.save()
        cr.rectangle(x0, y0, draw_w, draw_h)
        cr.clip()

        if has_alpha:
            cr.set_source(self._checker_dark if self.slideshow_active else self._checker_light)
            cr.paint_with_alpha(alpha)

        target_w = max(1, int(round(draw_w)))
        target_h = max(1, int(round(draw_h)))
        cached_surf = self._get_scaled_display_surface(surf, iw, ih, target_w, target_h, scale)
        if cached_surf is not None:
            cr.set_source_surface(cached_surf, x0, y0)
            cr.get_source().set_filter(cairo.FILTER_NEAREST)
        else:
            cr.translate(x0, y0)
            cr.scale(scale, scale)
            cr.set_source_surface(surf, 0.0, 0.0)
            pat = cr.get_source()
            if scale > 3.5:
                pat.set_filter(cairo.FILTER_NEAREST)
            else:
                pat.set_filter(cairo.FILTER_BILINEAR)

        if alpha < 0.999:
            cr.paint_with_alpha(alpha)
        else:
            cr.paint()
        cr.restore()

        # Subtle crisp hairline border framing the photo in normal mode
        if draw_frame and alpha > 0.25:
            cr.rectangle(x0 - 0.5, y0 - 0.5, draw_w + 1.0, draw_h + 1.0)
            cr.set_source_rgba(0.60, 0.70, 0.81, 0.72 * alpha)
            cr.set_line_width(1.0)
            cr.stroke()

    def _draw_canvas(self, _area: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        # Background fill: iconic Win7 soft-ice-blue #eef3fa or slideshow #080c12
        if self.slideshow_active:
            cr.set_source_rgb(0.031, 0.047, 0.071)
        else:
            cr.set_source_rgb(0.933, 0.953, 0.980)
        cr.rectangle(0, 0, w, h)
        cr.fill()

        if self._cairo_surface is None or self._img_w <= 0 or self._img_h <= 0:
            return

        scale = self._compute_fit_scale(float(w), float(h)) if self.fit_mode else self.zoom
        self._clamp_pan(float(w), float(h), scale)

        draw_frame = not self.slideshow_active

        if self._fade_from_surface is not None and self._fade_alpha < 0.999:
            fw, fh, f_alpha = self._fade_from_size
            f_scale = self._compute_fit_scale(float(w), float(h), fw, fh)
            self._paint_photo_surface(
                cr,
                self._fade_from_surface,
                fw,
                fh,
                f_alpha,
                f_scale,
                0.0,
                0.0,
                w,
                h,
                1.0 - self._fade_alpha,
                draw_frame,
            )

        self._paint_photo_surface(
            cr,
            self._cairo_surface,
            self._img_w,
            self._img_h,
            self._has_alpha,
            scale,
            self.pan_x,
            self.pan_y,
            w,
            h,
            self._fade_alpha,
            draw_frame,
        )

        if self.crop_mode and not self.slideshow_active:
            self._draw_crop_overlay(cr, float(w), float(h), scale)

        # Keep status bar zoom percentage in sync as window resizes in Fit mode
        pct = max(1, int(round(scale * 100.0)))
        if pct != self._last_reported_pct:
            self._last_reported_pct = pct
            GLib.idle_add(self._update_status_only)

    def _start_fade_transition(self, prev_surface: cairo.ImageSurface, prev_meta: tuple[int, int, bool]) -> None:
        self._cancel_timer("_fade_timer")
        self._fade_from_surface = prev_surface
        self._fade_from_size = prev_meta
        self._fade_alpha = 0.0
        step_inc = 1.0 / FADE_STEPS

        def _tick() -> bool:
            self._fade_alpha = min(1.0, self._fade_alpha + step_inc)
            self.canvas.queue_draw()
            if self._fade_alpha >= 0.999:
                old_fade = self._fade_from_surface
                self._fade_from_surface = None
                if old_fade is not None:
                    for k in [k for k in self._display_cache if k[0] == id(old_fade)]:
                        self._display_cache.pop(k, None)
                self._fade_timer = 0
                return False
            return True

        self._fade_timer = GLib.timeout_add(FADE_FRAME_MS, _tick)

    def set_zoom(self, new_zoom: float, anchor_x: float | None = None, anchor_y: float | None = None) -> None:
        if self._cairo_surface is None:
            return
        vw = float(self.canvas.get_width() or 860)
        vh = float(self.canvas.get_height() or 500)
        old_scale = self._current_scale()
        clamped = max(MIN_ZOOM, min(MAX_ZOOM, new_zoom))

        if anchor_x is not None and anchor_y is not None and old_scale > 0.001:
            img_x = (anchor_x - (vw / 2.0 + self.pan_x)) / old_scale
            img_y = (anchor_y - (vh / 2.0 + self.pan_y)) / old_scale
            self.pan_x = anchor_x - vw / 2.0 - img_x * clamped
            self.pan_y = anchor_y - vh / 2.0 - img_y * clamped

        self.fit_mode = False
        self.zoom = clamped
        self._display_cache.clear()
        self._clamp_pan(vw, vh, clamped)
        self._last_reported_pct = -1
        self._update_status_only()
        self._update_canvas_cursor()
        self.fit_glyph.queue_draw()
        self._update_fit_tooltip()
        self.canvas.queue_draw()

    def zoom_step(self, factor: float, anchor_x: float | None = None, anchor_y: float | None = None) -> None:
        if self._cairo_surface is None:
            return
        self.set_zoom(self._current_scale() * factor, anchor_x=anchor_x, anchor_y=anchor_y)

    def set_fit_mode(self) -> None:
        if self._cairo_surface is None:
            return
        self.fit_mode = True
        self.pan_x = 0.0
        self.pan_y = 0.0
        self._display_cache.clear()
        self._last_reported_pct = -1
        self._update_status_only()
        self._update_canvas_cursor()
        self.fit_glyph.queue_draw()
        self._update_fit_tooltip()
        self.canvas.queue_draw()

    def set_actual_size(self) -> None:
        if self._cairo_surface is None:
            return
        self.fit_mode = False
        self.zoom = 1.0
        self.pan_x = 0.0
        self.pan_y = 0.0
        self._display_cache.clear()
        self._last_reported_pct = -1
        self._update_status_only()
        self._update_canvas_cursor()
        self.fit_glyph.queue_draw()
        self._update_fit_tooltip()
        self.canvas.queue_draw()

    def toggle_actual_fit(self) -> None:
        if self._cairo_surface is None:
            return
        if self.fit_mode:
            if self._current_scale() < 0.99:
                self.set_actual_size()
            else:
                self.set_zoom(2.0)
        else:
            self.set_fit_mode()

    def _is_pannable(self) -> bool:
        if self._cairo_surface is None:
            return False
        vw = float(self.canvas.get_width() or 0)
        vh = float(self.canvas.get_height() or 0)
        scale = self._current_scale()
        return (self._img_w * scale > vw + 1.0) or (self._img_h * scale > vh + 1.0)

    def _update_canvas_cursor(self, grabbing: bool = False) -> None:
        if self.crop_mode:
            self._update_crop_cursor(self._hover_x, self._hover_y)
            return
        if grabbing:
            self.canvas.set_cursor_from_name("grabbing")
        elif self._is_pannable():
            self.canvas.set_cursor_from_name("grab")
        else:
            self.canvas.set_cursor_from_name(None)

    def _on_canvas_scroll(self, _ctrl: Gtk.EventControllerScroll, _dx: float, dy: float) -> bool:
        if self._cairo_surface is None or dy == 0:
            return False
        factor = 1.15 if dy < 0 else (1.0 / 1.15)
        self.zoom_step(factor, anchor_x=self._hover_x, anchor_y=self._hover_y)
        return True

    def _on_canvas_motion(self, _ctrl: Gtk.EventControllerMotion, x: float, y: float) -> None:
        self._hover_x = x
        self._hover_y = y
        if self.crop_mode and self._crop_drag_mode is None:
            self._update_crop_cursor(x, y)
        if self.slideshow_active:
            self._reveal_slideshow_hud()

    def _on_drag_begin(self, _gesture: Gtk.GestureDrag, x: float, y: float) -> None:
        if self.crop_mode and self._cairo_surface is not None:
            self._crop_drag_begin(x, y)
            return
        if self._is_pannable():
            self._drag_start_pan = (self.pan_x, self.pan_y)
            self._update_canvas_cursor(grabbing=True)

    def _on_drag_update(self, _gesture: Gtk.GestureDrag, offset_x: float, offset_y: float) -> None:
        if self.crop_mode and self._crop_drag_mode is not None:
            self._crop_drag_update(offset_x, offset_y)
            return
        if not self._is_pannable():
            return
        vw = float(self.canvas.get_width() or 860)
        vh = float(self.canvas.get_height() or 500)
        scale = self._current_scale()
        self.pan_x = self._drag_start_pan[0] + offset_x
        self.pan_y = self._drag_start_pan[1] + offset_y
        self._clamp_pan(vw, vh, scale)
        self.canvas.queue_draw()

    def _on_drag_end(self, _gesture: Gtk.GestureDrag, offset_x: float, offset_y: float) -> None:
        if self.crop_mode and self._crop_drag_mode is not None:
            self._crop_drag_end(offset_x, offset_y)
            return
        self._update_canvas_cursor(grabbing=False)

    def _on_canvas_left_click(self, _gesture: Gtk.GestureClick, n_press: int, _x: float, _y: float) -> None:
        if self.crop_mode:
            return
        if n_press == 2 and self._cairo_surface is not None:
            if self.slideshow_active:
                self._stop_slideshow()
            else:
                self.toggle_actual_fit()

    def _on_canvas_right_click(self, _gesture: Gtk.GestureClick, _n_press: int, x: float, y: float) -> None:
        if self.slideshow_active:
            self._show_slideshow_context_menu(x, y)
        else:
            self._show_canvas_context_menu(x, y)

    # ------------------------------------------------------------------
    # Non-Destructive Interactive Crop Mode & Export (PNG / JPEG / WebP)
    # ------------------------------------------------------------------

    def _on_crop_toggled(self, btn: Gtk.ToggleButton) -> None:
        if self._syncing_crop_toggle:
            return
        if btn.get_active():
            self._enter_crop_mode()
        else:
            self._exit_crop_mode()

    def _enter_crop_mode(self) -> None:
        if self._pixbuf is None or self._img_w <= 0 or self._img_h <= 0:
            self._sync_crop_button(False)
            return
        if self.slideshow_active:
            self._stop_slideshow()
        self.crop_mode = True
        self._crop_drag_mode = None
        self._reset_crop_rect()
        self.crop_bar.set_visible(True)
        self._sync_crop_button(True)
        self._update_canvas_cursor()
        self.canvas.queue_draw()

    def _exit_crop_mode(self) -> None:
        self.crop_mode = False
        self._crop_rect = None
        self._crop_drag_mode = None
        self.crop_bar.set_visible(False)
        self._sync_crop_button(False)
        self._update_canvas_cursor()
        self.canvas.queue_draw()

    def _sync_crop_button(self, active: bool) -> None:
        self._syncing_crop_toggle = True
        self.btn_cmd_crop.set_active(active)
        self._syncing_crop_toggle = False

    def _reset_crop_rect(self) -> None:
        if self._img_w <= 0 or self._img_h <= 0:
            self._crop_rect = None
        else:
            mx = max(0.0, self._img_w * 0.10)
            my = max(0.0, self._img_h * 0.10)
            rw = max(1.0, self._img_w - 2.0 * mx)
            rh = max(1.0, self._img_h - 2.0 * my)
            self._crop_rect = [mx, my, rw, rh]
        self._update_crop_bar()
        self.canvas.queue_draw()

    def _update_crop_bar(self) -> None:
        t = self.i18n.t
        if self._crop_rect is not None:
            cw = int(round(self._crop_rect[2]))
            ch = int(round(self._crop_rect[3]))
            valid = cw >= 2 and ch >= 2
            self.crop_size_lbl.set_text(t("crop.size", w=cw, h=ch))
            self.btn_crop_save.set_sensitive(valid)
        else:
            self.crop_size_lbl.set_text(t("crop.size", w=0, h=0))
            self.btn_crop_save.set_sensitive(False)

    def _widget_to_image_clamped(self, wx: float, wy: float) -> tuple[float, float]:
        vw = float(self.canvas.get_width() or 860)
        vh = float(self.canvas.get_height() or 500)
        scale = self._current_scale()
        x0, y0, _dw, _dh = self._image_viewport_rect(vw, vh, scale)
        ix = (wx - x0) / max(0.0001, scale)
        iy = (wy - y0) / max(0.0001, scale)
        return (
            max(0.0, min(float(self._img_w), ix)),
            max(0.0, min(float(self._img_h), iy)),
        )

    def _crop_rect_in_widget(self, vw: float, vh: float, scale: float) -> tuple[float, float, float, float] | None:
        if self._crop_rect is None:
            return None
        x0, y0, _dw, _dh = self._image_viewport_rect(vw, vh, scale)
        rx, ry, rw, rh = self._crop_rect
        return (x0 + rx * scale, y0 + ry * scale, rw * scale, rh * scale)

    def _crop_handle_positions(self, wx: float, wy: float, ww: float, wh: float) -> list[tuple[str, float, float]]:
        mx = wx + ww / 2.0
        my = wy + wh / 2.0
        return [
            ("nw", wx, wy),
            ("n", mx, wy),
            ("ne", wx + ww, wy),
            ("e", wx + ww, my),
            ("se", wx + ww, wy + wh),
            ("s", mx, wy + wh),
            ("sw", wx, wy + wh),
            ("w", wx, my),
        ]

    def _hit_test_crop(self, wx: float, wy: float) -> str:
        vw = float(self.canvas.get_width() or 860)
        vh = float(self.canvas.get_height() or 500)
        scale = self._current_scale()
        wrect = self._crop_rect_in_widget(vw, vh, scale)
        if wrect is None:
            return "new"
        rx, ry, rw, rh = wrect
        hit_r = CROP_HANDLE_RADIUS + 4.0
        for name, hx, hy in self._crop_handle_positions(rx, ry, rw, rh):
            if abs(wx - hx) <= hit_r and abs(wy - hy) <= hit_r:
                return name
        if rx <= wx <= rx + rw and ry <= wy <= ry + rh:
            return "move"
        return "new"

    def _update_crop_cursor(self, wx: float, wy: float) -> None:
        hit = self._hit_test_crop(wx, wy)
        cursor_map = {
            "nw": "nwse-resize",
            "se": "nwse-resize",
            "ne": "nesw-resize",
            "sw": "nesw-resize",
            "n": "ns-resize",
            "s": "ns-resize",
            "e": "ew-resize",
            "w": "ew-resize",
            "move": "move",
            "new": "crosshair",
        }
        self.canvas.set_cursor_from_name(cursor_map.get(hit, "crosshair"))

    def _crop_drag_begin(self, wx: float, wy: float) -> None:
        hit = self._hit_test_crop(wx, wy)
        self._crop_drag_mode = hit
        self._crop_drag_start_w = (wx, wy)
        ix, iy = self._widget_to_image_clamped(wx, wy)
        self._crop_drag_anchor_img = (ix, iy)
        if self._crop_rect is not None:
            self._crop_drag_start_rect = (
                self._crop_rect[0],
                self._crop_rect[1],
                self._crop_rect[2],
                self._crop_rect[3],
            )
        else:
            self._crop_drag_start_rect = (ix, iy, 0.0, 0.0)
        if hit == "new":
            self._crop_rect = [ix, iy, 0.0, 0.0]
            self._update_crop_bar()
            self.canvas.queue_draw()

    def _crop_drag_update(self, offset_x: float, offset_y: float) -> None:
        mode = self._crop_drag_mode
        if mode is None:
            return
        cur_wx = self._crop_drag_start_w[0] + offset_x
        cur_wy = self._crop_drag_start_w[1] + offset_y
        cur_ix, cur_iy = self._widget_to_image_clamped(cur_wx, cur_wy)
        min_w = float(min(CROP_MIN_PX, self._img_w))
        min_h = float(min(CROP_MIN_PX, self._img_h))

        if mode == "new":
            ax, ay = self._crop_drag_anchor_img
            x1 = min(ax, cur_ix)
            y1 = min(ay, cur_iy)
            x2 = max(ax, cur_ix)
            y2 = max(ay, cur_iy)
            self._crop_rect = [x1, y1, x2 - x1, y2 - y1]
        elif mode == "move":
            sx, sy, sw, sh = self._crop_drag_start_rect
            scale = max(0.0001, self._current_scale())
            dx = offset_x / scale
            dy = offset_y / scale
            nx = max(0.0, min(float(self._img_w) - sw, sx + dx))
            ny = max(0.0, min(float(self._img_h) - sh, sy + dy))
            self._crop_rect = [nx, ny, sw, sh]
        else:
            sx, sy, sw, sh = self._crop_drag_start_rect
            left, top, right, bottom = sx, sy, sx + sw, sy + sh
            if "w" in mode:
                left = max(0.0, min(right - min_w, cur_ix))
            if "e" in mode:
                right = min(float(self._img_w), max(left + min_w, cur_ix))
            if "n" in mode:
                top = max(0.0, min(bottom - min_h, cur_iy))
            if "s" in mode:
                bottom = min(float(self._img_h), max(top + min_h, cur_iy))
            self._crop_rect = [left, top, right - left, bottom - top]

        self._update_crop_bar()
        self.canvas.queue_draw()

    def _crop_drag_end(self, _offset_x: float, _offset_y: float) -> None:
        mode = self._crop_drag_mode
        self._crop_drag_mode = None
        if mode == "new" and self._crop_rect is not None:
            if self._crop_rect[2] < 2.0 or self._crop_rect[3] < 2.0:
                # Restore previous valid rect if user merely clicked without dragging
                sx, sy, sw, sh = self._crop_drag_start_rect
                if sw >= 2.0 and sh >= 2.0:
                    self._crop_rect = [sx, sy, sw, sh]
                else:
                    self._crop_rect = None
        self._update_crop_bar()
        self._update_crop_cursor(self._hover_x, self._hover_y)
        self.canvas.queue_draw()

    def _draw_crop_overlay(self, cr: cairo.Context, vw: float, vh: float, scale: float) -> None:
        x0, y0, draw_w, draw_h = self._image_viewport_rect(vw, vh, scale)
        wrect = self._crop_rect_in_widget(vw, vh, scale)

        cr.save()
        cr.rectangle(x0, y0, draw_w, draw_h)
        cr.clip()

        if wrect is None or wrect[2] < 1.0 or wrect[3] < 1.0:
            cr.set_source_rgba(0.04, 0.08, 0.14, 0.42)
            cr.rectangle(x0, y0, draw_w, draw_h)
            cr.fill()
            cr.restore()
            return

        rx, ry, rw, rh = wrect

        # Darken surrounding non-cropped photo area using even-odd fill
        cr.save()
        cr.set_fill_rule(cairo.FILL_RULE_EVEN_ODD)
        cr.rectangle(x0, y0, draw_w, draw_h)
        cr.rectangle(rx, ry, rw, rh)
        cr.set_source_rgba(0.03, 0.07, 0.13, 0.56)
        cr.fill()
        cr.restore()

        # Subtle rule-of-thirds composition guides inside crop box
        if rw > 28.0 and rh > 28.0:
            cr.set_source_rgba(1.0, 1.0, 1.0, 0.36)
            cr.set_line_width(1.0)
            for frac in (1.0 / 3.0, 2.0 / 3.0):
                gx = round(rx + rw * frac) + 0.5
                gy = round(ry + rh * frac) + 0.5
                cr.move_to(gx, ry)
                cr.line_to(gx, ry + rh)
                cr.move_to(rx, gy)
                cr.line_to(rx + rw, gy)
            cr.stroke()
        cr.restore()

        # Crisp Aero-blue + white double frame around crop box
        cr.save()
        cr.rectangle(rx - 0.5, ry - 0.5, rw + 1.0, rh + 1.0)
        cr.set_source_rgba(0.11, 0.45, 0.82, 0.96)
        cr.set_line_width(2.0)
        cr.stroke()

        cr.rectangle(rx + 0.5, ry + 0.5, max(0.0, rw - 1.0), max(0.0, rh - 1.0))
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.92)
        cr.set_line_width(1.0)
        cr.stroke()

        # 8 Win7 glossy corner & edge resize handles
        hs = 4.0
        for _name, hx, hy in self._crop_handle_positions(rx, ry, rw, rh):
            cr.rectangle(hx - hs, hy - hs, hs * 2.0, hs * 2.0)
            cr.set_source_rgba(1.0, 1.0, 1.0, 0.98)
            cr.fill_preserve()
            cr.set_source_rgba(0.10, 0.42, 0.78, 0.98)
            cr.set_line_width(1.2)
            cr.stroke()

        # Live pixel-size pill badge anchored near top-left of crop selection
        if self._crop_rect is not None:
            label = f"{int(round(self._crop_rect[2]))} × {int(round(self._crop_rect[3]))} px"
            cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
            cr.set_font_size(11.0)
            ext = cr.text_extents(label)
            bw = ext.width + 14.0
            bh = 20.0
            bx = max(6.0, min(vw - bw - 6.0, rx))
            by = ry - bh - 6.0 if ry - bh - 6.0 >= 6.0 else ry + 6.0
            cr.rectangle(bx, by, bw, bh)
            cr.set_source_rgba(0.07, 0.14, 0.24, 0.84)
            cr.fill_preserve()
            cr.set_source_rgba(0.55, 0.80, 1.0, 0.75)
            cr.set_line_width(1.0)
            cr.stroke()
            cr.set_source_rgba(1.0, 1.0, 1.0, 0.96)
            cr.move_to(bx + 7.0, by + 14.0)
            cr.show_text(label)
        cr.restore()

    def _save_cropped_copy_dialog(self) -> None:
        if self._pixbuf is None or self.current_path is None or self._crop_rect is None:
            return
        t = self.i18n.t
        rx, ry, rw, rh = self._crop_rect
        cx = max(0, min(self._img_w - 1, int(round(rx))))
        cy = max(0, min(self._img_h - 1, int(round(ry))))
        cw = max(0, min(self._img_w - cx, int(round(rw))))
        ch = max(0, min(self._img_h - cy, int(round(rh))))
        if cw < 2 or ch < 2:
            self._show_toast(t("err.crop_too_small"))
            return

        cropped = GdkPixbuf.Pixbuf.new(
            self._pixbuf.get_colorspace(),
            self._pixbuf.get_has_alpha(),
            self._pixbuf.get_bits_per_sample(),
            cw,
            ch,
        )
        if cropped is None:
            self._show_toast(t("err.crop_save_failed", detail="Pixbuf allocation failed"))
            return
        self._pixbuf.copy_area(cx, cy, cw, ch, cropped, 0, 0)

        src_ext = self.current_path.suffix.lower()
        fmt_up = (self._file_format or "").upper()
        png_flt = (t("filter.export_png"), ["*.png"])
        jpg_flt = (t("filter.export_jpeg"), ["*.jpg", "*.jpeg"])
        webp_flt = (t("filter.export_webp"), ["*.webp"])
        if src_ext in (".jpg", ".jpeg") or (src_ext not in IMAGE_EXTENSIONS and fmt_up == "JPEG"):
            default_ext = ".jpg"
            save_filters = [jpg_flt, png_flt, webp_flt]
        elif src_ext == ".webp" or (src_ext not in IMAGE_EXTENSIONS and fmt_up == "WEBP"):
            default_ext = ".webp"
            save_filters = [webp_flt, png_flt, jpg_flt]
        else:
            default_ext = ".png"
            save_filters = [png_flt, jpg_flt, webp_flt]

        def _on_selected(path_str: str) -> None:
            try:
                dest = Path(path_str)
                if dest.suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp"):
                    dest = dest.with_suffix(default_ext)
                _save_pixbuf_as_format(cropped, dest, t("err.webp_unsupported"))
                try:
                    self._preload_cache.evict(dest.resolve())
                except Exception:
                    pass
                self._show_toast(t("toast.crop_saved", name=dest.name))
                if self.current_path is not None:
                    try:
                        if dest.parent.resolve() == self.current_path.parent.resolve():
                            self.siblings = self._scan_siblings(self.current_path)
                            try:
                                self.current_index = self.siblings.index(self.current_path.resolve())
                            except ValueError:
                                pass
                            self._update_status_only()
                            self._sync_controls()
                    except Exception:
                        pass
                self._exit_crop_mode()
            except Exception as exc:
                self._show_toast(t("err.crop_save_failed", detail=str(exc)))

        save_file_dialog(
            self,
            title=t("dlg.crop_save_title"),
            initial_dir=self.current_path.parent,
            initial_name=f"{self.current_path.stem}_cropped{default_ext}",
            filters=save_filters,
            on_select=_on_selected,
            i18n=self.i18n,
        )

    # ------------------------------------------------------------------
    # Native GTK4 Printing (Win7 Print Pictures Layout Dialog + Cairo)
    # ------------------------------------------------------------------

    def _show_print_pictures_dialog(self) -> None:
        if self._cairo_surface is None or self._img_w <= 0 or self._img_h <= 0:
            return
        dlg = Aero7PrintPicturesDialog(
            self,
            self.i18n,
            self._cairo_surface,
            self._img_w,
            self._img_h,
            on_print=lambda lid, fit, copies: self._print_current_image(
                layout_id=lid,
                fit_to_frame=fit,
                copies=copies,
            ),
            on_page_setup=self._run_page_setup,
            initial_layout=self._last_print_layout,
        )
        dlg.present()

    def _print_current_image(
        self,
        *,
        layout_id: str = "full_page",
        fit_to_frame: bool = True,
        copies: int = 1,
    ) -> None:
        if self._cairo_surface is None or self._img_w <= 0 or self._img_h <= 0:
            return
        self._last_print_layout = layout_id if layout_id in _PRINT_LAYOUT_MAP else "full_page"
        t = self.i18n.t
        surface = self._cairo_surface
        iw = self._img_w
        ih = self._img_h
        has_alpha = self._has_alpha
        job_name = self.current_path.name if self.current_path is not None else t("app.title")

        op = Gtk.PrintOperation()
        op.set_job_name(job_name)
        op.set_n_pages(1)
        op.set_use_full_page(False)
        op.set_unit(Gtk.Unit.POINTS)
        op.set_embed_page_setup(True)
        op.set_show_progress(True)

        ps = self._print_settings or Gtk.PrintSettings()
        try:
            ps.set_n_copies(max(1, int(copies)))
        except Exception:
            pass
        op.set_print_settings(ps)

        if self._page_setup is not None:
            op.set_default_page_setup(self._page_setup)
        elif layout_id == "full_page" and iw > ih:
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
            rects = compute_print_layout_rects(
                self._last_print_layout,
                page_w,
                page_h,
                float(iw),
                float(ih),
                fit_to_frame=fit_to_frame,
                margin_ratio=0.0 if self._last_print_layout == "full_page" else 0.03,
            )
            for rx, ry, rw, rh in rects:
                cr.save()
                cr.rectangle(rx, ry, rw, rh)
                cr.clip()
                if has_alpha:
                    cr.set_source_rgb(1.0, 1.0, 1.0)
                    cr.rectangle(rx, ry, rw, rh)
                    cr.fill()
                x0, y0, _draw_w, _draw_h, scale = compute_print_image_placement(
                    rx,
                    ry,
                    rw,
                    rh,
                    float(iw),
                    float(ih),
                    fit_to_frame=fit_to_frame,
                )
                cr.translate(x0, y0)
                cr.scale(scale, scale)
                cr.set_source_surface(surface, 0.0, 0.0)
                cr.get_source().set_filter(cairo.FILTER_BEST)
                cr.paint()
                cr.restore()

        op.connect("draw-page", _on_draw_page)

        try:
            res = op.run(Gtk.PrintOperationAction.PRINT_DIALOG, self)
            if res == Gtk.PrintOperationResult.APPLY:
                self._print_settings = op.get_print_settings()
                self._page_setup = op.get_default_page_setup()
                self._show_toast(t("toast.printed", name=job_name))
            elif res == Gtk.PrintOperationResult.ERROR:
                self._show_toast(t("err.print_failed", detail="Print operation error"))
        except GLib.Error as exc:
            self._show_toast(t("err.print_failed", detail=str(exc)))
        except Exception as exc:
            self._show_toast(t("err.print_failed", detail=str(exc)))

    def _run_page_setup(self) -> None:
        if self._cairo_surface is None:
            return
        try:
            settings = self._print_settings or Gtk.PrintSettings()
            cur_setup = self._page_setup or Gtk.PageSetup()
            self._page_setup = Gtk.print_run_page_setup_dialog(self, cur_setup, settings)
            self._print_settings = settings
        except Exception:
            self._print_current_image()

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
        if path is not None:
            def _do_load() -> None:
                self.load_path(path, rescan=True)

            if not self.slideshow_active and self._confirm_unsaved_rotation(_do_load):
                return True
            _do_load()
            return True
        return False

    # ------------------------------------------------------------------
    # Slideshow Mode (Fullscreen #080c12 + 3.5s Auto-Advance + HUD)
    # ------------------------------------------------------------------

    def _toggle_slideshow(self) -> None:
        if self.slideshow_active:
            self._stop_slideshow()
        else:
            self._start_slideshow()

    def _start_slideshow(self) -> bool:
        if self._cairo_surface is None:
            self._open_file_dialog()
            return False
        if self.crop_mode:
            self._exit_crop_mode()
        self.slideshow_active = True
        self.slideshow_paused = False
        if self.slideshow_shuffle:
            self._rebuild_slideshow_order()
        else:
            self._slideshow_order = []
        self.fit_mode = True
        self.pan_x = 0.0
        self.pan_y = 0.0
        self.add_css_class("pv-slideshow")
        (self.get_titlebar() or self.titlebar_handle).set_visible(False)
        self.cmd_bar.set_visible(False)
        self.footer_bar.set_visible(False)
        self.fullscreen()
        self._reset_slideshow_timer()
        self._update_hud_state()
        self._reveal_slideshow_hud()
        self.play_orb_glyph.queue_draw()
        self.canvas.queue_draw()
        return False

    def _stop_slideshow(self, call_unfullscreen: bool = True) -> None:
        self._cancel_timer("_slideshow_timer")
        self._cancel_timer("_hud_hide_timer")
        self.slideshow_active = False
        self.slideshow_paused = False
        self.slideshow_hud.set_visible(False)
        self.remove_css_class("pv-slideshow")
        (self.get_titlebar() or self.titlebar_handle).set_visible(True)
        self.cmd_bar.set_visible(True)
        self.footer_bar.set_visible(True)
        if call_unfullscreen and self.is_fullscreen():
            self.unfullscreen()
        self._last_reported_pct = -1
        self._update_status_only()
        self.play_orb_glyph.queue_draw()
        self.canvas.queue_draw()

    def _rebuild_slideshow_order(self) -> None:
        n = len(self.siblings)
        if n <= 1:
            self._slideshow_order = list(range(n))
            return
        rest = [i for i in range(n) if i != self.current_index]
        random.shuffle(rest)
        if 0 <= self.current_index < n:
            self._slideshow_order = [self.current_index, *rest]
        else:
            self._slideshow_order = rest

    def _set_slideshow_speed(self, interval_ms: int) -> None:
        self.slideshow_interval_ms = max(500, int(interval_ms))
        if self.slideshow_active and not self.slideshow_paused:
            self._reset_slideshow_timer()

    def _toggle_slideshow_shuffle(self) -> None:
        self.slideshow_shuffle = not self.slideshow_shuffle
        if self.slideshow_shuffle:
            self._rebuild_slideshow_order()
        else:
            self._slideshow_order = []

    def _toggle_slideshow_loop(self) -> None:
        self.slideshow_loop = not self.slideshow_loop

    def _reset_slideshow_timer(self) -> None:
        self._cancel_timer("_slideshow_timer")
        if self.slideshow_active and not self.slideshow_paused and len(self.siblings) > 1:
            self._slideshow_timer = GLib.timeout_add(
                self.slideshow_interval_ms,
                self._on_slideshow_tick,
            )

    def _advance_slideshow(self) -> bool:
        n = len(self.siblings)
        if n <= 1:
            return False
        if self.slideshow_shuffle:
            if len(self._slideshow_order) != n:
                self._rebuild_slideshow_order()
            try:
                pos = self._slideshow_order.index(self.current_index)
            except ValueError:
                pos = 0
            if pos + 1 < len(self._slideshow_order):
                self._load_sibling_index(self._slideshow_order[pos + 1], animate_fade=True)
                return True
            if not self.slideshow_loop:
                self.slideshow_paused = True
                self._cancel_timer("_slideshow_timer")
                self._update_hud_state()
                self._reveal_slideshow_hud()
                return False
            order = list(range(n))
            random.shuffle(order)
            if order[0] == self.current_index and n > 1:
                order[0], order[-1] = order[-1], order[0]
            self._slideshow_order = order
            self._load_sibling_index(order[0], animate_fade=True)
            return True

        if self.current_index + 1 < n:
            self._load_sibling_index(self.current_index + 1, animate_fade=True)
            return True
        if not self.slideshow_loop:
            self.slideshow_paused = True
            self._cancel_timer("_slideshow_timer")
            self._update_hud_state()
            self._reveal_slideshow_hud()
            return False
        self._load_sibling_index(0, animate_fade=True)
        return True

    def _on_slideshow_tick(self) -> bool:
        if not self.slideshow_active or self.slideshow_paused or len(self.siblings) <= 1:
            self._slideshow_timer = 0
            return False
        advanced = self._advance_slideshow()
        self._update_hud_state()
        if not advanced:
            self._slideshow_timer = 0
            return False
        return True

    def _toggle_slideshow_pause(self) -> None:
        if not self.slideshow_active:
            return
        self.slideshow_paused = not self.slideshow_paused
        if self.slideshow_paused:
            self._cancel_timer("_slideshow_timer")
        else:
            # If user unpauses at the last photo while Loop is off, wrap cleanly to restart
            n = len(self.siblings)
            if not self.slideshow_loop and n > 1:
                at_end = False
                if self.slideshow_shuffle and len(self._slideshow_order) == n:
                    at_end = self._slideshow_order[-1] == self.current_index
                elif not self.slideshow_shuffle:
                    at_end = self.current_index >= n - 1
                if at_end:
                    if self.slideshow_shuffle:
                        order = list(range(n))
                        random.shuffle(order)
                        self._slideshow_order = order
                        self._load_sibling_index(order[0], animate_fade=True)
                    else:
                        self._load_sibling_index(0, animate_fade=True)
            self._reset_slideshow_timer()
        self._update_hud_state()
        self._reveal_slideshow_hud()

    def _show_slideshow_context_menu(self, x: float, y: float) -> None:
        t = self.i18n.t
        pop = self._make_win32_menu(self.canvas, min_width=214)
        pop.add_item(
            t("ss.resume") if self.slideshow_paused else t("ss.pause"),
            self._toggle_slideshow_pause,
            icon_name="media-playback-start" if self.slideshow_paused else "media-playback-pause",
            shortcut="Space",
            bold=True,
        )
        pop.add_separator()
        pop.add_item(
            t("ss.shuffle"),
            self._toggle_slideshow_shuffle,
            checked=self.slideshow_shuffle,
        )
        pop.add_item(
            t("ss.loop"),
            self._toggle_slideshow_loop,
            checked=self.slideshow_loop,
        )
        pop.add_separator()

        def _build_speed_submenu(sub: Win32MenuPopover) -> None:
            sub.add_item(
                t("ss.speed_slow"),
                lambda: self._set_slideshow_speed(SLIDESHOW_SPEED_SLOW_MS),
                radio=True,
                checked=(self.slideshow_interval_ms == SLIDESHOW_SPEED_SLOW_MS),
            )
            sub.add_item(
                t("ss.speed_medium"),
                lambda: self._set_slideshow_speed(SLIDESHOW_SPEED_MEDIUM_MS),
                radio=True,
                checked=(self.slideshow_interval_ms == SLIDESHOW_SPEED_MEDIUM_MS),
            )
            sub.add_item(
                t("ss.speed_fast"),
                lambda: self._set_slideshow_speed(SLIDESHOW_SPEED_FAST_MS),
                radio=True,
                checked=(self.slideshow_interval_ms == SLIDESHOW_SPEED_FAST_MS),
            )

        pop.add_submenu(t("ss.speed"), _build_speed_submenu)
        pop.add_separator()
        pop.add_item(
            t("ss.exit"),
            self._stop_slideshow,
            icon_name="application-exit",
            shortcut="Esc",
        )
        pop.popup_at(x, y)

    def _reveal_slideshow_hud(self) -> None:
        if not self.slideshow_active:
            return
        self.slideshow_hud.set_visible(True)
        self._cancel_timer("_hud_hide_timer")
        self._hud_hide_timer = GLib.timeout_add(HUD_HIDE_MS, self._hide_slideshow_hud)

    def _hide_slideshow_hud(self) -> bool:
        self._hud_hide_timer = 0
        if self.slideshow_active:
            self.slideshow_hud.set_visible(False)
        return False

    def _update_hud_state(self) -> None:
        t = self.i18n.t
        if self.siblings and self.current_index >= 0:
            self.hud_counter_lbl.set_text(f"{self.current_index + 1} / {len(self.siblings)}")
        else:
            self.hud_counter_lbl.set_text("")
        self.btn_hud_play.set_tooltip_text(t("tip.resume") if self.slideshow_paused else t("tip.pause"))
        self.hud_play_glyph.queue_draw()

    # ------------------------------------------------------------------
    # Popovers: Win32MenuPopover (File, Print, Open, Context), Info, Zoom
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
        min_width: int = 196,
        extra_class: str = "",
    ) -> Win32MenuPopover:
        self._close_popover()
        pop = Win32MenuPopover(anchor, min_width=min_width, extra_class=extra_class)
        self._active_popover = pop
        return pop

    def _build_file_popover(self, anchor: Gtk.Widget) -> Win32MenuPopover:
        t = self.i18n.t
        has_file = self.current_path is not None
        has_img = self._pixbuf is not None
        self._close_popover()
        pop = Win32MenuPopover(anchor, min_width=216)

        pop.add_item(
            t("menu.open_file"),
            self._open_file_dialog,
            icon_name="document-open",
            shortcut="Ctrl+O",
        )
        pop.add_item(
            t("menu.open_folder"),
            self._open_containing_folder,
            icon_name="folder-open",
            sensitive=has_file,
        )
        pop.add_item(
            t("menu.copy_image"),
            self._copy_current_image,
            icon_name="edit-copy",
            shortcut="Ctrl+C",
            sensitive=has_img,
        )
        pop.add_item(
            t("menu.copy_path"),
            self._copy_current_path,
            icon_name="edit-copy",
            sensitive=has_file,
        )
        pop.add_item(
            t("menu.set_wallpaper"),
            self._set_as_desktop_background,
            icon_name="preferences-desktop-wallpaper",
            sensitive=has_img,
        )
        pop.add_separator()
        pop.add_item(
            t("menu.crop"),
            self._enter_crop_mode,
            icon_name="edit-cut",
            shortcut="Ctrl+Shift+X",
            sensitive=has_img,
        )
        pop.add_item(
            t("menu.print"),
            self._show_print_pictures_dialog,
            icon_name="document-print",
            shortcut="Ctrl+P",
            sensitive=has_img,
        )
        if has_img:
            pop.add_item(
                t("menu.save_rotated") if self.rotation_deg != 0 else t("menu.save_copy"),
                self._save_rotated_copy_dialog,
                icon_name="document-save-as",
                shortcut="Ctrl+S",
            )
        pop.add_separator()
        pop.add_item(
            t("menu.delete"),
            self._confirm_trash_current,
            icon_name="user-trash",
            shortcut="Del",
            sensitive=has_file,
        )
        pop.add_item(
            t("menu.properties"),
            self._show_properties_dialog,
            icon_name="document-properties",
            shortcut="Alt+Enter",
            sensitive=has_file,
        )
        pop.add_separator()
        pop.add_item(
            t("menu.exit"),
            self.close,
            icon_name="application-exit",
            shortcut="Ctrl+Q",
        )
        return pop

    def _show_file_popover(self, anchor: Gtk.Widget) -> None:
        self.menu_bar_ctrl.open_index(0, focus_first=False)

    def _build_print_popover(self, anchor: Gtk.Widget) -> Win32MenuPopover | None:
        if self._cairo_surface is None:
            return None
        t = self.i18n.t
        self._close_popover()
        pop = Win32MenuPopover(anchor, min_width=184)
        pop.add_item(
            t("menu.print"),
            self._show_print_pictures_dialog,
            icon_name="document-print",
            shortcut="Ctrl+P",
            bold=True,
        )
        pop.add_item(
            t("menu.page_setup"),
            self._run_page_setup,
            icon_name="document-page-setup",
        )
        return pop

    def _show_print_popover(self, anchor: Gtk.Widget) -> None:
        if self._cairo_surface is None:
            return
        self.menu_bar_ctrl.open_index(1, focus_first=False)

    def _build_open_popover(self, anchor: Gtk.Widget) -> Win32MenuPopover | None:
        if self.current_path is None:
            return None
        t = self.i18n.t
        self._close_popover()
        pop = Win32MenuPopover(anchor, min_width=204)

        pop.add_item(
            t("menu.open_default"),
            self._open_with_default_app,
            icon_name="image-x-generic",
            bold=True,
        )
        pop.add_item(
            t("menu.open_gimp"),
            self._open_with_gimp,
            icon_name="applications-graphics",
        )
        pop.add_item(
            t("menu.open_explorer"),
            self._open_containing_folder,
            icon_name="system-file-manager",
        )

        # Also list other registered system image applications if available
        extras = self._discover_other_image_apps(self.current_path)
        if extras:
            pop.add_separator()
            for app_info in extras[:4]:
                pop.add_item(
                    app_info.get_display_name(),
                    lambda ai=app_info: self._launch_app_info(ai),
                    icon_name="application-x-executable",
                )

        return pop

    def _show_open_popover(self, anchor: Gtk.Widget) -> None:
        if self.current_path is None:
            return
        self.menu_bar_ctrl.open_index(2, focus_first=False)

    def _show_info_popover(self, anchor: Gtk.Widget) -> None:
        if self.current_path is None:
            return
        t = self.i18n.t
        self._close_popover()
        pop = self.make_popover(anchor)
        pop.add_css_class("pv-info-popover")
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=7)
        outer.set_margin_top(6)
        outer.set_margin_bottom(6)
        outer.set_margin_start(10)
        outer.set_margin_end(10)

        hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        hdr.append(make_color_icon("image-x-generic", 24, "aero7-app-icon"))
        title = Gtk.Label(label=self.current_path.name, xalign=0.0)
        title.add_css_class("pv-info-title")
        title.set_ellipsize(Pango.EllipsizeMode.END)
        title.set_max_width_chars(32)
        title.set_valign(Gtk.Align.CENTER)
        hdr.append(title)
        outer.append(hdr)
        outer.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))

        grid = Gtk.Grid(column_spacing=14, row_spacing=5)
        pct = int(round(self._current_scale() * 100.0))
        dims = f"{self._img_w} × {self._img_h} px" if self._img_w > 0 else "—"
        rows = [
            (t("info.dimensions"), dims),
            (t("info.format"), self._file_format or "—"),
            (t("info.size"), _format_size(self._file_size)),
            (t("info.modified"), _format_mtime(self._file_mtime)),
            (t("info.rotation"), f"{self.rotation_deg}°"),
            (t("info.zoom"), f"{pct}%"),
        ]
        for idx, (k, v) in enumerate(rows):
            kl = Gtk.Label(label=k, xalign=0.0)
            kl.add_css_class("pv-info-key")
            vl = Gtk.Label(label=v, xalign=0.0)
            vl.add_css_class("pv-info-val")
            vl.set_selectable(True)
            grid.attach(kl, 0, idx, 1, 1)
            grid.attach(vl, 1, idx, 1, 1)
        outer.append(grid)

        exif_rows = self._exif_display_rows()
        if exif_rows:
            outer.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))
            exif_grid = Gtk.Grid(column_spacing=14, row_spacing=4)
            for idx, (k, v) in enumerate(exif_rows):
                kl = Gtk.Label(label=k, xalign=0.0)
                kl.add_css_class("pv-info-key")
                vl = Gtk.Label(label=v, xalign=0.0)
                vl.add_css_class("pv-info-val")
                vl.set_selectable(True)
                exif_grid.attach(kl, 0, idx, 1, 1)
                exif_grid.attach(vl, 1, idx, 1, 1)
            outer.append(exif_grid)

        outer.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))
        self.add_menu_row(outer, t("info.more_props"), self._show_properties_dialog, pop, shortcut="Alt+Enter")

        pop.set_child(outer)
        pop.popup()

    def _show_zoom_popover(self, anchor: Gtk.Widget) -> None:
        """Authentic Windows 7 Photo Viewer Vertical Zoom Slider Popover (10%-1600% piecewise log)."""
        if self._cairo_surface is None:
            return
        t = self.i18n.t
        self._close_popover()
        pop = self.make_popover(anchor)
        pop.add_css_class("pv-zoom-popover")
        pop.set_position(Gtk.PositionType.TOP)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)

        cur_pct = int(round(self._current_scale() * 100.0))
        readout = Gtk.Label(label=f"{cur_pct}%")
        readout.add_css_class("pv-zoom-readout")
        box.append(readout)

        scale = Gtk.Scale.new_with_range(Gtk.Orientation.VERTICAL, 0.0, 1.0, 0.01)
        scale.add_css_class("pv-zoom-scale")
        scale.set_inverted(True)  # 1600% at top, 100% midpoint, 10% at bottom just like Windows 7!
        scale.set_draw_value(False)
        scale.set_size_request(58, 152)
        scale.set_halign(Gtk.Align.CENTER)
        scale.add_mark(zoom_pct_to_slider_pos(10.0), Gtk.PositionType.RIGHT, None)
        scale.add_mark(zoom_pct_to_slider_pos(50.0), Gtk.PositionType.RIGHT, None)
        scale.add_mark(zoom_pct_to_slider_pos(100.0), Gtk.PositionType.RIGHT, "100%")
        scale.add_mark(zoom_pct_to_slider_pos(400.0), Gtk.PositionType.RIGHT, None)
        scale.add_mark(zoom_pct_to_slider_pos(1600.0), Gtk.PositionType.RIGHT, None)

        self._syncing_slider = True
        scale.set_value(zoom_pct_to_slider_pos(float(cur_pct)))
        self._syncing_slider = False

        def _on_slider_changed(sc: Gtk.Scale) -> None:
            if self._syncing_slider:
                return
            pct = slider_pos_to_zoom_pct(sc.get_value())
            readout.set_text(f"{int(round(pct))}%")
            self.set_zoom(pct / 100.0)

        scale.connect("value-changed", _on_slider_changed)
        box.append(scale)

        box.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))
        is_actual = not self.fit_mode and abs(self._current_scale() - 1.0) < 0.015
        self.add_menu_row(
            box,
            t("menu.actual_size"),
            self.set_actual_size,
            pop,
            active=is_actual,
            checked=is_actual,
        )
        self.add_menu_row(
            box,
            t("menu.fit_window"),
            self.set_fit_mode,
            pop,
            active=self.fit_mode,
            checked=self.fit_mode,
        )

        pop.set_child(box)
        pop.popup()

    def _show_canvas_context_menu(self, x: float, y: float) -> None:
        t = self.i18n.t
        pop = self._make_win32_menu(self.canvas, min_width=220)
        if self.current_path is None:
            pop.add_item(
                t("menu.open_file"),
                self._open_file_dialog,
                icon_name="document-open",
                shortcut="Ctrl+O",
            )
        else:
            has_multi = len(self.siblings) > 1
            has_img = self._pixbuf is not None
            pop.add_item(t("menu.prev"), self.go_prev, icon_name="go-previous", shortcut="←", sensitive=has_multi)
            pop.add_item(t("menu.next"), self.go_next, icon_name="go-next", shortcut="→", sensitive=has_multi)
            pop.add_item(
                t("menu.slideshow"),
                self._toggle_slideshow,
                icon_name="media-playback-start",
                shortcut="F11",
                sensitive=has_img,
            )
            pop.add_separator()
            pop.add_item(t("menu.zoom_in"), lambda: self.zoom_step(1.25), icon_name="zoom-in", shortcut="+", sensitive=has_img)
            pop.add_item(t("menu.zoom_out"), lambda: self.zoom_step(0.80), icon_name="zoom-out", shortcut="-", sensitive=has_img)
            is_actual = has_img and not self.fit_mode and abs(self._current_scale() - 1.0) < 0.015
            pop.add_item(
                t("menu.actual_size"),
                self.set_actual_size,
                shortcut="1",
                sensitive=has_img,
                radio=True,
                checked=is_actual,
            )
            pop.add_item(
                t("menu.fit_window"),
                self.set_fit_mode,
                shortcut="0",
                sensitive=has_img,
                radio=True,
                checked=(has_img and self.fit_mode),
            )
            pop.add_separator()
            pop.add_item(t("menu.rot_ccw"), self.rotate_ccw, icon_name="object-rotate-left", shortcut="Ctrl+,", sensitive=has_img)
            pop.add_item(t("menu.rot_cw"), self.rotate_cw, icon_name="object-rotate-right", shortcut="Ctrl+.", sensitive=has_img)
            pop.add_item(t("menu.crop"), self._enter_crop_mode, icon_name="edit-cut", shortcut="Ctrl+Shift+X", sensitive=has_img)
            pop.add_item(t("menu.print"), self._print_current_image, icon_name="document-print", shortcut="Ctrl+P", sensitive=has_img)
            pop.add_separator()
            pop.add_item(t("menu.open_folder"), self._open_containing_folder, icon_name="folder-open")
            pop.add_item(t("menu.copy_image"), self._copy_current_image, icon_name="edit-copy", shortcut="Ctrl+C", sensitive=has_img)
            pop.add_item(t("menu.copy_path"), self._copy_current_path, icon_name="edit-copy")
            pop.add_item(t("menu.set_wallpaper"), self._set_as_desktop_background, icon_name="preferences-desktop-wallpaper", sensitive=has_img)
            pop.add_item(t("menu.delete"), self._confirm_trash_current, icon_name="user-trash", shortcut="Del")
            pop.add_item(t("menu.properties"), self._show_properties_dialog, icon_name="document-properties", shortcut="Alt+Enter")

        pop.popup_at(x, y)

    # ------------------------------------------------------------------
    # File Actions, External Launchers & Dialogs
    # ------------------------------------------------------------------

    def _open_file_dialog(self) -> None:
        if not self.slideshow_active and self._confirm_unsaved_rotation(self._open_file_dialog_direct):
            return
        self._open_file_dialog_direct()

    def _open_file_dialog_direct(self) -> None:
        t = self.i18n.t
        init_dir = self.current_path.parent if self.current_path else Path.home() / "Pictures"
        if not init_dir.is_dir():
            init_dir = Path.home()

        open_file_dialog(
            self,
            title=t("dlg.open_title"),
            initial_dir=init_dir,
            filters=[
                (
                    t("filter.images"),
                    ["*.png", "*.jpg", "*.jpeg", "*.webp", "*.gif", "*.bmp", "*.svg", "*.tif", "*.tiff", "*.ico", "*.avif"],
                ),
                (t("filter.all"), ["*"]),
            ],
            on_select=lambda path_str: self.load_path(Path(path_str), rescan=True),
            i18n=self.i18n,
        )

    def _save_rotated_copy_dialog(self, on_saved: Callable[[], None] | None = None) -> None:
        if self._pixbuf is None or self.current_path is None:
            return
        # Snapshot active image & path before launching async dialog so switching photos mid-dialog never saves the wrong image
        source_pixbuf = self._pixbuf
        source_path = self.current_path
        was_rotated = self.rotation_deg != 0
        t = self.i18n.t

        stem = source_path.stem
        ext = source_path.suffix.lower()
        fmt_ext_map = {"JPEG": ".jpg", "WEBP": ".webp", "BMP": ".bmp", "PNG": ".png"}
        out_ext = ext if ext in (".png", ".jpg", ".jpeg", ".webp", ".bmp") else fmt_ext_map.get((self._file_format or "").upper(), ".png")
        suffix = "_rotated" if was_rotated else "_copy"

        png_flt = (t("filter.export_png"), ["*.png"])
        jpg_flt = (t("filter.export_jpeg"), ["*.jpg", "*.jpeg"])
        webp_flt = (t("filter.export_webp"), ["*.webp"])
        if out_ext in (".jpg", ".jpeg"):
            save_filters = [jpg_flt, png_flt, webp_flt]
        elif out_ext == ".webp":
            save_filters = [webp_flt, png_flt, jpg_flt]
        else:
            save_filters = [png_flt, jpg_flt, webp_flt]

        def _on_selected(path_str: str) -> None:
            try:
                dest = Path(path_str)
                _save_pixbuf_as_format(source_pixbuf, dest, t("err.webp_unsupported"))
                try:
                    self._preload_cache.evict(dest.resolve())
                except Exception:
                    pass
                if self.current_path == source_path:
                    self._rotation_dirty = False
                self._show_toast(t("toast.saved", name=dest.name))
                active_path = self.current_path
                if active_path is not None:
                    try:
                        if dest.parent.resolve() == active_path.parent.resolve():
                            self.siblings = self._scan_siblings(active_path)
                            try:
                                self.current_index = self.siblings.index(active_path.resolve())
                            except ValueError:
                                pass
                            self._update_status_only()
                            self._sync_controls()
                    except Exception:
                        pass
                if on_saved is not None:
                    on_saved()
            except Exception as exc:
                self._show_toast(t("err.save_failed", detail=str(exc)))

        save_file_dialog(
            self,
            title=t("dlg.save_title"),
            initial_dir=source_path.parent,
            initial_name=f"{stem}{suffix}{out_ext}",
            filters=save_filters,
            on_select=_on_selected,
            i18n=self.i18n,
        )

    def _open_containing_folder(self) -> None:
        if self.current_path is None:
            return
        folder = self.current_path.parent
        explorer_bin = Path.home() / ".local/bin/aero7-explorer"
        explorer_cmd: str | None = (
            str(explorer_bin)
            if explorer_bin.is_file() and os.access(explorer_bin, os.X_OK)
            else shutil.which("aero7-explorer")
        )
        try:
            if explorer_cmd:
                subprocess.Popen(
                    [explorer_cmd, folder.as_uri()],
                    start_new_session=True,
                )
            else:
                Gio.AppInfo.launch_default_for_uri(folder.as_uri(), None)
        except Exception as exc:
            self._show_toast(self.i18n.t("err.open_failed", detail=str(exc)))

    def _copy_current_image(self) -> bool:
        """Copy real Gdk.Texture image pixels (including current rotation/frame) to clipboard."""
        if self._cairo_surface is None and self._pixbuf is None:
            return False
        display = Gdk.Display.get_default()
        if display is None:
            return False
        try:
            texture: Gdk.Texture | None = None
            if self._cairo_surface is not None:
                buf = io.BytesIO()
                self._cairo_surface.write_to_png(buf)
                texture = Gdk.Texture.new_from_bytes(GLib.Bytes.new(buf.getvalue()))
            elif self._pixbuf is not None:
                texture = Gdk.Texture.new_for_pixbuf(self._pixbuf)
            if texture is None:
                return False
            clipboard = display.get_clipboard()
            if hasattr(clipboard, "set_texture"):
                clipboard.set_texture(texture)
            else:
                clipboard.set_content(Gdk.ContentProvider.new_for_value(texture))
            self._show_toast(self.i18n.t("toast.copied_image"))
            return True
        except Exception as exc:
            self._show_toast(self.i18n.t("err.copy_failed", detail=str(exc)))
            return False

    def _copy_current_path(self) -> None:
        if self.current_path is None:
            return
        display = Gdk.Display.get_default()
        if display is not None:
            display.get_clipboard().set(str(self.current_path))
            self._show_toast(self.i18n.t("toast.copied"))

    def _set_as_desktop_background(self) -> None:
        if self.current_path is None or not self.current_path.is_file():
            return
        t = self.i18n.t
        try:
            uri = self.current_path.resolve().as_uri()
            schema_src = Gio.SettingsSchemaSource.get_default()
            schema = (
                schema_src.lookup("org.gnome.desktop.background", True)
                if schema_src is not None
                else None
            )
            if schema is not None:
                bg = Gio.Settings.new("org.gnome.desktop.background")
                bg.set_string("picture-uri", uri)
                if schema.has_key("picture-uri-dark"):
                    bg.set_string("picture-uri-dark", uri)
                Gio.Settings.sync()
            else:
                subprocess.run(
                    ["gsettings", "set", "org.gnome.desktop.background", "picture-uri", uri],
                    check=True,
                    capture_output=True,
                )
                subprocess.run(
                    ["gsettings", "set", "org.gnome.desktop.background", "picture-uri-dark", uri],
                    check=False,
                    capture_output=True,
                )
            self._show_toast(t("toast.wallpaper_set", name=self.current_path.name))
        except Exception as exc:
            self._show_toast(t("err.wallpaper_failed", detail=str(exc)))

    def _open_with_default_app(self) -> None:
        if self.current_path is None:
            return
        try:
            Gio.AppInfo.launch_default_for_uri(self.current_path.as_uri(), None)
        except Exception as exc:
            self._show_toast(self.i18n.t("err.open_failed", detail=str(exc)))

    def _open_with_gimp(self) -> None:
        if self.current_path is None:
            return
        gimp_bin = shutil.which("gimp")
        try:
            if gimp_bin:
                subprocess.Popen([gimp_bin, str(self.current_path)], start_new_session=True)
                return
            for desktop_id in ("gimp.desktop", "org.gimp.GIMP.desktop"):
                info = Gio.DesktopAppInfo.new(desktop_id)
                if info is not None:
                    info.launch([Gio.File.new_for_path(str(self.current_path))], None)
                    return
            self._show_toast(self.i18n.t("toast.no_gimp"))
        except Exception as exc:
            self._show_toast(self.i18n.t("err.open_failed", detail=str(exc)))

    def _discover_other_image_apps(self, path: Path) -> list[Gio.AppInfo]:
        try:
            mime, _uncertain = Gio.content_type_guess(path.name, None)
            if not mime:
                return []
            apps = Gio.AppInfo.get_all_for_type(mime)
            out: list[Gio.AppInfo] = []
            seen: set[str] = set()
            for ai in apps:
                aid = (ai.get_id() or "").lower()
                if "photoviewer" in aid or "gimp" in aid or aid in seen:
                    continue
                seen.add(aid)
                out.append(ai)
            return out
        except Exception:
            return []

    def _launch_app_info(self, app_info: Gio.AppInfo) -> None:
        if self.current_path is None:
            return
        try:
            app_info.launch([Gio.File.new_for_path(str(self.current_path))], None)
        except Exception as exc:
            self._show_toast(self.i18n.t("err.open_failed", detail=str(exc)))

    def _confirm_trash_current(self) -> None:
        if self.current_path is None:
            return
        target = self.current_path
        t = self.i18n.t
        show_aero7_confirm_dialog(
            self,
            title=t("dlg.delete_title"),
            message=t("dlg.delete_body", name=target.name),
            on_confirm=lambda: self._trash_path(target),
            icon_name="user-trash",
            title_icon="user-trash",
            confirm_label=t("dlg.delete_btn"),
            cancel_label=t("dlg.cancel"),
            enable_yn_keys=False,
            width=410,
        )

    def _trash_path(self, target: Path) -> None:
        t = self.i18n.t
        try:
            Gio.File.new_for_path(str(target)).trash(None)
        except Exception as exc:
            self._show_toast(t("err.trash_failed", detail=str(exc)))
            return

        self._preload_cache.evict(target)
        self._show_toast(t("toast.trashed", name=target.name))
        old_idx = self.current_index
        self.siblings = [p for p in self.siblings if p != target]
        if self.siblings:
            next_idx = min(max(0, old_idx), len(self.siblings) - 1)
            self._load_sibling_index(next_idx)
        else:
            self._clear_to_empty()

    def _confirm_permanent_delete_current(self) -> None:
        if self.current_path is None:
            return
        target = self.current_path
        t = self.i18n.t
        show_aero7_confirm_dialog(
            self,
            title=t("dlg.perm_delete_title"),
            message=t("dlg.perm_delete_body", name=target.name),
            on_confirm=lambda: self._permanent_delete_path(target),
            icon_name="dialog-warning",
            title_icon="dialog-warning",
            confirm_label=t("dlg.perm_delete_btn"),
            cancel_label=t("dlg.cancel"),
            default_cancel=True,
            enable_yn_keys=False,
            width=430,
        )

    def _permanent_delete_path(self, target: Path) -> None:
        t = self.i18n.t
        try:
            target.unlink()
        except Exception as exc:
            self._show_toast(t("err.perm_delete_failed", detail=str(exc)))
            return

        self._preload_cache.evict(target)
        self._show_toast(t("toast.perm_deleted", name=target.name))
        old_idx = self.current_index
        self.siblings = [p for p in self.siblings if p != target]
        if self.siblings:
            next_idx = min(max(0, old_idx), len(self.siblings) - 1)
            self._load_sibling_index(next_idx)
        else:
            self._clear_to_empty()

    def _exif_display_rows(self) -> list[tuple[str, str]]:
        if not self._exif_data:
            return []
        t = self.i18n.t
        mapping = (
            ("Make", "exif.make"),
            ("Model", "exif.model"),
            ("DateTimeOriginal", "exif.date_taken"),
            ("ExposureTime", "exif.exposure"),
            ("FNumber", "exif.fnumber"),
            ("ISOSpeedRatings", "exif.iso"),
            ("FocalLength", "exif.focal_length"),
        )
        rows: list[tuple[str, str]] = []
        for tag_key, i18n_key in mapping:
            val = self._exif_data.get(tag_key)
            if val:
                rows.append((t(i18n_key), val))
        return rows

    def _show_properties_dialog(self) -> None:
        if self.current_path is None:
            return
        t = self.i18n.t
        path = self.current_path

        dlg = Aero7DialogWindow(
            self,
            title=t("dlg.props_title", name=path.name),
            icon_name="image-x-generic",
            width=436,
            modal=True,
            resizable=False,
            white_client=False,
        )

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        content.add_css_class("aero7-dialog-body")
        content.add_css_class("gray-bg")
        content.set_vexpand(True)

        hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        hdr.append(make_color_icon("image-x-generic", 40, "aero7-app-icon"))
        nlbl = Gtk.Label(label=path.name, xalign=0.0)
        nlbl.add_css_class("pv-info-title")
        nlbl.set_wrap(True)
        nlbl.set_max_width_chars(34)
        nlbl.set_valign(Gtk.Align.CENTER)
        hdr.append(nlbl)
        content.append(hdr)

        grp_outer, grp_inner = Aero7PropertySheetDialog.make_groupbox(t("info.title"))
        grp_frame = grp_outer.get_first_child()
        if isinstance(grp_frame, Gtk.Frame):
            grp_frame.add_css_class("pv-win7-groupbox")
        grid = Gtk.Grid(column_spacing=14, row_spacing=6)
        dims = f"{self._img_w} × {self._img_h} px" if self._img_w > 0 else "—"
        pct = int(round(self._current_scale() * 100.0))
        rows = [
            (t("info.format"), self._file_format or "—"),
            (t("info.dimensions"), dims),
            (t("info.size"), _format_size(self._file_size)),
            (t("info.modified"), _format_mtime(self._file_mtime)),
            (t("info.rotation"), f"{self.rotation_deg}°"),
            (t("info.zoom"), f"{pct}%"),
            (t("info.folder"), str(path.parent)),
            (t("info.path"), str(path)),
        ]
        for idx, (k, v) in enumerate(rows):
            kl = Gtk.Label(label=k, xalign=0.0)
            kl.add_css_class("pv-info-key")
            kl.set_valign(Gtk.Align.START)
            vl = Gtk.Label(label=v, xalign=0.0)
            vl.add_css_class("pv-info-val")
            vl.set_selectable(True)
            vl.set_wrap(True)
            vl.set_max_width_chars(36)
            grid.attach(kl, 0, idx, 1, 1)
            grid.attach(vl, 1, idx, 1, 1)
        grp_inner.append(grid)
        content.append(grp_outer)

        exif_rows = self._exif_display_rows()
        if exif_rows:
            exif_outer, exif_inner = Aero7PropertySheetDialog.make_groupbox(t("exif.section"))
            exif_frame = exif_outer.get_first_child()
            if isinstance(exif_frame, Gtk.Frame):
                exif_frame.add_css_class("pv-win7-groupbox")
            exif_grid = Gtk.Grid(column_spacing=14, row_spacing=5)
            for idx, (k, v) in enumerate(exif_rows):
                kl = Gtk.Label(label=k, xalign=0.0)
                kl.add_css_class("pv-info-key")
                kl.set_valign(Gtk.Align.START)
                vl = Gtk.Label(label=v, xalign=0.0)
                vl.add_css_class("pv-info-val")
                vl.set_selectable(True)
                vl.set_wrap(True)
                vl.set_max_width_chars(36)
                exif_grid.attach(kl, 0, idx, 1, 1)
                exif_grid.attach(vl, 1, idx, 1, 1)
            exif_inner.append(exif_grid)
            content.append(exif_outer)

        dlg.client_box.append(content)

        btns = dlg.add_footer_buttons([(t("dlg.ok"), dlg.close, True)])
        dlg.present()
        btns[0].grab_focus()

    def _show_about_dialog(self) -> None:
        t = self.i18n.t
        dlg = Aero7DialogWindow(
            self,
            title=t("dlg.about_title"),
            icon_name="aero7-photoviewer",
            width=460,
            modal=True,
            resizable=False,
            white_client=True,
        )

        body = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        body.add_css_class("aero7-dialog-about-banner")
        body.set_vexpand(True)

        ico = make_color_icon("aero7-photoviewer", 48, "aero7-app-icon", fallback="image-x-generic")
        ico.set_valign(Gtk.Align.START)
        body.append(ico)

        lbl = Gtk.Label(label=t("dlg.about_body"), xalign=0.0)
        lbl.add_css_class("aero7-dialog-message")
        lbl.set_wrap(True)
        lbl.set_max_width_chars(46)
        lbl.set_hexpand(True)
        body.append(lbl)
        dlg.client_box.append(body)

        btns = dlg.add_footer_buttons([(t("dlg.ok"), dlg.close, True)])
        dlg.present()
        btns[0].grab_focus()

    def _show_toast(self, message: str, duration_ms: int = 2300) -> None:
        self._cancel_timer("_toast_timer")
        self.toast_lbl.set_text(message)
        self.toast_lbl.set_visible(True)

        def _hide() -> bool:
            self._toast_timer = 0
            self.toast_lbl.set_visible(False)
            return False

        self._toast_timer = GLib.timeout_add(duration_ms, _hide)

    # ------------------------------------------------------------------
    # I18n, Status Updates & Button Sensitivities
    # ------------------------------------------------------------------

    def _apply_i18n(self) -> None:
        t = self.i18n.t
        self.btn_file.set_label(t("cmd.file"))
        self.btn_print.set_label(t("cmd.print"))
        self.btn_print.set_tooltip_text(t("tip.print"))
        self.btn_open_with.set_label(t("cmd.open"))
        self.btn_cmd_crop.set_label(t("cmd.crop"))
        self.btn_cmd_crop.set_tooltip_text(t("tip.crop"))
        self.btn_info.set_label(t("cmd.info"))
        self.btn_page_prev.set_tooltip_text(t("page.prev"))
        self.btn_page_next.set_tooltip_text(t("page.next"))

        self.crop_hint_lbl.set_text(t("crop.hint"))
        self.btn_crop_reset.set_label(t("crop.reset"))
        self.btn_crop_save.set_label(t("crop.save_as"))
        self.btn_crop_cancel.set_label(t("crop.cancel"))
        if self.crop_mode:
            self._update_crop_bar()

        self.empty_title_lbl.set_text(t("empty.title"))
        self.empty_sub_lbl.set_text(t("empty.subtitle"))
        self.btn_empty_open.set_label(t("empty.open_btn"))

        self.btn_zoom_pop.set_tooltip_text(t("tip.zoom"))
        self._update_fit_tooltip()
        self.btn_prev.set_tooltip_text(t("tip.prev"))
        self.btn_next.set_tooltip_text(t("tip.next"))
        self.btn_play_orb.set_tooltip_text(t("tip.play"))
        self.btn_rot_ccw.set_tooltip_text(t("tip.rot_ccw"))
        self.btn_rot_cw.set_tooltip_text(t("tip.rot_cw"))
        self.btn_delete.set_tooltip_text(t("tip.delete"))
        self.btn_help.set_tooltip_text(t("tip.help"))

        self.btn_hud_prev.set_tooltip_text(t("tip.prev"))
        self.btn_hud_next.set_tooltip_text(t("tip.next"))
        self.btn_hud_exit.set_tooltip_text(t("tip.exit_slideshow"))

        self._update_title_and_status()
        self._update_hud_state()

    def _update_fit_tooltip(self) -> None:
        t = self.i18n.t
        self.btn_fit_toggle.set_tooltip_text(t("tip.actual") if self.fit_mode else t("tip.fit"))

    def _update_title_and_status(self) -> None:
        t = self.i18n.t
        if self.current_path is not None:
            self.set_aero_title(f"{self.current_path.name} - {t('app.title')}")
        else:
            self.set_aero_title(t("app.title"))
        self._update_status_only()

    def _update_status_only(self) -> bool:
        t = self.i18n.t
        if self.current_path is None:
            self.status_lbl.set_text(t("status.ready"))
            self.meta_lbl.set_text("")
            return False

        parts: list[str] = []
        if self.siblings and self.current_index >= 0:
            parts.append(f"{self.current_index + 1} / {len(self.siblings)}")
        if self._img_w > 0 and self._img_h > 0:
            parts.append(f"{self._img_w} × {self._img_h}")
            pct = max(1, int(round(self._current_scale() * 100.0)))
            parts.append(f"{pct}%")
        self.status_lbl.set_text(" · ".join(parts))

        meta_parts: list[str] = []
        if self._file_format:
            meta_parts.append(self._file_format)
        if self._file_size > 0:
            meta_parts.append(_format_size(self._file_size))
        self.meta_lbl.set_text(" · ".join(meta_parts))
        return False

    def _sync_controls(self) -> None:
        has_file = self.current_path is not None
        has_img = self._cairo_surface is not None
        has_multi = len(self.siblings) > 1

        self.btn_open_with.set_sensitive(has_file)
        self.btn_cmd_crop.set_sensitive(has_img)
        self.btn_print.set_sensitive(has_img)
        self.btn_info.set_sensitive(has_file)

        self.btn_zoom_pop.set_sensitive(has_img)
        self.btn_fit_toggle.set_sensitive(has_img)
        self.btn_prev.set_sensitive(has_multi)
        self.btn_next.set_sensitive(has_multi)
        self.btn_play_orb.set_sensitive(has_img)
        self.btn_rot_ccw.set_sensitive(has_img)
        self.btn_rot_cw.set_sensitive(has_img)
        self.btn_delete.set_sensitive(has_file)

        has_pages = self._page_count > 1
        self.tiff_page_box.set_visible(has_pages)
        if has_pages:
            self.tiff_page_lbl.set_text(
                self.i18n.t("page.indicator", cur=self._page_index + 1, total=self._page_count)
            )
            self.btn_page_prev.set_sensitive(self._page_index > 0)
            self.btn_page_next.set_sensitive(self._page_index < self._page_count - 1)

        self.btn_hud_prev.set_sensitive(has_multi)
        self.btn_hud_next.set_sensitive(has_multi)
        self.fit_glyph.queue_draw()
        self.play_orb_glyph.queue_draw()

    def _on_lang_changed(self, *_args) -> None:
        self.i18n.refresh()
        self._apply_i18n()


# ---------------------------------------------------------------------------
# GTK4 Application Entry Point
# ---------------------------------------------------------------------------


class Aero7PhotoViewerApp(Gtk.Application):
    def __init__(self) -> None:
        super().__init__(
            application_id=APP_ID,
            flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE,
        )

    def do_activate(self) -> None:
        win = Aero7PhotoViewerWindow(self)
        win.present()

    def do_command_line(self, command_line: Gio.ApplicationCommandLine) -> int:
        argv = command_line.get_arguments()[1:]
        target_path: Path | None = None
        start_slideshow = False

        for arg in argv:
            if arg in ("--slideshow", "-s"):
                start_slideshow = True
            elif not arg.startswith("-"):
                try:
                    gf = command_line.create_file_for_arg(arg)
                    local_p = gf.get_path()
                    if local_p:
                        target_path = Path(local_p)
                except Exception:
                    target_path = Path(arg).expanduser()

        # Reuse an open empty window if one exists; otherwise open a fresh window
        existing = self.get_windows()
        if target_path is not None and len(existing) == 1:
            first = existing[0]
            if isinstance(first, Aero7PhotoViewerWindow) and first.current_path is None:
                first.load_path(target_path, rescan=True)
                if start_slideshow:
                    GLib.idle_add(first._start_slideshow)
                first.present()
                return 0

        win = Aero7PhotoViewerWindow(
            self,
            initial_path=target_path,
            start_slideshow=start_slideshow,
            defer_load=True,
        )
        win.present()
        return 0


def main() -> int:
    app = Aero7PhotoViewerApp()
    return app.run(sys.argv)


if __name__ == "__main__":
    raise SystemExit(main())
