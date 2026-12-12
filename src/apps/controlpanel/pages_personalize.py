#!/usr/bin/env python3
"""
Aero7 Control Panel - User Avatar Switcher, Upgraded Personalization & Fonts Sub-Pages.
Modular extension for aero7_control_panel.py (Track C-1 / M3.2 + M3.4).

Provides:
  1. M3.2 User Accounts Avatar Switcher (`rebuild_users_page`):
       - Scans `~/.local/share/aero7-avatars/` (8 open-source + 37 Win7 avatars,
         with safe multi-path fallback and full OSError handling) into a Win7 glass
         portrait frame grid.
       - Supports picking any library tile or importing a custom image via Gtk.FileDialog.
       - Center-crops and scales to 128x128 PNG saved atomically to `~/.face` (auto-linked
         with Start Menu) and best-effort async AccountsService (`busctl`/`gdbus`
         SetIconFile) sync for GDM login avatar with silent degradation on failure.
  2. M3.4 Deep Personalization (`rebuild_personalization_page`,
     `sync_personalization_from_gsettings`):
       - 6 Classic Win7 Aero Theme cards (Aero Sky / Aurora Frost / Twilight Violet /
         Emerald Leaf / Crimson Ruby / Graphite Night) with live Cairo miniature glass
         window previews; one-click writes Aero7 glass color, opacity, blur radius,
         streak intensity, and matching desktop wallpaper.
       - Desktop Wallpaper Slideshow (scans `~/.local/share/backgrounds/` + user-chosen
         folders, configures interval, shuffle, picture fit, writes
         `~/.config/aero7-glass/slideshow.json`, installs a stdlib rotator script and
         manages a lightweight user-level systemd timer/service on demand).
       - Save current configuration as custom theme JSON (`~/.config/aero7-glass/themes/*.json`)
         with one-click apply and delete.
       - Retains live 8 glass swatches, 4 frosted blur/opacity sliders, 4 visual effect
         toggles, and live GSettings sync.
  3. M3.4 Fonts Management Sub-Page (`rebuild_fonts_page`):
       - Asynchronous `fc-list` system font family scanner (with Pango fallback),
         pinning & highlighting `Segoe UI`, `Selawik`, `Consolas`, and `Noto Sans`.
       - Real-time PangoCairo multi-size (10/12/16/22/30 pt) preview canvas with editable
         sample text, keyword filtering, and category tabs.
       - Live interface font, monospace font, font size, antialiasing (ClearType/RGBA),
         and hinting controls backed by `org.gnome.desktop.interface`.

Zero third-party pip dependencies (Python 3 stdlib + PyGObject GTK4 / Gio / Gdk /
GdkPixbuf / Cairo / Pango / PangoCairo).
Full 5-language support (en, zh-CN, zh-TW, ja, ko) synced live to Aero7 GSettings.
"""

from __future__ import annotations

import datetime
import json
import math
import os
import random
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
from pathlib import Path
from typing import Any, Callable

import cairo
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gio", "2.0")
gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")

from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk, Pango, PangoCairo  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from common.aero7_window import (  # noqa: E402
    make_color_icon,
    show_aero7_confirm_dialog,
    show_aero7_prompt_dialog,
)


# ---------------------------------------------------------------------------
# Constants: Paths, Classic Win7 Aero Themes, Slideshow & Font Presets
# ---------------------------------------------------------------------------

IMAGE_EXTS: frozenset[str] = frozenset({".png", ".jpg", ".jpeg", ".webp", ".bmp", ".svg"})

GLASS_SWATCHES: list[tuple[str, str]] = [
    ("sky", "#246BB2"),
    ("frost", "#5B9BD5"),
    ("twilight", "#1E3A5F"),
    ("emerald", "#1D7A5E"),
    ("ruby", "#9B2335"),
    ("amber", "#B86B1A"),
    ("violet", "#5E3A8C"),
    ("graphite", "#2C3A47"),
]

# 6 Classic Windows 7 Aero Themes
BUILTIN_AERO_THEMES: list[dict[str, Any]] = [
    {
        "id": "aero_sky",
        "name_key": "pers.theme.aero_sky",
        "glass_tint_color": "#246BB2",
        "glass_opacity": 0.34,
        "blur_radius": 26,
        "window_glass_opacity": 0.26,
        "window_blur_radius": 22,
        "streak_intensity": 0.30,
        "wallpaper_primary": True,
        "palette": ("#0A3C7E", "#1977CC", "#67D2FF", "#A8EEFF"),
    },
    {
        "id": "aurora_frost",
        "name_key": "pers.theme.aurora_frost",
        "glass_tint_color": "#5B9BD5",
        "glass_opacity": 0.26,
        "blur_radius": 32,
        "window_glass_opacity": 0.20,
        "window_blur_radius": 28,
        "streak_intensity": 0.38,
        "wallpaper_primary": False,
        "palette": ("#154B74", "#3E9FD6", "#9CE8FF", "#E4FAFF"),
    },
    {
        "id": "twilight_violet",
        "name_key": "pers.theme.twilight_violet",
        "glass_tint_color": "#5E3A8C",
        "glass_opacity": 0.40,
        "blur_radius": 28,
        "window_glass_opacity": 0.30,
        "window_blur_radius": 24,
        "streak_intensity": 0.32,
        "wallpaper_primary": False,
        "palette": ("#1D1142", "#51308A", "#9D70E8", "#D7BAFF"),
    },
    {
        "id": "emerald_leaf",
        "name_key": "pers.theme.emerald_leaf",
        "glass_tint_color": "#1D7A5E",
        "glass_opacity": 0.36,
        "blur_radius": 26,
        "window_glass_opacity": 0.28,
        "window_blur_radius": 22,
        "streak_intensity": 0.30,
        "wallpaper_primary": False,
        "palette": ("#0A3F32", "#177E62", "#4FD8A4", "#B2F7D6"),
    },
    {
        "id": "crimson_ruby",
        "name_key": "pers.theme.crimson_ruby",
        "glass_tint_color": "#9B2335",
        "glass_opacity": 0.38,
        "blur_radius": 24,
        "window_glass_opacity": 0.30,
        "window_blur_radius": 20,
        "streak_intensity": 0.28,
        "wallpaper_primary": False,
        "palette": ("#450C1C", "#9A223B", "#E86580", "#FFC2CE"),
    },
    {
        "id": "graphite_night",
        "name_key": "pers.theme.graphite_night",
        "glass_tint_color": "#2C3A47",
        "glass_opacity": 0.52,
        "blur_radius": 34,
        "window_glass_opacity": 0.42,
        "window_blur_radius": 30,
        "streak_intensity": 0.24,
        "wallpaper_primary": False,
        "palette": ("#0E151E", "#253445", "#567594", "#9BC0E0"),
    },
]

SLIDESHOW_INTERVALS: list[tuple[int, str]] = [
    (1, "pers.int.1m"),
    (5, "pers.int.5m"),
    (10, "pers.int.10m"),
    (15, "pers.int.15m"),
    (30, "pers.int.30m"),
    (60, "pers.int.60m"),
    (180, "pers.int.180m"),
    (360, "pers.int.360m"),
    (1440, "pers.int.1440m"),
]

PICTURE_POSITIONS: list[tuple[str, str]] = [
    ("zoom", "pers.pos.zoom"),
    ("scaled", "pers.pos.scaled"),
    ("stretched", "pers.pos.stretched"),
    ("wallpaper", "pers.pos.wallpaper"),
    ("centered", "pers.pos.centered"),
]

PINNED_FONT_FAMILIES: tuple[str, ...] = (
    "Segoe UI",
    "Selawik",
    "Consolas",
    "Noto Sans",
)

FONT_ANTIALIAS_OPTIONS: list[tuple[str, str]] = [
    ("rgba", "fnt.aa.rgba"),
    ("grayscale", "fnt.aa.grayscale"),
    ("none", "fnt.aa.none"),
]

FONT_HINTING_OPTIONS: list[tuple[str, str]] = [
    ("none", "fnt.hint.none"),
    ("slight", "fnt.hint.slight"),
    ("medium", "fnt.hint.medium"),
    ("full", "fnt.hint.full"),
]

PREVIEW_PT_SIZES: tuple[int, ...] = (10, 12, 16, 22, 30)

SYSTEMD_SERVICE_NAME = "aero7-wallpaper-slideshow.service"
SYSTEMD_TIMER_NAME = "aero7-wallpaper-slideshow.timer"


# ---------------------------------------------------------------------------
# 5-Language Localization Dictionary (Validated by preflight.py --strict-i18n)
# ---------------------------------------------------------------------------

PERS_STRINGS: dict[str, dict[str, str]] = {
    "en": {
        # User Accounts Avatar Switcher (M3.2)
        "usr.av.sec": "Change your account picture",
        "usr.av.hint": "Select a portrait from the Aero7 Glass and Windows 7 avatar library, or browse for a custom image. Saved as 128×128 PNG (~/.face) for Start Menu and GDM.",
        "usr.av.filter_all": "All ({n})",
        "usr.av.filter_win7": "Classic Win7 ({n})",
        "usr.av.filter_aero7": "Aero7 Glass ({n})",
        "usr.av.selected": "Selected: {name}",
        "usr.av.none_selected": "Click a portrait tile below or import a custom image.",
        "usr.av.btn_browse": "Browse custom image...",
        "usr.av.btn_apply": "Apply Picture",
        "usr.av.dlg_title": "Select Account Picture",
        "usr.av.filter_images": "Images (PNG, JPEG, WebP, BMP, SVG)",
        "usr.av.empty": "No library avatars found in ~/.local/share/aero7-avatars/. You can still import a custom picture.",
        "usr.av.applied": "Account picture saved to ~/.face (128×128 PNG) and linked to Start Menu.",
        "usr.av.applied_gdm": "Account picture saved to ~/.face and synced with GDM login screen (AccountsService).",
        "usr.av.apply_failed": "Unable to save account picture: {err}",
        "usr.av.custom_badge": "Custom image",
        "usr.av.source_face": "Current ~/.face",
        # Personalization: Themes & Slideshow (M3.4)
        "pers.sec_themes": "Aero7 Themes",
        "pers.themes_hint": "Click a classic Aero7 theme to apply matching glass tint, transparency, frosted blur, and desktop wallpaper together.",
        "pers.btn_save_theme": "Save Current Theme...",
        "pers.save_title": "Save Custom Theme",
        "pers.save_prompt": "Enter a name for this custom Aero7 theme:",
        "pers.save_default": "My Aero Theme",
        "pers.sec_custom_themes": "My Saved Themes",
        "pers.custom_empty": "No custom themes saved yet. Tune your glass color, blur, or wallpaper and click \"Save Current Theme...\".",
        "pers.theme_applied": "Applied theme \"{name}\".",
        "pers.theme_saved": "Saved custom theme \"{name}\".",
        "pers.theme_save_failed": "Unable to save theme: {err}",
        "pers.theme_deleted": "Deleted custom theme \"{name}\".",
        "pers.theme_delete_title": "Delete Custom Theme",
        "pers.theme_delete_msg": "Delete custom theme \"{name}\"? This action cannot be undone.",
        "pers.btn_delete": "Delete",
        "pers.btn_ok": "OK",
        "pers.btn_cancel": "Cancel",
        "pers.theme.aero_sky": "Aero Sky",
        "pers.theme.aurora_frost": "Aurora Frost",
        "pers.theme.twilight_violet": "Twilight Violet",
        "pers.theme.emerald_leaf": "Emerald Leaf",
        "pers.theme.crimson_ruby": "Crimson Ruby",
        "pers.theme.graphite_night": "Graphite Night",
        "pers.sec_slideshow": "Desktop Background & Slideshow",
        "pers.slide_enable": "Enable desktop wallpaper slideshow",
        "pers.slide_interval": "Change picture every:",
        "pers.slide_shuffle": "Shuffle order (random next wallpaper)",
        "pers.slide_position": "Picture position:",
        "pers.slide_folders": "Wallpaper folders:",
        "pers.slide_add_folder": "Add Folder...",
        "pers.slide_folder_dlg": "Select Wallpaper Folder",
        "pers.slide_next_now": "Next Wallpaper Now",
        "pers.slide_count": "{n} wallpaper(s) found",
        "pers.slide_no_wallpapers": "No wallpapers found in the configured folders.",
        "pers.slide_status_systemd": "systemd user timer active",
        "pers.slide_status_saved": "Saved to slideshow.json",
        "pers.slide_status_off": "Slideshow off",
        "pers.slide_updated": "Wallpaper slideshow settings updated.",
        "pers.slide_switched": "Desktop wallpaper switched to \"{name}\".",
        "pers.slide_wp_set": "Desktop wallpaper set to \"{name}\".",
        "pers.slide_remove_folder": "Remove folder",
        "pers.int.1m": "1 minute",
        "pers.int.5m": "5 minutes",
        "pers.int.10m": "10 minutes",
        "pers.int.15m": "15 minutes",
        "pers.int.30m": "30 minutes",
        "pers.int.60m": "1 hour",
        "pers.int.180m": "3 hours",
        "pers.int.360m": "6 hours",
        "pers.int.1440m": "1 day",
        "pers.pos.zoom": "Fill",
        "pers.pos.scaled": "Fit",
        "pers.pos.stretched": "Stretch",
        "pers.pos.wallpaper": "Tile",
        "pers.pos.centered": "Center",
        "pers.sidebar_fonts": "Fonts",
        # Fonts Management Sub-Page (M3.4)
        "fnt.title": "Fonts",
        "fnt.subtitle": "Browse installed system font families, preview multiple sizes live, and configure GNOME interface fonts and ClearType rendering.",
        "fnt.sec_settings": "Desktop Font & Rendering Settings",
        "fnt.ui_font": "Interface font:",
        "fnt.mono_font": "Monospace font:",
        "fnt.size_pt": "pt",
        "fnt.antialias": "Antialiasing (ClearType):",
        "fnt.hinting": "Font hinting:",
        "fnt.aa.rgba": "Subpixel LCD (RGBA / ClearType)",
        "fnt.aa.grayscale": "Grayscale (Standard)",
        "fnt.aa.none": "None (Aliased)",
        "fnt.hint.none": "None",
        "fnt.hint.slight": "Slight (Recommended)",
        "fnt.hint.medium": "Medium",
        "fnt.hint.full": "Full",
        "fnt.btn_recommended": "Restore Aero7 Recommended Fonts",
        "fnt.sec_browser": "Installed System Font Families",
        "fnt.filter_placeholder": "Filter font families (Segoe, Selawik, Consolas, Noto)...",
        "fnt.tab_all": "All",
        "fnt.tab_pinned": "Recommended",
        "fnt.tab_mono": "Monospace",
        "fnt.loading": "Scanning system fonts via fc-list...",
        "fnt.count": "Showing {shown} of {total} font families",
        "fnt.empty": "No font families match \"{q}\".",
        "fnt.badge_pinned": "Pinned",
        "fnt.badge_mono": "Mono",
        "fnt.styles_count": "{n} style(s)",
        "fnt.sec_preview": "Live Multi-Size Preview",
        "fnt.sample_label": "Sample text:",
        "fnt.sample_default": "The quick brown fox jumps over the lazy dog. 0123456789 · Aero7 Glass",
        "fnt.btn_set_ui": "Set as Interface Font",
        "fnt.btn_set_mono": "Set as Monospace Font",
        "fnt.applied_ui": "Interface font changed to \"{font}\".",
        "fnt.applied_mono": "Monospace font changed to \"{font}\".",
        "fnt.applied_preset": "Applied Aero7 recommended fonts ({ui} / {mono}).",
        "fnt.iface_missing": "org.gnome.desktop.interface GSettings schema was not found. Showing read-only view.",
        "fnt.btn_refresh": "Rescan Fonts",
        "fnt.file_label": "Font file:",
    },
    "zh-CN": {
        # User Accounts Avatar Switcher (M3.2)
        "usr.av.sec": "更改账户头像",
        "usr.av.hint": "从 Aero7 Glass 与 Windows 7 头像库中挑选，或导入自定义图片。应用后自动裁剪为 128×128 PNG 保存至 ~/.face，联动开始菜单与 GDM 登录头像。",
        "usr.av.filter_all": "全部 ({n})",
        "usr.av.filter_win7": "经典 Win7 ({n})",
        "usr.av.filter_aero7": "Aero7 琉璃 ({n})",
        "usr.av.selected": "已选择：{name}",
        "usr.av.none_selected": "点击下方玻璃相框挑选头像，或浏览导入自定义图片。",
        "usr.av.btn_browse": "浏览自定义图片...",
        "usr.av.btn_apply": "应用头像",
        "usr.av.dlg_title": "选择账户头像图片",
        "usr.av.filter_images": "图片文件 (PNG, JPEG, WebP, BMP, SVG)",
        "usr.av.empty": "未在 ~/.local/share/aero7-avatars/ 中找到头像库，仍可通过下方按钮导入自定义图片。",
        "usr.av.applied": "账户头像已保存至 ~/.face（128×128 PNG），并自动联动开始菜单。",
        "usr.av.applied_gdm": "账户头像已保存至 ~/.face，并已同步至 GDM 登录界面（AccountsService）。",
        "usr.av.apply_failed": "保存账户头像失败：{err}",
        "usr.av.custom_badge": "自定义图片",
        "usr.av.source_face": "当前 ~/.face",
        # Personalization: Themes & Slideshow (M3.4)
        "pers.sec_themes": "Aero7 经典主题",
        "pers.themes_hint": "点击任意主题卡片，一键联动应用匹配的毛玻璃配色、透明度、模糊半径与桌面壁纸。",
        "pers.btn_save_theme": "保存当前主题...",
        "pers.save_title": "保存自定义主题",
        "pers.save_prompt": "请输入自定义 Aero7 主题名称：",
        "pers.save_default": "我的 Aero 主题",
        "pers.sec_custom_themes": "我的自定义主题",
        "pers.custom_empty": "尚未保存自定义主题。调整毛玻璃配色、模糊度或壁纸后点击“保存当前主题...”。",
        "pers.theme_applied": "已应用主题“{name}”。",
        "pers.theme_saved": "已保存自定义主题“{name}”。",
        "pers.theme_save_failed": "无法保存主题：{err}",
        "pers.theme_deleted": "已删除自定义主题“{name}”。",
        "pers.theme_delete_title": "删除自定义主题",
        "pers.theme_delete_msg": "确定要删除已保存的主题“{name}”吗？此操作无法撤销。",
        "pers.btn_delete": "删除",
        "pers.btn_ok": "确定",
        "pers.btn_cancel": "取消",
        "pers.theme.aero_sky": "Aero 天空蓝",
        "pers.theme.aurora_frost": "极光冰霜",
        "pers.theme.twilight_violet": "暮光紫",
        "pers.theme.emerald_leaf": "翠叶绿",
        "pers.theme.crimson_ruby": "绯红宝石",
        "pers.theme.graphite_night": "石墨暗夜",
        "pers.sec_slideshow": "桌面背景与壁纸幻灯片",
        "pers.slide_enable": "启用桌面壁纸定时幻灯片轮换",
        "pers.slide_interval": "图片切换间隔：",
        "pers.slide_shuffle": "无序播放（随机切换下一张壁纸）",
        "pers.slide_position": "图片位置：",
        "pers.slide_folders": "壁纸文件夹：",
        "pers.slide_add_folder": "添加文件夹...",
        "pers.slide_folder_dlg": "选择壁纸文件夹",
        "pers.slide_next_now": "立即切换下一张",
        "pers.slide_count": "共发现 {n} 张壁纸",
        "pers.slide_no_wallpapers": "所选文件夹中未找到可用壁纸图片。",
        "pers.slide_status_systemd": "systemd 用户定时器运行中",
        "pers.slide_status_saved": "已写入 slideshow.json",
        "pers.slide_status_off": "幻灯片已关闭",
        "pers.slide_updated": "壁纸幻灯片设置已更新。",
        "pers.slide_switched": "已切换桌面壁纸至“{name}”。",
        "pers.slide_wp_set": "已将桌面壁纸设为“{name}”。",
        "pers.slide_remove_folder": "移除文件夹",
        "pers.int.1m": "1 分钟",
        "pers.int.5m": "5 分钟",
        "pers.int.10m": "10 分钟",
        "pers.int.15m": "15 分钟",
        "pers.int.30m": "30 分钟",
        "pers.int.60m": "1 小时",
        "pers.int.180m": "3 小时",
        "pers.int.360m": "6 小时",
        "pers.int.1440m": "1 天",
        "pers.pos.zoom": "填充",
        "pers.pos.scaled": "适应",
        "pers.pos.stretched": "拉伸",
        "pers.pos.wallpaper": "平铺",
        "pers.pos.centered": "居中",
        "pers.sidebar_fonts": "字体",
        # Fonts Management Sub-Page (M3.4)
        "fnt.title": "字体管理",
        "fnt.subtitle": "浏览系统已安装字体族，实时多字号渲染预览，并配置桌面界面字体、等宽字体及 ClearType 抗锯齿与微调。",
        "fnt.sec_settings": "桌面字体与渲染设置",
        "fnt.ui_font": "界面字体：",
        "fnt.mono_font": "等宽字体：",
        "fnt.size_pt": "pt",
        "fnt.antialias": "抗锯齿 (ClearType)：",
        "fnt.hinting": "字体微调 (Hinting)：",
        "fnt.aa.rgba": "次像素平滑 (RGBA / ClearType)",
        "fnt.aa.grayscale": "灰度抗锯齿 (标准)",
        "fnt.aa.none": "无 (锐利像素)",
        "fnt.hint.none": "无",
        "fnt.hint.slight": "轻微 (推荐)",
        "fnt.hint.medium": "中等",
        "fnt.hint.full": "完全",
        "fnt.btn_recommended": "恢复 Aero7 推荐字体",
        "fnt.sec_browser": "已安装系统字体族",
        "fnt.filter_placeholder": "按关键词筛选字体族（如 Segoe、Selawik、Consolas、Noto）...",
        "fnt.tab_all": "全部",
        "fnt.tab_pinned": "置顶推荐",
        "fnt.tab_mono": "等宽字体",
        "fnt.loading": "正在通过 fc-list 异步扫描系统字体...",
        "fnt.count": "显示 {shown} / {total} 个字体族",
        "fnt.empty": "没有匹配“{q}”的字体族。",
        "fnt.badge_pinned": "置顶推荐",
        "fnt.badge_mono": "等宽",
        "fnt.styles_count": "{n} 种字重/样式",
        "fnt.sec_preview": "多字号实时渲染预览",
        "fnt.sample_label": "预览文本：",
        "fnt.sample_default": "敏捷的棕色狐狸跳过了懒狗 · The quick brown fox 0123456789 · Aero7 毛玻璃",
        "fnt.btn_set_ui": "设为界面字体",
        "fnt.btn_set_mono": "设为等宽字体",
        "fnt.applied_ui": "界面字体已切换为“{font}”。",
        "fnt.applied_mono": "等宽字体已切换为“{font}”。",
        "fnt.applied_preset": "已恢复 Aero7 推荐字体方案（{ui} / {mono}）。",
        "fnt.iface_missing": "未找到 org.gnome.desktop.interface GSettings 架构，当前为只读视图。",
        "fnt.btn_refresh": "重新扫描字体",
        "fnt.file_label": "字体文件：",
    },
    "zh-TW": {
        # User Accounts Avatar Switcher (M3.2)
        "usr.av.sec": "變更帳戶圖片",
        "usr.av.hint": "從 Aero7 Glass 與 Windows 7 頭像庫挑選，或匯入自訂圖片。套用後裁切縮放為 128×128 PNG 儲存至 ~/.face，連動開始功能表與 GDM 登入頭像。",
        "usr.av.filter_all": "全部 ({n})",
        "usr.av.filter_win7": "經典 Win7 ({n})",
        "usr.av.filter_aero7": "Aero7 琉璃 ({n})",
        "usr.av.selected": "已選取：{name}",
        "usr.av.none_selected": "點選下方玻璃相框挑選頭像，或瀏覽匯入自訂圖片。",
        "usr.av.btn_browse": "瀏覽自訂圖片...",
        "usr.av.btn_apply": "套用圖片",
        "usr.av.dlg_title": "選擇帳戶圖片",
        "usr.av.filter_images": "圖片檔案 (PNG, JPEG, WebP, BMP, SVG)",
        "usr.av.empty": "在 ~/.local/share/aero7-avatars/ 中找不到頭像庫，您仍可匯入自訂圖片。",
        "usr.av.applied": "帳戶圖片已儲存至 ~/.face（128×128 PNG）並連動開始功能表。",
        "usr.av.applied_gdm": "帳戶圖片已儲存至 ~/.face 並同步至 GDM 登入畫面（AccountsService）。",
        "usr.av.apply_failed": "無法儲存帳戶圖片：{err}",
        "usr.av.custom_badge": "自訂圖片",
        "usr.av.source_face": "目前 ~/.face",
        # Personalization: Themes & Slideshow (M3.4)
        "pers.sec_themes": "Aero7 經典佈景主題",
        "pers.themes_hint": "點選任意主題卡片，一鍵連動套用匹配的毛玻璃色彩、透明度、模糊半徑與桌面背景。",
        "pers.btn_save_theme": "儲存目前主題...",
        "pers.save_title": "儲存自訂佈景主題",
        "pers.save_prompt": "請輸入自訂 Aero7 佈景主題名稱：",
        "pers.save_default": "我的 Aero 主題",
        "pers.sec_custom_themes": "我的自訂佈景主題",
        "pers.custom_empty": "尚未儲存任何自訂主題。調整玻璃色彩、模糊度或桌布後點選「儲存目前主題...」。",
        "pers.theme_applied": "已套用佈景主題「{name}」。",
        "pers.theme_saved": "已儲存自訂佈景主題「{name}」。",
        "pers.theme_save_failed": "無法儲存佈景主題：{err}",
        "pers.theme_deleted": "已刪除自訂佈景主題「{name}」。",
        "pers.theme_delete_title": "刪除自訂佈景主題",
        "pers.theme_delete_msg": "確定要刪除已儲存的主題「{name}」嗎？此動作無法復原。",
        "pers.btn_delete": "刪除",
        "pers.btn_ok": "確定",
        "pers.btn_cancel": "取消",
        "pers.theme.aero_sky": "Aero 天空藍",
        "pers.theme.aurora_frost": "極光冰霜",
        "pers.theme.twilight_violet": "暮光紫",
        "pers.theme.emerald_leaf": "翠葉綠",
        "pers.theme.crimson_ruby": "緋紅寶石",
        "pers.theme.graphite_night": "石墨暗夜",
        "pers.sec_slideshow": "桌面背景與桌布投影片放映",
        "pers.slide_enable": "啟用桌面背景投影片自動輪播",
        "pers.slide_interval": "圖片變更間隔：",
        "pers.slide_shuffle": "隨機播放順序",
        "pers.slide_position": "圖片位置：",
        "pers.slide_folders": "桌布資料夾：",
        "pers.slide_add_folder": "新增資料夾...",
        "pers.slide_folder_dlg": "選擇桌布資料夾",
        "pers.slide_next_now": "立即切換下一張",
        "pers.slide_count": "共找到 {n} 張桌布",
        "pers.slide_no_wallpapers": "所選資料夾中找不到桌布圖片。",
        "pers.slide_status_systemd": "systemd 使用者計時器運作中",
        "pers.slide_status_saved": "已寫入 slideshow.json",
        "pers.slide_status_off": "投影片已關閉",
        "pers.slide_updated": "桌布投影片設定已更新。",
        "pers.slide_switched": "已將桌面背景切換為「{name}」。",
        "pers.slide_wp_set": "已將桌面背景設為「{name}」。",
        "pers.slide_remove_folder": "移除資料夾",
        "pers.int.1m": "1 分鐘",
        "pers.int.5m": "5 分鐘",
        "pers.int.10m": "10 分鐘",
        "pers.int.15m": "15 分鐘",
        "pers.int.30m": "30 分鐘",
        "pers.int.60m": "1 小時",
        "pers.int.180m": "3 小時",
        "pers.int.360m": "6 小時",
        "pers.int.1440m": "1 天",
        "pers.pos.zoom": "填滿",
        "pers.pos.scaled": "符合",
        "pers.pos.stretched": "延展",
        "pers.pos.wallpaper": "並排",
        "pers.pos.centered": "置中",
        "pers.sidebar_fonts": "字型",
        # Fonts Management Sub-Page (M3.4)
        "fnt.title": "字型管理",
        "fnt.subtitle": "瀏覽系統已安裝字型家族，即時多字級渲染預覽，並調整桌面介面字型、等寬字型與 ClearType 抗鋸齒微調。",
        "fnt.sec_settings": "桌面字型與渲染設定",
        "fnt.ui_font": "介面字型：",
        "fnt.mono_font": "等寬字型：",
        "fnt.size_pt": "pt",
        "fnt.antialias": "抗鋸齒 (ClearType)：",
        "fnt.hinting": "字型微調 (Hinting)：",
        "fnt.aa.rgba": "次像素平滑 (RGBA / ClearType)",
        "fnt.aa.grayscale": "灰階抗鋸齒 (標準)",
        "fnt.aa.none": "無 (銳利像素)",
        "fnt.hint.none": "無",
        "fnt.hint.slight": "輕微 (建議)",
        "fnt.hint.medium": "中等",
        "fnt.hint.full": "完整",
        "fnt.btn_recommended": "還原 Aero7 建議字型",
        "fnt.sec_browser": "已安裝系統字型家族",
        "fnt.filter_placeholder": "篩選字型家族（Segoe、Selawik、Consolas、Noto）...",
        "fnt.tab_all": "全部",
        "fnt.tab_pinned": "置頂推薦",
        "fnt.tab_mono": "等寬字型",
        "fnt.loading": "正在透過 fc-list 非同步掃描系統字型...",
        "fnt.count": "顯示 {shown} / {total} 個字型家族",
        "fnt.empty": "找不到符合「{q}」的字型家族。",
        "fnt.badge_pinned": "置頂推薦",
        "fnt.badge_mono": "等寬",
        "fnt.styles_count": "{n} 種樣式",
        "fnt.sec_preview": "多字級即時預覽",
        "fnt.sample_label": "預覽文字：",
        "fnt.sample_default": "敏捷的棕色狐狸跳過了懶狗 · The quick brown fox 0123456789 · Aero7 毛玻璃",
        "fnt.btn_set_ui": "設為介面字型",
        "fnt.btn_set_mono": "設為等寬字型",
        "fnt.applied_ui": "介面字型已變更為「{font}」。",
        "fnt.applied_mono": "等寬字型已變更為「{font}」。",
        "fnt.applied_preset": "已套用 Aero7 建議字型方案（{ui} / {mono}）。",
        "fnt.iface_missing": "找不到 org.gnome.desktop.interface GSettings 架構，目前為唯讀檢視。",
        "fnt.btn_refresh": "重新掃描字型",
        "fnt.file_label": "字型檔案：",
    },
    "ja": {
        # User Accounts Avatar Switcher (M3.2)
        "usr.av.sec": "アカウント画像の変更",
        "usr.av.hint": "Aero7 Glass と Windows 7 のアバターライブラリから選択するか、カスタム画像を取り込みます。128×128 PNG (~/.face) として保存し、スタートメニューと GDM に連携します。",
        "usr.av.filter_all": "すべて ({n})",
        "usr.av.filter_win7": "クラシック Win7 ({n})",
        "usr.av.filter_aero7": "Aero7 グラス ({n})",
        "usr.av.selected": "選択中: {name}",
        "usr.av.none_selected": "下のガラスフレームから選択するか、カスタム画像を参照してください。",
        "usr.av.btn_browse": "カスタム画像を参照...",
        "usr.av.btn_apply": "画像を適用",
        "usr.av.dlg_title": "アカウント画像を選択",
        "usr.av.filter_images": "画像 (PNG, JPEG, WebP, BMP, SVG)",
        "usr.av.empty": "~/.local/share/aero7-avatars/ にアバターが見つかりません。カスタム画像を取り込むことができます。",
        "usr.av.applied": "アカウント画像を ~/.face (128×128 PNG) に保存し、スタートメニューへ連携しました。",
        "usr.av.applied_gdm": "アカウント画像を ~/.face に保存し、GDM ログイン画面 (AccountsService) へ同期しました。",
        "usr.av.apply_failed": "アカウント画像の保存に失敗しました: {err}",
        "usr.av.custom_badge": "カスタム画像",
        "usr.av.source_face": "現在の ~/.face",
        # Personalization: Themes & Slideshow (M3.4)
        "pers.sec_themes": "Aero7 クラシックテーマ",
        "pers.themes_hint": "テーマカードをクリックすると、ガラスの色、透明度、ぼかし半径、デスクトップ壁紙を一括適用します。",
        "pers.btn_save_theme": "現在のテーマを保存...",
        "pers.save_title": "カスタムテーマの保存",
        "pers.save_prompt": "カスタム Aero7 テーマの名前を入力してください:",
        "pers.save_default": "マイ Aero テーマ",
        "pers.sec_custom_themes": "保存済みカスタムテーマ",
        "pers.custom_empty": "保存されたカスタムテーマはありません。ガラス色や壁紙を調整して「現在のテーマを保存...」をクリックしてください。",
        "pers.theme_applied": "テーマ「{name}」を適用しました。",
        "pers.theme_saved": "カスタムテーマ「{name}」を保存しました。",
        "pers.theme_save_failed": "テーマを保存できませんでした: {err}",
        "pers.theme_deleted": "カスタムテーマ「{name}」を削除しました。",
        "pers.theme_delete_title": "カスタムテーマの削除",
        "pers.theme_delete_msg": "保存済みテーマ「{name}」を削除しますか？この操作は元に戻せません。",
        "pers.btn_delete": "削除",
        "pers.btn_ok": "OK",
        "pers.btn_cancel": "キャンセル",
        "pers.theme.aero_sky": "Aero スカイブルー",
        "pers.theme.aurora_frost": "オーロラフロスト",
        "pers.theme.twilight_violet": "トワイライトバイオレット",
        "pers.theme.emerald_leaf": "エメラルドリーフ",
        "pers.theme.crimson_ruby": "クリムゾンルビー",
        "pers.theme.graphite_night": "グラファイトナイト",
        "pers.sec_slideshow": "デスクトップの背景とスライドショー",
        "pers.slide_enable": "デスクトップ壁紙のスライドショーを有効にする",
        "pers.slide_interval": "画像の変更間隔:",
        "pers.slide_shuffle": "シャッフル再生（ランダム順）",
        "pers.slide_position": "画像の配置:",
        "pers.slide_folders": "壁紙フォルダー:",
        "pers.slide_add_folder": "フォルダーを追加...",
        "pers.slide_folder_dlg": "壁紙フォルダーを選択",
        "pers.slide_next_now": "今すぐ次の壁紙へ",
        "pers.slide_count": "{n} 枚の壁紙を検出",
        "pers.slide_no_wallpapers": "選択されたフォルダーに壁紙が見つかりません。",
        "pers.slide_status_systemd": "systemd ユーザータイマー稼働中",
        "pers.slide_status_saved": "slideshow.json に保存済み",
        "pers.slide_status_off": "スライドショー無効",
        "pers.slide_updated": "壁紙スライドショー設定を更新しました。",
        "pers.slide_switched": "デスクトップ壁紙を「{name}」に変更しました。",
        "pers.slide_wp_set": "デスクトップ壁紙を「{name}」に設定しました。",
        "pers.slide_remove_folder": "フォルダーを削除",
        "pers.int.1m": "1 分",
        "pers.int.5m": "5 分",
        "pers.int.10m": "10 分",
        "pers.int.15m": "15 分",
        "pers.int.30m": "30 分",
        "pers.int.60m": "1 時間",
        "pers.int.180m": "3 時間",
        "pers.int.360m": "6 時間",
        "pers.int.1440m": "1 日",
        "pers.pos.zoom": "ページ幅に合わせる",
        "pers.pos.scaled": "画面に合わせる",
        "pers.pos.stretched": "拡大して表示",
        "pers.pos.wallpaper": "並べて表示",
        "pers.pos.centered": "中央に表示",
        "pers.sidebar_fonts": "フォント",
        # Fonts Management Sub-Page (M3.4)
        "fnt.title": "フォント管理",
        "fnt.subtitle": "システムにインストールされたフォントファミリーの一覧表示、複数サイズのリアルタイムプレビュー、UI/等幅フォントおよびアンチエイリアス・ヒンティング設定を行います。",
        "fnt.sec_settings": "デスクトップフォントと描画設定",
        "fnt.ui_font": "インターフェースフォント:",
        "fnt.mono_font": "等幅フォント:",
        "fnt.size_pt": "pt",
        "fnt.antialias": "アンチエイリアス (ClearType):",
        "fnt.hinting": "ヒンティング:",
        "fnt.aa.rgba": "サブピクセル LCD (RGBA / ClearType)",
        "fnt.aa.grayscale": "グレースケール (標準)",
        "fnt.aa.none": "なし (エイリアス)",
        "fnt.hint.none": "なし",
        "fnt.hint.slight": "微弱 (推奨)",
        "fnt.hint.medium": "中",
        "fnt.hint.full": "完全",
        "fnt.btn_recommended": "Aero7 推奨フォントに戻す",
        "fnt.sec_browser": "インストール済みシステムフォント",
        "fnt.filter_placeholder": "フォント名を検索（Segoe, Selawik, Consolas, Noto）...",
        "fnt.tab_all": "すべて",
        "fnt.tab_pinned": "推奨フォント",
        "fnt.tab_mono": "等幅",
        "fnt.loading": "fc-list でシステムフォントを非同期スキャン中...",
        "fnt.count": "{shown} / {total} フォントファミリーを表示",
        "fnt.empty": "「{q}」に一致するフォントがありません。",
        "fnt.badge_pinned": "推奨",
        "fnt.badge_mono": "等幅",
        "fnt.styles_count": "{n} スタイル",
        "fnt.sec_preview": "複数サイズ リアルタイムプレビュー",
        "fnt.sample_label": "サンプル文字列:",
        "fnt.sample_default": "いろはにほへと · The quick brown fox 0123456789 · Aero7 グラス",
        "fnt.btn_set_ui": "UI フォントに設定",
        "fnt.btn_set_mono": "等幅フォントに設定",
        "fnt.applied_ui": "インターフェースフォントを「{font}」に変更しました。",
        "fnt.applied_mono": "等幅フォントを「{font}」に変更しました。",
        "fnt.applied_preset": "Aero7 推奨フォント（{ui} / {mono}）を適用しました。",
        "fnt.iface_missing": "org.gnome.desktop.interface GSettings スキーマが見つかりません（読み取り専用）。",
        "fnt.btn_refresh": "フォントを再スキャン",
        "fnt.file_label": "フォントファイル:",
    },
    "ko": {
        # User Accounts Avatar Switcher (M3.2)
        "usr.av.sec": "계정 사진 변경",
        "usr.av.hint": "Aero7 Glass 및 Windows 7 아바타 라이브러리에서 선택하거나 사용자 이미지를 가져옵니다. 128×128 PNG(~/.face)로 저장되어 시작 메뉴 및 GDM과 연동됩니다.",
        "usr.av.filter_all": "전체 ({n})",
        "usr.av.filter_win7": "클래식 Win7 ({n})",
        "usr.av.filter_aero7": "Aero7 글래스 ({n})",
        "usr.av.selected": "선택됨: {name}",
        "usr.av.none_selected": "아래 유리 액자에서 아바타를 선택하거나 사용자 이미지를 불러오세요.",
        "usr.av.btn_browse": "사용자 이미지 찾아보기...",
        "usr.av.btn_apply": "사진 적용",
        "usr.av.dlg_title": "계정 사진 선택",
        "usr.av.filter_images": "이미지 파일 (PNG, JPEG, WebP, BMP, SVG)",
        "usr.av.empty": "~/.local/share/aero7-avatars/ 에서 아바타를 찾을 수 없습니다. 사용자 이미지를 직접 가져올 수 있습니다.",
        "usr.av.applied": "계정 사진을 ~/.face (128×128 PNG)로 저장하고 시작 메뉴와 연동했습니다.",
        "usr.av.applied_gdm": "계정 사진을 ~/.face 에 저장하고 GDM 로그인 화면(AccountsService)과 동기화했습니다.",
        "usr.av.apply_failed": "계정 사진 저장 실패: {err}",
        "usr.av.custom_badge": "사용자 이미지",
        "usr.av.source_face": "현재 ~/.face",
        # Personalization: Themes & Slideshow (M3.4)
        "pers.sec_themes": "Aero7 클래식 테마",
        "pers.themes_hint": "테마 카드를 클릭하면 유리 색상, 투명도, 흐림 반경 및 바탕 화면 배경을 한 번에 적용합니다.",
        "pers.btn_save_theme": "현재 테마 저장...",
        "pers.save_title": "사용자 지정 테마 저장",
        "pers.save_prompt": "저장할 Aero7 테마 이름을 입력하세요:",
        "pers.save_default": "내 Aero 테마",
        "pers.sec_custom_themes": "내 저장된 테마",
        "pers.custom_empty": "저장된 사용자 지정 테마가 없습니다. 유리 색상, 흐림 또는 배경을 조정한 뒤 '현재 테마 저장...'을 클릭하세요.",
        "pers.theme_applied": "테마 '{name}'을(를) 적용했습니다.",
        "pers.theme_saved": "사용자 지정 테마 '{name}'을(를) 저장했습니다.",
        "pers.theme_save_failed": "테마 저장 실패: {err}",
        "pers.theme_deleted": "사용자 지정 테마 '{name}'을(를) 삭제했습니다.",
        "pers.theme_delete_title": "사용자 지정 테마 삭제",
        "pers.theme_delete_msg": "저장된 테마 '{name}'을(를) 삭제하시겠습니까? 이 작업은 되돌릴 수 없습니다.",
        "pers.btn_delete": "삭제",
        "pers.btn_ok": "확인",
        "pers.btn_cancel": "취소",
        "pers.theme.aero_sky": "Aero 스카이 블루",
        "pers.theme.aurora_frost": "오로라 프로스트",
        "pers.theme.twilight_violet": "트와일라잇 바이올렛",
        "pers.theme.emerald_leaf": "에메랄드 리프",
        "pers.theme.crimson_ruby": "크림슨 루비",
        "pers.theme.graphite_night": "그래파이트 나이트",
        "pers.sec_slideshow": "바탕 화면 배경 및 슬라이드 쇼",
        "pers.slide_enable": "바탕 화면 배경 슬라이드 쇼 사용",
        "pers.slide_interval": "사진 변경 간격:",
        "pers.slide_shuffle": "순서 섞기 (무작위 다음 배경)",
        "pers.slide_position": "사진 위치:",
        "pers.slide_folders": "배경 화면 폴더:",
        "pers.slide_add_folder": "폴더 추가...",
        "pers.slide_folder_dlg": "배경 화면 폴더 선택",
        "pers.slide_next_now": "지금 다음 배경으로",
        "pers.slide_count": "배경 화면 {n}개 발견됨",
        "pers.slide_no_wallpapers": "선택한 폴더에서 배경 화면을 찾지 못했습니다.",
        "pers.slide_status_systemd": "systemd 사용자 타이머 활성",
        "pers.slide_status_saved": "slideshow.json 저장됨",
        "pers.slide_status_off": "슬라이드 쇼 꺼짐",
        "pers.slide_updated": "배경 화면 슬라이드 쇼 설정이 업데이트되었습니다.",
        "pers.slide_switched": "바탕 화면 배경을 '{name}'(으)로 전환했습니다.",
        "pers.slide_wp_set": "바탕 화면 배경을 '{name}'(으)로 설정했습니다.",
        "pers.slide_remove_folder": "폴더 제거",
        "pers.int.1m": "1분",
        "pers.int.5m": "5분",
        "pers.int.10m": "10분",
        "pers.int.15m": "15분",
        "pers.int.30m": "30분",
        "pers.int.60m": "1시간",
        "pers.int.180m": "3시간",
        "pers.int.360m": "6시간",
        "pers.int.1440m": "1일",
        "pers.pos.zoom": "채우기",
        "pers.pos.scaled": "맞춤",
        "pers.pos.stretched": "늘이기",
        "pers.pos.wallpaper": "바둑판식 배열",
        "pers.pos.centered": "가운데",
        "pers.sidebar_fonts": "글꼴",
        # Fonts Management Sub-Page (M3.4)
        "fnt.title": "글꼴 관리",
        "fnt.subtitle": "설치된 시스템 글꼴 모음을 탐색하고 여러 크기로 실시간 미리 보며, GNOME 인터페이스 글꼴 및 ClearType 렌더링을 설정합니다.",
        "fnt.sec_settings": "데스크톱 글꼴 및 렌더링 설정",
        "fnt.ui_font": "인터페이스 글꼴:",
        "fnt.mono_font": "고정폭 글꼴:",
        "fnt.size_pt": "pt",
        "fnt.antialias": "안티앨리어싱 (ClearType):",
        "fnt.hinting": "글꼴 힌팅:",
        "fnt.aa.rgba": "서브픽셀 LCD (RGBA / ClearType)",
        "fnt.aa.grayscale": "그레이스케일 (표준)",
        "fnt.aa.none": "없음 (선명한 픽셀)",
        "fnt.hint.none": "없음",
        "fnt.hint.slight": "약하게 (권장)",
        "fnt.hint.medium": "보통",
        "fnt.hint.full": "전체",
        "fnt.btn_recommended": "Aero7 권장 글꼴 복원",
        "fnt.sec_browser": "설치된 시스템 글꼴 모음",
        "fnt.filter_placeholder": "글꼴 이름 필터링 (Segoe, Selawik, Consolas, Noto)...",
        "fnt.tab_all": "전체",
        "fnt.tab_pinned": "추천 글꼴",
        "fnt.tab_mono": "고정폭",
        "fnt.loading": "fc-list 로 시스템 글꼴을 비동기 스캔하는 중...",
        "fnt.count": "{total}개 중 {shown}개 글꼴 모음 표시",
        "fnt.empty": "'{q}'와(과) 일치하는 글꼴이 없습니다.",
        "fnt.badge_pinned": "추천",
        "fnt.badge_mono": "고정폭",
        "fnt.styles_count": "스타일 {n}개",
        "fnt.sec_preview": "다중 크기 실시간 미리 보기",
        "fnt.sample_label": "미리 보기 텍스트:",
        "fnt.sample_default": "다람쥐 헌 쳇바퀴에 타고파 · The quick brown fox 0123456789 · Aero7 글래스",
        "fnt.btn_set_ui": "인터페이스 글꼴로 설정",
        "fnt.btn_set_mono": "고정폭 글꼴로 설정",
        "fnt.applied_ui": "인터페이스 글꼴을 '{font}'(으)로 변경했습니다.",
        "fnt.applied_mono": "고정폭 글꼴을 '{font}'(으)로 변경했습니다.",
        "fnt.applied_preset": "Aero7 권장 글꼴({ui} / {mono})을 적용했습니다.",
        "fnt.iface_missing": "org.gnome.desktop.interface GSettings 스키마를 찾을 수 없어 읽기 전용으로 표시합니다.",
        "fnt.btn_refresh": "글꼴 다시 스캔",
        "fnt.file_label": "글꼴 파일:",
    },
}


# ---------------------------------------------------------------------------
# Shared Low-Level Helpers (Safe FS, GSettings, Subprocess, Color, Cleanup)
# ---------------------------------------------------------------------------

def _c_env() -> dict[str, str]:
    env = os.environ.copy()
    env["LC_ALL"] = "C"
    env["LANG"] = "C"
    return env


def _run_cmd(cmd: list[str], timeout: float = 4.0, force_c_locale: bool = True) -> tuple[int, str]:
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            env=_c_env() if force_c_locale else None,
            check=False,
        )
        return proc.returncode, proc.stdout
    except Exception:
        return -1, ""


def _clear_box(box: Gtk.Box) -> None:
    child = box.get_first_child()
    while child is not None:
        nxt = child.get_next_sibling()
        box.remove(child)
        child = nxt


def _clear_flowbox(fb: Gtk.FlowBox) -> None:
    child = fb.get_first_child()
    while child is not None:
        nxt = child.get_next_sibling()
        fb.remove(child)
        child = nxt


def _clear_listbox(lb: Gtk.ListBox) -> None:
    child = lb.get_first_child()
    while child is not None:
        nxt = child.get_next_sibling()
        lb.remove(child)
        child = nxt


def _load_gsettings(schema_id: str) -> Gio.Settings | None:
    try:
        src = Gio.SettingsSchemaSource.get_default()
        if src and src.lookup(schema_id, True):
            return Gio.Settings.new(schema_id)
    except Exception:
        pass
    return None


def _schema_has_key(gs: Gio.Settings | None, key: str) -> bool:
    if gs is None:
        return False
    try:
        schema = gs.get_property("settings-schema")
        if schema is not None:
            return bool(schema.has_key(key))
    except Exception:
        pass
    try:
        return key in gs.list_keys()
    except Exception:
        return False


def _hex_to_rgb(hex_str: str) -> tuple[float, float, float]:
    s = (hex_str or "").strip().lstrip("#")
    if len(s) != 6:
        return (0.14, 0.42, 0.70)
    try:
        return (
            int(s[0:2], 16) / 255.0,
            int(s[2:4], 16) / 255.0,
            int(s[4:6], 16) / 255.0,
        )
    except ValueError:
        return (0.14, 0.42, 0.70)


def _natural_sort_key(text: str) -> list[Any]:
    return [int(tok) if tok.isdigit() else tok.lower() for tok in re.split(r"(\d+)", text)]


def _safe_is_dir(path: Path) -> bool:
    try:
        return path.is_dir()
    except OSError:
        return False


def _safe_is_file(path: Path) -> bool:
    try:
        return path.is_file()
    except OSError:
        return False


def _write_text_lf_atomic(path: Path, text: str, mode: int | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / f".{path.name}.aero7.tmp.{os.getpid()}"
    payload = text.replace("\r\n", "\n").encode("utf-8")
    try:
        tmp.write_bytes(payload)
        if mode is not None:
            try:
                os.chmod(tmp, mode)
            except OSError:
                pass
        os.replace(tmp, path)
    finally:
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass


def _clamp_float(val: Any, lo: float, hi: float, default: float) -> float:
    try:
        f = float(val)
        if math.isnan(f) or math.isinf(f):
            return default
        return max(lo, min(hi, f))
    except (TypeError, ValueError):
        return default


def _clamp_int(val: Any, lo: int, hi: int, default: int) -> int:
    try:
        return max(lo, min(hi, int(round(float(val)))))
    except (TypeError, ValueError):
        return default


def _uri_to_local_path(uri: str) -> Path | None:
    raw = (uri or "").strip().strip("'\"")
    if not raw:
        return None
    if raw.startswith("file://"):
        parsed = urllib.parse.urlparse(raw)
        decoded = urllib.parse.unquote(parsed.path)
        return Path(decoded) if decoded else None
    if raw.startswith("/"):
        return Path(raw)
    return None


def _path_to_file_uri(path: Path) -> str:
    try:
        return path.resolve().as_uri()
    except OSError:
        return "file://" + urllib.parse.quote(str(path))


def _config_root() -> Path:
    return Path.home() / ".config" / "aero7-glass"


def _themes_dir() -> Path:
    return _config_root() / "themes"


def _slideshow_config_path() -> Path:
    return _config_root() / "slideshow.json"


def _slideshow_rotator_path() -> Path:
    return _config_root() / "slideshow_rotator.py"


def _systemd_user_dir() -> Path:
    return Path.home() / ".config" / "systemd" / "user"


def _default_backgrounds_dir() -> Path:
    return Path.home() / ".local" / "share" / "backgrounds"


def _aero7_wallpapers_dir() -> Path:
    return _default_backgrounds_dir() / "aero7-glass"


def cleanup_personalize_timers(win: Any) -> None:
    """Cancel any pending timers owned by pages_personalize on window close."""
    timers: dict[str, int] | None = getattr(win, "_pers_timers", None)
    if not timers:
        return
    for tid in list(timers.values()):
        if tid:
            try:
                GLib.source_remove(tid)
            except Exception:
                pass
    timers.clear()


# ---------------------------------------------------------------------------
# Backend 1: User Avatars Discovery, 128x128 Center-Crop & AccountsService
# ---------------------------------------------------------------------------

def _avatar_search_dirs() -> list[Path]:
    home = Path.home()
    here = Path(__file__).resolve()
    cands = [
        home / ".local" / "share" / "aero7-avatars",
        Path("/usr/share/aero7-avatars"),
        Path("/usr/local/share/aero7-avatars"),
        here.parents[3] / "dist" / "avatars" if len(here.parents) >= 4 else here.parent,
    ]
    out: list[Path] = []
    seen: set[str] = set()
    for d in cands:
        key = str(d)
        if key not in seen:
            seen.add(key)
            out.append(d)
    return out


def format_avatar_label(path: Path) -> str:
    stem = path.stem
    low = stem.lower()
    if low == "user":
        return "Default User"
    if low == "guest":
        return "Guest"
    m = re.fullmatch(r"usertile(\d+)", low)
    if m:
        return f"Win7 Tile #{int(m.group(1))}"
    if low.startswith("aero7-"):
        words = [w.capitalize() for w in stem[6:].replace("_", "-").split("-") if w]
        return " ".join(words) if words else stem
    words = [w.capitalize() for w in re.split(r"[-_\s]+", stem) if w]
    return " ".join(words) if words else stem


def discover_avatars() -> list[dict[str, Any]]:
    """
    Scan ~/.local/share/aero7-avatars/ (and fallbacks) safely.
    Returns list of dicts: {path, name, label, group ('aero7'|'win7')}.
    """
    found: list[dict[str, Any]] = []
    seen_names: set[str] = set()

    for base_dir in _avatar_search_dirs():
        if not _safe_is_dir(base_dir):
            continue
        try:
            entries = list(base_dir.iterdir())
        except OSError:
            continue
        for entry in entries:
            try:
                if not entry.is_file():
                    continue
                if entry.suffix.lower() not in IMAGE_EXTS:
                    continue
                fname = entry.name
                if fname.startswith(".") or fname.lower() in seen_names:
                    continue
                seen_names.add(fname.lower())
                group = "aero7" if fname.lower().startswith("aero7-") else "win7"
                found.append(
                    {
                        "path": entry,
                        "name": fname,
                        "label": format_avatar_label(entry),
                        "group": group,
                    }
                )
            except OSError:
                continue
        if found:
            break

    # Final fallback: single bundled user-avatar.png if library directory is absent
    if not found:
        for fb in (
            Path(__file__).resolve().parent.parent / "common" / "assets" / "user-avatar.png",
            Path.home() / ".local" / "share" / "aero7-apps" / "common" / "assets" / "user-avatar.png",
            Path.home()
            / ".local"
            / "share"
            / "gnome-shell"
            / "extensions"
            / "aero7-glass@aero7-theme"
            / "assets"
            / "user-avatar.png",
        ):
            if _safe_is_file(fb):
                found.append(
                    {
                        "path": fb,
                        "name": fb.name,
                        "label": format_avatar_label(fb),
                        "group": "aero7",
                    }
                )
                break

    # Sort: Aero7 Glass open-source tiles and Classic Win7 tiles in natural numeric order
    def _sort_key(item: dict[str, Any]) -> tuple[int, list[Any]]:
        grp_ord = 0 if item["group"] == "win7" else 1
        name_low = item["name"].lower()
        if name_low == "user.png":
            return (0, [0, "user"])
        if name_low == "guest.png":
            return (0, [1, "guest"])
        return (grp_ord, [2, *_natural_sort_key(item["name"])])

    found.sort(key=_sort_key)
    return found


def _load_square_cropped_pixbuf(src_path: Path, size: int) -> GdkPixbuf.Pixbuf | None:
    """Load an image, respect EXIF orientation, center-crop to square, and scale."""
    try:
        pb = GdkPixbuf.Pixbuf.new_from_file(str(src_path))
    except Exception:
        return None
    if pb is None:
        return None
    try:
        oriented = pb.apply_embedded_orientation()
        if oriented is not None:
            pb = oriented
    except Exception:
        pass
    w = pb.get_width()
    h = pb.get_height()
    if w <= 0 or h <= 0:
        return None
    side = min(w, h)
    x = max(0, (w - side) // 2)
    y = max(0, (h - side) // 2)
    try:
        square = pb.new_subpixbuf(x, y, side, side) if (w != h) else pb
        if square.get_width() == size and square.get_height() == size:
            return square
        return square.scale_simple(size, size, GdkPixbuf.InterpType.HYPER)
    except Exception:
        return None


def save_avatar_as_face(src_path: Path, target_path: Path | None = None) -> tuple[bool, str]:
    """
    Center-crop and scale `src_path` to a 128x128 PNG and atomically save as `~/.face`.
    Returns `(ok, error_message)`.
    """
    face_path = target_path or (Path.home() / ".face")
    if not _safe_is_file(src_path):
        return False, f"File not found: {src_path}"

    scaled = _load_square_cropped_pixbuf(src_path, 128)
    if scaled is None:
        return False, f"Unsupported or unreadable image: {src_path.name}"

    tmp_path = face_path.parent / f".face.aero7.tmp.{os.getpid()}"
    try:
        face_path.parent.mkdir(parents=True, exist_ok=True)
        scaled.savev(str(tmp_path), "png", [], [])
        try:
            os.chmod(tmp_path, 0o644)
        except OSError:
            pass
        os.replace(tmp_path, face_path)
        return True, ""
    except (OSError, GLib.Error) as exc:
        return False, str(exc)
    except Exception as exc:
        return False, str(exc)
    finally:
        try:
            if tmp_path.exists():
                tmp_path.unlink()
        except OSError:
            pass


def sync_accounts_service_avatar_async(
    face_path: Path,
    on_done: Callable[[bool], None] | None = None,
) -> None:
    """
    Best-effort async D-Bus call to AccountsService SetIconFile via `busctl` or `gdbus`
    so GDM login screen picks up the updated user portrait. Fails silently if unavailable.
    """
    def _worker() -> None:
        synced = False
        try:
            uid = os.getuid() if hasattr(os, "getuid") else -1
            if uid >= 0 and _safe_is_file(face_path):
                obj_path = f"/org/freedesktop/Accounts/User{uid}"
                abs_str = str(face_path.resolve())
                if shutil.which("busctl"):
                    rc, _ = _run_cmd(
                        [
                            "busctl",
                            "--system",
                            "call",
                            "org.freedesktop.Accounts",
                            obj_path,
                            "org.freedesktop.Accounts.User",
                            "SetIconFile",
                            "s",
                            abs_str,
                        ],
                        timeout=4.0,
                    )
                    synced = rc == 0
                if not synced and shutil.which("gdbus"):
                    gvar = "'" + abs_str.replace("\\", "\\\\").replace("'", "\\'") + "'"
                    rc, _ = _run_cmd(
                        [
                            "gdbus",
                            "call",
                            "--system",
                            "--dest",
                            "org.freedesktop.Accounts",
                            "--object-path",
                            obj_path,
                            "--method",
                            "org.freedesktop.Accounts.User.SetIconFile",
                            gvar,
                        ],
                        timeout=4.0,
                    )
                    synced = rc == 0
        except Exception:
            synced = False

        if on_done is not None:
            GLib.idle_add(lambda: (on_done(synced), False)[1])

    threading.Thread(target=_worker, daemon=True).start()


# ---------------------------------------------------------------------------
# Backend 2: Built-In & Custom Aero7 Themes + Procedural Aurora Wallpapers
# ---------------------------------------------------------------------------

def _draw_aurora_wallpaper(
    cr: cairo.Context,
    w: float,
    h: float,
    palette: tuple[str, str, str, str],
) -> None:
    """Render an authentic Win7-inspired Aurora glass wallpaper backdrop on any Cairo surface."""
    c0 = _hex_to_rgb(palette[0])
    c1 = _hex_to_rgb(palette[1])
    c2 = _hex_to_rgb(palette[2])
    c3 = _hex_to_rgb(palette[3])

    # Deep diagonal sky backdrop
    bg = cairo.LinearGradient(0.0, 0.0, w, h)
    bg.add_color_stop_rgb(0.0, *c0)
    bg.add_color_stop_rgb(0.52, *c1)
    bg.add_color_stop_rgb(1.0, c0[0] * 0.78, c0[1] * 0.82, c0[2] * 0.88)
    cr.set_source(bg)
    cr.rectangle(0, 0, w, h)
    cr.fill()

    # Soft central radial aurora bloom
    rad = cairo.RadialGradient(w * 0.54, h * 0.44, w * 0.02, w * 0.54, h * 0.44, w * 0.62)
    rad.add_color_stop_rgba(0.0, c3[0], c3[1], c3[2], 0.44)
    rad.add_color_stop_rgba(0.45, c2[0], c2[1], c2[2], 0.24)
    rad.add_color_stop_rgba(1.0, c0[0], c0[1], c0[2], 0.0)
    cr.set_source(rad)
    cr.rectangle(0, 0, w, h)
    cr.fill()

    # Flowing ribbon 1
    cr.save()
    cr.move_to(-w * 0.05, h * 0.68)
    cr.curve_to(w * 0.24, h * 0.34, w * 0.62, h * 0.74, w * 1.05, h * 0.24)
    cr.line_to(w * 1.05, h * 0.56)
    cr.curve_to(w * 0.66, h * 0.94, w * 0.26, h * 0.58, -w * 0.05, h * 0.92)
    cr.close_path()
    r1 = cairo.LinearGradient(0.0, h * 0.25, w, h * 0.85)
    r1.add_color_stop_rgba(0.0, c2[0], c2[1], c2[2], 0.04)
    r1.add_color_stop_rgba(0.45, c3[0], c3[1], c3[2], 0.40)
    r1.add_color_stop_rgba(0.75, c2[0], c2[1], c2[2], 0.22)
    r1.add_color_stop_rgba(1.0, c1[0], c1[1], c1[2], 0.0)
    cr.set_source(r1)
    cr.fill()
    cr.restore()

    # Flowing ribbon 2 (crisp specular crystal veil)
    cr.save()
    cr.move_to(-w * 0.05, h * 0.32)
    cr.curve_to(w * 0.30, h * 0.08, w * 0.68, h * 0.46, w * 1.05, h * 0.14)
    cr.line_to(w * 1.05, h * 0.28)
    cr.curve_to(w * 0.64, h * 0.58, w * 0.30, h * 0.24, -w * 0.05, h * 0.48)
    cr.close_path()
    r2 = cairo.LinearGradient(0.0, 0.0, w, h * 0.5)
    r2.add_color_stop_rgba(0.0, 1.0, 1.0, 1.0, 0.0)
    r2.add_color_stop_rgba(0.5, 1.0, 1.0, 1.0, 0.22)
    r2.add_color_stop_rgba(1.0, c3[0], c3[1], c3[2], 0.04)
    cr.set_source(r2)
    cr.fill()
    cr.restore()

    # Subtle diagonal light shaft
    shaft = cairo.LinearGradient(w * 0.15, 0.0, w * 0.72, h)
    shaft.add_color_stop_rgba(0.0, 1.0, 1.0, 1.0, 0.0)
    shaft.add_color_stop_rgba(0.42, 1.0, 1.0, 1.0, 0.11)
    shaft.add_color_stop_rgba(0.54, 1.0, 1.0, 1.0, 0.03)
    shaft.add_color_stop_rgba(1.0, 1.0, 1.0, 1.0, 0.0)
    cr.set_source(shaft)
    cr.rectangle(0, 0, w, h)
    cr.fill()


def ensure_builtin_theme_wallpaper(theme: dict[str, Any]) -> Path | None:
    """
    Resolve or generate on-demand a 1920x1080 Aurora PNG wallpaper for a built-in theme.
    Aero Sky prefers the primary installed aero7-desktop.png / aero7-desktop.svg.
    """
    wall_dir = _aero7_wallpapers_dir()
    if theme.get("wallpaper_primary"):
        for name in ("aero7-desktop.png", "aero7-desktop.svg"):
            cand = wall_dir / name
            if _safe_is_file(cand):
                return cand

    theme_id = str(theme.get("id", "aero_sky"))
    out_dir = wall_dir / "themes"
    target = out_dir / f"aero7-theme-{theme_id.replace('_', '-')}.png"
    if _safe_is_file(target):
        return target

    palette = theme.get("palette") or ("#0A3C7E", "#1977CC", "#67D2FF", "#A8EEFF")
    tmp = out_dir / f".{target.name}.tmp.{os.getpid()}"
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
        surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, 1920, 1080)
        cr = cairo.Context(surf)
        _draw_aurora_wallpaper(cr, 1920.0, 1080.0, palette)
        surf.write_to_png(str(tmp))
        os.replace(tmp, target)
        return target
    except Exception:
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass
        return None


def set_gnome_wallpaper(path_or_uri: Path | str, picture_options: str | None = None) -> bool:
    """Write org.gnome.desktop.background picture-uri & picture-uri-dark live."""
    bg_gs = _load_gsettings("org.gnome.desktop.background")
    if bg_gs is None:
        return False
    uri = (
        path_or_uri
        if isinstance(path_or_uri, str) and path_or_uri.startswith("file://")
        else _path_to_file_uri(Path(path_or_uri))
    )
    ok = False
    try:
        if _schema_has_key(bg_gs, "picture-uri"):
            bg_gs.set_string("picture-uri", uri)
            ok = True
        if _schema_has_key(bg_gs, "picture-uri-dark"):
            bg_gs.set_string("picture-uri-dark", uri)
        if picture_options and _schema_has_key(bg_gs, "picture-options"):
            bg_gs.set_string("picture-options", picture_options)
    except Exception:
        return False
    return ok


def get_current_gnome_wallpaper_uri() -> str:
    bg_gs = _load_gsettings("org.gnome.desktop.background")
    if bg_gs is None:
        return ""
    try:
        if _schema_has_key(bg_gs, "picture-uri"):
            return bg_gs.get_string("picture-uri") or ""
    except Exception:
        pass
    return ""


def _slugify_theme_name(name: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_-]+", "-", name.strip().lower()).strip("-_")
    if not cleaned:
        cleaned = f"custom-{datetime.datetime.now().strftime('%Y%m%d-%H%M%S')}"
    return cleaned[:48]


def load_custom_themes() -> list[dict[str, Any]]:
    """Load saved custom Aero7 theme JSON files from ~/.config/aero7-glass/themes/."""
    tdir = _themes_dir()
    if not _safe_is_dir(tdir):
        return []
    themes: list[dict[str, Any]] = []
    try:
        files = sorted(tdir.iterdir(), key=lambda p: p.name.lower())
    except OSError:
        return []

    for fpath in files:
        try:
            if not fpath.is_file() or fpath.suffix.lower() != ".json":
                continue
            raw = json.loads(fpath.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                continue
            name = str(raw.get("name") or fpath.stem).strip() or fpath.stem
            tint = str(raw.get("glass_tint_color") or "#246BB2").strip()
            if not re.fullmatch(r"#[0-9a-fA-F]{6}", tint):
                tint = "#246BB2"
            themes.append(
                {
                    "id": str(raw.get("id") or fpath.stem),
                    "name": name,
                    "path": fpath,
                    "created_at": str(raw.get("created_at") or ""),
                    "glass_tint_color": tint.upper(),
                    "glass_opacity": _clamp_float(raw.get("glass_opacity"), 0.12, 0.85, 0.34),
                    "blur_radius": _clamp_int(raw.get("blur_radius"), 0, 64, 26),
                    "window_glass_opacity": _clamp_float(
                        raw.get("window_glass_opacity"), 0.10, 0.75, 0.26
                    ),
                    "window_blur_radius": _clamp_int(raw.get("window_blur_radius"), 0, 48, 22),
                    "streak_intensity": _clamp_float(raw.get("streak_intensity"), 0.0, 1.0, 0.30),
                    "wallpaper_uri": str(raw.get("wallpaper_uri") or ""),
                    "picture_options": str(raw.get("picture_options") or "zoom"),
                    "effects": raw.get("effects") if isinstance(raw.get("effects"), dict) else {},
                }
            )
        except (OSError, ValueError, TypeError):
            continue

    themes.sort(key=lambda d: d.get("created_at", ""), reverse=True)
    return themes


def save_current_custom_theme(
    name: str,
    aero_gs: Gio.Settings | None,
) -> tuple[bool, Path | None, str]:
    """Snapshot current Aero7 GSettings + GNOME wallpaper into ~/.config/aero7-glass/themes/*.json."""
    clean_name = name.strip()
    if not clean_name:
        return False, None, "Empty theme name"

    tint = "#246BB2"
    g_op = 0.34
    blur = 26
    w_op = 0.26
    w_blur = 22
    streak = 0.30
    effects: dict[str, bool] = {}

    if aero_gs is not None:
        try:
            tint = aero_gs.get_string("glass-tint-color") or tint
            g_op = round(aero_gs.get_double("glass-opacity"), 2)
            blur = aero_gs.get_int("blur-radius")
            w_op = round(aero_gs.get_double("window-glass-opacity"), 2)
            w_blur = aero_gs.get_int("window-blur-radius")
            if _schema_has_key(aero_gs, "streak-intensity"):
                streak = round(aero_gs.get_double("streak-intensity"), 2)
            for ek in (
                "enable-aero-peek",
                "enable-flip3d",
                "enable-hot-track-glow",
                "enable-window-glass",
            ):
                if _schema_has_key(aero_gs, ek):
                    effects[ek] = bool(aero_gs.get_boolean(ek))
        except Exception:
            pass

    bg_gs = _load_gsettings("org.gnome.desktop.background")
    wp_uri = ""
    pic_opt = "zoom"
    if bg_gs is not None:
        try:
            if _schema_has_key(bg_gs, "picture-uri"):
                wp_uri = bg_gs.get_string("picture-uri") or ""
            if _schema_has_key(bg_gs, "picture-options"):
                pic_opt = bg_gs.get_string("picture-options") or "zoom"
        except Exception:
            pass

    tdir = _themes_dir()
    slug = _slugify_theme_name(clean_name)
    target = tdir / f"{slug}.json"
    counter = 2
    while _safe_is_file(target):
        target = tdir / f"{slug}-{counter}.json"
        counter += 1

    payload = {
        "schema_version": 1,
        "id": target.stem,
        "name": clean_name,
        "created_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "glass_tint_color": tint.upper(),
        "glass_opacity": _clamp_float(g_op, 0.12, 0.85, 0.34),
        "blur_radius": _clamp_int(blur, 0, 64, 26),
        "window_glass_opacity": _clamp_float(w_op, 0.10, 0.75, 0.26),
        "window_blur_radius": _clamp_int(w_blur, 0, 48, 22),
        "streak_intensity": _clamp_float(streak, 0.0, 1.0, 0.30),
        "wallpaper_uri": wp_uri,
        "picture_options": pic_opt,
        "effects": effects,
    }
    try:
        _write_text_lf_atomic(target, json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
        return True, target, ""
    except OSError as exc:
        return False, None, str(exc)


def delete_custom_theme(theme_path: Path) -> bool:
    """Safely delete a saved custom theme JSON file inside ~/.config/aero7-glass/themes/."""
    try:
        base = _themes_dir().resolve()
        resolved = theme_path.resolve()
        if resolved.parent != base or resolved.suffix.lower() != ".json":
            return False
        if resolved.is_file():
            resolved.unlink()
            return True
    except OSError:
        return False
    return False


# ---------------------------------------------------------------------------
# Backend 3: Wallpaper Slideshow (slideshow.json + User Systemd Timer/Rotator)
# ---------------------------------------------------------------------------

def default_slideshow_config() -> dict[str, Any]:
    return {
        "enabled": False,
        "folders": [str(_default_backgrounds_dir())],
        "interval_minutes": 15,
        "shuffle": False,
        "picture_options": "zoom",
        "current_index": 0,
        "last_wallpaper": "",
    }


def load_slideshow_config() -> dict[str, Any]:
    cfg = default_slideshow_config()
    path = _slideshow_config_path()
    if not _safe_is_file(path):
        return cfg
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return cfg
        cfg["enabled"] = bool(raw.get("enabled", False))
        raw_folders = raw.get("folders")
        if isinstance(raw_folders, list):
            folders = [str(f).strip() for f in raw_folders if isinstance(f, str) and str(f).strip()]
            if folders:
                cfg["folders"] = list(dict.fromkeys(folders))
        cfg["interval_minutes"] = _clamp_int(raw.get("interval_minutes"), 1, 1440, 15)
        cfg["shuffle"] = bool(raw.get("shuffle", False))
        pos = str(raw.get("picture_options") or "zoom")
        valid_pos = {p for p, _ in PICTURE_POSITIONS}
        cfg["picture_options"] = pos if pos in valid_pos else "zoom"
        cfg["current_index"] = _clamp_int(raw.get("current_index"), 0, 1000000, 0)
        cfg["last_wallpaper"] = str(raw.get("last_wallpaper") or "")
    except (OSError, ValueError, TypeError):
        pass
    return cfg


def save_slideshow_config(cfg: dict[str, Any]) -> bool:
    payload = {
        "enabled": bool(cfg.get("enabled", False)),
        "folders": list(dict.fromkeys(str(f) for f in cfg.get("folders", []) if str(f).strip())),
        "interval_minutes": _clamp_int(cfg.get("interval_minutes"), 1, 1440, 15),
        "shuffle": bool(cfg.get("shuffle", False)),
        "picture_options": str(cfg.get("picture_options") or "zoom"),
        "current_index": _clamp_int(cfg.get("current_index"), 0, 1000000, 0),
        "last_wallpaper": str(cfg.get("last_wallpaper") or ""),
        "updated_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    if not payload["folders"]:
        payload["folders"] = [str(_default_backgrounds_dir())]
    try:
        _write_text_lf_atomic(
            _slideshow_config_path(),
            json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
        )
        return True
    except OSError:
        return False


def discover_wallpapers(folders: list[str], limit: int = 300) -> list[Path]:
    """
    Scan configured folders recursively (depth <= 2) for wallpaper images.
    All filesystem probes catch OSError safely.
    """
    found: list[Path] = []
    fallback_logon: list[Path] = []
    seen: set[str] = set()

    def _scan_dir(directory: Path, depth: int) -> None:
        if len(found) >= limit or depth > 2:
            return
        if not _safe_is_dir(directory):
            return
        try:
            entries = sorted(directory.iterdir(), key=lambda p: _natural_sort_key(p.name))
        except OSError:
            return
        for entry in entries:
            if len(found) >= limit:
                return
            try:
                if entry.name.startswith("."):
                    continue
                if entry.is_dir():
                    _scan_dir(entry, depth + 1)
                elif entry.is_file() and entry.suffix.lower() in IMAGE_EXTS:
                    try:
                        rkey = str(entry.resolve())
                    except OSError:
                        rkey = str(entry)
                    if rkey in seen:
                        continue
                    seen.add(rkey)
                    if entry.stem.lower() == "aero7-logon":
                        fallback_logon.append(entry)
                    else:
                        found.append(entry)
            except OSError:
                continue

    for folder_str in folders:
        if folder_str:
            _scan_dir(Path(os.path.expanduser(folder_str)), 0)

    return found if found else fallback_logon


def pick_next_wallpaper(
    wallpapers: list[Path],
    cfg: dict[str, Any],
) -> tuple[Path | None, int]:
    """Choose the next wallpaper respecting shuffle and current_index."""
    if not wallpapers:
        return None, 0
    last = str(cfg.get("last_wallpaper") or "")
    if cfg.get("shuffle"):
        pool = [p for p in wallpapers if str(p) != last] if len(wallpapers) > 1 else wallpapers
        chosen = random.choice(pool)
        try:
            idx = wallpapers.index(chosen)
        except ValueError:
            idx = 0
        return chosen, idx

    cur_idx = _clamp_int(cfg.get("current_index"), 0, max(0, len(wallpapers) - 1), 0)
    if last:
        for i, wp in enumerate(wallpapers):
            if str(wp) == last:
                cur_idx = i
                break
    nxt = (cur_idx + 1) % len(wallpapers)
    return wallpapers[nxt], nxt


_ROTATOR_SCRIPT_SOURCE = """#!/usr/bin/env python3
\"\"\"Aero7 Glass lightweight wallpaper slideshow step script (stdlib-only).\"\"\"

from __future__ import annotations

import json
import os
import random
import re
import subprocess
import sys
import urllib.parse
from pathlib import Path

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".svg"}
CFG_PATH = Path.home() / ".config" / "aero7-glass" / "slideshow.json"


def _nat_key(name: str):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\\d+)", name)]


def _scan(folders: list[str], limit: int = 300) -> list[Path]:
    found: list[Path] = []
    logon: list[Path] = []
    seen: set[str] = set()

    def _walk(d: Path, depth: int) -> None:
        if len(found) >= limit or depth > 2:
            return
        try:
            if not d.is_dir():
                return
            entries = sorted(d.iterdir(), key=lambda p: _nat_key(p.name))
        except OSError:
            return
        for ent in entries:
            if len(found) >= limit:
                return
            try:
                if ent.name.startswith("."):
                    continue
                if ent.is_dir():
                    _walk(ent, depth + 1)
                elif ent.is_file() and ent.suffix.lower() in IMAGE_EXTS:
                    key = str(ent.resolve())
                    if key in seen:
                        continue
                    seen.add(key)
                    if ent.stem.lower() == "aero7-logon":
                        logon.append(ent)
                    else:
                        found.append(ent)
            except OSError:
                continue

    for f in folders:
        if f:
            _walk(Path(os.path.expanduser(f)), 0)
    return found if found else logon


def main() -> int:
    force = "--force" in sys.argv[1:]
    try:
        cfg = json.loads(CFG_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return 0
    if not isinstance(cfg, dict) or (not cfg.get("enabled") and not force):
        return 0

    folders = cfg.get("folders") or [str(Path.home() / ".local" / "share" / "backgrounds")]
    wallpapers = _scan([str(x) for x in folders])
    if not wallpapers:
        return 0

    last = str(cfg.get("last_wallpaper") or "")
    if cfg.get("shuffle"):
        pool = [p for p in wallpapers if str(p) != last] if len(wallpapers) > 1 else wallpapers
        chosen = random.choice(pool)
        idx = wallpapers.index(chosen)
    else:
        idx = int(cfg.get("current_index", 0) or 0)
        for i, p in enumerate(wallpapers):
            if str(p) == last:
                idx = i
                break
        idx = (idx + 1) % len(wallpapers)
        chosen = wallpapers[idx]

    try:
        uri = chosen.resolve().as_uri()
    except OSError:
        uri = "file://" + urllib.parse.quote(str(chosen))

    env = os.environ.copy()
    uid = os.getuid() if hasattr(os, "getuid") else 1000
    env.setdefault("XDG_RUNTIME_DIR", f"/run/user/{uid}")
    env.setdefault("DBUS_SESSION_BUS_ADDRESS", f"unix:path=/run/user/{uid}/bus")
    pos = str(cfg.get("picture_options") or "zoom")

    for key, val in (
        ("picture-uri", uri),
        ("picture-uri-dark", uri),
        ("picture-options", pos),
    ):
        try:
            subprocess.run(
                ["gsettings", "set", "org.gnome.desktop.background", key, val],
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=4.0,
                check=False,
            )
        except Exception:
            pass

    cfg["current_index"] = idx
    cfg["last_wallpaper"] = str(chosen)
    try:
        tmp = CFG_PATH.parent / f".slideshow.json.tmp.{os.getpid()}"
        tmp.write_bytes((json.dumps(cfg, indent=2, ensure_ascii=False) + "\\n").encode("utf-8"))
        os.replace(tmp, CFG_PATH)
    except OSError:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
"""


def _render_systemd_units(interval_minutes: int) -> tuple[str, str]:
    mins = max(1, int(interval_minutes))
    rotator = _slideshow_rotator_path()
    py_exe = shutil.which("python3") or "/usr/bin/python3"
    service = (
        "[Unit]\n"
        "Description=Aero7 Glass Desktop Wallpaper Slideshow Step\n"
        "\n"
        "[Service]\n"
        "Type=oneshot\n"
        f"ExecStart={py_exe} {rotator}\n"
    )
    timer = (
        "[Unit]\n"
        "Description=Aero7 Glass Desktop Wallpaper Slideshow Timer\n"
        "\n"
        "[Timer]\n"
        f"OnActiveSec={mins}min\n"
        f"OnUnitActiveSec={mins}min\n"
        "AccuracySec=15s\n"
        "Persistent=false\n"
        "\n"
        "[Install]\n"
        "WantedBy=timers.target\n"
    )
    return service, timer


def sync_slideshow_systemd_async(
    cfg: dict[str, Any],
    on_done: Callable[[str], None] | None = None,
) -> None:
    """
    Persist slideshow.json, install lightweight rotator script + user systemd timer/service,
    and enable/disable `aero7-wallpaper-slideshow.timer` asynchronously.
    `on_done` receives status code: 'systemd', 'saved', or 'off'.
    """
    enabled = bool(cfg.get("enabled", False))
    interval = _clamp_int(cfg.get("interval_minutes"), 1, 1440, 15)

    def _worker() -> None:
        status = "off" if not enabled else "saved"
        try:
            save_slideshow_config(cfg)
            unit_dir = _systemd_user_dir()
            svc_path = unit_dir / SYSTEMD_SERVICE_NAME
            tmr_path = unit_dir / SYSTEMD_TIMER_NAME

            if enabled:
                _write_text_lf_atomic(_slideshow_rotator_path(), _ROTATOR_SCRIPT_SOURCE, mode=0o755)
                svc_txt, tmr_txt = _render_systemd_units(interval)
                _write_text_lf_atomic(svc_path, svc_txt)
                _write_text_lf_atomic(tmr_path, tmr_txt)
                if shutil.which("systemctl"):
                    _run_cmd(["systemctl", "--user", "daemon-reload"], timeout=4.0)
                    rc, _ = _run_cmd(
                        ["systemctl", "--user", "enable", "--now", SYSTEMD_TIMER_NAME],
                        timeout=4.0,
                    )
                    if rc == 0:
                        _run_cmd(["systemctl", "--user", "restart", SYSTEMD_TIMER_NAME], timeout=4.0)
                        status = "systemd"
            else:
                if shutil.which("systemctl"):
                    _run_cmd(
                        ["systemctl", "--user", "disable", "--now", SYSTEMD_TIMER_NAME],
                        timeout=4.0,
                    )
                for up in (tmr_path, svc_path):
                    try:
                        if up.is_file():
                            up.unlink()
                    except OSError:
                        pass
                if shutil.which("systemctl"):
                    _run_cmd(["systemctl", "--user", "daemon-reload"], timeout=4.0)
                status = "off"
        except Exception:
            status = "off" if not enabled else "saved"

        if on_done is not None:
            GLib.idle_add(lambda: (on_done(status), False)[1])

    threading.Thread(target=_worker, daemon=True).start()


def probe_slideshow_timer_status() -> str:
    cfg = load_slideshow_config()
    if not cfg.get("enabled"):
        return "off"
    if shutil.which("systemctl"):
        rc, out = _run_cmd(["systemctl", "--user", "is-active", SYSTEMD_TIMER_NAME], timeout=2.0)
        if rc == 0 and out.strip() == "active":
            return "systemd"
    return "saved"


# ---------------------------------------------------------------------------
# Backend 4: System Font Discovery (Async fc-list) & GNOME Interface Fonts
# ---------------------------------------------------------------------------

def parse_font_desc(font_str: str, default_family: str = "Sans", default_size: int = 10) -> tuple[str, int]:
    """Parse GNOME font string like 'Segoe UI 10' or 'Noto Sans CJK SC 11' -> (family, size_pt)."""
    raw = (font_str or "").strip()
    if not raw:
        return default_family, default_size
    m = re.match(r"^(.*?)\s+(\d+(?:\.\d+)?)$", raw)
    if m:
        fam = m.group(1).strip() or default_family
        sz = _clamp_int(float(m.group(2)), 6, 48, default_size)
        return fam, sz
    return raw, default_size


def format_font_desc(family: str, size_pt: int) -> str:
    fam = (family or "Sans").strip()
    sz = _clamp_int(size_pt, 6, 48, 10)
    return f"{fam} {sz}"


def parse_fc_list_output(output: str) -> list[dict[str, Any]]:
    """
    Parse `fc-list --format=%{family}\\t%{style}\\t%{spacing}\\t%{file}\\n` output into
    deduplicated font family records with pinned priority (`Segoe UI`, `Selawik`,
    `Consolas`, `Noto Sans`) sorted first.
    """
    pinned_lookup = {name.lower(): idx for idx, name in enumerate(PINNED_FONT_FAMILIES)}
    grouped: dict[str, dict[str, Any]] = {}

    for line in output.splitlines():
        if not line.strip():
            continue
        parts = line.split("\t")
        if len(parts) < 1:
            continue
        raw_fam = parts[0].strip()
        if not raw_fam:
            continue
        fam_candidates = [c.strip() for c in raw_fam.split(",") if c.strip()]
        if not fam_candidates:
            continue

        # Prefer canonical pinned match or first ASCII family name
        canonical = fam_candidates[0]
        for cand in fam_candidates:
            if cand.lower() in pinned_lookup:
                canonical = cand
                break
        else:
            for cand in fam_candidates:
                if cand.isascii():
                    canonical = cand
                    break

        raw_style = parts[1].strip() if len(parts) > 1 else ""
        style_first = raw_style.split(",")[0].strip() if raw_style else "Regular"
        spacing = parts[2].strip() if len(parts) > 2 else ""
        fpath = parts[3].strip() if len(parts) > 3 else ""

        key = canonical.lower()
        low_fam = key
        is_mono = (
            spacing in ("90", "100", "110")
            or "mono" in low_fam
            or "consolas" in low_fam
            or "courier" in low_fam
            or "code" in low_fam
            or "fixed" in low_fam
            or "terminal" in low_fam
        )

        rec = grouped.get(key)
        if rec is None:
            pin_rank = pinned_lookup.get(key, 99)
            rec = {
                "family": canonical,
                "styles": set(),
                "is_monospace": is_mono,
                "is_pinned": pin_rank < 99,
                "pin_rank": pin_rank,
                "sample_file": fpath,
            }
            grouped[key] = rec
        else:
            if is_mono:
                rec["is_monospace"] = True
            if not rec["sample_file"] and fpath:
                rec["sample_file"] = fpath

        if style_first:
            rec["styles"].add(style_first)

    result: list[dict[str, Any]] = []
    for rec in grouped.values():
        styles = sorted(rec["styles"]) if rec["styles"] else ["Regular"]
        result.append(
            {
                "family": rec["family"],
                "styles": styles,
                "style_count": len(styles),
                "is_monospace": rec["is_monospace"],
                "is_pinned": rec["is_pinned"],
                "pin_rank": rec["pin_rank"],
                "sample_file": rec["sample_file"],
            }
        )

    result.sort(key=lambda r: (r["pin_rank"], r["family"].lower()))
    return result


def collect_system_fonts() -> list[dict[str, Any]]:
    """Run `fc-list` to discover installed system font families."""
    if shutil.which("fc-list"):
        rc, out = _run_cmd(
            ["fc-list", "--format=%{family}\t%{style}\t%{spacing}\t%{file}\n"],
            timeout=6.0,
            force_c_locale=True,
        )
        if rc == 0 and out.strip():
            return parse_fc_list_output(out)
    return []


def collect_pango_fallback_fonts(widget: Gtk.Widget) -> list[dict[str, Any]]:
    """Fallback font list using GTK/Pango when fc-list is unavailable."""
    pinned_lookup = {name.lower(): idx for idx, name in enumerate(PINNED_FONT_FAMILIES)}
    out: list[dict[str, Any]] = []
    try:
        ctx = widget.get_pango_context()
        if ctx is None:
            return []
        for fam in ctx.list_families():
            name = fam.get_name()
            if not name:
                continue
            key = name.lower()
            pin_rank = pinned_lookup.get(key, 99)
            out.append(
                {
                    "family": name,
                    "styles": ["Regular"],
                    "style_count": 1,
                    "is_monospace": bool(fam.is_monospace()),
                    "is_pinned": pin_rank < 99,
                    "pin_rank": pin_rank,
                    "sample_file": "",
                }
            )
    except Exception:
        return []
    out.sort(key=lambda r: (r["pin_rank"], r["family"].lower()))
    return out


# ---------------------------------------------------------------------------
# Cairo Widgets: Win7 Theme Preview Card & Multi-Size PangoCairo Font Canvas
# ---------------------------------------------------------------------------

def _make_theme_preview_widget(
    tint_hex: str,
    glass_opacity: float,
    palette: tuple[str, str, str, str] | None = None,
    wallpaper_path: Path | None = None,
) -> Gtk.DrawingArea:
    """
    Render a miniature 156x88 Windows 7 Personalization theme preview:
    aurora or real wallpaper backdrop + frosted translucent Aero window + bottom Superbar.
    """
    da = Gtk.DrawingArea()
    da.set_content_width(156)
    da.set_content_height(88)
    da.set_halign(Gtk.Align.CENTER)

    thumb_surface: list[cairo.ImageSurface | None] = [None]
    if wallpaper_path is not None and _safe_is_file(wallpaper_path):
        try:
            pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(wallpaper_path), 156, 88, False)
            if pb is not None:
                surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, pb.get_width(), pb.get_height())
                tcr = cairo.Context(surf)
                Gdk.cairo_set_source_pixbuf(tcr, pb, 0, 0)
                tcr.paint()
                thumb_surface[0] = surf
        except Exception:
            thumb_surface[0] = None

    tr, tg, tb = _hex_to_rgb(tint_hex)
    if palette is None:
        palette = (
            f"#{int(tr * 110):02X}{int(tg * 110):02X}{int(tb * 110):02X}",
            tint_hex,
            f"#{min(255, int(tr * 255 + 75)):02X}{min(255, int(tg * 255 + 75)):02X}{min(255, int(tb * 255 + 75)):02X}",
            "#E2F6FF",
        )

    def _draw(_area: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        rad = 4.0

        def _rrect(x: float, y: float, rw: float, rh: float, r: float) -> None:
            cr.new_sub_path()
            cr.arc(x + rw - r, y + r, r, -math.pi / 2, 0)
            cr.arc(x + rw - r, y + rh - r, r, 0, math.pi / 2)
            cr.arc(x + r, y + rh - r, r, math.pi / 2, math.pi)
            cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
            cr.close_path()

        cr.save()
        _rrect(0.5, 0.5, w - 1.0, h - 1.0, rad)
        cr.clip()

        # 1. Miniature wallpaper background
        if thumb_surface[0] is not None:
            sw = thumb_surface[0].get_width()
            sh = thumb_surface[0].get_height()
            if sw > 0 and sh > 0:
                cr.save()
                cr.scale(w / float(sw), h / float(sh))
                cr.set_source_surface(thumb_surface[0], 0, 0)
                cr.paint()
                cr.restore()
        else:
            _draw_aurora_wallpaper(cr, float(w), float(h), palette)

        # 2. Miniature Win7 Aero Glass window floating in center-right
        wx, wy, ww, wh = 20.0, 12.0, w - 34.0, h - 28.0
        # Drop shadow
        _rrect(wx + 1.5, wy + 2.5, ww, wh, 4.0)
        cr.set_source_rgba(0.0, 0.05, 0.14, 0.42)
        cr.fill()

        # Frosted glass outer frame
        alpha = max(0.30, min(0.84, glass_opacity + 0.18))
        _rrect(wx, wy, ww, wh, 4.0)
        g_grad = cairo.LinearGradient(wx, wy, wx, wy + wh)
        g_grad.add_color_stop_rgba(0.0, min(1.0, tr + 0.25), min(1.0, tg + 0.25), min(1.0, tb + 0.25), alpha)
        g_grad.add_color_stop_rgba(0.35, tr, tg, tb, alpha + 0.08)
        g_grad.add_color_stop_rgba(1.0, tr * 0.72, tg * 0.72, tb * 0.72, alpha + 0.12)
        cr.set_source(g_grad)
        cr.fill()

        # Specular glass top sheen + diagonal streak
        cr.save()
        _rrect(wx, wy, ww, wh, 4.0)
        cr.clip()
        sheen = cairo.LinearGradient(wx, wy, wx, wy + 15.0)
        sheen.add_color_stop_rgba(0.0, 1.0, 1.0, 1.0, 0.56)
        sheen.add_color_stop_rgba(1.0, 1.0, 1.0, 1.0, 0.08)
        cr.set_source(sheen)
        cr.rectangle(wx, wy, ww, 15.0)
        cr.fill()

        cr.move_to(wx + ww * 0.18, wy)
        cr.line_to(wx + ww * 0.40, wy)
        cr.line_to(wx + ww * 0.22, wy + wh)
        cr.line_to(wx + ww * 0.04, wy + wh)
        cr.close_path()
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.18)
        cr.fill()
        cr.restore()

        # Mini caption buttons (Min, Max, Red Close)
        cr.set_source_rgba(0.88, 0.95, 1.0, 0.65)
        cr.rectangle(wx + ww - 30.0, wy + 1.0, 8.0, 7.0)
        cr.rectangle(wx + ww - 21.0, wy + 1.0, 8.0, 7.0)
        cr.fill()
        cr.set_source_rgba(0.84, 0.24, 0.22, 0.90)
        cr.rectangle(wx + ww - 12.0, wy + 1.0, 10.0, 7.0)
        cr.fill()

        # Solid crisp white client area inside mini window
        cr.rectangle(wx + 4.5, wy + 14.0, ww - 9.0, wh - 18.5)
        cr.set_source_rgb(0.985, 0.992, 1.0)
        cr.fill()
        # Mini ice-blue sidebar strip inside window
        cr.rectangle(wx + 4.5, wy + 14.0, 22.0, wh - 18.5)
        cr.set_source_rgb(0.91, 0.95, 0.99)
        cr.fill()

        # Mini window border + inner white bevel
        _rrect(wx + 0.5, wy + 0.5, ww - 1.0, wh - 1.0, 3.5)
        cr.set_line_width(1.0)
        cr.set_source_rgba(0.06, 0.14, 0.24, 0.72)
        cr.stroke()
        _rrect(wx + 1.5, wy + 1.5, ww - 3.0, wh - 3.0, 2.8)
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.62)
        cr.stroke()

        # 3. Miniature bottom Aero Superbar + glossy Start Orb
        bar_h = 12.0
        bar_y = h - bar_h
        bgrad = cairo.LinearGradient(0, bar_y, 0, h)
        bgrad.add_color_stop_rgba(0.0, min(1.0, tr + 0.15), min(1.0, tg + 0.15), min(1.0, tb + 0.15), min(0.92, alpha + 0.18))
        bgrad.add_color_stop_rgba(1.0, tr * 0.55, tg * 0.55, tb * 0.55, min(0.95, alpha + 0.26))
        cr.set_source(bgrad)
        cr.rectangle(0, bar_y, w, bar_h)
        cr.fill()
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.55)
        cr.rectangle(0, bar_y, w, 1.0)
        cr.fill()

        # Start orb dot
        orb = cairo.RadialGradient(9.0, bar_y + 5.5, 1.0, 9.0, bar_y + 6.0, 5.5)
        orb.add_color_stop_rgba(0.0, 0.65, 0.95, 1.0, 0.98)
        orb.add_color_stop_rgba(0.65, 0.10, 0.52, 0.88, 0.96)
        orb.add_color_stop_rgba(1.0, 0.04, 0.20, 0.45, 0.95)
        cr.arc(9.0, bar_y + 6.0, 5.0, 0, 2 * math.pi)
        cr.set_source(orb)
        cr.fill()

        cr.restore()

        # Crisp outer border around preview tile
        _rrect(0.5, 0.5, w - 1.0, h - 1.0, rad)
        cr.set_line_width(1.0)
        cr.set_source_rgba(0.18, 0.34, 0.52, 0.55)
        cr.stroke()

    da.set_draw_func(_draw)
    return da


def _make_font_specimen_canvas(state: dict[str, Any]) -> Gtk.DrawingArea:
    """
    Live multi-size PangoCairo font preview canvas (10, 12, 16, 22, 30 pt).
    Reads `state["family"]` and `state["sample_text"]` on every redraw.
    """
    da = Gtk.DrawingArea()
    da.set_hexpand(True)
    da.set_content_height(248)
    da.add_css_class("cp-font-canvas")

    def _draw(_area: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.rectangle(0, 0, w, h)
        cr.fill()

        family = str(state.get("family") or "Sans")
        sample = str(state.get("sample_text") or "The quick brown fox jumps over the lazy dog. 0123456789")

        # Header strip inside specimen
        cr.set_source_rgb(0.953, 0.976, 0.996)
        cr.rectangle(0, 0, w, 34)
        cr.fill()
        cr.set_source_rgb(0.82, 0.88, 0.94)
        cr.set_line_width(1.0)
        cr.move_to(0, 34.5)
        cr.line_to(w, 34.5)
        cr.stroke()

        hdr_layout = PangoCairo.create_layout(cr)
        hdr_desc = Pango.FontDescription.new()
        hdr_desc.set_family(family)
        hdr_desc.set_weight(Pango.Weight.SEMIBOLD)
        hdr_desc.set_size(int(13 * Pango.SCALE))
        hdr_layout.set_font_description(hdr_desc)
        hdr_layout.set_text(family, -1)
        hdr_layout.set_width(int(max(60, w - 28) * Pango.SCALE))
        hdr_layout.set_ellipsize(Pango.EllipsizeMode.END)
        cr.set_source_rgb(0.05, 0.20, 0.44)
        cr.move_to(14, 7)
        PangoCairo.show_layout(cr, hdr_layout)

        y = 44.0
        left_col = 54.0
        text_width = max(80.0, float(w) - left_col - 16.0)

        for pt in PREVIEW_PT_SIZES:
            if y > h - 12:
                break
            # Size tag
            tag_layout = PangoCairo.create_layout(cr)
            tag_desc = Pango.FontDescription.new()
            tag_desc.set_family("Monospace")
            tag_desc.set_size(int(8.5 * Pango.SCALE))
            tag_layout.set_font_description(tag_desc)
            tag_layout.set_text(f"{pt} pt", -1)
            cr.set_source_rgb(0.38, 0.48, 0.60)
            cr.move_to(12, y + max(2.0, pt * 0.22))
            PangoCairo.show_layout(cr, tag_layout)

            # Specimen line rendered natively in target family + pt size
            layout = PangoCairo.create_layout(cr)
            desc = Pango.FontDescription.new()
            desc.set_family(family)
            desc.set_size(int(pt * Pango.SCALE))
            layout.set_font_description(desc)
            layout.set_single_paragraph_mode(True)
            layout.set_ellipsize(Pango.EllipsizeMode.END)
            layout.set_width(int(text_width * Pango.SCALE))
            layout.set_text(sample, -1)

            _, logical = layout.get_pixel_extents()
            line_h = max(int(pt * 1.45), logical.height)

            cr.set_source_rgb(0.07, 0.11, 0.16)
            cr.move_to(left_col, y)
            PangoCairo.show_layout(cr, layout)

            y += line_h + 7.0
            if y < h - 4:
                cr.set_source_rgba(0.78, 0.85, 0.92, 0.55)
                cr.set_line_width(1.0)
                cr.move_to(12, math.floor(y - 3.0) + 0.5)
                cr.line_to(w - 12, math.floor(y - 3.0) + 0.5)
                cr.stroke()

    da.set_draw_func(_draw)
    return da


# ---------------------------------------------------------------------------
# Sub-Page A (M3.2): User Accounts Page with 45-Avatar Win7 Glass Switcher
# ---------------------------------------------------------------------------

def _make_avatar_picture(path: Path, size: int) -> Gtk.Widget | None:
    pb = _load_square_cropped_pixbuf(path, size)
    if pb is None:
        return None
    try:
        pic = Gtk.Picture.new_for_paintable(Gdk.Texture.new_for_pixbuf(pb))
        pic.set_size_request(size, size)
        pic.set_can_shrink(True)
        return pic
    except Exception:
        return None


def rebuild_users_page(win: Any, collect_user_info_fn: Callable[[], dict[str, Any]]) -> None:
    """
    Build the upgraded Windows 7 User Accounts sub-page with a full 45-avatar
    glass portrait switcher, Gtk.FileDialog custom image import, 128x128 ~/.face
    save, and async AccountsService GDM sync.
    """
    container = win._page_containers["users"]
    _clear_box(container)
    t = win.i18n.t
    uinfo = collect_user_info_fn()

    shell, pane = win._make_subpage_shell(
        "users",
        primary_links=[
            (t("app.users"), lambda: None, True),
            (t("usr.btn_gnome"), lambda: win._dispatch_action(("gcc", "users")), False),
            (t("usr.btn_home"), lambda: win._dispatch_action(("app", "explorer-home")), False),
        ],
        see_also_links=[
            (t("app.personalization"), lambda: win.navigate("personalization")),
            (t("app.system"), lambda: win.navigate("system")),
            (t("app.privacy"), lambda: win._dispatch_action(("gcc", "privacy"))),
        ],
    )
    container.append(shell)

    title = Gtk.Label(label=t("usr.title"), xalign=0.0)
    title.add_css_class("cp-page-title")
    pane.append(title)

    sub = Gtk.Label(label=t("usr.subtitle"), xalign=0.0)
    sub.add_css_class("cp-page-subtitle")
    sub.set_wrap(True)
    pane.append(sub)

    # Section 1: Current User Profile Card
    pane.append(win._make_section_header(t("usr.sec_profile")))

    card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=20)
    card.add_css_class("cp-card")
    pane.append(card)

    avatar_frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    avatar_frame.add_css_class("cp-user-avatar-frame")
    avatar_frame.set_valign(Gtk.Align.START)

    def _populate_profile_portrait(explicit_path: Path | None = None) -> None:
        _clear_box(avatar_frame)
        cands: list[Path] = []
        if explicit_path is not None:
            cands.append(explicit_path)
        face_path = Path(uinfo["home"]) / ".face"
        if _safe_is_file(face_path):
            cands.append(face_path)
        if uinfo.get("avatar_path") is not None:
            cands.append(Path(str(uinfo["avatar_path"])))
        cands.extend([
            Path(__file__).resolve().parent.parent / "common" / "assets" / "user-avatar.png",
            Path.home() / ".local" / "share" / "aero7-apps" / "common" / "assets" / "user-avatar.png",
            Path.home()
            / ".local"
            / "share"
            / "gnome-shell"
            / "extensions"
            / "aero7-glass@aero7-theme"
            / "assets"
            / "user-avatar.png",
        ])
        widget: Gtk.Widget | None = None
        for av_cand in cands:
            if not _safe_is_file(av_cand):
                continue
            widget = _make_avatar_picture(av_cand, 64)
            if widget is not None:
                break
        if widget is None:
            widget = make_color_icon("system-users", 64, "cp-cat-icon", fallback="avatar-default")
        avatar_frame.append(widget)

    _populate_profile_portrait()
    card.append(avatar_frame)

    info_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    info_col.set_hexpand(True)
    card.append(info_col)

    name_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
    fn_lbl = Gtk.Label(label=uinfo["fullname"], xalign=0.0)
    fn_lbl.add_css_class("cp-user-fullname")
    name_row.append(fn_lbl)

    role_badge = Gtk.Label(label=t("usr.admin") if uinfo["is_admin"] else t("usr.standard"))
    role_badge.add_css_class("cp-admin-badge")
    role_badge.set_valign(Gtk.Align.CENTER)
    name_row.append(role_badge)
    info_col.append(name_row)

    info_col.append(win._make_kv_row(t("usr.username"), uinfo["username"], strong=True))
    info_col.append(win._make_kv_row(t("usr.uid_gid"), f"{uinfo['uid']} / {uinfo['gid']}"))
    info_col.append(win._make_kv_row(t("usr.home"), uinfo["home"]))
    info_col.append(win._make_kv_row(t("usr.shell"), uinfo["shell"]))
    groups_str = ", ".join(uinfo["groups"]) if uinfo["groups"] else "—"
    info_col.append(win._make_kv_row(t("usr.groups"), groups_str))

    # Section 2 (M3.2): 45-Avatar Win7 Glass Portrait Switcher
    pane.append(win._make_section_header(t("usr.av.sec")))

    av_hint = Gtk.Label(label=t("usr.av.hint"), xalign=0.0)
    av_hint.add_css_class("cp-page-subtitle")
    av_hint.set_wrap(True)
    pane.append(av_hint)

    avatars = discover_avatars()
    win7_count = sum(1 for a in avatars if a["group"] == "win7")
    aero7_count = sum(1 for a in avatars if a["group"] == "aero7")

    av_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    av_card.add_css_class("cp-card")
    pane.append(av_card)

    av_state: dict[str, Any] = {
        "selected_path": None,
        "selected_label": "",
        "filter": "all",
        "tile_buttons": [],
    }

    # Top bar: selected preview + filter buttons
    top_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
    av_card.append(top_bar)

    sel_preview_frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    sel_preview_frame.add_css_class("cp-avatar-preview-frame")
    sel_preview_frame.set_valign(Gtk.Align.CENTER)
    top_bar.append(sel_preview_frame)

    sel_lbl = Gtk.Label(label=t("usr.av.none_selected"), xalign=0.0)
    sel_lbl.add_css_class("cp-field-val")
    sel_lbl.set_hexpand(True)
    sel_lbl.set_wrap(True)
    sel_lbl.set_valign(Gtk.Align.CENTER)
    top_bar.append(sel_lbl)

    filter_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    filter_box.set_valign(Gtk.Align.CENTER)
    top_bar.append(filter_box)

    btn_apply = Gtk.Button(label=t("usr.av.btn_apply"))
    btn_apply.add_css_class("aero7-win7-btn")
    btn_apply.add_css_class("primary")
    btn_apply.set_sensitive(False)

    def _set_selected_avatar(path: Path, label: str, is_custom: bool = False) -> None:
        av_state["selected_path"] = path
        av_state["selected_label"] = label
        _clear_box(sel_preview_frame)
        pic = _make_avatar_picture(path, 42)
        if pic is not None:
            sel_preview_frame.append(pic)
        else:
            sel_preview_frame.append(make_color_icon("system-users", 42, "cp-cat-icon"))
        display_lbl = f"{label} ({t('usr.av.custom_badge')})" if is_custom else label
        sel_lbl.set_text(t("usr.av.selected", name=display_lbl))
        btn_apply.set_sensitive(True)

        for tile_path, tile_btn in av_state["tile_buttons"]:
            if not is_custom and tile_path == path:
                tile_btn.add_css_class("selected")
            else:
                tile_btn.remove_css_class("selected")

    # Initialize small preview box with current ~/.face if present
    cur_face = Path(uinfo["home"]) / ".face"
    if _safe_is_file(cur_face):
        init_pic = _make_avatar_picture(cur_face, 42)
        if init_pic is not None:
            sel_preview_frame.append(init_pic)
            sel_lbl.set_text(t("usr.av.selected", name=t("usr.av.source_face")))
    if sel_preview_frame.get_first_child() is None:
        sel_preview_frame.append(make_color_icon("system-users", 42, "cp-cat-icon"))

    # Scrollable Win7 glass portrait tile grid
    grid_scroll = Gtk.ScrolledWindow()
    grid_scroll.add_css_class("cp-avatar-scroll")
    grid_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    grid_scroll.set_min_content_height(210)
    grid_scroll.set_max_content_height(265)
    grid_scroll.set_hexpand(True)

    avatar_flow = Gtk.FlowBox()
    avatar_flow.set_selection_mode(Gtk.SelectionMode.NONE)
    avatar_flow.set_homogeneous(True)
    avatar_flow.set_min_children_per_line(5)
    avatar_flow.set_max_children_per_line(9)
    avatar_flow.set_column_spacing(8)
    avatar_flow.set_row_spacing(8)
    avatar_flow.set_margin_top(8)
    avatar_flow.set_margin_bottom(8)
    avatar_flow.set_margin_start(8)
    avatar_flow.set_margin_end(8)
    grid_scroll.set_child(avatar_flow)

    def _populate_avatar_grid(mode: str) -> None:
        av_state["filter"] = mode
        _clear_flowbox(avatar_flow)
        av_state["tile_buttons"] = []

        if not avatars:
            empty = Gtk.Label(label=t("usr.av.empty"), xalign=0.0)
            empty.add_css_class("cp-page-subtitle")
            empty.set_wrap(True)
            avatar_flow.append(empty)
            return

        shown = [a for a in avatars if mode == "all" or a["group"] == mode]
        cur_sel = av_state["selected_path"]

        for item in shown:
            fpath: Path = item["path"]
            pic = _make_avatar_picture(fpath, 52)
            if pic is None:
                continue
            tile_btn = Gtk.Button()
            tile_btn.add_css_class("cp-avatar-tile")
            tile_btn.set_tooltip_text(f"{item['label']} ({item['name']})")
            tile_btn.set_cursor_from_name("pointer")

            frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            frame.add_css_class("cp-avatar-tile-frame")
            frame.set_halign(Gtk.Align.CENTER)
            frame.set_valign(Gtk.Align.CENTER)
            frame.append(pic)
            tile_btn.set_child(frame)

            if cur_sel is not None and cur_sel == fpath:
                tile_btn.add_css_class("selected")

            tile_btn.connect(
                "clicked",
                lambda _b, p=fpath, lb=item["label"]: _set_selected_avatar(p, lb, is_custom=False),
            )
            avatar_flow.append(tile_btn)
            av_state["tile_buttons"].append((fpath, tile_btn))

    # Filter pills when both classic Win7 and Aero7 Glass avatars are present
    filter_buttons: list[tuple[str, Gtk.Button]] = []
    filter_specs: list[tuple[str, str]] = [("all", t("usr.av.filter_all", n=len(avatars)))]
    if win7_count > 0 and aero7_count > 0:
        filter_specs.append(("win7", t("usr.av.filter_win7", n=win7_count)))
        filter_specs.append(("aero7", t("usr.av.filter_aero7", n=aero7_count)))

    def _select_filter(mode: str) -> None:
        for fk, fb in filter_buttons:
            if fk == mode:
                fb.add_css_class("selected")
            else:
                fb.remove_css_class("selected")
        _populate_avatar_grid(mode)

    for fk, flbl in filter_specs:
        fb = Gtk.Button(label=flbl)
        fb.add_css_class("cp-size-btn")
        fb.set_cursor_from_name("pointer")
        if fk == "all":
            fb.add_css_class("selected")
        fb.connect("clicked", lambda _b, m=fk: _select_filter(m))
        filter_box.append(fb)
        filter_buttons.append((fk, fb))

    av_card.append(grid_scroll)
    _populate_avatar_grid("all")

    # Browse custom image + Apply buttons
    av_actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    av_actions.set_halign(Gtk.Align.END)

    def _on_browse_custom(_btn: Gtk.Button) -> None:
        fd = Gtk.FileDialog()
        fd.set_title(t("usr.av.dlg_title"))
        fd.set_modal(True)
        try:
            filters = Gio.ListStore.new(Gtk.FileFilter)
            f_img = Gtk.FileFilter()
            f_img.set_name(t("usr.av.filter_images"))
            for pat in ("*.png", "*.jpg", "*.jpeg", "*.webp", "*.bmp", "*.svg", "*.PNG", "*.JPG", "*.JPEG"):
                f_img.add_pattern(pat)
            filters.append(f_img)
            fd.set_filters(filters)
            fd.set_default_filter(f_img)
            pics = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_PICTURES)
            if pics and _safe_is_dir(Path(pics)):
                fd.set_initial_folder(Gio.File.new_for_path(pics))
        except Exception:
            pass

        def _done(dialog: Gtk.FileDialog, res: Gio.AsyncResult) -> None:
            try:
                gf = dialog.open_finish(res)
            except GLib.Error:
                return
            except Exception:
                return
            if gf is None or not gf.get_path():
                return
            chosen = Path(gf.get_path())
            if _safe_is_file(chosen):
                _set_selected_avatar(chosen, chosen.name, is_custom=True)

        fd.open(win, None, _done)

    def _on_apply_avatar(_btn: Gtk.Button) -> None:
        sel_path: Path | None = av_state.get("selected_path")
        if sel_path is None:
            return
        face_target = Path(uinfo["home"]) / ".face"
        ok, err = save_avatar_as_face(sel_path, target_path=face_target)
        if not ok:
            win._show_notice(t("usr.av.apply_failed", err=err))
            return

        _populate_profile_portrait(face_target)
        win._show_notice(t("usr.av.applied"))

        def _on_gdm_synced(synced: bool) -> None:
            if synced:
                win._show_notice(t("usr.av.applied_gdm"))

        sync_accounts_service_avatar_async(face_target, on_done=_on_gdm_synced)

    btn_browse = Gtk.Button(label=t("usr.av.btn_browse"))
    btn_browse.add_css_class("aero7-win7-btn")
    btn_browse.connect("clicked", _on_browse_custom)
    av_actions.append(btn_browse)

    btn_apply.connect("clicked", _on_apply_avatar)
    av_actions.append(btn_apply)
    av_card.append(av_actions)

    # Section 3: Account Management Tasks
    pane.append(win._make_section_header(t("usr.sec_tasks")))
    act_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
    act_row.set_margin_top(6)

    btn_gcc = Gtk.Button(label=t("usr.btn_gnome"))
    btn_gcc.add_css_class("aero7-win7-btn")
    btn_gcc.add_css_class("primary")
    btn_gcc.connect("clicked", lambda _b: win._dispatch_action(("gcc", "users")))
    act_row.append(btn_gcc)

    btn_home = Gtk.Button(label=t("usr.btn_home"))
    btn_home.add_css_class("aero7-win7-btn")
    btn_home.connect("clicked", lambda _b: win._dispatch_action(("app", "explorer-home")))
    act_row.append(btn_home)
    pane.append(act_row)


# ---------------------------------------------------------------------------
# Sub-Page B (M3.4): Upgraded Personalization (Themes, Slideshow, Glass)
# ---------------------------------------------------------------------------

def _apply_aero_theme_settings(win: Any, theme: dict[str, Any]) -> None:
    """Apply glass color, opacity, blur radius, streak intensity & optional effects live."""
    gs = win.gsettings
    if gs is None:
        return
    prev_sync = win._syncing
    win._syncing = True
    try:
        tint = str(theme.get("glass_tint_color") or "#246BB2")
        if _schema_has_key(gs, "glass-tint-color"):
            gs.set_string("glass-tint-color", tint)
        if _schema_has_key(gs, "glass-opacity"):
            gs.set_double("glass-opacity", _clamp_float(theme.get("glass_opacity"), 0.12, 0.85, 0.34))
        if _schema_has_key(gs, "blur-radius"):
            gs.set_int("blur-radius", _clamp_int(theme.get("blur_radius"), 0, 64, 26))
        if _schema_has_key(gs, "window-glass-opacity"):
            gs.set_double(
                "window-glass-opacity",
                _clamp_float(theme.get("window_glass_opacity"), 0.10, 0.75, 0.26),
            )
        if _schema_has_key(gs, "window-blur-radius"):
            gs.set_int("window-blur-radius", _clamp_int(theme.get("window_blur_radius"), 0, 48, 22))
        if "streak_intensity" in theme and _schema_has_key(gs, "streak-intensity"):
            gs.set_double(
                "streak-intensity",
                _clamp_float(theme.get("streak_intensity"), 0.0, 1.0, 0.30),
            )
        effects = theme.get("effects")
        if isinstance(effects, dict):
            for ek, ev in effects.items():
                if _schema_has_key(gs, ek):
                    gs.set_boolean(ek, bool(ev))
    except Exception:
        pass
    finally:
        win._syncing = prev_sync

    sync_personalization_from_gsettings(win)


def sync_personalization_from_gsettings(win: Any) -> None:
    """Synchronize swatches, sliders, toggles & theme card highlights with Aero7 GSettings."""
    widgets = getattr(win, "_pers_widgets", None)
    if not widgets:
        return
    gs = win.gsettings
    prev_sync = win._syncing
    win._syncing = True
    try:
        cur_hex = "#246BB2"
        cur_blur = 26
        cur_op = 0.34
        if gs is not None:
            try:
                cur_hex = gs.get_string("glass-tint-color") or "#246BB2"
                cur_blur = gs.get_int("blur-radius")
                cur_op = gs.get_double("glass-opacity")
            except Exception:
                pass
        pill = widgets.get("hex_pill")
        if pill is not None:
            pill.set_text(cur_hex.upper())

        for sw_hex, btn in widgets.get("swatches", []):
            if sw_hex.upper() == cur_hex.upper():
                btn.add_css_class("selected")
            else:
                btn.remove_css_class("selected")

        for th_meta, th_btn in widgets.get("theme_cards", []):
            matched = (
                str(th_meta.get("glass_tint_color", "")).upper() == cur_hex.upper()
                and abs(float(th_meta.get("glass_opacity", 0.34)) - cur_op) < 0.025
                and abs(int(th_meta.get("blur_radius", 26)) - cur_blur) <= 1
            )
            if matched:
                th_btn.add_css_class("selected")
            else:
                th_btn.remove_css_class("selected")

        defaults_num = {
            "blur-radius": 26,
            "glass-opacity": 0.34,
            "window-blur-radius": 22,
            "window-glass-opacity": 0.26,
        }
        for key, (sc, vl, is_int, unit) in widgets.get("sliders", {}).items():
            val = defaults_num.get(key, 0)
            if gs is not None:
                try:
                    val = gs.get_int(key) if is_int else gs.get_double(key)
                except Exception:
                    pass
            sc.set_value(float(val))
            vl.set_text(
                f"{int(round(val))} {unit}" if is_int else f"{int(round(float(val) * 100))}%"
            )

        for key, sw in widgets.get("toggles", {}).items():
            active = True
            if gs is not None:
                try:
                    active = gs.get_boolean(key)
                except Exception:
                    pass
            sw.set_active(active)
    finally:
        win._syncing = prev_sync


def rebuild_personalization_page(
    win: Any,
    make_glass_swatch_tile_fn: Callable[[str], Gtk.DrawingArea],
) -> None:
    """
    Build the upgraded Windows 7 Personalization sub-page:
      1. 6 Classic Win7 Aero Theme Cards + Save Current Theme
      2. My Saved Custom Themes (~/.config/aero7-glass/themes/*.json)
      3. Desktop Background & Slideshow (slideshow.json + systemd user timer)
      4. 8 Aero7 Glass Color Swatches
      5. Transparency & Frosted Blur Sliders
      6. Aero7 Visual Effects Toggles & Actions
    """
    container = win._page_containers["personalization"]
    _clear_box(container)
    win._pers_widgets = {}
    t = win.i18n.t
    gs = win.gsettings
    has_gs = gs is not None

    shell, pane = win._make_subpage_shell(
        "personalization",
        primary_links=[
            (t("app.personalization"), lambda: None, True),
            (t("pers.sidebar_fonts"), lambda: win.navigate("fonts"), False),
            (t("app.region"), lambda: win.navigate("region"), False),
            (t("app.gadgets"), lambda: win._dispatch_action(("app", "gadgets")), False),
            (t("cat.appearance.prefs"), lambda: win._dispatch_action(("app", "aero7-prefs")), False),
        ],
        see_also_links=[
            (t("app.display"), lambda: win.navigate("display")),
            (t("app.mouse"), lambda: win.navigate("mouse")),
            (t("app.sound"), lambda: win.navigate("sound")),
            (t("app.users"), lambda: win.navigate("users")),
        ],
    )
    container.append(shell)

    title = Gtk.Label(label=t("pers.title"), xalign=0.0)
    title.add_css_class("cp-page-title")
    pane.append(title)

    sub = Gtk.Label(label=t("pers.subtitle"), xalign=0.0)
    sub.add_css_class("cp-page-subtitle")
    sub.set_wrap(True)
    pane.append(sub)

    if not has_gs:
        warn = Gtk.Label(label=t("notice.gsettings_missing"), xalign=0.0)
        warn.add_css_class("cp-notice-bar")
        warn.set_wrap(True)
        pane.append(warn)

    # ------------------------------------------------------------------
    # Section 1: 6 Classic Win7 Aero Themes
    # ------------------------------------------------------------------
    pane.append(win._make_section_header(t("pers.sec_themes")))

    th_hdr_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
    th_hint = Gtk.Label(label=t("pers.themes_hint"), xalign=0.0)
    th_hint.add_css_class("cp-page-subtitle")
    th_hint.set_hexpand(True)
    th_hint.set_wrap(True)
    th_hdr_row.append(th_hint)

    btn_save_theme = Gtk.Button(label=t("pers.btn_save_theme"))
    btn_save_theme.add_css_class("aero7-win7-btn")
    btn_save_theme.set_valign(Gtk.Align.CENTER)
    th_hdr_row.append(btn_save_theme)
    pane.append(th_hdr_row)

    theme_flow = Gtk.FlowBox()
    theme_flow.set_selection_mode(Gtk.SelectionMode.NONE)
    theme_flow.set_homogeneous(True)
    theme_flow.set_min_children_per_line(3)
    theme_flow.set_max_children_per_line(3)
    theme_flow.set_column_spacing(10)
    theme_flow.set_row_spacing(10)
    theme_flow.set_margin_top(6)
    pane.append(theme_flow)

    theme_cards: list[tuple[dict[str, Any], Gtk.Button]] = []

    def _apply_builtin_theme(theme_def: dict[str, Any]) -> None:
        _apply_aero_theme_settings(win, theme_def)
        th_name = t(theme_def["name_key"])
        win._show_notice(t("pers.theme_applied", name=th_name))

        def _wp_worker() -> None:
            wp_path = ensure_builtin_theme_wallpaper(theme_def)
            if wp_path is not None:
                GLib.idle_add(lambda p=wp_path: (set_gnome_wallpaper(p, "zoom"), False)[1])

        threading.Thread(target=_wp_worker, daemon=True).start()

    for th in BUILTIN_AERO_THEMES:
        btn = Gtk.Button()
        btn.add_css_class("cp-theme-card-btn")
        btn.set_cursor_from_name("pointer")

        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        col.set_halign(Gtk.Align.CENTER)

        # For Aero Sky, preview the actual installed aero7-desktop.png if present
        wp_preview: Path | None = None
        if th.get("wallpaper_primary"):
            cand_png = _aero7_wallpapers_dir() / "aero7-desktop.png"
            if _safe_is_file(cand_png):
                wp_preview = cand_png

        col.append(
            _make_theme_preview_widget(
                th["glass_tint_color"],
                float(th["glass_opacity"]),
                palette=th["palette"],
                wallpaper_path=wp_preview,
            )
        )

        name_lbl = Gtk.Label(label=t(th["name_key"]))
        name_lbl.add_css_class("cp-theme-card-title")
        col.append(name_lbl)

        meta_lbl = Gtk.Label(
            label=f"{th['glass_tint_color']} · {int(round(th['glass_opacity'] * 100))}% · {th['blur_radius']}px"
        )
        meta_lbl.add_css_class("cp-theme-card-meta")
        col.append(meta_lbl)

        btn.set_child(col)
        btn.connect("clicked", lambda _b, td=th: _apply_builtin_theme(td))
        theme_flow.append(btn)
        theme_cards.append((th, btn))

    win._pers_widgets["theme_cards"] = theme_cards

    # ------------------------------------------------------------------
    # Section 2: My Saved Custom Themes (~/.config/aero7-glass/themes/*.json)
    # ------------------------------------------------------------------
    pane.append(win._make_section_header(t("pers.sec_custom_themes")))

    custom_themes_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    pane.append(custom_themes_box)

    def _populate_custom_themes() -> None:
        _clear_box(custom_themes_box)
        custom_list = load_custom_themes()
        if not custom_list:
            empty_lbl = Gtk.Label(label=t("pers.custom_empty"), xalign=0.0)
            empty_lbl.add_css_class("cp-page-subtitle")
            empty_lbl.set_wrap(True)
            custom_themes_box.append(empty_lbl)
            return

        cflow = Gtk.FlowBox()
        cflow.set_selection_mode(Gtk.SelectionMode.NONE)
        cflow.set_homogeneous(True)
        cflow.set_min_children_per_line(2)
        cflow.set_max_children_per_line(3)
        cflow.set_column_spacing(10)
        cflow.set_row_spacing(10)
        custom_themes_box.append(cflow)

        for cth in custom_list:
            wrap = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            wrap.add_css_class("cp-custom-theme-wrap")

            apply_btn = Gtk.Button()
            apply_btn.add_css_class("cp-theme-card-btn")
            apply_btn.set_cursor_from_name("pointer")

            col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            col.set_halign(Gtk.Align.CENTER)
            wp_local = _uri_to_local_path(cth.get("wallpaper_uri", ""))
            if wp_local is not None and not _safe_is_file(wp_local):
                wp_local = None

            col.append(
                _make_theme_preview_widget(
                    cth["glass_tint_color"],
                    float(cth["glass_opacity"]),
                    wallpaper_path=wp_local,
                )
            )
            nlbl = Gtk.Label(label=cth["name"])
            nlbl.add_css_class("cp-theme-card-title")
            nlbl.set_ellipsize(Pango.EllipsizeMode.END)
            nlbl.set_max_width_chars(20)
            col.append(nlbl)

            mlbl = Gtk.Label(
                label=f"{cth['glass_tint_color']} · {int(round(cth['glass_opacity'] * 100))}% · {cth['blur_radius']}px"
            )
            mlbl.add_css_class("cp-theme-card-meta")
            col.append(mlbl)
            apply_btn.set_child(col)

            def _on_apply_custom(_b: Gtk.Button, data: dict[str, Any] = cth) -> None:
                _apply_aero_theme_settings(win, data)
                wp_uri = data.get("wallpaper_uri", "")
                if wp_uri:
                    local_p = _uri_to_local_path(wp_uri)
                    if local_p is not None and _safe_is_file(local_p):
                        set_gnome_wallpaper(local_p, data.get("picture_options") or "zoom")
                win._show_notice(t("pers.theme_applied", name=data["name"]))

            apply_btn.connect("clicked", _on_apply_custom)
            wrap.append(apply_btn)

            del_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
            del_row.set_halign(Gtk.Align.END)
            del_btn = Gtk.Button(label=t("pers.btn_delete"))
            del_btn.add_css_class("cp-mini-danger-btn")
            del_btn.set_cursor_from_name("pointer")

            def _on_delete_custom(_b: Gtk.Button, data: dict[str, Any] = cth) -> None:
                def _confirmed() -> None:
                    if delete_custom_theme(data["path"]):
                        win._show_notice(t("pers.theme_deleted", name=data["name"]))
                        _populate_custom_themes()

                show_aero7_confirm_dialog(
                    win,
                    title=t("pers.theme_delete_title"),
                    message=t("pers.theme_delete_msg", name=data["name"]),
                    on_confirm=_confirmed,
                    confirm_label=t("pers.btn_delete"),
                    cancel_label=t("pers.btn_cancel"),
                    icon_name="dialog-warning",
                    default_cancel=True,
                )

            del_btn.connect("clicked", _on_delete_custom)
            del_row.append(del_btn)
            wrap.append(del_row)
            cflow.append(wrap)

    def _on_save_theme_clicked(_btn: Gtk.Button) -> None:
        def _do_save(entered_name: str) -> None:
            ok, _path, err = save_current_custom_theme(entered_name, win.gsettings)
            if ok:
                win._show_notice(t("pers.theme_saved", name=entered_name))
                _populate_custom_themes()
            else:
                win._show_notice(t("pers.theme_save_failed", err=err))

        show_aero7_prompt_dialog(
            win,
            title=t("pers.save_title"),
            default_text=t("pers.save_default"),
            on_ok=_do_save,
            prompt_label=t("pers.save_prompt"),
            ok_label=t("pers.btn_ok"),
            cancel_label=t("pers.btn_cancel"),
            select_stem=False,
        )

    btn_save_theme.connect("clicked", _on_save_theme_clicked)
    _populate_custom_themes()

    # ------------------------------------------------------------------
    # Section 3: Desktop Background & Wallpaper Slideshow
    # ------------------------------------------------------------------
    pane.append(win._make_section_header(t("pers.sec_slideshow")))

    slide_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    slide_card.add_css_class("cp-card")
    pane.append(slide_card)

    slide_cfg = load_slideshow_config()
    slide_syncing = [False]

    # Top row: Enable switch + status pill
    en_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
    en_lbl = Gtk.Label(label=t("pers.slide_enable"), xalign=0.0)
    en_lbl.add_css_class("cp-field-val-strong")
    en_lbl.set_hexpand(True)
    en_lbl.set_wrap(True)
    en_row.append(en_lbl)

    status_pill = Gtk.Label(label=t("pers.slide_status_off"))
    status_pill.add_css_class("cp-status-pill")
    status_pill.add_css_class("offline")
    status_pill.set_valign(Gtk.Align.CENTER)
    en_row.append(status_pill)

    sw_slide = Gtk.Switch()
    sw_slide.add_css_class("cp-switch")
    sw_slide.set_valign(Gtk.Align.CENTER)
    sw_slide.set_active(bool(slide_cfg.get("enabled", False)))
    en_row.append(sw_slide)
    slide_card.append(en_row)

    def _update_slide_status_pill(code: str) -> None:
        status_pill.remove_css_class("online")
        status_pill.remove_css_class("offline")
        if code == "systemd":
            status_pill.set_text(t("pers.slide_status_systemd"))
            status_pill.add_css_class("online")
        elif code == "saved":
            status_pill.set_text(t("pers.slide_status_saved"))
            status_pill.add_css_class("online")
        else:
            status_pill.set_text(t("pers.slide_status_off"))
            status_pill.add_css_class("offline")

    def _probe_initial_status() -> None:
        st = probe_slideshow_timer_status()
        GLib.idle_add(lambda: (_update_slide_status_pill(st), False)[1])

    threading.Thread(target=_probe_initial_status, daemon=True).start()

    # Folder chips + Add Folder button
    folder_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
    fl_lbl = Gtk.Label(label=t("pers.slide_folders"), xalign=0.0)
    fl_lbl.add_css_class("cp-field-key")
    fl_lbl.set_valign(Gtk.Align.CENTER)
    folder_hdr.append(fl_lbl)

    wp_count_lbl = Gtk.Label(label="", xalign=0.0)
    wp_count_lbl.add_css_class("cp-meta-pill")
    wp_count_lbl.set_valign(Gtk.Align.CENTER)
    folder_hdr.append(wp_count_lbl)

    spacer_fl = Gtk.Box()
    spacer_fl.set_hexpand(True)
    folder_hdr.append(spacer_fl)

    btn_add_folder = Gtk.Button(label=t("pers.slide_add_folder"))
    btn_add_folder.add_css_class("aero7-win7-btn")
    folder_hdr.append(btn_add_folder)
    slide_card.append(folder_hdr)

    folders_wrap = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    slide_card.append(folders_wrap)

    # Wallpaper thumbnail strip (click any thumbnail to apply immediately)
    wp_scroll = Gtk.ScrolledWindow()
    wp_scroll.add_css_class("cp-wp-strip-scroll")
    wp_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.NEVER)
    wp_scroll.set_min_content_height(78)
    wp_strip = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    wp_strip.set_margin_top(4)
    wp_strip.set_margin_bottom(4)
    wp_strip.set_margin_start(4)
    wp_strip.set_margin_end(4)
    wp_scroll.set_child(wp_strip)
    slide_card.append(wp_scroll)

    discovered_wallpapers: list[Path] = []
    wp_strip_gen = [0]

    def _commit_slideshow(show_notice: bool = False) -> None:
        if slide_syncing[0]:
            return

        def _done(code: str) -> None:
            _update_slide_status_pill(code)
            if show_notice:
                win._show_notice(t("pers.slide_updated"))

        sync_slideshow_systemd_async(slide_cfg, on_done=_done)

    def _refresh_folders_and_wallpapers() -> None:
        wp_strip_gen[0] += 1
        cur_gen = wp_strip_gen[0]

        _clear_box(folders_wrap)
        folders = slide_cfg.get("folders", [])
        for idx, fstr in enumerate(folders):
            frow = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            frow.add_css_class("cp-folder-chip")
            ic = make_color_icon("folder-pictures", 16, "cp-cat-icon", fallback="folder")
            frow.append(ic)
            pl = Gtk.Label(label=fstr, xalign=0.0)
            pl.add_css_class("cp-field-val")
            pl.set_hexpand(True)
            pl.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
            pl.set_tooltip_text(fstr)
            frow.append(pl)

            if len(folders) > 1:
                rm_btn = Gtk.Button(label="×")
                rm_btn.add_css_class("cp-mini-danger-btn")
                rm_btn.set_tooltip_text(t("pers.slide_remove_folder"))
                rm_btn.set_cursor_from_name("pointer")

                def _remove(_b: Gtk.Button, i: int = idx) -> None:
                    cur = slide_cfg.get("folders", [])
                    if 0 <= i < len(cur) and len(cur) > 1:
                        cur.pop(i)
                        _refresh_folders_and_wallpapers()
                        _commit_slideshow(show_notice=True)

                rm_btn.connect("clicked", _remove)
                frow.append(rm_btn)
            folders_wrap.append(frow)

        folders_snapshot = list(folders)
        cur_wp_path = _uri_to_local_path(get_current_gnome_wallpaper_uri())

        def _scan_and_decode() -> None:
            wps = discover_wallpapers(folders_snapshot, limit=240)
            thumbs: list[tuple[Path, GdkPixbuf.Pixbuf]] = []
            for wp in wps[:24]:
                try:
                    pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(wp), 104, 60, False)
                    if pb is not None:
                        thumbs.append((wp, pb))
                except Exception:
                    continue

            def _apply_thumbs() -> bool:
                if wp_strip_gen[0] != cur_gen:
                    return False
                discovered_wallpapers.clear()
                discovered_wallpapers.extend(wps)
                wp_count_lbl.set_text(t("pers.slide_count", n=len(discovered_wallpapers)))
                _clear_box(wp_strip)
                if not thumbs:
                    em = Gtk.Label(label=t("pers.slide_no_wallpapers"), xalign=0.0)
                    em.add_css_class("cp-page-subtitle")
                    em.set_margin_start(6)
                    wp_strip.append(em)
                    return False

                for wp, pb in thumbs:
                    wbtn = Gtk.Button()
                    wbtn.add_css_class("cp-wp-thumb-btn")
                    wbtn.set_tooltip_text(str(wp))
                    wbtn.set_cursor_from_name("pointer")
                    if cur_wp_path is not None and wp == cur_wp_path:
                        wbtn.add_css_class("selected")
                    pic = Gtk.Picture.new_for_paintable(Gdk.Texture.new_for_pixbuf(pb))
                    pic.set_size_request(104, 60)
                    wbtn.set_child(pic)

                    def _pick_wp(_b: Gtk.Button, target_wp: Path = wp) -> None:
                        if set_gnome_wallpaper(target_wp, slide_cfg.get("picture_options") or "zoom"):
                            slide_cfg["last_wallpaper"] = str(target_wp)
                            save_slideshow_config(slide_cfg)
                            win._show_notice(t("pers.slide_wp_set", name=target_wp.name))
                            _refresh_folders_and_wallpapers()

                    wbtn.connect("clicked", _pick_wp)
                    wp_strip.append(wbtn)
                return False

            GLib.idle_add(_apply_thumbs)

        threading.Thread(target=_scan_and_decode, daemon=True).start()

    def _on_add_folder(_btn: Gtk.Button) -> None:
        fd = Gtk.FileDialog()
        fd.set_title(t("pers.slide_folder_dlg"))
        fd.set_modal(True)
        try:
            pics = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_PICTURES)
            if pics and _safe_is_dir(Path(pics)):
                fd.set_initial_folder(Gio.File.new_for_path(pics))
        except Exception:
            pass

        def _done(dialog: Gtk.FileDialog, res: Gio.AsyncResult) -> None:
            try:
                gf = dialog.select_folder_finish(res)
            except GLib.Error:
                return
            except Exception:
                return
            if gf is None or not gf.get_path():
                return
            new_dir = str(Path(gf.get_path()))
            if new_dir not in slide_cfg["folders"]:
                slide_cfg["folders"].append(new_dir)
                _refresh_folders_and_wallpapers()
                _commit_slideshow(show_notice=True)

        fd.select_folder(win, None, _done)

    btn_add_folder.connect("clicked", _on_add_folder)

    # Interval & Picture Position row
    opts_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
    int_lbl = Gtk.Label(label=t("pers.slide_interval"), xalign=0.0)
    int_lbl.add_css_class("cp-field-key")
    opts_row.append(int_lbl)

    int_labels = [t(k) for _, k in SLIDESHOW_INTERVALS]
    dd_interval = Gtk.DropDown.new_from_strings(int_labels)
    dd_interval.add_css_class("cp-dropdown")
    cur_int = int(slide_cfg.get("interval_minutes", 15))
    int_idx = 3
    for idx, (mins, _) in enumerate(SLIDESHOW_INTERVALS):
        if mins == cur_int:
            int_idx = idx
            break
    dd_interval.set_selected(int_idx)
    opts_row.append(dd_interval)

    pos_lbl = Gtk.Label(label=t("pers.slide_position"), xalign=0.0)
    pos_lbl.add_css_class("cp-field-key")
    pos_lbl.set_margin_start(12)
    opts_row.append(pos_lbl)

    pos_labels = [t(k) for _, k in PICTURE_POSITIONS]
    dd_pos = Gtk.DropDown.new_from_strings(pos_labels)
    dd_pos.add_css_class("cp-dropdown")
    cur_pos = str(slide_cfg.get("picture_options") or "zoom")
    pos_idx = 0
    for idx, (pval, _) in enumerate(PICTURE_POSITIONS):
        if pval == cur_pos:
            pos_idx = idx
            break
    dd_pos.set_selected(pos_idx)
    opts_row.append(dd_pos)
    slide_card.append(opts_row)

    # Shuffle switch + Next Wallpaper Now button
    shuf_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
    shuf_lbl = Gtk.Label(label=t("pers.slide_shuffle"), xalign=0.0)
    shuf_lbl.add_css_class("cp-field-val")
    shuf_lbl.set_hexpand(True)
    shuf_row.append(shuf_lbl)

    sw_shuffle = Gtk.Switch()
    sw_shuffle.add_css_class("cp-switch")
    sw_shuffle.set_valign(Gtk.Align.CENTER)
    sw_shuffle.set_active(bool(slide_cfg.get("shuffle", False)))
    shuf_row.append(sw_shuffle)

    btn_next_wp = Gtk.Button(label=t("pers.slide_next_now"))
    btn_next_wp.add_css_class("aero7-win7-btn")
    shuf_row.append(btn_next_wp)
    slide_card.append(shuf_row)

    def _on_slide_enabled(sw: Gtk.Switch, _pspec: Any) -> None:
        slide_cfg["enabled"] = bool(sw.get_active())
        _commit_slideshow(show_notice=True)

    def _on_interval_changed(dd: Gtk.DropDown, _pspec: Any) -> None:
        idx = dd.get_selected()
        if 0 <= idx < len(SLIDESHOW_INTERVALS):
            slide_cfg["interval_minutes"] = SLIDESHOW_INTERVALS[idx][0]
            _commit_slideshow(show_notice=True)

    def _on_pos_changed(dd: Gtk.DropDown, _pspec: Any) -> None:
        idx = dd.get_selected()
        if 0 <= idx < len(PICTURE_POSITIONS):
            pos_val = PICTURE_POSITIONS[idx][0]
            slide_cfg["picture_options"] = pos_val
            bg_gs = _load_gsettings("org.gnome.desktop.background")
            if bg_gs is not None and _schema_has_key(bg_gs, "picture-options"):
                try:
                    bg_gs.set_string("picture-options", pos_val)
                except Exception:
                    pass
            _commit_slideshow(show_notice=False)

    def _on_shuffle_changed(sw: Gtk.Switch, _pspec: Any) -> None:
        slide_cfg["shuffle"] = bool(sw.get_active())
        _commit_slideshow(show_notice=False)

    def _on_next_wp_now(_btn: Gtk.Button) -> None:
        wps = discover_wallpapers(slide_cfg.get("folders", []), limit=240)
        chosen, nxt_idx = pick_next_wallpaper(wps, slide_cfg)
        if chosen is None:
            win._show_notice(t("pers.slide_no_wallpapers"))
            return
        if set_gnome_wallpaper(chosen, slide_cfg.get("picture_options") or "zoom"):
            slide_cfg["current_index"] = nxt_idx
            slide_cfg["last_wallpaper"] = str(chosen)
            save_slideshow_config(slide_cfg)
            win._show_notice(t("pers.slide_switched", name=chosen.name))
            _refresh_folders_and_wallpapers()

    sw_slide.connect("notify::active", _on_slide_enabled)
    dd_interval.connect("notify::selected", _on_interval_changed)
    dd_pos.connect("notify::selected", _on_pos_changed)
    sw_shuffle.connect("notify::active", _on_shuffle_changed)
    btn_next_wp.connect("clicked", _on_next_wp_now)

    _refresh_folders_and_wallpapers()

    # ------------------------------------------------------------------
    # Section 4: 8 Glossy Aero7 Glass Swatches
    # ------------------------------------------------------------------
    pane.append(win._make_section_header(t("pers.sec_color")))

    hex_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    hex_lbl = Gtk.Label(label=t("pers.active_hex"), xalign=0.0)
    hex_lbl.add_css_class("cp-page-subtitle")
    hex_row.append(hex_lbl)
    hex_pill = Gtk.Label(label="#246BB2")
    hex_pill.add_css_class("cp-hex-pill")
    hex_row.append(hex_pill)
    pane.append(hex_row)
    win._pers_widgets["hex_pill"] = hex_pill

    swatch_flow = Gtk.FlowBox()
    swatch_flow.set_selection_mode(Gtk.SelectionMode.NONE)
    swatch_flow.set_homogeneous(True)
    swatch_flow.set_min_children_per_line(4)
    swatch_flow.set_max_children_per_line(4)
    swatch_flow.set_column_spacing(10)
    swatch_flow.set_row_spacing(10)
    swatch_flow.set_margin_top(4)
    pane.append(swatch_flow)

    swatch_buttons: list[tuple[str, Gtk.Button]] = []
    for sw_key, sw_hex in GLASS_SWATCHES:
        btn = Gtk.Button()
        btn.add_css_class("cp-swatch-btn")
        btn.set_tooltip_text(sw_hex)
        btn.set_sensitive(has_gs)
        btn.set_cursor_from_name("pointer")
        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        col.set_halign(Gtk.Align.CENTER)
        col.append(make_glass_swatch_tile_fn(sw_hex))
        lbl = Gtk.Label(label=t(f"swatch.{sw_key}"))
        col.append(lbl)
        btn.set_child(col)
        btn.connect("clicked", lambda _b, hx=sw_hex: win._set_glass_color(hx))
        swatch_flow.append(btn)
        swatch_buttons.append((sw_hex, btn))
    win._pers_widgets["swatches"] = swatch_buttons

    # ------------------------------------------------------------------
    # Section 5: Sliders (Shell Blur, Shell Opacity, Window Blur, Window Opacity)
    # ------------------------------------------------------------------
    pane.append(win._make_section_header(t("pers.sec_blur")))

    sliders_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    sliders_card.add_css_class("cp-card")
    pane.append(sliders_card)

    slider_defs = [
        ("blur-radius", t("pers.shell_blur"), 0.0, 64.0, 1.0, True, "px"),
        ("glass-opacity", t("pers.glass_opacity"), 0.12, 0.85, 0.01, False, "%"),
        ("window-blur-radius", t("pers.win_blur"), 0.0, 48.0, 1.0, True, "px"),
        ("window-glass-opacity", t("pers.win_opacity"), 0.10, 0.75, 0.01, False, "%"),
    ]
    slider_map: dict[str, tuple[Gtk.Scale, Gtk.Label, bool, str]] = {}
    for key, label, lo, hi, step, is_int, unit in slider_defs:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        kl = Gtk.Label(label=label, xalign=0.0)
        kl.add_css_class("cp-field-key")
        row.append(kl)

        sc = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, lo, hi, step)
        sc.add_css_class("cp-slider")
        sc.set_draw_value(False)
        sc.set_digits(0 if is_int else 2)
        sc.set_hexpand(True)
        sc.set_sensitive(has_gs)
        row.append(sc)

        vl = Gtk.Label(label="", xalign=1.0)
        vl.add_css_class("cp-slider-val")
        row.append(vl)

        def _on_val(
            scale: Gtk.Scale,
            k: str = key,
            val_lbl: Gtk.Label = vl,
            as_int: bool = is_int,
            u: str = unit,
        ) -> None:
            v = scale.get_value()
            if as_int:
                iv = int(round(v))
                val_lbl.set_text(f"{iv} {u}")
                if not win._syncing and win.gsettings is not None:
                    try:
                        win.gsettings.set_int(k, iv)
                    except Exception:
                        pass
            else:
                val_lbl.set_text(f"{int(round(v * 100))}%")
                if not win._syncing and win.gsettings is not None:
                    try:
                        win.gsettings.set_double(k, round(v, 2))
                    except Exception:
                        pass

        sc.connect("value-changed", _on_val)
        sliders_card.append(row)
        slider_map[key] = (sc, vl, is_int, unit)
    win._pers_widgets["sliders"] = slider_map

    # ------------------------------------------------------------------
    # Section 6: Aero7 Visual Effects Toggles & Actions
    # ------------------------------------------------------------------
    pane.append(win._make_section_header(t("pers.sec_effects")))

    fx_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    fx_card.add_css_class("cp-card")
    pane.append(fx_card)

    toggle_defs = [
        ("enable-aero-peek", t("pers.aero_peek")),
        ("enable-flip3d", t("pers.flip3d")),
        ("enable-hot-track-glow", t("pers.hot_track")),
        ("enable-window-glass", t("pers.win_glass")),
    ]
    toggle_map: dict[str, Gtk.Switch] = {}
    for key, label in toggle_defs:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        lbl = Gtk.Label(label=label, xalign=0.0)
        lbl.add_css_class("cp-field-val")
        lbl.set_hexpand(True)
        lbl.set_wrap(True)
        row.append(lbl)

        sw = Gtk.Switch()
        sw.add_css_class("cp-switch")
        sw.set_valign(Gtk.Align.CENTER)
        sw.set_sensitive(has_gs)

        def _on_sw(switch: Gtk.Switch, _pspec: Any, k: str = key) -> None:
            if win._syncing or win.gsettings is None:
                return
            try:
                win.gsettings.set_boolean(k, switch.get_active())
            except Exception:
                pass

        sw.connect("notify::active", _on_sw)
        row.append(sw)
        fx_card.append(row)
        toggle_map[key] = sw
    win._pers_widgets["toggles"] = toggle_map

    act_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    act_row.set_margin_top(10)
    act_row.set_halign(Gtk.Align.END)

    btn_reset = Gtk.Button(label=t("pers.btn_reset"))
    btn_reset.add_css_class("aero7-win7-btn")
    btn_reset.set_sensitive(has_gs)
    btn_reset.connect("clicked", win._reset_personalization_defaults)
    act_row.append(btn_reset)

    btn_full = Gtk.Button(label=t("pers.btn_full"))
    btn_full.add_css_class("aero7-win7-btn")
    btn_full.add_css_class("primary")
    btn_full.connect("clicked", lambda _b: win._dispatch_action(("app", "aero7-prefs")))
    act_row.append(btn_full)
    pane.append(act_row)

    sync_personalization_from_gsettings(win)


# ---------------------------------------------------------------------------
# Sub-Page C (M3.4): Fonts Management (Async fc-list + Live Preview + GSettings)
# ---------------------------------------------------------------------------

def rebuild_fonts_page(win: Any, force_rescan: bool = False) -> None:
    """
    Build the authentic Windows 7 Fonts Management sub-page:
      - Live GNOME interface font, monospace font, font sizes, antialiasing & hinting
      - Asynchronous fc-list family browser with Segoe UI / Selawik / Consolas / Noto Sans pinned
      - Instant keyword filter + category tabs
      - Multi-size live PangoCairo preview canvas (10/12/16/22/30 pt)
    """
    container = win._page_containers["fonts"]
    _clear_box(container)
    t = win.i18n.t
    iface_gs = _load_gsettings("org.gnome.desktop.interface")
    has_iface = iface_gs is not None

    gen = getattr(win, "_font_page_gen", 0) + 1
    win._font_page_gen = gen

    if force_rescan:
        win._font_cache = None

    shell, pane = win._make_subpage_shell(
        "fonts",
        primary_links=[
            (t("app.fonts"), lambda: None, True),
            (t("app.personalization"), lambda: win.navigate("personalization"), False),
            (t("app.display"), lambda: win.navigate("display"), False),
            (t("fnt.btn_refresh"), lambda: rebuild_fonts_page(win, force_rescan=True), False),
        ],
        see_also_links=[
            (t("app.region"), lambda: win.navigate("region")),
            (t("app.system"), lambda: win.navigate("system")),
        ],
    )
    container.append(shell)

    title = Gtk.Label(label=t("fnt.title"), xalign=0.0)
    title.add_css_class("cp-page-title")
    pane.append(title)

    sub = Gtk.Label(label=t("fnt.subtitle"), xalign=0.0)
    sub.add_css_class("cp-page-subtitle")
    sub.set_wrap(True)
    pane.append(sub)

    if not has_iface:
        warn = Gtk.Label(label=t("fnt.iface_missing"), xalign=0.0)
        warn.add_css_class("cp-notice-bar")
        warn.set_wrap(True)
        pane.append(warn)

    # Read current GNOME font settings
    cur_ui_raw = "Segoe UI 10"
    cur_mono_raw = "Consolas 10"
    cur_aa = "rgba"
    cur_hint = "slight"
    if iface_gs is not None:
        try:
            if _schema_has_key(iface_gs, "font-name"):
                cur_ui_raw = iface_gs.get_string("font-name") or cur_ui_raw
            if _schema_has_key(iface_gs, "monospace-font-name"):
                cur_mono_raw = iface_gs.get_string("monospace-font-name") or cur_mono_raw
            if _schema_has_key(iface_gs, "font-antialiasing"):
                cur_aa = iface_gs.get_string("font-antialiasing") or cur_aa
            if _schema_has_key(iface_gs, "font-hinting"):
                cur_hint = iface_gs.get_string("font-hinting") or cur_hint
        except Exception:
            pass

    ui_fam, ui_size = parse_font_desc(cur_ui_raw, "Sans", 10)
    mono_fam, mono_size = parse_font_desc(cur_mono_raw, "Monospace", 10)

    font_state: dict[str, Any] = {
        "all_fonts": [],
        "tab": "all",
        "query": "",
        "family": ui_fam,
        "sample_text": t("fnt.sample_default"),
        "ui_fam": ui_fam,
        "ui_size": ui_size,
        "mono_fam": mono_fam,
        "mono_size": mono_size,
        "syncing": False,
    }

    # ------------------------------------------------------------------
    # Section 1: Desktop Font & ClearType Rendering Settings
    # ------------------------------------------------------------------
    pane.append(win._make_section_header(t("fnt.sec_settings")))

    set_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    set_card.add_css_class("cp-card")
    pane.append(set_card)

    # Row 1: Interface Font Live DropDown + Size SpinButton
    ui_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
    ui_kl = Gtk.Label(label=t("fnt.ui_font"), xalign=0.0)
    ui_kl.add_css_class("cp-field-key")
    ui_row.append(ui_kl)

    ui_choices: list[str] = [ui_fam]
    dd_ui_font = Gtk.DropDown.new_from_strings(ui_choices)
    dd_ui_font.add_css_class("cp-dropdown")
    dd_ui_font.set_enable_search(True)
    dd_ui_font.set_hexpand(True)
    dd_ui_font.set_sensitive(has_iface)
    dd_ui_font.set_selected(0)
    ui_row.append(dd_ui_font)

    ui_spin = Gtk.SpinButton.new_with_range(7, 24, 1)
    ui_spin.set_value(float(ui_size))
    ui_spin.set_sensitive(has_iface)
    ui_row.append(ui_spin)

    ui_pt_lbl = Gtk.Label(label=t("fnt.size_pt"))
    ui_pt_lbl.add_css_class("cp-page-subtitle")
    ui_row.append(ui_pt_lbl)
    set_card.append(ui_row)

    # Row 2: Monospace Font Live DropDown + Size SpinButton
    mono_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
    mono_kl = Gtk.Label(label=t("fnt.mono_font"), xalign=0.0)
    mono_kl.add_css_class("cp-field-key")
    mono_row.append(mono_kl)

    mono_choices: list[str] = [mono_fam]
    dd_mono_font = Gtk.DropDown.new_from_strings(mono_choices)
    dd_mono_font.add_css_class("cp-dropdown")
    dd_mono_font.set_enable_search(True)
    dd_mono_font.set_hexpand(True)
    dd_mono_font.set_sensitive(has_iface)
    dd_mono_font.set_selected(0)
    mono_row.append(dd_mono_font)

    mono_spin = Gtk.SpinButton.new_with_range(7, 24, 1)
    mono_spin.set_value(float(mono_size))
    mono_spin.set_sensitive(has_iface)
    mono_row.append(mono_spin)

    mono_pt_lbl = Gtk.Label(label=t("fnt.size_pt"))
    mono_pt_lbl.add_css_class("cp-page-subtitle")
    mono_row.append(mono_pt_lbl)
    set_card.append(mono_row)

    # Row 3: Antialiasing & Hinting DropDowns
    rend_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
    aa_kl = Gtk.Label(label=t("fnt.antialias"), xalign=0.0)
    aa_kl.add_css_class("cp-field-key")
    rend_row.append(aa_kl)

    dd_aa = Gtk.DropDown.new_from_strings([t(k) for _, k in FONT_ANTIALIAS_OPTIONS])
    dd_aa.add_css_class("cp-dropdown")
    dd_aa.set_sensitive(has_iface)
    aa_idx = 0
    for idx, (val, _) in enumerate(FONT_ANTIALIAS_OPTIONS):
        if val == cur_aa:
            aa_idx = idx
            break
    dd_aa.set_selected(aa_idx)
    rend_row.append(dd_aa)

    hint_kl = Gtk.Label(label=t("fnt.hinting"), xalign=0.0)
    hint_kl.add_css_class("cp-field-key")
    hint_kl.set_margin_start(8)
    rend_row.append(hint_kl)

    dd_hint = Gtk.DropDown.new_from_strings([t(k) for _, k in FONT_HINTING_OPTIONS])
    dd_hint.add_css_class("cp-dropdown")
    dd_hint.set_sensitive(has_iface)
    hint_idx = 1
    for idx, (val, _) in enumerate(FONT_HINTING_OPTIONS):
        if val == cur_hint:
            hint_idx = idx
            break
    dd_hint.set_selected(hint_idx)
    rend_row.append(dd_hint)
    set_card.append(rend_row)

    # Row 4: Quick Restore Aero7 Recommended Fonts
    preset_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    preset_row.set_halign(Gtk.Align.END)
    btn_recommended = Gtk.Button(label=t("fnt.btn_recommended"))
    btn_recommended.add_css_class("aero7-win7-btn")
    btn_recommended.set_sensitive(has_iface)
    preset_row.append(btn_recommended)
    set_card.append(preset_row)

    def _sync_font_dropdowns(fonts_list: list[dict[str, Any]]) -> None:
        ui_names: list[str] = []
        mono_names: list[str] = []
        seen_ui: set[str] = set()
        seen_mono: set[str] = set()

        def _add(target: list[str], seen: set[str], fam: str) -> None:
            k = fam.lower()
            if fam and k not in seen:
                seen.add(k)
                target.append(fam)

        _add(ui_names, seen_ui, font_state["ui_fam"])
        for rec in fonts_list:
            _add(ui_names, seen_ui, rec["family"])

        _add(mono_names, seen_mono, font_state["mono_fam"])
        for rec in fonts_list:
            if rec["is_monospace"] or rec["family"].lower() == "consolas":
                _add(mono_names, seen_mono, rec["family"])
        if len(mono_names) == 1:
            for rec in fonts_list[:20]:
                _add(mono_names, seen_mono, rec["family"])

        ui_choices.clear()
        ui_choices.extend(ui_names)
        mono_choices.clear()
        mono_choices.extend(mono_names)

        prev = font_state["syncing"]
        font_state["syncing"] = True
        try:
            dd_ui_font.set_model(Gtk.StringList.new(ui_choices))
            dd_mono_font.set_model(Gtk.StringList.new(mono_choices))
            ui_idx = next(
                (i for i, n in enumerate(ui_choices) if n.lower() == font_state["ui_fam"].lower()),
                0,
            )
            mono_idx = next(
                (i for i, n in enumerate(mono_choices) if n.lower() == font_state["mono_fam"].lower()),
                0,
            )
            dd_ui_font.set_selected(ui_idx)
            dd_mono_font.set_selected(mono_idx)
        finally:
            font_state["syncing"] = prev

    def _write_ui_font(fam: str, size_pt: int, notify: bool = True) -> None:
        font_state["ui_fam"] = fam
        font_state["ui_size"] = size_pt
        desc_str = format_font_desc(fam, size_pt)
        prev = font_state["syncing"]
        font_state["syncing"] = True
        try:
            if all(n.lower() != fam.lower() for n in ui_choices):
                ui_choices.insert(0, fam)
                dd_ui_font.set_model(Gtk.StringList.new(ui_choices))
            idx = next((i for i, n in enumerate(ui_choices) if n.lower() == fam.lower()), 0)
            dd_ui_font.set_selected(idx)
        finally:
            font_state["syncing"] = prev
        if iface_gs is not None and _schema_has_key(iface_gs, "font-name"):
            try:
                iface_gs.set_string("font-name", desc_str)
            except Exception:
                pass
        if notify:
            win._show_notice(t("fnt.applied_ui", font=desc_str))

    def _write_mono_font(fam: str, size_pt: int, notify: bool = True) -> None:
        font_state["mono_fam"] = fam
        font_state["mono_size"] = size_pt
        desc_str = format_font_desc(fam, size_pt)
        prev = font_state["syncing"]
        font_state["syncing"] = True
        try:
            if all(n.lower() != fam.lower() for n in mono_choices):
                mono_choices.insert(0, fam)
                dd_mono_font.set_model(Gtk.StringList.new(mono_choices))
            idx = next((i for i, n in enumerate(mono_choices) if n.lower() == fam.lower()), 0)
            dd_mono_font.set_selected(idx)
        finally:
            font_state["syncing"] = prev
        if iface_gs is not None and _schema_has_key(iface_gs, "monospace-font-name"):
            try:
                iface_gs.set_string("monospace-font-name", desc_str)
            except Exception:
                pass
        if notify:
            win._show_notice(t("fnt.applied_mono", font=desc_str))

    def _on_ui_font_dd_changed(dd: Gtk.DropDown, _pspec: Any) -> None:
        if font_state["syncing"]:
            return
        idx = dd.get_selected()
        if 0 <= idx < len(ui_choices):
            fam = ui_choices[idx]
            _write_ui_font(fam, ui_spin.get_value_as_int(), notify=True)
            font_state["family"] = fam
            specimen_da.queue_draw()

    def _on_mono_font_dd_changed(dd: Gtk.DropDown, _pspec: Any) -> None:
        if font_state["syncing"]:
            return
        idx = dd.get_selected()
        if 0 <= idx < len(mono_choices):
            fam = mono_choices[idx]
            _write_mono_font(fam, mono_spin.get_value_as_int(), notify=True)
            font_state["family"] = fam
            specimen_da.queue_draw()

    def _on_ui_size_changed(sb: Gtk.SpinButton) -> None:
        if font_state["syncing"]:
            return
        _write_ui_font(font_state["ui_fam"], sb.get_value_as_int(), notify=False)

    def _on_mono_size_changed(sb: Gtk.SpinButton) -> None:
        if font_state["syncing"]:
            return
        _write_mono_font(font_state["mono_fam"], sb.get_value_as_int(), notify=False)

    def _on_aa_changed(dd: Gtk.DropDown, _pspec: Any) -> None:
        if font_state["syncing"] or iface_gs is None:
            return
        idx = dd.get_selected()
        if 0 <= idx < len(FONT_ANTIALIAS_OPTIONS) and _schema_has_key(iface_gs, "font-antialiasing"):
            try:
                iface_gs.set_string("font-antialiasing", FONT_ANTIALIAS_OPTIONS[idx][0])
            except Exception:
                pass

    def _on_hint_changed(dd: Gtk.DropDown, _pspec: Any) -> None:
        if font_state["syncing"] or iface_gs is None:
            return
        idx = dd.get_selected()
        if 0 <= idx < len(FONT_HINTING_OPTIONS) and _schema_has_key(iface_gs, "font-hinting"):
            try:
                iface_gs.set_string("font-hinting", FONT_HINTING_OPTIONS[idx][0])
            except Exception:
                pass

    def _on_restore_recommended(_btn: Gtk.Button) -> None:
        installed_map = {f["family"].lower(): f["family"] for f in font_state["all_fonts"]}
        chosen_ui = (
            installed_map.get("segoe ui")
            or installed_map.get("selawik")
            or installed_map.get("noto sans")
            or "Sans"
        )
        chosen_mono = (
            installed_map.get("consolas")
            or installed_map.get("noto sans mono")
            or "Monospace"
        )
        font_state["syncing"] = True
        try:
            ui_spin.set_value(10.0)
            mono_spin.set_value(10.0)
            dd_aa.set_selected(0)    # rgba
            dd_hint.set_selected(1)  # slight
        finally:
            font_state["syncing"] = False

        _write_ui_font(chosen_ui, 10, notify=False)
        _write_mono_font(chosen_mono, 10, notify=False)
        if iface_gs is not None:
            try:
                if _schema_has_key(iface_gs, "font-antialiasing"):
                    iface_gs.set_string("font-antialiasing", "rgba")
                if _schema_has_key(iface_gs, "font-hinting"):
                    iface_gs.set_string("font-hinting", "slight")
            except Exception:
                pass
        win._show_notice(
            t(
                "fnt.applied_preset",
                ui=format_font_desc(chosen_ui, 10),
                mono=format_font_desc(chosen_mono, 10),
            )
        )

    dd_ui_font.connect("notify::selected", _on_ui_font_dd_changed)
    dd_mono_font.connect("notify::selected", _on_mono_font_dd_changed)
    ui_spin.connect("value-changed", _on_ui_size_changed)
    mono_spin.connect("value-changed", _on_mono_size_changed)
    dd_aa.connect("notify::selected", _on_aa_changed)
    dd_hint.connect("notify::selected", _on_hint_changed)
    btn_recommended.connect("clicked", _on_restore_recommended)

    # ------------------------------------------------------------------
    # Section 2: Live Multi-Size Preview Canvas (PangoCairo)
    # ------------------------------------------------------------------
    pane.append(win._make_section_header(t("fnt.sec_preview")))

    prev_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    prev_card.add_css_class("cp-card")
    pane.append(prev_card)

    sample_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
    slbl = Gtk.Label(label=t("fnt.sample_label"), xalign=0.0)
    slbl.add_css_class("cp-field-key")
    sample_row.append(slbl)

    sample_entry = Gtk.Entry()
    sample_entry.add_css_class("cp-inline-filter")
    sample_entry.set_hexpand(True)
    sample_entry.set_text(font_state["sample_text"])
    sample_row.append(sample_entry)
    prev_card.append(sample_row)

    canvas_frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    canvas_frame.add_css_class("cp-font-canvas-frame")
    specimen_da = _make_font_specimen_canvas(font_state)
    canvas_frame.append(specimen_da)
    prev_card.append(canvas_frame)

    prev_meta_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    file_lbl = Gtk.Label(label="", xalign=0.0)
    file_lbl.add_css_class("cp-event-id")
    file_lbl.set_hexpand(True)
    file_lbl.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
    prev_meta_row.append(file_lbl)

    btn_set_ui = Gtk.Button(label=t("fnt.btn_set_ui"))
    btn_set_ui.add_css_class("aero7-win7-btn")
    btn_set_ui.add_css_class("primary")
    btn_set_ui.set_sensitive(has_iface)
    prev_meta_row.append(btn_set_ui)

    btn_set_mono = Gtk.Button(label=t("fnt.btn_set_mono"))
    btn_set_mono.add_css_class("aero7-win7-btn")
    btn_set_mono.set_sensitive(has_iface)
    prev_meta_row.append(btn_set_mono)
    prev_card.append(prev_meta_row)

    def _on_sample_changed(ent: Gtk.Entry) -> None:
        font_state["sample_text"] = ent.get_text() or t("fnt.sample_default")
        specimen_da.queue_draw()

    sample_entry.connect("changed", _on_sample_changed)
    btn_set_ui.connect(
        "clicked",
        lambda _b: _write_ui_font(font_state["family"], ui_spin.get_value_as_int(), notify=True),
    )
    btn_set_mono.connect(
        "clicked",
        lambda _b: _write_mono_font(font_state["family"], mono_spin.get_value_as_int(), notify=True),
    )

    # ------------------------------------------------------------------
    # Section 3: Installed System Font Families Browser (Async fc-list)
    # ------------------------------------------------------------------
    pane.append(win._make_section_header(t("fnt.sec_browser")))

    bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    bar.add_css_class("cp-sub-toolbar")
    pane.append(bar)

    filter_entry = Gtk.Entry()
    filter_entry.add_css_class("cp-inline-filter")
    filter_entry.set_placeholder_text(t("fnt.filter_placeholder"))
    filter_entry.set_hexpand(True)
    bar.append(filter_entry)

    tab_buttons: list[tuple[str, Gtk.Button]] = []
    for tab_id, tab_key in (
        ("all", "fnt.tab_all"),
        ("pinned", "fnt.tab_pinned"),
        ("mono", "fnt.tab_mono"),
    ):
        tb = Gtk.Button(label=t(tab_key))
        tb.add_css_class("cp-size-btn")
        tb.set_cursor_from_name("pointer")
        if tab_id == "all":
            tb.add_css_class("selected")
        bar.append(tb)
        tab_buttons.append((tab_id, tb))

    count_lbl = Gtk.Label(label=t("fnt.loading"), xalign=0.0)
    count_lbl.add_css_class("cp-page-subtitle")
    pane.append(count_lbl)

    list_frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    list_frame.add_css_class("cp-pkg-frame")
    pane.append(list_frame)

    list_scroll = Gtk.ScrolledWindow()
    list_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    list_scroll.set_min_content_height(240)
    list_scroll.set_max_content_height(320)
    list_scroll.set_hexpand(True)
    list_frame.append(list_scroll)

    font_listbox = Gtk.ListBox()
    font_listbox.add_css_class("cp-font-listbox")
    font_listbox.set_selection_mode(Gtk.SelectionMode.SINGLE)
    list_scroll.set_child(font_listbox)

    row_meta_map: dict[Gtk.ListBoxRow, dict[str, Any]] = {}

    def _select_font_record(rec: dict[str, Any]) -> None:
        font_state["family"] = rec["family"]
        sf = rec.get("sample_file", "")
        file_lbl.set_text(f"{t('fnt.file_label')} {sf}" if sf else "")
        specimen_da.queue_draw()

    def _on_row_selected(_lb: Gtk.ListBox, row: Gtk.ListBoxRow | None) -> None:
        if row is None:
            return
        rec = row_meta_map.get(row)
        if rec is not None:
            _select_font_record(rec)

    font_listbox.connect("row-selected", _on_row_selected)

    def _render_font_rows() -> None:
        _clear_listbox(font_listbox)
        row_meta_map.clear()

        all_fonts: list[dict[str, Any]] = font_state["all_fonts"]
        ql = font_state["query"].strip().lower()
        tab = font_state["tab"]

        filtered: list[dict[str, Any]] = []
        for rec in all_fonts:
            if tab == "pinned" and not rec["is_pinned"]:
                continue
            if tab == "mono" and not rec["is_monospace"]:
                continue
            if ql:
                hay = (rec["family"] + " " + " ".join(rec["styles"])).lower()
                if ql not in hay:
                    continue
            filtered.append(rec)

        count_lbl.set_text(t("fnt.count", shown=len(filtered), total=len(all_fonts)))

        if not filtered:
            row = Gtk.ListBoxRow()
            row.set_selectable(False)
            em = Gtk.Label(label=t("fnt.empty", q=font_state["query"] or tab), xalign=0.0)
            em.add_css_class("cp-page-subtitle")
            em.set_margin_top(12)
            em.set_margin_bottom(12)
            em.set_margin_start(12)
            row.set_child(em)
            font_listbox.append(row)
            return

        selected_row: Gtk.ListBoxRow | None = None
        active_fam_low = font_state["family"].lower()

        for rec in filtered:
            row = Gtk.ListBoxRow()
            row.add_css_class("cp-font-row")
            if rec["is_pinned"]:
                row.add_css_class("pinned")

            hbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            hbox.set_margin_top(5)
            hbox.set_margin_bottom(5)
            hbox.set_margin_start(10)
            hbox.set_margin_end(10)

            name_lbl = Gtk.Label(label=rec["family"], xalign=0.0)
            name_lbl.add_css_class("cp-font-name")
            name_lbl.set_hexpand(True)
            name_lbl.set_ellipsize(Pango.EllipsizeMode.END)
            try:
                attrs = Pango.AttrList()
                attrs.insert(Pango.attr_family_new(rec["family"]))
                name_lbl.set_attributes(attrs)
            except Exception:
                pass
            hbox.append(name_lbl)

            if rec["is_pinned"]:
                pin_badge = Gtk.Label(label=f"★ {t('fnt.badge_pinned')}")
                pin_badge.add_css_class("cp-font-pin-badge")
                pin_badge.set_valign(Gtk.Align.CENTER)
                hbox.append(pin_badge)

            if rec["is_monospace"]:
                mono_badge = Gtk.Label(label=t("fnt.badge_mono"))
                mono_badge.add_css_class("cp-source-tag")
                mono_badge.set_valign(Gtk.Align.CENTER)
                hbox.append(mono_badge)

            st_lbl = Gtk.Label(label=t("fnt.styles_count", n=rec["style_count"]))
            st_lbl.add_css_class("cp-meta-pill")
            st_lbl.set_valign(Gtk.Align.CENTER)
            hbox.append(st_lbl)

            row.set_child(hbox)
            font_listbox.append(row)
            row_meta_map[row] = rec

            if rec["family"].lower() == active_fam_low and selected_row is None:
                selected_row = row

        if selected_row is None:
            first = font_listbox.get_row_at_index(0)
            if first is not None and first in row_meta_map:
                selected_row = first
        if selected_row is not None:
            font_listbox.select_row(selected_row)

    def _on_tab_clicked(tid: str) -> None:
        font_state["tab"] = tid
        for k, b in tab_buttons:
            if k == tid:
                b.add_css_class("selected")
            else:
                b.remove_css_class("selected")
        _render_font_rows()

    for tid, tb in tab_buttons:
        tb.connect("clicked", lambda _b, k=tid: _on_tab_clicked(k))

    def _on_filter_changed(ent: Gtk.Entry) -> None:
        font_state["query"] = ent.get_text()
        _render_font_rows()

    filter_entry.connect("changed", _on_filter_changed)

    def _apply_loaded_fonts(fonts_list: list[dict[str, Any]]) -> bool:
        if getattr(win, "_font_page_gen", 0) != gen:
            return False
        if not fonts_list:
            fonts_list = collect_pango_fallback_fonts(win)
        win._font_cache = fonts_list
        font_state["all_fonts"] = fonts_list
        _sync_font_dropdowns(fonts_list)
        _render_font_rows()
        return False

    cached = getattr(win, "_font_cache", None)
    if isinstance(cached, list) and cached:
        font_state["all_fonts"] = cached
        _sync_font_dropdowns(cached)
        _render_font_rows()
    else:
        def _scan_worker() -> None:
            data = collect_system_fonts()
            GLib.idle_add(_apply_loaded_fonts, data)

        threading.Thread(target=_scan_worker, daemon=True).start()
