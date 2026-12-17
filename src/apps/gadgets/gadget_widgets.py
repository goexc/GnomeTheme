#!/usr/bin/env python3
"""
Aero7 Desktop Gadgets - Museum-Grade Cairo Glass Widgets & Floating Windows

Provides:
  - GADGET_STRINGS: 5-language (en, zh-CN, zh-TW, ja, ko) localization dictionary
  - SystemMetricsReader: real-time /proc/stat CPU % + /proc/meminfo RAM % poller
  - StickyNotesStore: atomic JSON persistence for ~/.config/aero7-sticky-notes.json
  - ClockGadget: 156x156 analog clock with 4 switchable classic Win7 faces
  - CpuMeterGadget: 166x138 iconic Win7 dual-dial speedometer with 3 housing styles
  - CalendarGadget: 156x160 compact crimson tear-off / 226x184 full monthly grid
  - StickyNoteGadget: 204x204 translucent 6-color pastel sticky note with auto-save
  - SlideShowGadget: 176x146 Win7 frosted glass photo frame with smooth fade & options
  - FloatingGadgetWindow: frameless transparent Wayland-draggable gadget host
    with iconic Win7 hover side mini-toolbar pill and [aero7-gadget-float] title tag
"""

from __future__ import annotations

import calendar
import datetime
import io
import json
import math
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any, Callable

try:
    from zoneinfo import ZoneInfo, available_timezones
except ImportError:  # pragma: no cover
    ZoneInfo = None  # type: ignore[assignment,misc]
    available_timezones = None  # type: ignore[assignment]

import cairo
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Gio", "2.0")
gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")

from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk, Pango, PangoCairo  # noqa: E402

_GADGETS_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_GADGETS_HERE.parent))
sys.path.insert(0, str(_GADGETS_HERE))
from common.aero7_pixbuf import pixbuf_to_cairo_surface  # noqa: E402
from common.aero7_dwm_bridge import (  # noqa: E402
    AeroDwmWindowController,
    DWM_FLAG_ALWAYS_ON_TOP,
    DWM_FLAG_DISABLE_PEEK,
    DWM_FLAG_SKIP_TASKBAR,
    build_window_flags,
)
from common.aero7_window import (  # noqa: E402
    Aero7DialogWindow,
    BaseI18n,
    Win32MenuPopover,
    ensure_aero7_css,
    select_folder_dialog,
)
try:
    from common.aero7_file_dialog import open_file_dialog  # noqa: E402
except Exception:
    open_file_dialog = None  # type: ignore[assignment]
from gadgets_core import (  # noqa: E402
    CLOCK_FACE_COUNT,
    CPU_STYLE_COUNT,
    CURRENCY_ORDER,
    DEFAULT_CURRENCY_RATES,
    DEFAULT_FEED_HEADLINES,
    DEFAULT_PUZZLE_PRESET,
    DEFAULT_SLIDESHOW_INTERVAL,
    DEFAULT_WEATHER_FORECAST,
    DEFAULT_WEATHER_PRESETS,
    GADGETS_CONFIG_PATH,
    PUZZLE_PRESETS,
    SLIDESHOW_INTERVALS,
    STICKY_NOTES_PATH,
    VALID_PUZZLE_PRESETS,
    GadgetsConfig,
    PicturePuzzleState,
    SlideShowDeck,
    compute_puzzle_tile_crop,
    convert_currency,
    default_dwm_portal_socket,
    default_pictures_dir,
    dwm_portal_get_window_geometry,
    dwm_portal_move_window,
    format_currency_amount,
    format_weather_temp,
    load_json_safe,
    normalize_slideshow_interval,
    parse_rss_feed_xml,
    resolve_slideshow_dir,
    save_json_atomic,
    scan_image_folder,
    should_enable_dwm_blur_behind,
    snap_gadget_position,
)

GADGET_OPACITY_LEVELS: tuple[int, ...] = (20, 40, 60, 80, 100)
GADGETS_APP_ID = "org.aero7.Gadgets"

SHELL_BRIDGE_BUS_NAME = "org.gnome.Shell"
SHELL_BRIDGE_ALT_BUS_NAME = "org.aero7.ShellBridge"
SHELL_BRIDGE_OBJECT_PATH = "/org/aero7/ShellBridge"
SHELL_BRIDGE_INTERFACE = "org.aero7.ShellBridge"

CURATED_CLOCK_TIMEZONES: tuple[str, ...] = (
    "UTC",
    "America/Los_Angeles",
    "America/Denver",
    "America/Chicago",
    "America/New_York",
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
    "Asia/Taipei",
    "Asia/Tokyo",
    "Asia/Seoul",
    "Australia/Sydney",
    "Pacific/Auckland",
)

GADGETS_DIR = _GADGETS_HERE
GADGETS_CSS_PATH = GADGETS_DIR / "gadgets.css"

FLOAT_TITLE_TAG = "[aero7-gadget-float]"

STICKY_COLOR_ORDER = ["yellow", "blue", "green", "pink", "purple", "white"]

STICKY_PALETTES: dict[str, dict[str, str]] = {
    "yellow": {
        "top": "#fff9a6",
        "bot": "#fce973",
        "hdr_top": "#f7e970",
        "hdr_bot": "#ebd852",
        "border": "#cfb938",
        "ink": "#2b2410",
        "swatch": "#f8e468",
    },
    "blue": {
        "top": "#d4eeff",
        "bot": "#b4dcff",
        "hdr_top": "#b0dcfb",
        "hdr_bot": "#92c8f2",
        "border": "#6da6d4",
        "ink": "#102438",
        "swatch": "#9bd2fc",
    },
    "green": {
        "top": "#def8c6",
        "bot": "#c2ed9e",
        "hdr_top": "#beea98",
        "hdr_bot": "#a2dc76",
        "border": "#7cb854",
        "ink": "#172e10",
        "swatch": "#b4e88c",
    },
    "pink": {
        "top": "#ffd8e9",
        "bot": "#ffbdd9",
        "hdr_top": "#fcbed8",
        "hdr_bot": "#f0a0c2",
        "border": "#d478a0",
        "ink": "#381224",
        "swatch": "#f9b4d2",
    },
    "purple": {
        "top": "#eadcff",
        "bot": "#d5beff",
        "hdr_top": "#d6befe",
        "hdr_bot": "#c0a0f4",
        "border": "#9a78d4",
        "ink": "#24143c",
        "swatch": "#ceb2fc",
    },
    "white": {
        "top": "#fcfdfe",
        "bot": "#eef1f6",
        "hdr_top": "#eef1f6",
        "hdr_bot": "#dde3ec",
        "border": "#b4bcc8",
        "ink": "#1e2630",
        "swatch": "#f0f3f7",
    },
}

# ---------------------------------------------------------------------------
# 5-Language Localization Dictionary (en, zh-CN, zh-TW, ja, ko)
# ---------------------------------------------------------------------------

GADGET_STRINGS: dict[str, dict[str, str]] = {
    "en": {
        "gallery.title": "Desktop Gadgets",
        "gallery.add": "Add",
        "gallery.focus": "Show",
        "gallery.launch_all": "Launch All",
        "gallery.showcase": "Showcase Strip",
        "gallery.close_all": "Close All",
        "gallery.search_placeholder": "Search gadgets",
        "gallery.page_indicator": "Page {cur} of {total}",
        "gallery.prev_page": "Previous page",
        "gallery.next_page": "Next page",
        "gallery.show_details": "Show details",
        "gallery.hide_details": "Hide details",
        "gallery.more_actions": "More options",
        "gallery.clear_search": "Clear search",
        "gallery.running": "Active",
        "gallery.empty_search": "No gadgets match your search.",
        "gallery.vendor": "Aero7 Ultimate · Native Cairo Glass",
        "gallery.hint": "Double-click a gadget or click Add to place it on your desktop.",
        "gallery.showcase_title": "Aero7 Gadget Strip",
        "gallery.autostart": "Restore desktop gadgets automatically at login",
        "gallery.autostart_tip": "Automatically restore active floating gadgets when you sign in to GNOME",
        "gadget.clock.name": "Clock",
        "gadget.clock.desc": "Classic Windows 7 analog timepiece with 8 switchable faces, time zones, and sweep seconds.",
        "gadget.clock.kw": "clock time watch analog seconds face timezone",
        "gadget.cpumeter.name": "CPU Meter",
        "gadget.cpumeter.desc": "Retro Windows 7 dual-dial speedometer displaying live CPU and memory utilization.",
        "gadget.cpumeter.kw": "cpu ram memory monitor meter performance speedometer",
        "gadget.calendar.name": "Calendar",
        "gadget.calendar.desc": "Glossy crimson tear-off desk calendar. Click the page corner or double-click to expand monthly view.",
        "gadget.calendar.kw": "calendar date day month schedule",
        "gadget.notes.name": "Sticky Notes",
        "gadget.notes.desc": "Translucent pastel desktop notes in 6 classic Windows 7 colors with automatic saving.",
        "gadget.notes.kw": "sticky notes memo reminder pad text",
        "gadget.slideshow.name": "Slide Show",
        "gadget.slideshow.desc": "Classic Windows 7 Aero Glass photo frame displaying a smooth fading slide show of your pictures.",
        "gadget.slideshow.kw": "slide show slideshow photo picture frame album gallery",
        "gadget.weather.name": "Weather",
        "gadget.weather.desc": "View current temperature and 3-day local weather forecast in classic Windows 7 glass style.",
        "gadget.weather.kw": "weather forecast temperature rain sun cloud celsius fahrenheit",
        "gadget.feeds.name": "Feed Headlines",
        "gadget.feeds.desc": "Track the latest headlines from RSS and Atom news feeds directly on your desktop.",
        "gadget.feeds.kw": "feed feeds rss atom headlines news reader",
        "weather.unit_c": "Celsius (°C)",
        "weather.unit_f": "Fahrenheit (°F)",
        "weather.humidity": "Humidity {pct}%",
        "weather.next_city": "Switch City",
        "weather.cond.sunny": "Sunny",
        "weather.cond.partly_cloudy": "Partly Cloudy",
        "weather.cond.cloudy": "Cloudy",
        "weather.cond.rain": "Showers",
        "feeds.refresh": "Refresh Headlines",
        "feeds.empty": "No headlines available",
        "feeds.offline_tag": "Local / Offline Feeds",
        "clock.face.0": "Modern Silver",
        "clock.face.1": "Classic Roman",
        "clock.face.2": "Aero Blue Glass",
        "clock.face.3": "Dark Chrono",
        "clock.face.4": "Traditional Square",
        "clock.face.5": "Botanical Pearl",
        "clock.face.6": "Novelty Mint",
        "clock.face.7": "Studio Slate",
        "cpu.style.0": "Classic Obsidian",
        "cpu.style.1": "Brushed Chrome",
        "cpu.style.2": "Aero Sapphire",
        "note.color.yellow": "Yellow",
        "note.color.blue": "Blue",
        "note.color.green": "Green",
        "note.color.pink": "Pink",
        "note.color.purple": "Purple",
        "note.color.white": "White",
        "note.welcome": (
            "Welcome to Aero7 Sticky Notes!\n\n"
            "• Click + to add a new note\n"
            "• Click ⚙ to cycle 6 pastel colors\n"
            "• Drag the top strip to move"
        ),
        "tip.close": "Close gadget",
        "tip.drag": "Drag gadget",
        "tip.cycle_style": "Switch style",
        "tip.cycle_face": "Switch clock face",
        "tip.cycle_color": "Switch note color",
        "tip.toggle_cal": "Toggle compact / monthly view",
        "tip.new_note": "New sticky note",
        "tip.open_gallery": "Open Gadgets Gallery",
        "tip.close_strip": "Close Showcase Strip",
        "tip.slideshow_options": "Slide Show options",
        "tip.toggle_unit": "Switch °C / °F",
        "tip.refresh_feeds": "Refresh feed headlines",
        "tip.slide_prev": "Previous picture",
        "tip.slide_next": "Next picture",
        "tip.slide_pause": "Pause slide show",
        "tip.slide_play": "Resume slide show",
        "tip.slide_open": "Open current picture",
        "menu.gallery": "Open Gadgets Gallery...",
        "menu.opacity": "Opacity",
        "menu.always_on_top": "Always on top",
        "menu.clock_face": "Clock Face",
        "menu.clock_options": "Options...",
        "menu.close": "Close Gadget",
        "clock.opt_title": "Clock Options",
        "clock.opt_name": "Clock Name:",
        "clock.opt_name_placeholder": "Optional label (e.g. Local)",
        "clock.opt_tz": "Time Zone:",
        "clock.opt_tz_local": "System Local Time",
        "clock.opt_show_sec": "Show the second hand",
        "clock.opt_face_counter": "{cur} of {total} — {name}",
        "menu.add": "Add",
        "menu.show": "Show",
        "menu.launch_all": "Launch All Gadgets",
        "menu.showcase": "Open Showcase Strip",
        "menu.close_all": "Close All Gadgets",
        "menu.autostart": "Restore at Login",
        "menu.new_note": "New Sticky Note",
        "menu.cal_expand": "Monthly Calendar View",
        "menu.cal_compact": "Compact Tear-Off View",
        "menu.cal_today": "Jump to Today",
        "menu.slide_prev": "Previous Picture",
        "menu.slide_next": "Next Picture",
        "menu.slide_pause": "Pause",
        "menu.slide_resume": "Resume",
        "menu.slide_open": "Open Current Picture",
        "menu.slide_options": "Options...",
        "menu.slide_reload": "Refresh Folder",
        "slideshow.opt_title": "Slide Show Options",
        "slideshow.opt_folder": "Folder:",
        "slideshow.opt_browse": "Browse...",
        "slideshow.opt_browse_title": "Select Pictures Folder",
        "slideshow.opt_interval": "Show each picture:",
        "slideshow.interval_sec": "{sec} seconds",
        "slideshow.opt_shuffle": "Shuffle pictures",
        "slideshow.opt_found": "{count} picture(s) found",
        "slideshow.opt_empty": "No pictures found — showing Aero Aurora placeholder",
        "slideshow.empty_tip": "Slide Show — No pictures in {folder}",
        "btn.ok": "OK",
        "btn.cancel": "Cancel",
        "cal.month_year": "{month} {year}",
        "month.1": "January",
        "month.2": "February",
        "month.3": "March",
        "month.4": "April",
        "month.5": "May",
        "month.6": "June",
        "month.7": "July",
        "month.8": "August",
        "month.9": "September",
        "month.10": "October",
        "month.11": "November",
        "month.12": "December",
        "weekday.0": "Monday",
        "weekday.1": "Tuesday",
        "weekday.2": "Wednesday",
        "weekday.3": "Thursday",
        "weekday.4": "Friday",
        "weekday.5": "Saturday",
        "weekday.6": "Sunday",
        "wshort.0": "Mo",
        "wshort.1": "Tu",
        "wshort.2": "We",
        "wshort.3": "Th",
        "wshort.4": "Fr",
        "wshort.5": "Sa",
        "wshort.6": "Su",
        "gadget.puzzle.name": "Picture Puzzle",
        "gadget.puzzle.desc": "Slide the 4×4 scenic tiles into place to complete the picture.",
        "gadget.puzzle.kw": "puzzle game tiles picture slide 4x4",
        "gadget.currency.name": "Currency",
        "gadget.currency.desc": "Convert between major world currencies offline with instant swap.",
        "gadget.currency.kw": "currency money exchange rate converter usd eur jpy cny",
        "tip.larger_size": "Larger size",
        "tip.smaller_size": "Smaller size",
        "tip.options": "Options",
        "weather.options_title": "Weather Options",
        "weather.city_lbl": "Location:",
        "weather.unit_lbl": "Temperature:",
        "feeds.options_title": "Feed Headlines Options",
        "feeds.url_lbl": "RSS/Atom URL or local file:",
        "feeds.url_hint": "Leave blank to use ~/.config/aero7-feeds.xml",
        "puzzle.shuffle": "Shuffle",
        "puzzle.hint": "Hint",
        "puzzle.solved": "Solved!",
        "puzzle.moves": "Moves: {n}",
        "puzzle.options_title": "Picture Puzzle Options",
        "puzzle.choose_preset": "Built-in scenic image:",
        "puzzle.custom_image": "Custom image:",
        "puzzle.browse_image": "Browse...",
        "puzzle.browse_title": "Select Puzzle Image",
        "puzzle.use_preset": "Use Built-in Preset",
        "puzzle.filter_images": "Image Files (*.png, *.jpg, *.webp, *.bmp, *.gif)",
        "puzzle.preset.alpine_lake": "Alpine Lake",
        "puzzle.preset.sunset_harbor": "Sunset Harbor",
        "puzzle.preset.botanical_leaf": "Botanical Leaf",
        "puzzle.preset.starry_sky": "Starry Sky",
        "mshort.1": "Jan",
        "mshort.2": "Feb",
        "mshort.3": "Mar",
        "mshort.4": "Apr",
        "mshort.5": "May",
        "mshort.6": "Jun",
        "mshort.7": "Jul",
        "mshort.8": "Aug",
        "mshort.9": "Sep",
        "mshort.10": "Oct",
        "mshort.11": "Nov",
        "mshort.12": "Dec",
        "gadget.refresh": "Refresh",
        "currency.swap": "Swap currencies",
        "currency.rate_lbl": "1 {base} = {rate} {quote}",
    },
    "zh-CN": {
        "gallery.title": "桌面小工具",
        "gallery.add": "添加",
        "gallery.focus": "显示",
        "gallery.launch_all": "全部启动",
        "gallery.showcase": "侧边展示栏",
        "gallery.close_all": "全部关闭",
        "gallery.search_placeholder": "搜索小工具",
        "gallery.page_indicator": "第 {cur} 页，共 {total} 页",
        "gallery.prev_page": "上一页",
        "gallery.next_page": "下一页",
        "gallery.show_details": "显示详细信息",
        "gallery.hide_details": "隐藏详细信息",
        "gallery.more_actions": "更多操作",
        "gallery.clear_search": "清除搜索",
        "gallery.running": "运行中",
        "gallery.empty_search": "未找到匹配的桌面小工具。",
        "gallery.vendor": "Aero7 旗舰版 · 原生 Cairo 琉璃绘制",
        "gallery.hint": "双击小工具或点击“添加”，即可将其放置在桌面上。",
        "gallery.showcase_title": "Aero7 小工具展示栏",
        "gallery.autostart": "登录时自动恢复桌面小工具",
        "gallery.autostart_tip": "在登录 GNOME 桌面时自动恢复上次保持开启的桌面小工具",
        "gadget.clock.name": "时钟",
        "gadget.clock.desc": "经典 Windows 7 模拟表盘时钟，支持 8 款精致表盘切换、时区选择与秒针走时。",
        "gadget.clock.kw": "时钟 时间 表盘 模拟 时区 clock time",
        "gadget.cpumeter.name": "CPU 仪表盘",
        "gadget.cpumeter.desc": "经典 Windows 7 复古双表盘仪表，实时监测 CPU 与内存使用率。",
        "gadget.cpumeter.kw": "cpu 内存 监控 仪表盘 性能 ram meter",
        "gadget.calendar.name": "日历",
        "gadget.calendar.desc": "经典绯红金属手撕日历，点击卷角或双击可平滑切换完整月历视图。",
        "gadget.calendar.kw": "日历 日期 星期 月历 calendar date",
        "gadget.notes.name": "便笺",
        "gadget.notes.desc": "经典 Windows 7 半透明马卡龙色桌面便笺，支持 6 种配色与自动保存。",
        "gadget.notes.kw": "便笺 备忘录 记事 贴纸 sticky notes",
        "gadget.slideshow.name": "图片幻灯片",
        "gadget.slideshow.desc": "经典 Windows 7 立体毛玻璃相框，自动轮播图片文件夹并支持平滑淡入淡出与悬停控制。",
        "gadget.slideshow.kw": "图片 幻灯片 相框 照片 轮播 slideshow photo picture",
        "gadget.weather.name": "天气",
        "gadget.weather.desc": "以经典 Windows 7 毛玻璃样式查看当前温度及未来三天天气预报。",
        "gadget.weather.kw": "天气 预报 温度 晴 雨 多云 weather forecast",
        "gadget.feeds.name": "源标题",
        "gadget.feeds.desc": "在桌面上实时查看 RSS 与 Atom 新闻源的最新头条标题。",
        "gadget.feeds.kw": "源 标题 新闻 RSS Atom feeds headlines",
        "weather.unit_c": "摄氏度 (°C)",
        "weather.unit_f": "华氏度 (°F)",
        "weather.humidity": "湿度 {pct}%",
        "weather.next_city": "切换城市",
        "weather.cond.sunny": "晴朗",
        "weather.cond.partly_cloudy": "多云间晴",
        "weather.cond.cloudy": "阴天",
        "weather.cond.rain": "阵雨",
        "feeds.refresh": "刷新标题",
        "feeds.empty": "暂无新闻标题",
        "feeds.offline_tag": "本地 / 离线订阅源",
        "clock.face.0": "现代银辉",
        "clock.face.1": "经典罗马",
        "clock.face.2": "Aero 琉璃蓝",
        "clock.face.3": "暗黑计时",
        "clock.face.4": "经典方框胡桃",
        "clock.face.5": "繁花珠光粉",
        "clock.face.6": "清新薄荷绿",
        "clock.face.7": "极简拉丝钛",
        "cpu.style.0": "经典曜石黑",
        "cpu.style.1": "拉丝镀铬银",
        "cpu.style.2": "Aero 蓝宝石",
        "note.color.yellow": "经典柠檬黄",
        "note.color.blue": "天空蔚蓝",
        "note.color.green": "清新嫩绿",
        "note.color.pink": "樱花粉红",
        "note.color.purple": "薰衣草紫",
        "note.color.white": "纯净瓷白",
        "note.welcome": (
            "欢迎使用 Aero7 桌面便笺！\n\n"
            "• 点击 + 新建便笺\n"
            "• 点击 ⚙ 切换 6 种经典配色\n"
            "• 拖动顶部标题条即可自由移动"
        ),
        "tip.close": "关闭小工具",
        "tip.drag": "拖动小工具",
        "tip.cycle_style": "切换外观样式",
        "tip.cycle_face": "切换时钟表盘",
        "tip.cycle_color": "切换便笺配色",
        "tip.toggle_cal": "切换紧凑 / 月历视图",
        "tip.new_note": "新建便笺",
        "tip.open_gallery": "打开桌面小工具库",
        "tip.close_strip": "关闭小工具展示栏",
        "tip.slideshow_options": "幻灯片选项",
        "tip.toggle_unit": "切换摄氏度 / 华氏度",
        "tip.refresh_feeds": "刷新源标题",
        "tip.slide_prev": "上一张图片",
        "tip.slide_next": "下一张图片",
        "tip.slide_pause": "暂停播放",
        "tip.slide_play": "继续播放",
        "tip.slide_open": "打开当前图片",
        "menu.gallery": "打开桌面小工具库...",
        "menu.opacity": "不透明度",
        "menu.always_on_top": "总在最前",
        "menu.clock_face": "时钟表盘",
        "menu.clock_options": "选项...",
        "menu.close": "关闭小工具",
        "clock.opt_title": "时钟选项",
        "clock.opt_name": "时钟名称:",
        "clock.opt_name_placeholder": "可选标签（例如：北京）",
        "clock.opt_tz": "时区:",
        "clock.opt_tz_local": "系统本地时间",
        "clock.opt_show_sec": "显示秒针",
        "clock.opt_face_counter": "第 {cur} / {total} 款 — {name}",
        "menu.add": "添加",
        "menu.show": "显示",
        "menu.launch_all": "全部启动",
        "menu.showcase": "侧边展示栏",
        "menu.close_all": "全部关闭",
        "menu.autostart": "登录时自动恢复",
        "menu.new_note": "新建便笺",
        "menu.cal_expand": "展开月历视图",
        "menu.cal_compact": "紧凑日撕视图",
        "menu.cal_today": "回到今天",
        "menu.slide_prev": "上一张图片",
        "menu.slide_next": "下一张图片",
        "menu.slide_pause": "暂停",
        "menu.slide_resume": "继续",
        "menu.slide_open": "打开当前图片",
        "menu.slide_options": "选项...",
        "menu.slide_reload": "重新扫描文件夹",
        "slideshow.opt_title": "图片幻灯片选项",
        "slideshow.opt_folder": "图片文件夹:",
        "slideshow.opt_browse": "浏览...",
        "slideshow.opt_browse_title": "选择图片文件夹",
        "slideshow.opt_interval": "每张图片轮换间隔:",
        "slideshow.interval_sec": "{sec} 秒",
        "slideshow.opt_shuffle": "随机顺序播放图片",
        "slideshow.opt_found": "已找到 {count} 张图片",
        "slideshow.opt_empty": "未找到图片 — 将显示内置极光玻璃占位画",
        "slideshow.empty_tip": "图片幻灯片 — {folder} 中暂无图片",
        "btn.ok": "确定",
        "btn.cancel": "取消",
        "cal.month_year": "{year}年 {month}",
        "month.1": "1月",
        "month.2": "2月",
        "month.3": "3月",
        "month.4": "4月",
        "month.5": "5月",
        "month.6": "6月",
        "month.7": "7月",
        "month.8": "8月",
        "month.9": "9月",
        "month.10": "10月",
        "month.11": "11月",
        "month.12": "12月",
        "weekday.0": "星期一",
        "weekday.1": "星期二",
        "weekday.2": "星期三",
        "weekday.3": "星期四",
        "weekday.4": "星期五",
        "weekday.5": "星期六",
        "weekday.6": "星期日",
        "wshort.0": "一",
        "wshort.1": "二",
        "wshort.2": "三",
        "wshort.3": "四",
        "wshort.4": "五",
        "wshort.5": "六",
        "wshort.6": "日",
        "gadget.puzzle.name": "图片拼图",
        "gadget.puzzle.desc": "滑动 4×4 风景拼块还原完整图片，支持提示与计时。",
        "gadget.puzzle.kw": "拼图 游戏 图片 滑动 4x4 puzzle",
        "gadget.currency.name": "货币",
        "gadget.currency.desc": "使用内置离线汇率即时换算主要货币，支持一键互换。",
        "gadget.currency.kw": "货币 汇率 换算 美元 人民币 日元 欧元 currency",
        "tip.larger_size": "放大尺寸",
        "tip.smaller_size": "缩小尺寸",
        "tip.options": "选项",
        "weather.options_title": "天气选项",
        "weather.city_lbl": "位置:",
        "weather.unit_lbl": "温度单位:",
        "feeds.options_title": "源标题选项",
        "feeds.url_lbl": "RSS/Atom 网址或本地文件:",
        "feeds.url_hint": "留空则使用 ~/.config/aero7-feeds.xml",
        "puzzle.shuffle": "打乱",
        "puzzle.hint": "提示",
        "puzzle.solved": "已完成!",
        "puzzle.moves": "步数: {n}",
        "puzzle.options_title": "图片拼图选项",
        "puzzle.choose_preset": "内置风景图片:",
        "puzzle.custom_image": "自定义图片:",
        "puzzle.browse_image": "浏览...",
        "puzzle.browse_title": "选择拼图图片",
        "puzzle.use_preset": "使用内置预设",
        "puzzle.filter_images": "图像文件 (*.png, *.jpg, *.webp, *.bmp, *.gif)",
        "puzzle.preset.alpine_lake": "高山湖泊",
        "puzzle.preset.sunset_harbor": "落日海港",
        "puzzle.preset.botanical_leaf": "翠绿叶片",
        "puzzle.preset.starry_sky": "璀璨星空",
        "mshort.1": "1月",
        "mshort.2": "2月",
        "mshort.3": "3月",
        "mshort.4": "4月",
        "mshort.5": "5月",
        "mshort.6": "6月",
        "mshort.7": "7月",
        "mshort.8": "8月",
        "mshort.9": "9月",
        "mshort.10": "10月",
        "mshort.11": "11月",
        "mshort.12": "12月",
        "gadget.refresh": "刷新",
        "currency.swap": "互换货币",
        "currency.rate_lbl": "1 {base} = {rate} {quote}",
    },
    "zh-TW": {
        "gallery.title": "桌面小工具",
        "gallery.add": "新增",
        "gallery.focus": "顯示",
        "gallery.launch_all": "全部啟動",
        "gallery.showcase": "側邊展示欄",
        "gallery.close_all": "全部關閉",
        "gallery.search_placeholder": "搜尋小工具",
        "gallery.page_indicator": "第 {cur} 頁，共 {total} 頁",
        "gallery.prev_page": "上一頁",
        "gallery.next_page": "下一頁",
        "gallery.show_details": "顯示詳細資料",
        "gallery.hide_details": "隱藏詳細資料",
        "gallery.more_actions": "更多選項",
        "gallery.clear_search": "清除搜尋",
        "gallery.running": "執行中",
        "gallery.empty_search": "找不到符合的桌面小工具。",
        "gallery.vendor": "Aero7 旗艦版 · 原生 Cairo 琉璃繪製",
        "gallery.hint": "連按兩下小工具或按一下「新增」，即可將其放置於桌面上。",
        "gallery.showcase_title": "Aero7 小工具展示欄",
        "gallery.autostart": "登入時自動還原桌面小工具",
        "gallery.autostart_tip": "在登入 GNOME 桌面時自動還原上次保持開啟的桌面小工具",
        "gadget.clock.name": "時鐘",
        "gadget.clock.desc": "經典 Windows 7 類比錶盤時鐘，支援 8 款精緻錶面切換、時區選擇與秒針走時。",
        "gadget.clock.kw": "時鐘 時間 錶盤 類比 時區 clock time",
        "gadget.cpumeter.name": "CPU 儀表板",
        "gadget.cpumeter.desc": "經典 Windows 7 復古雙錶盤儀表，即時監測 CPU 與記憶體使用率。",
        "gadget.cpumeter.kw": "cpu 記憶體 監控 儀表板 效能 ram meter",
        "gadget.calendar.name": "行事曆",
        "gadget.calendar.desc": "經典緋紅金屬撕頁日曆，按一下摺角或連按兩下即可展開完整月曆。",
        "gadget.calendar.kw": "行事曆 日曆 日期 星期 月曆 calendar",
        "gadget.notes.name": "自黏便箋",
        "gadget.notes.desc": "經典 Windows 7 半透明粉彩桌面便箋，支援 6 種配色與自動儲存。",
        "gadget.notes.kw": "便箋 便利貼 備忘錄 記事 sticky notes",
        "gadget.slideshow.name": "圖片投影片放映",
        "gadget.slideshow.desc": "經典 Windows 7 立體毛玻璃相框，自動輪播圖片資料夾並支援平滑淡入淡出與懸停控制。",
        "gadget.slideshow.kw": "圖片 投影片 相框 照片 輪播 slideshow photo picture",
        "gadget.weather.name": "天氣",
        "gadget.weather.desc": "以經典 Windows 7 毛玻璃樣式檢視目前氣溫與三天預報。",
        "gadget.weather.kw": "天氣 預報 溫度 晴 雨 多雲 weather forecast",
        "gadget.feeds.name": "摘要標題",
        "gadget.feeds.desc": "直接在桌面上追蹤 RSS 與 Atom 新聞摘要的最新標題。",
        "gadget.feeds.kw": "摘要 標題 新聞 RSS Atom feeds headlines",
        "weather.unit_c": "攝氏 (°C)",
        "weather.unit_f": "華氏 (°F)",
        "weather.humidity": "濕度 {pct}%",
        "weather.next_city": "切換城市",
        "weather.cond.sunny": "晴朗",
        "weather.cond.partly_cloudy": "多雲時晴",
        "weather.cond.cloudy": "陰天",
        "weather.cond.rain": "陣雨",
        "feeds.refresh": "重新整理標題",
        "feeds.empty": "目前沒有摘要標題",
        "feeds.offline_tag": "本機 / 離線摘要",
        "clock.face.0": "現代銀輝",
        "clock.face.1": "經典羅馬",
        "clock.face.2": "Aero 琉璃藍",
        "clock.face.3": "暗黑計時",
        "clock.face.4": "經典方框胡桃",
        "clock.face.5": "繁花珠光粉",
        "clock.face.6": "清新薄荷綠",
        "clock.face.7": "極簡拉絲鈦",
        "cpu.style.0": "經典曜石黑",
        "cpu.style.1": "拉絲鍍鉻銀",
        "cpu.style.2": "Aero 藍寶石",
        "note.color.yellow": "經典檸檬黃",
        "note.color.blue": "天空蔚藍",
        "note.color.green": "清新嫩綠",
        "note.color.pink": "櫻花粉紅",
        "note.color.purple": "薰衣草紫",
        "note.color.white": "純淨瓷白",
        "note.welcome": (
            "歡迎使用 Aero7 桌面便箋！\n\n"
            "• 按一下 + 新增便箋\n"
            "• 按一下 ⚙ 切換 6 種經典配色\n"
            "• 拖曳頂部標題條即可自由移動"
        ),
        "tip.close": "關閉小工具",
        "tip.drag": "拖曳小工具",
        "tip.cycle_style": "切換外觀樣式",
        "tip.cycle_face": "切換時鐘錶面",
        "tip.cycle_color": "切換便箋配色",
        "tip.toggle_cal": "切換精簡 / 月曆檢視",
        "tip.new_note": "新增便箋",
        "tip.open_gallery": "開啟桌面小工具庫",
        "tip.close_strip": "關閉小工具展示欄",
        "tip.slideshow_options": "投影片放映選項",
        "tip.toggle_unit": "切換攝氏 / 華氏",
        "tip.refresh_feeds": "重新整理摘要標題",
        "tip.slide_prev": "上一張圖片",
        "tip.slide_next": "下一張圖片",
        "tip.slide_pause": "暫停播放",
        "tip.slide_play": "繼續播放",
        "tip.slide_open": "開啟目前圖片",
        "menu.gallery": "開啟桌面小工具庫...",
        "menu.opacity": "不透明度",
        "menu.always_on_top": "最上層顯示",
        "menu.clock_face": "時鐘錶面",
        "menu.clock_options": "選項...",
        "menu.close": "關閉小工具",
        "clock.opt_title": "時鐘選項",
        "clock.opt_name": "時鐘名稱:",
        "clock.opt_name_placeholder": "選用標籤（例如：台北）",
        "clock.opt_tz": "時區:",
        "clock.opt_tz_local": "系統當地時間",
        "clock.opt_show_sec": "顯示秒針",
        "clock.opt_face_counter": "第 {cur} / {total} 款 — {name}",
        "menu.add": "新增",
        "menu.show": "顯示",
        "menu.launch_all": "全部啟動",
        "menu.showcase": "側邊展示欄",
        "menu.close_all": "全部關閉",
        "menu.autostart": "登入時自動還原",
        "menu.new_note": "新增便箋",
        "menu.cal_expand": "展開月曆檢視",
        "menu.cal_compact": "精簡撕頁檢視",
        "menu.cal_today": "跳至今天",
        "menu.slide_prev": "上一張圖片",
        "menu.slide_next": "下一張圖片",
        "menu.slide_pause": "暫停",
        "menu.slide_resume": "繼續",
        "menu.slide_open": "開啟目前圖片",
        "menu.slide_options": "選項...",
        "menu.slide_reload": "重新掃描資料夾",
        "slideshow.opt_title": "圖片投影片選項",
        "slideshow.opt_folder": "圖片資料夾:",
        "slideshow.opt_browse": "瀏覽...",
        "slideshow.opt_browse_title": "選擇圖片資料夾",
        "slideshow.opt_interval": "每張圖片輪播間隔:",
        "slideshow.interval_sec": "{sec} 秒",
        "slideshow.opt_shuffle": "隨機順序播放圖片",
        "slideshow.opt_found": "已找到 {count} 張圖片",
        "slideshow.opt_empty": "找不到圖片 — 將顯示內建極光玻璃預留畫面",
        "slideshow.empty_tip": "圖片投影片 — {folder} 中尚無圖片",
        "btn.ok": "確定",
        "btn.cancel": "取消",
        "cal.month_year": "{year}年 {month}",
        "month.1": "1月",
        "month.2": "2月",
        "month.3": "3月",
        "month.4": "4月",
        "month.5": "5月",
        "month.6": "6月",
        "month.7": "7月",
        "month.8": "8月",
        "month.9": "9月",
        "month.10": "10月",
        "month.11": "11月",
        "month.12": "12月",
        "weekday.0": "星期一",
        "weekday.1": "星期二",
        "weekday.2": "星期三",
        "weekday.3": "星期四",
        "weekday.4": "星期五",
        "weekday.5": "星期六",
        "weekday.6": "星期日",
        "wshort.0": "一",
        "wshort.1": "二",
        "wshort.2": "三",
        "wshort.3": "四",
        "wshort.4": "五",
        "wshort.5": "六",
        "wshort.6": "日",
        "gadget.puzzle.name": "圖片拼圖",
        "gadget.puzzle.desc": "滑動 4×4 風景拼塊還原完整圖片，支援提示與計時。",
        "gadget.puzzle.kw": "拼圖 遊戲 圖片 滑動 4x4 puzzle",
        "gadget.currency.name": "貨幣",
        "gadget.currency.desc": "使用內建離線匯率即時換算主要貨幣，支援一鍵互換。",
        "gadget.currency.kw": "貨幣 匯率 換算 美元 新台幣 日圓 歐元 currency",
        "tip.larger_size": "放大尺寸",
        "tip.smaller_size": "縮小尺寸",
        "tip.options": "選項",
        "weather.options_title": "天氣選項",
        "weather.city_lbl": "位置:",
        "weather.unit_lbl": "溫度單位:",
        "feeds.options_title": "摘要標題選項",
        "feeds.url_lbl": "RSS/Atom 網址或本機檔案:",
        "feeds.url_hint": "留空則使用 ~/.config/aero7-feeds.xml",
        "puzzle.shuffle": "打亂",
        "puzzle.hint": "提示",
        "puzzle.solved": "已完成!",
        "puzzle.moves": "步數: {n}",
        "puzzle.options_title": "圖片拼圖選項",
        "puzzle.choose_preset": "內建風景圖片:",
        "puzzle.custom_image": "自訂圖片:",
        "puzzle.browse_image": "瀏覽...",
        "puzzle.browse_title": "選取拼圖圖片",
        "puzzle.use_preset": "使用內建預設",
        "puzzle.filter_images": "影像檔案 (*.png, *.jpg, *.webp, *.bmp, *.gif)",
        "puzzle.preset.alpine_lake": "高山湖泊",
        "puzzle.preset.sunset_harbor": "落日海港",
        "puzzle.preset.botanical_leaf": "翠綠葉片",
        "puzzle.preset.starry_sky": "璀璨星空",
        "mshort.1": "1月",
        "mshort.2": "2月",
        "mshort.3": "3月",
        "mshort.4": "4月",
        "mshort.5": "5月",
        "mshort.6": "6月",
        "mshort.7": "7月",
        "mshort.8": "8月",
        "mshort.9": "9月",
        "mshort.10": "10月",
        "mshort.11": "11月",
        "mshort.12": "12月",
        "gadget.refresh": "重新整理",
        "currency.swap": "互換貨幣",
        "currency.rate_lbl": "1 {base} = {rate} {quote}",
    },
    "ja": {
        "gallery.title": "デスクトップ ガジェット",
        "gallery.add": "追加",
        "gallery.focus": "表示",
        "gallery.launch_all": "すべて起動",
        "gallery.showcase": "サイドバー表示",
        "gallery.close_all": "すべて閉じる",
        "gallery.search_placeholder": "ガジェットを検索",
        "gallery.page_indicator": "{cur} / {total} ページ",
        "gallery.prev_page": "前のページ",
        "gallery.next_page": "次のページ",
        "gallery.show_details": "詳細の表示",
        "gallery.hide_details": "詳細の非表示",
        "gallery.more_actions": "その他の操作",
        "gallery.clear_search": "検索をクリア",
        "gallery.running": "実行中",
        "gallery.empty_search": "一致するガジェットが見つかりません。",
        "gallery.vendor": "Aero7 Ultimate · ネイティブ Cairo ガラス",
        "gallery.hint": "ガジェットをダブルクリックするか「追加」をクリックしてデスクトップに配置します。",
        "gallery.showcase_title": "Aero7 ガジェット バー",
        "gallery.autostart": "ログイン時にデスクトップ ガジェットを自動復元する",
        "gallery.autostart_tip": "GNOME サインイン時に前回開いていたデスクトップ ガジェットを自動的に復元します",
        "gadget.clock.name": "時計",
        "gadget.clock.desc": "8種類のクラシック文字盤とタイム ゾーン設定に対応した Windows 7 アナログ時計です。",
        "gadget.clock.kw": "時計 時間 アナログ タイムゾーン clock time",
        "gadget.cpumeter.name": "CPU メーター",
        "gadget.cpumeter.desc": "CPU とメモリの使用率をリアルタイム表示する Windows 7 デュアルメーターです。",
        "gadget.cpumeter.kw": "cpu メモリ メーター 監視 パフォーマンス ram",
        "gadget.calendar.name": "カレンダー",
        "gadget.calendar.desc": "光沢のある深紅の日めくりカレンダー。右下のめくれやダブルクリックで月間表示に切り替えます。",
        "gadget.calendar.kw": "カレンダー 日付 曜日 月間 calendar",
        "gadget.notes.name": "付箋",
        "gadget.notes.desc": "6色のパステルカラーと自動保存に対応した半透明デスクトップ付箋です。",
        "gadget.notes.kw": "付箋 メモ ノート sticky notes",
        "gadget.slideshow.name": "スライド ショー",
        "gadget.slideshow.desc": "写真を滑らかなフェード効果で表示するクラシックな Windows 7 Aero ガラス フォト フレームです。",
        "gadget.slideshow.kw": "スライド ショー 写真 フォト フレーム 画像 slideshow photo picture",
        "gadget.weather.name": "天気",
        "gadget.weather.desc": "クラシックな Windows 7 ガラス スタイルで現在の気温と 3 日間の天気予報を表示します。",
        "gadget.weather.kw": "天気 予報 気温 晴れ 雨 曇り weather forecast",
        "gadget.feeds.name": "フィード ヘッドライン",
        "gadget.feeds.desc": "RSS / Atom ニュース フィードの最新見出しをデスクトップ上に表示します。",
        "gadget.feeds.kw": "フィード ヘッドライン ニュース RSS Atom feeds",
        "weather.unit_c": "摂氏 (°C)",
        "weather.unit_f": "華氏 (°F)",
        "weather.humidity": "湿度 {pct}%",
        "weather.next_city": "都市を切り替え",
        "weather.cond.sunny": "晴れ",
        "weather.cond.partly_cloudy": "晴れ時々曇り",
        "weather.cond.cloudy": "曇り",
        "weather.cond.rain": "にわか雨",
        "feeds.refresh": "見出しを更新",
        "feeds.empty": "ヘッドラインがありません",
        "feeds.offline_tag": "ローカル / オフライン フィード",
        "clock.face.0": "モダン シルバー",
        "clock.face.1": "クラシック ローマ",
        "clock.face.2": "Aero ブルー ガラス",
        "clock.face.3": "ダーク クロノ",
        "clock.face.4": "トラディショナル スクエア",
        "clock.face.5": "ボタニカル パール",
        "clock.face.6": "ノベルティ ミント",
        "clock.face.7": "スタジオ スレート",
        "cpu.style.0": "クラシック オブシディアン",
        "cpu.style.1": "ブラッシュド クローム",
        "cpu.style.2": "Aero サファイア",
        "note.color.yellow": "イエロー",
        "note.color.blue": "ブルー",
        "note.color.green": "グリーン",
        "note.color.pink": "ピンク",
        "note.color.purple": "パープル",
        "note.color.white": "ホワイト",
        "note.welcome": (
            "Aero7 付箋へようこそ！\n\n"
            "• + で新しい付箋を作成\n"
            "• ⚙ で6色のパステルカラーを切替\n"
            "• 上部バーをドラッグして移動"
        ),
        "tip.close": "ガジェットを閉じる",
        "tip.drag": "ガジェットを移動",
        "tip.cycle_style": "スタイルを切り替え",
        "tip.cycle_face": "文字盤を切り替え",
        "tip.cycle_color": "付箋の色を切り替え",
        "tip.toggle_cal": "コンパクト / 月間表示を切り替え",
        "tip.new_note": "新しい付箋",
        "tip.open_gallery": "ガジェット ギャラリーを開く",
        "tip.close_strip": "ガジェット バーを閉じる",
        "tip.slideshow_options": "スライド ショーのオプション",
        "tip.toggle_unit": "°C / °F 切り替え",
        "tip.refresh_feeds": "フィード見出しを更新",
        "tip.slide_prev": "前の画像",
        "tip.slide_next": "次の画像",
        "tip.slide_pause": "スライド ショーを一時停止",
        "tip.slide_play": "スライド ショーを再開",
        "tip.slide_open": "現在の画像を開く",
        "menu.gallery": "ガジェット ギャラリーを開く...",
        "menu.opacity": "不透明度",
        "menu.always_on_top": "常に手前に表示",
        "menu.clock_face": "文字盤のスタイル",
        "menu.clock_options": "オプション...",
        "menu.close": "ガジェットを閉じる",
        "clock.opt_title": "時計のオプション",
        "clock.opt_name": "時計の名前:",
        "clock.opt_name_placeholder": "ラベル（例: 東京）",
        "clock.opt_tz": "タイム ゾーン:",
        "clock.opt_tz_local": "システム ローカル時刻",
        "clock.opt_show_sec": "秒針を表示する",
        "clock.opt_face_counter": "{cur} / {total} — {name}",
        "menu.add": "追加",
        "menu.show": "表示",
        "menu.launch_all": "すべて起動",
        "menu.showcase": "サイドバー表示",
        "menu.close_all": "すべて閉じる",
        "menu.autostart": "ログイン時に自動復元",
        "menu.new_note": "新しい付箋",
        "menu.cal_expand": "月間カレンダー表示",
        "menu.cal_compact": "コンパクト日めくり表示",
        "menu.cal_today": "今日に戻る",
        "menu.slide_prev": "前の画像",
        "menu.slide_next": "次の画像",
        "menu.slide_pause": "一時停止",
        "menu.slide_resume": "再開",
        "menu.slide_open": "現在の画像を開く",
        "menu.slide_options": "オプション...",
        "menu.slide_reload": "フォルダーを再読み込み",
        "slideshow.opt_title": "スライド ショーのオプション",
        "slideshow.opt_folder": "フォルダー:",
        "slideshow.opt_browse": "参照...",
        "slideshow.opt_browse_title": "画像フォルダーの選択",
        "slideshow.opt_interval": "切り替え間隔:",
        "slideshow.interval_sec": "{sec} 秒",
        "slideshow.opt_shuffle": "写真をシャッフル再生する",
        "slideshow.opt_found": "{count} 枚の画像が見つかりました",
        "slideshow.opt_empty": "画像が見つかりません — 組み込みのオーロラ ガラスを表示します",
        "slideshow.empty_tip": "スライド ショー — {folder} に画像がありません",
        "btn.ok": "OK",
        "btn.cancel": "キャンセル",
        "cal.month_year": "{year}年 {month}",
        "month.1": "1月",
        "month.2": "2月",
        "month.3": "3月",
        "month.4": "4月",
        "month.5": "5月",
        "month.6": "6月",
        "month.7": "7月",
        "month.8": "8月",
        "month.9": "9月",
        "month.10": "10月",
        "month.11": "11月",
        "month.12": "12月",
        "weekday.0": "月曜日",
        "weekday.1": "火曜日",
        "weekday.2": "水曜日",
        "weekday.3": "木曜日",
        "weekday.4": "金曜日",
        "weekday.5": "土曜日",
        "weekday.6": "日曜日",
        "wshort.0": "月",
        "wshort.1": "火",
        "wshort.2": "水",
        "wshort.3": "木",
        "wshort.4": "金",
        "wshort.5": "土",
        "wshort.6": "日",
        "gadget.puzzle.name": "ピクチャー パズル",
        "gadget.puzzle.desc": "4×4 の風景タイルをスライドして絵を完成させます。",
        "gadget.puzzle.kw": "パズル ゲーム 画像 タイル スライド puzzle",
        "gadget.currency.name": "通貨",
        "gadget.currency.desc": "オフライン為替レートで主要通貨をすばやく換算します。",
        "gadget.currency.kw": "通貨 為替 換算 円 ドル ユーロ currency",
        "tip.larger_size": "大きいサイズ",
        "tip.smaller_size": "小さいサイズ",
        "tip.options": "オプション",
        "weather.options_title": "天気のオプション",
        "weather.city_lbl": "場所:",
        "weather.unit_lbl": "温度:",
        "feeds.options_title": "フィードの見出しのオプション",
        "feeds.url_lbl": "RSS/Atom URL またはファイル:",
        "feeds.url_hint": "空欄の場合は ~/.config/aero7-feeds.xml を使用",
        "puzzle.shuffle": "シャッフル",
        "puzzle.hint": "ヒント",
        "puzzle.solved": "完成!",
        "puzzle.moves": "手数: {n}",
        "puzzle.options_title": "ピクチャー パズルのオプション",
        "puzzle.choose_preset": "内蔵の風景画像:",
        "puzzle.custom_image": "カスタム画像:",
        "puzzle.browse_image": "参照...",
        "puzzle.browse_title": "パズル画像の選択",
        "puzzle.use_preset": "内蔵プリセットを使用",
        "puzzle.filter_images": "画像ファイル (*.png, *.jpg, *.webp, *.bmp, *.gif)",
        "puzzle.preset.alpine_lake": "アルプスの湖",
        "puzzle.preset.sunset_harbor": "夕暮れの港",
        "puzzle.preset.botanical_leaf": "みずみずしい葉",
        "puzzle.preset.starry_sky": "満天の星空",
        "mshort.1": "1月",
        "mshort.2": "2月",
        "mshort.3": "3月",
        "mshort.4": "4月",
        "mshort.5": "5月",
        "mshort.6": "6月",
        "mshort.7": "7月",
        "mshort.8": "8月",
        "mshort.9": "9月",
        "mshort.10": "10月",
        "mshort.11": "11月",
        "mshort.12": "12月",
        "gadget.refresh": "最新の情報に更新",
        "currency.swap": "通貨を入れ替え",
        "currency.rate_lbl": "1 {base} = {rate} {quote}",
    },
    "ko": {
        "gallery.title": "바탕 화면 가젯",
        "gallery.add": "추가",
        "gallery.focus": "표시",
        "gallery.launch_all": "모두 실행",
        "gallery.showcase": "사이드바 스트립",
        "gallery.close_all": "모두 닫기",
        "gallery.search_placeholder": "가젯 검색",
        "gallery.page_indicator": "{total}페이지 중 {cur}페이지",
        "gallery.prev_page": "이전 페이지",
        "gallery.next_page": "다음 페이지",
        "gallery.show_details": "자세히 보기",
        "gallery.hide_details": "자세히 숨기기",
        "gallery.more_actions": "추가 옵션",
        "gallery.clear_search": "검색 지우기",
        "gallery.running": "실행 중",
        "gallery.empty_search": "검색과 일치하는 가젯이 없습니다.",
        "gallery.vendor": "Aero7 Ultimate · 네이티브 Cairo 글래스",
        "gallery.hint": "가젯을 두 번 클릭하거나 '추가'를 클릭하여 바탕 화면에 배치하세요.",
        "gallery.showcase_title": "Aero7 가젯 스트립",
        "gallery.autostart": "로그인 시 바탕 화면 가젯 자동 복원",
        "gallery.autostart_tip": "GNOME에 로그인할 때 마지막으로 열려 있던 바탕 화면 가젯을 자동으로 복원합니다",
        "gadget.clock.name": "시계",
        "gadget.clock.desc": "8가지 클래식 다이얼 스타일과 표준 시간대 설정을 지원하는 Windows 7 아날로그 시계입니다.",
        "gadget.clock.kw": "시계 시간 아날로그 시간대 clock time",
        "gadget.cpumeter.name": "CPU 측정기",
        "gadget.cpumeter.desc": "실시간 CPU 및 메모리 사용률을 표시하는 Windows 7 듀얼 게이지 측정기입니다.",
        "gadget.cpumeter.kw": "cpu 메모리 측정기 모니터 성능 ram",
        "gadget.calendar.name": "일정",
        "gadget.calendar.desc": "광택 있는 진홍색 일력 달력입니다. 모서리를 클릭하거나 두 번 클릭하면 월간 달력으로 펼쳐집니다.",
        "gadget.calendar.kw": "달력 일정 날짜 요일 calendar",
        "gadget.notes.name": "스티커 메모",
        "gadget.notes.desc": "자동 저장과 6가지 파스텔 색상을 지원하는 반투명 Windows 7 메모장입니다.",
        "gadget.notes.kw": "스티커 메모 노트 sticky notes",
        "gadget.slideshow.name": "슬라이드 쇼",
        "gadget.slideshow.desc": "부드러운 페이드 전환과 호버 컨트롤을 지원하는 클래식 Windows 7 에어로 글래스 액자입니다.",
        "gadget.slideshow.kw": "슬라이드 쇼 사진 액자 이미지 갤러리 slideshow photo picture",
        "gadget.weather.name": "날씨",
        "gadget.weather.desc": "클래식 Windows 7 글래스 스타일로 현재 기온과 3일 일기 예보를 확인합니다.",
        "gadget.weather.kw": "날씨 예보 기온 맑음 비 흐림 weather forecast",
        "gadget.feeds.name": "피드 헤드라인",
        "gadget.feeds.desc": "RSS 및 Atom 뉴스 피드의 최신 헤드라인을 바탕 화면에서 바로 확인합니다.",
        "gadget.feeds.kw": "피드 헤드라인 뉴스 RSS Atom feeds",
        "weather.unit_c": "섭씨 (°C)",
        "weather.unit_f": "화씨 (°F)",
        "weather.humidity": "습도 {pct}%",
        "weather.next_city": "도시 전환",
        "weather.cond.sunny": "맑음",
        "weather.cond.partly_cloudy": "구름 조금",
        "weather.cond.cloudy": "흐림",
        "weather.cond.rain": "소나기",
        "feeds.refresh": "헤드라인 새로 고침",
        "feeds.empty": "표시할 헤드라인이 없습니다",
        "feeds.offline_tag": "로컬 / 오프라인 피드",
        "clock.face.0": "모던 실버",
        "clock.face.1": "클래식 로마",
        "clock.face.2": "Aero 블루 글래스",
        "clock.face.3": "다크 크로노",
        "clock.face.4": "클래식 스퀘어",
        "clock.face.5": "보태니컬 펄",
        "clock.face.6": "노벨티 민트",
        "clock.face.7": "스튜디오 슬레이트",
        "cpu.style.0": "클래식 옵시디언",
        "cpu.style.1": "브러시드 크롬",
        "cpu.style.2": "Aero 사파이어",
        "note.color.yellow": "노랑",
        "note.color.blue": "파랑",
        "note.color.green": "초록",
        "note.color.pink": "분홍",
        "note.color.purple": "보라",
        "note.color.white": "흰색",
        "note.welcome": (
            "Aero7 스티커 메모에 오신 것을 환영합니다!\n\n"
            "• + 버튼으로 새 메모 추가\n"
            "• ⚙ 버튼으로 6가지 파스텔 색상 전환\n"
            "• 상단 바를 드래그하여 자유롭게 이동"
        ),
        "tip.close": "가젯 닫기",
        "tip.drag": "가젯 이동",
        "tip.cycle_style": "스타일 전환",
        "tip.cycle_face": "시계 스타일 전환",
        "tip.cycle_color": "메모 색상 전환",
        "tip.toggle_cal": "일력 / 월간 보기 전환",
        "tip.new_note": "새 스티커 메모",
        "tip.open_gallery": "가젯 갤러리 열기",
        "tip.close_strip": "가젯 스트립 닫기",
        "tip.slideshow_options": "슬라이드 쇼 옵션",
        "tip.toggle_unit": "°C / °F 전환",
        "tip.refresh_feeds": "피드 헤드라인 새로 고침",
        "tip.slide_prev": "이전 사진",
        "tip.slide_next": "다음 사진",
        "tip.slide_pause": "슬라이드 쇼 일시 중지",
        "tip.slide_play": "슬라이드 쇼 계속",
        "tip.slide_open": "현재 사진 열기",
        "menu.gallery": "가젯 갤러리 열기...",
        "menu.opacity": "불투명도",
        "menu.always_on_top": "항상 위",
        "menu.clock_face": "시계 모양",
        "menu.clock_options": "옵션...",
        "menu.close": "가젯 닫기",
        "clock.opt_title": "시계 옵션",
        "clock.opt_name": "시계 이름:",
        "clock.opt_name_placeholder": "선택적 레이블 (예: 서울)",
        "clock.opt_tz": "표준 시간대:",
        "clock.opt_tz_local": "시스템 현지 시간",
        "clock.opt_show_sec": "초침 표시",
        "clock.opt_face_counter": "{cur} / {total} — {name}",
        "menu.add": "추가",
        "menu.show": "표시",
        "menu.launch_all": "모두 실행",
        "menu.showcase": "사이드바 스트립",
        "menu.close_all": "모두 닫기",
        "menu.autostart": "로그인 시 자동 복원",
        "menu.new_note": "새 스티커 메모",
        "menu.cal_expand": "월간 달력 보기",
        "menu.cal_compact": "컴팩트 일력 보기",
        "menu.cal_today": "오늘로 이동",
        "menu.slide_prev": "이전 사진",
        "menu.slide_next": "다음 사진",
        "menu.slide_pause": "일시 중지",
        "menu.slide_resume": "계속",
        "menu.slide_open": "현재 사진 열기",
        "menu.slide_options": "옵션...",
        "menu.slide_reload": "폴더 새로 고침",
        "slideshow.opt_title": "슬라이드 쇼 옵션",
        "slideshow.opt_folder": "폴더:",
        "slideshow.opt_browse": "찾아보기...",
        "slideshow.opt_browse_title": "사진 폴더 선택",
        "slideshow.opt_interval": "사진 전환 간격:",
        "slideshow.interval_sec": "{sec}초",
        "slideshow.opt_shuffle": "사진 무작위 재생",
        "slideshow.opt_found": "{count}개의 사진을 찾았습니다",
        "slideshow.opt_empty": "사진이 없습니다 — 기본 오로라 글래스 이미지를 표시합니다",
        "slideshow.empty_tip": "슬라이드 쇼 — {folder}에 사진이 없습니다",
        "btn.ok": "확인",
        "btn.cancel": "취소",
        "cal.month_year": "{year}년 {month}",
        "month.1": "1월",
        "month.2": "2월",
        "month.3": "3월",
        "month.4": "4월",
        "month.5": "5월",
        "month.6": "6월",
        "month.7": "7월",
        "month.8": "8월",
        "month.9": "9월",
        "month.10": "10월",
        "month.11": "11월",
        "month.12": "12월",
        "weekday.0": "월요일",
        "weekday.1": "화요일",
        "weekday.2": "수요일",
        "weekday.3": "목요일",
        "weekday.4": "금요일",
        "weekday.5": "토요일",
        "weekday.6": "일요일",
        "wshort.0": "월",
        "wshort.1": "화",
        "wshort.2": "수",
        "wshort.3": "목",
        "wshort.4": "금",
        "wshort.5": "토",
        "wshort.6": "일",
        "gadget.puzzle.name": "그림 퍼즐",
        "gadget.puzzle.desc": "4×4 풍경 타일을 밀어 원래 그림을 완성합니다.",
        "gadget.puzzle.kw": "퍼즐 게임 그림 타일 슬라이드 puzzle",
        "gadget.currency.name": "통화",
        "gadget.currency.desc": "오프라인 환율로 주요 통화를 빠르게 변환합니다.",
        "gadget.currency.kw": "통화 환율 변환 달러 원 엔 유로 currency",
        "tip.larger_size": "크게 보기",
        "tip.smaller_size": "작게 보기",
        "tip.options": "옵션",
        "weather.options_title": "날씨 옵션",
        "weather.city_lbl": "위치:",
        "weather.unit_lbl": "온도 단위:",
        "feeds.options_title": "피드 헤드라인 옵션",
        "feeds.url_lbl": "RSS/Atom URL 또는 로컬 파일:",
        "feeds.url_hint": "비워 두면 ~/.config/aero7-feeds.xml 사용",
        "puzzle.shuffle": "섞기",
        "puzzle.hint": "힌트",
        "puzzle.solved": "완성!",
        "puzzle.moves": "이동: {n}",
        "puzzle.options_title": "그림 퍼즐 옵션",
        "puzzle.choose_preset": "기본 제공 풍경 이미지:",
        "puzzle.custom_image": "사용자 지정 이미지:",
        "puzzle.browse_image": "찾아보기...",
        "puzzle.browse_title": "퍼즐 이미지 선택",
        "puzzle.use_preset": "기본 프리셋 사용",
        "puzzle.filter_images": "이미지 파일 (*.png, *.jpg, *.webp, *.bmp, *.gif)",
        "puzzle.preset.alpine_lake": "알프스 호수",
        "puzzle.preset.sunset_harbor": "석양 항구",
        "puzzle.preset.botanical_leaf": "푸른 나뭇잎",
        "puzzle.preset.starry_sky": "별이 빛나는 밤하늘",
        "mshort.1": "1월",
        "mshort.2": "2월",
        "mshort.3": "3월",
        "mshort.4": "4월",
        "mshort.5": "5월",
        "mshort.6": "6월",
        "mshort.7": "7월",
        "mshort.8": "8월",
        "mshort.9": "9월",
        "mshort.10": "10월",
        "mshort.11": "11월",
        "mshort.12": "12월",
        "gadget.refresh": "새로 고침",
        "currency.swap": "통화 바꾸기",
        "currency.rate_lbl": "1 {base} = {rate} {quote}",
    },
}


# ---------------------------------------------------------------------------
# Sticky Notes Store (JSON helpers imported from gadgets_core)
# ---------------------------------------------------------------------------


class StickyNotesStore:
    """Shared persistence manager for ~/.config/aero7-sticky-notes.json."""

    def __init__(self, path: Path = STICKY_NOTES_PATH) -> None:
        self.path = path
        self._notes: list[dict[str, str]] = []
        self._loaded = False

    def load(self, default_text: str = "") -> list[dict[str, str]]:
        if not self._loaded:
            raw = load_json_safe(self.path, None)
            items: list[dict[str, str]] = []
            if isinstance(raw, dict) and isinstance(raw.get("notes"), list):
                for entry in raw["notes"]:
                    if isinstance(entry, dict):
                        nid = str(entry.get("id") or f"note-{uuid.uuid4().hex[:8]}")
                        color = str(entry.get("color") or "yellow")
                        if color not in STICKY_PALETTES:
                            color = "yellow"
                        text = str(entry.get("text") or "")
                        items.append({"id": nid, "color": color, "text": text})
            self._notes = items
            self._loaded = True
        if not self._notes:
            self.create_note(color="yellow", text=default_text)
        return list(self._notes)

    def get_note(self, note_id: str) -> dict[str, str] | None:
        for item in self._notes:
            if item["id"] == note_id:
                return item
        return None

    def create_note(self, color: str | None = None, text: str = "") -> dict[str, str]:
        if color is None or color not in STICKY_PALETTES:
            idx = len(self._notes) % len(STICKY_COLOR_ORDER)
            color = STICKY_COLOR_ORDER[idx]
        entry = {
            "id": f"note-{uuid.uuid4().hex[:8]}",
            "color": color,
            "text": text,
        }
        self._notes.append(entry)
        self.save()
        return entry

    def update_note(self, note_id: str, *, text: str | None = None, color: str | None = None) -> None:
        for item in self._notes:
            if item["id"] == note_id:
                if text is not None:
                    item["text"] = text
                if color is not None and color in STICKY_PALETTES:
                    item["color"] = color
                self.save()
                return
        entry = {
            "id": note_id,
            "color": color if color in STICKY_PALETTES else "yellow",
            "text": text or "",
        }
        self._notes.append(entry)
        self.save()

    def delete_note(self, note_id: str) -> None:
        before = len(self._notes)
        self._notes = [item for item in self._notes if item["id"] != note_id]
        if len(self._notes) != before:
            self.save()

    def save(self) -> None:
        save_json_atomic(self.path, {"notes": self._notes})


# ---------------------------------------------------------------------------
# Live System Metrics Reader (/proc/stat + /proc/meminfo)
# ---------------------------------------------------------------------------


class SystemMetricsReader:
    """Ref-counted live CPU & RAM percentage reader using Linux /proc."""

    def __init__(self) -> None:
        self._listeners: list[Callable[[float, float], None]] = []
        self._prev_cpu: tuple[int, int] | None = None
        self._prime_id: int = 0
        self._poll_id: int = 0
        self.cpu_pct: float = 0.0
        self.ram_pct: float = 0.0
        self._prime_initial()

    @staticmethod
    def _read_cpu_raw() -> tuple[int, int] | None:
        try:
            with open("/proc/stat", "r", encoding="utf-8") as fh:
                line = fh.readline()
            parts = line.split()
            if not parts or parts[0] != "cpu" or len(parts) < 5:
                return None
            vals = [int(v) for v in parts[1:9]]
            total = sum(vals)
            idle = vals[3] + (vals[4] if len(vals) > 4 else 0)
            return total, idle
        except Exception:
            return None

    @staticmethod
    def _read_load_estimate() -> float:
        try:
            with open("/proc/loadavg", "r", encoding="utf-8") as fh:
                load1 = float(fh.readline().split()[0])
            ncpu = max(1, os.cpu_count() or 1)
            return max(3.0, min(95.0, (load1 / ncpu) * 100.0))
        except Exception:
            return 14.0

    @staticmethod
    def _read_mem_pct() -> float:
        try:
            mem_total = 0
            mem_avail = -1
            mem_free = 0
            buffers = 0
            cached = 0
            with open("/proc/meminfo", "r", encoding="utf-8") as fh:
                for line in fh:
                    if line.startswith("MemTotal:"):
                        mem_total = int(line.split()[1])
                    elif line.startswith("MemAvailable:"):
                        mem_avail = int(line.split()[1])
                    elif line.startswith("MemFree:"):
                        mem_free = int(line.split()[1])
                    elif line.startswith("Buffers:"):
                        buffers = int(line.split()[1])
                    elif line.startswith("Cached:"):
                        cached = int(line.split()[1])
            if mem_total <= 0:
                return 0.0
            avail = mem_avail if mem_avail >= 0 else (mem_free + buffers + cached)
            used = max(0, mem_total - avail)
            return max(0.0, min(100.0, (used / mem_total) * 100.0))
        except Exception:
            return 38.0

    def _prime_initial(self) -> None:
        self._prev_cpu = self._read_cpu_raw()
        self.ram_pct = self._read_mem_pct()
        self.cpu_pct = self._read_load_estimate()

    def _sample(self) -> None:
        cur = self._read_cpu_raw()
        if cur is not None and self._prev_cpu is not None:
            dt = cur[0] - self._prev_cpu[0]
            di = cur[1] - self._prev_cpu[1]
            if dt > 0:
                busy = max(0, dt - di)
                self.cpu_pct = max(0.0, min(100.0, (busy / dt) * 100.0))
            self._prev_cpu = cur
        elif cur is not None:
            self._prev_cpu = cur
        self.ram_pct = self._read_mem_pct()
        for cb in list(self._listeners):
            try:
                cb(self.cpu_pct, self.ram_pct)
            except Exception:
                pass

    def _on_prime_tick(self) -> bool:
        self._prime_id = 0
        self._sample()
        return False

    def _on_poll_tick(self) -> bool:
        self._sample()
        return True

    def subscribe(self, cb: Callable[[float, float], None]) -> None:
        if cb not in self._listeners:
            self._listeners.append(cb)
        if self._poll_id == 0:
            self._prev_cpu = self._read_cpu_raw()
            self.ram_pct = self._read_mem_pct()
            if self._prime_id == 0:
                self._prime_id = GLib.timeout_add(350, self._on_prime_tick)
            self._poll_id = GLib.timeout_add(1000, self._on_poll_tick)
        cb(self.cpu_pct, self.ram_pct)

    def unsubscribe(self, cb: Callable[[float, float], None]) -> None:
        if cb in self._listeners:
            self._listeners.remove(cb)
        if not self._listeners:
            if self._prime_id:
                GLib.source_remove(self._prime_id)
                self._prime_id = 0
            if self._poll_id:
                GLib.source_remove(self._poll_id)
                self._poll_id = 0


_METRICS_READER: SystemMetricsReader | None = None


def get_metrics_reader() -> SystemMetricsReader:
    global _METRICS_READER
    if _METRICS_READER is None:
        _METRICS_READER = SystemMetricsReader()
    return _METRICS_READER


# ---------------------------------------------------------------------------
# Cairo + PangoCairo Vector Drawing Helpers
# ---------------------------------------------------------------------------


def _rounded_rect(cr: cairo.Context, x: float, y: float, w: float, h: float, r: float) -> None:
    r = max(0.0, min(r, w / 2.0, h / 2.0))
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2.0, 0.0)
    cr.arc(x + w - r, y + h - r, r, 0.0, math.pi / 2.0)
    cr.arc(x + r, y + h - r, r, math.pi / 2.0, math.pi)
    cr.arc(x + r, y + r, r, math.pi, 3.0 * math.pi / 2.0)
    cr.close_path()


def _rounded_rect_corners(
    cr: cairo.Context,
    x: float,
    y: float,
    w: float,
    h: float,
    r_tl: float,
    r_tr: float,
    r_br: float,
    r_bl: float,
) -> None:
    cr.new_sub_path()
    cr.arc(x + w - r_tr, y + r_tr, r_tr, -math.pi / 2.0, 0.0)
    cr.arc(x + w - r_br, y + h - r_br, r_br, 0.0, math.pi / 2.0)
    cr.arc(x + r_bl, y + h - r_bl, r_bl, math.pi / 2.0, math.pi)
    cr.arc(x + r_tl, y + r_tl, r_tl, math.pi, 3.0 * math.pi / 2.0)
    cr.close_path()


def _draw_circle_drop_shadow(
    cr: cairo.Context,
    cx: float,
    cy: float,
    r: float,
    dy: float = 4.0,
    spread: float = 9.0,
    alpha: float = 0.42,
) -> None:
    grad = cairo.RadialGradient(cx, cy + dy, r * 0.72, cx, cy + dy, r + spread)
    grad.add_color_stop_rgba(0.0, 0.02, 0.05, 0.10, alpha)
    grad.add_color_stop_rgba(0.62, 0.02, 0.05, 0.10, alpha * 0.45)
    grad.add_color_stop_rgba(1.0, 0.02, 0.05, 0.10, 0.0)
    cr.set_source(grad)
    cr.arc(cx, cy + dy, r + spread, 0, 2 * math.pi)
    cr.fill()


def _draw_rrect_drop_shadow(
    cr: cairo.Context,
    x: float,
    y: float,
    w: float,
    h: float,
    r: float,
    dy: float = 3.5,
    layers: int = 6,
    max_alpha: float = 0.24,
) -> None:
    for i in range(layers, 0, -1):
        pad = i * 1.45
        frac = 1.0 - (i - 1) / layers
        a = max_alpha * (frac ** 1.7) * 0.42
        _rounded_rect(cr, x - pad, y + dy - pad * 0.55, w + pad * 2.0, h + pad * 1.85, r + pad * 0.8)
        cr.set_source_rgba(0.02, 0.05, 0.12, a)
        cr.fill()


def _draw_pango_text(
    cr: cairo.Context,
    text: str,
    x: float,
    y: float,
    px_size: float,
    rgba: tuple[float, float, float, float],
    *,
    family: str = "Segoe UI, Noto Sans CJK SC, Noto Sans, Cantarell, sans-serif",
    weight: Pango.Weight = Pango.Weight.NORMAL,
    style: Pango.Style = Pango.Style.NORMAL,
    halign: str = "center",
    valign: str = "center",
    max_width: float | None = None,
    shadow_rgba: tuple[float, float, float, float] | None = None,
    shadow_dx: float = 0.0,
    shadow_dy: float = 1.0,
) -> tuple[float, float]:
    layout = PangoCairo.create_layout(cr)
    desc = Pango.FontDescription()
    desc.set_family(family)
    desc.set_weight(weight)
    desc.set_style(style)
    desc.set_absolute_size(int(round(px_size * Pango.SCALE)))
    layout.set_font_description(desc)
    layout.set_text(text, -1)
    if max_width is not None:
        layout.set_width(int(round(max_width * Pango.SCALE)))
        layout.set_ellipsize(Pango.EllipsizeMode.END)
        if halign == "center":
            layout.set_alignment(Pango.Alignment.CENTER)
        elif halign == "right":
            layout.set_alignment(Pango.Alignment.RIGHT)
        else:
            layout.set_alignment(Pango.Alignment.LEFT)

    ink, logical = layout.get_pixel_extents()
    tw = float(logical.width)
    th = float(logical.height)

    if max_width is not None:
        draw_x = x - max_width / 2.0 if halign == "center" else (x - max_width if halign == "right" else x)
    else:
        draw_x = x - tw / 2.0 if halign == "center" else (x - tw if halign == "right" else x)

    draw_y = y - th / 2.0 if valign == "center" else (y - th if valign == "bottom" else y)

    if shadow_rgba is not None:
        cr.save()
        cr.move_to(draw_x + shadow_dx, draw_y + shadow_dy)
        cr.set_source_rgba(*shadow_rgba)
        PangoCairo.show_layout(cr, layout)
        cr.restore()

    cr.save()
    cr.move_to(draw_x, draw_y)
    cr.set_source_rgba(*rgba)
    PangoCairo.show_layout(cr, layout)
    cr.restore()
    return tw, th


def _hex_to_rgb(hex_color: str) -> tuple[float, float, float]:
    h = hex_color.lstrip("#")
    return (
        int(h[0:2], 16) / 255.0,
        int(h[2:4], 16) / 255.0,
        int(h[4:6], 16) / 255.0,
    )


def _attach_context_popover(
    widget: Gtk.Widget,
    builder: Callable[[Win32MenuPopover], None],
) -> Gtk.GestureClick:
    """Attach a right-click gesture opening an authentic Win7 Win32MenuPopover."""
    state: dict[str, Win32MenuPopover | None] = {"pop": None}

    def _dispose_pop(*_args: Any) -> None:
        old = state["pop"]
        state["pop"] = None
        if old is not None:
            try:
                old.close_submenus()
                old.popdown()
                if old.get_parent() is not None:
                    old.unparent()
            except Exception:
                pass

    def _on_pressed(gesture: Gtk.GestureClick, _n: int, x: float, y: float) -> None:
        gesture.set_state(Gtk.EventSequenceState.CLAIMED)
        _dispose_pop()
        pop = Win32MenuPopover(widget, min_width=184)
        builder(pop)
        state["pop"] = pop
        pop.popup_at(x, y)

    widget.connect("destroy", _dispose_pop)

    click = Gtk.GestureClick()
    click.set_button(3)
    click.connect("pressed", _on_pressed)
    widget.add_controller(click)
    return click


def _add_pop_item(
    pop: Win32MenuPopover,
    label: str,
    callback: Callable[[], Any],
    *,
    checked: bool | None = None,
    radio: bool = False,
    bold: bool = False,
    icon_name: str | None = None,
    swatch_hex: str | None = None,
    sensitive: bool = True,
) -> Gtk.Button:
    btn = pop.add_item(
        label,
        callback,
        icon_name=icon_name,
        sensitive=sensitive,
        checked=bool(checked is True),
        radio=radio,
        bold=bold,
    )
    if swatch_hex is not None:
        dot = Gtk.DrawingArea()
        dot.set_content_width(12)
        dot.set_content_height(12)
        dot.set_valign(Gtk.Align.CENTER)
        dot.add_css_class("aero7-menu-swatch")
        r, g, b = _hex_to_rgb(swatch_hex)

        def _draw_dot(_a: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
            _rounded_rect(cr, 1.0, 1.0, w - 2.0, h - 2.0, 2.0)
            cr.set_source_rgb(r, g, b)
            cr.fill_preserve()
            cr.set_source_rgba(0.15, 0.22, 0.30, 0.58)
            cr.set_line_width(1.0)
            cr.stroke()

        dot.set_draw_func(_draw_dot)
        row = btn.get_child()
        if isinstance(row, Gtk.Box):
            row.append(dot)
    return btn


# ---------------------------------------------------------------------------
# Extended Config, Time Zones, Sticky Bullets & org.aero7.ShellBridge IPC
# ---------------------------------------------------------------------------


def clamp_gadget_opacity(value: Any) -> float:
    try:
        v = float(value)
    except Exception:
        return 1.0
    if v > 1.0 and v <= 100.0:
        v = v / 100.0
    return max(0.2, min(1.0, round(v, 2)))


def opacity_to_percent(value: float) -> int:
    pct = int(round(clamp_gadget_opacity(value) * 100.0))
    return min(GADGET_OPACITY_LEVELS, key=lambda lv: abs(lv - pct))


class Aero7GadgetsConfig(GadgetsConfig):
    """
    Extended GadgetsConfig persisting 8-face Clock options (name, timezone,
    show_seconds), per-gadget opacity, always-on-top, and Wayland coordinates.
    """

    def __init__(self, path: Path = GADGETS_CONFIG_PATH, home: Path | None = None) -> None:
        self.clock_name: str = ""
        self.clock_timezone: str = ""
        self.clock_show_seconds: bool = True
        self.opacities: dict[str, float] = {}
        self.always_on_top: dict[str, bool] = {}
        super().__init__(path=path, home=home)

    def load(self) -> None:
        super().load()
        raw = load_json_safe(self.path, {})
        if not isinstance(raw, dict):
            return
        try:
            self.clock_face = int(raw.get("clock_face", 0)) % CLOCK_FACE_COUNT
        except Exception:
            self.clock_face = 0

        clk_raw = raw.get("clock_options")
        if not isinstance(clk_raw, dict):
            clk_raw = {}
        name_val = clk_raw.get("name", raw.get("clock_name", ""))
        self.clock_name = str(name_val or "").strip()[:48]
        tz_val = clk_raw.get("timezone", raw.get("clock_timezone", ""))
        self.clock_timezone = str(tz_val or "").strip()[:64]
        sec_val = clk_raw.get("show_seconds", raw.get("clock_show_seconds", True))
        self.clock_show_seconds = bool(sec_val)

        op_out: dict[str, float] = {}
        op_raw = raw.get("opacities")
        if isinstance(op_raw, dict):
            for k, v in op_raw.items():
                ks = str(k).strip()
                if ks:
                    op_out[ks] = clamp_gadget_opacity(v)
        self.opacities = op_out

        top_out: dict[str, bool] = {}
        top_raw = raw.get("always_on_top")
        if isinstance(top_raw, dict):
            for k, v in top_raw.items():
                ks = str(k).strip()
                if ks:
                    top_out[ks] = bool(v)
        self.always_on_top = top_out

    def has_saved_position(self, instance_key: str) -> bool:
        return instance_key in self.positions

    def get_opacity(self, instance_key: str) -> float:
        return self.opacities.get(instance_key, 1.0)

    def set_opacity(self, instance_key: str, opacity: float) -> float:
        clamped = clamp_gadget_opacity(opacity)
        self.opacities[instance_key] = clamped
        return clamped

    def get_always_on_top(self, instance_key: str) -> bool:
        return bool(self.always_on_top.get(instance_key, False))

    def set_always_on_top(self, instance_key: str, above: bool) -> bool:
        val = bool(above)
        self.always_on_top[instance_key] = val
        return val

    def to_dict(self) -> dict[str, Any]:
        data = super().to_dict()
        data["clock_face"] = self.clock_face % CLOCK_FACE_COUNT
        data["clock_options"] = {
            "name": self.clock_name,
            "timezone": self.clock_timezone,
            "show_seconds": bool(self.clock_show_seconds),
        }
        data["opacities"] = {k: clamp_gadget_opacity(v) for k, v in self.opacities.items()}
        data["always_on_top"] = {k: bool(v) for k, v in self.always_on_top.items()}
        return data


def list_clock_timezones(local_label: str = "System Local Time") -> list[tuple[str, str]]:
    """Return selectable (iana_id, display_label) pairs using stdlib zoneinfo."""
    items: list[tuple[str, str]] = [("", local_label)]
    avail: set[str] = set()
    if available_timezones is not None:
        try:
            avail = set(available_timezones())
        except Exception:
            avail = set()
    seen: set[str] = set()
    for tz in CURATED_CLOCK_TIMEZONES:
        if not avail or tz in avail:
            seen.add(tz)
            items.append((tz, tz.replace("_", " ")))
    if avail:
        for tz in sorted(avail):
            if tz in seen or "/" not in tz:
                continue
            if tz.startswith(("Etc/", "posix/", "right/", "SystemV/")):
                continue
            seen.add(tz)
            items.append((tz, tz.replace("_", " ")))
    return items


def get_clock_now(timezone_name: str = "") -> datetime.datetime:
    """Return current datetime in the specified IANA timezone (falling back to local)."""
    tz = (timezone_name or "").strip()
    if tz and ZoneInfo is not None:
        try:
            return datetime.datetime.now(ZoneInfo(tz))
        except Exception:
            pass
    return datetime.datetime.now()


def toggle_bullet_lines(text: str) -> str:
    """Toggle `• ` bullet prefixes on all lines in a Sticky Notes text block."""
    lines = text.split("\n")
    non_empty = [ln for ln in lines if ln.strip()]
    all_bulleted = bool(non_empty) and all(ln.lstrip().startswith("• ") for ln in non_empty)
    out: list[str] = []
    for ln in lines:
        if not ln.strip():
            out.append(ln)
            continue
        if all_bulleted:
            idx = ln.find("• ")
            out.append(ln[:idx] + ln[idx + 2 :] if idx != -1 else ln)
        else:
            if ln.lstrip().startswith("• "):
                out.append(ln)
            else:
                lead_len = len(ln) - len(ln.lstrip())
                out.append(ln[:lead_len] + "• " + ln[lead_len:])
    return "\n".join(out)


def _get_session_dbus_async(
    on_bus: Callable[[Any], None],
    *,
    dbus_conn: Any | None = None,
) -> None:
    """Obtain session Gio.DBusConnection asynchronously without blocking GTK main loop."""
    if dbus_conn is not None:
        on_bus(dbus_conn)
        return
    # Support Gio.DBus.session (mocked or GJS-style binding) when present
    dbus_ns = getattr(Gio, "DBus", None)
    sess = getattr(dbus_ns, "session", None) if dbus_ns is not None else None
    if sess is not None and hasattr(sess, "call"):
        on_bus(sess)
        return
    bus_get = getattr(Gio, "bus_get", None)
    bus_type = getattr(getattr(Gio, "BusType", None), "SESSION", None)
    if bus_get is None or bus_type is None:
        return

    def _on_ready(_src: Any, res: Any) -> None:
        try:
            conn = Gio.bus_get_finish(res)
        except Exception:
            return
        if conn is not None:
            on_bus(conn)

    try:
        bus_get(bus_type, None, _on_ready)
    except Exception:
        pass


def shell_bridge_call_async(
    method: str,
    params: Any,
    *,
    reply_type: Any = None,
    on_result: Callable[[Any], None] | None = None,
    dbus_conn: Any | None = None,
) -> None:
    """Invoke org.aero7.ShellBridge asynchronously on session bus with safe fallback."""
    flags = getattr(getattr(Gio, "DBusCallFlags", None), "NONE", 0)

    def _invoke_on_bus(conn: Any, bus_name: str, fallback_bus: str | None) -> None:
        def _on_finish(source: Any, res: Any) -> None:
            try:
                reply = source.call_finish(res)
            except Exception:
                if fallback_bus is not None:
                    _invoke_on_bus(conn, fallback_bus, None)
                return
            if on_result is not None:
                try:
                    on_result(reply)
                except Exception:
                    pass

        try:
            conn.call(
                bus_name,
                SHELL_BRIDGE_OBJECT_PATH,
                SHELL_BRIDGE_INTERFACE,
                method,
                params,
                reply_type,
                flags,
                1500,
                None,
                _on_finish,
            )
        except Exception:
            if fallback_bus is not None:
                _invoke_on_bus(conn, fallback_bus, None)

    _get_session_dbus_async(
        lambda conn: _invoke_on_bus(conn, SHELL_BRIDGE_BUS_NAME, SHELL_BRIDGE_ALT_BUS_NAME),
        dbus_conn=dbus_conn,
    )


def shell_bridge_set_window_above(
    window_id: str,
    above: bool,
    *,
    dbus_conn: Any | None = None,
    on_done: Callable[[bool], None] | None = None,
) -> None:
    """Ask Aero7 ShellBridge to toggle Mutter `always-above` for a Wayland window."""
    if not window_id:
        return
    try:
        variant = GLib.Variant("(sb)", (str(window_id), bool(above)))
    except Exception:
        return

    def _cb(reply: Any) -> None:
        if on_done is None:
            return
        ok = True
        try:
            unpacked = reply.unpack() if reply is not None else ()
            if unpacked:
                ok = bool(unpacked[0])
        except Exception:
            pass
        on_done(ok)

    shell_bridge_call_async("SetWindowAbove", variant, on_result=_cb, dbus_conn=dbus_conn)


def shell_bridge_move_window(
    window_id: str,
    x: int,
    y: int,
    *,
    dbus_conn: Any | None = None,
    on_done: Callable[[bool], None] | None = None,
    socket_path: Path | None = None,
) -> None:
    """Move a Wayland gadget via `aero7-dwm` portal socket or `org.aero7.ShellBridge` D-Bus."""
    if not window_id:
        return

    sock = socket_path if socket_path is not None else default_dwm_portal_socket()
    try:
        has_portal = sock.exists()
    except OSError:
        has_portal = False

    if has_portal:
        def _portal_worker() -> None:
            ok = dwm_portal_move_window(GADGETS_APP_ID, str(window_id), int(x), int(y), socket_path=sock)
            if ok:
                if on_done is not None:
                    GLib.idle_add(lambda: (on_done(True), False)[1])
                return
            GLib.idle_add(
                lambda: (
                    _shell_bridge_move_window_dbus(window_id, x, y, dbus_conn=dbus_conn, on_done=on_done),
                    False,
                )[1]
            )

        threading.Thread(target=_portal_worker, name="aero7-gadget-portal-move", daemon=True).start()
        return

    _shell_bridge_move_window_dbus(window_id, x, y, dbus_conn=dbus_conn, on_done=on_done)


def _shell_bridge_move_window_dbus(
    window_id: str,
    x: int,
    y: int,
    *,
    dbus_conn: Any | None = None,
    on_done: Callable[[bool], None] | None = None,
) -> None:
    try:
        variant = GLib.Variant("(sii)", (str(window_id), int(x), int(y)))
    except Exception:
        return

    def _cb(reply: Any) -> None:
        if on_done is None:
            return
        ok = True
        try:
            unpacked = reply.unpack() if reply is not None else ()
            if unpacked:
                ok = bool(unpacked[0])
        except Exception:
            pass
        on_done(ok)

    shell_bridge_call_async("MoveWindow", variant, on_result=_cb, dbus_conn=dbus_conn)


def shell_bridge_get_window_geometry(
    window_id: str,
    callback: Callable[[int, int, int, int], None],
    *,
    dbus_conn: Any | None = None,
    socket_path: Path | None = None,
) -> None:
    """Query real Wayland `(x, y, w, h)` geometry via `aero7-dwm` portal socket or `org.aero7.ShellBridge`."""
    if not window_id:
        return

    sock = socket_path if socket_path is not None else default_dwm_portal_socket()
    try:
        has_portal = sock.exists()
    except OSError:
        has_portal = False

    if has_portal:
        def _portal_worker() -> None:
            geom = dwm_portal_get_window_geometry(GADGETS_APP_ID, str(window_id), socket_path=sock)
            if geom is not None:
                gx, gy, gw, gh = geom
                GLib.idle_add(lambda: (callback(gx, gy, gw, gh), False)[1])
                return
            GLib.idle_add(
                lambda: (
                    _shell_bridge_get_geom_dbus(window_id, callback, dbus_conn=dbus_conn),
                    False,
                )[1]
            )

        threading.Thread(target=_portal_worker, name="aero7-gadget-portal-geom", daemon=True).start()
        return

    _shell_bridge_get_geom_dbus(window_id, callback, dbus_conn=dbus_conn)


def _shell_bridge_get_geom_dbus(
    window_id: str,
    callback: Callable[[int, int, int, int], None],
    *,
    dbus_conn: Any | None = None,
) -> None:
    try:
        variant = GLib.Variant("(s)", (str(window_id),))
    except Exception:
        return

    def _cb(reply: Any) -> None:
        if reply is None:
            return
        try:
            raw = reply.unpack()
        except Exception:
            return
        if not isinstance(raw, tuple):
            return
        if len(raw) == 5 and isinstance(raw[0], bool):
            ok, x, y, w, h = raw
            if ok:
                callback(int(x), int(y), int(w), int(h))
        elif len(raw) >= 4 and all(isinstance(v, (int, float)) for v in raw[:4]):
            callback(int(raw[0]), int(raw[1]), int(raw[2]), int(raw[3]))
        elif len(raw) == 2 and all(isinstance(v, (int, float)) for v in raw):
            callback(int(raw[0]), int(raw[1]), 0, 0)

    shell_bridge_call_async("GetWindowGeometry", variant, on_result=_cb, dbus_conn=dbus_conn)


def _resolve_floating_window(widget: Gtk.Widget) -> "FloatingGadgetWindow | None":
    fw = getattr(widget, "_floating_win", None)
    if isinstance(fw, FloatingGadgetWindow):
        return fw
    try:
        root = widget.get_root()
        if isinstance(root, FloatingGadgetWindow):
            return root
    except Exception:
        pass
    return None


def _append_floating_window_menu_items(
    widget: Gtk.Widget,
    pop: Win32MenuPopover,
    i18n: BaseI18n,
) -> None:
    """Append Win7 floating gadget `Always on top` + `Opacity (20..100%)` menu items."""
    win = _resolve_floating_window(widget)
    if win is None:
        return

    _add_pop_item(
        pop,
        i18n.t("menu.always_on_top"),
        win.toggle_always_on_top,
        checked=win.always_on_top,
    )

    def _build_opacity_sub(sub: Win32MenuPopover) -> None:
        cur_pct = win.opacity_percent
        for pct in GADGET_OPACITY_LEVELS:
            _add_pop_item(
                sub,
                f"{pct}%",
                lambda p=pct: win.set_gadget_opacity(p / 100.0),
                checked=(cur_pct == pct),
                radio=True,
            )

    pop.add_submenu(i18n.t("menu.opacity"), _build_opacity_sub)
    pop.add_separator()


# ---------------------------------------------------------------------------
# Gadget 1: ClockGadget (156x156px, 8 Switchable Classic Windows 7 Faces)
# ---------------------------------------------------------------------------


def draw_clock_dial_static(
    cr: cairo.Context,
    w: float,
    h: float,
    face_index: int,
    *,
    day: int = 1,
    clock_name: str = "",
) -> None:
    """Render static clock bezel, dial background, ticks, and numerals into (w, h)."""
    base = 156.0
    scale = min(w / base, h / base)
    cr.save()
    cr.translate((w - base * scale) / 2.0, (h - base * scale) / 2.0)
    cr.scale(scale, scale)

    cx, cy = 78.0, 76.0
    r_outer = 64.0
    r_face = 56.2
    face = face_index % CLOCK_FACE_COUNT

    # 1. Soft ambient drop shadow
    if face == 4:  # Traditional Square rounded-rect shadow
        _draw_rrect_drop_shadow(
            cr,
            cx - r_outer + 3.0,
            cy - r_outer + 3.0,
            (r_outer - 3.0) * 2.0,
            (r_outer - 3.0) * 2.0,
            13.0,
            dy=4.0,
            layers=6,
            max_alpha=0.34,
        )
    else:
        _draw_circle_drop_shadow(cr, cx, cy, r_outer, dy=4.2, spread=9.5, alpha=0.42 if face != 2 else 0.30)

    # 2. Outer metallic / glass / wood / enamel bezel (8 distinct Win7 faces)
    if face == 0:  # Modern Silver
        bezel = cairo.LinearGradient(cx - r_outer, cy - r_outer, cx + r_outer, cy + r_outer)
        bezel.add_color_stop_rgb(0.00, 0.96, 0.97, 0.99)
        bezel.add_color_stop_rgb(0.22, 0.78, 0.83, 0.88)
        bezel.add_color_stop_rgb(0.46, 0.48, 0.54, 0.60)
        bezel.add_color_stop_rgb(0.72, 0.87, 0.90, 0.94)
        bezel.add_color_stop_rgb(1.00, 0.44, 0.50, 0.56)
        cr.arc(cx, cy, r_outer, 0, 2 * math.pi)
        cr.set_source(bezel)
        cr.fill()

        cr.arc(cx, cy, r_outer - 0.5, 0, 2 * math.pi)
        cr.set_source_rgba(0.16, 0.22, 0.29, 0.82)
        cr.set_line_width(1.1)
        cr.stroke()

        cr.arc(cx, cy, r_outer - 2.2, 0, 2 * math.pi)
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.78)
        cr.set_line_width(1.2)
        cr.stroke()

        inner_bez = cairo.LinearGradient(cx, cy - r_face - 4, cx, cy + r_face + 4)
        inner_bez.add_color_stop_rgb(0.0, 0.46, 0.52, 0.60)
        inner_bez.add_color_stop_rgb(0.5, 0.86, 0.90, 0.94)
        inner_bez.add_color_stop_rgb(1.0, 0.96, 0.98, 1.00)
        cr.arc(cx, cy, r_face + 3.0, 0, 2 * math.pi)
        cr.set_source(inner_bez)
        cr.fill()

    elif face == 1:  # Classic Roman (Antique Bronze / Gold)
        bezel = cairo.LinearGradient(cx - r_outer, cy - r_outer, cx + r_outer, cy + r_outer)
        bezel.add_color_stop_rgb(0.00, 0.97, 0.89, 0.68)
        bezel.add_color_stop_rgb(0.24, 0.80, 0.63, 0.32)
        bezel.add_color_stop_rgb(0.48, 0.46, 0.33, 0.13)
        bezel.add_color_stop_rgb(0.76, 0.88, 0.74, 0.44)
        bezel.add_color_stop_rgb(1.00, 0.38, 0.26, 0.09)
        cr.arc(cx, cy, r_outer, 0, 2 * math.pi)
        cr.set_source(bezel)
        cr.fill()

        cr.arc(cx, cy, r_outer - 0.5, 0, 2 * math.pi)
        cr.set_source_rgba(0.28, 0.18, 0.06, 0.88)
        cr.set_line_width(1.2)
        cr.stroke()

        cr.arc(cx, cy, r_outer - 2.3, 0, 2 * math.pi)
        cr.set_source_rgba(1.0, 0.96, 0.82, 0.72)
        cr.set_line_width(1.1)
        cr.stroke()

        inner_bez = cairo.LinearGradient(cx, cy - r_face - 3, cx, cy + r_face + 3)
        inner_bez.add_color_stop_rgb(0.0, 0.42, 0.29, 0.12)
        inner_bez.add_color_stop_rgb(1.0, 0.94, 0.84, 0.56)
        cr.arc(cx, cy, r_face + 2.8, 0, 2 * math.pi)
        cr.set_source(inner_bez)
        cr.fill()

    elif face == 2:  # Aero Blue Glass (Translucent Sapphire Crystal)
        bezel = cairo.LinearGradient(cx, cy - r_outer, cx, cy + r_outer)
        bezel.add_color_stop_rgba(0.00, 0.86, 0.96, 1.00, 0.82)
        bezel.add_color_stop_rgba(0.45, 0.36, 0.68, 0.94, 0.66)
        bezel.add_color_stop_rgba(0.55, 0.16, 0.44, 0.76, 0.72)
        bezel.add_color_stop_rgba(1.00, 0.46, 0.84, 1.00, 0.78)
        cr.arc(cx, cy, r_outer, 0, 2 * math.pi)
        cr.set_source(bezel)
        cr.fill()

        cr.arc(cx, cy, r_outer - 0.5, 0, 2 * math.pi)
        cr.set_source_rgba(0.08, 0.28, 0.52, 0.86)
        cr.set_line_width(1.2)
        cr.stroke()

        cr.arc(cx, cy, r_outer - 1.9, 0, 2 * math.pi)
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.86)
        cr.set_line_width(1.2)
        cr.stroke()

    elif face == 3:  # Dark Chrono (Obsidian-Carbon)
        bezel = cairo.LinearGradient(cx - r_outer, cy - r_outer, cx + r_outer, cy + r_outer)
        bezel.add_color_stop_rgb(0.00, 0.46, 0.51, 0.58)
        bezel.add_color_stop_rgb(0.28, 0.19, 0.22, 0.27)
        bezel.add_color_stop_rgb(0.54, 0.08, 0.10, 0.13)
        bezel.add_color_stop_rgb(0.80, 0.30, 0.35, 0.42)
        bezel.add_color_stop_rgb(1.00, 0.10, 0.12, 0.16)
        cr.arc(cx, cy, r_outer, 0, 2 * math.pi)
        cr.set_source(bezel)
        cr.fill()

        cr.arc(cx, cy, r_outer - 0.6, 0, 2 * math.pi)
        cr.set_source_rgba(0.04, 0.05, 0.08, 0.95)
        cr.set_line_width(1.2)
        cr.stroke()

        cr.arc(cx, cy, r_outer - 2.3, 0, 2 * math.pi)
        cr.set_source_rgba(0.75, 0.84, 0.94, 0.45)
        cr.set_line_width(1.0)
        cr.stroke()

        cr.arc(cx, cy, r_face + 2.6, 0, 2 * math.pi)
        cr.set_source_rgba(0.05, 0.07, 0.10, 0.96)
        cr.fill()

    elif face == 4:  # Traditional Square (Mahogany Wood & Gilt Brass)
        sq = r_outer - 3.0
        _rounded_rect(cr, cx - sq, cy - sq, sq * 2.0, sq * 2.0, 13.0)
        wood = cairo.LinearGradient(cx - sq, cy - sq, cx + sq, cy + sq)
        wood.add_color_stop_rgb(0.00, 0.54, 0.30, 0.16)
        wood.add_color_stop_rgb(0.32, 0.39, 0.20, 0.10)
        wood.add_color_stop_rgb(0.68, 0.48, 0.25, 0.13)
        wood.add_color_stop_rgb(1.00, 0.24, 0.11, 0.05)
        cr.set_source(wood)
        cr.fill_preserve()
        cr.set_source_rgba(0.16, 0.07, 0.03, 0.92)
        cr.set_line_width(1.3)
        cr.stroke()

        # Inner gilt brass molding
        _rounded_rect(cr, cx - sq + 4.0, cy - sq + 4.0, (sq - 4.0) * 2.0, (sq - 4.0) * 2.0, 9.5)
        cr.set_source_rgba(0.89, 0.75, 0.44, 0.72)
        cr.set_line_width(1.4)
        cr.stroke()

        # Circular brass dial collar inside square wood housing
        collar = cairo.LinearGradient(cx, cy - r_face - 2, cx, cy + r_face + 2)
        collar.add_color_stop_rgb(0.0, 0.93, 0.81, 0.52)
        collar.add_color_stop_rgb(0.5, 0.64, 0.48, 0.21)
        collar.add_color_stop_rgb(1.0, 0.95, 0.85, 0.58)
        cr.arc(cx, cy, r_face - 1.2, 0, 2 * math.pi)
        cr.set_source(collar)
        cr.fill()

    elif face == 5:  # Botanical Pearl (Rose Enamel & Champagne Filigree)
        bezel = cairo.LinearGradient(cx - r_outer, cy - r_outer, cx + r_outer, cy + r_outer)
        bezel.add_color_stop_rgb(0.00, 0.99, 0.92, 0.94)
        bezel.add_color_stop_rgb(0.35, 0.92, 0.72, 0.79)
        bezel.add_color_stop_rgb(0.65, 0.79, 0.52, 0.62)
        bezel.add_color_stop_rgb(1.00, 0.95, 0.80, 0.86)
        cr.arc(cx, cy, r_outer, 0, 2 * math.pi)
        cr.set_source(bezel)
        cr.fill()

        cr.arc(cx, cy, r_outer - 0.6, 0, 2 * math.pi)
        cr.set_source_rgba(0.55, 0.30, 0.40, 0.80)
        cr.set_line_width(1.1)
        cr.stroke()

        cr.arc(cx, cy, r_outer - 2.3, 0, 2 * math.pi)
        cr.set_source_rgba(1.0, 0.98, 0.99, 0.85)
        cr.set_line_width(1.2)
        cr.stroke()

        cr.arc(cx, cy, r_face + 2.4, 0, 2 * math.pi)
        cr.set_source_rgba(0.86, 0.68, 0.74, 0.90)
        cr.fill()

    elif face == 6:  # Novelty Mint (Glossy Emerald-Teal Acrylic)
        bezel = cairo.LinearGradient(cx, cy - r_outer, cx, cy + r_outer)
        bezel.add_color_stop_rgb(0.00, 0.72, 0.96, 0.88)
        bezel.add_color_stop_rgb(0.35, 0.22, 0.76, 0.64)
        bezel.add_color_stop_rgb(0.65, 0.08, 0.56, 0.48)
        bezel.add_color_stop_rgb(1.00, 0.28, 0.84, 0.72)
        cr.arc(cx, cy, r_outer, 0, 2 * math.pi)
        cr.set_source(bezel)
        cr.fill()

        cr.arc(cx, cy, r_outer - 0.6, 0, 2 * math.pi)
        cr.set_source_rgba(0.04, 0.34, 0.28, 0.86)
        cr.set_line_width(1.2)
        cr.stroke()

        cr.arc(cx, cy, r_outer - 2.2, 0, 2 * math.pi)
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.80)
        cr.set_line_width(1.2)
        cr.stroke()

    else:  # 7: Studio Slate (Minimalist Brushed Titanium)
        bezel = cairo.LinearGradient(cx - r_outer, cy - r_outer, cx + r_outer, cy + r_outer)
        bezel.add_color_stop_rgb(0.00, 0.82, 0.85, 0.89)
        bezel.add_color_stop_rgb(0.38, 0.54, 0.58, 0.64)
        bezel.add_color_stop_rgb(0.70, 0.72, 0.76, 0.81)
        bezel.add_color_stop_rgb(1.00, 0.36, 0.40, 0.46)
        cr.arc(cx, cy, r_outer, 0, 2 * math.pi)
        cr.set_source(bezel)
        cr.fill()

        cr.arc(cx, cy, r_outer - 0.6, 0, 2 * math.pi)
        cr.set_source_rgba(0.20, 0.23, 0.28, 0.86)
        cr.set_line_width(1.0)
        cr.stroke()

    # 3. Dial face background
    dial_r = r_face - 3.6 if face == 4 else (r_face + 2.0 if face == 7 else r_face)
    if face == 0:
        dial = cairo.RadialGradient(cx, cy - 10, 4, cx, cy, dial_r)
        dial.add_color_stop_rgb(0.00, 1.00, 1.00, 1.00)
        dial.add_color_stop_rgb(0.76, 0.95, 0.97, 0.99)
        dial.add_color_stop_rgb(1.00, 0.84, 0.88, 0.93)
        cr.arc(cx, cy, dial_r, 0, 2 * math.pi)
        cr.set_source(dial)
        cr.fill()

        rim = cairo.RadialGradient(cx, cy + 2, dial_r - 6, cx, cy, dial_r)
        rim.add_color_stop_rgba(0.0, 0.08, 0.15, 0.24, 0.0)
        rim.add_color_stop_rgba(1.0, 0.08, 0.15, 0.24, 0.28)
        cr.arc(cx, cy, dial_r, 0, 2 * math.pi)
        cr.set_source(rim)
        cr.fill()

    elif face == 1:
        dial = cairo.RadialGradient(cx, cy - 8, 4, cx, cy, dial_r)
        dial.add_color_stop_rgb(0.00, 1.00, 0.99, 0.95)
        dial.add_color_stop_rgb(0.74, 0.97, 0.93, 0.84)
        dial.add_color_stop_rgb(1.00, 0.86, 0.78, 0.62)
        cr.arc(cx, cy, dial_r, 0, 2 * math.pi)
        cr.set_source(dial)
        cr.fill()

        cr.set_source_rgba(0.42, 0.32, 0.18, 0.52)
        cr.set_line_width(0.8)
        cr.arc(cx, cy, dial_r - 3.6, 0, 2 * math.pi)
        cr.stroke()
        cr.arc(cx, cy, dial_r - 7.0, 0, 2 * math.pi)
        cr.stroke()

    elif face == 2:
        dial = cairo.RadialGradient(cx, cy - 6, 4, cx, cy, dial_r)
        dial.add_color_stop_rgba(0.00, 0.09, 0.34, 0.64, 0.74)
        dial.add_color_stop_rgba(0.68, 0.05, 0.22, 0.46, 0.80)
        dial.add_color_stop_rgba(1.00, 0.03, 0.13, 0.30, 0.88)
        cr.arc(cx, cy, dial_r, 0, 2 * math.pi)
        cr.set_source(dial)
        cr.fill()

        aurora = cairo.RadialGradient(cx, cy + 36, 4, cx, cy + 34, 42)
        aurora.add_color_stop_rgba(0.0, 0.38, 0.90, 1.0, 0.46)
        aurora.add_color_stop_rgba(0.55, 0.18, 0.66, 0.98, 0.20)
        aurora.add_color_stop_rgba(1.0, 0.10, 0.44, 0.88, 0.0)
        cr.save()
        cr.arc(cx, cy, dial_r, 0, 2 * math.pi)
        cr.clip()
        cr.set_source(aurora)
        cr.rectangle(cx - dial_r, cy - dial_r, dial_r * 2, dial_r * 2)
        cr.fill()
        cr.restore()

    elif face == 3:  # Dark Chrono
        dial = cairo.RadialGradient(cx, cy - 8, 4, cx, cy, dial_r)
        dial.add_color_stop_rgb(0.00, 0.14, 0.17, 0.22)
        dial.add_color_stop_rgb(0.70, 0.08, 0.10, 0.14)
        dial.add_color_stop_rgb(1.00, 0.04, 0.05, 0.07)
        cr.arc(cx, cy, dial_r, 0, 2 * math.pi)
        cr.set_source(dial)
        cr.fill()

        cr.arc(cx, cy, dial_r - 14.0, 0, 2 * math.pi)
        cr.set_source_rgba(0.24, 0.72, 1.0, 0.16)
        cr.set_line_width(0.8)
        cr.stroke()

    elif face == 4:  # Traditional Square cream dial
        dial = cairo.RadialGradient(cx, cy - 8, 4, cx, cy, dial_r)
        dial.add_color_stop_rgb(0.00, 1.00, 0.99, 0.94)
        dial.add_color_stop_rgb(0.78, 0.96, 0.93, 0.84)
        dial.add_color_stop_rgb(1.00, 0.87, 0.81, 0.69)
        cr.arc(cx, cy, dial_r, 0, 2 * math.pi)
        cr.set_source(dial)
        cr.fill()

        cr.arc(cx, cy, dial_r - 3.0, 0, 2 * math.pi)
        cr.set_source_rgba(0.45, 0.34, 0.18, 0.45)
        cr.set_line_width(0.8)
        cr.stroke()

    elif face == 5:  # Botanical Pearl blush dial + 8-petal floral filigree
        dial = cairo.RadialGradient(cx, cy - 6, 4, cx, cy, dial_r)
        dial.add_color_stop_rgb(0.00, 1.00, 0.98, 0.99)
        dial.add_color_stop_rgb(0.70, 0.99, 0.93, 0.96)
        dial.add_color_stop_rgb(1.00, 0.93, 0.82, 0.87)
        cr.arc(cx, cy, dial_r, 0, 2 * math.pi)
        cr.set_source(dial)
        cr.fill()

        # Subtle 8-petal floral rosette motif
        for p in range(8):
            ang = p * math.pi / 4.0
            cr.save()
            cr.translate(cx, cy)
            cr.rotate(ang)
            cr.scale(1.0, 0.42)
            cr.arc(16.0, 0.0, 13.0, 0, 2 * math.pi)
            cr.set_source_rgba(0.86, 0.56, 0.67, 0.20)
            cr.fill_preserve()
            cr.set_source_rgba(0.78, 0.46, 0.58, 0.30)
            cr.set_line_width(0.7)
            cr.stroke()
            cr.restore()

    elif face == 6:  # Novelty Mint crisp white dial + emerald ring
        dial = cairo.RadialGradient(cx, cy - 10, 4, cx, cy, dial_r)
        dial.add_color_stop_rgb(0.00, 1.00, 1.00, 1.00)
        dial.add_color_stop_rgb(0.82, 0.94, 0.99, 0.97)
        dial.add_color_stop_rgb(1.00, 0.84, 0.95, 0.91)
        cr.arc(cx, cy, dial_r, 0, 2 * math.pi)
        cr.set_source(dial)
        cr.fill()

        cr.arc(cx, cy, dial_r - 2.5, 0, 2 * math.pi)
        cr.set_source_rgba(0.10, 0.64, 0.54, 0.42)
        cr.set_line_width(1.6)
        cr.stroke()

    else:  # 7: Studio Slate minimalist matte silver-gray dial
        dial = cairo.RadialGradient(cx, cy - 8, 4, cx, cy, dial_r)
        dial.add_color_stop_rgb(0.00, 0.95, 0.96, 0.98)
        dial.add_color_stop_rgb(0.74, 0.87, 0.89, 0.92)
        dial.add_color_stop_rgb(1.00, 0.77, 0.80, 0.85)
        cr.arc(cx, cy, dial_r, 0, 2 * math.pi)
        cr.set_source(dial)
        cr.fill()

    # 4. Tick marks & numerals
    for i in range(60):
        angle = (i * 6.0 - 90.0) * math.pi / 180.0
        ca, sa = math.cos(angle), math.sin(angle)
        is_hour = (i % 5 == 0)
        is_cardinal = (i % 15 == 0)

        if face == 0:
            r1 = dial_r - (9.5 if is_hour else 5.8)
            r2 = dial_r - 2.6
            cr.set_line_cap(cairo.LINE_CAP_ROUND)
            cr.set_line_width(2.3 if is_cardinal else (1.7 if is_hour else 0.85))
            cr.set_source_rgba(0.11, 0.16, 0.22, 0.94 if is_hour else 0.45)
        elif face == 1:
            r1 = dial_r - (7.0 if is_hour else 6.8)
            r2 = dial_r - 3.6
            cr.set_line_cap(cairo.LINE_CAP_BUTT)
            cr.set_line_width(1.6 if is_hour else 0.7)
            cr.set_source_rgba(0.24, 0.17, 0.09, 0.88 if is_hour else 0.42)
        elif face == 2:
            r1 = dial_r - (9.4 if is_hour else 5.6)
            r2 = dial_r - 2.6
            cr.set_line_cap(cairo.LINE_CAP_ROUND)
            cr.set_line_width(2.2 if is_cardinal else (1.6 if is_hour else 0.8))
            cr.set_source_rgba(0.76, 0.96, 1.0, 0.95 if is_hour else 0.45)
        elif face == 3:
            r1 = dial_r - (9.6 if is_hour else 5.5)
            r2 = dial_r - 2.4
            cr.set_line_cap(cairo.LINE_CAP_ROUND)
            cr.set_line_width(2.3 if is_cardinal else (1.6 if is_hour else 0.8))
            if is_hour:
                cr.set_source_rgba(0.22, 0.76, 1.0, 0.96)
            else:
                cr.set_source_rgba(0.62, 0.70, 0.80, 0.40)
        elif face == 4:
            r1 = dial_r - (7.2 if is_hour else 5.0)
            r2 = dial_r - 3.0
            cr.set_line_cap(cairo.LINE_CAP_BUTT)
            cr.set_line_width(1.7 if is_hour else 0.75)
            cr.set_source_rgba(0.26, 0.16, 0.08, 0.88 if is_hour else 0.42)
        elif face == 5:
            if not is_hour:
                continue
            r1 = dial_r - (7.8 if is_cardinal else 5.4)
            r2 = dial_r - 3.2
            cr.set_line_cap(cairo.LINE_CAP_ROUND)
            cr.set_line_width(2.0 if is_cardinal else 1.4)
            cr.set_source_rgba(0.66, 0.34, 0.46, 0.86)
        elif face == 6:
            r1 = dial_r - (9.2 if is_hour else 5.4)
            r2 = dial_r - 3.0
            cr.set_line_cap(cairo.LINE_CAP_ROUND)
            cr.set_line_width(2.4 if is_cardinal else (1.6 if is_hour else 0.8))
            cr.set_source_rgba(0.06, 0.48, 0.40, 0.92 if is_hour else 0.36)
        else:  # Studio Slate minimalist batons
            r1 = dial_r - (12.5 if is_cardinal else (9.5 if is_hour else 4.2))
            r2 = dial_r - 2.6
            cr.set_line_cap(cairo.LINE_CAP_BUTT)
            cr.set_line_width(2.6 if is_cardinal else (1.8 if is_hour else 0.7))
            cr.set_source_rgba(0.14, 0.18, 0.24, 0.92 if is_hour else 0.34)

        cr.move_to(cx + ca * r1, cy + sa * r1)
        cr.line_to(cx + ca * r2, cy + sa * r2)
        cr.stroke()

    if face == 0:
        num_r = dial_r - 17.5
        for txt, deg in (("12", -90), ("3", 0), ("6", 90), ("9", 180)):
            rad = math.radians(deg)
            _draw_pango_text(
                cr,
                txt,
                cx + math.cos(rad) * num_r,
                cy + math.sin(rad) * num_r,
                13.5,
                (0.11, 0.16, 0.23, 0.96),
                weight=Pango.Weight.BOLD,
            )
        _draw_pango_text(
            cr,
            "AERO 7",
            cx,
            cy - 18.5,
            6.2,
            (0.38, 0.46, 0.56, 0.72),
            weight=Pango.Weight.SEMIBOLD,
        )
    elif face == 1:
        num_r = dial_r - 16.5
        for txt, deg in (("XII", -90), ("III", 0), ("VI", 90), ("IX", 180)):
            rad = math.radians(deg)
            _draw_pango_text(
                cr,
                txt,
                cx + math.cos(rad) * num_r,
                cy + math.sin(rad) * num_r,
                12.2,
                (0.22, 0.14, 0.06, 0.96),
                family="Georgia, Noto Serif, DejaVu Serif, serif",
                weight=Pango.Weight.BOLD,
            )
        for hr in (1, 2, 4, 5, 7, 8, 10, 11):
            rad = math.radians(hr * 30 - 90)
            cr.arc(cx + math.cos(rad) * (num_r + 1.2), cy + math.sin(rad) * (num_r + 1.2), 1.5, 0, 2 * math.pi)
            cr.set_source_rgba(0.45, 0.31, 0.12, 0.78)
            cr.fill()
    elif face == 2:
        num_r = dial_r - 17.5
        for txt, deg in (("12", -90), ("3", 0), ("6", 90), ("9", 180)):
            rad = math.radians(deg)
            _draw_pango_text(
                cr,
                txt,
                cx + math.cos(rad) * num_r,
                cy + math.sin(rad) * num_r,
                13.2,
                (0.95, 0.99, 1.0, 0.98),
                weight=Pango.Weight.BOLD,
                shadow_rgba=(0.06, 0.45, 0.85, 0.78),
                shadow_dy=0.8,
            )
    elif face == 3:  # Dark Chrono
        num_r = dial_r - 17.5
        for txt, deg in (("12", -90), ("3", 0), ("6", 90), ("9", 180)):
            rad = math.radians(deg)
            _draw_pango_text(
                cr,
                txt,
                cx + math.cos(rad) * num_r,
                cy + math.sin(rad) * num_r,
                12.4,
                (0.88, 0.93, 0.98, 0.96),
                weight=Pango.Weight.BOLD,
            )
        dx, dy_box, dw, dh = cx - 9.5, cy + 16.5, 19.0, 12.5
        _rounded_rect(cr, dx, dy_box, dw, dh, 2.0)
        cr.set_source_rgb(0.03, 0.04, 0.06)
        cr.fill_preserve()
        cr.set_source_rgba(0.28, 0.76, 1.0, 0.65)
        cr.set_line_width(0.8)
        cr.stroke()
        _draw_pango_text(
            cr,
            f"{day:02d}",
            cx,
            dy_box + dh / 2.0,
            8.2,
            (0.86, 0.96, 1.0, 0.96),
            family="Consolas, DejaVu Sans Mono, monospace",
            weight=Pango.Weight.BOLD,
        )
    elif face == 4:  # Traditional Square full 1-12 serif numerals
        num_r = dial_r - 13.5
        for hr in range(1, 13):
            rad = math.radians(hr * 30 - 90)
            _draw_pango_text(
                cr,
                str(hr),
                cx + math.cos(rad) * num_r,
                cy + math.sin(rad) * num_r,
                9.8,
                (0.22, 0.12, 0.05, 0.96),
                family="Georgia, Noto Serif, DejaVu Serif, serif",
                weight=Pango.Weight.BOLD,
            )
    elif face == 5:  # Botanical Pearl
        num_r = dial_r - 16.5
        for txt, deg in (("XII", -90), ("III", 0), ("VI", 90), ("IX", 180)):
            rad = math.radians(deg)
            _draw_pango_text(
                cr,
                txt,
                cx + math.cos(rad) * num_r,
                cy + math.sin(rad) * num_r,
                11.4,
                (0.56, 0.24, 0.36, 0.94),
                family="Georgia, Noto Serif, DejaVu Serif, serif",
                weight=Pango.Weight.SEMIBOLD,
            )
    elif face == 6:  # Novelty Mint
        num_r = dial_r - 17.5
        for txt, deg in (("12", -90), ("3", 0), ("6", 90), ("9", 180)):
            rad = math.radians(deg)
            _draw_pango_text(
                cr,
                txt,
                cx + math.cos(rad) * num_r,
                cy + math.sin(rad) * num_r,
                14.0,
                (0.05, 0.42, 0.35, 0.96),
                weight=Pango.Weight.BOLD,
            )
    # face == 7 (Studio Slate) intentionally has clean numeral-free minimalist batons

    # Optional user-configured Win7 Clock Name label
    label_txt = (clock_name or "").strip()
    if label_txt:
        label_y = cy - 17.5 if face == 3 else cy + 20.5
        lbl_col = (
            (0.92, 0.98, 1.0, 0.92)
            if face in (2, 3)
            else (0.18, 0.26, 0.36, 0.88)
        )
        _draw_pango_text(
            cr,
            label_txt[:18],
            cx,
            label_y,
            7.8,
            lbl_col,
            weight=Pango.Weight.SEMIBOLD,
        )

    cr.restore()


def draw_clock_hands_and_glare(
    cr: cairo.Context,
    w: float,
    h: float,
    face_index: int,
    now: datetime.datetime,
    *,
    show_seconds: bool = True,
) -> None:
    """Render dynamic clock hands, center hub pin, and sapphire dome glare into (w, h)."""
    base = 156.0
    scale = min(w / base, h / base)
    cr.save()
    cr.translate((w - base * scale) / 2.0, (h - base * scale) / 2.0)
    cr.scale(scale, scale)

    cx, cy = 78.0, 76.0
    r_face = 56.2
    face = face_index % CLOCK_FACE_COUNT

    # 5. Clock hands (with realistic cast drop shadow on dial)
    sec = now.second
    minute = now.minute + (sec / 60.0 if show_seconds else 0.0)
    hour = (now.hour % 12) + minute / 60.0

    ang_hr = math.radians(hour * 30.0 - 90.0)
    ang_min = math.radians(minute * 6.0 - 90.0)
    ang_sec = math.radians(sec * 6.0 - 90.0)

    def _draw_tapered_hand(
        angle: float,
        length: float,
        tail: float,
        base_w: float,
        tip_w: float,
        fill_rgba: tuple[float, float, float, float],
        stripe_rgba: tuple[float, float, float, float] | None = None,
        ornate_ring: bool = False,
    ) -> None:
        cr.save()
        cr.translate(cx + 1.4, cy + 2.0)
        cr.rotate(angle)
        cr.move_to(-tail, -base_w * 0.72)
        cr.line_to(length, -tip_w * 0.5)
        cr.line_to(length + 2.4, 0.0)
        cr.line_to(length, tip_w * 0.5)
        cr.line_to(-tail, base_w * 0.72)
        cr.close_path()
        cr.set_source_rgba(0.0, 0.02, 0.08, 0.30)
        cr.fill()
        cr.restore()

        cr.save()
        cr.translate(cx, cy)
        cr.rotate(angle)
        cr.move_to(-tail, -base_w * 0.72)
        cr.line_to(length, -tip_w * 0.5)
        cr.line_to(length + 2.4, 0.0)
        cr.line_to(length, tip_w * 0.5)
        cr.line_to(-tail, base_w * 0.72)
        cr.close_path()
        cr.set_source_rgba(*fill_rgba)
        cr.fill()

        if ornate_ring:
            ring_x = length * 0.70
            cr.arc(ring_x, 0.0, 2.7, 0, 2 * math.pi)
            cr.set_source_rgba(*fill_rgba)
            cr.set_line_width(1.3)
            cr.stroke()

        if stripe_rgba is not None:
            cr.move_to(4.0, 0.0)
            cr.line_to(length - 3.5, 0.0)
            cr.set_source_rgba(*stripe_rgba)
            cr.set_line_width(max(0.9, tip_w * 0.65))
            cr.set_line_cap(cairo.LINE_CAP_ROUND)
            cr.stroke()
        cr.restore()

    if face == 0:
        _draw_tapered_hand(ang_hr, 32.0, 10.5, 3.6, 1.9, (0.09, 0.12, 0.16, 0.98), (0.94, 0.97, 1.0, 0.70))
        _draw_tapered_hand(ang_min, 45.0, 12.5, 2.9, 1.4, (0.11, 0.15, 0.20, 0.98), (0.94, 0.97, 1.0, 0.70))
        sec_col = (0.84, 0.13, 0.10, 0.98)
    elif face == 1:
        _draw_tapered_hand(ang_hr, 31.0, 9.5, 3.2, 1.3, (0.16, 0.11, 0.06, 0.98), ornate_ring=True)
        _draw_tapered_hand(ang_min, 44.5, 11.5, 2.4, 1.0, (0.18, 0.12, 0.07, 0.98), ornate_ring=True)
        sec_col = (0.68, 0.47, 0.14, 0.96)
    elif face == 2:
        _draw_tapered_hand(ang_hr, 32.0, 10.0, 3.5, 1.8, (0.96, 0.99, 1.0, 0.98), (0.64, 0.92, 1.0, 0.75))
        _draw_tapered_hand(ang_min, 45.0, 12.0, 2.8, 1.3, (0.96, 0.99, 1.0, 0.98), (0.64, 0.92, 1.0, 0.75))
        sec_col = (0.42, 0.92, 1.0, 0.98)
    elif face == 3:
        _draw_tapered_hand(ang_hr, 31.5, 10.0, 3.8, 2.0, (0.82, 0.87, 0.93, 0.98), (0.28, 0.84, 1.0, 0.90))
        _draw_tapered_hand(ang_min, 45.0, 12.0, 3.0, 1.5, (0.86, 0.90, 0.96, 0.98), (0.28, 0.84, 1.0, 0.90))
        sec_col = (1.0, 0.20, 0.16, 0.98)
    elif face == 4:
        _draw_tapered_hand(ang_hr, 28.5, 8.5, 3.4, 1.4, (0.15, 0.10, 0.07, 0.98), ornate_ring=True)
        _draw_tapered_hand(ang_min, 41.0, 10.5, 2.6, 1.1, (0.17, 0.12, 0.08, 0.98), ornate_ring=True)
        sec_col = (0.76, 0.54, 0.16, 0.96)
    elif face == 5:
        _draw_tapered_hand(ang_hr, 31.0, 9.5, 3.2, 1.4, (0.58, 0.24, 0.36, 0.96), (0.98, 0.88, 0.92, 0.72))
        _draw_tapered_hand(ang_min, 44.0, 11.5, 2.5, 1.1, (0.62, 0.28, 0.40, 0.96), (0.98, 0.88, 0.92, 0.72))
        sec_col = (0.86, 0.42, 0.56, 0.96)
    elif face == 6:
        _draw_tapered_hand(ang_hr, 31.5, 10.0, 3.8, 2.0, (0.04, 0.38, 0.32, 0.98), (0.76, 0.98, 0.92, 0.72))
        _draw_tapered_hand(ang_min, 44.5, 12.0, 3.0, 1.5, (0.05, 0.44, 0.36, 0.98), (0.76, 0.98, 0.92, 0.72))
        sec_col = (0.96, 0.44, 0.10, 0.98)
    else:  # 7: Studio Slate
        _draw_tapered_hand(ang_hr, 33.0, 10.0, 3.2, 2.2, (0.12, 0.14, 0.18, 0.98))
        _draw_tapered_hand(ang_min, 46.5, 12.0, 2.4, 1.6, (0.14, 0.17, 0.22, 0.98))
        sec_col = (0.10, 0.46, 0.88, 0.98)

    if show_seconds:
        # Sweep second hand + counterweight eyelet
        sec_len = 43.5 if face == 4 else 47.5
        cr.save()
        cr.translate(cx + 1.0, cy + 1.6)
        cr.rotate(ang_sec)
        cr.move_to(-15.0, 0.0)
        cr.line_to(sec_len, 0.0)
        cr.set_source_rgba(0.0, 0.0, 0.0, 0.24)
        cr.set_line_width(1.3)
        cr.stroke()
        cr.restore()

        cr.save()
        cr.translate(cx, cy)
        cr.rotate(ang_sec)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.move_to(-14.5, 0.0)
        cr.line_to(sec_len, 0.0)
        cr.set_source_rgba(*sec_col)
        cr.set_line_width(1.35)
        cr.stroke()
        cr.arc(-11.0, 0.0, 2.3, 0, 2 * math.pi)
        cr.fill()
        cr.restore()

    # Center sculpted hub pin
    hub = cairo.RadialGradient(cx - 1.5, cy - 1.5, 0.5, cx, cy, 4.8)
    if face in (1, 4):
        hub.add_color_stop_rgb(0.0, 1.0, 0.94, 0.72)
        hub.add_color_stop_rgb(0.65, 0.74, 0.54, 0.22)
        hub.add_color_stop_rgb(1.0, 0.36, 0.24, 0.08)
    elif face == 2:
        hub.add_color_stop_rgb(0.0, 1.0, 1.0, 1.0)
        hub.add_color_stop_rgb(0.65, 0.44, 0.82, 1.0)
        hub.add_color_stop_rgb(1.0, 0.10, 0.34, 0.68)
    elif face == 5:
        hub.add_color_stop_rgb(0.0, 1.0, 0.96, 0.98)
        hub.add_color_stop_rgb(0.65, 0.88, 0.62, 0.72)
        hub.add_color_stop_rgb(1.0, 0.54, 0.24, 0.36)
    else:
        hub.add_color_stop_rgb(0.0, 1.0, 1.0, 1.0)
        hub.add_color_stop_rgb(0.65, 0.66, 0.72, 0.78)
        hub.add_color_stop_rgb(1.0, 0.20, 0.24, 0.30)
    cr.arc(cx, cy, 4.5, 0, 2 * math.pi)
    cr.set_source(hub)
    cr.fill()

    cr.arc(cx, cy, 1.6, 0, 2 * math.pi)
    cr.set_source_rgba(*sec_col)
    cr.fill()

    # 6. Curved Sapphire Glass Dome Glare
    clip_r = r_face - 4.0 if face == 4 else r_face - 0.5
    cr.save()
    cr.arc(cx, cy, clip_r, 0, 2 * math.pi)
    cr.clip()

    glare_alpha = 0.56 if face in (2, 3) else 0.46
    cr.save()
    cr.translate(cx - 8.0, cy - 26.0)
    cr.rotate(-0.26)
    cr.scale(52.0, 30.0)
    cr.arc(0.0, 0.0, 1.0, 0, 2 * math.pi)
    cr.restore()
    glare = cairo.LinearGradient(cx - 28, cy - r_face, cx + 10, cy + 4)
    glare.add_color_stop_rgba(0.0, 1.0, 1.0, 1.0, glare_alpha)
    glare.add_color_stop_rgba(0.55, 0.94, 0.98, 1.0, glare_alpha * 0.38)
    glare.add_color_stop_rgba(1.0, 1.0, 1.0, 1.0, 0.0)
    cr.set_source(glare)
    cr.fill()

    cr.arc(cx, cy, clip_r - 0.8, math.radians(24), math.radians(118))
    cr.set_source_rgba(1.0, 1.0, 1.0, 0.30 if face != 2 else 0.50)
    cr.set_line_width(1.6)
    cr.stroke()
    cr.arc(cx, cy, clip_r - 0.4, math.radians(205), math.radians(335))
    cr.set_source_rgba(1.0, 1.0, 1.0, 0.44 if face != 3 else 0.28)
    cr.set_line_width(1.0)
    cr.stroke()
    cr.restore()

    cr.restore()


def draw_clock_artwork(
    cr: cairo.Context,
    w: float,
    h: float,
    face_index: int,
    now: datetime.datetime,
    *,
    show_seconds: bool = True,
    clock_name: str = "",
) -> None:
    """Render museum-grade Windows 7 Analog Clock scaled cleanly into (w, h)."""
    draw_clock_dial_static(cr, w, h, face_index, day=now.day, clock_name=clock_name)
    draw_clock_hands_and_glare(cr, w, h, face_index, now, show_seconds=show_seconds)


class ClockOptionsDialog(Aero7DialogWindow):
    """Authentic Windows 7 Clock Options dialog (8 faces, Clock Name, Time Zone, Second Hand)."""

    def __init__(
        self,
        parent: Gtk.Window | None,
        i18n: BaseI18n,
        *,
        face_index: int = 0,
        clock_name: str = "",
        timezone_name: str = "",
        show_seconds: bool = True,
        on_apply: Callable[[int, str, str, bool], None],
    ) -> None:
        self.i18n = i18n
        self._face_index = face_index % CLOCK_FACE_COUNT
        self._on_apply = on_apply
        self._tz_entries = list_clock_timezones(i18n.t("clock.opt_tz_local"))

        super().__init__(
            parent=parent,
            title=i18n.t("clock.opt_title"),
            icon_name="aero7-gadgets",
            width=392,
            height=-1,
            modal=True,
            resizable=False,
            white_client=True,
            extra_css=GADGETS_CSS_PATH,
        )

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        body.add_css_class("aero7-dialog-body")

        # 1. Interactive 8-Face Carousel Preview (◀ [Clock Dial] ▶)
        face_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        face_row.set_halign(Gtk.Align.CENTER)

        self.btn_prev_face = Gtk.Button(label="◀")
        self.btn_prev_face.add_css_class("gadgets-page-btn")
        self.btn_prev_face.set_valign(Gtk.Align.CENTER)
        self.btn_prev_face.connect("clicked", lambda _b: self._step_face(-1))
        face_row.append(self.btn_prev_face)

        self.preview_area = Gtk.DrawingArea()
        self.preview_area.set_content_width(112)
        self.preview_area.set_content_height(112)
        self.preview_area.set_draw_func(self._on_draw_preview)
        face_row.append(self.preview_area)

        self.btn_next_face = Gtk.Button(label="▶")
        self.btn_next_face.add_css_class("gadgets-page-btn")
        self.btn_next_face.set_valign(Gtk.Align.CENTER)
        self.btn_next_face.connect("clicked", lambda _b: self._step_face(1))
        face_row.append(self.btn_next_face)
        body.append(face_row)

        self.lbl_face_info = Gtk.Label(xalign=0.5)
        self.lbl_face_info.add_css_class("aero7-dialog-sub")
        body.append(self.lbl_face_info)

        # 2. Clock Name entry
        name_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        lbl_name = Gtk.Label(label=i18n.t("clock.opt_name"), xalign=0.0)
        lbl_name.add_css_class("aero7-dialog-message")
        lbl_name.set_size_request(96, -1)
        name_row.append(lbl_name)

        self.name_entry = Gtk.Entry()
        self.name_entry.add_css_class("aero7-dialog-entry")
        self.name_entry.set_hexpand(True)
        self.name_entry.set_placeholder_text(i18n.t("clock.opt_name_placeholder"))
        self.name_entry.set_text(clock_name or "")
        self.name_entry.connect("changed", lambda _e: self.preview_area.queue_draw())
        name_row.append(self.name_entry)
        body.append(name_row)

        # 3. Time Zone selector (stdlib zoneinfo)
        tz_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        lbl_tz = Gtk.Label(label=i18n.t("clock.opt_tz"), xalign=0.0)
        lbl_tz.add_css_class("aero7-dialog-message")
        lbl_tz.set_size_request(96, -1)
        tz_row.append(lbl_tz)

        tz_labels = [lbl for _tz_id, lbl in self._tz_entries]
        self.tz_dropdown = Gtk.DropDown(model=Gtk.StringList.new(tz_labels))
        self.tz_dropdown.add_css_class("aero7-slide-dropdown")
        self.tz_dropdown.set_hexpand(True)
        sel_tz = 0
        for i, (tz_id, _lbl) in enumerate(self._tz_entries):
            if tz_id == (timezone_name or ""):
                sel_tz = i
                break
        self.tz_dropdown.set_selected(sel_tz)
        self.tz_dropdown.connect("notify::selected", lambda *_a: self.preview_area.queue_draw())
        tz_row.append(self.tz_dropdown)
        body.append(tz_row)

        # 4. Show the second hand checkbox
        self.chk_show_sec = Gtk.CheckButton(label=i18n.t("clock.opt_show_sec"))
        self.chk_show_sec.set_active(bool(show_seconds))
        self.chk_show_sec.connect("toggled", lambda _c: self.preview_area.queue_draw())
        body.append(self.chk_show_sec)

        self.client_box.append(body)
        self.add_footer_buttons(
            [
                (i18n.t("btn.ok"), self._on_ok_clicked, True),
                (i18n.t("btn.cancel"), self.close, False),
            ]
        )
        self._sync_face_label()

    def _selected_timezone(self) -> str:
        idx = int(self.tz_dropdown.get_selected())
        if 0 <= idx < len(self._tz_entries):
            return self._tz_entries[idx][0]
        return ""

    def _step_face(self, delta: int) -> None:
        self._face_index = (self._face_index + delta) % CLOCK_FACE_COUNT
        self._sync_face_label()
        self.preview_area.queue_draw()

    def _sync_face_label(self) -> None:
        face_name = self.i18n.t(f"clock.face.{self._face_index}")
        self.lbl_face_info.set_text(
            self.i18n.t(
                "clock.opt_face_counter",
                cur=self._face_index + 1,
                total=CLOCK_FACE_COUNT,
                name=face_name,
            )
        )

    def _on_draw_preview(self, _a: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        now = get_clock_now(self._selected_timezone())
        draw_clock_artwork(
            cr,
            float(w),
            float(h),
            self._face_index,
            now,
            show_seconds=bool(self.chk_show_sec.get_active()),
            clock_name=self.name_entry.get_text().strip(),
        )

    def _on_ok_clicked(self) -> None:
        self._on_apply(
            self._face_index,
            self.name_entry.get_text().strip(),
            self._selected_timezone(),
            bool(self.chk_show_sec.get_active()),
        )
        self.close()


class ClockGadget(Gtk.Box):
    """Interactive 156x156 Windows 7 Analog Clock gadget with 8 classic faces & options."""

    GADGET_ID = "clock"

    def __init__(
        self,
        i18n: BaseI18n,
        *,
        face_index: int = 0,
        clock_name: str = "",
        timezone_name: str = "",
        show_seconds: bool = True,
        size: int = 156,
        interactive: bool = True,
        on_face_changed: Callable[[int], None] | None = None,
        on_options_changed: Callable[[int, str, str, bool], None] | None = None,
        on_open_gallery: Callable[[], None] | None = None,
        on_close: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.i18n = i18n
        self.face_index = face_index % CLOCK_FACE_COUNT
        self.clock_name = (clock_name or "").strip()
        self.timezone_name = (timezone_name or "").strip()
        self.show_seconds = bool(show_seconds)
        self._on_face_changed = on_face_changed
        self._on_options_changed = on_options_changed
        self._on_open_gallery = on_open_gallery
        self._on_close = on_close
        self._options_dialog: ClockOptionsDialog | None = None
        self._timer_id = 0
        self._last_tick_key: tuple[int, int] = (-1, -1)
        self._dial_cache_surface: cairo.ImageSurface | None = None
        self._dial_cache_key: tuple[int, int, int, int, str] | None = None

        self.area = Gtk.DrawingArea()
        self.area.set_content_width(size)
        self.area.set_content_height(size)
        self.area.set_halign(Gtk.Align.CENTER)
        self.area.set_valign(Gtk.Align.CENTER)
        self.area.set_draw_func(self._on_draw)
        self.append(self.area)

        if interactive:
            _attach_context_popover(self.area, self._build_context_menu)

        self.connect("map", self._on_map)
        self.connect("unmap", self._on_unmap)
        self.connect("destroy", self._on_destroy)

    def _on_map(self, *_args) -> None:
        if self._timer_id == 0:
            self._last_tick_key = (-1, -1)
            self._timer_id = GLib.timeout_add(1000, self._on_tick)
            self.area.queue_draw()

    def _on_unmap(self, *_args) -> None:
        if self._timer_id:
            GLib.source_remove(self._timer_id)
            self._timer_id = 0
        self._dial_cache_surface = None
        self._dial_cache_key = None

    def _on_destroy(self, *_args) -> None:
        self._on_unmap()
        if self._options_dialog is not None:
            try:
                self._options_dialog.close()
            except Exception:
                pass
            self._options_dialog = None

    def _on_tick(self) -> bool:
        now = get_clock_now(self.timezone_name)
        tick_key = (now.minute, now.second if self.show_seconds else 0)
        if tick_key != self._last_tick_key:
            self._last_tick_key = tick_key
            self.area.queue_draw()
        return True

    def _on_draw(self, _area: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        now = get_clock_now(self.timezone_name)
        face = self.face_index % CLOCK_FACE_COUNT
        day_key = now.day if face == 3 else 0
        cache_key = (w, h, face, day_key, self.clock_name)
        if (self._dial_cache_surface is None or self._dial_cache_key != cache_key) and w > 0 and h > 0:
            surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
            dcr = cairo.Context(surf)
            draw_clock_dial_static(dcr, float(w), float(h), face, day=now.day, clock_name=self.clock_name)
            self._dial_cache_surface = surf
            self._dial_cache_key = cache_key
        if self._dial_cache_surface is not None:
            cr.set_source_surface(self._dial_cache_surface, 0.0, 0.0)
            cr.paint()
            draw_clock_hands_and_glare(cr, float(w), float(h), face, now, show_seconds=self.show_seconds)
        else:
            draw_clock_artwork(
                cr,
                float(w),
                float(h),
                face,
                now,
                show_seconds=self.show_seconds,
                clock_name=self.clock_name,
            )

    def set_face(self, idx: int) -> None:
        self.face_index = idx % CLOCK_FACE_COUNT
        self._dial_cache_surface = None
        self._dial_cache_key = None
        self.area.queue_draw()
        if self._on_face_changed:
            self._on_face_changed(self.face_index)

    def apply_options(
        self,
        face_index: int,
        clock_name: str,
        timezone_name: str,
        show_seconds: bool,
        *,
        notify: bool = True,
    ) -> None:
        self.face_index = face_index % CLOCK_FACE_COUNT
        self.clock_name = (clock_name or "").strip()
        self.timezone_name = (timezone_name or "").strip()
        self.show_seconds = bool(show_seconds)
        self._dial_cache_surface = None
        self._dial_cache_key = None
        self._last_tick_key = (-1, -1)
        self.area.queue_draw()
        if notify:
            if self._on_options_changed:
                self._on_options_changed(
                    self.face_index,
                    self.clock_name,
                    self.timezone_name,
                    self.show_seconds,
                )
            elif self._on_face_changed:
                self._on_face_changed(self.face_index)

    def open_options_dialog(self) -> None:
        if self._options_dialog is not None:
            self._options_dialog.present()
            return
        root = self.get_root()
        parent = root if isinstance(root, Gtk.Window) else None

        def _on_apply(face: int, name: str, tz: str, show_sec: bool) -> None:
            self.apply_options(face, name, tz, show_sec, notify=True)

        dlg = ClockOptionsDialog(
            parent,
            self.i18n,
            face_index=self.face_index,
            clock_name=self.clock_name,
            timezone_name=self.timezone_name,
            show_seconds=self.show_seconds,
            on_apply=_on_apply,
        )
        self._options_dialog = dlg
        dlg.connect("destroy", lambda *_a: setattr(self, "_options_dialog", None))
        dlg.present()

    def cycle_style(self) -> None:
        self.set_face(self.face_index + 1)

    def refresh_i18n(self) -> None:
        if self._options_dialog is not None:
            self._options_dialog.set_dialog_title(self.i18n.t("clock.opt_title"))
        self.area.queue_draw()

    def _build_context_menu(self, pop: Win32MenuPopover) -> None:
        def _build_faces_sub(sub: Win32MenuPopover) -> None:
            for i in range(CLOCK_FACE_COUNT):
                _add_pop_item(
                    sub,
                    self.i18n.t(f"clock.face.{i}"),
                    lambda idx=i: self.set_face(idx),
                    checked=(self.face_index == i),
                    radio=True,
                )

        pop.add_submenu(self.i18n.t("menu.clock_face"), _build_faces_sub)
        _add_pop_item(
            pop,
            self.i18n.t("menu.clock_options"),
            self.open_options_dialog,
            icon_name="emblem-system-symbolic",
        )
        pop.add_separator()
        _append_floating_window_menu_items(self, pop, self.i18n)
        if self._on_open_gallery:
            _add_pop_item(pop, self.i18n.t("menu.gallery"), self._on_open_gallery, icon_name="aero7-gadgets")
        if self._on_close:
            _add_pop_item(pop, self.i18n.t("menu.close"), self._on_close, icon_name="window-close-symbolic")


# ---------------------------------------------------------------------------
# Gadget 2: CpuMeterGadget (166x138px, Iconic Win7 Dual-Dial Speedometer)
# ---------------------------------------------------------------------------


def _draw_tachometer_dial_static(
    cr: cairo.Context,
    cx: float,
    cy: float,
    r: float,
    *,
    is_primary: bool,
    style_index: int,
    label_text: str,
) -> None:
    """Render static bezel, recessed cavity, tracks, ticks, numerals, and label for one gauge."""
    start_deg = 140.0
    sweep_deg = 260.0
    start_rad = math.radians(start_deg)
    end_rad = math.radians(start_deg + sweep_deg)

    # Outer polished chrome bezel around gauge cavity
    bez = cairo.LinearGradient(cx - r, cy - r, cx + r, cy + r)
    if style_index == 2:
        bez.add_color_stop_rgb(0.0, 0.86, 0.96, 1.0)
        bez.add_color_stop_rgb(0.48, 0.28, 0.56, 0.82)
        bez.add_color_stop_rgb(1.0, 0.72, 0.90, 1.0)
    else:
        bez.add_color_stop_rgb(0.0, 0.94, 0.96, 0.99)
        bez.add_color_stop_rgb(0.45, 0.42, 0.47, 0.54)
        bez.add_color_stop_rgb(0.75, 0.82, 0.86, 0.91)
        bez.add_color_stop_rgb(1.0, 0.30, 0.34, 0.40)
    cr.arc(cx, cy, r + 2.6, 0, 2 * math.pi)
    cr.set_source(bez)
    cr.fill()

    # Recessed dark speedometer face
    face_grad = cairo.RadialGradient(cx, cy - r * 0.25, 2.0, cx, cy, r)
    if style_index == 1:  # Brushed Chrome (light silver-slate dial)
        face_grad.add_color_stop_rgb(0.0, 0.16, 0.21, 0.28)
        face_grad.add_color_stop_rgb(0.82, 0.08, 0.11, 0.16)
        face_grad.add_color_stop_rgb(1.0, 0.04, 0.06, 0.09)
    elif style_index == 2:  # Aero Sapphire
        face_grad.add_color_stop_rgba(0.0, 0.07, 0.24, 0.46, 0.92)
        face_grad.add_color_stop_rgba(0.82, 0.03, 0.12, 0.28, 0.95)
        face_grad.add_color_stop_rgba(1.0, 0.02, 0.07, 0.18, 0.98)
    else:  # Classic Obsidian
        face_grad.add_color_stop_rgb(0.0, 0.13, 0.16, 0.21)
        face_grad.add_color_stop_rgb(0.78, 0.05, 0.07, 0.10)
        face_grad.add_color_stop_rgb(1.0, 0.02, 0.03, 0.05)
    cr.arc(cx, cy, r, 0, 2 * math.pi)
    cr.set_source(face_grad)
    cr.fill()

    # Faint inner ring track
    arc_r = r - (5.2 if is_primary else 4.0)
    cr.set_line_cap(cairo.LINE_CAP_ROUND)
    cr.arc(cx, cy, arc_r, start_rad, end_rad)
    cr.set_source_rgba(1.0, 1.0, 1.0, 0.12)
    cr.set_line_width(3.4 if is_primary else 2.6)
    cr.stroke()

    # Static danger / graduated telemetry arc
    if is_primary:
        red_start = math.radians(start_deg + sweep_deg * 0.80)
        cr.arc(cx, cy, arc_r, red_start, end_rad)
        cr.set_source_rgba(1.0, 0.18, 0.14, 0.34)
        cr.set_line_width(7.2)
        cr.stroke()
        cr.arc(cx, cy, arc_r, red_start, end_rad)
        cr.set_source_rgba(1.0, 0.24, 0.18, 0.96)
        cr.set_line_width(3.2)
        cr.stroke()
    else:
        seg1 = math.radians(start_deg + sweep_deg * 0.68)
        seg2 = math.radians(start_deg + sweep_deg * 0.84)
        cr.arc(cx, cy, arc_r, start_rad, seg1)
        cr.set_source_rgba(0.20, 0.78, 1.0, 0.82)
        cr.set_line_width(2.5)
        cr.stroke()
        cr.arc(cx, cy, arc_r, seg1, seg2)
        cr.set_source_rgba(1.0, 0.68, 0.16, 0.88)
        cr.set_line_width(2.5)
        cr.stroke()
        cr.arc(cx, cy, arc_r, seg2, end_rad)
        cr.set_source_rgba(1.0, 0.22, 0.18, 0.94)
        cr.set_line_width(2.7)
        cr.stroke()

    # Precision tick marks
    steps = 20 if is_primary else 10
    for i in range(steps + 1):
        frac = i / steps
        ang = math.radians(start_deg + sweep_deg * frac)
        ca, sa = math.cos(ang), math.sin(ang)
        major = (i % 2 == 0) if is_primary else True
        t_out = r - 2.0
        t_in = r - (8.8 if (is_primary and major) else (5.8 if is_primary else 6.0))
        is_red = frac >= 0.80
        if is_red:
            cr.set_source_rgba(1.0, 0.34, 0.28, 0.98 if major else 0.72)
        else:
            cr.set_source_rgba(0.92, 0.96, 1.0, 0.94 if major else 0.50)
        cr.set_line_width(1.35 if major else 0.75)
        cr.move_to(cx + ca * t_in, cy + sa * t_in)
        cr.line_to(cx + ca * t_out, cy + sa * t_out)
        cr.stroke()

    # Scale numerals & fixed channel label
    if is_primary:
        num_r = r - 14.6
        for val in (0, 20, 40, 60, 80, 100):
            ang = math.radians(start_deg + sweep_deg * (val / 100.0))
            col = (1.0, 0.40, 0.34, 0.96) if val >= 80 else (0.80, 0.88, 0.96, 0.84)
            _draw_pango_text(
                cr,
                str(val),
                cx + math.cos(ang) * num_r,
                cy + math.sin(ang) * num_r,
                6.2,
                col,
                weight=Pango.Weight.BOLD,
            )
        bx, by, bw, bh = cx - 14.5, cy + 21.0, 29.0, 12.5
        _rounded_rect(cr, bx, by, bw, bh, 3.0)
        cr.set_source_rgba(0.01, 0.03, 0.06, 0.88)
        cr.fill_preserve()
        cr.set_source_rgba(0.32, 0.72, 1.0, 0.45)
        cr.set_line_width(0.8)
        cr.stroke()
        _draw_pango_text(
            cr,
            label_text,
            cx,
            cy - 10.5,
            7.2,
            (0.68, 0.82, 0.96, 0.88),
            weight=Pango.Weight.BOLD,
        )
    else:
        _draw_pango_text(
            cr,
            label_text,
            cx,
            cy - 7.4,
            6.0,
            (0.62, 0.84, 0.98, 0.88),
            weight=Pango.Weight.BOLD,
        )


def _draw_tachometer_dial_dynamic(
    cr: cairo.Context,
    cx: float,
    cy: float,
    r: float,
    pct: float,
    *,
    is_primary: bool,
    style_index: int,
) -> None:
    """Render dynamic load arc, digital readout, luminous needle, and hub cap for one gauge."""
    pct = max(0.0, min(100.0, pct))
    start_deg = 140.0
    sweep_deg = 260.0
    start_rad = math.radians(start_deg)
    arc_r = r - (5.2 if is_primary else 4.0)

    if is_primary and pct > 0.5:
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        val_rad = math.radians(start_deg + sweep_deg * (pct / 100.0))
        if pct >= 80.0:
            glow_col = (1.0, 0.28, 0.20)
        elif pct >= 55.0:
            glow_col = (1.0, 0.64, 0.18)
        else:
            glow_col = (0.24, 0.78, 1.0)
        cr.arc(cx, cy, arc_r, start_rad, val_rad)
        cr.set_source_rgba(*glow_col, 0.28)
        cr.set_line_width(6.0)
        cr.stroke()
        cr.arc(cx, cy, arc_r, start_rad, val_rad)
        cr.set_source_rgba(*glow_col, 0.86)
        cr.set_line_width(2.4)
        cr.stroke()

    pct_int = int(round(pct))
    if is_primary:
        by, bh = cy + 21.0, 12.5
        _draw_pango_text(
            cr,
            f"{pct_int}%",
            cx,
            by + bh / 2.0,
            8.8,
            (0.95, 0.99, 1.0, 0.98),
            family="Consolas, DejaVu Sans Mono, monospace",
            weight=Pango.Weight.BOLD,
        )
    else:
        _draw_pango_text(
            cr,
            f"{pct_int}%",
            cx,
            cy + 13.8,
            7.8,
            (0.88, 0.96, 1.0, 0.96),
            family="Consolas, DejaVu Sans Mono, monospace",
            weight=Pango.Weight.BOLD,
        )

    # Luminous tachometer needle
    n_ang = math.radians(start_deg + sweep_deg * (pct / 100.0))
    n_len = r - (6.8 if is_primary else 5.2)
    n_tail = 8.5 if is_primary else 5.8
    n_w = 2.6 if is_primary else 1.9

    if style_index == 1:
        n_col = (0.16, 0.62, 1.0)
        n_glow = (0.30, 0.78, 1.0, 0.42)
    elif style_index == 2:
        n_col = (0.32, 0.92, 1.0)
        n_glow = (0.28, 0.88, 1.0, 0.48)
    else:
        n_col = (1.0, 0.28, 0.12)
        n_glow = (1.0, 0.34, 0.14, 0.44)

    # Needle cast shadow
    cr.save()
    cr.translate(cx + 1.1, cy + 1.6)
    cr.rotate(n_ang)
    cr.move_to(-n_tail, -n_w * 0.7)
    cr.line_to(n_len, 0.0)
    cr.line_to(-n_tail, n_w * 0.7)
    cr.close_path()
    cr.set_source_rgba(0.0, 0.0, 0.0, 0.46)
    cr.fill()
    cr.restore()

    # Needle soft glow halo + bright sculpted core
    cr.save()
    cr.translate(cx, cy)
    cr.rotate(n_ang)
    cr.move_to(-n_tail, -n_w * 0.8)
    cr.line_to(n_len, 0.0)
    cr.line_to(-n_tail, n_w * 0.8)
    cr.close_path()
    cr.set_source_rgba(*n_glow)
    cr.set_line_width(3.0)
    cr.stroke_preserve()
    cr.set_source_rgb(*n_col)
    cr.fill()

    cr.move_to(0.0, 0.0)
    cr.line_to(n_len - 2.0, 0.0)
    cr.set_source_rgba(1.0, 0.86, 0.76, 0.78)
    cr.set_line_width(0.85)
    cr.stroke()
    cr.restore()

    # Sculpted brushed-chrome center hub cap
    hub_r = 5.4 if is_primary else 3.8
    hub = cairo.RadialGradient(cx - 1.5, cy - 1.5, 0.4, cx, cy, hub_r)
    hub.add_color_stop_rgb(0.0, 1.0, 1.0, 1.0)
    hub.add_color_stop_rgb(0.55, 0.70, 0.76, 0.82)
    hub.add_color_stop_rgb(1.0, 0.22, 0.26, 0.32)
    cr.arc(cx, cy, hub_r, 0, 2 * math.pi)
    cr.set_source(hub)
    cr.fill()
    cr.arc(cx, cy, hub_r, 0, 2 * math.pi)
    cr.set_source_rgba(0.05, 0.08, 0.12, 0.65)
    cr.set_line_width(0.75)
    cr.stroke()


def _draw_tachometer_dial(
    cr: cairo.Context,
    cx: float,
    cy: float,
    r: float,
    pct: float,
    *,
    is_primary: bool,
    style_index: int,
    label_text: str,
) -> None:
    _draw_tachometer_dial_static(
        cr, cx, cy, r, is_primary=is_primary, style_index=style_index, label_text=label_text
    )
    _draw_tachometer_dial_dynamic(
        cr, cx, cy, r, pct, is_primary=is_primary, style_index=style_index
    )


def draw_cpumeter_shell_static(
    cr: cairo.Context,
    w: float,
    h: float,
    style_index: int = 0,
) -> None:
    """Render static CPU meter housing, brushed body, and gauge scales into (w, h)."""
    bw, bh = 166.0, 138.0
    scale = min(w / bw, h / bh)
    cr.save()
    cr.translate((w - bw * scale) / 2.0, (h - bh * scale) / 2.0)
    cr.scale(scale, scale)

    style = style_index % CPU_STYLE_COUNT
    hx, hy, hw, hh, hr = 9.0, 12.0, 148.0, 114.0, 24.0

    # 1. Soft ambient drop shadow
    _draw_rrect_drop_shadow(cr, hx, hy, hw, hh, hr, dy=4.0, layers=6, max_alpha=0.28)

    # 2. Outer polished chrome metallic rim
    rim_grad = cairo.LinearGradient(hx, hy, hx + hw * 0.6, hy + hh)
    if style == 2:
        rim_grad.add_color_stop_rgba(0.0, 0.86, 0.96, 1.0, 0.94)
        rim_grad.add_color_stop_rgba(0.48, 0.28, 0.56, 0.84, 0.90)
        rim_grad.add_color_stop_rgba(1.0, 0.66, 0.88, 1.0, 0.94)
    else:
        rim_grad.add_color_stop_rgb(0.00, 0.96, 0.98, 1.00)
        rim_grad.add_color_stop_rgb(0.28, 0.66, 0.71, 0.77)
        rim_grad.add_color_stop_rgb(0.52, 0.26, 0.30, 0.36)
        rim_grad.add_color_stop_rgb(0.80, 0.80, 0.84, 0.89)
        rim_grad.add_color_stop_rgb(1.00, 0.34, 0.38, 0.44)
    _rounded_rect(cr, hx, hy, hw, hh, hr)
    cr.set_source(rim_grad)
    cr.fill()

    _rounded_rect(cr, hx + 0.5, hy + 0.5, hw - 1.0, hh - 1.0, hr - 0.5)
    cr.set_source_rgba(0.08, 0.12, 0.18, 0.78)
    cr.set_line_width(1.0)
    cr.stroke()

    # 3. Inner brushed gunmetal / chrome / sapphire shield body
    ix, iy, iw, ih, ir = hx + 3.0, hy + 3.0, hw - 6.0, hh - 6.0, hr - 2.5
    body = cairo.LinearGradient(ix, iy, ix, iy + ih)
    if style == 1:  # Brushed Chrome
        body.add_color_stop_rgb(0.00, 0.88, 0.91, 0.95)
        body.add_color_stop_rgb(0.45, 0.72, 0.77, 0.83)
        body.add_color_stop_rgb(1.00, 0.54, 0.60, 0.68)
    elif style == 2:  # Aero Sapphire Glass
        body.add_color_stop_rgba(0.00, 0.16, 0.42, 0.72, 0.82)
        body.add_color_stop_rgba(0.48, 0.08, 0.24, 0.48, 0.86)
        body.add_color_stop_rgba(1.00, 0.05, 0.16, 0.34, 0.90)
    else:  # Classic Obsidian
        body.add_color_stop_rgb(0.00, 0.27, 0.30, 0.35)
        body.add_color_stop_rgb(0.42, 0.13, 0.15, 0.19)
        body.add_color_stop_rgb(1.00, 0.07, 0.09, 0.12)

    _rounded_rect(cr, ix, iy, iw, ih, ir)
    cr.set_source(body)
    cr.fill()

    # Subtle horizontal brushed-metal lines + static gauge faces clipped to inner body
    cr.save()
    _rounded_rect(cr, ix, iy, iw, ih, ir)
    cr.clip()
    cr.set_line_width(0.6)
    for sy in range(int(iy) + 2, int(iy + ih), 3):
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.035 if style != 1 else 0.12)
        cr.move_to(ix, sy)
        cr.line_to(ix + iw, sy)
        cr.stroke()

    _draw_tachometer_dial_static(
        cr, 59.0, 70.0, 40.5, is_primary=True, style_index=style, label_text="CPU"
    )
    _draw_tachometer_dial_static(
        cr, 125.0, 82.0, 24.5, is_primary=False, style_index=style, label_text="RAM"
    )
    cr.restore()

    # Subtle inner bright top lip + outer micro specular gleam
    _rounded_rect(cr, ix + 0.6, iy + 0.6, iw - 1.2, ih - 1.2, ir - 0.5)
    cr.set_source_rgba(1.0, 1.0, 1.0, 0.28)
    cr.set_line_width(1.0)
    cr.stroke()

    _rounded_rect(cr, hx + 1.6, hy + 1.5, hw - 3.2, hh - 3.0, hr - 1.4)
    cr.set_source_rgba(1.0, 1.0, 1.0, 0.42 if style != 2 else 0.56)
    cr.set_line_width(0.85)
    cr.stroke()

    cr.restore()


def draw_cpumeter_dynamic(
    cr: cairo.Context,
    w: float,
    h: float,
    cpu_pct: float,
    ram_pct: float,
    style_index: int = 0,
) -> None:
    """Render dynamic LED, load sweep, needles, LCD digits, and top glass sheen."""
    bw, bh = 166.0, 138.0
    scale = min(w / bw, h / bh)
    cr.save()
    cr.translate((w - bw * scale) / 2.0, (h - bh * scale) / 2.0)
    cr.scale(scale, scale)

    style = style_index % CPU_STYLE_COUNT
    hx, hy, hw, hh, hr = 9.0, 12.0, 148.0, 114.0, 24.0
    ix, iy, iw, ih, ir = hx + 3.0, hy + 3.0, hw - 6.0, hh - 6.0, hr - 2.5

    cr.save()
    _rounded_rect(cr, ix, iy, iw, ih, ir)
    cr.clip()

    # Status LED jewel in upper-right contour
    lx, ly = hx + hw - 26.0, hy + 21.0
    if cpu_pct >= 80.0:
        led_rgb = (1.0, 0.24, 0.18)
    elif cpu_pct >= 55.0:
        led_rgb = (1.0, 0.72, 0.18)
    else:
        led_rgb = (0.24, 0.90, 1.0)
    led_halo = cairo.RadialGradient(lx, ly, 0.5, lx, ly, 8.5)
    led_halo.add_color_stop_rgba(0.0, *led_rgb, 0.72)
    led_halo.add_color_stop_rgba(1.0, *led_rgb, 0.0)
    cr.set_source(led_halo)
    cr.arc(lx, ly, 8.5, 0, 2 * math.pi)
    cr.fill()
    cr.arc(lx, ly, 2.7, 0, 2 * math.pi)
    cr.set_source_rgb(*led_rgb)
    cr.fill()
    cr.arc(lx - 0.8, ly - 0.8, 0.9, 0, 2 * math.pi)
    cr.set_source_rgba(1.0, 1.0, 1.0, 0.90)
    cr.fill()

    _draw_tachometer_dial_dynamic(
        cr, 59.0, 70.0, 40.5, cpu_pct, is_primary=True, style_index=style
    )
    _draw_tachometer_dial_dynamic(
        cr, 125.0, 82.0, 24.5, ram_pct, is_primary=False, style_index=style
    )

    # Classic Windows 7 curved top specular glass reflection across entire housing
    cr.move_to(ix, iy)
    cr.line_to(ix + iw, iy)
    cr.line_to(ix + iw, iy + ih * 0.34)
    cr.curve_to(
        ix + iw * 0.68,
        iy + ih * 0.50,
        ix + iw * 0.32,
        iy + ih * 0.46,
        ix,
        iy + ih * 0.38,
    )
    cr.close_path()
    sheen = cairo.LinearGradient(0, iy, 0, iy + ih * 0.48)
    sheen.add_color_stop_rgba(0.0, 1.0, 1.0, 1.0, 0.38 if style != 1 else 0.48)
    sheen.add_color_stop_rgba(0.55, 0.94, 0.98, 1.0, 0.14)
    sheen.add_color_stop_rgba(1.0, 1.0, 1.0, 1.0, 0.02)
    cr.set_source(sheen)
    cr.fill()
    cr.restore()

    cr.restore()


def draw_cpumeter_artwork(
    cr: cairo.Context,
    w: float,
    h: float,
    cpu_pct: float,
    ram_pct: float,
    style_index: int = 0,
) -> None:
    """Render iconic Windows 7 dual-dial retro speedometer scaled cleanly into (w, h)."""
    draw_cpumeter_shell_static(cr, w, h, style_index)
    draw_cpumeter_dynamic(cr, w, h, cpu_pct, ram_pct, style_index)


class CpuMeterGadget(Gtk.Box):
    """Interactive 166x138 Windows 7 Dual-Dial CPU & RAM Speedometer."""

    GADGET_ID = "cpumeter"

    def __init__(
        self,
        i18n: BaseI18n,
        *,
        style_index: int = 0,
        width: int = 166,
        height: int = 138,
        interactive: bool = True,
        on_style_changed: Callable[[int], None] | None = None,
        on_open_gallery: Callable[[], None] | None = None,
        on_close: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.i18n = i18n
        self.style_index = style_index % CPU_STYLE_COUNT
        self._on_style_changed = on_style_changed
        self._on_open_gallery = on_open_gallery
        self._on_close = on_close

        reader = get_metrics_reader()
        self._cpu_target = reader.cpu_pct
        self._ram_target = reader.ram_pct
        self._cpu_disp = reader.cpu_pct
        self._ram_disp = reader.ram_pct
        self._anim_id = 0
        self._subscribed = False
        self._shell_cache_surface: cairo.ImageSurface | None = None
        self._shell_cache_key: tuple[int, int, int] | None = None
        self._base_size: tuple[int, int] = (width, height)
        self._large_size: bool = False

        self.area = Gtk.DrawingArea()
        self.area.set_content_width(width)
        self.area.set_content_height(height)
        self.area.set_halign(Gtk.Align.CENTER)
        self.area.set_valign(Gtk.Align.CENTER)
        self.area.set_draw_func(self._on_draw)
        self.append(self.area)

        if interactive:
            _attach_context_popover(self.area, self._build_context_menu)

        self.connect("map", self._on_map)
        self.connect("unmap", self._on_unmap)
        self.connect("destroy", self._on_unmap)

    def _on_map(self, *_args) -> None:
        if not self._subscribed:
            self._subscribed = True
            get_metrics_reader().subscribe(self._on_metrics)

    def _on_unmap(self, *_args) -> None:
        if self._subscribed:
            self._subscribed = False
            get_metrics_reader().unsubscribe(self._on_metrics)
        if self._anim_id:
            GLib.source_remove(self._anim_id)
            self._anim_id = 0
        self._shell_cache_surface = None
        self._shell_cache_key = None

    def _on_metrics(self, cpu: float, ram: float) -> None:
        self._cpu_target = cpu
        self._ram_target = ram
        d_cpu = abs(self._cpu_target - self._cpu_disp)
        d_ram = abs(self._ram_target - self._ram_disp)
        # Only run the 50ms needle-easing timer on meaningful >1% deltas
        if d_cpu > 1.0 or d_ram > 1.0:
            if self._anim_id == 0:
                self._anim_id = GLib.timeout_add(50, self._on_anim_tick)
            self.area.queue_draw()
        elif d_cpu > 0.01 or d_ram > 0.01:
            self._cpu_disp = self._cpu_target
            self._ram_disp = self._ram_target
            self.area.queue_draw()

    def _on_anim_tick(self) -> bool:
        d_cpu = self._cpu_target - self._cpu_disp
        d_ram = self._ram_target - self._ram_disp
        if abs(d_cpu) <= 0.5 and abs(d_ram) <= 0.5:
            self._cpu_disp = self._cpu_target
            self._ram_disp = self._ram_target
            self.area.queue_draw()
            self._anim_id = 0
            return False
        self._cpu_disp += d_cpu * 0.28
        self._ram_disp += d_ram * 0.28
        self.area.queue_draw()
        return True

    def _on_draw(self, _area: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        style = self.style_index % CPU_STYLE_COUNT
        cache_key = (w, h, style)
        if (self._shell_cache_surface is None or self._shell_cache_key != cache_key) and w > 0 and h > 0:
            surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
            scr = cairo.Context(surf)
            draw_cpumeter_shell_static(scr, float(w), float(h), style)
            self._shell_cache_surface = surf
            self._shell_cache_key = cache_key
        if self._shell_cache_surface is not None:
            cr.set_source_surface(self._shell_cache_surface, 0.0, 0.0)
            cr.paint()
            draw_cpumeter_dynamic(cr, float(w), float(h), self._cpu_disp, self._ram_disp, style)
        else:
            draw_cpumeter_artwork(cr, float(w), float(h), self._cpu_disp, self._ram_disp, style)

    def set_style(self, idx: int) -> None:
        self.style_index = idx % CPU_STYLE_COUNT
        self._shell_cache_surface = None
        self._shell_cache_key = None
        self.area.queue_draw()
        if self._on_style_changed:
            self._on_style_changed(self.style_index)

    def cycle_style(self) -> None:
        self.set_style(self.style_index + 1)

    def toggle_large_size(self) -> bool:
        self._large_size = not self._large_size
        bw, bh = self._base_size
        w, h = (int(round(bw * 1.35)), int(round(bh * 1.35))) if self._large_size else (bw, bh)
        self._shell_cache_surface = None
        self._shell_cache_key = None
        self.area.set_content_width(w)
        self.area.set_content_height(h)
        self.area.queue_draw()
        return self._large_size

    def refresh_i18n(self) -> None:
        self.area.queue_draw()

    def _build_context_menu(self, pop: Win32MenuPopover) -> None:
        for i in range(CPU_STYLE_COUNT):
            _add_pop_item(
                pop,
                self.i18n.t(f"cpu.style.{i}"),
                lambda idx=i: self.set_style(idx),
                checked=(self.style_index == i),
                radio=True,
            )
        pop.add_separator()
        _append_floating_window_menu_items(self, pop, self.i18n)
        if self._on_open_gallery:
            _add_pop_item(pop, self.i18n.t("menu.gallery"), self._on_open_gallery, icon_name="aero7-gadgets")
        if self._on_close:
            _add_pop_item(pop, self.i18n.t("menu.close"), self._on_close, icon_name="window-close-symbolic")


# ---------------------------------------------------------------------------
# Gadget 3: CalendarGadget (156x160 Compact / 226x184 Monthly Grid)
# ---------------------------------------------------------------------------


def _draw_binder_ring(cr: cairo.Context, rx: float, top_y: float) -> None:
    # Punched dark eyelet socket in crimson header
    cr.arc(rx, top_y + 10.5, 4.4, 0, 2 * math.pi)
    cr.set_source_rgba(0.28, 0.03, 0.02, 0.85)
    cr.fill()
    cr.arc(rx, top_y + 10.5, 4.4, 0, 2 * math.pi)
    cr.set_source_rgba(1.0, 0.65, 0.60, 0.36)
    cr.set_line_width(0.8)
    cr.stroke()

    # Metallic chrome vertical binder loop shadow
    _rounded_rect(cr, rx - 2.3, top_y - 4.0, 6.2, 16.0, 3.0)
    cr.set_source_rgba(0.0, 0.0, 0.0, 0.28)
    cr.fill()

    # Brushed silver-chrome binder ring body
    ring_grad = cairo.LinearGradient(rx - 3.0, top_y - 5.0, rx + 3.0, top_y - 5.0)
    ring_grad.add_color_stop_rgb(0.00, 0.44, 0.49, 0.56)
    ring_grad.add_color_stop_rgb(0.32, 0.98, 0.99, 1.00)
    ring_grad.add_color_stop_rgb(0.68, 0.68, 0.74, 0.82)
    ring_grad.add_color_stop_rgb(1.00, 0.34, 0.38, 0.45)
    _rounded_rect(cr, rx - 3.0, top_y - 5.0, 6.0, 15.8, 3.0)
    cr.set_source(ring_grad)
    cr.fill_preserve()
    cr.set_source_rgba(0.18, 0.22, 0.28, 0.62)
    cr.set_line_width(0.75)
    cr.stroke()


def draw_calendar_compact(
    cr: cairo.Context,
    w: float,
    h: float,
    i18n: BaseI18n,
    today: datetime.date,
) -> None:
    """Render iconic Windows 7 glossy crimson tear-off day calendar into (w, h)."""
    bw, bh = 156.0, 160.0
    scale = min(w / bw, h / bh)
    cr.save()
    cr.translate((w - bw * scale) / 2.0, (h - bh * scale) / 2.0)
    cr.scale(scale, scale)

    x, y, cw, ch = 10.0, 14.0, 136.0, 136.0
    hdr_h = 38.0
    r = 8.0

    # 1. Ambient drop shadow + layered tear-off paper stack
    _draw_rrect_drop_shadow(cr, x, y, cw, ch, r, dy=4.2, layers=6, max_alpha=0.28)

    for offset, tone in ((4.0, 0.80), (2.0, 0.89)):
        _rounded_rect_corners(cr, x + offset * 0.45, y + hdr_h, cw - offset * 0.9, ch - hdr_h + offset, 0, 0, 6.5, 6.5)
        cr.set_source_rgb(tone, tone + 0.02, tone + 0.05)
        cr.fill_preserve()
        cr.set_source_rgba(0.45, 0.52, 0.60, 0.52)
        cr.set_line_width(0.7)
        cr.stroke()

    # 2. Porcelain-white main tear-off paper body (with clipped bottom-right corner curl)
    curl = 21.0
    cr.new_sub_path()
    cr.move_to(x, y + hdr_h)
    cr.line_to(x + cw, y + hdr_h)
    cr.line_to(x + cw, y + ch - curl)
    cr.line_to(x + cw - curl, y + ch)
    cr.line_to(x + 6.5, y + ch)
    cr.arc(x + 6.5, y + ch - 6.5, 6.5, math.pi / 2.0, math.pi)
    cr.close_path()

    paper = cairo.LinearGradient(0, y + hdr_h, 0, y + ch)
    paper.add_color_stop_rgb(0.00, 1.00, 1.00, 1.00)
    paper.add_color_stop_rgb(0.75, 0.98, 0.99, 1.00)
    paper.add_color_stop_rgb(1.00, 0.92, 0.94, 0.97)
    cr.set_source(paper)
    cr.fill_preserve()
    cr.set_source_rgba(0.62, 0.68, 0.76, 0.85)
    cr.set_line_width(1.0)
    cr.stroke()

    # Subtle paper under-shadow below crimson header bar
    top_sh = cairo.LinearGradient(0, y + hdr_h, 0, y + hdr_h + 10.0)
    top_sh.add_color_stop_rgba(0.0, 0.34, 0.06, 0.05, 0.22)
    top_sh.add_color_stop_rgba(1.0, 0.34, 0.06, 0.05, 0.0)
    cr.rectangle(x + 0.5, y + hdr_h, cw - 1.0, 10.0)
    cr.set_source(top_sh)
    cr.fill()

    # 3. Glossy metallic crimson header (#d82c24 -> #a6140e)
    _rounded_rect_corners(cr, x, y, cw, hdr_h, r, r, 0.0, 0.0)
    hdr = cairo.LinearGradient(0, y, 0, y + hdr_h)
    hdr.add_color_stop_rgb(0.00, 0.95, 0.34, 0.29)
    hdr.add_color_stop_rgb(0.46, 0.85, 0.17, 0.14)
    hdr.add_color_stop_rgb(0.50, 0.72, 0.09, 0.07)
    hdr.add_color_stop_rgb(0.88, 0.65, 0.08, 0.05)
    hdr.add_color_stop_rgb(1.00, 0.52, 0.05, 0.04)
    cr.set_source(hdr)
    cr.fill_preserve()
    cr.set_source_rgba(0.45, 0.05, 0.04, 0.90)
    cr.set_line_width(1.0)
    cr.stroke()

    # Glossy glass upper half-shine on crimson header
    cr.save()
    _rounded_rect_corners(cr, x + 1.0, y + 1.0, cw - 2.0, hdr_h * 0.48, r - 1.0, r - 1.0, 0.0, 0.0)
    shine = cairo.LinearGradient(0, y + 1.0, 0, y + hdr_h * 0.50)
    shine.add_color_stop_rgba(0.0, 1.0, 1.0, 1.0, 0.44)
    shine.add_color_stop_rgba(1.0, 1.0, 1.0, 1.0, 0.05)
    cr.set_source(shine)
    cr.fill()
    cr.restore()

    # Two metallic binder rings
    _draw_binder_ring(cr, x + 28.0, y)
    _draw_binder_ring(cr, x + cw - 28.0, y)

    # Month + Year title
    month_name = i18n.t(f"month.{today.month}")
    my_text = i18n.t("cal.month_year", month=month_name, year=today.year)
    _draw_pango_text(
        cr,
        my_text,
        x + cw / 2.0,
        y + hdr_h * 0.65,
        12.2,
        (1.0, 1.0, 1.0, 0.99),
        weight=Pango.Weight.BOLD,
        max_width=cw - 14.0,
        shadow_rgba=(0.32, 0.02, 0.02, 0.78),
        shadow_dy=1.0,
    )

    # 4. Huge bold day numeral + localized weekday
    _draw_pango_text(
        cr,
        str(today.day),
        x + cw / 2.0,
        y + hdr_h + 44.0,
        54.0,
        (0.13, 0.18, 0.25, 0.96),
        weight=Pango.Weight.BOLD,
        shadow_rgba=(1.0, 1.0, 1.0, 0.80),
        shadow_dy=1.2,
    )

    wd = today.weekday()
    wd_text = i18n.t(f"weekday.{wd}")
    wd_col = (0.76, 0.14, 0.11, 0.96) if wd == 6 else (0.26, 0.34, 0.44, 0.94)
    _draw_pango_text(
        cr,
        wd_text,
        x + cw / 2.0,
        y + hdr_h + 81.0,
        13.2,
        wd_col,
        weight=Pango.Weight.SEMIBOLD,
        max_width=cw - 24.0,
    )

    # 5. Curled bottom-right page corner + curved shadow
    cx0, cy0 = x + cw - curl, y + ch - curl
    # Cast shadow under the peeled flap
    cr.move_to(cx0 - 3.0, y + ch)
    cr.curve_to(cx0 + 4.0, cy0 + 4.0, cx0 + 10.0, cy0 + 2.0, x + cw, cy0 - 2.0)
    cr.line_to(x + cw, cy0 + 2.0)
    cr.line_to(cx0 + 2.0, y + ch)
    cr.close_path()
    cr.set_source_rgba(0.10, 0.16, 0.24, 0.24)
    cr.fill()

    # Curled paper flap itself
    cr.move_to(cx0, y + ch)
    cr.curve_to(cx0 + 4.0, cy0 + 8.0, cx0 + 8.0, cy0 + 4.0, x + cw, cy0)
    cr.curve_to(cx0 + 11.0, cy0 + 11.0, cx0 + 10.0, cy0 + 12.0, cx0, y + ch)
    cr.close_path()
    curl_grad = cairo.LinearGradient(cx0, cy0, x + cw, y + ch)
    curl_grad.add_color_stop_rgb(0.00, 0.98, 0.99, 1.00)
    curl_grad.add_color_stop_rgb(0.45, 0.88, 0.91, 0.95)
    curl_grad.add_color_stop_rgb(1.00, 0.74, 0.79, 0.86)
    cr.set_source(curl_grad)
    cr.fill_preserve()
    cr.set_source_rgba(0.55, 0.62, 0.70, 0.72)
    cr.set_line_width(0.85)
    cr.stroke()

    cr.restore()


def draw_calendar_expanded(
    cr: cairo.Context,
    w: float,
    h: float,
    i18n: BaseI18n,
    year: int,
    month: int,
    today: datetime.date,
    selected_date: datetime.date | None,
) -> dict[str, tuple[float, float, float, float]]:
    """Render expanded 226x184 monthly 6x7 Windows 7 calendar grid & return hitboxes."""
    bw, bh = 226.0, 184.0
    scale = min(w / bw, h / bh)
    ox = (w - bw * scale) / 2.0
    oy = (h - bh * scale) / 2.0
    cr.save()
    cr.translate(ox, oy)
    cr.scale(scale, scale)

    x, y, cw, ch = 9.0, 12.0, 208.0, 162.0
    hdr_h = 34.0
    r = 8.0

    # Ambient shadow
    _draw_rrect_drop_shadow(cr, x, y, cw, ch, r, dy=4.0, layers=6, max_alpha=0.28)

    # Crisp porcelain paper sheet
    _rounded_rect_corners(cr, x, y + hdr_h, cw, ch - hdr_h, 0.0, 0.0, 7.0, 7.0)
    paper = cairo.LinearGradient(0, y + hdr_h, 0, y + ch)
    paper.add_color_stop_rgb(0.00, 1.00, 1.00, 1.00)
    paper.add_color_stop_rgb(1.00, 0.94, 0.96, 0.99)
    cr.set_source(paper)
    cr.fill_preserve()
    cr.set_source_rgba(0.58, 0.65, 0.74, 0.88)
    cr.set_line_width(1.0)
    cr.stroke()

    # Glossy crimson header
    _rounded_rect_corners(cr, x, y, cw, hdr_h, r, r, 0.0, 0.0)
    hdr = cairo.LinearGradient(0, y, 0, y + hdr_h)
    hdr.add_color_stop_rgb(0.00, 0.95, 0.34, 0.29)
    hdr.add_color_stop_rgb(0.46, 0.85, 0.17, 0.14)
    hdr.add_color_stop_rgb(0.50, 0.72, 0.09, 0.07)
    hdr.add_color_stop_rgb(1.00, 0.56, 0.06, 0.05)
    cr.set_source(hdr)
    cr.fill_preserve()
    cr.set_source_rgba(0.45, 0.05, 0.04, 0.92)
    cr.set_line_width(1.0)
    cr.stroke()

    # Upper gloss bar
    _rounded_rect_corners(cr, x + 1.0, y + 1.0, cw - 2.0, hdr_h * 0.46, r - 1.0, r - 1.0, 0.0, 0.0)
    shine = cairo.LinearGradient(0, y + 1.0, 0, y + hdr_h * 0.50)
    shine.add_color_stop_rgba(0.0, 1.0, 1.0, 1.0, 0.42)
    shine.add_color_stop_rgba(1.0, 1.0, 1.0, 1.0, 0.04)
    cr.set_source(shine)
    cr.fill()

    _draw_binder_ring(cr, x + 36.0, y)
    _draw_binder_ring(cr, x + cw - 36.0, y)

    # Prev / Next month arrows
    ay = y + hdr_h * 0.62
    cr.set_source_rgba(1.0, 1.0, 1.0, 0.94)
    # Left triangle
    cr.move_to(x + 11.0, ay)
    cr.line_to(x + 17.5, ay - 4.5)
    cr.line_to(x + 17.5, ay + 4.5)
    cr.close_path()
    cr.fill()
    # Right triangle
    cr.move_to(x + cw - 11.0, ay)
    cr.line_to(x + cw - 17.5, ay - 4.5)
    cr.line_to(x + cw - 17.5, ay + 4.5)
    cr.close_path()
    cr.fill()

    # Month + Year title
    month_name = i18n.t(f"month.{month}")
    my_text = i18n.t("cal.month_year", month=month_name, year=year)
    _draw_pango_text(
        cr,
        my_text,
        x + cw / 2.0,
        ay,
        11.8,
        (1.0, 1.0, 1.0, 0.99),
        weight=Pango.Weight.BOLD,
        max_width=cw - 56.0,
        shadow_rgba=(0.30, 0.02, 0.02, 0.78),
        shadow_dy=1.0,
    )

    # Weekday header strip (Sunday-first: Sun Mon Tue Wed Thu Fri Sat)
    gx = x + 8.0
    gw = cw - 16.0
    col_w = gw / 7.0
    wy = y + hdr_h + 12.0
    # Python weekday(): 6=Sun, 0=Mon, 1=Tue, 2=Wed, 3=Thu, 4=Fri, 5=Sat
    sun_first_order = [6, 0, 1, 2, 3, 4, 5]
    for ci, wd_idx in enumerate(sun_first_order):
        col = (0.76, 0.14, 0.11, 0.95) if wd_idx == 6 else (0.34, 0.42, 0.52, 0.92)
        _draw_pango_text(
            cr,
            i18n.t(f"wshort.{wd_idx}"),
            gx + (ci + 0.5) * col_w,
            wy,
            9.2,
            col,
            weight=Pango.Weight.BOLD,
        )

    # Thin divider beneath weekday labels
    cr.move_to(gx, wy + 8.5)
    cr.line_to(gx + gw, wy + 8.5)
    cr.set_source_rgba(0.76, 0.82, 0.89, 0.85)
    cr.set_line_width(0.8)
    cr.stroke()

    # 6x7 day grid
    cal = calendar.Calendar(firstweekday=6)
    month_days = list(cal.itermonthdates(year, month))
    while len(month_days) < 42:
        last = month_days[-1]
        month_days.append(last + datetime.timedelta(days=1))
    month_days = month_days[:42]

    grid_top = wy + 11.0
    row_h = (y + ch - 8.0 - grid_top) / 6.0

    hitboxes: dict[str, tuple[float, float, float, float]] = {}

    def _to_widget(rx: float, ry: float, rw: float, rh: float) -> tuple[float, float, float, float]:
        return (ox + rx * scale, oy + ry * scale, rw * scale, rh * scale)

    hitboxes["prev"] = _to_widget(x + 2.0, y + 4.0, 26.0, hdr_h - 4.0)
    hitboxes["next"] = _to_widget(x + cw - 28.0, y + 4.0, 26.0, hdr_h - 4.0)
    hitboxes["title"] = _to_widget(x + 32.0, y + 4.0, cw - 64.0, hdr_h - 4.0)
    hitboxes["collapse"] = _to_widget(x + cw - 18.0, y + ch - 18.0, 18.0, 18.0)

    for idx, d in enumerate(month_days):
        ri = idx // 7
        ci = idx % 7
        cx_cell = gx + ci * col_w
        cy_cell = grid_top + ri * row_h
        in_month = (d.month == month)
        is_today = (d == today)
        is_sel = (selected_date is not None and d == selected_date and not is_today)

        hitboxes[f"day:{d.isoformat()}"] = _to_widget(cx_cell, cy_cell, col_w, row_h)

        if is_today:
            # Iconic Windows 7 Glossy Sapphire-Blue Crystal Today Pill
            px, py, pw, ph = cx_cell + 1.5, cy_cell + 0.8, col_w - 3.0, row_h - 1.6
            _rounded_rect(cr, px, py, pw, ph, 3.2)
            pill = cairo.LinearGradient(0, py, 0, py + ph)
            pill.add_color_stop_rgb(0.00, 0.56, 0.86, 1.00)
            pill.add_color_stop_rgb(0.46, 0.24, 0.64, 0.94)
            pill.add_color_stop_rgb(0.50, 0.12, 0.50, 0.86)
            pill.add_color_stop_rgb(1.00, 0.24, 0.68, 0.96)
            cr.set_source(pill)
            cr.fill_preserve()
            cr.set_source_rgb(0.08, 0.35, 0.62)
            cr.set_line_width(0.85)
            cr.stroke()
            fg = (1.0, 1.0, 1.0, 0.99)
            wt = Pango.Weight.BOLD
        elif is_sel:
            px, py, pw, ph = cx_cell + 1.5, cy_cell + 0.8, col_w - 3.0, row_h - 1.6
            _rounded_rect(cr, px, py, pw, ph, 3.0)
            cr.set_source_rgba(0.76, 0.89, 0.99, 0.72)
            cr.fill_preserve()
            cr.set_source_rgba(0.32, 0.62, 0.88, 0.90)
            cr.set_line_width(0.8)
            cr.stroke()
            fg = (0.08, 0.24, 0.42, 0.98)
            wt = Pango.Weight.SEMIBOLD
        else:
            if not in_month:
                fg = (0.64, 0.69, 0.75, 0.86)
            elif ci == 0:
                fg = (0.76, 0.16, 0.12, 0.96)
            else:
                fg = (0.14, 0.20, 0.28, 0.96)
            wt = Pango.Weight.NORMAL

        _draw_pango_text(
            cr,
            str(d.day),
            cx_cell + col_w / 2.0,
            cy_cell + row_h / 2.0,
            9.6,
            fg,
            weight=wt,
        )

    # Subtle bottom-right collapse corner accent
    cr.move_to(x + cw - 11.0, y + ch)
    cr.line_to(x + cw, y + ch - 11.0)
    cr.line_to(x + cw, y + ch - 3.0)
    cr.arc(x + cw - 3.0, y + ch - 3.0, 3.0, 0.0, math.pi / 2.0)
    cr.close_path()
    cr.set_source_rgba(0.76, 0.82, 0.88, 0.65)
    cr.fill()

    cr.restore()
    return hitboxes


def draw_calendar_year_view(
    cr: cairo.Context,
    w: float,
    h: float,
    i18n: BaseI18n,
    year: int,
    today: datetime.date,
    selected_year: int,
    selected_month: int,
) -> dict[str, tuple[float, float, float, float]]:
    """Render 3x4 12-month Win7 Year View drill-out (`< 2026 >`) and return hitboxes."""
    bw, bh = 226.0, 184.0
    scale = min(w / bw, h / bh)
    ox = (w - bw * scale) / 2.0
    oy = (h - bh * scale) / 2.0
    cr.save()
    cr.translate(ox, oy)
    cr.scale(scale, scale)

    x, y, cw, ch = 9.0, 12.0, 208.0, 162.0
    hdr_h = 34.0
    r = 8.0

    _draw_rrect_drop_shadow(cr, x, y, cw, ch, r, dy=4.0, layers=6, max_alpha=0.28)

    _rounded_rect_corners(cr, x, y + hdr_h, cw, ch - hdr_h, 0.0, 0.0, 7.0, 7.0)
    paper = cairo.LinearGradient(0, y + hdr_h, 0, y + ch)
    paper.add_color_stop_rgb(0.00, 1.00, 1.00, 1.00)
    paper.add_color_stop_rgb(1.00, 0.94, 0.96, 0.99)
    cr.set_source(paper)
    cr.fill_preserve()
    cr.set_source_rgba(0.58, 0.65, 0.74, 0.88)
    cr.set_line_width(1.0)
    cr.stroke()

    _rounded_rect_corners(cr, x, y, cw, hdr_h, r, r, 0.0, 0.0)
    hdr = cairo.LinearGradient(0, y, 0, y + hdr_h)
    hdr.add_color_stop_rgb(0.00, 0.95, 0.34, 0.29)
    hdr.add_color_stop_rgb(0.46, 0.85, 0.17, 0.14)
    hdr.add_color_stop_rgb(0.50, 0.72, 0.09, 0.07)
    hdr.add_color_stop_rgb(1.00, 0.56, 0.06, 0.05)
    cr.set_source(hdr)
    cr.fill_preserve()
    cr.set_source_rgba(0.45, 0.05, 0.04, 0.92)
    cr.set_line_width(1.0)
    cr.stroke()

    _rounded_rect_corners(cr, x + 1.0, y + 1.0, cw - 2.0, hdr_h * 0.46, r - 1.0, r - 1.0, 0.0, 0.0)
    shine = cairo.LinearGradient(0, y + 1.0, 0, y + hdr_h * 0.50)
    shine.add_color_stop_rgba(0.0, 1.0, 1.0, 1.0, 0.42)
    shine.add_color_stop_rgba(1.0, 1.0, 1.0, 1.0, 0.04)
    cr.set_source(shine)
    cr.fill()

    _draw_binder_ring(cr, x + 36.0, y)
    _draw_binder_ring(cr, x + cw - 36.0, y)

    ay = y + hdr_h * 0.62
    cr.set_source_rgba(1.0, 1.0, 1.0, 0.94)
    cr.move_to(x + 11.0, ay)
    cr.line_to(x + 17.5, ay - 4.5)
    cr.line_to(x + 17.5, ay + 4.5)
    cr.close_path()
    cr.fill()
    cr.move_to(x + cw - 11.0, ay)
    cr.line_to(x + cw - 17.5, ay - 4.5)
    cr.line_to(x + cw - 17.5, ay + 4.5)
    cr.close_path()
    cr.fill()

    _draw_pango_text(
        cr,
        str(year),
        x + cw / 2.0,
        ay,
        12.4,
        (1.0, 1.0, 1.0, 0.99),
        weight=Pango.Weight.BOLD,
        max_width=cw - 56.0,
        shadow_rgba=(0.30, 0.02, 0.02, 0.78),
        shadow_dy=1.0,
    )

    hitboxes: dict[str, tuple[float, float, float, float]] = {}

    def _to_widget(rx: float, ry: float, rw: float, rh: float) -> tuple[float, float, float, float]:
        return (ox + rx * scale, oy + ry * scale, rw * scale, rh * scale)

    hitboxes["prev"] = _to_widget(x + 2.0, y + 4.0, 26.0, hdr_h - 4.0)
    hitboxes["next"] = _to_widget(x + cw - 28.0, y + 4.0, 26.0, hdr_h - 4.0)
    hitboxes["title"] = _to_widget(x + 32.0, y + 4.0, cw - 64.0, hdr_h - 4.0)
    hitboxes["collapse"] = _to_widget(x + cw - 18.0, y + ch - 18.0, 18.0, 18.0)

    gx = x + 10.0
    gy = y + hdr_h + 10.0
    gw = cw - 20.0
    gh = ch - hdr_h - 20.0
    col_w = gw / 4.0
    row_h = gh / 3.0

    for m in range(1, 13):
        ri = (m - 1) // 4
        ci = (m - 1) % 4
        cx_cell = gx + ci * col_w
        cy_cell = gy + ri * row_h
        hitboxes[f"month:{m}"] = _to_widget(cx_cell, cy_cell, col_w, row_h)

        is_cur_month = (year == today.year and m == today.month)
        is_sel_month = (year == selected_year and m == selected_month and not is_cur_month)

        if is_cur_month:
            px, py, pw, ph = cx_cell + 3.0, cy_cell + 4.0, col_w - 6.0, row_h - 8.0
            _rounded_rect(cr, px, py, pw, ph, 4.0)
            pill = cairo.LinearGradient(0, py, 0, py + ph)
            pill.add_color_stop_rgb(0.00, 0.56, 0.86, 1.00)
            pill.add_color_stop_rgb(0.46, 0.24, 0.64, 0.94)
            pill.add_color_stop_rgb(0.50, 0.12, 0.50, 0.86)
            pill.add_color_stop_rgb(1.00, 0.24, 0.68, 0.96)
            cr.set_source(pill)
            cr.fill_preserve()
            cr.set_source_rgb(0.08, 0.35, 0.62)
            cr.set_line_width(0.9)
            cr.stroke()
            fg = (1.0, 1.0, 1.0, 0.99)
            wt = Pango.Weight.BOLD
        elif is_sel_month:
            px, py, pw, ph = cx_cell + 3.0, cy_cell + 4.0, col_w - 6.0, row_h - 8.0
            _rounded_rect(cr, px, py, pw, ph, 4.0)
            cr.set_source_rgba(0.76, 0.89, 0.99, 0.72)
            cr.fill_preserve()
            cr.set_source_rgba(0.32, 0.62, 0.88, 0.90)
            cr.set_line_width(0.85)
            cr.stroke()
            fg = (0.08, 0.24, 0.42, 0.98)
            wt = Pango.Weight.SEMIBOLD
        else:
            fg = (0.14, 0.20, 0.28, 0.96)
            wt = Pango.Weight.NORMAL

        _draw_pango_text(
            cr,
            i18n.t(f"mshort.{m}"),
            cx_cell + col_w / 2.0,
            cy_cell + row_h / 2.0,
            10.2,
            fg,
            weight=wt,
            max_width=col_w - 6.0,
        )

    cr.move_to(x + cw - 11.0, y + ch)
    cr.line_to(x + cw, y + ch - 11.0)
    cr.line_to(x + cw, y + ch - 3.0)
    cr.arc(x + cw - 3.0, y + ch - 3.0, 3.0, 0.0, math.pi / 2.0)
    cr.close_path()
    cr.set_source_rgba(0.76, 0.82, 0.88, 0.65)
    cr.fill()

    cr.restore()
    return hitboxes


class CalendarGadget(Gtk.Box):
    """Iconic Windows 7 crimson tear-off desk calendar with compact/expanded flip and Year View drill-out."""

    GADGET_ID = "calendar"

    def __init__(
        self,
        i18n: BaseI18n,
        *,
        expanded: bool = False,
        compact_size: tuple[int, int] = (156, 160),
        expanded_size: tuple[int, int] = (226, 184),
        interactive: bool = True,
        on_expanded_changed: Callable[[bool], None] | None = None,
        on_open_gallery: Callable[[], None] | None = None,
        on_close: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.i18n = i18n
        self.expanded = expanded
        self._compact_size = compact_size
        self._expanded_size = expanded_size
        self._interactive = interactive
        self._on_expanded_changed = on_expanded_changed
        self._on_open_gallery = on_open_gallery
        self._on_close = on_close

        today = datetime.date.today()
        self._today = today
        self._view_year = today.year
        self._view_month = today.month
        self._view_mode: str = "month"  # "month" | "year"
        self._selected_date: datetime.date | None = None
        self._hitboxes: dict[str, tuple[float, float, float, float]] = {}
        self._timer_id = 0

        self.area = Gtk.DrawingArea()
        self._apply_size()
        self.area.set_halign(Gtk.Align.CENTER)
        self.area.set_valign(Gtk.Align.CENTER)
        self.area.set_draw_func(self._on_draw)
        self.append(self.area)

        if interactive:
            click = Gtk.GestureClick()
            click.set_button(1)
            click.connect("pressed", self._on_left_pressed)
            self.area.add_controller(click)
            _attach_context_popover(self.area, self._build_context_menu)

        self.connect("map", self._on_map)
        self.connect("unmap", self._on_unmap)
        self.connect("destroy", self._on_unmap)

    def _apply_size(self) -> None:
        w, h = self._expanded_size if self.expanded else self._compact_size
        self.area.set_content_width(w)
        self.area.set_content_height(h)
        self.queue_resize()

    def _on_map(self, *_args) -> None:
        if self._timer_id == 0:
            self._timer_id = GLib.timeout_add_seconds(30, self._on_date_check)

    def _on_unmap(self, *_args) -> None:
        if self._timer_id:
            GLib.source_remove(self._timer_id)
            self._timer_id = 0

    def _on_date_check(self) -> bool:
        now_d = datetime.date.today()
        if now_d != self._today:
            self._today = now_d
            self._view_year = now_d.year
            self._view_month = now_d.month
            self.area.queue_draw()
        return True

    def _on_draw(self, _area: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        self._today = datetime.date.today()
        if self.expanded:
            if self._view_mode == "year":
                self._hitboxes = draw_calendar_year_view(
                    cr,
                    float(w),
                    float(h),
                    self.i18n,
                    self._view_year,
                    self._today,
                    self._selected_date.year if self._selected_date else self._view_year,
                    self._selected_date.month if self._selected_date else self._view_month,
                )
            else:
                self._hitboxes = draw_calendar_expanded(
                    cr,
                    float(w),
                    float(h),
                    self.i18n,
                    self._view_year,
                    self._view_month,
                    self._today,
                    self._selected_date,
                )
        else:
            self._hitboxes = {}
            draw_calendar_compact(cr, float(w), float(h), self.i18n, self._today)

    @staticmethod
    def _pt_in(x: float, y: float, rect: tuple[float, float, float, float]) -> bool:
        rx, ry, rw, rh = rect
        return rx <= x <= rx + rw and ry <= y <= ry + rh

    def toggle_view_mode(self) -> str:
        """Toggle expanded calendar header between 6x7 `'month'` view and 3x4 `'year'` view."""
        self._view_mode = "year" if self._view_mode == "month" else "month"
        self.area.queue_draw()
        return self._view_mode

    def step_prev(self) -> None:
        """Step backward by 1 month (month view) or 1 year (year view)."""
        if self._view_mode == "year":
            self._shift_year(-1)
        else:
            self._shift_month(-1)

    def step_next(self) -> None:
        """Step forward by 1 month (month view) or 1 year (year view)."""
        if self._view_mode == "year":
            self._shift_year(1)
        else:
            self._shift_month(1)

    def select_month(self, month: int) -> None:
        """Jump from Year View directly into the chosen month (1..12)."""
        self._view_month = max(1, min(12, int(month)))
        self._view_mode = "month"
        self.area.queue_draw()

    def _on_left_pressed(self, gesture: Gtk.GestureClick, n_press: int, x: float, y: float) -> None:
        w = float(self.area.get_width() or self._compact_size[0])
        h = float(self.area.get_height() or self._compact_size[1])

        # Double-click anywhere flips compact <-> expanded cleanly
        if n_press == 2:
            gesture.set_state(Gtk.EventSequenceState.CLAIMED)
            self.toggle_expanded()
            return

        if not self.expanded:
            # Clicking the curled bottom-right corner expands to monthly grid
            if x >= w - 36.0 and y >= h - 36.0:
                gesture.set_state(Gtk.EventSequenceState.CLAIMED)
                self.set_expanded(True)
            # Otherwise leave unclaimed so Gtk.WindowHandle can drag smoothly!
            return

        # Expanded mode interactive hotzones
        if "prev" in self._hitboxes and self._pt_in(x, y, self._hitboxes["prev"]):
            gesture.set_state(Gtk.EventSequenceState.CLAIMED)
            self.step_prev()
            return
        if "next" in self._hitboxes and self._pt_in(x, y, self._hitboxes["next"]):
            gesture.set_state(Gtk.EventSequenceState.CLAIMED)
            self.step_next()
            return
        if "title" in self._hitboxes and self._pt_in(x, y, self._hitboxes["title"]):
            gesture.set_state(Gtk.EventSequenceState.CLAIMED)
            self.toggle_view_mode()
            return
        if "collapse" in self._hitboxes and self._pt_in(x, y, self._hitboxes["collapse"]):
            gesture.set_state(Gtk.EventSequenceState.CLAIMED)
            self._view_mode = "month"
            self.set_expanded(False)
            return
        if self._view_mode == "year":
            for key, rect in self._hitboxes.items():
                if key.startswith("month:") and self._pt_in(x, y, rect):
                    gesture.set_state(Gtk.EventSequenceState.CLAIMED)
                    try:
                        self.select_month(int(key[6:]))
                    except ValueError:
                        pass
                    return
            return
        for key, rect in self._hitboxes.items():
            if key.startswith("day:") and self._pt_in(x, y, rect):
                gesture.set_state(Gtk.EventSequenceState.CLAIMED)
                try:
                    self._selected_date = datetime.date.fromisoformat(key[4:])
                    self._view_year = self._selected_date.year
                    self._view_month = self._selected_date.month
                    self.area.queue_draw()
                except Exception:
                    pass
                return

    def _shift_year(self, delta: int) -> None:
        self._view_year = max(1, min(9999, self._view_year + int(delta)))
        self.area.queue_draw()

    def _shift_month(self, delta: int) -> None:
        m = self._view_month + delta
        y = self._view_year
        if m < 1:
            m = 12
            y -= 1
        elif m > 12:
            m = 1
            y += 1
        self._view_year = max(1, min(9999, y))
        self._view_month = m
        self.area.queue_draw()

    def jump_today(self) -> None:
        today = datetime.date.today()
        self._today = today
        self._view_year = today.year
        self._view_month = today.month
        self._view_mode = "month"
        self._selected_date = today
        self.area.queue_draw()

    def set_expanded(self, expanded: bool) -> None:
        if self.expanded == expanded:
            return
        self.expanded = expanded
        self._view_mode = "month"
        if expanded:
            today = datetime.date.today()
            self._view_year = today.year
            self._view_month = today.month
        self._apply_size()
        self.area.queue_draw()
        if self._on_expanded_changed:
            self._on_expanded_changed(self.expanded)

    def toggle_expanded(self) -> None:
        self.set_expanded(not self.expanded)

    def cycle_style(self) -> None:
        self.toggle_expanded()

    def refresh_i18n(self) -> None:
        self.area.queue_draw()

    def _build_context_menu(self, pop: Win32MenuPopover) -> None:
        _add_pop_item(
            pop,
            self.i18n.t("menu.cal_compact"),
            lambda: self.set_expanded(False),
            checked=(not self.expanded),
            radio=True,
        )
        _add_pop_item(
            pop,
            self.i18n.t("menu.cal_expand"),
            lambda: self.set_expanded(True),
            checked=self.expanded,
            radio=True,
        )
        _add_pop_item(pop, self.i18n.t("menu.cal_today"), self.jump_today, icon_name="go-jump-symbolic")
        pop.add_separator()
        _append_floating_window_menu_items(self, pop, self.i18n)
        if self._on_open_gallery:
            _add_pop_item(pop, self.i18n.t("menu.gallery"), self._on_open_gallery, icon_name="aero7-gadgets")
        if self._on_close:
            _add_pop_item(pop, self.i18n.t("menu.close"), self._on_close, icon_name="window-close-symbolic")


# ---------------------------------------------------------------------------
# Gadget 4: StickyNoteGadget (204x204px Translucent 6-Color Pastel Note)
# ---------------------------------------------------------------------------


def draw_sticky_preview_artwork(cr: cairo.Context, w: float, h: float, color_name: str = "yellow") -> None:
    """Crisp Cairo miniature preview of a Windows 7 pastel sticky note (for Gallery)."""
    base = 128.0
    scale = min(w / base, h / base)
    cr.save()
    cr.translate((w - base * scale) / 2.0, (h - base * scale) / 2.0)
    cr.scale(scale, scale)

    pal = STICKY_PALETTES.get(color_name, STICKY_PALETTES["yellow"])
    x, y, nw, nh = 16.0, 14.0, 96.0, 98.0
    hdr_h = 20.0
    curl = 17.0

    _draw_rrect_drop_shadow(cr, x, y, nw, nh, 4.0, dy=4.0, layers=5, max_alpha=0.25)

    # Note paper shape with bottom-right fold
    cr.new_sub_path()
    cr.move_to(x + 3.0, y)
    cr.line_to(x + nw - 3.0, y)
    cr.arc(x + nw - 3.0, y + 3.0, 3.0, -math.pi / 2.0, 0.0)
    cr.line_to(x + nw, y + nh - curl)
    cr.line_to(x + nw - curl, y + nh)
    cr.line_to(x + 3.0, y + nh)
    cr.arc(x + 3.0, y + nh - 3.0, 3.0, math.pi / 2.0, math.pi)
    cr.line_to(x, y + 3.0)
    cr.arc(x + 3.0, y + 3.0, 3.0, math.pi, 3.0 * math.pi / 2.0)
    cr.close_path()

    body = cairo.LinearGradient(0, y, 0, y + nh)
    body.add_color_stop_rgba(0.0, *_hex_to_rgb(pal["top"]), 0.96)
    body.add_color_stop_rgba(1.0, *_hex_to_rgb(pal["bot"]), 0.96)
    cr.set_source(body)
    cr.fill_preserve()
    cr.set_source_rgba(*_hex_to_rgb(pal["border"]), 0.90)
    cr.set_line_width(1.1)
    cr.stroke()

    # Glossy header strip
    _rounded_rect_corners(cr, x + 0.6, y + 0.6, nw - 1.2, hdr_h, 2.5, 2.5, 0.0, 0.0)
    hdr = cairo.LinearGradient(0, y, 0, y + hdr_h)
    hdr.add_color_stop_rgba(0.0, *_hex_to_rgb(pal["hdr_top"]), 0.96)
    hdr.add_color_stop_rgba(1.0, *_hex_to_rgb(pal["hdr_bot"]), 0.96)
    cr.set_source(hdr)
    cr.fill()

    # Tiny + and × glyphs in header
    ink = _hex_to_rgb(pal["ink"])
    cr.set_source_rgba(*ink, 0.55)
    cr.set_line_width(1.4)
    cr.move_to(x + 11.0, y + 7.0)
    cr.line_to(x + 11.0, y + 14.0)
    cr.move_to(x + 7.5, y + 10.5)
    cr.line_to(x + 14.5, y + 10.5)
    cr.stroke()

    cr.move_to(x + nw - 13.5, y + 7.5)
    cr.line_to(x + nw - 8.5, y + 12.5)
    cr.move_to(x + nw - 8.5, y + 7.5)
    cr.line_to(x + nw - 13.5, y + 12.5)
    cr.stroke()

    # Subtle handwritten note lines
    for i, frac in enumerate((0.76, 0.62, 0.70, 0.44)):
        ly = y + hdr_h + 15.0 + i * 14.0
        cr.move_to(x + 12.0, ly)
        cr.line_to(x + 12.0 + (nw - 24.0) * frac, ly)
        cr.set_source_rgba(*ink, 0.32 if i > 0 else 0.48)
        cr.set_line_width(2.4 if i == 0 else 1.8)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.stroke()

    # Curled bottom-right fold
    fx, fy = x + nw - curl, y + nh - curl
    cr.move_to(fx, y + nh)
    cr.line_to(fx + 3.0, fy + 3.0)
    cr.line_to(x + nw, fy)
    cr.close_path()
    cr.set_source_rgba(*_hex_to_rgb(pal["hdr_bot"]), 0.95)
    cr.fill_preserve()
    cr.set_source_rgba(*_hex_to_rgb(pal["border"]), 0.78)
    cr.set_line_width(0.9)
    cr.stroke()

    cr.restore()


class StickyNoteGadget(Gtk.Box):
    """Authentic Windows 7 translucent 6-color pastel sticky note with auto-save."""

    GADGET_ID = "notes"

    def __init__(
        self,
        i18n: BaseI18n,
        store: StickyNotesStore,
        *,
        note_id: str,
        color: str = "yellow",
        initial_text: str = "",
        width: int = 204,
        height: int = 204,
        draggable_header: bool = True,
        show_close_in_header: bool = True,
        on_new_note: Callable[[], None] | None = None,
        on_open_gallery: Callable[[], None] | None = None,
        on_close: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.i18n = i18n
        self.store = store
        self.note_id = note_id
        self.color = color if color in STICKY_PALETTES else "yellow"
        self._on_new_note = on_new_note
        self._on_open_gallery = on_open_gallery
        self._on_close = on_close
        self._save_timer_id = 0
        self._loading = False

        self.set_size_request(width, height)
        self.add_css_class("aero7-sticky-card")
        self.add_css_class(f"note-{self.color}")

        # 24px Glossy Top Header Strip (wrapped in Gtk.WindowHandle for smooth drag)
        header_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        header_row.add_css_class("aero7-sticky-header")

        self.btn_add = Gtk.Button(label="+")
        self.btn_add.add_css_class("aero7-sticky-hdr-btn")
        self.btn_add.connect("clicked", lambda _b: self._trigger_new_note())
        header_row.append(self.btn_add)

        spacer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        spacer.set_hexpand(True)
        header_row.append(spacer)

        self.btn_color = Gtk.Button(label="⚙")
        self.btn_color.add_css_class("aero7-sticky-hdr-btn")
        self.btn_color.connect("clicked", lambda _b: self.cycle_style())
        header_row.append(self.btn_color)

        self.btn_close: Gtk.Button | None = None
        if show_close_in_header:
            self.btn_close = Gtk.Button(label="×")
            self.btn_close.add_css_class("aero7-sticky-hdr-btn")
            self.btn_close.add_css_class("close")
            self.btn_close.connect("clicked", lambda _b: self._trigger_close())
            header_row.append(self.btn_close)

        if draggable_header:
            handle = Gtk.WindowHandle()
            handle.set_child(header_row)
            self.append(handle)
            _attach_context_popover(handle, self._build_context_menu)
        else:
            self.append(header_row)
            _attach_context_popover(header_row, self._build_context_menu)

        # Crisp Editable Gtk.TextView Body
        scroll = Gtk.ScrolledWindow()
        scroll.add_css_class("aero7-sticky-scroll")
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_hexpand(True)
        scroll.set_vexpand(True)

        self.text_view = Gtk.TextView()
        self.text_view.add_css_class("gadget-note-view")
        self.text_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self.text_view.set_left_margin(10)
        self.text_view.set_right_margin(10)
        self.text_view.set_top_margin(8)
        self.text_view.set_bottom_margin(10)
        self.text_view.set_hexpand(True)
        self.text_view.set_vexpand(True)

        self.buffer = self.text_view.get_buffer()
        self._tag_bold = self.buffer.create_tag("bold", weight=Pango.Weight.BOLD)
        self._tag_italic = self.buffer.create_tag("italic", style=Pango.Style.ITALIC)
        self._tag_underline = self.buffer.create_tag("underline", underline=Pango.Underline.SINGLE)
        self._loading = True
        self.buffer.set_text(initial_text)
        self._loading = False
        self.buffer.connect("changed", self._on_text_changed)

        # Classic Win7 Sticky Notes rich formatting shortcuts (Ctrl+B/I/U, Ctrl+Shift+L bullets)
        key_ctrl = Gtk.EventControllerKey()
        key_ctrl.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        key_ctrl.connect("key-pressed", self._on_note_key_pressed)
        self.text_view.add_controller(key_ctrl)

        scroll.set_child(self.text_view)
        self.append(scroll)

        self.refresh_i18n()
        self.connect("destroy", self._on_destroy)

    def _trigger_new_note(self) -> None:
        if self._on_new_note:
            self._on_new_note()

    def _trigger_close(self) -> None:
        self.flush_save()
        if self._on_close:
            self._on_close()

    def _on_text_changed(self, *_args) -> None:
        if self._loading:
            return
        if self._save_timer_id:
            GLib.source_remove(self._save_timer_id)
        self._save_timer_id = GLib.timeout_add(400, self._commit_save)

    def _commit_save(self) -> bool:
        self._save_timer_id = 0
        self.flush_save()
        return False

    def flush_save(self) -> None:
        if self._save_timer_id:
            GLib.source_remove(self._save_timer_id)
            self._save_timer_id = 0
        start, end = self.buffer.get_bounds()
        txt = self.buffer.get_text(start, end, True)
        self.store.update_note(self.note_id, text=txt, color=self.color)

    def _on_destroy(self, *_args) -> None:
        self.flush_save()

    def set_color(self, color_name: str) -> None:
        if color_name not in STICKY_PALETTES:
            return
        self.remove_css_class(f"note-{self.color}")
        self.color = color_name
        self.add_css_class(f"note-{self.color}")
        self.flush_save()

    def cycle_style(self) -> None:
        idx = STICKY_COLOR_ORDER.index(self.color) if self.color in STICKY_COLOR_ORDER else 0
        next_color = STICKY_COLOR_ORDER[(idx + 1) % len(STICKY_COLOR_ORDER)]
        self.set_color(next_color)

    def refresh_i18n(self) -> None:
        self.btn_add.set_tooltip_text(self.i18n.t("tip.new_note"))
        self.btn_color.set_tooltip_text(self.i18n.t("tip.cycle_color"))
        if self.btn_close is not None:
            self.btn_close.set_tooltip_text(self.i18n.t("tip.close"))

    def _toggle_format_tag(self, tag: Gtk.TextTag) -> None:
        bounds = self.buffer.get_selection_bounds()
        if not bounds:
            ins = self.buffer.get_iter_at_mark(self.buffer.get_insert())
            start = ins.copy()
            end = ins.copy()
            start.set_line_offset(0)
            if not end.ends_line():
                end.forward_to_line_end()
        else:
            start, end = bounds
        if start.compare(end) == 0:
            return
        if start.has_tag(tag):
            self.buffer.remove_tag(tag, start, end)
        else:
            self.buffer.apply_tag(tag, start, end)

    def _toggle_bullets_shortcut(self) -> None:
        bounds = self.buffer.get_selection_bounds()
        if bounds:
            start, end = bounds
        else:
            ins = self.buffer.get_iter_at_mark(self.buffer.get_insert())
            start = ins.copy()
            end = ins.copy()
        start.set_line_offset(0)
        if not end.ends_line():
            end.forward_to_line_end()
        orig = self.buffer.get_text(start, end, True)
        updated = toggle_bullet_lines(orig)
        if updated != orig:
            self.buffer.begin_user_action()
            self.buffer.delete(start, end)
            self.buffer.insert(start, updated)
            self.buffer.end_user_action()

    def _on_note_key_pressed(
        self,
        _ctrl: Gtk.EventControllerKey,
        keyval: int,
        _keycode: int,
        state: Gdk.ModifierType,
    ) -> bool:
        ctrl = bool(state & Gdk.ModifierType.CONTROL_MASK)
        alt = bool(state & Gdk.ModifierType.ALT_MASK)
        shift = bool(state & Gdk.ModifierType.SHIFT_MASK)
        if not ctrl or alt:
            return False
        lk = Gdk.keyval_to_lower(keyval)
        if not shift and lk == Gdk.KEY_b:
            self._toggle_format_tag(self._tag_bold)
            return True
        if not shift and lk == Gdk.KEY_i:
            self._toggle_format_tag(self._tag_italic)
            return True
        if not shift and lk == Gdk.KEY_u:
            self._toggle_format_tag(self._tag_underline)
            return True
        if shift and lk == Gdk.KEY_l:
            self._toggle_bullets_shortcut()
            return True
        return False

    def _build_context_menu(self, pop: Win32MenuPopover) -> None:
        for col_key in STICKY_COLOR_ORDER:
            _add_pop_item(
                pop,
                self.i18n.t(f"note.color.{col_key}"),
                lambda c=col_key: self.set_color(c),
                checked=(self.color == col_key),
                radio=True,
                swatch_hex=STICKY_PALETTES[col_key]["swatch"],
            )
        pop.add_separator()
        _append_floating_window_menu_items(self, pop, self.i18n)
        if self._on_new_note:
            _add_pop_item(pop, self.i18n.t("menu.new_note"), self._trigger_new_note, icon_name="list-add-symbolic")
        if self._on_open_gallery:
            _add_pop_item(pop, self.i18n.t("menu.gallery"), self._on_open_gallery, icon_name="aero7-gadgets")
        if self._on_close:
            _add_pop_item(pop, self.i18n.t("menu.close"), self._trigger_close, icon_name="window-close-symbolic")


# ---------------------------------------------------------------------------
# Gadget 5: SlideShowGadget (176x146px Classic Win7 Frosted Glass Photo Frame)
# ---------------------------------------------------------------------------


# Backward-compatible private alias for SlideShowGadget callers
_pixbuf_to_cairo_surface = pixbuf_to_cairo_surface


def _load_photo_surface(path: Path, max_edge: int = 384) -> cairo.ImageSurface | None:
    """Decode an image file scaled for a 176x146 HiDPI gadget frame, honoring EXIF."""
    try:
        info = GdkPixbuf.Pixbuf.get_file_info(str(path))
        orig_w = int(info[1]) if info and len(info) >= 3 else 0
        orig_h = int(info[2]) if info and len(info) >= 3 else 0
        if orig_w > 0 and orig_h > 0 and (orig_w > max_edge or orig_h > max_edge):
            min_side = min(orig_w, orig_h)
            scale = max_edge / float(min_side)
            sw = max(1, int(round(orig_w * scale)))
            sh = max(1, int(round(orig_h * scale)))
            cap = int(max_edge * 2.5)
            if sw > cap or sh > cap:
                fit = cap / float(max(sw, sh))
                sw = max(1, int(round(sw * fit)))
                sh = max(1, int(round(sh * fit)))
            pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(path), sw, sh, True)
        else:
            pb = GdkPixbuf.Pixbuf.new_from_file(str(path))
        if pb is None:
            return None
        try:
            oriented = pb.apply_embedded_orientation()
            if oriented is not None:
                pb = oriented
        except Exception:
            pass
        return _pixbuf_to_cairo_surface(pb)
    except Exception:
        return None


def _paint_surface_cover(
    cr: cairo.Context,
    surf: cairo.ImageSurface,
    x: float,
    y: float,
    w: float,
    h: float,
    alpha: float = 1.0,
) -> None:
    """Aspect-fill (center-crop) a Cairo surface into (x, y, w, h)."""
    sw = float(surf.get_width())
    sh = float(surf.get_height())
    if sw <= 0.0 or sh <= 0.0 or w <= 0.0 or h <= 0.0:
        return
    scale = max(w / sw, h / sh)
    dw = sw * scale
    dh = sh * scale
    ox = x + (w - dw) / 2.0
    oy = y + (h - dh) / 2.0

    cr.save()
    cr.translate(ox, oy)
    cr.scale(scale, scale)
    pat = cairo.SurfacePattern(surf)
    pat.set_filter(cairo.FILTER_BILINEAR)
    cr.set_source(pat)
    if alpha >= 0.999:
        cr.paint()
    else:
        cr.paint_with_alpha(max(0.0, min(1.0, alpha)))
    cr.restore()


def draw_aurora_placeholder(cr: cairo.Context, x: float, y: float, w: float, h: float) -> None:
    """
    Built-in Windows 7 Aero Aurora Glass placeholder painting rendered whenever
    the configured picture folder is empty or unavailable.
    """
    cr.save()
    cr.rectangle(x, y, w, h)
    cr.clip()

    # 1. Deep midnight-sapphire to luminous turquoise sky gradient
    sky = cairo.LinearGradient(x, y, x + w * 0.25, y + h)
    sky.add_color_stop_rgb(0.00, 0.03, 0.12, 0.26)
    sky.add_color_stop_rgb(0.38, 0.05, 0.27, 0.48)
    sky.add_color_stop_rgb(0.70, 0.09, 0.48, 0.69)
    sky.add_color_stop_rgb(1.00, 0.04, 0.19, 0.34)
    cr.set_source(sky)
    cr.rectangle(x, y, w, h)
    cr.fill()

    # 2. Luminous horizon aurora bloom
    bloom = cairo.RadialGradient(
        x + w * 0.62,
        y + h * 0.56,
        w * 0.03,
        x + w * 0.62,
        y + h * 0.56,
        w * 0.72,
    )
    bloom.add_color_stop_rgba(0.0, 0.72, 0.98, 1.00, 0.72)
    bloom.add_color_stop_rgba(0.35, 0.24, 0.84, 0.92, 0.42)
    bloom.add_color_stop_rgba(0.72, 0.08, 0.44, 0.78, 0.16)
    bloom.add_color_stop_rgba(1.0, 0.02, 0.14, 0.30, 0.0)
    cr.set_source(bloom)
    cr.rectangle(x, y, w, h)
    cr.fill()

    # 3. Flowing translucent Win7 Aurora ribbons (emerald-mint, electric cyan, pearl-aqua)
    ribbons = (
        (
            (0.00, 0.62),
            (0.26, 0.22),
            (0.62, 0.52),
            (1.02, 0.16),
            0.22,
            (0.24, 0.94, 0.80, 0.54),
            (0.16, 0.68, 0.96, 0.00),
        ),
        (
            (-0.04, 0.44),
            (0.34, 0.10),
            (0.66, 0.40),
            (1.04, 0.28),
            0.18,
            (0.68, 0.98, 1.00, 0.52),
            (0.22, 0.78, 1.00, 0.00),
        ),
        (
            (0.08, 0.74),
            (0.42, 0.36),
            (0.72, 0.56),
            (1.04, 0.38),
            0.16,
            (0.48, 0.96, 0.68, 0.40),
            (0.12, 0.56, 0.84, 0.00),
        ),
    )
    for p0, c1, c2, p3, thickness, top_rgba, bot_rgba in ribbons:
        cr.new_path()
        cr.move_to(x + w * p0[0], y + h * p0[1])
        cr.curve_to(
            x + w * c1[0],
            y + h * c1[1],
            x + w * c2[0],
            y + h * c2[1],
            x + w * p3[0],
            y + h * p3[1],
        )
        cr.line_to(x + w * p3[0], y + h * (p3[1] + thickness))
        cr.curve_to(
            x + w * c2[0],
            y + h * (c2[1] + thickness * 0.92),
            x + w * c1[0],
            y + h * (c1[1] + thickness * 1.15),
            x + w * p0[0],
            y + h * (p0[1] + thickness * 0.85),
        )
        cr.close_path()
        rgrad = cairo.LinearGradient(x, y + h * 0.10, x, y + h * 0.85)
        rgrad.add_color_stop_rgba(0.0, *top_rgba)
        rgrad.add_color_stop_rgba(1.0, *bot_rgba)
        cr.set_source(rgrad)
        cr.fill()

    # 4. Sweeping diagonal glass light shaft
    shaft = cairo.LinearGradient(x + w * 0.05, y, x + w * 0.55, y + h * 0.80)
    shaft.add_color_stop_rgba(0.0, 1.0, 1.0, 1.0, 0.24)
    shaft.add_color_stop_rgba(0.5, 0.72, 0.94, 1.0, 0.09)
    shaft.add_color_stop_rgba(1.0, 0.30, 0.72, 0.96, 0.0)
    cr.new_path()
    cr.move_to(x + w * 0.08, y)
    cr.line_to(x + w * 0.44, y)
    cr.line_to(x + w * 0.16, y + h * 0.82)
    cr.line_to(x - w * 0.06, y + h * 0.82)
    cr.close_path()
    cr.set_source(shaft)
    cr.fill()

    # 5. Distant & foreground alpine silhouettes
    horizon_y = y + h * 0.72
    cr.new_path()
    cr.move_to(x, horizon_y)
    cr.line_to(x + w * 0.18, y + h * 0.54)
    cr.line_to(x + w * 0.36, y + h * 0.64)
    cr.line_to(x + w * 0.58, y + h * 0.49)
    cr.line_to(x + w * 0.78, y + h * 0.61)
    cr.line_to(x + w * 0.92, y + h * 0.53)
    cr.line_to(x + w, y + h * 0.60)
    cr.line_to(x + w, horizon_y + 1.0)
    cr.close_path()
    far_mtn = cairo.LinearGradient(x, y + h * 0.48, x, horizon_y)
    far_mtn.add_color_stop_rgba(0.0, 0.14, 0.38, 0.62, 0.78)
    far_mtn.add_color_stop_rgba(1.0, 0.05, 0.18, 0.34, 0.92)
    cr.set_source(far_mtn)
    cr.fill()

    cr.new_path()
    cr.move_to(x, horizon_y + 1.0)
    cr.line_to(x + w * 0.14, y + h * 0.62)
    cr.line_to(x + w * 0.29, y + h * 0.69)
    cr.line_to(x + w * 0.46, y + h * 0.59)
    cr.line_to(x + w * 0.67, y + h * 0.68)
    cr.line_to(x + w * 0.86, y + h * 0.62)
    cr.line_to(x + w, y + h * 0.67)
    cr.line_to(x + w, horizon_y + 1.0)
    cr.close_path()
    near_mtn = cairo.LinearGradient(x, y + h * 0.58, x, horizon_y + 1.0)
    near_mtn.add_color_stop_rgba(0.0, 0.05, 0.15, 0.29, 0.92)
    near_mtn.add_color_stop_rgba(1.0, 0.02, 0.08, 0.17, 0.98)
    cr.set_source(near_mtn)
    cr.fill()

    # 6. Mirrored crystal lake reflection below horizon
    lake = cairo.LinearGradient(x, horizon_y, x, y + h)
    lake.add_color_stop_rgb(0.0, 0.06, 0.28, 0.46)
    lake.add_color_stop_rgb(0.45, 0.04, 0.20, 0.36)
    lake.add_color_stop_rgb(1.0, 0.02, 0.09, 0.18)
    cr.set_source(lake)
    cr.rectangle(x, horizon_y, w, y + h - horizon_y)
    cr.fill()

    # Glowing water reflection sheen & delicate horizontal ripples
    refl = cairo.RadialGradient(
        x + w * 0.60,
        horizon_y + h * 0.03,
        w * 0.02,
        x + w * 0.60,
        horizon_y + h * 0.12,
        w * 0.44,
    )
    refl.add_color_stop_rgba(0.0, 0.68, 0.96, 1.0, 0.52)
    refl.add_color_stop_rgba(0.55, 0.24, 0.78, 0.92, 0.22)
    refl.add_color_stop_rgba(1.0, 0.05, 0.24, 0.42, 0.0)
    cr.set_source(refl)
    cr.rectangle(x, horizon_y, w, y + h - horizon_y)
    cr.fill()

    cr.set_line_width(max(0.7, h * 0.008))
    for idx, (rx, ry_off, rw_frac, alpha) in enumerate(
        (
            (0.36, 0.05, 0.42, 0.34),
            (0.44, 0.11, 0.32, 0.26),
            (0.30, 0.17, 0.48, 0.18),
            (0.50, 0.22, 0.24, 0.14),
        )
    ):
        cr.set_source_rgba(0.82, 0.98, 1.0, alpha)
        ly = horizon_y + h * ry_off
        cr.move_to(x + w * rx, ly)
        cr.line_to(x + w * (rx + rw_frac), ly)
        cr.stroke()

    # 7. Subtle crystal light motes in the sky
    for sx, sy, sr, sa in (
        (0.22, 0.20, 1.5, 0.78),
        (0.76, 0.18, 1.8, 0.85),
        (0.84, 0.34, 1.2, 0.62),
        (0.42, 0.14, 1.1, 0.55),
        (0.64, 0.27, 1.3, 0.68),
    ):
        r_px = sr * max(0.5, min(w, h) / 110.0)
        mote = cairo.RadialGradient(
            x + w * sx, y + h * sy, 0.0, x + w * sx, y + h * sy, r_px * 2.4
        )
        mote.add_color_stop_rgba(0.0, 1.0, 1.0, 1.0, sa)
        mote.add_color_stop_rgba(1.0, 0.65, 0.95, 1.0, 0.0)
        cr.set_source(mote)
        cr.arc(x + w * sx, y + h * sy, r_px * 2.4, 0.0, 2.0 * math.pi)
        cr.fill()

    cr.restore()


def draw_slideshow_artwork(
    cr: cairo.Context,
    w: float,
    h: float,
    *,
    curr_surface: cairo.ImageSurface | None = None,
    prev_surface: cairo.ImageSurface | None = None,
    fade_alpha: float = 1.0,
    is_paused: bool = False,
) -> None:
    """
    Draw the iconic 176x146 Windows 7 Aero Glass Slide Show photo frame
    with sculpted bevel highlights, drop shadow, and smooth cross-fade well.
    """
    base_w, base_h = 176.0, 146.0
    scale = min(w / base_w, h / base_h)
    cr.save()
    cr.translate((w - base_w * scale) / 2.0, (h - base_h * scale) / 2.0)
    cr.scale(scale, scale)

    fx, fy, fw, fh = 8.0, 6.0, 160.0, 132.0
    r_outer = 9.0

    # 1. Soft multi-layer Windows 7 drop shadow
    _draw_rrect_drop_shadow(cr, fx, fy, fw, fh, r_outer, dy=4.2, layers=6, max_alpha=0.29)

    # 2. Outer translucent Aero Glass bezel body
    _rounded_rect(cr, fx, fy, fw, fh, r_outer)
    body = cairo.LinearGradient(fx, fy, fx, fy + fh)
    body.add_color_stop_rgba(0.00, 0.76, 0.89, 0.98, 0.62)
    body.add_color_stop_rgba(0.18, 0.34, 0.52, 0.72, 0.70)
    body.add_color_stop_rgba(0.52, 0.14, 0.25, 0.40, 0.78)
    body.add_color_stop_rgba(0.86, 0.08, 0.15, 0.26, 0.84)
    body.add_color_stop_rgba(1.00, 0.18, 0.32, 0.48, 0.80)
    cr.set_source(body)
    cr.fill()

    # 3. Signature Aero Glass upper specular gloss & diagonal sheen clipped to bezel
    cr.save()
    _rounded_rect(cr, fx + 0.8, fy + 0.8, fw - 1.6, fh - 1.6, r_outer - 0.8)
    cr.clip()

    gloss = cairo.LinearGradient(fx, fy, fx, fy + fh * 0.48)
    gloss.add_color_stop_rgba(0.0, 1.0, 1.0, 1.0, 0.44)
    gloss.add_color_stop_rgba(0.45, 0.86, 0.95, 1.0, 0.16)
    gloss.add_color_stop_rgba(1.0, 0.72, 0.90, 1.0, 0.0)
    cr.set_source(gloss)
    cr.rectangle(fx, fy, fw, fh * 0.48)
    cr.fill()

    # Wide diagonal Aero reflection stripe
    diag = cairo.LinearGradient(fx + 18.0, fy, fx + 92.0, fy + fh)
    diag.add_color_stop_rgba(0.0, 1.0, 1.0, 1.0, 0.0)
    diag.add_color_stop_rgba(0.32, 0.90, 0.97, 1.0, 0.22)
    diag.add_color_stop_rgba(0.54, 1.0, 1.0, 1.0, 0.08)
    diag.add_color_stop_rgba(1.0, 1.0, 1.0, 1.0, 0.0)
    cr.new_path()
    cr.move_to(fx + 22.0, fy)
    cr.line_to(fx + 74.0, fy)
    cr.line_to(fx + 36.0, fy + fh)
    cr.line_to(fx - 10.0, fy + fh)
    cr.close_path()
    cr.set_source(diag)
    cr.fill()
    cr.restore()

    # 4. Crisp dark outer border + luminous white inner bevel rim
    _rounded_rect(cr, fx + 0.5, fy + 0.5, fw - 1.0, fh - 1.0, r_outer)
    cr.set_source_rgba(0.04, 0.09, 0.16, 0.84)
    cr.set_line_width(1.1)
    cr.stroke()

    _rounded_rect(cr, fx + 1.6, fy + 1.6, fw - 3.2, fh - 3.2, r_outer - 1.1)
    bevel = cairo.LinearGradient(fx, fy, fx, fy + fh)
    bevel.add_color_stop_rgba(0.0, 1.0, 1.0, 1.0, 0.78)
    bevel.add_color_stop_rgba(0.5, 0.76, 0.90, 1.0, 0.34)
    bevel.add_color_stop_rgba(1.0, 0.62, 0.84, 1.0, 0.52)
    cr.set_source(bevel)
    cr.set_line_width(1.0)
    cr.stroke()

    # 5. Recessed inner photo mat / viewport (11px glass bezel all around)
    px, py, pw, ph = fx + 11.0, fy + 11.0, fw - 22.0, fh - 22.0
    r_inner = 3.2

    cr.save()
    _rounded_rect(cr, px, py, pw, ph, r_inner)
    cr.clip()

    # Solid dark backing behind alpha PNGs or transitions
    cr.set_source_rgb(0.03, 0.06, 0.11)
    cr.rectangle(px, py, pw, ph)
    cr.fill()

    t = max(0.0, min(1.0, fade_alpha))
    eased = t * t * (3.0 - 2.0 * t)

    if eased < 0.999:
        if prev_surface is not None:
            _paint_surface_cover(cr, prev_surface, px, py, pw, ph, alpha=1.0)
        else:
            draw_aurora_placeholder(cr, px, py, pw, ph)
        if curr_surface is not None:
            _paint_surface_cover(cr, curr_surface, px, py, pw, ph, alpha=eased)
        else:
            cr.push_group()
            draw_aurora_placeholder(cr, px, py, pw, ph)
            cr.pop_group_to_source()
            cr.paint_with_alpha(eased)
    else:
        if curr_surface is not None:
            _paint_surface_cover(cr, curr_surface, px, py, pw, ph, alpha=1.0)
        else:
            draw_aurora_placeholder(cr, px, py, pw, ph)

    # Delicate upper-left glass glare across photo crystal
    glare = cairo.LinearGradient(px, py, px + pw * 0.35, py + ph * 0.42)
    glare.add_color_stop_rgba(0.0, 1.0, 1.0, 1.0, 0.18)
    glare.add_color_stop_rgba(0.55, 0.88, 0.96, 1.0, 0.05)
    glare.add_color_stop_rgba(1.0, 1.0, 1.0, 1.0, 0.0)
    cr.new_path()
    cr.move_to(px, py)
    cr.line_to(px + pw, py)
    cr.line_to(px + pw, py + ph * 0.14)
    cr.curve_to(px + pw * 0.62, py + ph * 0.24, px + pw * 0.28, py + ph * 0.34, px, py + ph * 0.40)
    cr.close_path()
    cr.set_source(glare)
    cr.fill()

    # Subtle top-right frosted pause indicator badge when paused
    if is_paused:
        bx, by, bw, bh = px + pw - 21.0, py + 5.0, 16.0, 16.0
        _rounded_rect(cr, bx, by, bw, bh, 4.0)
        cr.set_source_rgba(0.06, 0.12, 0.20, 0.66)
        cr.fill_preserve()
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.42)
        cr.set_line_width(0.8)
        cr.stroke()
        cr.set_source_rgba(0.96, 0.99, 1.0, 0.92)
        cr.rectangle(bx + 4.8, by + 4.0, 2.2, 8.0)
        cr.rectangle(bx + 9.0, by + 4.0, 2.2, 8.0)
        cr.fill()

    cr.restore()

    # 6. Recessed 3D inner photo-well groove (dark inset top/left + bright lip bottom/right)
    _rounded_rect(cr, px - 0.5, py - 0.5, pw + 1.0, ph + 1.0, r_inner + 0.4)
    cr.set_source_rgba(0.02, 0.05, 0.10, 0.74)
    cr.set_line_width(1.1)
    cr.stroke()

    cr.save()
    cr.new_path()
    cr.move_to(px + r_inner, py + ph + 1.2)
    cr.line_to(px + pw - r_inner, py + ph + 1.2)
    cr.arc_negative(px + pw - r_inner, py + ph - r_inner, r_inner + 1.2, math.pi / 2.0, 0.0)
    cr.line_to(px + pw + 1.2, py + r_inner)
    cr.set_source_rgba(0.84, 0.95, 1.0, 0.40)
    cr.set_line_width(0.95)
    cr.stroke()
    cr.restore()

    cr.restore()


def draw_slideshow_preview_artwork(cr: cairo.Context, w: float, h: float) -> None:
    """Crisp Cairo miniature preview of the Aero7 Slide Show gadget (for Gallery & footer)."""
    draw_slideshow_artwork(cr, w, h, curr_surface=None, prev_surface=None, fade_alpha=1.0, is_paused=False)


class SlideShowOptionsDialog(Aero7DialogWindow):
    """Authentic Windows 7 Aero Glass options dialog for SlideShowGadget."""

    def __init__(
        self,
        parent: Gtk.Window | None,
        i18n: BaseI18n,
        *,
        folder: str,
        interval: int,
        shuffle: bool,
        on_apply: Callable[[str, int, bool], None],
    ) -> None:
        self.i18n = i18n
        self._on_apply = on_apply
        super().__init__(
            parent=parent,
            title=i18n.t("slideshow.opt_title"),
            icon_name="aero7-gadgets",
            width=430,
            height=-1,
            modal=True,
            resizable=False,
            white_client=True,
            extra_css=GADGETS_CSS_PATH,
        )

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        body.add_css_class("aero7-dialog-body")

        # 1. Folder selector row
        lbl_folder = Gtk.Label(label=i18n.t("slideshow.opt_folder"), xalign=0.0)
        lbl_folder.add_css_class("aero7-dialog-message")
        body.append(lbl_folder)

        folder_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.folder_entry = Gtk.Entry()
        self.folder_entry.add_css_class("aero7-dialog-entry")
        self.folder_entry.set_hexpand(True)
        self.folder_entry.set_text(folder or default_pictures_dir())
        self.folder_entry.connect("changed", self._on_folder_text_changed)
        folder_row.append(self.folder_entry)

        self.btn_browse = Gtk.Button(label=i18n.t("slideshow.opt_browse"))
        self.btn_browse.add_css_class("aero7-win7-btn")
        self.btn_browse.connect("clicked", self._on_browse_clicked)
        folder_row.append(self.btn_browse)
        body.append(folder_row)

        self.lbl_count = Gtk.Label(xalign=0.0)
        self.lbl_count.add_css_class("aero7-dialog-sub")
        self.lbl_count.set_ellipsize(Pango.EllipsizeMode.END)
        body.append(self.lbl_count)

        # 2. Interval dropdown (5s / 15s / 30s / 60s)
        interval_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        lbl_interval = Gtk.Label(label=i18n.t("slideshow.opt_interval"), xalign=0.0)
        lbl_interval.add_css_class("aero7-dialog-message")
        lbl_interval.set_hexpand(True)
        interval_row.append(lbl_interval)

        labels = [i18n.t("slideshow.interval_sec", sec=s) for s in SLIDESHOW_INTERVALS]
        self.interval_dropdown = Gtk.DropDown(model=Gtk.StringList.new(labels))
        self.interval_dropdown.add_css_class("aero7-slide-dropdown")
        norm_sec = normalize_slideshow_interval(interval)
        sel_idx = SLIDESHOW_INTERVALS.index(norm_sec) if norm_sec in SLIDESHOW_INTERVALS else 1
        self.interval_dropdown.set_selected(sel_idx)
        interval_row.append(self.interval_dropdown)
        body.append(interval_row)

        # 3. Shuffle checkbox
        self.chk_shuffle = Gtk.CheckButton(label=i18n.t("slideshow.opt_shuffle"))
        self.chk_shuffle.set_active(bool(shuffle))
        body.append(self.chk_shuffle)

        self.client_box.append(body)
        self.add_footer_buttons(
            [
                (i18n.t("btn.ok"), self._on_ok_clicked, True),
                (i18n.t("btn.cancel"), self.close, False),
            ]
        )
        self._update_folder_status()

    def _update_folder_status(self) -> None:
        raw = self.folder_entry.get_text().strip() or default_pictures_dir()
        found = scan_image_folder(raw)
        if found:
            self.lbl_count.set_text(self.i18n.t("slideshow.opt_found", count=len(found)))
        else:
            self.lbl_count.set_text(self.i18n.t("slideshow.opt_empty"))

    def _on_folder_text_changed(self, *_args) -> None:
        self._update_folder_status()

    def _on_browse_clicked(self, *_args) -> None:
        cur = resolve_slideshow_dir(self.folder_entry.get_text().strip())
        init_dir = cur if cur.is_dir() else Path.home()
        select_folder_dialog(
            self,
            title=self.i18n.t("slideshow.opt_browse_title"),
            initial_dir=init_dir,
            on_select=lambda chosen: self.folder_entry.set_text(chosen) if chosen else None,
            i18n=self.i18n,
        )

    def _on_ok_clicked(self) -> None:
        folder = self.folder_entry.get_text().strip() or default_pictures_dir()
        idx = int(self.interval_dropdown.get_selected())
        if 0 <= idx < len(SLIDESHOW_INTERVALS):
            interval = SLIDESHOW_INTERVALS[idx]
        else:
            interval = DEFAULT_SLIDESHOW_INTERVAL
        shuffle = bool(self.chk_shuffle.get_active())
        self._on_apply(folder, interval, shuffle)
        self.close()


class SlideShowGadget(Gtk.Box):
    """Interactive 176x146 Windows 7 Aero Glass Picture Slide Show gadget."""

    GADGET_ID = "slideshow"
    _FADE_DURATION_SEC = 0.42

    def __init__(
        self,
        i18n: BaseI18n,
        *,
        folder: str | None = None,
        interval: int = DEFAULT_SLIDESHOW_INTERVAL,
        shuffle: bool = False,
        width: int = 176,
        height: int = 146,
        interactive: bool = True,
        on_settings_changed: Callable[[str, int, bool], None] | None = None,
        on_open_gallery: Callable[[], None] | None = None,
        on_close: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.i18n = i18n
        self.folder: str = (folder or "").strip() or default_pictures_dir()
        self.interval_sec: int = normalize_slideshow_interval(interval)
        self.shuffle: bool = bool(shuffle)
        self._interactive = interactive
        self._on_settings_changed = on_settings_changed
        self._on_open_gallery = on_open_gallery
        self._on_close = on_close

        self._deck = SlideShowDeck(shuffle=self.shuffle)
        self._paused: bool = False
        self._current_path: Path | None = None
        self._curr_surface: cairo.ImageSurface | None = None
        self._prev_surface: cairo.ImageSurface | None = None
        self._fade_alpha: float = 1.0
        self._fade_start_ts: float = 0.0

        self._slide_timer_id: int = 0
        self._fade_timer_id: int = 0
        self._ctrl_leave_timer_id: int = 0
        self._options_dialog: SlideShowOptionsDialog | None = None
        self._destroyed: bool = False
        self._load_gen: int = 0
        self._base_size: tuple[int, int] = (width, height)
        self._large_size: bool = False

        self.overlay = Gtk.Overlay()
        self.overlay.set_halign(Gtk.Align.CENTER)
        self.overlay.set_valign(Gtk.Align.CENTER)

        self.area = Gtk.DrawingArea()
        self.area.set_content_width(width)
        self.area.set_content_height(height)
        self.area.set_halign(Gtk.Align.CENTER)
        self.area.set_valign(Gtk.Align.CENTER)
        self.area.set_draw_func(self._on_draw)
        self.overlay.set_child(self.area)

        # Bottom translucent hover control bar (Prev / Pause-Play / Next / Open)
        self.ctrl_bar: Gtk.Box | None = None
        self.btn_prev: Gtk.Button | None = None
        self.btn_pause: Gtk.Button | None = None
        self.btn_next: Gtk.Button | None = None
        self.btn_open: Gtk.Button | None = None
        self._pause_img: Gtk.Image | None = None

        if interactive:
            ctrl = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=3)
            ctrl.add_css_class("aero7-slide-ctrlbar")
            ctrl.set_halign(Gtk.Align.CENTER)
            ctrl.set_valign(Gtk.Align.END)
            bottom_margin = max(12, int(round(height * 0.145)))
            ctrl.set_margin_bottom(bottom_margin)
            ctrl.set_can_target(False)

            self.btn_prev = self._make_ctrl_btn("go-previous-symbolic", self.prev_slide)
            self._pause_img = Gtk.Image.new_from_icon_name("media-playback-pause-symbolic")
            self._pause_img.set_pixel_size(12)
            self.btn_pause = Gtk.Button()
            self.btn_pause.add_css_class("aero7-slide-btn")
            self.btn_pause.set_child(self._pause_img)
            self.btn_pause.connect("clicked", lambda _b: self.toggle_pause())

            self.btn_next = self._make_ctrl_btn("go-next-symbolic", self.next_slide)
            self.btn_open = self._make_ctrl_btn("view-fullscreen-symbolic", self.open_current_image)

            for b in (self.btn_prev, self.btn_pause, self.btn_next, self.btn_open):
                ctrl.append(b)
            self.ctrl_bar = ctrl
            self.overlay.add_overlay(ctrl)

            motion = Gtk.EventControllerMotion()
            motion.connect("enter", self._on_hover_enter)
            motion.connect("leave", self._on_hover_leave)
            self.add_controller(motion)

            _attach_context_popover(self.area, self._build_context_menu)

        self.append(self.overlay)

        self.reload_folder(animate=False)
        self.refresh_i18n()

        self.connect("map", self._on_map)
        self.connect("unmap", self._on_unmap)
        self.connect("destroy", self._on_destroy)

    @staticmethod
    def _make_ctrl_btn(icon_name: str, callback: Callable[[], Any]) -> Gtk.Button:
        btn = Gtk.Button()
        btn.add_css_class("aero7-slide-btn")
        img = Gtk.Image.new_from_icon_name(icon_name)
        img.set_pixel_size(12)
        btn.set_child(img)
        btn.connect("clicked", lambda _b: callback())
        return btn

    # --- Hover control bar visibility ---

    def _on_hover_enter(self, *_args) -> None:
        if self._ctrl_leave_timer_id:
            GLib.source_remove(self._ctrl_leave_timer_id)
            self._ctrl_leave_timer_id = 0
        if self.ctrl_bar is not None:
            self.ctrl_bar.add_css_class("revealed")
            self.ctrl_bar.set_can_target(True)

    def _on_hover_leave(self, *_args) -> None:
        if self._ctrl_leave_timer_id:
            GLib.source_remove(self._ctrl_leave_timer_id)
        self._ctrl_leave_timer_id = GLib.timeout_add(120, self._hide_ctrl_bar)

    def _hide_ctrl_bar(self) -> bool:
        self._ctrl_leave_timer_id = 0
        if self.ctrl_bar is not None:
            self.ctrl_bar.remove_css_class("revealed")
            self.ctrl_bar.set_can_target(False)
        return False

    # --- Lifecycle & timers ---

    def _on_map(self, *_args) -> None:
        self._restart_slide_timer()

    def _on_unmap(self, *_args) -> None:
        self._stop_timers()

    def _on_destroy(self, *_args) -> None:
        self._destroyed = True
        self._load_gen += 1
        self._stop_timers()
        if self._options_dialog is not None:
            try:
                self._options_dialog.close()
            except Exception:
                pass
            self._options_dialog = None

    def _stop_timers(self) -> None:
        if self._slide_timer_id:
            GLib.source_remove(self._slide_timer_id)
            self._slide_timer_id = 0
        if self._fade_timer_id:
            GLib.source_remove(self._fade_timer_id)
            self._fade_timer_id = 0
        if self._ctrl_leave_timer_id:
            GLib.source_remove(self._ctrl_leave_timer_id)
            self._ctrl_leave_timer_id = 0

    def _restart_slide_timer(self) -> None:
        if self._slide_timer_id:
            GLib.source_remove(self._slide_timer_id)
            self._slide_timer_id = 0
        if self._paused or self._deck.count() <= 1:
            return
        if self.get_mapped():
            self._slide_timer_id = GLib.timeout_add(
                self.interval_sec * 1000,
                self._on_auto_advance,
            )

    def _on_auto_advance(self) -> bool:
        if self._paused or self._deck.count() <= 1:
            self._slide_timer_id = 0
            return False
        self._step_slide(forward=True, animate=True)
        return True

    # --- Async folder scanning & photo loading + smooth cross-fade transitions ---

    def reload_folder(self, *, animate: bool = False) -> None:
        self._load_gen += 1
        gen = self._load_gen
        folder = self.folder

        def _scan_worker() -> None:
            try:
                images = scan_image_folder(folder)
            except Exception:
                images = []
            GLib.idle_add(self._on_folder_scanned, gen, images, animate)

        threading.Thread(
            target=_scan_worker,
            name="aero7-gadget-slide-scan",
            daemon=True,
        ).start()

    def _on_folder_scanned(self, gen: int, images: list[Path], animate: bool) -> bool:
        if self._destroyed or gen != self._load_gen:
            return False
        self._deck.set_shuffle(self.shuffle)
        self._deck.set_images(images, preserve_current=self._current_path)
        self._display_current(animate=animate, step_forward_on_fail=True)
        self._restart_slide_timer()
        return False

    def _display_current(self, *, animate: bool = True, step_forward_on_fail: bool = True) -> None:
        total = self._deck.count()
        if total == 0:
            self._transition_to(None, None, animate=animate)
            self._sync_controls_and_tooltip()
            return

        order = self._deck._order
        images = self._deck.images
        cursor = self._deck._cursor
        n = len(order)
        if n == 0 or cursor < 0 or cursor >= n:
            self._transition_to(None, None, animate=animate)
            self._sync_controls_and_tooltip()
            return

        attempts = min(n, 8)
        direction = 1 if step_forward_on_fail else -1
        candidates: list[tuple[int, Path]] = [
            (step, images[order[(cursor + step * direction) % n]])
            for step in range(attempts)
        ]

        self._load_gen += 1
        gen = self._load_gen

        def _decode_worker() -> None:
            loaded_step = 0
            loaded_path: Path | None = None
            loaded_surf: cairo.ImageSurface | None = None
            needs_main_decode = False
            for step, cand in candidates:
                if self._destroyed or gen != self._load_gen:
                    return
                if cand.suffix.lower() in (".svg", ".svgz"):
                    loaded_step = step
                    loaded_path = cand
                    needs_main_decode = True
                    break
                surf = _load_photo_surface(cand)
                if surf is not None:
                    loaded_step = step
                    loaded_path = cand
                    loaded_surf = surf
                    break
            GLib.idle_add(
                self._on_photo_loaded,
                gen,
                loaded_step,
                loaded_path,
                loaded_surf,
                needs_main_decode,
                step_forward_on_fail,
                animate,
            )

        threading.Thread(
            target=_decode_worker,
            name="aero7-gadget-slide-decode",
            daemon=True,
        ).start()

    def _on_photo_loaded(
        self,
        gen: int,
        step: int,
        loaded_path: Path | None,
        loaded_surf: cairo.ImageSurface | None,
        needs_main_decode: bool,
        step_forward_on_fail: bool,
        animate: bool,
    ) -> bool:
        if self._destroyed or gen != self._load_gen:
            return False
        if needs_main_decode and loaded_path is not None:
            loaded_surf = _load_photo_surface(loaded_path)
            if loaded_surf is None:
                loaded_path = None
        for _ in range(step):
            if step_forward_on_fail:
                self._deck.next_image()
            else:
                self._deck.prev_image()
        self._transition_to(loaded_path, loaded_surf, animate=animate)
        self._sync_controls_and_tooltip()
        return False

    def _transition_to(
        self,
        new_path: Path | None,
        new_surface: cairo.ImageSurface | None,
        *,
        animate: bool = True,
    ) -> None:
        if animate and (new_surface is not self._curr_surface):
            self._prev_surface = self._curr_surface
            self._curr_surface = new_surface
            self._current_path = new_path
            self._fade_alpha = 0.0
            self._fade_start_ts = time.monotonic()
            if self._fade_timer_id:
                GLib.source_remove(self._fade_timer_id)
            self._fade_timer_id = GLib.timeout_add(33, self._on_fade_tick)
        else:
            if self._fade_timer_id:
                GLib.source_remove(self._fade_timer_id)
                self._fade_timer_id = 0
            self._prev_surface = None
            self._curr_surface = new_surface
            self._current_path = new_path
            self._fade_alpha = 1.0
        self.area.queue_draw()

    def _on_fade_tick(self) -> bool:
        elapsed = time.monotonic() - self._fade_start_ts
        frac = elapsed / self._FADE_DURATION_SEC
        if frac >= 1.0:
            self._fade_alpha = 1.0
            self._prev_surface = None
            self._fade_timer_id = 0
            self.area.queue_draw()
            return False
        self._fade_alpha = max(0.0, frac)
        self.area.queue_draw()
        return True

    def _step_slide(self, *, forward: bool, animate: bool = True) -> None:
        if self._deck.count() == 0:
            self.reload_folder(animate=False)
            return
        if forward:
            self._deck.next_image()
        else:
            self._deck.prev_image()
        self._display_current(animate=animate, step_forward_on_fail=forward)

    # --- Public interactive actions ---

    def next_slide(self) -> None:
        self._step_slide(forward=True, animate=True)
        self._restart_slide_timer()

    def prev_slide(self) -> None:
        self._step_slide(forward=False, animate=True)
        self._restart_slide_timer()

    def toggle_large_size(self) -> bool:
        self._large_size = not self._large_size
        bw, bh = self._base_size
        w, h = (int(round(bw * 1.50)), int(round(bh * 1.50))) if self._large_size else (bw, bh)
        self.area.set_content_width(w)
        self.area.set_content_height(h)
        self.area.queue_draw()
        return self._large_size

    def toggle_pause(self) -> None:
        self._paused = not self._paused
        self._restart_slide_timer()
        self._sync_controls_and_tooltip()
        self.area.queue_draw()

    def open_current_image(self) -> None:
        path = self._current_path
        if path is None or not path.is_file():
            return
        pv_candidates = [
            Path.home() / ".local" / "bin" / "aero7-photoviewer",
            _GADGETS_HERE.parent / "photoviewer" / "aero7_photoviewer.py",
        ]
        which_pv = shutil.which("aero7-photoviewer")
        if which_pv:
            pv_candidates.insert(1, Path(which_pv))

        for cand in pv_candidates:
            try:
                if cand.is_file():
                    cmd = [sys.executable, str(cand), str(path)] if cand.suffix == ".py" else [str(cand), str(path)]
                    subprocess.Popen(cmd, start_new_session=True)
                    return
            except Exception:
                continue
        try:
            Gio.AppInfo.launch_default_for_uri(path.resolve().as_uri(), None)
        except Exception:
            pass

    def apply_settings(
        self,
        folder: str,
        interval: int,
        shuffle: bool,
        *,
        notify: bool = True,
    ) -> None:
        new_folder = (folder or "").strip() or default_pictures_dir()
        new_interval = normalize_slideshow_interval(interval)
        new_shuffle = bool(shuffle)
        if (
            not notify
            and new_folder == self.folder
            and new_interval == self.interval_sec
            and new_shuffle == self.shuffle
        ):
            return
        folder_changed = new_folder != self.folder
        self.folder = new_folder
        self.interval_sec = new_interval
        self.shuffle = new_shuffle

        if folder_changed:
            self.reload_folder(animate=True)
        else:
            self._deck.set_shuffle(self.shuffle)
            self._restart_slide_timer()
            self._sync_controls_and_tooltip()

        if notify and self._on_settings_changed is not None:
            self._on_settings_changed(self.folder, self.interval_sec, self.shuffle)

    def open_options_dialog(self) -> None:
        if self._options_dialog is not None:
            self._options_dialog.present()
            return
        root = self.get_root()
        parent = root if isinstance(root, Gtk.Window) else None
        dlg = SlideShowOptionsDialog(
            parent,
            self.i18n,
            folder=self.folder,
            interval=self.interval_sec,
            shuffle=self.shuffle,
            on_apply=lambda f, iv, sh: self.apply_settings(f, iv, sh, notify=True),
        )

        def _on_closed(*_args) -> bool:
            self._options_dialog = None
            return False

        dlg.connect("close-request", _on_closed)
        self._options_dialog = dlg
        dlg.present()

    def _on_draw(self, _area: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        draw_slideshow_artwork(
            cr,
            float(w),
            float(h),
            curr_surface=self._curr_surface,
            prev_surface=self._prev_surface,
            fade_alpha=self._fade_alpha,
            is_paused=self._paused,
        )

    def _sync_controls_and_tooltip(self) -> None:
        has_img = self._current_path is not None
        has_multi = self._deck.count() > 1
        if self.btn_prev is not None:
            self.btn_prev.set_sensitive(has_multi)
            self.btn_prev.set_tooltip_text(self.i18n.t("tip.slide_prev"))
        if self.btn_next is not None:
            self.btn_next.set_sensitive(has_multi)
            self.btn_next.set_tooltip_text(self.i18n.t("tip.slide_next"))
        if self.btn_pause is not None and self._pause_img is not None:
            self.btn_pause.set_sensitive(has_multi)
            self._pause_img.set_from_icon_name(
                "media-playback-start-symbolic" if self._paused else "media-playback-pause-symbolic"
            )
            self.btn_pause.set_tooltip_text(
                self.i18n.t("tip.slide_play" if self._paused else "tip.slide_pause")
            )
        if self.btn_open is not None:
            self.btn_open.set_sensitive(has_img)
            self.btn_open.set_tooltip_text(self.i18n.t("tip.slide_open"))

        if self._current_path is not None:
            pos = self._deck.current_position()
            total = self._deck.count()
            self.area.set_tooltip_text(f"{self._current_path.name} ({pos} / {total})")
        else:
            self.area.set_tooltip_text(self.i18n.t("slideshow.empty_tip", folder=self.folder))

    def refresh_i18n(self) -> None:
        self._sync_controls_and_tooltip()
        if self._options_dialog is not None:
            self._options_dialog.set_dialog_title(self.i18n.t("slideshow.opt_title"))
        self.area.queue_draw()

    def _build_context_menu(self, pop: Win32MenuPopover) -> None:
        if self._deck.count() > 1:
            _add_pop_item(pop, self.i18n.t("menu.slide_prev"), self.prev_slide, icon_name="go-previous-symbolic")
            _add_pop_item(
                pop,
                self.i18n.t("menu.slide_resume" if self._paused else "menu.slide_pause"),
                self.toggle_pause,
                icon_name="media-playback-start-symbolic" if self._paused else "media-playback-pause-symbolic",
            )
            _add_pop_item(pop, self.i18n.t("menu.slide_next"), self.next_slide, icon_name="go-next-symbolic")
        if self._current_path is not None:
            _add_pop_item(pop, self.i18n.t("menu.slide_open"), self.open_current_image, icon_name="image-x-generic")
        if self._deck.count() > 0 or self._current_path is not None:
            pop.add_separator()
        _add_pop_item(pop, self.i18n.t("menu.slide_options"), self.open_options_dialog, icon_name="emblem-system-symbolic")
        _add_pop_item(
            pop,
            self.i18n.t("menu.slide_reload"),
            lambda: self.reload_folder(animate=True),
            icon_name="view-refresh-symbolic",
        )
        pop.add_separator()
        _append_floating_window_menu_items(self, pop, self.i18n)
        if self._on_open_gallery:
            _add_pop_item(pop, self.i18n.t("menu.gallery"), self._on_open_gallery, icon_name="aero7-gadgets")
        if self._on_close:
            _add_pop_item(pop, self.i18n.t("menu.close"), self._on_close, icon_name="window-close-symbolic")


# ---------------------------------------------------------------------------
# Authentic 125% DPI sidebar.exe Chrome Sprite & Skin Loader + Weather / Feeds
# ---------------------------------------------------------------------------

_GADGET_CHROME_CACHE: dict[str, cairo.ImageSurface | None] = {}


def find_gadget_chrome_asset(filename: str) -> Path | None:
    """Locate optional BYOA `sidebar.exe` hover-toolbar PNG sprite (`assets/gadget-*.png`)."""
    here = Path(__file__).resolve()
    candidates = [
        here.parent / "assets" / filename,
        Path.home() / ".local" / "share" / "aero7-apps" / "gadgets" / "assets" / filename,
    ]
    for up in (2, 3):
        if len(here.parents) > up:
            candidates.append(here.parents[up] / "local-assets" / "ui" / "gadgets" / filename)
    for cand in candidates:
        try:
            if cand.is_file():
                return cand
        except OSError:
            continue
    return None


def _load_gadget_chrome_surface(filename: str) -> cairo.ImageSurface | None:
    if filename in _GADGET_CHROME_CACHE:
        return _GADGET_CHROME_CACHE[filename]
    p = find_gadget_chrome_asset(filename)
    surf: cairo.ImageSurface | None = None
    if p is not None:
        try:
            surf = cairo.ImageSurface.create_from_png(str(p))
        except Exception:
            surf = None
    _GADGET_CHROME_CACHE[filename] = surf
    return surf


def discover_gadget_skins() -> list[Path]:
    """Discover optional local `.Gadget` skin packs under `assets/skins/` (empty when absent)."""
    here = Path(__file__).resolve()
    dirs = [
        here.parent / "assets" / "skins",
        Path.home() / ".local" / "share" / "aero7-apps" / "gadgets" / "assets" / "skins",
    ]
    found: list[Path] = []
    seen: set[Path] = set()
    for d in dirs:
        if not d.is_dir():
            continue
        try:
            for item in sorted(d.glob("*.Gadget")):
                res = item.resolve()
                if res not in seen:
                    seen.add(res)
                    found.append(res)
        except OSError:
            continue
    return found


def _attach_sidebar_chrome_button(btn: Gtk.Button, prefix: str, size: int = 18) -> bool:
    """Mount authentic 3-state `sidebar.exe` PNG chrome (`{prefix}-normal/hover/pressed.png`)."""
    normal = _load_gadget_chrome_surface(f"{prefix}-normal.png")
    if normal is None:
        return False
    hover = _load_gadget_chrome_surface(f"{prefix}-hover.png") or normal
    pressed = _load_gadget_chrome_surface(f"{prefix}-pressed.png") or hover

    btn.add_css_class("aero7-pill-sprite")
    area = Gtk.DrawingArea()
    area.set_content_width(size)
    area.set_content_height(size)
    area.set_halign(Gtk.Align.CENTER)
    area.set_valign(Gtk.Align.CENTER)

    def _draw(_area: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        flags = btn.get_state_flags()
        if flags & Gtk.StateFlags.ACTIVE:
            surf = pressed
        elif flags & Gtk.StateFlags.PRELIGHT:
            surf = hover
        else:
            surf = normal
        sw, sh = float(surf.get_width()), float(surf.get_height())
        if sw <= 0 or sh <= 0 or w <= 0 or h <= 0:
            return
        sc = min(float(w) / sw, float(h) / sh)
        dw, dh = sw * sc, sh * sc
        cr.save()
        cr.translate((float(w) - dw) * 0.5, (float(h) - dh) * 0.5)
        cr.scale(sc, sc)
        cr.set_source_surface(surf, 0.0, 0.0)
        if hasattr(cairo, "FILTER_BEST"):
            cr.get_source().set_filter(cairo.FILTER_BEST)
        cr.paint()
        cr.restore()

    area.set_draw_func(_draw)
    btn.set_child(area)
    btn.connect("state-flags-changed", lambda *_a: area.queue_draw())
    return True


def _draw_weather_glyph(cr: cairo.Context, cx: float, cy: float, r: float, condition: str) -> None:
    """Crisp clean-room Win7 sun/cloud/rain vector glyph."""
    if condition in ("sunny", "partly_cloudy"):
        cr.save()
        grad = cairo.RadialGradient(cx - r * 0.15, cy - r * 0.15, r * 0.1, cx, cy, r * 0.8)
        grad.add_color_stop_rgba(0.0, 1.0, 0.96, 0.55, 1.0)
        grad.add_color_stop_rgba(0.7, 1.0, 0.78, 0.14, 1.0)
        grad.add_color_stop_rgba(1.0, 0.96, 0.56, 0.04, 0.95)
        cr.set_source(grad)
        cr.arc(cx - (r * 0.2 if condition == "partly_cloudy" else 0.0), cy - r * 0.08, r * 0.52, 0, math.tau)
        cr.fill()
        cr.restore()
    if condition in ("partly_cloudy", "cloudy", "rain"):
        cr.save()
        oy = cy + r * 0.14
        cr.set_source_rgba(0.95, 0.98, 1.0, 0.96)
        cr.arc(cx - r * 0.28, oy + r * 0.08, r * 0.30, 0, math.tau)
        cr.arc(cx + r * 0.04, oy - r * 0.06, r * 0.36, 0, math.tau)
        cr.arc(cx + r * 0.34, oy + r * 0.10, r * 0.26, 0, math.tau)
        cr.rectangle(cx - r * 0.30, oy + r * 0.08, r * 0.66, r * 0.30)
        cr.fill()
        if condition == "rain":
            cr.set_source_rgba(0.45, 0.80, 1.0, 0.92)
            cr.set_line_width(1.6)
            for dx in (-0.28, 0.0, 0.28):
                cr.move_to(cx + r * dx, oy + r * 0.44)
                cr.line_to(cx + r * (dx - 0.10), oy + r * 0.68)
            cr.stroke()
        cr.restore()


def draw_weather_artwork(
    cr: cairo.Context,
    w: int,
    h: int,
    *,
    forecast: dict[str, Any] | None = None,
    unit: str = "C",
    i18n: BaseI18n | None = None,
) -> None:
    """Render authentic Windows 7 sky-glass Weather gadget card."""
    data = forecast or DEFAULT_WEATHER_FORECAST
    wf, hf = float(max(1, w)), float(max(1, h))
    cr.save()
    _rounded_rect(cr, 1.5, 1.5, wf - 3.0, hf - 3.0, 9.0)
    bg = cairo.LinearGradient(0.0, 0.0, 0.0, hf)
    cond = str(data.get("condition", "partly_cloudy"))
    if cond == "rain":
        bg.add_color_stop_rgba(0.0, 0.20, 0.34, 0.50, 0.94)
        bg.add_color_stop_rgba(1.0, 0.10, 0.18, 0.30, 0.96)
    elif cond == "cloudy":
        bg.add_color_stop_rgba(0.0, 0.32, 0.48, 0.64, 0.94)
        bg.add_color_stop_rgba(1.0, 0.16, 0.28, 0.44, 0.96)
    else:
        bg.add_color_stop_rgba(0.0, 0.18, 0.54, 0.88, 0.94)
        bg.add_color_stop_rgba(0.55, 0.11, 0.36, 0.68, 0.95)
        bg.add_color_stop_rgba(1.0, 0.07, 0.22, 0.46, 0.96)
    cr.set_source(bg)
    cr.fill_preserve()
    cr.set_source_rgba(0.84, 0.94, 1.0, 0.62)
    cr.set_line_width(1.2)
    cr.stroke()

    # Gloss highlight band
    _rounded_rect(cr, 3.0, 3.0, wf - 6.0, hf * 0.44, 7.0)
    gl = cairo.LinearGradient(0.0, 3.0, 0.0, hf * 0.47)
    gl.add_color_stop_rgba(0.0, 1.0, 1.0, 1.0, 0.34)
    gl.add_color_stop_rgba(1.0, 1.0, 1.0, 1.0, 0.02)
    cr.set_source(gl)
    cr.fill()

    icon_r = min(wf, hf) * 0.20
    _draw_weather_glyph(cr, wf * 0.74, hf * 0.34, icon_r, cond)

    temp_txt = format_weather_temp(float(data.get("temp_c", 21)), unit=unit)
    city_txt = str(data.get("city", "Redmond, WA"))
    cond_key = f"weather.cond.{cond}"
    cond_txt = i18n.t(cond_key) if i18n is not None else cond.replace("_", " ").title()

    lay = PangoCairo.create_layout(cr)
    lay.set_font_description(Pango.FontDescription.from_string(f"Segoe UI Bold {max(12, int(hf * 0.20))}"))
    lay.set_text(temp_txt, -1)
    cr.set_source_rgba(1.0, 1.0, 1.0, 0.98)
    cr.move_to(wf * 0.08, hf * 0.14)
    PangoCairo.show_layout(cr, lay)

    lay.set_font_description(Pango.FontDescription.from_string(f"Segoe UI Semibold {max(7, int(hf * 0.085))}"))
    lay.set_text(city_txt, -1)
    cr.set_source_rgba(0.92, 0.97, 1.0, 0.94)
    cr.move_to(wf * 0.08, hf * 0.56)
    PangoCairo.show_layout(cr, lay)

    if hf >= 92.0:
        hi = format_weather_temp(float(data.get("high_c", 24)), unit=unit)
        lo = format_weather_temp(float(data.get("low_c", 14)), unit=unit)
        lay.set_font_description(Pango.FontDescription.from_string(f"Segoe UI {max(7, int(hf * 0.075))}"))
        lay.set_text(f"{cond_txt}  {hi} / {lo}", -1)
        cr.set_source_rgba(0.82, 0.92, 1.0, 0.88)
        cr.move_to(wf * 0.08, hf * 0.74)
        PangoCairo.show_layout(cr, lay)
    cr.restore()


class WeatherOptionsDialog(Aero7DialogWindow):
    """Win7-style Weather Gadget Options dialog (Location city & °C/°F unit)."""

    def __init__(
        self,
        parent: Gtk.Window | None,
        i18n: BaseI18n,
        *,
        city: str,
        unit: str,
        on_apply: Callable[[str, str], None],
    ) -> None:
        super().__init__(
            parent,
            title=i18n.t("weather.options_title"),
            icon_name="weather-few-clouds",
            width=330,
            height=196,
            modal=True,
            resizable=False,
            extra_css=GADGETS_CSS_PATH,
        )
        self._on_apply = on_apply
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        body.set_margin_start(14)
        body.set_margin_end(14)
        body.set_margin_top(12)
        body.set_margin_bottom(10)

        city_lbl = Gtk.Label(label=i18n.t("weather.city_lbl"), xalign=0.0)
        city_lbl.add_css_class("aero7-dialog-message")
        body.append(city_lbl)

        self.city_entry = Gtk.Entry()
        self.city_entry.add_css_class("aero7-dialog-entry")
        self.city_entry.set_text(city or DEFAULT_WEATHER_PRESETS[0]["city"])
        body.append(self.city_entry)

        unit_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        unit_lbl = Gtk.Label(label=i18n.t("weather.unit_lbl"), xalign=0.0)
        unit_row.append(unit_lbl)

        self.rad_c = Gtk.CheckButton(label=i18n.t("weather.unit_c"))
        self.rad_f = Gtk.CheckButton(label=i18n.t("weather.unit_f"))
        self.rad_f.set_group(self.rad_c)
        if str(unit).upper() == "F":
            self.rad_f.set_active(True)
        else:
            self.rad_c.set_active(True)
        unit_row.append(self.rad_c)
        unit_row.append(self.rad_f)
        body.append(unit_row)
        self.client_box.append(body)

        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        footer.add_css_class("aero7-dialog-footer")
        footer.set_halign(Gtk.Align.END)

        btn_ok = Gtk.Button(label=i18n.t("dlg.ok"))
        btn_ok.add_css_class("aero7-win7-btn")
        btn_ok.add_css_class("primary")
        btn_ok.connect("clicked", self._handle_ok)
        footer.append(btn_ok)

        btn_cancel = Gtk.Button(label=i18n.t("dlg.cancel"))
        btn_cancel.add_css_class("aero7-win7-btn")
        btn_cancel.connect("clicked", lambda _b: self.close())
        footer.append(btn_cancel)
        self.client_box.append(footer)
        self.present()

    def _handle_ok(self, *_args: Any) -> None:
        city = self.city_entry.get_text().strip() or DEFAULT_WEATHER_PRESETS[0]["city"]
        unit = "F" if self.rad_f.get_active() else "C"
        self.close()
        self._on_apply(city, unit)


GADGETS_CACHE_DIR: Path = Path.home() / ".cache" / "aero7-gadgets"
WEATHER_CACHE_TTL_SEC: int = 30 * 60   # 30 minutes
CURRENCY_CACHE_TTL_SEC: int = 6 * 3600  # 6 hours
LIVE_FETCH_TIMEOUT_SEC: float = 4.0
_CACHE_SLUG_RE = re.compile(r"[^a-z0-9]+")


def read_ttl_cache(
    cache_path: Path,
    ttl_sec: float,
    *,
    now: float | None = None,
) -> dict[str, Any] | None:
    """Read a JSON TTL cache entry if present and younger than `ttl_sec` seconds."""
    raw = load_json_safe(cache_path, None)
    if not isinstance(raw, dict):
        return None
    fetched_at = raw.get("fetched_at")
    payload = raw.get("payload")
    if not isinstance(fetched_at, (int, float)) or not isinstance(payload, dict):
        return None
    cur = time.time() if now is None else float(now)
    age = cur - float(fetched_at)
    if age < 0.0 or age > float(ttl_sec):
        return None
    return payload


def write_ttl_cache(
    cache_path: Path,
    payload: dict[str, Any],
    *,
    now: float | None = None,
) -> bool:
    """Atomically persist a timestamped JSON cache entry under `~/.cache/aero7-gadgets/`."""
    cur = time.time() if now is None else float(now)
    return save_json_atomic(cache_path, {"fetched_at": cur, "payload": payload})


def _http_get_json(
    url: str,
    *,
    timeout: float = LIVE_FETCH_TIMEOUT_SEC,
    opener: Callable[..., Any] | None = None,
) -> dict[str, Any] | None:
    """Perform a strict-timeout stdlib HTTP GET expecting a JSON object."""
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Aero7Gadgets/1.0 (Linux; GTK4)",
            "Accept": "application/json",
        },
    )
    fn = opener if opener is not None else urllib.request.urlopen
    try:
        with fn(req, timeout=timeout) as resp:
            status = getattr(resp, "status", 200)
            if isinstance(status, int) and status >= 400:
                return None
            raw = resp.read(262144)
        data = json.loads(raw.decode("utf-8", errors="replace"))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def wmo_weather_code_to_condition(code: int) -> str:
    """Map WMO Open-Meteo weather code to Aero7 glyph condition key."""
    c = int(code)
    if c in (0, 1):
        return "sunny"
    if c == 2:
        return "partly_cloudy"
    if c in (3, 45, 48):
        return "cloudy"
    if c >= 51:
        return "rain"
    return "partly_cloudy"


def parse_open_meteo_geocode(raw: str | bytes | dict[str, Any]) -> tuple[str, float, float] | None:
    """Parse Open-Meteo geocoding JSON into `(display_city, latitude, longitude)`."""
    if isinstance(raw, (str, bytes)):
        try:
            data = json.loads(raw.decode("utf-8", errors="replace") if isinstance(raw, bytes) else raw)
        except Exception:
            return None
    else:
        data = raw
    if not isinstance(data, dict):
        return None
    results = data.get("results")
    if not isinstance(results, list) or not results:
        return None
    first = results[0]
    if not isinstance(first, dict):
        return None
    name = str(first.get("name") or "").strip()
    lat = first.get("latitude")
    lon = first.get("longitude")
    if not name or not isinstance(lat, (int, float)) or not isinstance(lon, (int, float)):
        return None
    admin1 = str(first.get("admin1") or "").strip()
    cc = str(first.get("country_code") or "").strip()
    if cc == "US" and admin1:
        display = f"{name}, {admin1}"
    elif cc and cc != name:
        display = f"{name}, {cc}"
    else:
        display = name
    return display, float(lat), float(lon)


def parse_open_meteo_forecast(
    raw: str | bytes | dict[str, Any],
    city_name: str,
) -> dict[str, Any] | None:
    """Parse Open-Meteo forecast JSON into Aero7 `WeatherGadget` forecast dict."""
    if isinstance(raw, (str, bytes)):
        try:
            data = json.loads(raw.decode("utf-8", errors="replace") if isinstance(raw, bytes) else raw)
        except Exception:
            return None
    else:
        data = raw
    if not isinstance(data, dict):
        return None

    cur = data.get("current") or data.get("current_weather")
    if not isinstance(cur, dict):
        return None
    temp_val = cur.get("temperature_2m", cur.get("temperature"))
    if not isinstance(temp_val, (int, float)):
        return None
    code_val = cur.get("weather_code", cur.get("weathercode", 2))
    try:
        cur_code = int(code_val)
    except Exception:
        cur_code = 2
    hum_val = cur.get("relative_humidity_2m", 50)
    try:
        humidity = max(0, min(100, int(round(float(hum_val)))))
    except Exception:
        humidity = 50

    daily = data.get("daily") if isinstance(data.get("daily"), dict) else {}
    d_times = daily.get("time") if isinstance(daily.get("time"), list) else []
    d_max = daily.get("temperature_2m_max") if isinstance(daily.get("temperature_2m_max"), list) else []
    d_min = daily.get("temperature_2m_min") if isinstance(daily.get("temperature_2m_min"), list) else []
    d_codes = daily.get("weather_code") or daily.get("weathercode") or []
    if not isinstance(d_codes, list):
        d_codes = []

    days: list[dict[str, Any]] = []
    n_days = min(3, len(d_max), len(d_min))
    for i in range(n_days):
        if not isinstance(d_max[i], (int, float)) or not isinstance(d_min[i], (int, float)):
            continue
        lbl = "Today"
        if i > 0 and i < len(d_times):
            try:
                lbl = datetime.date.fromisoformat(str(d_times[i])).strftime("%a")
            except Exception:
                lbl = f"Day {i + 1}"
        dc = cur_code
        if i < len(d_codes):
            try:
                dc = int(d_codes[i])
            except Exception:
                dc = cur_code
        days.append({
            "label": lbl,
            "high_c": int(round(float(d_max[i]))),
            "low_c": int(round(float(d_min[i]))),
            "condition": wmo_weather_code_to_condition(dc),
        })

    temp_c = int(round(float(temp_val)))
    high_c = days[0]["high_c"] if days else temp_c + 2
    low_c = days[0]["low_c"] if days else temp_c - 3
    return {
        "city": (city_name or DEFAULT_WEATHER_PRESETS[0]["city"]).strip(),
        "temp_c": temp_c,
        "high_c": high_c,
        "low_c": low_c,
        "humidity": humidity,
        "condition": wmo_weather_code_to_condition(cur_code),
        "days": days or list(DEFAULT_WEATHER_PRESETS[0]["days"]),
        "source": "live",
    }


def fetch_live_weather_for_city(
    city: str,
    *,
    cache_dir: Path | None = None,
    ttl_sec: float = WEATHER_CACHE_TTL_SEC,
    timeout: float = LIVE_FETCH_TIMEOUT_SEC,
    opener: Callable[..., Any] | None = None,
    now: float | None = None,
) -> dict[str, Any] | None:
    """
    Fetch live weather via Open-Meteo geocoding+forecast API with 30-min JSON TTL cache
    under `~/.cache/aero7-gadgets/`. Returns `None` cleanly on any offline/timeout error.
    """
    clean_city = (city or "").strip()
    if not clean_city:
        return None
    slug = _CACHE_SLUG_RE.sub("_", clean_city.lower()).strip("_") or "default"
    cdir = cache_dir if cache_dir is not None else GADGETS_CACHE_DIR
    cache_path = cdir / f"weather_{slug[:48]}.json"

    cached = read_ttl_cache(cache_path, ttl_sec, now=now)
    if cached is not None and "temp_c" in cached:
        return dict(cached)

    geo_hit: tuple[str, float, float] | None = None
    queries = [clean_city]
    if "," in clean_city:
        short = clean_city.split(",", 1)[0].strip()
        if short and short not in queries:
            queries.append(short)
    for q in queries:
        geo_url = (
            "https://geocoding-api.open-meteo.com/v1/search?"
            + urllib.parse.urlencode({"name": q, "count": 1, "language": "en", "format": "json"})
        )
        geo_data = _http_get_json(geo_url, timeout=timeout, opener=opener)
        if geo_data is not None:
            geo_hit = parse_open_meteo_geocode(geo_data)
            if geo_hit is not None:
                break
    if geo_hit is None:
        return None

    _disp, lat, lon = geo_hit
    fc_url = (
        "https://api.open-meteo.com/v1/forecast?"
        + urllib.parse.urlencode({
            "latitude": f"{lat:.4f}",
            "longitude": f"{lon:.4f}",
            "current": "temperature_2m,relative_humidity_2m,weather_code",
            "daily": "weather_code,temperature_2m_max,temperature_2m_min",
            "timezone": "auto",
            "forecast_days": 3,
        })
    )
    fc_data = _http_get_json(fc_url, timeout=timeout, opener=opener)
    if fc_data is None:
        return None
    parsed = parse_open_meteo_forecast(fc_data, clean_city)
    if parsed is None:
        return None
    write_ttl_cache(cache_path, parsed, now=now)
    return parsed


def parse_frankfurter_rates(raw: str | bytes | dict[str, Any]) -> dict[str, float] | None:
    """
    Parse Frankfurter / ECB rates JSON (`{"base": "USD", "rates": {...}}`) into
    a USD-normalized cross-rate dictionary covering all `CURRENCY_ORDER` codes.
    """
    if isinstance(raw, (str, bytes)):
        try:
            data = json.loads(raw.decode("utf-8", errors="replace") if isinstance(raw, bytes) else raw)
        except Exception:
            return None
    else:
        data = raw
    if not isinstance(data, dict):
        return None
    base = str(data.get("base") or "USD").strip().upper()
    rates_raw = data.get("rates")
    if not isinstance(rates_raw, dict) or not rates_raw:
        return None

    clean: dict[str, float] = {}
    for code, val in rates_raw.items():
        cs = str(code or "").strip().upper()
        if cs and isinstance(val, (int, float)) and val > 0 and val == val:
            clean[cs] = float(val)
    if not clean:
        return None
    clean[base] = 1.0

    # Rebase to USD=1.0 if API returned EUR or another base
    if base != "USD":
        usd_rate = clean.get("USD")
        if not usd_rate or usd_rate <= 0:
            return None
        clean = {k: (v / usd_rate) for k, v in clean.items()}
    clean["USD"] = 1.0

    # Merge any missing fallback codes (e.g. TWD when omitted by ECB feed)
    merged = dict(DEFAULT_CURRENCY_RATES)
    merged.update(clean)
    merged["USD"] = 1.0
    return merged


def fetch_live_currency_rates(
    *,
    cache_dir: Path | None = None,
    ttl_sec: float = CURRENCY_CACHE_TTL_SEC,
    timeout: float = LIVE_FETCH_TIMEOUT_SEC,
    opener: Callable[..., Any] | None = None,
    now: float | None = None,
) -> dict[str, float] | None:
    """
    Fetch live ECB/Frankfurter currency rates with 6-hour JSON TTL cache under
    `~/.cache/aero7-gadgets/`. Returns `None` cleanly whenever offline or rate-limited.
    """
    cdir = cache_dir if cache_dir is not None else GADGETS_CACHE_DIR
    cache_path = cdir / "currency_rates.json"
    cached = read_ttl_cache(cache_path, ttl_sec, now=now)
    if cached is not None and isinstance(cached.get("rates"), dict):
        out: dict[str, float] = dict(DEFAULT_CURRENCY_RATES)
        for k, v in cached["rates"].items():
            if isinstance(v, (int, float)) and v > 0:
                out[str(k).upper()] = float(v)
        out["USD"] = 1.0
        return out

    data = _http_get_json("https://api.frankfurter.app/latest?from=USD", timeout=timeout, opener=opener)
    if data is None:
        return None
    parsed = parse_frankfurter_rates(data)
    if parsed is None:
        return None
    write_ttl_cache(cache_path, {"rates": parsed}, now=now)
    return parsed


class WeatherGadget(Gtk.Box):
    """Windows 7 Aero Glass Weather Gadget (live async cached Open-Meteo + offline-safe fallback)."""

    GADGET_ID = "weather"

    def __init__(
        self,
        i18n: BaseI18n,
        *,
        width: int = 166,
        height: int = 124,
        unit: str = "C",
        city: str = "",
        preset_index: int = 0,
        interactive: bool = True,
        on_options_changed: Callable[[str, str], None] | None = None,
        on_open_gallery: Callable[[], None] | None = None,
        on_close: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.add_css_class("aero7-weather-gadget")
        self.i18n = i18n
        self.unit: str = "F" if str(unit).upper() == "F" else "C"
        self.preset_index: int = int(preset_index) % len(DEFAULT_WEATHER_PRESETS)
        self.custom_city: str = (city or "").strip()
        if self.custom_city:
            for idx, p in enumerate(DEFAULT_WEATHER_PRESETS):
                if p["city"].lower() == self.custom_city.lower():
                    self.preset_index = idx
                    break
        self._base_size: tuple[int, int] = (width, height)
        self._large_size: bool = False
        self._interactive: bool = interactive
        self._on_options_changed = on_options_changed
        self._on_open_gallery = on_open_gallery
        self._on_close = on_close
        self._active_menu: Win32MenuPopover | None = None
        self._live_forecast: dict[str, Any] | None = None
        self._live_city_key: str = ""
        self._fetch_gen: int = 0
        self._refresh_timer_id: int = 0
        self._destroyed: bool = False

        self.area = Gtk.DrawingArea()
        self.area.set_content_width(width)
        self.area.set_content_height(height)
        self.area.set_draw_func(self._on_draw)
        self.append(self.area)

        if interactive:
            rclick = Gtk.GestureClick(button=3)
            rclick.connect("pressed", self._on_right_click)
            self.add_controller(rclick)
            self.connect("map", self._on_map)
            self.connect("unmap", self._on_unmap)
            self.connect("destroy", self._on_destroy)

    def _on_map(self, *_args: Any) -> None:
        self._trigger_live_fetch()
        if self._refresh_timer_id == 0:
            self._refresh_timer_id = GLib.timeout_add_seconds(WEATHER_CACHE_TTL_SEC, self._on_periodic_refresh)

    def _on_unmap(self, *_args: Any) -> None:
        if self._refresh_timer_id:
            try:
                GLib.source_remove(self._refresh_timer_id)
            except Exception:
                pass
            self._refresh_timer_id = 0

    def _on_destroy(self, *_args: Any) -> None:
        self._destroyed = True
        self._on_unmap()

    def _on_periodic_refresh(self) -> bool:
        if self._destroyed:
            self._refresh_timer_id = 0
            return False
        self._trigger_live_fetch()
        return True

    def _trigger_live_fetch(self, *, force_bypass_cache: bool = False) -> None:
        if not self._interactive or self._destroyed:
            return
        city = self.current_forecast()["city"]
        self._fetch_gen += 1
        gen = self._fetch_gen

        def _worker() -> None:
            fc = fetch_live_weather_for_city(city, ttl_sec=0.0 if force_bypass_cache else WEATHER_CACHE_TTL_SEC)
            if fc is not None and not self._destroyed:
                GLib.idle_add(self._apply_live_forecast, gen, city, fc)

        threading.Thread(target=_worker, name="aero7-weather-fetch", daemon=True).start()

    def _apply_live_forecast(self, gen: int, city: str, forecast: dict[str, Any]) -> bool:
        if self._destroyed or gen != self._fetch_gen:
            return False
        self._live_forecast = dict(forecast)
        self._live_city_key = city.strip().lower()
        self.area.queue_draw()
        return False

    def current_forecast(self) -> dict[str, Any]:
        target_city = self.custom_city or DEFAULT_WEATHER_PRESETS[self.preset_index]["city"]
        if self._live_forecast is not None and self._live_city_key == target_city.strip().lower():
            return dict(self._live_forecast)
        fc = dict(DEFAULT_WEATHER_PRESETS[self.preset_index])
        if self.custom_city:
            fc["city"] = self.custom_city
        return fc

    def apply_options(self, city: str, unit: str, *, notify: bool = True) -> None:
        prev_city = self.current_forecast()["city"].strip().lower()
        self.custom_city = (city or "").strip()
        for idx, p in enumerate(DEFAULT_WEATHER_PRESETS):
            if p["city"].lower() == self.custom_city.lower():
                self.preset_index = idx
                break
        self.unit = "F" if str(unit).upper() == "F" else "C"
        new_city = (self.custom_city or DEFAULT_WEATHER_PRESETS[self.preset_index]["city"]).strip().lower()
        if new_city != prev_city:
            self._live_forecast = None
            self._live_city_key = ""
        self.area.queue_draw()
        if notify and self._on_options_changed is not None:
            self._on_options_changed(self.current_forecast()["city"], self.unit)
        self._trigger_live_fetch()

    def open_options_dialog(self) -> None:
        root = self.get_root()
        parent = root if isinstance(root, Gtk.Window) else None
        WeatherOptionsDialog(
            parent,
            self.i18n,
            city=self.current_forecast()["city"],
            unit=self.unit,
            on_apply=lambda c, u: self.apply_options(c, u, notify=True),
        )

    def toggle_large_size(self) -> bool:
        self._large_size = not self._large_size
        bw, bh = self._base_size
        w, h = (int(round(bw * 1.48)), int(round(bh * 1.48))) if self._large_size else (bw, bh)
        self.area.set_content_width(w)
        self.area.set_content_height(h)
        self.area.queue_draw()
        return self._large_size

    def cycle_style(self) -> None:
        self.apply_options(self.current_forecast()["city"], "F" if self.unit == "C" else "C")

    def cycle_city(self) -> None:
        self.preset_index = (self.preset_index + 1) % len(DEFAULT_WEATHER_PRESETS)
        self.custom_city = DEFAULT_WEATHER_PRESETS[self.preset_index]["city"]
        self._live_forecast = None
        self._live_city_key = ""
        self.area.queue_draw()
        if self._on_options_changed is not None:
            self._on_options_changed(self.custom_city, self.unit)
        self._trigger_live_fetch()

    def refresh_i18n(self) -> None:
        self.area.queue_draw()

    def _on_draw(self, _area: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        draw_weather_artwork(cr, w, h, forecast=self.current_forecast(), unit=self.unit, i18n=self.i18n)

    def _on_right_click(self, _g: Gtk.GestureClick, _n: int, x: float, y: float) -> None:
        if self._active_menu is not None:
            try:
                self._active_menu.popdown()
                if self._active_menu.get_parent() is not None:
                    self._active_menu.unparent()
            except Exception:
                pass
        pop = Win32MenuPopover(self, min_width=190)
        t = self.i18n.t
        pop.add_item(t("tip.options"), self.open_options_dialog)
        pop.add_item(t("gadget.refresh"), lambda: self._trigger_live_fetch(force_bypass_cache=True))
        pop.add_separator()
        pop.add_item(t("weather.unit_c"), lambda: self._set_unit("C"), checked=(self.unit == "C"), radio=True)
        pop.add_item(t("weather.unit_f"), lambda: self._set_unit("F"), checked=(self.unit == "F"), radio=True)
        pop.add_item(t("weather.next_city"), self.cycle_city)
        _append_common_gadget_menu_items(pop, self, self.i18n, self._on_open_gallery, self._on_close)
        self._active_menu = pop
        pop.popup_at(x, y)

    def _set_unit(self, unit: str) -> None:
        self.apply_options(self.current_forecast()["city"], unit)


def draw_feeds_artwork(cr: cairo.Context, w: int, h: int) -> None:
    """Render compact Windows 7 orange-RSS Feed Headlines icon/preview tile."""
    wf, hf = float(max(1, w)), float(max(1, h))
    cr.save()
    _rounded_rect(cr, 2.0, 2.0, wf - 4.0, hf - 4.0, 7.0)
    bg = cairo.LinearGradient(0.0, 0.0, 0.0, hf)
    bg.add_color_stop_rgba(0.0, 0.96, 0.98, 1.0, 0.96)
    bg.add_color_stop_rgba(1.0, 0.86, 0.91, 0.96, 0.96)
    cr.set_source(bg)
    cr.fill_preserve()
    cr.set_source_rgba(0.45, 0.58, 0.72, 0.85)
    cr.set_line_width(1.2)
    cr.stroke()

    # Orange Win7 RSS header bar
    _rounded_rect(cr, 3.0, 3.0, wf - 6.0, hf * 0.30, 5.0)
    hdr = cairo.LinearGradient(0.0, 3.0, 0.0, hf * 0.33)
    hdr.add_color_stop_rgba(0.0, 0.99, 0.62, 0.16, 1.0)
    hdr.add_color_stop_rgba(1.0, 0.86, 0.38, 0.04, 1.0)
    cr.set_source(hdr)
    cr.fill()

    # RSS dot + arcs
    cr.set_source_rgba(1.0, 1.0, 1.0, 0.96)
    rx, ry = wf * 0.16, hf * 0.23
    cr.arc(rx, ry, max(1.8, hf * 0.03), 0, math.tau)
    cr.fill()
    cr.set_line_width(max(1.2, hf * 0.024))
    cr.arc(rx, ry, hf * 0.08, -math.pi * 0.5, 0.0)
    cr.stroke()
    cr.arc(rx, ry, hf * 0.14, -math.pi * 0.5, 0.0)
    cr.stroke()

    # Miniature headline lines
    cr.set_source_rgba(0.18, 0.32, 0.50, 0.72)
    for idx in range(3):
        yy = hf * (0.46 + idx * 0.17)
        cr.rectangle(wf * 0.12, yy, wf * (0.74 if idx != 2 else 0.54), max(2.2, hf * 0.055))
    cr.fill()
    cr.restore()


class FeedOptionsDialog(Aero7DialogWindow):
    """Win7-style Feed Headlines Options dialog (RSS/Atom URL or local XML path)."""

    def __init__(
        self,
        parent: Gtk.Window | None,
        i18n: BaseI18n,
        *,
        feed_url: str,
        on_apply: Callable[[str], None],
    ) -> None:
        super().__init__(
            parent,
            title=i18n.t("feeds.options_title"),
            icon_name="application-rss+xml",
            width=380,
            height=188,
            modal=True,
            resizable=False,
            extra_css=GADGETS_CSS_PATH,
        )
        self._on_apply = on_apply
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        body.set_margin_start(14)
        body.set_margin_end(14)
        body.set_margin_top(12)
        body.set_margin_bottom(10)

        lbl = Gtk.Label(label=i18n.t("feeds.url_lbl"), xalign=0.0)
        lbl.add_css_class("aero7-dialog-message")
        body.append(lbl)

        self.url_entry = Gtk.Entry()
        self.url_entry.add_css_class("aero7-dialog-entry")
        self.url_entry.set_text(feed_url or "")
        self.url_entry.set_placeholder_text("https://example.com/rss.xml")
        body.append(self.url_entry)

        hint = Gtk.Label(label=i18n.t("feeds.url_hint"), xalign=0.0)
        hint.add_css_class("aero7-feeds-sub")
        body.append(hint)
        self.client_box.append(body)

        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        footer.add_css_class("aero7-dialog-footer")
        footer.set_halign(Gtk.Align.END)

        btn_ok = Gtk.Button(label=i18n.t("dlg.ok"))
        btn_ok.add_css_class("aero7-win7-btn")
        btn_ok.add_css_class("primary")
        btn_ok.connect("clicked", self._handle_ok)
        footer.append(btn_ok)

        btn_cancel = Gtk.Button(label=i18n.t("dlg.cancel"))
        btn_cancel.add_css_class("aero7-win7-btn")
        btn_cancel.connect("clicked", lambda _b: self.close())
        footer.append(btn_cancel)
        self.client_box.append(footer)
        self.present()

    def _handle_ok(self, *_args: Any) -> None:
        url = self.url_entry.get_text().strip()
        self.close()
        self._on_apply(url)


class FeedHeadlinesGadget(Gtk.Box):
    """Windows 7 Feed Headlines gadget (pure stdlib RSS/Atom XML parser + URL/local options)."""

    GADGET_ID = "feeds"
    DEFAULT_FEED_PATH = Path.home() / ".config" / "aero7-feeds.xml"

    def __init__(
        self,
        i18n: BaseI18n,
        *,
        feed_path: Path | None = None,
        feed_url: str = "",
        width: int = 196,
        height: int = 172,
        on_options_changed: Callable[[str], None] | None = None,
        on_open_gallery: Callable[[], None] | None = None,
        on_close: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.add_css_class("aero7-feeds-gadget")
        self._base_size: tuple[int, int] = (width, height)
        self._large_size: bool = False
        self.set_size_request(width, height)
        self.i18n = i18n
        self.feed_path = feed_path if feed_path is not None else self.DEFAULT_FEED_PATH
        self.feed_url: str = (feed_url or "").strip()
        self._on_options_changed = on_options_changed
        self._on_open_gallery = on_open_gallery
        self._on_close = on_close
        self._active_menu: Win32MenuPopover | None = None
        self.items: list[dict[str, str]] = []

        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        header.add_css_class("aero7-feeds-header")
        rss_dot = Gtk.Label(label="◉")
        rss_dot.add_css_class("aero7-feeds-badge")
        header.append(rss_dot)
        self.lbl_title = Gtk.Label(label=i18n.t("gadget.feeds.name"), xalign=0.0)
        self.lbl_title.add_css_class("aero7-feeds-title")
        self.lbl_title.set_hexpand(True)
        header.append(self.lbl_title)
        self.append(header)

        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_vexpand(True)
        self.list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.list_box.add_css_class("aero7-feeds-list")
        scroll.set_child(self.list_box)
        self.append(scroll)

        rclick = Gtk.GestureClick(button=3)
        rclick.connect("pressed", self._on_right_click)
        self.add_controller(rclick)

        self.reload_feeds()

    def apply_options(self, feed_url: str, *, notify: bool = True) -> None:
        self.feed_url = (feed_url or "").strip()
        if notify and self._on_options_changed is not None:
            self._on_options_changed(self.feed_url)
        self.reload_feeds()

    def open_options_dialog(self) -> None:
        root = self.get_root()
        parent = root if isinstance(root, Gtk.Window) else None
        FeedOptionsDialog(
            parent,
            self.i18n,
            feed_url=self.feed_url,
            on_apply=lambda url: self.apply_options(url, notify=True),
        )

    def toggle_large_size(self) -> bool:
        self._large_size = not self._large_size
        bw, bh = self._base_size
        w, h = (int(round(bw * 1.42)), int(round(bh * 1.48))) if self._large_size else (bw, bh)
        self.set_size_request(w, h)
        self._render_items()
        return self._large_size

    def reload_feeds(self) -> None:
        src = self.feed_url
        if src.startswith(("http://", "https://")):
            def _fetch_remote() -> None:
                loaded: list[dict[str, str]] = []
                try:
                    req = urllib.request.Request(src, headers={"User-Agent": "Aero7-Gadgets/1.0"})
                    with urllib.request.urlopen(req, timeout=3.0) as resp:
                        raw = resp.read(262144).decode("utf-8", errors="replace")
                    loaded = parse_rss_feed_xml(raw)
                except Exception:
                    loaded = []

                def _deliver() -> bool:
                    self.items = loaded if loaded else [dict(x) for x in DEFAULT_FEED_HEADLINES]
                    self._render_items()
                    return False

                GLib.idle_add(_deliver)

            threading.Thread(target=_fetch_remote, name="aero7-feeds-fetch", daemon=True).start()
            if not self.items:
                self.items = [dict(x) for x in DEFAULT_FEED_HEADLINES]
                self._render_items()
            return

        loaded: list[dict[str, str]] = []
        target_file = Path(src).expanduser() if src else self.feed_path
        try:
            if target_file.is_file():
                loaded = parse_rss_feed_xml(target_file.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            loaded = []
        self.items = loaded if loaded else [dict(x) for x in DEFAULT_FEED_HEADLINES]
        self._render_items()

    def cycle_style(self) -> None:
        self.reload_feeds()

    def refresh_i18n(self) -> None:
        self.lbl_title.set_text(self.i18n.t("gadget.feeds.name"))
        self._render_items()

    def _render_items(self) -> None:
        child = self.list_box.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            self.list_box.remove(child)
            child = nxt
        if not self.items:
            empty = Gtk.Label(label=self.i18n.t("feeds.empty"), xalign=0.0)
            empty.add_css_class("aero7-feeds-sub")
            self.list_box.append(empty)
            return
        max_show = 10 if self._large_size else 6
        for entry in self.items[:max_show]:
            row = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
            row.add_css_class("aero7-feeds-row")
            tlbl = Gtk.Label(label=entry.get("title", ""), xalign=0.0)
            tlbl.add_css_class("aero7-feeds-item-title")
            tlbl.set_wrap(True)
            tlbl.set_max_width_chars(34 if self._large_size else 24)
            row.append(tlbl)
            meta = " · ".join(p for p in (entry.get("source", ""), entry.get("published", "")) if p)
            if meta:
                mlbl = Gtk.Label(label=meta, xalign=0.0)
                mlbl.add_css_class("aero7-feeds-sub")
                mlbl.set_ellipsize(Pango.EllipsizeMode.END)
                row.append(mlbl)
            self.list_box.append(row)

    def _on_right_click(self, _g: Gtk.GestureClick, _n: int, x: float, y: float) -> None:
        if self._active_menu is not None:
            try:
                self._active_menu.popdown()
                if self._active_menu.get_parent() is not None:
                    self._active_menu.unparent()
            except Exception:
                pass
        pop = Win32MenuPopover(self, min_width=190)
        pop.add_item(self.i18n.t("tip.options"), self.open_options_dialog)
        pop.add_item(self.i18n.t("feeds.refresh"), self.reload_feeds)
        _append_common_gadget_menu_items(pop, self, self.i18n, self._on_open_gallery, self._on_close)
        self._active_menu = pop
        pop.popup_at(x, y)


# ---------------------------------------------------------------------------
# Classic Win7 Picture Puzzle (4x4 Sliding Tiles) & Currency Converter Gadgets
# ---------------------------------------------------------------------------


def _draw_scenic_puzzle_scene(
    cr: cairo.Context,
    x: float,
    y: float,
    w: float,
    h: float,
    *,
    preset: str = DEFAULT_PUZZLE_PRESET,
) -> None:
    """Procedural Win7-inspired scenic puzzle presets (4 distinct scenes)."""
    key = preset if preset in VALID_PUZZLE_PRESETS else DEFAULT_PUZZLE_PRESET

    if key == "sunset_harbor":
        sky = cairo.LinearGradient(x, y, x, y + h * 0.64)
        sky.add_color_stop_rgb(0.0, 0.24, 0.16, 0.44)
        sky.add_color_stop_rgb(0.45, 0.86, 0.38, 0.28)
        sky.add_color_stop_rgb(1.0, 1.00, 0.80, 0.36)
        cr.set_source(sky)
        cr.rectangle(x, y, w, h * 0.64)
        cr.fill()

        sun_x, sun_y = x + w * 0.52, y + h * 0.56
        sun = cairo.RadialGradient(sun_x, sun_y, w * 0.02, sun_x, sun_y, w * 0.28)
        sun.add_color_stop_rgba(0.0, 1.0, 0.98, 0.84, 1.0)
        sun.add_color_stop_rgba(0.5, 1.0, 0.72, 0.30, 0.72)
        sun.add_color_stop_rgba(1.0, 1.0, 0.45, 0.20, 0.0)
        cr.set_source(sun)
        cr.arc(sun_x, sun_y, w * 0.28, 0.0, math.tau)
        cr.fill()

        sea = cairo.LinearGradient(x, y + h * 0.60, x, y + h)
        sea.add_color_stop_rgb(0.0, 0.22, 0.24, 0.44)
        sea.add_color_stop_rgb(0.5, 0.12, 0.20, 0.38)
        sea.add_color_stop_rgb(1.0, 0.06, 0.11, 0.24)
        cr.set_source(sea)
        cr.rectangle(x, y + h * 0.60, w, h * 0.40)
        cr.fill()

        # Golden water shimmer
        cr.set_source_rgba(1.0, 0.82, 0.38, 0.55)
        for ri in range(5):
            rw_bar = w * (0.28 - ri * 0.04)
            ry_bar = y + h * (0.64 + ri * 0.065)
            cr.rectangle(sun_x - rw_bar * 0.5, ry_bar, rw_bar, max(1.5, h * 0.022))
            cr.fill()

        # Sailboat silhouette
        cr.set_source_rgb(0.10, 0.10, 0.18)
        cr.move_to(x + w * 0.22, y + h * 0.62)
        cr.line_to(x + w * 0.34, y + h * 0.36)
        cr.line_to(x + w * 0.36, y + h * 0.62)
        cr.close_path()
        cr.fill()
        cr.move_to(x + w * 0.19, y + h * 0.63)
        cr.line_to(x + w * 0.41, y + h * 0.63)
        cr.line_to(x + w * 0.37, y + h * 0.68)
        cr.line_to(x + w * 0.23, y + h * 0.68)
        cr.close_path()
        cr.fill()

    elif key == "botanical_leaf":
        bg = cairo.LinearGradient(x, y, x + w, y + h)
        bg.add_color_stop_rgb(0.0, 0.07, 0.36, 0.20)
        bg.add_color_stop_rgb(0.5, 0.18, 0.62, 0.28)
        bg.add_color_stop_rgb(1.0, 0.56, 0.86, 0.32)
        cr.set_source(bg)
        cr.rectangle(x, y, w, h)
        cr.fill()

        # Soft sunlight bokeh orbs
        for bx_r, by_r, br_r in ((0.22, 0.24, 0.16), (0.78, 0.22, 0.12), (0.72, 0.78, 0.18)):
            orb = cairo.RadialGradient(x + w * bx_r, y + h * by_r, 1.0, x + w * bx_r, y + h * by_r, w * br_r)
            orb.add_color_stop_rgba(0.0, 0.96, 1.0, 0.78, 0.45)
            orb.add_color_stop_rgba(1.0, 0.80, 1.0, 0.56, 0.0)
            cr.set_source(orb)
            cr.arc(x + w * bx_r, y + h * by_r, w * br_r, 0.0, math.tau)
            cr.fill()

        # Stylized emerald leaf silhouette + central vein & ribs
        leaf = cairo.LinearGradient(x + w * 0.12, y + h * 0.86, x + w * 0.88, y + h * 0.14)
        leaf.add_color_stop_rgb(0.0, 0.09, 0.44, 0.16)
        leaf.add_color_stop_rgb(0.6, 0.28, 0.76, 0.24)
        leaf.add_color_stop_rgb(1.0, 0.72, 0.94, 0.40)
        cr.set_source(leaf)
        cr.move_to(x + w * 0.14, y + h * 0.86)
        cr.curve_to(x + w * 0.14, y + h * 0.30, x + w * 0.46, y + h * 0.12, x + w * 0.88, y + h * 0.14)
        cr.curve_to(x + w * 0.86, y + h * 0.58, x + w * 0.66, y + h * 0.86, x + w * 0.14, y + h * 0.86)
        cr.close_path()
        cr.fill()

        cr.set_source_rgba(0.92, 1.0, 0.80, 0.72)
        cr.set_line_width(max(1.4, w * 0.015))
        cr.move_to(x + w * 0.14, y + h * 0.86)
        cr.line_to(x + w * 0.84, y + h * 0.18)
        cr.stroke()
        cr.set_line_width(max(0.9, w * 0.008))
        for t_rib in (0.28, 0.44, 0.60, 0.74):
            rx_s = x + w * (0.14 + 0.70 * t_rib)
            ry_s = y + h * (0.86 - 0.68 * t_rib)
            cr.move_to(rx_s, ry_s)
            cr.line_to(rx_s - w * 0.14, ry_s - h * 0.04)
            cr.move_to(rx_s, ry_s)
            cr.line_to(rx_s + w * 0.05, ry_s + h * 0.14)
            cr.stroke()

    elif key == "starry_sky":
        night = cairo.LinearGradient(x, y, x, y + h)
        night.add_color_stop_rgb(0.0, 0.03, 0.06, 0.18)
        night.add_color_stop_rgb(0.55, 0.08, 0.16, 0.38)
        night.add_color_stop_rgb(1.0, 0.04, 0.08, 0.18)
        cr.set_source(night)
        cr.rectangle(x, y, w, h)
        cr.fill()

        # Luminous teal/violet aurora curtain
        aur = cairo.LinearGradient(x, y + h * 0.15, x + w, y + h * 0.55)
        aur.add_color_stop_rgba(0.0, 0.10, 0.88, 0.68, 0.05)
        aur.add_color_stop_rgba(0.35, 0.18, 0.94, 0.76, 0.56)
        aur.add_color_stop_rgba(0.70, 0.48, 0.44, 0.96, 0.48)
        aur.add_color_stop_rgba(1.0, 0.18, 0.80, 0.92, 0.08)
        cr.set_source(aur)
        cr.move_to(x, y + h * 0.44)
        cr.curve_to(x + w * 0.28, y + h * 0.14, x + w * 0.62, y + h * 0.54, x + w, y + h * 0.22)
        cr.line_to(x + w, y + h * 0.46)
        cr.curve_to(x + w * 0.64, y + h * 0.72, x + w * 0.30, y + h * 0.34, x, y + h * 0.62)
        cr.close_path()
        cr.fill()

        # Crescent moon
        mx, my, mr = x + w * 0.76, y + h * 0.22, w * 0.09
        cr.set_source_rgba(1.0, 0.98, 0.86, 0.96)
        cr.arc(mx, my, mr, 0.0, math.tau)
        cr.fill()
        cr.set_source_rgb(0.05, 0.10, 0.26)
        cr.arc(mx + mr * 0.36, my - mr * 0.14, mr * 0.86, 0.0, math.tau)
        cr.fill()

        # Crisp starfield
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.92)
        for sx_r, sy_r, sr_r in (
            (0.14, 0.16, 0.012), (0.28, 0.11, 0.009), (0.42, 0.20, 0.014),
            (0.56, 0.12, 0.010), (0.18, 0.38, 0.009), (0.64, 0.32, 0.011),
            (0.88, 0.42, 0.010), (0.35, 0.48, 0.008), (0.50, 0.36, 0.012),
        ):
            cr.arc(x + w * sx_r, y + h * sy_r, max(1.0, w * sr_r), 0.0, math.tau)
            cr.fill()

        # Dark alpine ridge silhouette
        cr.set_source_rgb(0.03, 0.05, 0.11)
        cr.move_to(x, y + h * 0.76)
        cr.line_to(x + w * 0.22, y + h * 0.58)
        cr.line_to(x + w * 0.46, y + h * 0.72)
        cr.line_to(x + w * 0.74, y + h * 0.54)
        cr.line_to(x + w, y + h * 0.70)
        cr.line_to(x + w, y + h)
        cr.line_to(x, y + h)
        cr.close_path()
        cr.fill()

    else:
        # Default "alpine_lake": sunlit blue sky, snow peaks, turquoise alpine lake & emerald hills
        sky = cairo.LinearGradient(x, y, x, y + h * 0.56)
        sky.add_color_stop_rgb(0.0, 0.14, 0.48, 0.86)
        sky.add_color_stop_rgb(0.65, 0.48, 0.78, 0.98)
        sky.add_color_stop_rgb(1.0, 0.84, 0.94, 1.0)
        cr.set_source(sky)
        cr.rectangle(x, y, w, h)
        cr.fill()

        sun_x, sun_y = x + w * 0.76, y + h * 0.22
        sun = cairo.RadialGradient(sun_x, sun_y, w * 0.02, sun_x, sun_y, w * 0.26)
        sun.add_color_stop_rgba(0.0, 1.0, 0.99, 0.88, 0.98)
        sun.add_color_stop_rgba(0.45, 1.0, 0.92, 0.56, 0.65)
        sun.add_color_stop_rgba(1.0, 1.0, 0.88, 0.40, 0.0)
        cr.set_source(sun)
        cr.arc(sun_x, sun_y, w * 0.26, 0, math.tau)
        cr.fill()

        # Distant snow-dusted blue peaks
        cr.set_source_rgb(0.30, 0.50, 0.72)
        cr.move_to(x, y + h * 0.60)
        cr.line_to(x + w * 0.24, y + h * 0.30)
        cr.line_to(x + w * 0.48, y + h * 0.52)
        cr.line_to(x + w * 0.70, y + h * 0.34)
        cr.line_to(x + w, y + h * 0.58)
        cr.line_to(x + w, y + h)
        cr.line_to(x, y + h)
        cr.close_path()
        cr.fill()

        # Crystal alpine lake band
        lake = cairo.LinearGradient(x, y + h * 0.58, x, y + h * 0.80)
        lake.add_color_stop_rgb(0.0, 0.18, 0.62, 0.82)
        lake.add_color_stop_rgb(1.0, 0.08, 0.38, 0.64)
        cr.set_source(lake)
        cr.rectangle(x, y + h * 0.58, w, h * 0.24)
        cr.fill()

        # Lush emerald rolling meadow shoreline
        hill = cairo.LinearGradient(x, y + h * 0.68, x, y + h)
        hill.add_color_stop_rgb(0.0, 0.42, 0.78, 0.26)
        hill.add_color_stop_rgb(1.0, 0.14, 0.46, 0.14)
        cr.set_source(hill)
        cr.move_to(x, y + h * 0.74)
        cr.curve_to(x + w * 0.30, y + h * 0.62, x + w * 0.68, y + h * 0.84, x + w, y + h * 0.70)
        cr.line_to(x + w, y + h)
        cr.line_to(x, y + h)
        cr.close_path()
        cr.fill()

    # Crisp glass diagonal sheen
    cr.set_source_rgba(1.0, 1.0, 1.0, 0.16)
    cr.move_to(x, y)
    cr.line_to(x + w * 0.78, y)
    cr.line_to(x, y + h * 0.56)
    cr.close_path()
    cr.fill()


def _blit_puzzle_surface_tile(
    cr: cairo.Context,
    surface: cairo.ImageSurface,
    tile_num: int,
    tx: float,
    ty: float,
    cell: float,
) -> bool:
    """Blit the exact center-cropped sub-rect of `surface` for `tile_num` (1..15) into `(tx, ty, cell, cell)`."""
    try:
        sw = int(surface.get_width())
        sh = int(surface.get_height())
    except Exception:
        return False
    sx, sy, sub_w, sub_h = compute_puzzle_tile_crop(sw, sh, tile_num, grid_size=4)
    if sub_w <= 0.0 or sub_h <= 0.0:
        return False
    cr.save()
    cr.translate(tx, ty)
    cr.scale(cell / sub_w, cell / sub_h)
    cr.set_source_surface(surface, -sx, -sy)
    try:
        cr.get_source().set_filter(cairo.FILTER_BILINEAR)
    except Exception:
        pass
    cr.paint()
    cr.restore()
    return True


def draw_puzzle_artwork(
    cr: cairo.Context,
    w: int,
    h: int,
    *,
    state: PicturePuzzleState | None = None,
    hint_idx: int | None = None,
    preset: str = DEFAULT_PUZZLE_PRESET,
    custom_surface: cairo.ImageSurface | None = None,
) -> None:
    """Render Win7 Picture Puzzle 4x4 sliding tile frame and scenic or custom image artwork."""
    wf, hf = float(max(1, w)), float(max(1, h))
    board = state.tiles if state is not None else list(PicturePuzzleState.SOLVED_BOARD)
    cr.save()
    _rounded_rect(cr, 1.5, 1.5, wf - 3.0, hf - 3.0, 7.0)
    frame_grad = cairo.LinearGradient(0.0, 0.0, 0.0, hf)
    frame_grad.add_color_stop_rgb(0.0, 0.24, 0.28, 0.34)
    frame_grad.add_color_stop_rgb(1.0, 0.12, 0.15, 0.20)
    cr.set_source(frame_grad)
    cr.fill_preserve()
    cr.set_source_rgba(0.68, 0.78, 0.90, 0.78)
    cr.set_line_width(1.2)
    cr.stroke()

    pad = max(4.0, min(wf, hf) * 0.05)
    board_size = max(16.0, min(wf, hf) - pad * 2.0)
    bx = (wf - board_size) * 0.5
    by = (hf - board_size) * 0.5
    cell = board_size / 4.0

    # Recessed dark board tray
    cr.set_source_rgb(0.06, 0.08, 0.12)
    cr.rectangle(bx, by, board_size, board_size)
    cr.fill()

    for idx, tile_num in enumerate(board):
        if tile_num == 0:
            continue
        r, c = divmod(idx, 4)
        gr, gc = divmod(tile_num - 1, 4)
        tx = bx + c * cell
        ty = by + r * cell
        cr.save()
        cr.rectangle(tx + 0.8, ty + 0.8, max(1.0, cell - 1.6), max(1.0, cell - 1.6))
        cr.clip()
        blitted = False
        if custom_surface is not None:
            blitted = _blit_puzzle_surface_tile(cr, custom_surface, tile_num, tx, ty, cell)
        if not blitted:
            _draw_scenic_puzzle_scene(
                cr,
                tx - gc * cell,
                ty - gr * cell,
                board_size,
                board_size,
                preset=preset,
            )
        # Subtle Win7 glossy bevel on each tile
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.42)
        cr.set_line_width(1.0)
        cr.rectangle(tx + 1.2, ty + 1.2, max(1.0, cell - 2.4), max(1.0, cell - 2.4))
        cr.stroke()
        if hint_idx is not None and idx == hint_idx:
            cr.set_source_rgba(1.0, 0.84, 0.10, 0.96)
            cr.set_line_width(2.4)
            cr.rectangle(tx + 2.0, ty + 2.0, max(1.0, cell - 4.0), max(1.0, cell - 4.0))
            cr.stroke()
        if cell >= 24.0:
            cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
            cr.set_font_size(max(8.5, cell * 0.27))
            txt = str(tile_num)
            cr.set_source_rgba(0.0, 0.0, 0.0, 0.55)
            cr.move_to(tx + 4.5, ty + cell * 0.34 + 1.0)
            cr.show_text(txt)
            cr.set_source_rgba(1.0, 1.0, 1.0, 0.94)
            cr.move_to(tx + 4.0, ty + cell * 0.34)
            cr.show_text(txt)
        cr.restore()
    cr.restore()


class PicturePuzzleOptionsDialog(Aero7DialogWindow):
    """Win7-style Picture Puzzle Options dialog (4 scenic presets + custom image picker)."""

    def __init__(
        self,
        parent: Gtk.Window | None,
        i18n: BaseI18n,
        *,
        preset: str = DEFAULT_PUZZLE_PRESET,
        image_path: str = "",
        on_apply: Callable[[str, str], None],
    ) -> None:
        super().__init__(
            parent,
            title=i18n.t("puzzle.options_title"),
            icon_name="applications-games",
            width=420,
            height=336,
            modal=True,
            resizable=False,
            extra_css=GADGETS_CSS_PATH,
        )
        self.i18n = i18n
        self._on_apply = on_apply
        self._selected_preset = preset if preset in VALID_PUZZLE_PRESETS else DEFAULT_PUZZLE_PRESET
        self._image_path = (image_path or "").strip()
        self._preview_surface: cairo.ImageSurface | None = None
        if self._image_path and Path(self._image_path).is_file():
            self._preview_surface = _load_photo_surface(Path(self._image_path), max_dim=320)

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        body.set_margin_start(14)
        body.set_margin_end(14)
        body.set_margin_top(12)
        body.set_margin_bottom(10)

        top_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)

        self.preview_area = Gtk.DrawingArea()
        self.preview_area.set_content_width(126)
        self.preview_area.set_content_height(126)
        self.preview_area.set_draw_func(self._draw_preview)
        top_row.append(self.preview_area)

        preset_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        preset_col.set_hexpand(True)
        lbl_preset = Gtk.Label(label=i18n.t("puzzle.choose_preset"), xalign=0.0)
        lbl_preset.add_css_class("aero7-dialog-message")
        preset_col.append(lbl_preset)

        self._preset_radios: dict[str, Gtk.CheckButton] = {}
        first_rad: Gtk.CheckButton | None = None
        for p_id, i18n_key in PUZZLE_PRESETS:
            rad = Gtk.CheckButton(label=i18n.t(i18n_key))
            if first_rad is None:
                first_rad = rad
            else:
                rad.set_group(first_rad)
            if p_id == self._selected_preset:
                rad.set_active(True)
            rad.connect("toggled", self._on_preset_toggled, p_id)
            preset_col.append(rad)
            self._preset_radios[p_id] = rad
        top_row.append(preset_col)
        body.append(top_row)

        lbl_custom = Gtk.Label(label=i18n.t("puzzle.custom_image"), xalign=0.0)
        lbl_custom.add_css_class("aero7-dialog-message")
        body.append(lbl_custom)

        img_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.image_entry = Gtk.Entry()
        self.image_entry.add_css_class("aero7-dialog-entry")
        self.image_entry.set_hexpand(True)
        self.image_entry.set_text(self._image_path)
        self.image_entry.connect("changed", self._on_image_entry_changed)
        img_row.append(self.image_entry)

        self.btn_browse = Gtk.Button(label=i18n.t("puzzle.browse_image"))
        self.btn_browse.add_css_class("aero7-win7-btn")
        self.btn_browse.connect("clicked", self._on_browse_clicked)
        img_row.append(self.btn_browse)

        self.btn_clear = Gtk.Button(label=i18n.t("puzzle.use_preset"))
        self.btn_clear.add_css_class("aero7-win7-btn")
        self.btn_clear.connect("clicked", self._on_clear_custom)
        img_row.append(self.btn_clear)
        body.append(img_row)

        self.client_box.append(body)

        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        footer.add_css_class("aero7-dialog-footer")
        footer.set_halign(Gtk.Align.END)

        btn_ok = Gtk.Button(label=i18n.t("dlg.ok"))
        btn_ok.add_css_class("aero7-win7-btn")
        btn_ok.add_css_class("primary")
        btn_ok.connect("clicked", self._handle_ok)
        footer.append(btn_ok)

        btn_cancel = Gtk.Button(label=i18n.t("dlg.cancel"))
        btn_cancel.add_css_class("aero7-win7-btn")
        btn_cancel.connect("clicked", lambda _b: self.close())
        footer.append(btn_cancel)
        self.client_box.append(footer)
        self.present()

    def _draw_preview(self, _area: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        draw_puzzle_artwork(
            cr,
            w,
            h,
            state=PicturePuzzleState(),
            preset=self._selected_preset,
            custom_surface=self._preview_surface,
        )

    def _on_preset_toggled(self, btn: Gtk.CheckButton, preset_id: str) -> None:
        if btn.get_active():
            self._selected_preset = preset_id
            if self.image_entry.get_text().strip():
                self._image_path = ""
                self._preview_surface = None
                self.image_entry.set_text("")
            self.preview_area.queue_draw()

    def _on_image_entry_changed(self, entry: Gtk.Entry) -> None:
        raw = entry.get_text().strip()
        self._image_path = raw
        if raw and Path(raw).is_file():
            self._preview_surface = _load_photo_surface(Path(raw), max_dim=320)
        else:
            self._preview_surface = None
        self.preview_area.queue_draw()

    def _on_clear_custom(self, *_args: Any) -> None:
        self._image_path = ""
        self._preview_surface = None
        self.image_entry.set_text("")
        self.preview_area.queue_draw()

    def _on_browse_clicked(self, *_args: Any) -> None:
        if open_file_dialog is None:
            return
        init_dir = default_pictures_dir()
        if self._image_path:
            p = Path(self._image_path).expanduser()
            if p.parent.is_dir():
                init_dir = str(p.parent)

        def _picked(path_str: str) -> None:
            if path_str:
                self.image_entry.set_text(str(path_str))

        open_file_dialog(
            self,
            title=self.i18n.t("puzzle.browse_title"),
            initial_dir=init_dir,
            filters=[
                (self.i18n.t("puzzle.filter_images"), ["*.png", "*.jpg", "*.jpeg", "*.webp", "*.bmp", "*.gif"]),
                ("All Files (*.*)", ["*"]),
            ],
            on_select=_picked,
            i18n=self.i18n,
        )

    def _handle_ok(self, *_args: Any) -> None:
        preset = self._selected_preset
        img_path = self.image_entry.get_text().strip()
        self.close()
        self._on_apply(preset, img_path)


class PicturePuzzleGadget(Gtk.Box):
    """Interactive Windows 7 4x4 Picture Puzzle gadget with presets, custom image, hint, and solve timer."""

    GADGET_ID = "puzzle"

    def __init__(
        self,
        i18n: BaseI18n,
        *,
        size: int = 152,
        preset: str = DEFAULT_PUZZLE_PRESET,
        image_path: str = "",
        interactive: bool = True,
        on_options_changed: Callable[[str, str], None] | None = None,
        on_open_gallery: Callable[[], None] | None = None,
        on_close: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.add_css_class("aero7-puzzle-gadget")
        self.i18n = i18n
        self._board_px = size
        self.preset: str = preset if preset in VALID_PUZZLE_PRESETS else DEFAULT_PUZZLE_PRESET
        self.image_path: str = (image_path or "").strip()
        self._custom_surface: cairo.ImageSurface | None = None
        self._load_custom_surface()
        self._on_options_changed = on_options_changed
        self._on_open_gallery = on_open_gallery
        self._on_close = on_close
        self._active_menu: Win32MenuPopover | None = None
        self.state = PicturePuzzleState()
        self.state.shuffle()
        self._hint_idx: int | None = None
        self._start_ts: float = time.monotonic()
        self._elapsed_sec: int = 0
        self._timer_id: int = 0

        self.area = Gtk.DrawingArea()
        self.area.set_content_width(size)
        self.area.set_content_height(size)
        self.area.set_draw_func(self._on_draw)
        self.append(self.area)

        ctrl = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        ctrl.add_css_class("aero7-puzzle-bar")
        self.btn_shuffle = Gtk.Button(label=i18n.t("puzzle.shuffle"))
        self.btn_shuffle.add_css_class("aero7-puzzle-btn")
        self.btn_shuffle.connect("clicked", lambda _b: self.shuffle_board())
        ctrl.append(self.btn_shuffle)

        self.btn_hint = Gtk.Button(label=i18n.t("puzzle.hint"))
        self.btn_hint.add_css_class("aero7-puzzle-btn")
        self.btn_hint.connect("clicked", lambda _b: self.show_hint())
        ctrl.append(self.btn_hint)

        self.lbl_status = Gtk.Label(label="00:00", xalign=1.0)
        self.lbl_status.add_css_class("aero7-puzzle-timer")
        self.lbl_status.set_hexpand(True)
        ctrl.append(self.lbl_status)
        self.append(ctrl)

        if interactive:
            click = Gtk.GestureClick(button=1)
            click.connect("pressed", self._on_board_click)
            self.area.add_controller(click)

            rclick = Gtk.GestureClick(button=3)
            rclick.connect("pressed", self._on_right_click)
            self.add_controller(rclick)

            self._timer_id = GLib.timeout_add(1000, self._on_timer_tick)
            self.connect("destroy", self._on_destroy)

    def _load_custom_surface(self) -> None:
        self._custom_surface = None
        if self.image_path:
            p = Path(self.image_path).expanduser()
            if p.is_file():
                self._custom_surface = _load_photo_surface(p, max_dim=512)

    def apply_options(self, preset: str, image_path: str = "", *, notify: bool = True) -> None:
        self.preset = preset if preset in VALID_PUZZLE_PRESETS else DEFAULT_PUZZLE_PRESET
        self.image_path = (image_path or "").strip()
        self._load_custom_surface()
        self.area.queue_draw()
        if notify and self._on_options_changed is not None:
            self._on_options_changed(self.preset, self.image_path)

    def open_options_dialog(self) -> None:
        root = self.get_root()
        parent = root if isinstance(root, Gtk.Window) else None
        PicturePuzzleOptionsDialog(
            parent,
            self.i18n,
            preset=self.preset,
            image_path=self.image_path,
            on_apply=lambda pr, img: self.apply_options(pr, img, notify=True),
        )

    def shuffle_board(self) -> None:
        self.state.shuffle()
        self._hint_idx = None
        self._start_ts = time.monotonic()
        self._elapsed_sec = 0
        self._update_status_label()
        self.area.queue_draw()

    def show_hint(self) -> int | None:
        self._hint_idx = self.state.hint_index()
        self.area.queue_draw()
        return self._hint_idx

    def _update_status_label(self) -> None:
        if self.state.is_solved():
            self.lbl_status.set_text(self.i18n.t("puzzle.solved"))
        else:
            mins, secs = divmod(max(0, int(self._elapsed_sec)), 60)
            self.lbl_status.set_text(f"{mins:02d}:{secs:02d}")

    def _on_timer_tick(self) -> bool:
        if not self.state.is_solved():
            self._elapsed_sec = int(time.monotonic() - self._start_ts)
            self._update_status_label()
        return True

    def _on_destroy(self, *_args: Any) -> None:
        if self._timer_id:
            try:
                GLib.source_remove(self._timer_id)
            except Exception:
                pass
            self._timer_id = 0

    def _on_board_click(self, _g: Gtk.GestureClick, _n: int, x: float, y: float) -> None:
        w = max(1.0, float(self.area.get_width() or self._board_px))
        h = max(1.0, float(self.area.get_height() or self._board_px))
        pad = max(4.0, min(w, h) * 0.05)
        bsize = max(16.0, min(w, h) - pad * 2.0)
        bx = (w - bsize) * 0.5
        by = (h - bsize) * 0.5
        if bx <= x < bx + bsize and by <= y < by + bsize:
            col = min(3, max(0, int((x - bx) / (bsize / 4.0))))
            row = min(3, max(0, int((y - by) / (bsize / 4.0))))
            idx = row * 4 + col
            if self.state.move_tile(idx):
                self._hint_idx = None
                self._update_status_label()
                self.area.queue_draw()

    def _on_draw(self, _area: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        draw_puzzle_artwork(
            cr,
            w,
            h,
            state=self.state,
            hint_idx=self._hint_idx,
            preset=self.preset,
            custom_surface=self._custom_surface,
        )

    def refresh_i18n(self) -> None:
        self.btn_shuffle.set_label(self.i18n.t("puzzle.shuffle"))
        self.btn_hint.set_label(self.i18n.t("puzzle.hint"))
        self._update_status_label()

    def _on_right_click(self, _g: Gtk.GestureClick, _n: int, x: float, y: float) -> None:
        if self._active_menu is not None:
            try:
                self._active_menu.popdown()
                if self._active_menu.get_parent() is not None:
                    self._active_menu.unparent()
            except Exception:
                pass
        pop = Win32MenuPopover(self, min_width=184)
        pop.add_item(self.i18n.t("tip.options"), self.open_options_dialog)
        pop.add_separator()
        pop.add_item(self.i18n.t("puzzle.shuffle"), self.shuffle_board)
        pop.add_item(self.i18n.t("puzzle.hint"), self.show_hint)
        _append_common_gadget_menu_items(pop, self, self.i18n, self._on_open_gallery, self._on_close)
        self._active_menu = pop
        pop.popup_at(x, y)


def draw_currency_artwork(cr: cairo.Context, w: int, h: int) -> None:
    """Render Win7-style Currency Converter emerald/glass preview artwork."""
    wf, hf = float(max(1, w)), float(max(1, h))
    cr.save()
    _rounded_rect(cr, 2.0, 2.0, wf - 4.0, hf - 4.0, 7.0)
    bg = cairo.LinearGradient(0.0, 0.0, 0.0, hf)
    bg.add_color_stop_rgba(0.0, 0.14, 0.42, 0.36, 0.96)
    bg.add_color_stop_rgba(1.0, 0.06, 0.22, 0.20, 0.96)
    cr.set_source(bg)
    cr.fill_preserve()
    cr.set_source_rgba(0.62, 0.88, 0.82, 0.82)
    cr.set_line_width(1.2)
    cr.stroke()

    # Gloss highlight band
    _rounded_rect(cr, 3.0, 3.0, wf - 6.0, hf * 0.34, 5.0)
    cr.set_source_rgba(1.0, 1.0, 1.0, 0.16)
    cr.fill()

    cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
    cr.set_font_size(max(11.0, hf * 0.28))
    cr.set_source_rgba(0.92, 0.99, 0.96, 0.96)
    cr.move_to(wf * 0.14, hf * 0.46)
    cr.show_text("$ ⇄ €")

    cr.set_font_size(max(8.0, hf * 0.16))
    cr.set_source_rgba(0.76, 0.95, 0.88, 0.90)
    cr.move_to(wf * 0.14, hf * 0.76)
    cr.show_text("¥  £  ₩")
    cr.restore()


class CurrencyGadget(Gtk.Box):
    """Windows 7 live async cached (ECB/Frankfurter) + offline Currency Converter gadget."""

    GADGET_ID = "currency"

    def __init__(
        self,
        i18n: BaseI18n,
        *,
        base_currency: str = "USD",
        quote_currency: str = "EUR",
        width: int = 192,
        height: int = 138,
        on_open_gallery: Callable[[], None] | None = None,
        on_close: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        self.add_css_class("aero7-currency-gadget")
        self.set_size_request(width, height)
        self.i18n = i18n
        self.base_currency = base_currency if base_currency in DEFAULT_CURRENCY_RATES else "USD"
        self.quote_currency = quote_currency if quote_currency in DEFAULT_CURRENCY_RATES else "EUR"
        self._rates: dict[str, float] = dict(DEFAULT_CURRENCY_RATES)
        self._on_open_gallery = on_open_gallery
        self._on_close = on_close
        self._active_menu: Win32MenuPopover | None = None
        self._syncing = False
        self._refresh_timer_id: int = 0
        self._destroyed: bool = False

        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        header.add_css_class("aero7-currency-header")
        self.lbl_title = Gtk.Label(label=i18n.t("gadget.currency.name"), xalign=0.0)
        self.lbl_title.add_css_class("aero7-currency-title")
        self.lbl_title.set_hexpand(True)
        header.append(self.lbl_title)

        self.btn_swap = Gtk.Button(label="⇅")
        self.btn_swap.add_css_class("aero7-currency-swap-btn")
        self.btn_swap.set_tooltip_text(i18n.t("currency.swap"))
        self.btn_swap.connect("clicked", lambda _b: self.swap_currencies())
        header.append(self.btn_swap)
        self.append(header)

        # Row 1: Amount input + Base currency dropdown
        row1 = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        self.amount_entry = Gtk.Entry()
        self.amount_entry.add_css_class("aero7-currency-entry")
        self.amount_entry.set_text("100")
        self.amount_entry.set_hexpand(True)
        self.amount_entry.connect("changed", lambda _e: self._recalculate())
        row1.append(self.amount_entry)

        self.dd_base = Gtk.DropDown(model=Gtk.StringList.new(list(CURRENCY_ORDER)))
        self.dd_base.add_css_class("aero7-currency-dd")
        self.dd_base.set_selected(CURRENCY_ORDER.index(self.base_currency))
        self.dd_base.connect("notify::selected", self._on_currency_changed)
        row1.append(self.dd_base)
        self.append(row1)

        # Row 2: Converted output + Quote currency dropdown
        row2 = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        self.result_lbl = Gtk.Label(label="", xalign=0.0)
        self.result_lbl.add_css_class("aero7-currency-result")
        self.result_lbl.set_hexpand(True)
        self.result_lbl.set_ellipsize(Pango.EllipsizeMode.END)
        row2.append(self.result_lbl)

        self.dd_quote = Gtk.DropDown(model=Gtk.StringList.new(list(CURRENCY_ORDER)))
        self.dd_quote.add_css_class("aero7-currency-dd")
        self.dd_quote.set_selected(CURRENCY_ORDER.index(self.quote_currency))
        self.dd_quote.connect("notify::selected", self._on_currency_changed)
        row2.append(self.dd_quote)
        self.append(row2)

        self.rate_lbl = Gtk.Label(label="", xalign=0.0)
        self.rate_lbl.add_css_class("aero7-currency-rate")
        self.append(self.rate_lbl)

        rclick = Gtk.GestureClick(button=3)
        rclick.connect("pressed", self._on_right_click)
        self.add_controller(rclick)

        self.connect("map", self._on_map)
        self.connect("unmap", self._on_unmap)
        self.connect("destroy", self._on_destroy)

        self._recalculate()

    def _on_map(self, *_args: Any) -> None:
        self._trigger_live_rates_fetch()
        if self._refresh_timer_id == 0:
            self._refresh_timer_id = GLib.timeout_add_seconds(CURRENCY_CACHE_TTL_SEC, self._on_periodic_refresh)

    def _on_unmap(self, *_args: Any) -> None:
        if self._refresh_timer_id:
            try:
                GLib.source_remove(self._refresh_timer_id)
            except Exception:
                pass
            self._refresh_timer_id = 0

    def _on_destroy(self, *_args: Any) -> None:
        self._destroyed = True
        self._on_unmap()

    def _on_periodic_refresh(self) -> bool:
        if self._destroyed:
            self._refresh_timer_id = 0
            return False
        self._trigger_live_rates_fetch()
        return True

    def _trigger_live_rates_fetch(self, *, force_bypass_cache: bool = False) -> None:
        if self._destroyed:
            return

        def _worker() -> None:
            rates = fetch_live_currency_rates(ttl_sec=0.0 if force_bypass_cache else CURRENCY_CACHE_TTL_SEC)
            if rates is not None and not self._destroyed:
                GLib.idle_add(self._apply_live_rates, rates)

        threading.Thread(target=_worker, name="aero7-currency-fetch", daemon=True).start()

    def _apply_live_rates(self, rates: dict[str, float]) -> bool:
        if self._destroyed:
            return False
        self._rates = dict(rates)
        self._recalculate()
        return False

    def _on_currency_changed(self, *_args: Any) -> None:
        if self._syncing:
            return
        bi = int(self.dd_base.get_selected())
        qi = int(self.dd_quote.get_selected())
        if 0 <= bi < len(CURRENCY_ORDER):
            self.base_currency = CURRENCY_ORDER[bi]
        if 0 <= qi < len(CURRENCY_ORDER):
            self.quote_currency = CURRENCY_ORDER[qi]
        self._recalculate()

    def swap_currencies(self) -> None:
        self.base_currency, self.quote_currency = self.quote_currency, self.base_currency
        self._syncing = True
        try:
            self.dd_base.set_selected(CURRENCY_ORDER.index(self.base_currency))
            self.dd_quote.set_selected(CURRENCY_ORDER.index(self.quote_currency))
        finally:
            self._syncing = False
        self._recalculate()

    def _recalculate(self) -> None:
        raw = (self.amount_entry.get_text() or "").replace(",", "").strip()
        try:
            amt = float(raw) if raw else 0.0
        except ValueError:
            amt = 0.0
        conv = convert_currency(amt, self.base_currency, self.quote_currency, rates=self._rates)
        self.result_lbl.set_text(format_currency_amount(conv, self.quote_currency))
        unit_rate = convert_currency(1.0, self.base_currency, self.quote_currency, rates=self._rates)
        rate_str = f"{unit_rate:.4f}" if unit_rate < 10.0 else f"{unit_rate:.2f}"
        self.rate_lbl.set_text(
            self.i18n.t("currency.rate_lbl", base=self.base_currency, rate=rate_str, quote=self.quote_currency)
        )

    def refresh_i18n(self) -> None:
        self.lbl_title.set_text(self.i18n.t("gadget.currency.name"))
        self.btn_swap.set_tooltip_text(self.i18n.t("currency.swap"))
        self._recalculate()

    def _on_right_click(self, _g: Gtk.GestureClick, _n: int, x: float, y: float) -> None:
        if self._active_menu is not None:
            try:
                self._active_menu.popdown()
                if self._active_menu.get_parent() is not None:
                    self._active_menu.unparent()
            except Exception:
                pass
        pop = Win32MenuPopover(self, min_width=184)
        pop.add_item(self.i18n.t("currency.swap"), self.swap_currencies)
        pop.add_item(self.i18n.t("gadget.refresh"), lambda: self._trigger_live_rates_fetch(force_bypass_cache=True))
        _append_common_gadget_menu_items(pop, self, self.i18n, self._on_open_gallery, self._on_close)
        self._active_menu = pop
        pop.popup_at(x, y)


# ---------------------------------------------------------------------------
# Hover Side Mini-Toolbar Pill Wrapper & Frameless Floating Gadget Window
# ---------------------------------------------------------------------------


class GadgetHoverContainer(Gtk.Box):
    """
    Wraps any gadget alongside the iconic Windows 7 `sidebar.exe` translucent right-edge
    floating chrome buttons:
      - Close (`×`)
      - Larger/Smaller (`⤢`) for resizable gadgets (SlideShow, Weather, Feeds, CPU Meter, Calendar)
      - Options wrench (`🔧`) (Clock -> ClockOptionsDialog, Weather -> WeatherOptionsDialog,
        Feeds -> FeedOptionsDialog, SlideShow -> SlideShowOptionsDialog, etc.)
      - New Note (`+`) for Sticky Notes
      - Draggable grip handle (`⋮⋮`)
    """

    def __init__(
        self,
        gadget: Gtk.Widget,
        i18n: BaseI18n,
        *,
        gadget_kind: str,
        wrap_window_handle: bool = True,
        show_close: bool = True,
        on_cycle_style: Callable[[], None] | None = None,
        on_toggle_size: Callable[[], Any] | None = None,
        on_options: Callable[[], None] | None = None,
        on_new_note: Callable[[], None] | None = None,
        on_close: Callable[[], None] | None = None,
        on_drag_finished: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL, spacing=3)
        self.add_css_class("aero7-gadget-host")
        self.gadget = gadget
        self.i18n = i18n
        self.gadget_kind = gadget_kind
        self._leave_timer_id = 0
        self._is_large_size = False
        self._on_drag_finished = on_drag_finished

        if wrap_window_handle:
            handle = Gtk.WindowHandle()
            handle.add_css_class("aero7-gadget-handle")
            handle.set_child(gadget)
            if on_drag_finished is not None:
                rel = Gtk.GestureClick(button=1)
                rel.connect("released", lambda *_a: on_drag_finished())
                handle.add_controller(rel)
            self.append(handle)
        else:
            self.append(gadget)

        # Iconic Windows 7 vertical dark-frosted hover mini-toolbar pill
        self.pill = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        self.pill.add_css_class("aero7-gadget-pill")
        self.pill.set_valign(Gtk.Align.START)
        self.pill.set_can_target(False)

        # 1. Close (×) button
        self.btn_close: Gtk.Button | None = None
        if show_close and on_close is not None:
            self.btn_close = Gtk.Button(label="×")
            self.btn_close.add_css_class("aero7-pill-btn")
            self.btn_close.add_css_class("close")
            _attach_sidebar_chrome_button(self.btn_close, "gadget-close", 18)
            self.btn_close.connect("clicked", lambda _b: on_close())
            self.pill.append(self.btn_close)

        # 2. Larger / Smaller button (distinct Win7 sidebar.exe size button)
        size_cb = on_toggle_size
        if size_cb is None and gadget_kind == "calendar" and on_cycle_style is not None:
            size_cb = on_cycle_style
        self.btn_size: Gtk.Button | None = None
        if size_cb is not None:
            self.btn_size = Gtk.Button(label="⤢")
            self.btn_size.add_css_class("aero7-pill-btn")
            self.btn_size.add_css_class("size")
            _attach_sidebar_chrome_button(self.btn_size, "gadget-size", 18)

            def _do_toggle_size(_b: Gtk.Button, cb: Callable[[], Any] = size_cb) -> None:
                res = cb()
                self._is_large_size = bool(res) if isinstance(res, bool) else (not self._is_large_size)
                self.refresh_i18n()

            self.btn_size.connect("clicked", _do_toggle_size)
            self.pill.append(self.btn_size)

        # 3. Options wrench button (distinct Win7 sidebar.exe options button)
        options_cb = on_options
        if options_cb is None and gadget_kind != "calendar":
            options_cb = on_cycle_style
        self.btn_options: Gtk.Button | None = None
        if options_cb is not None:
            self.btn_options = Gtk.Button(label="🔧")
            self.btn_options.add_css_class("aero7-pill-btn")
            self.btn_options.add_css_class("options")
            _attach_sidebar_chrome_button(self.btn_options, "gadget-options", 18)
            self.btn_options.connect("clicked", lambda _b, cb=options_cb: cb())
            self.pill.append(self.btn_options)

        # Legacy attribute alias so existing code inspecting `btn_style` keeps working
        self.btn_style: Gtk.Button | None = self.btn_options or self.btn_size

        # 4. New Note (+) button for Sticky Notes
        self.btn_add: Gtk.Button | None = None
        if gadget_kind == "notes" and on_new_note is not None:
            self.btn_add = Gtk.Button(label="+")
            self.btn_add.add_css_class("aero7-pill-btn")
            self.btn_add.connect("clicked", lambda _b: on_new_note())
            self.pill.append(self.btn_add)

        # 5. Authentic Windows 7 8-dot draggable grip handle (sidebar.exe gadget-drag.png or fallback)
        self.drag_grip: Gtk.WindowHandle | None = None
        if show_close:
            grip_sep = Gtk.Box()
            grip_sep.add_css_class("aero7-pill-sep")
            self.pill.append(grip_sep)

            drag_surf = _load_gadget_chrome_surface("gadget-drag.png")
            if drag_surf is not None:
                grip_child: Gtk.Widget = Gtk.DrawingArea()
                grip_child.set_content_width(18)
                grip_child.set_content_height(18)
                grip_child.set_halign(Gtk.Align.CENTER)
                grip_child.set_valign(Gtk.Align.CENTER)

                def _draw_drag(_a: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int, s: cairo.ImageSurface = drag_surf) -> None:
                    sw, sh = float(s.get_width()), float(s.get_height())
                    if sw > 0 and sh > 0 and w > 0 and h > 0:
                        sc = min(float(w) / sw, float(h) / sh)
                        cr.save()
                        cr.translate((float(w) - sw * sc) * 0.5, (float(h) - sh * sc) * 0.5)
                        cr.scale(sc, sc)
                        cr.set_source_surface(s, 0.0, 0.0)
                        if hasattr(cairo, "FILTER_BEST"):
                            cr.get_source().set_filter(cairo.FILTER_BEST)
                        cr.paint()
                        cr.restore()

                grip_child.set_draw_func(_draw_drag)
            else:
                grip_lbl = Gtk.Label(label="⋮⋮")
                grip_lbl.add_css_class("aero7-pill-grip-dots")
                grip_lbl.set_halign(Gtk.Align.CENTER)
                grip_lbl.set_valign(Gtk.Align.CENTER)
                grip_child = grip_lbl

            grip_handle = Gtk.WindowHandle()
            grip_handle.add_css_class("aero7-pill-grip")
            grip_handle.set_child(grip_child)
            if on_drag_finished is not None:
                grip_rel = Gtk.GestureClick(button=1)
                grip_rel.connect("released", lambda *_a: on_drag_finished())
                grip_handle.add_controller(grip_rel)
            self.drag_grip = grip_handle
            self.pill.append(grip_handle)

        self.append(self.pill)

        motion = Gtk.EventControllerMotion()
        motion.connect("enter", self._on_enter)
        motion.connect("leave", self._on_leave)
        self.add_controller(motion)

        self.connect("destroy", self._on_destroy)
        self.refresh_i18n()

    def _on_enter(self, *_args) -> None:
        if self._leave_timer_id:
            GLib.source_remove(self._leave_timer_id)
            self._leave_timer_id = 0
        self.pill.add_css_class("revealed")
        self.pill.set_can_target(True)

    def _on_leave(self, *_args) -> None:
        if self._leave_timer_id:
            GLib.source_remove(self._leave_timer_id)
        self._leave_timer_id = GLib.timeout_add(110, self._hide_pill)

    def _hide_pill(self) -> bool:
        self._leave_timer_id = 0
        self.pill.remove_css_class("revealed")
        self.pill.set_can_target(False)
        return False

    def _on_destroy(self, *_args) -> None:
        if self._leave_timer_id:
            GLib.source_remove(self._leave_timer_id)
            self._leave_timer_id = 0

    def refresh_i18n(self) -> None:
        if self.btn_close is not None:
            self.btn_close.set_tooltip_text(self.i18n.t("tip.close"))
        if self.btn_size is not None:
            size_tip = "tip.smaller_size" if self._is_large_size else "tip.larger_size"
            if self.gadget_kind == "calendar":
                size_tip = "tip.toggle_cal"
            self.btn_size.set_tooltip_text(self.i18n.t(size_tip))
        if self.btn_options is not None:
            tip_key = {
                "clock": "tip.options",
                "notes": "tip.cycle_color",
                "slideshow": "tip.slideshow_options",
                "weather": "tip.options",
                "feeds": "tip.options",
                "puzzle": "tip.options",
                "currency": "currency.swap",
            }.get(self.gadget_kind, "tip.options")
            self.btn_options.set_tooltip_text(self.i18n.t(tip_key))
        if self.btn_add is not None:
            self.btn_add.set_tooltip_text(self.i18n.t("tip.new_note"))
        if self.drag_grip is not None:
            self.drag_grip.set_tooltip_text(self.i18n.t("tip.drag"))


class FloatingGadgetWindow(Gtk.ApplicationWindow):
    """
    Frameless 100%-transparent floating desktop gadget window.

    - Uses `set_decorated(False)` + `Gtk.WindowHandle` so the entire gadget is
      smoothly draggable on Wayland with zero titlebar and zero rectangular backdrop.
    - Sets `blur_behind=False` for shaped/circular gadgets (`clock`, `cpumeter`) so
      `aero7-dwm` never paints a rectangular blur box behind round dials.
    - Integrates with `aero7-dwm` portal socket (`get_window_geometry` / `move_window`)
      and GNOME `org.aero7.ShellBridge` for position persistence & immediate magnetic snap.
    """

    def __init__(
        self,
        app: Gtk.Application,
        i18n: BaseI18n,
        gadget_kind: str,
        gadget: Gtk.Widget,
        *,
        instance_key: str,
        saved_position: tuple[int, int] | None = None,
        opacity: float = 1.0,
        always_on_top: bool = False,
        on_cycle_style: Callable[[], None] | None = None,
        on_toggle_size: Callable[[], Any] | None = None,
        on_options: Callable[[], None] | None = None,
        on_new_note: Callable[[], None] | None = None,
        on_opacity_changed: Callable[[str, float], None] | None = None,
        on_always_on_top_changed: Callable[[str, bool], None] | None = None,
        on_position_changed: Callable[[str, int, int], None] | None = None,
        on_closed: Callable[[str], None] | None = None,
        get_siblings_cb: Callable[[str], list[tuple[int, int, int, int]]] | None = None,
        get_work_rect_cb: Callable[[], tuple[int, int, int, int]] | None = None,
    ) -> None:
        ensure_aero7_css(GADGETS_CSS_PATH)
        super().__init__(application=app)
        self.i18n = i18n
        self.gadget_kind = gadget_kind
        self.gadget = gadget
        self.instance_key = instance_key
        self.saved_position = saved_position
        self.opacity_value: float = clamp_gadget_opacity(opacity)
        self.always_on_top: bool = bool(always_on_top)
        self._on_opacity_changed = on_opacity_changed
        self._on_always_on_top_changed = on_always_on_top_changed
        self._on_position_changed = on_position_changed
        self._on_closed = on_closed
        self._get_siblings_cb = get_siblings_cb
        self._get_work_rect_cb = get_work_rect_cb
        self._spawn_pos_timer_id: int = 0
        self._geom_sync_timer_id: int = 0
        self._spawn_applied: bool = False

        # Bind back-reference so gadget context menus always resolve this window
        setattr(gadget, "_floating_win", self)

        self.set_decorated(False)
        self.set_resizable(False)
        self.add_css_class("aero7-gadget-float")
        self.set_opacity(self.opacity_value)

        # P0 aero7-dwm integration: disable rectangular blur_behind for circular/shaped gadgets (clock, cpumeter)
        dwm_flags = build_window_flags(
            always_on_top=self.always_on_top,
            skip_taskbar=True,
            disable_peek=True,
        )
        self._dwm_blur_enabled: bool = should_enable_dwm_blur_behind(gadget_kind)
        self._dwm_controller: AeroDwmWindowController | None = AeroDwmWindowController(
            self,
            extended_margins=None,
            blur_behind=self._dwm_blur_enabled,
            window_flags=dwm_flags,
            corner_radius=-1,
            apply_native_glass_css=True,
        )

        self.host = GadgetHoverContainer(
            gadget,
            i18n,
            gadget_kind=gadget_kind,
            wrap_window_handle=(gadget_kind not in ("notes", "puzzle", "currency")),
            show_close=True,
            on_cycle_style=on_cycle_style,
            on_toggle_size=on_toggle_size,
            on_options=on_options,
            on_new_note=on_new_note,
            on_close=self.close,
            on_drag_finished=self._on_drag_finished,
        )
        self.set_child(self.host)

        # Immediate drag-end & focus/leave magnetic snap sync
        self.connect("notify::is-active", self._on_active_changed)
        mot = Gtk.EventControllerMotion()
        mot.connect("leave", self._on_pointer_leave_window)
        self.add_controller(mot)

        self.refresh_i18n()
        self.connect("map", self._on_map)
        self.connect("close-request", self._on_close_request)
        self.connect("destroy", self._on_destroy)

    @property
    def opacity_percent(self) -> int:
        return opacity_to_percent(self.opacity_value)

    def _get_dbus_conn(self) -> Any | None:
        try:
            app = self.get_application()
            if app is not None and hasattr(app, "get_dbus_connection"):
                return app.get_dbus_connection()
        except Exception:
            pass
        return None

    def shell_window_id(self) -> str:
        title = ""
        try:
            title = self.get_title() or ""
        except Exception:
            title = ""
        return title or f"{self.instance_key} {FLOAT_TITLE_TAG}"

    def set_gadget_opacity(self, opacity: float, *, persist: bool = True) -> None:
        self.opacity_value = clamp_gadget_opacity(opacity)
        try:
            self.set_opacity(self.opacity_value)
        except Exception:
            pass
        if persist and self._on_opacity_changed:
            self._on_opacity_changed(self.instance_key, self.opacity_value)

    def set_always_on_top(self, above: bool, *, persist: bool = True) -> None:
        self.always_on_top = bool(above)
        if getattr(self, "_dwm_controller", None) is not None:
            self._dwm_controller.set_window_flags(always_on_top=self.always_on_top)
        shell_bridge_set_window_above(
            self.shell_window_id(),
            self.always_on_top,
            dbus_conn=self._get_dbus_conn(),
        )
        if persist and self._on_always_on_top_changed:
            self._on_always_on_top_changed(self.instance_key, self.always_on_top)

    def toggle_always_on_top(self) -> None:
        self.set_always_on_top(not self.always_on_top, persist=True)

    def sync_position_from_shell(self) -> None:
        """Query live Wayland coordinates, apply magnetic screen/sibling snap, and persist."""

        def _on_geom(x: int, y: int, w: int, h: int) -> None:
            gw = max(1, int(w) if w > 0 else (self.get_width() or 160))
            gh = max(1, int(h) if h > 0 else (self.get_height() or 160))
            work_rect = self._get_work_rect_cb() if self._get_work_rect_cb is not None else (0, 0, 2560, 1390)
            siblings = self._get_siblings_cb(self.instance_key) if self._get_siblings_cb is not None else []
            sx, sy = snap_gadget_position(x, y, gw, gh, work_rect, siblings, threshold=14)
            if (sx, sy) != (x, y):
                shell_bridge_move_window(self.shell_window_id(), sx, sy, dbus_conn=self._get_dbus_conn())
            self.saved_position = (sx, sy)
            if self._on_position_changed:
                self._on_position_changed(self.instance_key, sx, sy)

        shell_bridge_get_window_geometry(
            self.shell_window_id(),
            _on_geom,
            dbus_conn=self._get_dbus_conn(),
        )

    def _schedule_geom_sync(self, delay_ms: int = 350) -> None:
        if self._geom_sync_timer_id:
            try:
                GLib.source_remove(self._geom_sync_timer_id)
            except Exception:
                pass
            self._geom_sync_timer_id = 0

        def _run() -> bool:
            self._geom_sync_timer_id = 0
            self.sync_position_from_shell()
            return False

        self._geom_sync_timer_id = GLib.timeout_add(delay_ms, _run)

    def _on_map(self, *_args: Any) -> None:
        if self._spawn_applied:
            return
        self._spawn_applied = True
        if self._spawn_pos_timer_id:
            try:
                GLib.source_remove(self._spawn_pos_timer_id)
            except Exception:
                pass
            self._spawn_pos_timer_id = 0

        def _apply_initial_shell_state() -> bool:
            self._spawn_pos_timer_id = 0
            win_id = self.shell_window_id()
            conn = self._get_dbus_conn()
            if self.saved_position is not None:
                sx, sy = self.saved_position
                shell_bridge_move_window(win_id, sx, sy, dbus_conn=conn)
            if self.always_on_top:
                shell_bridge_set_window_above(win_id, True, dbus_conn=conn)
            return False

        self._spawn_pos_timer_id = GLib.timeout_add(120, _apply_initial_shell_state)

    def _on_drag_finished(self) -> None:
        """Trigger immediate post-drag magnetic screen-edge / sibling-gadget snap & save."""
        if self._spawn_applied:
            self._schedule_geom_sync(45)

    def _on_active_changed(self, *_args: Any) -> None:
        if self._spawn_applied:
            self._schedule_geom_sync(90)

    def _on_pointer_leave_window(self, *_args: Any) -> None:
        if self._spawn_applied:
            self._schedule_geom_sync(180)

    def _clear_timers(self) -> None:
        if self._spawn_pos_timer_id:
            try:
                GLib.source_remove(self._spawn_pos_timer_id)
            except Exception:
                pass
            self._spawn_pos_timer_id = 0
        if self._geom_sync_timer_id:
            try:
                GLib.source_remove(self._geom_sync_timer_id)
            except Exception:
                pass
            self._geom_sync_timer_id = 0

    def _on_close_request(self, *_args) -> bool:
        self._clear_timers()
        self.sync_position_from_shell()
        if isinstance(self.gadget, StickyNoteGadget):
            self.gadget.flush_save()
        if self._on_closed:
            self._on_closed(self.instance_key)
        return False

    def _on_destroy(self, *_args: Any) -> None:
        self._clear_timers()

    def refresh_i18n(self) -> None:
        name = self.i18n.t(f"gadget.{self.gadget_kind}.name")
        if self.instance_key.startswith("notes:"):
            short_id = self.instance_key.split(":", 1)[1][:6]
            self.set_title(f"{name} [{short_id}] {FLOAT_TITLE_TAG}")
        else:
            self.set_title(f"{name} {FLOAT_TITLE_TAG}")
        self.host.refresh_i18n()
        if hasattr(self.gadget, "refresh_i18n"):
            self.gadget.refresh_i18n()
