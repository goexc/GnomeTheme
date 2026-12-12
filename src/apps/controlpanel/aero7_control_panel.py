#!/usr/bin/env python3
"""
Aero7 Control Panel - 1:1 Native GTK4 Windows 7 Ultimate Control Panel (control.exe)
Engineered natively for AlmaLinux 10 (GNOME 47-49 / GTK 4.16 / PyGObject / Cairo).

Features:
  - Pixel-for-pixel Aero7 Explorer chrome: 6px 4-sided transparent glass outer bezel,
    60px transparent Aero glass top bar with circular glossy aqua Back/Forward orbs
    (Cairo crisp white arrows) + history dropdown, recessed crystal-white breadcrumb
    Address Bar, side-by-side live Search Box, flush-top zero-gap Min/Max/Close capsule,
    and etched double-bevel pure-white client interior.
  - Authentic Control Panel Home: 2x4 Windows 7 8-Category Grid, Large Icons & Small Icons
    responsive FlowBox (~16 applets), View-by popover, and real-time instant search.
  - 7 Real Built-In Windows 7 Sub-Pages (Left #eef4fc Gradient Sidebar + Right White Pane):
      1. system          - Live OS, kernel, GNOME, CPU, RAM, arch, uptime, Win7 Aurora banner & 7.9 score
      2. personalization - LIVE org.gnome.shell.extensions.aero7-glass GSettings controller
      3. programs        - Async real installed RPM + Flatpak sortable Gtk.ColumnView
      4. network         - Win7 3-node network map + real live ip/sysfs interface cards
      5. power           - Real powerprofilesctl plans + GNOME idle-delay screen blanking
      6. region          - Live ticking Cairo analog + digital clock, timezone & LIVE Aero7 language switchers
      7. users           - Real passwd/group user profile card, admin badge & GNOME Users link
  - Full 5-language support (en, zh-CN, zh-TW, ja, ko) synced live to GSettings.
"""

from __future__ import annotations

import datetime
import getpass
import json
import math
import os
import platform
import shutil
import socket
import struct
import subprocess
import sys
import threading
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Callable

try:
    import grp
    import pwd
except ImportError:  # Non-POSIX syntax/lint host fallback
    grp = None  # type: ignore[assignment]
    pwd = None  # type: ignore[assignment]

import cairo
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gio", "2.0")
gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Pango", "1.0")

from gi.repository import Gdk, GdkPixbuf, Gio, GLib, GObject, Gtk, Pango  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from common.aero7_nav_bar import Win7NavBar  # noqa: E402
from common.aero7_window import (  # noqa: E402
    BaseI18n,
    ensure_aero7_css,
    load_aero7_gsettings,
    make_color_icon,
)
from pages_hardware import (  # noqa: E402
    HW_STRINGS,
    cleanup_hardware_timers,
    rebuild_default_programs_page,
    rebuild_display_page,
    rebuild_mouse_page,
    rebuild_sound_page,
)


APP_ID = "org.aero7.ControlPanel"
VALID_PAGES = (
    "home",
    "system",
    "personalization",
    "programs",
    "network",
    "power",
    "region",
    "users",
    "sound",
    "display",
    "mouse",
    "default_programs",
)
VALID_VIEWS = ("category", "large", "small")
LANG_CODES = ("auto", "en", "zh-CN", "zh-TW", "ja", "ko")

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

IDLE_DELAY_OPTIONS: list[tuple[int, str]] = [
    (60, "idle.1m"),
    (120, "idle.2m"),
    (300, "idle.5m"),
    (600, "idle.10m"),
    (900, "idle.15m"),
    (1800, "idle.30m"),
    (3600, "idle.60m"),
    (0, "idle.never"),
]

_GNOME_VER_CACHE: str | None = None


# ---------------------------------------------------------------------------
# 5-Language Localization (Authentic Windows 7 Ultimate Control Panel Strings)
# ---------------------------------------------------------------------------

CP_STRINGS: dict[str, dict[str, str]] = {
    "en": {
        "app.title": "Control Panel",
        "crumb.root": "Control Panel",
        "crumb.all_items": "All Control Panel Items",
        "crumb.search": "Search Results",
        "nav.back": "Back",
        "nav.forward": "Forward",
        "nav.recent": "Recent Pages",
        "nav.refresh": "Refresh",
        "nav.no_history": "No recent pages",
        "search.placeholder": "Search Control Panel",
        "search.placeholder_programs": "Search Programs and Features",
        "search.clear": "Clear search",
        "search.heading": "Search Results for \"{q}\"",
        "search.count": "{n} items found",
        "search.empty": "No Control Panel items match \"{q}\".",
        "search.back_home": "Return to Control Panel Home",
        "home.heading": "Adjust your computer's settings",
        "home.view_by": "View by:",
        "view.category": "Category",
        "view.large": "Large icons",
        "view.small": "Small icons",
        "sidebar.home": "Control Panel Home",
        "sidebar.see_also": "See also",
        "sidebar.refresh": "Refresh information",
        "notice.launch_missing": "Unable to launch \"{cmd}\" (not installed on this system).",
        "notice.gsettings_missing": "Aero7 Glass GSettings schema was not found. Showing read-only defaults.",
        "notice.power_unavailable": "powerprofilesctl is not available on this system; power plans are read-only.",
        # 8 Categories
        "cat.system": "System and Security",
        "cat.system.info": "Review your computer's status and system info",
        "cat.system.power": "Power Options",
        "cat.system.taskmgr": "Task Manager",
        "cat.network": "Network and Internet",
        "cat.network.status": "View network status and tasks",
        "cat.network.settings": "Open GNOME Network Settings",
        "cat.hardware": "Hardware and Sound",
        "cat.hardware.printers": "View devices and printers",
        "cat.hardware.sound": "Adjust system volume and sound scheme",
        "cat.hardware.display": "Display, text scaling, and Night Light",
        "cat.hardware.mouse": "Mouse and pointers",
        "cat.programs": "Programs",
        "cat.programs.uninstall": "Uninstall or view installed programs",
        "cat.programs.defaults": "Default Programs (file & app associations)",
        "cat.programs.gadgets": "Desktop Gadgets",
        "cat.users": "User Accounts and Family Safety",
        "cat.users.manage": "Change account info and password",
        "cat.appearance": "Appearance and Personalization",
        "cat.appearance.glass": "Change Aero7 glass color and transparency",
        "cat.appearance.prefs": "Open full Aero7 theme settings",
        "cat.appearance.gadgets": "Desktop Gadgets",
        "cat.clock": "Clock, Language, and Region",
        "cat.clock.lang": "Change theme and plugin display language",
        "cat.clock.time": "View date, time, and time zone",
        "cat.ease": "Ease of Access",
        "cat.ease.a11y": "Accessibility settings",
        # 16 Applets (Large / Small Icons)
        "app.system": "System",
        "app.personalization": "Personalization",
        "app.programs": "Programs and Features",
        "app.network": "Network and Sharing Center",
        "app.power": "Power Options",
        "app.region": "Region and Language",
        "app.users": "User Accounts",
        "app.gadgets": "Desktop Gadgets",
        "app.taskmgr": "Task Manager",
        "app.explorer": "File Explorer",
        "app.sound": "Sound",
        "app.display": "Display",
        "app.mouse": "Mouse & Pointers",
        "app.default_programs": "Default Programs",
        "app.printers": "Devices and Printers",
        "app.bluetooth": "Bluetooth",
        "app.privacy": "Privacy & Security",
        # Page: System
        "sys.title": "System",
        "sys.banner_title": "AlmaLinux 10 · Aero7 Glass Ultimate",
        "sys.banner_sub": "Native GTK4 Aero Glass Desktop Environment",
        "sys.sec_edition": "System edition",
        "sys.sec_system": "System",
        "sys.sec_computer": "Computer name and runtime status",
        "sys.os": "Operating system:",
        "sys.kernel": "Linux kernel:",
        "sys.desktop": "Desktop environment:",
        "sys.session": "Display session:",
        "sys.rating": "Rating:",
        "sys.wei_label": "Aero7 Experience Index",
        "sys.cpu": "Processor:",
        "sys.ram": "Installed memory (RAM):",
        "sys.ram_usable": "{total} ({avail} available)",
        "sys.type": "System type:",
        "sys.type_fmt": "{bits}-bit Operating System, {arch}-based processor",
        "sys.hostname": "Computer name:",
        "sys.user": "Current user:",
        "sys.uptime": "System uptime:",
        "sys.uptime_fmt": "{d} days, {h} hours, {m} minutes",
        "sys.btn_taskmgr": "Open Task Manager",
        "sys.cores": "{n} cores",
        # Page: Personalization
        "pers.title": "Window Color and Appearance",
        "pers.subtitle": "Customize Aero7 frosted glass color, blur radius, opacity, and live desktop effects.",
        "pers.sec_color": "Aero7 Glass color",
        "pers.active_hex": "Active tint:",
        "pers.sec_blur": "Transparency and frosted blur",
        "pers.shell_blur": "Shell Blur Radius",
        "pers.glass_opacity": "Shell Glass Opacity",
        "pers.win_blur": "Window Blur Radius",
        "pers.win_opacity": "Window Glass Opacity",
        "pers.sec_effects": "Aero7 visual effects",
        "pers.aero_peek": "Enable Aero Peek live previews & Show Desktop",
        "pers.flip3d": "Enable Flip 3D cascading window switcher (Super+Tab)",
        "pers.hot_track": "Enable taskbar Hot-Track cursor icon glow",
        "pers.win_glass": "Enable window-level real-time frosted glass frame",
        "pers.btn_full": "Open full Aero7 theme settings...",
        "pers.btn_reset": "Restore Defaults",
        "swatch.sky": "Sky",
        "swatch.frost": "Frost",
        "swatch.twilight": "Twilight",
        "swatch.emerald": "Emerald",
        "swatch.ruby": "Ruby",
        "swatch.amber": "Amber",
        "swatch.violet": "Violet",
        "swatch.graphite": "Graphite",
        # Page: Programs
        "prog.title": "Programs and Features",
        "prog.subtitle": "Browse installed RPM and Flatpak software on this computer. Click a column header to sort.",
        "prog.filter_placeholder": "Filter installed programs...",
        "prog.source_all": "All sources",
        "prog.loading": "Loading installed RPM and Flatpak packages...",
        "prog.count": "{total} programs installed",
        "prog.count_filtered": "Showing {shown} of {total} programs",
        "prog.col_name": "Name",
        "prog.col_version": "Version",
        "prog.col_date": "Installed On",
        "prog.col_size": "Size",
        "prog.col_summary": "Summary",
        "prog.select_hint": "Select a program to view package details.",
        "prog.detail_fmt": "{name}  •  Version {ver}  •  {size}  •  Installed {date}",
        # Page: Network
        "net.title": "Network and Sharing Center",
        "net.subtitle": "View your basic network information and live network adapters.",
        "net.sec_map": "View your basic network information",
        "net.this_pc": "This computer",
        "net.network": "Network",
        "net.internet": "Internet",
        "net.connected": "Connected",
        "net.disconnected": "Disconnected",
        "net.no_net": "No active network",
        "net.sec_adapters": "Active network connections",
        "net.no_adapters": "No network interfaces detected.",
        "net.ipv4": "IPv4 address:",
        "net.ipv6": "IPv6 address:",
        "net.mac": "MAC address:",
        "net.traffic": "Data transferred:",
        "net.traffic_fmt": "Received {rx}  /  Sent {tx}",
        "net.none": "None",
        "net.btn_settings": "Open GNOME Network Settings...",
        # Page: Power
        "pwr.title": "Power Options",
        "pwr.subtitle": "Select a power plan and configure when the display turns off.",
        "pwr.sec_plans": "Preferred power plans",
        "pwr.balanced": "Balanced (recommended)",
        "pwr.balanced_desc": "Automatically balances performance with energy consumption on capable hardware.",
        "pwr.saver": "Power saver",
        "pwr.saver_desc": "Saves energy by reducing computer performance and screen brightness where possible.",
        "pwr.performance": "High performance",
        "pwr.performance_desc": "Favors maximum performance, but may use more energy.",
        "pwr.sec_display": "Display and sleep settings",
        "pwr.idle_label": "Turn off the display (screen blank delay):",
        "pwr.btn_gnome": "Open GNOME Power Settings...",
        "idle.1m": "1 minute",
        "idle.2m": "2 minutes",
        "idle.5m": "5 minutes",
        "idle.10m": "10 minutes",
        "idle.15m": "15 minutes",
        "idle.30m": "30 minutes",
        "idle.60m": "1 hour",
        "idle.never": "Never",
        # Page: Region
        "reg.title": "Clock, Language, and Region",
        "reg.subtitle": "View current date, time zone, and switch Aero7 desktop & plugin languages live.",
        "reg.sec_clock": "Date and Time",
        "reg.timezone": "Time zone:",
        "reg.ntp": "Network time sync (NTP):",
        "reg.ntp_on": "Enabled (Synchronized)",
        "reg.ntp_off": "Not synchronized",
        "reg.sec_lang": "Aero7 Display Language",
        "reg.lang_hint": "Changes apply immediately across Aero7 Control Panel and desktop components.",
        "reg.theme_lang": "Aero7 Theme Language:",
        "reg.plugin_lang": "Aero7 Plugin Language:",
        "reg.lang_auto": "Auto (Follow System)",
        "reg.btn_datetime": "Open GNOME Date & Time...",
        "reg.btn_region": "Open GNOME Region & Language...",
        # Page: Users
        "usr.title": "User Accounts",
        "usr.subtitle": "View your Linux account details, administrator privileges, and home environment.",
        "usr.sec_profile": "Current user account",
        "usr.admin": "Administrator",
        "usr.standard": "Standard user",
        "usr.username": "Username:",
        "usr.uid_gid": "User ID / Group ID:",
        "usr.home": "Home directory:",
        "usr.shell": "Login shell:",
        "usr.groups": "Member of groups:",
        "usr.sec_tasks": "Account management tasks",
        "usr.btn_gnome": "Open GNOME User Accounts Settings...",
        "usr.btn_home": "Open Home Folder in Aero7 Explorer",
    },
    "zh-CN": {
        "app.title": "控制面板",
        "crumb.root": "控制面板",
        "crumb.all_items": "所有控制面板项",
        "crumb.search": "搜索结果",
        "nav.back": "后退",
        "nav.forward": "前进",
        "nav.recent": "最近访问的页面",
        "nav.refresh": "刷新",
        "nav.no_history": "暂无最近访问记录",
        "search.placeholder": "搜索控制面板",
        "search.placeholder_programs": "搜索程序和功能",
        "search.clear": "清除搜索",
        "search.heading": "“{q}”的搜索结果",
        "search.count": "找到 {n} 项",
        "search.empty": "没有与“{q}”匹配的控制面板项。",
        "search.back_home": "返回控制面板主页",
        "home.heading": "调整计算机的设置",
        "home.view_by": "查看方式:",
        "view.category": "类别",
        "view.large": "大图标",
        "view.small": "小图标",
        "sidebar.home": "控制面板主页",
        "sidebar.see_also": "另请参阅",
        "sidebar.refresh": "刷新信息",
        "notice.launch_missing": "无法启动“{cmd}”（当前系统未安装该组件）。",
        "notice.gsettings_missing": "未检测到 Aero7 Glass GSettings 架构，当前以只读默认模式显示。",
        "notice.power_unavailable": "当前系统未安装 powerprofilesctl，电源计划仅作只读展示。",
        # 8 Categories
        "cat.system": "系统和安全",
        "cat.system.info": "查看计算机状态、系统信息",
        "cat.system.power": "电源选项",
        "cat.system.taskmgr": "任务管理器",
        "cat.network": "网络和 Internet",
        "cat.network.status": "查看网络状态和任务",
        "cat.network.settings": "打开网络设置",
        "cat.hardware": "硬件和声音",
        "cat.hardware.printers": "查看设备和打印机",
        "cat.hardware.sound": "调整系统音量与事件音效",
        "cat.hardware.display": "显示、文本缩放与夜间模式",
        "cat.hardware.mouse": "鼠标与指针",
        "cat.programs": "程序",
        "cat.programs.uninstall": "卸载或查看已安装程序",
        "cat.programs.defaults": "默认程序（文件与应用关联）",
        "cat.programs.gadgets": "桌面小工具",
        "cat.users": "用户账户和家庭安全",
        "cat.users.manage": "更改账户信息与密码",
        "cat.appearance": "外观和个性化",
        "cat.appearance.glass": "更改 Aero7 玻璃颜色与透明度",
        "cat.appearance.prefs": "打开 Aero7 完整主题设置",
        "cat.appearance.gadgets": "桌面小工具",
        "cat.clock": "时钟、语言和区域",
        "cat.clock.lang": "更改主题与插件显示语言",
        "cat.clock.time": "查看日期与时区",
        "cat.ease": "轻松访问",
        "cat.ease.a11y": "辅助功能设置",
        # 16 Applets
        "app.system": "系统",
        "app.personalization": "外观和个性化",
        "app.programs": "程序和功能",
        "app.network": "网络和共享中心",
        "app.power": "电源选项",
        "app.region": "区域和语言",
        "app.users": "用户账户",
        "app.gadgets": "桌面小工具",
        "app.taskmgr": "任务管理器",
        "app.explorer": "文件资源管理器",
        "app.sound": "声音",
        "app.display": "显示",
        "app.mouse": "鼠标与指针",
        "app.default_programs": "默认程序",
        "app.printers": "打印机",
        "app.bluetooth": "蓝牙",
        "app.privacy": "隐私与安全",
        # Page: System
        "sys.title": "系统",
        "sys.banner_title": "AlmaLinux 10 · Aero7 Glass Ultimate",
        "sys.banner_sub": "原生 GTK4 Aero 透明毛玻璃桌面环境",
        "sys.sec_edition": "系统版本",
        "sys.sec_system": "系统",
        "sys.sec_computer": "计算机名与运行状态",
        "sys.os": "操作系统:",
        "sys.kernel": "Linux 内核:",
        "sys.desktop": "桌面环境:",
        "sys.session": "显示会话:",
        "sys.rating": "分级:",
        "sys.wei_label": "Aero7 体验指数",
        "sys.cpu": "处理器:",
        "sys.ram": "已安装的内存 (RAM):",
        "sys.ram_usable": "{total} ({avail} 可用)",
        "sys.type": "系统类型:",
        "sys.type_fmt": "{bits} 位操作系统，基于 {arch} 的处理器",
        "sys.hostname": "计算机名:",
        "sys.user": "当前用户:",
        "sys.uptime": "正常运行时间:",
        "sys.uptime_fmt": "{d} 天 {h} 小时 {m} 分钟",
        "sys.btn_taskmgr": "打开任务管理器",
        "sys.cores": "{n} 核",
        # Page: Personalization
        "pers.title": "窗口颜色和外观",
        "pers.subtitle": "实时调整 Aero7 毛玻璃配色、模糊半径、不透明度以及桌面视觉特效。",
        "pers.sec_color": "Aero7 玻璃颜色",
        "pers.active_hex": "当前色值:",
        "pers.sec_blur": "透明度与毛玻璃模糊",
        "pers.shell_blur": "Shell 模糊半径",
        "pers.glass_opacity": "Shell 玻璃不透明度",
        "pers.win_blur": "窗口毛玻璃模糊半径",
        "pers.win_opacity": "窗口玻璃不透明度",
        "pers.sec_effects": "Aero7 视觉与交互特效",
        "pers.aero_peek": "启用 Aero Peek 实时预览与显示桌面",
        "pers.flip3d": "启用 Flip 3D 立体窗口切换 (Super+Tab)",
        "pers.hot_track": "启用任务栏图标光标追踪彩色光晕",
        "pers.win_glass": "启用窗口级实时毛玻璃边框",
        "pers.btn_full": "打开 Aero7 完整主题设置...",
        "pers.btn_reset": "恢复默认外观",
        "swatch.sky": "天蓝",
        "swatch.frost": "冰霜",
        "swatch.twilight": "暮光",
        "swatch.emerald": "翡翠",
        "swatch.ruby": "红宝石",
        "swatch.amber": "琥珀",
        "swatch.violet": "紫罗兰",
        "swatch.graphite": "石墨",
        # Page: Programs
        "prog.title": "程序和功能",
        "prog.subtitle": "查看本机已安装的 RPM 与 Flatpak 软件包，点击任意列标题即可排序。",
        "prog.filter_placeholder": "筛选已安装程序...",
        "prog.source_all": "全部来源",
        "prog.loading": "正在异步加载已安装的 RPM 与 Flatpak 程序列表...",
        "prog.count": "共 {total} 个已安装程序",
        "prog.count_filtered": "显示 {shown} / {total} 个程序",
        "prog.col_name": "名称",
        "prog.col_version": "版本",
        "prog.col_date": "安装日期",
        "prog.col_size": "大小",
        "prog.col_summary": "摘要",
        "prog.select_hint": "选择一个程序以查看详细信息。",
        "prog.detail_fmt": "{name}  •  版本 {ver}  •  {size}  •  安装日期 {date}",
        # Page: Network
        "net.title": "网络和共享中心",
        "net.subtitle": "查看基本网络信息并检查实时网络接口状态。",
        "net.sec_map": "查看基本网络信息",
        "net.this_pc": "本机",
        "net.network": "网络",
        "net.internet": "Internet",
        "net.connected": "已连接",
        "net.disconnected": "已断开",
        "net.no_net": "无活动网络",
        "net.sec_adapters": "活动网络接口",
        "net.no_adapters": "未检测到网络接口。",
        "net.ipv4": "IPv4 地址:",
        "net.ipv6": "IPv6 地址:",
        "net.mac": "MAC 地址:",
        "net.traffic": "累计流量:",
        "net.traffic_fmt": "已接收 {rx}  /  已发送 {tx}",
        "net.none": "无",
        "net.btn_settings": "打开 GNOME 网络设置...",
        # Page: Power
        "pwr.title": "电源选项",
        "pwr.subtitle": "选择首选电源计划，并配置显示器自动息屏时间。",
        "pwr.sec_plans": "首选计划",
        "pwr.balanced": "平衡 (推荐)",
        "pwr.balanced_desc": "在支持的硬件上自动平衡性能与能量消耗。",
        "pwr.saver": "节能",
        "pwr.saver_desc": "通过尽可能降低计算机性能与屏幕亮度来节约能源。",
        "pwr.performance": "高性能",
        "pwr.performance_desc": "优先提供最高系统性能，但可能会消耗更多电能。",
        "pwr.sec_display": "显示器与空白屏幕设置",
        "pwr.idle_label": "关闭显示器 (屏幕空白延迟):",
        "pwr.btn_gnome": "打开 GNOME 电源设置...",
        "idle.1m": "1 分钟",
        "idle.2m": "2 分钟",
        "idle.5m": "5 分钟",
        "idle.10m": "10 分钟",
        "idle.15m": "15 分钟",
        "idle.30m": "30 分钟",
        "idle.60m": "1 小时",
        "idle.never": "从不",
        # Page: Region
        "reg.title": "时钟、语言和区域",
        "reg.subtitle": "查看当前日期、时区，并实时切换 Aero7 主题与插件的显示语言。",
        "reg.sec_clock": "日期和时间",
        "reg.timezone": "当前时区:",
        "reg.ntp": "网络时间同步 (NTP):",
        "reg.ntp_on": "已启用 (已同步)",
        "reg.ntp_off": "未同步",
        "reg.sec_lang": "Aero7 显示语言设置",
        "reg.lang_hint": "切换语言后将立即同步更新控制面板及 Aero7 桌面组件。",
        "reg.theme_lang": "Aero7 主题语言:",
        "reg.plugin_lang": "Aero7 插件语言:",
        "reg.lang_auto": "自动 (跟随系统)",
        "reg.btn_datetime": "打开 GNOME 日期与时间...",
        "reg.btn_region": "打开 GNOME 区域与语言...",
        # Page: Users
        "usr.title": "用户账户",
        "usr.subtitle": "查看当前 Linux 用户资料、管理员权限与主目录环境。",
        "usr.sec_profile": "当前用户账户",
        "usr.admin": "管理员",
        "usr.standard": "标准用户",
        "usr.username": "用户名:",
        "usr.uid_gid": "用户 ID / 组 ID:",
        "usr.home": "主目录:",
        "usr.shell": "登录 Shell:",
        "usr.groups": "所属用户组:",
        "usr.sec_tasks": "更改账户设置",
        "usr.btn_gnome": "打开 GNOME 用户账户设置...",
        "usr.btn_home": "在 Aero7 文件资源管理器中打开主文件夹",
    },
    "zh-TW": {
        "app.title": "控制台",
        "crumb.root": "控制台",
        "crumb.all_items": "所有控制台項目",
        "crumb.search": "搜尋結果",
        "nav.back": "上一頁",
        "nav.forward": "下一頁",
        "nav.recent": "最近的頁面",
        "nav.refresh": "重新整理",
        "nav.no_history": "沒有最近的頁面",
        "search.placeholder": "搜尋控制台",
        "search.placeholder_programs": "搜尋程式和功能",
        "search.clear": "清除搜尋",
        "search.heading": "「{q}」的搜尋結果",
        "search.count": "找到 {n} 個項目",
        "search.empty": "找不到與「{q}」相符的控制台項目。",
        "search.back_home": "返回控制台首頁",
        "home.heading": "調整電腦的設定",
        "home.view_by": "檢視方式:",
        "view.category": "類別",
        "view.large": "大圖示",
        "view.small": "小圖示",
        "sidebar.home": "控制台首頁",
        "sidebar.see_also": "另請參閱",
        "sidebar.refresh": "重新整理資訊",
        "notice.launch_missing": "無法啟動「{cmd}」（此系統未安裝該元件）。",
        "notice.gsettings_missing": "找不到 Aero7 Glass GSettings 結構描述，目前以唯讀預設模式顯示。",
        "notice.power_unavailable": "此系統未安裝 powerprofilesctl，電源計畫僅供唯讀檢視。",
        "cat.system": "系統及安全性",
        "cat.system.info": "檢閱電腦狀態與系統資訊",
        "cat.system.power": "電源選項",
        "cat.system.taskmgr": "工作管理員",
        "cat.network": "網路和網際網路",
        "cat.network.status": "檢視網路狀態及工作",
        "cat.network.settings": "開啟網路設定",
        "cat.hardware": "硬體和音效",
        "cat.hardware.printers": "檢視裝置和印表機",
        "cat.hardware.sound": "調整系統音量與音效配置",
        "cat.hardware.display": "顯示、文字縮放與夜燈模式",
        "cat.hardware.mouse": "滑鼠與指標",
        "cat.programs": "程式集",
        "cat.programs.uninstall": "解除安裝或檢視已安裝程式",
        "cat.programs.defaults": "預設程式（檔案與應用關聯）",
        "cat.programs.gadgets": "桌面小工具",
        "cat.users": "使用者帳戶和家庭安全",
        "cat.users.manage": "變更帳戶資訊與密碼",
        "cat.appearance": "外觀及個人化",
        "cat.appearance.glass": "變更 Aero7 玻璃色彩與透明度",
        "cat.appearance.prefs": "開啟 Aero7 完整佈景主題設定",
        "cat.appearance.gadgets": "桌面小工具",
        "cat.clock": "時鐘、語言和區域",
        "cat.clock.lang": "變更佈景主題與外掛顯示語言",
        "cat.clock.time": "檢視日期與時區",
        "cat.ease": "輕鬆存取",
        "cat.ease.a11y": "協助工具設定",
        "app.system": "系統",
        "app.personalization": "個人化",
        "app.programs": "程式和功能",
        "app.network": "網路和共用中心",
        "app.power": "電源選項",
        "app.region": "區域及語言",
        "app.users": "使用者帳戶",
        "app.gadgets": "桌面小工具",
        "app.taskmgr": "工作管理員",
        "app.explorer": "檔案總管",
        "app.sound": "音效",
        "app.display": "顯示",
        "app.mouse": "滑鼠與指標",
        "app.default_programs": "預設程式",
        "app.printers": "裝置和印表機",
        "app.bluetooth": "藍牙",
        "app.privacy": "隱私與安全性",
        "sys.title": "系統",
        "sys.banner_title": "AlmaLinux 10 · Aero7 Glass Ultimate",
        "sys.banner_sub": "原生 GTK4 Aero 透明毛玻璃桌面環境",
        "sys.sec_edition": "系統版本",
        "sys.sec_system": "系統",
        "sys.sec_computer": "電腦名稱與執行狀態",
        "sys.os": "作業系統:",
        "sys.kernel": "Linux 核心:",
        "sys.desktop": "桌面環境:",
        "sys.session": "顯示工作階段:",
        "sys.rating": "評等:",
        "sys.wei_label": "Aero7 體驗指數",
        "sys.cpu": "處理器:",
        "sys.ram": "已安裝記憶體 (RAM):",
        "sys.ram_usable": "{total} ({avail} 可用)",
        "sys.type": "系統類型:",
        "sys.type_fmt": "{bits} 位元作業系統，{arch} 型處理器",
        "sys.hostname": "電腦名稱:",
        "sys.user": "目前使用者:",
        "sys.uptime": "開機執行時間:",
        "sys.uptime_fmt": "{d} 天 {h} 小時 {m} 分鐘",
        "sys.btn_taskmgr": "開啟工作管理員",
        "sys.cores": "{n} 核心",
        "pers.title": "視窗色彩及外觀",
        "pers.subtitle": "即時調整 Aero7 毛玻璃色彩、模糊半徑、不透明度與桌面特效。",
        "pers.sec_color": "Aero7 玻璃色彩",
        "pers.active_hex": "目前色碼:",
        "pers.sec_blur": "透明度與毛玻璃模糊",
        "pers.shell_blur": "Shell 模糊半徑",
        "pers.glass_opacity": "Shell 玻璃不透明度",
        "pers.win_blur": "視窗模糊半徑",
        "pers.win_opacity": "視窗玻璃不透明度",
        "pers.sec_effects": "Aero7 視覺特效",
        "pers.aero_peek": "啟用 Aero Peek 即時預覽與顯示桌面",
        "pers.flip3d": "啟用 Flip 3D 立體視窗切換 (Super+Tab)",
        "pers.hot_track": "啟用工作列圖示游標追蹤光暈",
        "pers.win_glass": "啟用視窗級即時毛玻璃邊框",
        "pers.btn_full": "開啟 Aero7 完整佈景主題設定...",
        "pers.btn_reset": "還原預設值",
        "swatch.sky": "天藍",
        "swatch.frost": "冰霜",
        "swatch.twilight": "暮光",
        "swatch.emerald": "翡翠",
        "swatch.ruby": "紅寶石",
        "swatch.amber": "琥珀",
        "swatch.violet": "紫羅蘭",
        "swatch.graphite": "石墨",
        "prog.title": "程式和功能",
        "prog.subtitle": "檢視此電腦已安裝的 RPM 與 Flatpak 程式，按一下欄標題即可排序。",
        "prog.filter_placeholder": "篩選已安裝的程式...",
        "prog.source_all": "全部來源",
        "prog.loading": "正在背景載入已安裝的 RPM 與 Flatpak 套件...",
        "prog.count": "共 {total} 個已安裝程式",
        "prog.count_filtered": "顯示 {shown} / {total} 個程式",
        "prog.col_name": "名稱",
        "prog.col_version": "版本",
        "prog.col_date": "安裝日期",
        "prog.col_size": "大小",
        "prog.col_summary": "摘要",
        "prog.select_hint": "選取程式以檢視套件詳細資訊。",
        "prog.detail_fmt": "{name}  •  版本 {ver}  •  {size}  •  安裝日期 {date}",
        "net.title": "網路和共用中心",
        "net.subtitle": "檢視基本網路資訊與即時網路介面卡狀態。",
        "net.sec_map": "檢視基本網路資訊",
        "net.this_pc": "本機電腦",
        "net.network": "網路",
        "net.internet": "網際網路",
        "net.connected": "已連線",
        "net.disconnected": "已中斷",
        "net.no_net": "無使用中網路",
        "net.sec_adapters": "使用中的網路連線",
        "net.no_adapters": "偵測不到網路介面。",
        "net.ipv4": "IPv4 位址:",
        "net.ipv6": "IPv6 位址:",
        "net.mac": "MAC 位址:",
        "net.traffic": "傳輸流量:",
        "net.traffic_fmt": "已接收 {rx}  /  已傳送 {tx}",
        "net.none": "無",
        "net.btn_settings": "開啟 GNOME 網路設定...",
        "pwr.title": "電源選項",
        "pwr.subtitle": "選擇電源計畫，並設定顯示器自動關閉時間。",
        "pwr.sec_plans": "慣用電源計畫",
        "pwr.balanced": "平衡 (建議)",
        "pwr.balanced_desc": "在支援的硬體上自動平衡效能與耗電量。",
        "pwr.saver": "省電",
        "pwr.saver_desc": "盡可能降低電腦效能與螢幕亮度以節省電力。",
        "pwr.performance": "高效能",
        "pwr.performance_desc": "優先考量系統效能，但可能會消耗較多電力。",
        "pwr.sec_display": "顯示器與空白螢幕設定",
        "pwr.idle_label": "關閉顯示器 (空白螢幕延遲):",
        "pwr.btn_gnome": "開啟 GNOME 電源設定...",
        "idle.1m": "1 分鐘",
        "idle.2m": "2 分鐘",
        "idle.5m": "5 分鐘",
        "idle.10m": "10 分鐘",
        "idle.15m": "15 分鐘",
        "idle.30m": "30 分鐘",
        "idle.60m": "1 小時",
        "idle.never": "永不",
        "reg.title": "時鐘、語言和區域",
        "reg.subtitle": "檢視目前日期與時區，並即時切換 Aero7 佈景主題與外掛顯示語言。",
        "reg.sec_clock": "日期和時間",
        "reg.timezone": "目前時區:",
        "reg.ntp": "網路時間同步 (NTP):",
        "reg.ntp_on": "已啟用 (已同步)",
        "reg.ntp_off": "未同步",
        "reg.sec_lang": "Aero7 顯示語言",
        "reg.lang_hint": "變更將立即套用於控制台與 Aero7 桌面元件。",
        "reg.theme_lang": "Aero7 佈景主題語言:",
        "reg.plugin_lang": "Aero7 外掛語言:",
        "reg.lang_auto": "自動 (跟隨系統)",
        "reg.btn_datetime": "開啟 GNOME 日期與時間...",
        "reg.btn_region": "開啟 GNOME 區域與語言...",
        "usr.title": "使用者帳戶",
        "usr.subtitle": "檢視目前的 Linux 使用者資訊、系統管理員權限與家目錄環境。",
        "usr.sec_profile": "目前使用者帳戶",
        "usr.admin": "系統管理員",
        "usr.standard": "標準使用者",
        "usr.username": "使用者名稱:",
        "usr.uid_gid": "使用者 ID / 群組 ID:",
        "usr.home": "家目錄:",
        "usr.shell": "登入 Shell:",
        "usr.groups": "所屬群組:",
        "usr.sec_tasks": "帳戶管理工作",
        "usr.btn_gnome": "開啟 GNOME 使用者帳戶設定...",
        "usr.btn_home": "在 Aero7 檔案總管中開啟家資料夾",
    },
    "ja": {
        "app.title": "コントロール パネル",
        "crumb.root": "コントロール パネル",
        "crumb.all_items": "すべてのコントロール パネル項目",
        "crumb.search": "検索結果",
        "nav.back": "戻る",
        "nav.forward": "進む",
        "nav.recent": "最近表示したページ",
        "nav.refresh": "最新の情報に更新",
        "nav.no_history": "最近の履歴はありません",
        "search.placeholder": "コントロール パネルの検索",
        "search.placeholder_programs": "プログラムと機能の検索",
        "search.clear": "検索をクリア",
        "search.heading": "「{q}」の検索結果",
        "search.count": "{n} 件見つかりました",
        "search.empty": "「{q}」に一致する項目はありません。",
        "search.back_home": "コントロール パネル ホームに戻る",
        "home.heading": "コンピューターの設定を調整します",
        "home.view_by": "表示方法:",
        "view.category": "カテゴリ",
        "view.large": "大きいアイコン",
        "view.small": "小さいアイコン",
        "sidebar.home": "コントロール パネル ホーム",
        "sidebar.see_also": "関連項目",
        "sidebar.refresh": "情報を更新",
        "notice.launch_missing": "「{cmd}」を起動できません（インストールされていません）。",
        "notice.gsettings_missing": "Aero7 Glass の GSettings スキーマが見つかりません。読み取り専用で表示しています。",
        "notice.power_unavailable": "powerprofilesctl が利用できないため、電源プランは読み取り専用です。",
        "cat.system": "システムとセキュリティ",
        "cat.system.info": "コンピューターの状態とシステム情報の確認",
        "cat.system.power": "電源オプション",
        "cat.system.taskmgr": "タスク マネージャー",
        "cat.network": "ネットワークとインターネット",
        "cat.network.status": "ネットワークの状態とタスクの表示",
        "cat.network.settings": "ネットワーク設定を開く",
        "cat.hardware": "ハードウェアとサウンド",
        "cat.hardware.printers": "デバイスとプリンターの表示",
        "cat.hardware.sound": "システム音量とサウンド設定の調整",
        "cat.hardware.display": "ディスプレイ、文字拡大、夜間モード",
        "cat.hardware.mouse": "マウスとポインター",
        "cat.programs": "プログラム",
        "cat.programs.uninstall": "プログラムのアンインストールと一覧表示",
        "cat.programs.defaults": "既定のプログラム（ファイル関連付け）",
        "cat.programs.gadgets": "デスクトップ ガジェット",
        "cat.users": "ユーザー アカウントと家族のための安全設定",
        "cat.users.manage": "アカウント情報とパスワードの変更",
        "cat.appearance": "デスクトップのカスタマイズ",
        "cat.appearance.glass": "Aero7 ガラスの色と透明度の変更",
        "cat.appearance.prefs": "Aero7 詳細テーマ設定を開く",
        "cat.appearance.gadgets": "デスクトップ ガジェット",
        "cat.clock": "時計、言語、および地域",
        "cat.clock.lang": "テーマとプラグインの表示言語を変更",
        "cat.clock.time": "日付、時刻、タイムゾーンの確認",
        "cat.ease": "コンピューターの簡単操作",
        "cat.ease.a11y": "アクセシビリティ設定",
        "app.system": "システム",
        "app.personalization": "個人設定",
        "app.programs": "プログラムと機能",
        "app.network": "ネットワークと共有センター",
        "app.power": "電源オプション",
        "app.region": "地域と言語",
        "app.users": "ユーザー アカウント",
        "app.gadgets": "デスクトップ ガジェット",
        "app.taskmgr": "タスク マネージャー",
        "app.explorer": "エクスプローラー",
        "app.sound": "サウンド",
        "app.display": "ディスプレイ",
        "app.mouse": "マウスとポインター",
        "app.default_programs": "既定のプログラム",
        "app.printers": "デバイスとプリンター",
        "app.bluetooth": "Bluetooth",
        "app.privacy": "プライバシーとセキュリティ",
        "sys.title": "システム",
        "sys.banner_title": "AlmaLinux 10 · Aero7 Glass Ultimate",
        "sys.banner_sub": "ネイティブ GTK4 Aero グラス デスクトップ環境",
        "sys.sec_edition": "システム エディション",
        "sys.sec_system": "システム",
        "sys.sec_computer": "コンピューター名と稼働状況",
        "sys.os": "オペレーティング システム:",
        "sys.kernel": "Linux カーネル:",
        "sys.desktop": "デスクトップ環境:",
        "sys.session": "表示セッション:",
        "sys.rating": "評価:",
        "sys.wei_label": "Aero7 エクスペリエンス インデックス",
        "sys.cpu": "プロセッサ:",
        "sys.ram": "実装メモリ (RAM):",
        "sys.ram_usable": "{total} ({avail} 使用可能)",
        "sys.type": "システムの種類:",
        "sys.type_fmt": "{bits} ビット オペレーティング システム、{arch} ベース プロセッサ",
        "sys.hostname": "コンピューター名:",
        "sys.user": "現在のユーザー:",
        "sys.uptime": "連続稼働時間:",
        "sys.uptime_fmt": "{d} 日 {h} 時間 {m} 分",
        "sys.btn_taskmgr": "タスク マネージャーを開く",
        "sys.cores": "{n} コア",
        "pers.title": "ウィンドウの色とデザイン",
        "pers.subtitle": "Aero7 ガラスの色、ぼかし半径、不透明度、視覚効果をリアルタイムに調整します。",
        "pers.sec_color": "Aero7 ガラスの色",
        "pers.active_hex": "現在のカラー:",
        "pers.sec_blur": "透明度とすりガラス効果",
        "pers.shell_blur": "Shell ぼかし半径",
        "pers.glass_opacity": "Shell ガラス不透明度",
        "pers.win_blur": "ウィンドウ ぼかし半径",
        "pers.win_opacity": "ウィンドウ ガラス不透明度",
        "pers.sec_effects": "Aero7 視覚効果",
        "pers.aero_peek": "Aero Peek ライブプレビューとデスクトップ表示を有効にする",
        "pers.flip3d": "Flip 3D ウィンドウ切り替えを有効にする (Super+Tab)",
        "pers.hot_track": "タスクバー アイコンのカーソル追従グローを有効にする",
        "pers.win_glass": "ウィンドウ単位のリアルタイム ガラスフレームを有効にする",
        "pers.btn_full": "Aero7 詳細テーマ設定を開く...",
        "pers.btn_reset": "既定に戻す",
        "swatch.sky": "スカイ",
        "swatch.frost": "フロスト",
        "swatch.twilight": "トワイライト",
        "swatch.emerald": "エメラルド",
        "swatch.ruby": "ルビー",
        "swatch.amber": "アンバー",
        "swatch.violet": "バイオレット",
        "swatch.graphite": "グラファイト",
        "prog.title": "プログラムと機能",
        "prog.subtitle": "インストール済みの RPM および Flatpak パッケージを表示します。列見出しで並べ替えできます。",
        "prog.filter_placeholder": "インストール済みプログラムを絞り込む...",
        "prog.source_all": "すべてのソース",
        "prog.loading": "インストール済みの RPM / Flatpak パッケージを読み込み中...",
        "prog.count": "{total} 個のプログラム",
        "prog.count_filtered": "{total} 件中 {shown} 件を表示",
        "prog.col_name": "名前",
        "prog.col_version": "バージョン",
        "prog.col_date": "インストール日",
        "prog.col_size": "サイズ",
        "prog.col_summary": "概要",
        "prog.select_hint": "プログラムを選択すると詳細が表示されます。",
        "prog.detail_fmt": "{name}  •  バージョン {ver}  •  {size}  •  インストール日 {date}",
        "net.title": "ネットワークと共有センター",
        "net.subtitle": "基本ネットワーク情報の確認とネットワーク アダプター状態の表示。",
        "net.sec_map": "基本ネットワーク情報の表示",
        "net.this_pc": "このコンピューター",
        "net.network": "ネットワーク",
        "net.internet": "インターネット",
        "net.connected": "接続済み",
        "net.disconnected": "切断",
        "net.no_net": "アクティブなネットワークなし",
        "net.sec_adapters": "アクティブなネットワーク接続",
        "net.no_adapters": "ネットワーク インターフェイスが見つかりません。",
        "net.ipv4": "IPv4 アドレス:",
        "net.ipv6": "IPv6 アドレス:",
        "net.mac": "MAC アドレス:",
        "net.traffic": "データ転送量:",
        "net.traffic_fmt": "受信 {rx}  /  送信 {tx}",
        "net.none": "なし",
        "net.btn_settings": "GNOME ネットワーク設定を開く...",
        "pwr.title": "電源オプション",
        "pwr.subtitle": "電源プランを選択し、ディスプレイの自動消灯時間を設定します。",
        "pwr.sec_plans": "お気に入りのプラン",
        "pwr.balanced": "バランス (推奨)",
        "pwr.balanced_desc": "対応ハードウェアでパフォーマンスと消費電力を自動的にバランスします。",
        "pwr.saver": "省電力",
        "pwr.saver_desc": "可能な限りパフォーマンスと画面輝度を抑えて電力を節約します。",
        "pwr.performance": "高パフォーマンス",
        "pwr.performance_desc": "最大パフォーマンスを優先しますが、消費電力が増える場合があります。",
        "pwr.sec_display": "ディスプレイとブランク画面設定",
        "pwr.idle_label": "ディスプレイの電源を切る (画面ブランク遅延):",
        "pwr.btn_gnome": "GNOME 電源設定を開く...",
        "idle.1m": "1 分",
        "idle.2m": "2 分",
        "idle.5m": "5 分",
        "idle.10m": "10 分",
        "idle.15m": "15 分",
        "idle.30m": "30 分",
        "idle.60m": "1 時間",
        "idle.never": "なし",
        "reg.title": "時計、言語、および地域",
        "reg.subtitle": "現在の日時とタイムゾーンを確認し、Aero7 の表示言語を即時に切り替えます。",
        "reg.sec_clock": "日付と時刻",
        "reg.timezone": "タイムゾーン:",
        "reg.ntp": "ネットワーク時刻同期 (NTP):",
        "reg.ntp_on": "有効 (同期済み)",
        "reg.ntp_off": "未同期",
        "reg.sec_lang": "Aero7 表示言語",
        "reg.lang_hint": "変更はコントロール パネルと Aero7 デスクトップに即座に反映されます。",
        "reg.theme_lang": "Aero7 テーマ言語:",
        "reg.plugin_lang": "Aero7 プラグイン言語:",
        "reg.lang_auto": "自動 (システムに従う)",
        "reg.btn_datetime": "GNOME 日付と時刻を開く...",
        "reg.btn_region": "GNOME 地域と言語を開く...",
        "usr.title": "ユーザー アカウント",
        "usr.subtitle": "現在の Linux アカウント情報、管理者権限、ホーム環境を確認します。",
        "usr.sec_profile": "現在のユーザー アカウント",
        "usr.admin": "管理者",
        "usr.standard": "標準ユーザー",
        "usr.username": "ユーザー名:",
        "usr.uid_gid": "ユーザー ID / グループ ID:",
        "usr.home": "ホーム ディレクトリ:",
        "usr.shell": "ログイン シェル:",
        "usr.groups": "所属グループ:",
        "usr.sec_tasks": "アカウント管理タスク",
        "usr.btn_gnome": "GNOME ユーザー設定を開く...",
        "usr.btn_home": "Aero7 エクスプローラーでホームを開く",
    },
    "ko": {
        "app.title": "제어판",
        "crumb.root": "제어판",
        "crumb.all_items": "모든 제어판 항목",
        "crumb.search": "검색 결과",
        "nav.back": "뒤로",
        "nav.forward": "앞으로",
        "nav.recent": "최근 페이지",
        "nav.refresh": "새로 고침",
        "nav.no_history": "최근 페이지 없음",
        "search.placeholder": "제어판 검색",
        "search.placeholder_programs": "프로그램 및 기능 검색",
        "search.clear": "검색 지우기",
        "search.heading": "\"{q}\" 검색 결과",
        "search.count": "{n}개 항목 찾음",
        "search.empty": "\"{q}\"와(과) 일치하는 제어판 항목이 없습니다.",
        "search.back_home": "제어판 홈으로 돌아가기",
        "home.heading": "컴퓨터 설정 변경",
        "home.view_by": "보기 기준:",
        "view.category": "범주",
        "view.large": "큰 아이콘",
        "view.small": "작은 아이콘",
        "sidebar.home": "제어판 홈",
        "sidebar.see_also": "참고 항목",
        "sidebar.refresh": "정보 새로 고침",
        "notice.launch_missing": "\"{cmd}\"을(를) 실행할 수 없습니다(설치되지 않음).",
        "notice.gsettings_missing": "Aero7 Glass GSettings 스키마를 찾을 수 없어 읽기 전용으로 표시됩니다.",
        "notice.power_unavailable": "powerprofilesctl이 없어 전원 관리 옵션이 읽기 전용으로 표시됩니다.",
        "cat.system": "시스템 및 보안",
        "cat.system.info": "컴퓨터 상태 및 시스템 정보 검토",
        "cat.system.power": "전원 옵션",
        "cat.system.taskmgr": "작업 관리자",
        "cat.network": "네트워크 및 인터넷",
        "cat.network.status": "네트워크 상태 및 작업 보기",
        "cat.network.settings": "네트워크 설정 열기",
        "cat.hardware": "하드웨어 및 소리",
        "cat.hardware.printers": "장치 및 프린터 보기",
        "cat.hardware.sound": "시스템 볼륨 및 소리 구성표 조정",
        "cat.hardware.display": "디스플레이, 텍스트 배율 및 야간 모드",
        "cat.hardware.mouse": "마우스 및 포인터",
        "cat.programs": "프로그램",
        "cat.programs.uninstall": "프로그램 제거 또는 설치된 목록 보기",
        "cat.programs.defaults": "기본 프로그램 (파일 및 앱 연결)",
        "cat.programs.gadgets": "바탕 화면 가젯",
        "cat.users": "사용자 계정 및 가족 보호",
        "cat.users.manage": "계정 정보 및 암호 변경",
        "cat.appearance": "모양 및 개인 설정",
        "cat.appearance.glass": "Aero7 글래스 색상 및 투명도 변경",
        "cat.appearance.prefs": "Aero7 전체 테마 설정 열기",
        "cat.appearance.gadgets": "바탕 화면 가젯",
        "cat.clock": "시계, 언어 및 국가별 옵션",
        "cat.clock.lang": "테마 및 플러그인 표시 언어 변경",
        "cat.clock.time": "날짜, 시간 및 표준 시간대 보기",
        "cat.ease": "접근성",
        "cat.ease.a11y": "접근성 설정",
        "app.system": "시스템",
        "app.personalization": "개인 설정",
        "app.programs": "프로그램 및 기능",
        "app.network": "네트워크 및 공유 센터",
        "app.power": "전원 옵션",
        "app.region": "국가 및 언어",
        "app.users": "사용자 계정",
        "app.gadgets": "바탕 화면 가젯",
        "app.taskmgr": "작업 관리자",
        "app.explorer": "파일 탐색기",
        "app.sound": "소리",
        "app.display": "디스플레이",
        "app.mouse": "마우스 및 포인터",
        "app.default_programs": "기본 프로그램",
        "app.printers": "장치 및 프린터",
        "app.bluetooth": "블루투스",
        "app.privacy": "개인 정보 및 보안",
        "sys.title": "시스템",
        "sys.banner_title": "AlmaLinux 10 · Aero7 Glass Ultimate",
        "sys.banner_sub": "네이티브 GTK4 Aero 글래스 데스크톱 환경",
        "sys.sec_edition": "시스템 버전",
        "sys.sec_system": "시스템",
        "sys.sec_computer": "컴퓨터 이름 및 실행 상태",
        "sys.os": "운영 체제:",
        "sys.kernel": "Linux 커널:",
        "sys.desktop": "데스크톱 환경:",
        "sys.session": "디스플레이 세션:",
        "sys.rating": "등급:",
        "sys.wei_label": "Aero7 체험 지수",
        "sys.cpu": "프로세서:",
        "sys.ram": "설치된 메모리(RAM):",
        "sys.ram_usable": "{total} ({avail} 사용 가능)",
        "sys.type": "시스템 종류:",
        "sys.type_fmt": "{bits}비트 운영 체제, {arch} 기반 프로세서",
        "sys.hostname": "컴퓨터 이름:",
        "sys.user": "현재 사용자:",
        "sys.uptime": "시스템 가동 시간:",
        "sys.uptime_fmt": "{d}일 {h}시간 {m}분",
        "sys.btn_taskmgr": "작업 관리자 열기",
        "sys.cores": "{n}코어",
        "pers.title": "창 색 및 모양",
        "pers.subtitle": "Aero7 글래스 색상, 블러 반경, 불투명도 및 데스크톱 효과를 실시간으로 조정합니다.",
        "pers.sec_color": "Aero7 글래스 색상",
        "pers.active_hex": "현재 색상:",
        "pers.sec_blur": "투명도 및 블러 효과",
        "pers.shell_blur": "Shell 블러 반경",
        "pers.glass_opacity": "Shell 글래스 불투명도",
        "pers.win_blur": "창 블러 반경",
        "pers.win_opacity": "창 글래스 불투명도",
        "pers.sec_effects": "Aero7 시각 효과",
        "pers.aero_peek": "Aero Peek 실시간 미리 보기 및 바탕 화면 보기 사용",
        "pers.flip3d": "Flip 3D 창 전환기 사용 (Super+Tab)",
        "pers.hot_track": "작업 표시줄 커서 추적 컬러 글로우 사용",
        "pers.win_glass": "창 단위 실시간 프로스티드 글래스 프레임 사용",
        "pers.btn_full": "Aero7 전체 테마 설정 열기...",
        "pers.btn_reset": "기본값 복원",
        "swatch.sky": "스카이",
        "swatch.frost": "프로스트",
        "swatch.twilight": "트와일라잇",
        "swatch.emerald": "에메랄드",
        "swatch.ruby": "루비",
        "swatch.amber": "앰버",
        "swatch.violet": "바이올렛",
        "swatch.graphite": "그래파이트",
        "prog.title": "프로그램 및 기능",
        "prog.subtitle": "설치된 RPM 및 Flatpak 패키지를 확인합니다. 열 머리글을 클릭하여 정렬할 수 있습니다.",
        "prog.filter_placeholder": "설치된 프로그램 필터링...",
        "prog.source_all": "모든 소스",
        "prog.loading": "설치된 RPM 및 Flatpak 패키지를 불러오는 중...",
        "prog.count": "설치된 프로그램 {total}개",
        "prog.count_filtered": "전체 {total}개 중 {shown}개 표시",
        "prog.col_name": "이름",
        "prog.col_version": "버전",
        "prog.col_date": "설치 날짜",
        "prog.col_size": "크기",
        "prog.col_summary": "요약",
        "prog.select_hint": "프로그램을 선택하면 세부 정보가 표시됩니다.",
        "prog.detail_fmt": "{name}  •  버전 {ver}  •  {size}  •  설치 날짜 {date}",
        "net.title": "네트워크 및 공유 센터",
        "net.subtitle": "기본 네트워크 정보를 확인하고 실시간 네트워크 어댑터 상태를 조회합니다.",
        "net.sec_map": "기본 네트워크 정보 보기",
        "net.this_pc": "이 컴퓨터",
        "net.network": "네트워크",
        "net.internet": "인터넷",
        "net.connected": "연결됨",
        "net.disconnected": "연결 끊김",
        "net.no_net": "활성 네트워크 없음",
        "net.sec_adapters": "활성 네트워크 연결",
        "net.no_adapters": "감지된 네트워크 인터페이스가 없습니다.",
        "net.ipv4": "IPv4 주소:",
        "net.ipv6": "IPv6 주소:",
        "net.mac": "MAC 주소:",
        "net.traffic": "데이터 전송량:",
        "net.traffic_fmt": "수신 {rx}  /  송신 {tx}",
        "net.none": "없음",
        "net.btn_settings": "GNOME 네트워크 설정 열기...",
        "pwr.title": "전원 옵션",
        "pwr.subtitle": "전원 관리 옵션을 선택하고 디스플레이 자동 끄기 시간을 설정합니다.",
        "pwr.sec_plans": "기본 전원 관리 옵션",
        "pwr.balanced": "균형 조정(권장)",
        "pwr.balanced_desc": "지원되는 하드웨어에서 성능과 에너지 소비의 균형을 자동으로 조정합니다.",
        "pwr.saver": "절전",
        "pwr.saver_desc": "가능한 범위에서 컴퓨터 성능과 화면 밝기를 낮추어 에너지를 절약합니다.",
        "pwr.performance": "고성능",
        "pwr.performance_desc": "최대 성능을 우선시하지만 더 많은 에너지를 사용할 수 있습니다.",
        "pwr.sec_display": "디스플레이 및 빈 화면 설정",
        "pwr.idle_label": "디스플레이 끄기(빈 화면 지연):",
        "pwr.btn_gnome": "GNOME 전원 설정 열기...",
        "idle.1m": "1분",
        "idle.2m": "2분",
        "idle.5m": "5분",
        "idle.10m": "10분",
        "idle.15m": "15분",
        "idle.30m": "30분",
        "idle.60m": "1시간",
        "idle.never": "안 함",
        "reg.title": "시계, 언어 및 국가별 옵션",
        "reg.subtitle": "현재 날짜와 표준 시간대를 확인하고 Aero7 테마 및 플러그인 언어를 즉시 전환합니다.",
        "reg.sec_clock": "날짜 및 시간",
        "reg.timezone": "표준 시간대:",
        "reg.ntp": "네트워크 시간 동기화(NTP):",
        "reg.ntp_on": "사용(동기화됨)",
        "reg.ntp_off": "동기화되지 않음",
        "reg.sec_lang": "Aero7 표시 언어",
        "reg.lang_hint": "변경 사항은 제어판 및 Aero7 데스크톱 구성 요소에 즉시 적용됩니다.",
        "reg.theme_lang": "Aero7 테마 언어:",
        "reg.plugin_lang": "Aero7 플러그인 언어:",
        "reg.lang_auto": "자동(시스템 따름)",
        "reg.btn_datetime": "GNOME 날짜 및 시간 열기...",
        "reg.btn_region": "GNOME 국가 및 언어 열기...",
        "usr.title": "사용자 계정",
        "usr.subtitle": "현재 Linux 사용자 계정 정보, 관리자 권한 및 홈 디렉터리 환경을 확인합니다.",
        "usr.sec_profile": "현재 사용자 계정",
        "usr.admin": "관리자",
        "usr.standard": "표준 사용자",
        "usr.username": "사용자 이름:",
        "usr.uid_gid": "사용자 ID / 그룹 ID:",
        "usr.home": "홈 디렉터리:",
        "usr.shell": "로그인 셸:",
        "usr.groups": "소속 그룹:",
        "usr.sec_tasks": "계정 관리 작업",
        "usr.btn_gnome": "GNOME 사용자 계정 설정 열기...",
        "usr.btn_home": "Aero7 파일 탐색기에서 홈 폴더 열기",
    },
}

_ALL_STRINGS: dict[str, dict[str, str]] = {
    lang: {**CP_STRINGS.get(lang, {}), **HW_STRINGS.get(lang, {})}
    for lang in ("en", "zh-CN", "zh-TW", "ja", "ko")
}


# ---------------------------------------------------------------------------
# Helpers: Formatting, Widget Cleanup, External Launching, Live System Probes
# ---------------------------------------------------------------------------

def format_bytes(num_bytes: int) -> str:
    val = float(max(0, num_bytes))
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if val < 1024.0 or unit == "TB":
            if unit == "B":
                return f"{int(val)} B"
            return f"{val:.1f} {unit}" if val < 100 else f"{val:.0f} {unit}"
        val /= 1024.0
    return f"{num_bytes} B"


def parse_human_size(text: str) -> int:
    s = (text or "").strip().replace("\u00a0", " ")
    if not s:
        return 0
    parts = s.split()
    try:
        num = float(parts[0].replace(",", "."))
    except ValueError:
        return 0
    unit = parts[1].upper() if len(parts) > 1 else "B"
    mult = {
        "B": 1,
        "KB": 1024,
        "KIB": 1024,
        "K": 1024,
        "MB": 1024 ** 2,
        "MIB": 1024 ** 2,
        "M": 1024 ** 2,
        "GB": 1024 ** 3,
        "GIB": 1024 ** 3,
        "G": 1024 ** 3,
    }.get(unit, 1)
    return int(num * mult)


def clear_box(box: Gtk.Box) -> None:
    child = box.get_first_child()
    while child is not None:
        nxt = child.get_next_sibling()
        box.remove(child)
        child = nxt


def clear_flowbox(fb: Gtk.FlowBox) -> None:
    if hasattr(fb, "remove_all"):
        fb.remove_all()
        return
    child = fb.get_first_child()
    while child is not None:
        nxt = child.get_next_sibling()
        fb.remove(child)
        child = nxt


def resolve_executable(candidates: tuple[str, ...]) -> str | None:
    for cand in candidates:
        expanded = os.path.expanduser(cand)
        if os.path.sep in expanded or expanded.startswith("."):
            if os.path.isfile(expanded) and os.access(expanded, os.X_OK):
                return expanded
        else:
            found = shutil.which(expanded)
            if found:
                return found
    return None


def spawn_detached(candidates: tuple[str, ...], args: tuple[str, ...] = ()) -> tuple[bool, str]:
    exe = resolve_executable(candidates)
    if not exe:
        return False, candidates[0]
    try:
        subprocess.Popen(
            [exe, *args],
            start_new_session=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return True, exe
    except Exception:
        return False, candidates[0]


def get_gnome_version() -> str:
    global _GNOME_VER_CACHE
    if _GNOME_VER_CACHE is not None:
        return _GNOME_VER_CACHE

    xml_path = Path("/usr/share/gnome/gnome-version.xml")
    if xml_path.is_file():
        try:
            root = ET.parse(xml_path).getroot()
            plat = (root.findtext("platform") or "").strip()
            minor = (root.findtext("minor") or "").strip()
            micro = (root.findtext("micro") or "").strip()
            ver = ".".join(p for p in (plat, minor, micro) if p)
            if ver:
                _GNOME_VER_CACHE = f"GNOME {ver}"
                return _GNOME_VER_CACHE
        except Exception:
            pass

    if shutil.which("gnome-shell"):
        try:
            res = subprocess.run(
                ["gnome-shell", "--version"],
                capture_output=True,
                text=True,
                timeout=3,
                check=False,
            )
            out = (res.stdout or "").strip()
            if out:
                _GNOME_VER_CACHE = out
                return _GNOME_VER_CACHE
        except Exception:
            pass

    desk = os.environ.get("XDG_CURRENT_DESKTOP") or "GNOME"
    _GNOME_VER_CACHE = desk
    return _GNOME_VER_CACHE


def collect_system_info() -> dict[str, Any]:
    os_pretty = f"{platform.system()} {platform.release()}"
    os_release = Path("/etc/os-release")
    if os_release.is_file():
        try:
            for line in os_release.read_text(encoding="utf-8", errors="replace").splitlines():
                if line.startswith("PRETTY_NAME="):
                    os_pretty = line.split("=", 1)[1].strip().strip('"').strip("'")
                    break
        except Exception:
            pass

    cpu_model = platform.processor() or platform.machine() or "Unknown CPU"
    cpu_cores = os.cpu_count() or 1
    cpuinfo = Path("/proc/cpuinfo")
    if cpuinfo.is_file():
        try:
            for line in cpuinfo.read_text(encoding="utf-8", errors="replace").splitlines():
                if line.lower().startswith("model name") and ":" in line:
                    cpu_model = line.split(":", 1)[1].strip()
                    break
        except Exception:
            pass

    mem_total_kb = 0
    mem_avail_kb = 0
    meminfo = Path("/proc/meminfo")
    if meminfo.is_file():
        try:
            for line in meminfo.read_text(encoding="utf-8", errors="replace").splitlines():
                if line.startswith("MemTotal:"):
                    mem_total_kb = int(line.split()[1])
                elif line.startswith("MemAvailable:"):
                    mem_avail_kb = int(line.split()[1])
        except Exception:
            pass

    uptime_sec = 0.0
    uptime_path = Path("/proc/uptime")
    if uptime_path.is_file():
        try:
            uptime_sec = float(uptime_path.read_text(encoding="utf-8").split()[0])
        except Exception:
            pass

    up_days = int(uptime_sec // 86400)
    up_hours = int((uptime_sec % 86400) // 3600)
    up_mins = int((uptime_sec % 3600) // 60)

    try:
        hostname = socket.gethostname()
    except Exception:
        hostname = "localhost"

    try:
        username = getpass.getuser()
    except Exception:
        username = os.environ.get("USER", "user")

    session_type = (os.environ.get("XDG_SESSION_TYPE") or "wayland").capitalize()

    return {
        "os_pretty": os_pretty,
        "kernel": platform.release(),
        "desktop": get_gnome_version(),
        "session": session_type,
        "cpu_model": cpu_model,
        "cpu_cores": cpu_cores,
        "mem_total_gb": mem_total_kb / (1024.0 * 1024.0) if mem_total_kb else 0.0,
        "mem_avail_gb": mem_avail_kb / (1024.0 * 1024.0) if mem_avail_kb else 0.0,
        "bits": struct.calcsize("P") * 8,
        "arch": platform.machine() or "x86_64",
        "hostname": hostname,
        "username": username,
        "up_days": up_days,
        "up_hours": up_hours,
        "up_mins": up_mins,
    }


def collect_packages_raw() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []

    if shutil.which("rpm"):
        try:
            res = subprocess.run(
                [
                    "rpm",
                    "-qa",
                    "--qf",
                    "%{NAME}\t%{VERSION}-%{RELEASE}\t%{SIZE}\t%{INSTALLTIME}\t%{SUMMARY}\n",
                ],
                capture_output=True,
                text=True,
                timeout=25,
                check=False,
            )
            for line in res.stdout.splitlines():
                parts = line.split("\t")
                if len(parts) < 5:
                    continue
                name, ver, sz_s, ts_s, summary = (p.strip() for p in parts[:5])
                try:
                    sz = int(sz_s)
                except ValueError:
                    sz = 0
                try:
                    ts = int(ts_s)
                    date_str = datetime.datetime.fromtimestamp(ts).strftime("%Y-%m-%d")
                except Exception:
                    ts = 0
                    date_str = "—"
                rows.append(
                    {
                        "name": name,
                        "version": ver,
                        "size_bytes": sz,
                        "size_str": format_bytes(sz),
                        "install_ts": ts,
                        "install_date": date_str,
                        "summary": summary,
                        "source": "RPM",
                    }
                )
        except Exception:
            pass

    if shutil.which("flatpak"):
        try:
            res = subprocess.run(
                [
                    "flatpak",
                    "list",
                    "--app",
                    "--columns=name,application,version,size,description",
                ],
                capture_output=True,
                text=True,
                timeout=12,
                check=False,
            )
            for line in res.stdout.splitlines():
                parts = line.split("\t")
                if not parts or not parts[0].strip():
                    continue
                fp_name = parts[0].strip()
                fp_id = parts[1].strip() if len(parts) > 1 else ""
                fp_ver = (parts[2].strip() if len(parts) > 2 else "") or "—"
                fp_sz_raw = parts[3].strip() if len(parts) > 3 else ""
                fp_desc = (parts[4].strip() if len(parts) > 4 else "") or fp_id
                sz_bytes = parse_human_size(fp_sz_raw)
                rows.append(
                    {
                        "name": fp_name,
                        "version": fp_ver,
                        "size_bytes": sz_bytes,
                        "size_str": fp_sz_raw or format_bytes(sz_bytes),
                        "install_ts": 0,
                        "install_date": "—",
                        "summary": fp_desc,
                        "source": "Flatpak",
                    }
                )
        except Exception:
            pass

    rows.sort(key=lambda r: r["name"].lower())
    return rows


def collect_network_info() -> dict[str, Any]:
    adapters: list[dict[str, Any]] = []
    has_default_route = False

    if shutil.which("ip"):
        try:
            rt = subprocess.run(
                ["ip", "-j", "route", "show", "default"],
                capture_output=True,
                text=True,
                timeout=3,
                check=False,
            )
            parsed_rt = json.loads(rt.stdout or "[]")
            has_default_route = bool(parsed_rt)
        except Exception:
            has_default_route = False

        try:
            res = subprocess.run(
                ["ip", "-j", "addr"],
                capture_output=True,
                text=True,
                timeout=4,
                check=False,
            )
            data = json.loads(res.stdout or "[]")
            for item in data:
                ifname = str(item.get("ifname") or "")
                if not ifname:
                    continue
                sys_dir = Path("/sys/class/net") / ifname
                oper = str(item.get("operstate") or "UNKNOWN").upper()
                if (sys_dir / "operstate").is_file():
                    try:
                        oper = (sys_dir / "operstate").read_text(encoding="utf-8").strip().upper()
                    except Exception:
                        pass
                mac = str(item.get("address") or "")
                if not mac and (sys_dir / "address").is_file():
                    try:
                        mac = (sys_dir / "address").read_text(encoding="utf-8").strip()
                    except Exception:
                        pass

                rx_bytes = 0
                tx_bytes = 0
                try:
                    rx_bytes = int((sys_dir / "statistics" / "rx_bytes").read_text(encoding="utf-8").strip())
                    tx_bytes = int((sys_dir / "statistics" / "tx_bytes").read_text(encoding="utf-8").strip())
                except Exception:
                    pass

                ipv4_list: list[str] = []
                ipv6_list: list[str] = []
                for ai in item.get("addr_info") or []:
                    fam = ai.get("family")
                    local = ai.get("local")
                    pref = ai.get("prefixlen")
                    if not local:
                        continue
                    addr_s = f"{local}/{pref}" if pref is not None else str(local)
                    if fam == "inet":
                        ipv4_list.append(addr_s)
                    elif fam == "inet6":
                        ipv6_list.append(addr_s)

                is_up = oper == "UP" or ("UP" in (item.get("flags") or []) and oper != "DOWN" and bool(ipv4_list))
                adapters.append(
                    {
                        "name": ifname,
                        "is_loopback": ifname == "lo" or "LOOPBACK" in (item.get("flags") or []),
                        "operstate": oper,
                        "is_up": is_up,
                        "mac": mac or "—",
                        "ipv4": ipv4_list,
                        "ipv6": ipv6_list,
                        "rx_bytes": rx_bytes,
                        "tx_bytes": tx_bytes,
                    }
                )
        except Exception:
            pass

    # Fallback directly from /sys/class/net if ip -j addr unavailable
    if not adapters and Path("/sys/class/net").is_dir():
        for entry in sorted(Path("/sys/class/net").iterdir()):
            ifname = entry.name
            try:
                oper = (entry / "operstate").read_text(encoding="utf-8").strip().upper()
            except Exception:
                oper = "UNKNOWN"
            try:
                mac = (entry / "address").read_text(encoding="utf-8").strip()
            except Exception:
                mac = "—"
            try:
                rx_bytes = int((entry / "statistics" / "rx_bytes").read_text(encoding="utf-8").strip())
                tx_bytes = int((entry / "statistics" / "tx_bytes").read_text(encoding="utf-8").strip())
            except Exception:
                rx_bytes = 0
                tx_bytes = 0
            adapters.append(
                {
                    "name": ifname,
                    "is_loopback": ifname == "lo",
                    "operstate": oper,
                    "is_up": oper == "UP",
                    "mac": mac,
                    "ipv4": [],
                    "ipv6": [],
                    "rx_bytes": rx_bytes,
                    "tx_bytes": tx_bytes,
                }
            )

    adapters.sort(key=lambda a: (a["is_loopback"], not a["is_up"], a["name"]))
    non_lo_up = [a for a in adapters if not a["is_loopback"] and a["is_up"]]
    primary = non_lo_up[0]["name"] if non_lo_up else ""
    has_net = bool(non_lo_up)
    has_inet = has_net and (has_default_route or any(a["ipv4"] for a in non_lo_up))

    return {
        "hostname": socket.gethostname(),
        "adapters": adapters,
        "has_network": has_net,
        "has_internet": has_inet,
        "primary_iface": primary,
    }


def collect_power_profiles() -> dict[str, Any]:
    exe = shutil.which("powerprofilesctl")
    if not exe:
        return {"available": False, "active": "balanced", "profiles": []}

    active = ""
    profiles: list[str] = []
    try:
        res = subprocess.run([exe, "list"], capture_output=True, text=True, timeout=3, check=False)
        for line in res.stdout.splitlines():
            stripped = line.strip()
            for p in ("performance", "balanced", "power-saver"):
                if stripped.startswith(f"* {p}:") or stripped.startswith(f"{p}:"):
                    if p not in profiles:
                        profiles.append(p)
                    if stripped.startswith("*"):
                        active = p
        if not active:
            g = subprocess.run([exe, "get"], capture_output=True, text=True, timeout=3, check=False)
            active = (g.stdout or "").strip()
    except Exception:
        return {"available": False, "active": "balanced", "profiles": []}

    return {
        "available": bool(profiles),
        "active": active or "balanced",
        "profiles": profiles,
    }


def collect_region_info() -> dict[str, Any]:
    tz = ""
    ntp_synced = False
    if shutil.which("timedatectl"):
        try:
            res = subprocess.run(
                ["timedatectl", "show", "-p", "Timezone", "-p", "NTPSynchronized"],
                capture_output=True,
                text=True,
                timeout=3,
                check=False,
            )
            for line in res.stdout.splitlines():
                if line.startswith("Timezone="):
                    tz = line.split("=", 1)[1].strip()
                elif line.startswith("NTPSynchronized="):
                    ntp_synced = line.split("=", 1)[1].strip().lower() == "yes"
        except Exception:
            pass

    if not tz:
        tz_file = Path("/etc/timezone")
        if tz_file.is_file():
            try:
                tz = tz_file.read_text(encoding="utf-8").strip()
            except Exception:
                pass
    if not tz:
        tz = time.tzname[0] if time.tzname else "UTC"

    return {"timezone": tz, "ntp_synced": ntp_synced}


def collect_user_info() -> dict[str, Any]:
    username = getpass.getuser()
    fullname = username
    uid = os.getuid() if hasattr(os, "getuid") else 1000
    gid = os.getgid() if hasattr(os, "getgid") else 1000
    home = str(Path.home())
    shell = os.environ.get("SHELL", "/bin/bash")
    groups: list[str] = []
    is_admin = uid == 0

    if pwd is not None:
        try:
            pw = pwd.getpwuid(uid)
            username = pw.pw_name
            gecos = (pw.pw_gecos or "").split(",")[0].strip()
            fullname = gecos or username
            gid = pw.pw_gid
            home = pw.pw_dir
            shell = pw.pw_shell
        except Exception:
            pass

    if grp is not None:
        try:
            user_gids = set(os.getgroups()) if hasattr(os, "getgroups") else set()
            user_gids.add(gid)
            for g in grp.getgrall():
                if g.gr_gid in user_gids or username in g.gr_mem:
                    if g.gr_name not in groups:
                        groups.append(g.gr_name)
            if any(ag in groups for ag in ("wheel", "sudo", "admin", "root")):
                is_admin = True
        except Exception:
            pass

    avatar_path: Path | None = None
    for cand in (
        Path(home) / ".face",
        Path(home) / ".face.icon",
        Path(f"/var/lib/AccountsService/icons/{username}"),
    ):
        if cand.is_file():
            avatar_path = cand
            break

    return {
        "username": username,
        "fullname": fullname,
        "uid": uid,
        "gid": gid,
        "home": home,
        "shell": shell,
        "groups": sorted(groups),
        "is_admin": is_admin,
        "avatar_path": avatar_path,
    }


def load_gnome_session_gsettings() -> Gio.Settings | None:
    try:
        src = Gio.SettingsSchemaSource.get_default()
        if src and src.lookup("org.gnome.desktop.session", True):
            return Gio.Settings.new("org.gnome.desktop.session")
    except Exception:
        pass
    return None


# ---------------------------------------------------------------------------
# Cairo Authentic Windows 7 Artwork Primitives
# ---------------------------------------------------------------------------


def make_sys_aurora_background() -> Gtk.DrawingArea:
    """Iconic Windows 7 System Properties sky-blue-to-cyan Aurora glass banner."""
    area = Gtk.DrawingArea()
    area.set_content_height(78)
    area.set_hexpand(True)

    def _draw(_a: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        if w <= 0 or h <= 0:
            return
        # Base sky-blue to turquoise horizontal gradient
        bg = cairo.LinearGradient(0, 0, w, h * 0.4)
        bg.add_color_stop_rgb(0.0, 0.08, 0.34, 0.68)
        bg.add_color_stop_rgb(0.42, 0.15, 0.54, 0.86)
        bg.add_color_stop_rgb(0.78, 0.18, 0.68, 0.88)
        bg.add_color_stop_rgb(1.0, 0.10, 0.46, 0.78)
        cr.rectangle(0, 0, w, h)
        cr.set_source(bg)
        cr.fill()

        # Flowing Win7 Aurora translucent cyan wave ribbon 1
        cr.save()
        cr.move_to(0, h * 0.72)
        cr.curve_to(w * 0.25, h * 0.12, w * 0.58, h * 1.05, w, h * 0.28)
        cr.line_to(w, h)
        cr.line_to(0, h)
        cr.close_path()
        w1 = cairo.LinearGradient(0, 0, w, 0)
        w1.add_color_stop_rgba(0.0, 0.58, 0.92, 1.0, 0.18)
        w1.add_color_stop_rgba(0.5, 0.42, 0.88, 0.98, 0.30)
        w1.add_color_stop_rgba(1.0, 0.72, 0.96, 1.0, 0.20)
        cr.set_source(w1)
        cr.fill()
        cr.restore()

        # Flowing luminous specular ribbon 2
        cr.save()
        cr.move_to(0, h * 0.35)
        cr.curve_to(w * 0.30, h * 0.78, w * 0.68, -h * 0.10, w, h * 0.56)
        cr.set_line_width(2.0)
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.34)
        cr.stroke()
        cr.restore()

        # Top glass highlight bevel
        gloss = cairo.LinearGradient(0, 0, 0, h * 0.48)
        gloss.add_color_stop_rgba(0.0, 1.0, 1.0, 1.0, 0.34)
        gloss.add_color_stop_rgba(1.0, 1.0, 1.0, 1.0, 0.02)
        cr.rectangle(0, 0, w, h * 0.48)
        cr.set_source(gloss)
        cr.fill()

    area.set_draw_func(_draw)
    return area


def _hex_to_rgb(hex_color: str) -> tuple[float, float, float]:
    clean = hex_color.strip().lstrip("#")
    if len(clean) != 6:
        return (0.14, 0.42, 0.70)
    try:
        return (
            int(clean[0:2], 16) / 255.0,
            int(clean[2:4], 16) / 255.0,
            int(clean[4:6], 16) / 255.0,
        )
    except ValueError:
        return (0.14, 0.42, 0.70)


def make_glass_swatch_tile(hex_color: str) -> Gtk.DrawingArea:
    """Glossy 3D Windows 7 Aero Glass color swatch tile."""
    r, g, b = _hex_to_rgb(hex_color)
    da = Gtk.DrawingArea()
    da.set_content_width(48)
    da.set_content_height(30)
    da.set_halign(Gtk.Align.CENTER)
    da.set_valign(Gtk.Align.CENTER)

    def _draw(_a: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        # Base 4-stop glossy bevel gradient
        grad = cairo.LinearGradient(0, 0, 0, h)
        grad.add_color_stop_rgb(0.0, min(1.0, r + 0.38), min(1.0, g + 0.38), min(1.0, b + 0.38))
        grad.add_color_stop_rgb(0.46, min(1.0, r + 0.08), min(1.0, g + 0.08), min(1.0, b + 0.08))
        grad.add_color_stop_rgb(0.50, r * 0.72, g * 0.72, b * 0.72)
        grad.add_color_stop_rgb(1.0, min(1.0, r + 0.18), min(1.0, g + 0.18), min(1.0, b + 0.18))
        cr.rectangle(1, 1, w - 2, h - 2)
        cr.set_source(grad)
        cr.fill()

        # Signature Aero diagonal reflection streak
        cr.save()
        cr.move_to(w * 0.18, 1)
        cr.line_to(w * 0.48, 1)
        cr.line_to(w * 0.28, h - 1)
        cr.line_to(w * 0.04, h - 1)
        cr.close_path()
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.24)
        cr.fill()
        cr.restore()

        # Inner white specular highlight
        cr.rectangle(1.5, 1.5, w - 3, h - 3)
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.65)
        cr.set_line_width(1.0)
        cr.stroke()

        # Outer crisp border
        cr.rectangle(0.5, 0.5, w - 1, h - 1)
        cr.set_source_rgba(0.08, 0.16, 0.28, 0.72)
        cr.set_line_width(1.0)
        cr.stroke()

    da.set_draw_func(_draw)
    return da


def make_net_connector(connected: bool) -> Gtk.DrawingArea:
    """Horizontal glowing network link line between Win7 Network Map nodes."""
    da = Gtk.DrawingArea()
    da.set_content_width(72)
    da.set_content_height(36)
    da.set_hexpand(True)
    da.set_valign(Gtk.Align.CENTER)

    def _draw(_a: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        cy = h / 2.0
        if connected:
            cr.set_source_rgba(0.18, 0.64, 0.34, 0.26)
            cr.set_line_width(6.0)
            cr.move_to(4, cy)
            cr.line_to(w - 4, cy)
            cr.stroke()

            grad = cairo.LinearGradient(4, 0, w - 4, 0)
            grad.add_color_stop_rgb(0.0, 0.16, 0.58, 0.88)
            grad.add_color_stop_rgb(0.5, 0.16, 0.68, 0.36)
            grad.add_color_stop_rgb(1.0, 0.16, 0.58, 0.88)
            cr.set_source(grad)
            cr.set_line_width(2.4)
            cr.move_to(4, cy)
            cr.line_to(w - 4, cy)
            cr.stroke()
        else:
            cr.set_dash([5.0, 4.0])
            cr.set_source_rgba(0.56, 0.62, 0.70, 0.85)
            cr.set_line_width(2.0)
            cr.move_to(4, cy)
            cr.line_to(w - 4, cy)
            cr.stroke()
            cr.set_dash([])

            # Small red X badge in the middle
            cx = w / 2.0
            cr.arc(cx, cy, 8.5, 0, 2 * math.pi)
            cr.set_source_rgb(0.84, 0.22, 0.18)
            cr.fill()
            cr.set_source_rgb(1.0, 1.0, 1.0)
            cr.set_line_width(2.0)
            cr.move_to(cx - 3.5, cy - 3.5)
            cr.line_to(cx + 3.5, cy + 3.5)
            cr.move_to(cx + 3.5, cy - 3.5)
            cr.line_to(cx - 3.5, cy + 3.5)
            cr.stroke()

    da.set_draw_func(_draw)
    return da


def make_analog_clock_widget() -> Gtk.DrawingArea:
    """Authentic Windows 7 Control Panel porcelain-and-aqua analog clock face."""
    da = Gtk.DrawingArea()
    da.set_content_width(88)
    da.set_content_height(88)
    da.set_valign(Gtk.Align.CENTER)
    da.set_halign(Gtk.Align.CENTER)

    def _draw(_a: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        cx, cy = w / 2.0, h / 2.0
        radius = min(w, h) / 2.0 - 3.0

        # Outer aqua-silver rim
        rim = cairo.LinearGradient(0, 2, 0, h - 2)
        rim.add_color_stop_rgb(0.0, 0.76, 0.88, 0.98)
        rim.add_color_stop_rgb(0.5, 0.44, 0.64, 0.84)
        rim.add_color_stop_rgb(1.0, 0.68, 0.82, 0.94)
        cr.arc(cx, cy, radius, 0, 2 * math.pi)
        cr.set_source(rim)
        cr.fill()

        # Inner porcelain clock face
        face = cairo.RadialGradient(cx - 8, cy - 10, 4, cx, cy, radius - 4)
        face.add_color_stop_rgb(0.0, 1.0, 1.0, 1.0)
        face.add_color_stop_rgb(0.82, 0.94, 0.97, 1.0)
        face.add_color_stop_rgb(1.0, 0.82, 0.89, 0.96)
        cr.arc(cx, cy, radius - 4.0, 0, 2 * math.pi)
        cr.set_source(face)
        cr.fill()

        cr.arc(cx, cy, radius, 0, 2 * math.pi)
        cr.set_source_rgba(0.16, 0.36, 0.58, 0.78)
        cr.set_line_width(1.2)
        cr.stroke()

        # 12 hour markers
        for i in range(12):
            ang = i * (math.pi / 6.0) - math.pi / 2.0
            r_outer = radius - 7.0
            r_inner = radius - (13.0 if i % 3 == 0 else 10.0)
            cr.set_line_width(2.0 if i % 3 == 0 else 1.1)
            cr.set_source_rgb(0.16, 0.32, 0.50)
            cr.move_to(cx + math.cos(ang) * r_inner, cy + math.sin(ang) * r_inner)
            cr.line_to(cx + math.cos(ang) * r_outer, cy + math.sin(ang) * r_outer)
            cr.stroke()

        now = datetime.datetime.now()
        sec_ang = (now.second / 60.0) * 2 * math.pi - math.pi / 2.0
        min_ang = ((now.minute + now.second / 60.0) / 60.0) * 2 * math.pi - math.pi / 2.0
        hr_ang = (((now.hour % 12) + now.minute / 60.0) / 12.0) * 2 * math.pi - math.pi / 2.0

        # Hour hand
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.set_source_rgb(0.10, 0.22, 0.38)
        cr.set_line_width(3.0)
        cr.move_to(cx, cy)
        cr.line_to(cx + math.cos(hr_ang) * (radius * 0.48), cy + math.sin(hr_ang) * (radius * 0.48))
        cr.stroke()

        # Minute hand
        cr.set_source_rgb(0.12, 0.30, 0.50)
        cr.set_line_width(2.1)
        cr.move_to(cx, cy)
        cr.line_to(cx + math.cos(min_ang) * (radius * 0.68), cy + math.sin(min_ang) * (radius * 0.68))
        cr.stroke()

        # Second hand (Aero cyan-blue)
        cr.set_source_rgb(0.10, 0.54, 0.88)
        cr.set_line_width(1.2)
        cr.move_to(cx - math.cos(sec_ang) * 7.0, cy - math.sin(sec_ang) * 7.0)
        cr.line_to(cx + math.cos(sec_ang) * (radius * 0.74), cy + math.sin(sec_ang) * (radius * 0.74))
        cr.stroke()

        # Center jewel pivot
        cr.arc(cx, cy, 3.0, 0, 2 * math.pi)
        cr.set_source_rgb(0.10, 0.44, 0.78)
        cr.fill()

    da.set_draw_func(_draw)
    return da


# ---------------------------------------------------------------------------
# GObject Model Item for Programs & Features Gtk.ColumnView
# ---------------------------------------------------------------------------

class PackageItem(GObject.Object):
    __gtype_name__ = "Aero7ControlPanelPackageItem"

    def __init__(
        self,
        name: str,
        version: str,
        size_bytes: int,
        size_str: str,
        install_ts: int,
        install_date: str,
        summary: str,
        source: str,
    ) -> None:
        super().__init__()
        self.name = name
        self.version = version
        self.size_bytes = size_bytes
        self.size_str = size_str
        self.install_ts = install_ts
        self.install_date = install_date
        self.summary = summary
        self.source = source


# ---------------------------------------------------------------------------
# Main Aero7 Control Panel Window
# ---------------------------------------------------------------------------

class Aero7ControlPanelWindow(Gtk.ApplicationWindow):
    def __init__(
        self,
        app: Gtk.Application,
        initial_page: str = "home",
        initial_view: str = "category",
    ) -> None:
        ensure_aero7_css(Path(__file__).resolve().parent / "controlpanel.css")
        super().__init__(application=app)
        self.set_default_size(940, 640)
        self.set_size_request(720, 480)
        self.add_css_class("aero7-cp-window")

        self.gsettings = load_aero7_gsettings()
        self.session_gsettings = load_gnome_session_gsettings()
        self.i18n = BaseI18n(_ALL_STRINGS, self.gsettings)
        self._hw_timers: dict[str, int] = {}

        self.current_page: str = initial_page if initial_page in VALID_PAGES else "home"
        self.view_mode: str = initial_view if initial_view in VALID_VIEWS else "category"
        self.search_query: str = ""
        self.history: list[tuple[str, str]] = []
        self.history_idx: int = -1

        self._active_popover: Gtk.Popover | None = None
        self._syncing: bool = False
        self._lang_rebuild_pending: bool = False
        self._clock_timer_id: int = 0
        self._notice_timer_id: int = 0

        # Programs & Features async cache & models
        self._pkg_loaded: bool = False
        self._pkg_loading: bool = False
        self._pkg_raw_cache: list[dict[str, Any]] = []
        self._pkg_source_filter: str = "ALL"
        self._pkg_filter_text: str = ""
        self._pkg_store: Gio.ListStore | None = None
        self._pkg_filter: Gtk.CustomFilter | None = None
        self._pkg_selection: Gtk.SingleSelection | None = None

        # Live widget refs updated on ticks / GSettings / refresh
        self._clock_da: Gtk.DrawingArea | None = None
        self._clock_time_lbl: Gtk.Label | None = None
        self._clock_date_lbl: Gtk.Label | None = None
        self._pers_widgets: dict[str, Any] = {}
        self._reg_widgets: dict[str, Any] = {}
        self._prog_widgets: dict[str, Any] = {}

        self._build_chrome()
        self._build_pages()
        self._connect_gsettings_signals()
        self._install_shortcuts()

        self.connect("close-request", self._on_close_request)
        self.navigate(self.current_page, view_mode=self.view_mode, record_history=True)

    # ------------------------------------------------------------------
    # Data Definitions (Categories & Applets)
    # ------------------------------------------------------------------

    def _category_specs(self) -> list[dict[str, Any]]:
        t = self.i18n.t
        return [
            # Left column (rows 0..3)
            {
                "id": "cat_system",
                "col": 0,
                "row": 0,
                "title": t("cat.system"),
                "icon": "aero7-cp-security",
                "fallback": "preferences-system",
                "action": ("page", "system"),
                "keywords": "system security status cpu ram power task manager 系统 安全 电源 任务管理器",
                "tasks": [
                    (t("cat.system.info"), ("page", "system")),
                    (t("cat.system.power"), ("page", "power")),
                    (t("cat.system.taskmgr"), ("app", "taskmgr")),
                ],
            },
            {
                "id": "cat_network",
                "col": 0,
                "row": 1,
                "title": t("cat.network"),
                "icon": "aero7-cp-network",
                "fallback": "network-workgroup",
                "action": ("page", "network"),
                "keywords": "network internet wifi ethernet ip adapter sharing 网络 互联网 共享",
                "tasks": [
                    (t("cat.network.status"), ("page", "network")),
                    (t("cat.network.settings"), ("gcc", "network")),
                ],
            },
            {
                "id": "cat_hardware",
                "col": 0,
                "row": 2,
                "title": t("cat.hardware"),
                "icon": "aero7-cp-hardware",
                "fallback": "printer",
                "action": ("page", "sound"),
                "keywords": (
                    "hardware sound audio volume speaker mic pipewire aero7-sounds printer display "
                    "resolution scale dpi night light mouse pointer cursor keyboard "
                    "硬件 声音 音量 音效 扬声器 麦克风 打印机 显示 分辨率 缩放 夜间模式 鼠标 指针 光标 键盘 "
                    "硬體 音效 顯示 縮放 夜燈 滑鼠 指標 "
                    "ハードウェア サウンド 音量 ディスプレイ 解像度 夜間モード マウス ポインター カーソル "
                    "하드웨어 소리 볼륨 디스플레이 해상도 야간 모드 마우스 포인터 커서"
                ),
                "tasks": [
                    (t("cat.hardware.printers"), ("gcc", "printers")),
                    (t("cat.hardware.sound"), ("page", "sound")),
                    (t("cat.hardware.display"), ("page", "display")),
                    (t("cat.hardware.mouse"), ("page", "mouse")),
                ],
            },
            {
                "id": "cat_programs",
                "col": 0,
                "row": 3,
                "title": t("cat.programs"),
                "icon": "aero7-cp-programs",
                "fallback": "system-software-install",
                "action": ("page", "programs"),
                "keywords": (
                    "programs uninstall software rpm flatpak packages gadgets default programs mime "
                    "file association browser editor photo video audio potplayer "
                    "程序 卸载 软件 桌面小工具 默认程序 文件关联 浏览器 播放器 "
                    "程式集 預設程式 檔案關聯 "
                    "プログラム 既定のプログラム 関連付け "
                    "프로그램 기본 프로그램 연결"
                ),
                "tasks": [
                    (t("cat.programs.uninstall"), ("page", "programs")),
                    (t("cat.programs.defaults"), ("page", "default_programs")),
                    (t("cat.programs.gadgets"), ("app", "gadgets")),
                ],
            },
            # Right column (rows 0..3)
            {
                "id": "cat_users",
                "col": 1,
                "row": 0,
                "title": t("cat.users"),
                "icon": "aero7-cp-users",
                "fallback": "system-users",
                "action": ("page", "users"),
                "keywords": "users account password admin group family safety 用户 账户 密码 管理员",
                "tasks": [
                    (t("cat.users.manage"), ("page", "users")),
                ],
            },
            {
                "id": "cat_appearance",
                "col": 1,
                "row": 1,
                "title": t("cat.appearance"),
                "icon": "aero7-cp-appearance",
                "fallback": "preferences-desktop-wallpaper",
                "action": ("page", "personalization"),
                "keywords": "appearance personalization theme aero glass color blur opacity wallpaper gadgets 外观 个性化 玻璃 颜色 透明度 主题 小工具",
                "tasks": [
                    (t("cat.appearance.glass"), ("page", "personalization")),
                    (t("cat.appearance.prefs"), ("app", "aero7-prefs")),
                    (t("cat.appearance.gadgets"), ("app", "gadgets")),
                ],
            },
            {
                "id": "cat_clock",
                "col": 1,
                "row": 2,
                "title": t("cat.clock"),
                "icon": "aero7-cp-clock",
                "fallback": "preferences-system",
                "action": ("page", "region"),
                "keywords": "clock language region date time timezone locale ntp 时钟 语言 区域 日期 时间 时区",
                "tasks": [
                    (t("cat.clock.lang"), ("page", "region")),
                    (t("cat.clock.time"), ("page", "region")),
                ],
            },
            {
                "id": "cat_ease",
                "col": 1,
                "row": 3,
                "title": t("cat.ease"),
                "icon": "aero7-cp-ease",
                "fallback": "dialog-information",
                "action": ("gcc", "universal-access"),
                "keywords": "ease access accessibility universal contrast screen reader 轻松访问 辅助功能 无障碍",
                "tasks": [
                    (t("cat.ease.a11y"), ("gcc", "universal-access")),
                ],
            },
        ]

    def _applet_specs(self) -> list[dict[str, Any]]:
        t = self.i18n.t
        return [
            {"id": "system", "title": t("app.system"), "icon": "aero7-cp-system", "fallback": "computer", "action": ("page", "system"), "kw": "system cpu ram os kernel info 系统 信息"},
            {"id": "personalization", "title": t("app.personalization"), "icon": "aero7-cp-personalization", "fallback": "preferences-desktop-wallpaper", "action": ("page", "personalization"), "kw": "personalization aero glass theme color blur 外观 个性化 主题"},
            {"id": "programs", "title": t("app.programs"), "icon": "aero7-cp-programs", "fallback": "system-software-install", "action": ("page", "programs"), "kw": "programs features rpm flatpak uninstall 程序 软件 卸载"},
            {"id": "network", "title": t("app.network"), "icon": "aero7-cp-network", "fallback": "network-workgroup", "action": ("page", "network"), "kw": "network sharing internet ip mac wifi 网络 共享"},
            {"id": "power", "title": t("app.power"), "icon": "aero7-cp-power", "fallback": "preferences-system", "action": ("page", "power"), "kw": "power battery sleep idle balanced 电源 节能 性能"},
            {"id": "region", "title": t("app.region"), "icon": "aero7-cp-clock", "fallback": "web-browser", "action": ("page", "region"), "kw": "region language clock time timezone 区域 语言 时钟"},
            {"id": "users", "title": t("app.users"), "icon": "aero7-cp-users", "fallback": "system-users", "action": ("page", "users"), "kw": "users account admin password 用户 账户"},
            {"id": "gadgets", "title": t("app.gadgets"), "icon": "aero7-gadgets", "fallback": "preferences-desktop-wallpaper", "action": ("app", "gadgets"), "kw": "gadgets widgets desktop 桌面小工具"},
            {"id": "taskmgr", "title": t("app.taskmgr"), "icon": "utilities-system-monitor", "fallback": "preferences-system", "action": ("app", "taskmgr"), "kw": "task manager monitor processes cpu 任务管理器"},
            {"id": "explorer", "title": t("app.explorer"), "icon": "system-file-manager", "fallback": "folder", "action": ("app", "explorer"), "kw": "explorer files folder 文件资源管理器"},
            {"id": "sound", "title": t("app.sound"), "icon": "aero7-cp-sound", "fallback": "audio-x-generic", "action": ("page", "sound"), "kw": "sound audio volume mute speaker mic pipewire wpctl pactl event scheme aero7-sounds 声音 音量 静音 音效 扬声器 麦克风 音效 サウンド 音量 소리 볼륨"},
            {"id": "display", "title": t("app.display"), "icon": "aero7-cp-display", "fallback": "preferences-desktop-wallpaper", "action": ("page", "display"), "kw": "display monitor screen resolution scale dpi text scaling night light 显示 分辨率 缩放 夜间模式 顯示 解析度 夜燈 ディスプレイ 解像度 夜間モード 디스플레이 해상도 야간 모드"},
            {"id": "mouse", "title": t("app.mouse"), "icon": "aero7-cp-mouse", "fallback": "preferences-system", "action": ("page", "mouse"), "kw": "mouse pointer cursor theme size speed natural scroll left handed keyboard aero7-cursors adwaita 鼠标 指针 光标 速度 自然滚动 左手 键盘 滑鼠 指標 マウス ポインター カーソル 마우스 포인터 커서"},
            {"id": "default_programs", "title": t("app.default_programs"), "icon": "aero7-cp-defaults", "fallback": "system-software-install", "action": ("page", "default_programs"), "kw": "default programs mime file association browser file manager editor photo video audio potplayer explorer notepad 默认程序 文件关联 浏览器 编辑器 图片 视频 音频 預設程式 既定のプログラム 기본 프로그램"},
            {"id": "printers", "title": t("app.printers"), "icon": "aero7-cp-printers", "fallback": "printer", "action": ("gcc", "printers"), "kw": "printer devices scan 打印机 设备"},
            {"id": "bluetooth", "title": t("app.bluetooth"), "icon": "aero7-cp-bluetooth", "fallback": "network-workgroup", "action": ("gcc", "bluetooth"), "kw": "bluetooth wireless devices 蓝牙"},
            {"id": "privacy", "title": t("app.privacy"), "icon": "aero7-cp-privacy", "fallback": "dialog-information", "action": ("gcc", "privacy"), "kw": "privacy security lock screen 隐私 安全"},
        ]

    # ------------------------------------------------------------------
    # Top 60px Aero7 Glass Chrome (1:1 Pixel Match to Aero7 Explorer)
    # ------------------------------------------------------------------

    def _build_chrome(self) -> None:
        self.titlebar_handle = Gtk.WindowHandle()
        self.titlebar_handle.add_css_class("aero7-titlebar")

        title_overlay = Gtk.Overlay()
        self.titlebar_handle.set_child(title_overlay)

        # Bottom-aligned Navigation Row: [←][→][▾]  [Crystal Breadcrumb Bar]  [Crystal Search Box]
        nav_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        nav_row.add_css_class("aero7-nav-row")
        nav_row.set_hexpand(True)
        nav_row.set_valign(Gtk.Align.END)
        title_overlay.set_child(nav_row)

        # Fused Windows 7 ExplorerFrame Back / Forward Orbs + Peanut Glass Capsule + History Dropdown
        self.nav_bar = Win7NavBar(
            on_back=self.go_back,
            on_forward=self.go_forward,
            on_history=self._show_history_popover,
        )
        self.btn_back = self.nav_bar.btn_back
        self.btn_forward = self.nav_bar.btn_forward
        self.btn_history = self.nav_bar.btn_history
        nav_row.append(self.nav_bar)

        # Recessed Translucent Crystal-White Breadcrumb Address Bar
        self.addr_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        self.addr_box.add_css_class("aero7-address-box")
        self.addr_box.set_hexpand(True)
        self.addr_box.set_valign(Gtk.Align.CENTER)

        self.addr_icon = make_color_icon("preferences-system", 16, "aero7-address-icon")
        self.addr_box.append(self.addr_icon)

        self.crumb_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        self.crumb_box.set_hexpand(True)
        self.addr_box.append(self.crumb_box)

        self.btn_refresh = Gtk.Button()
        self.btn_refresh.add_css_class("aero7-addr-action")
        self.btn_refresh.set_child(Gtk.Image.new_from_icon_name("view-refresh-symbolic"))
        self.btn_refresh.connect("clicked", lambda _b: self.refresh_current_page())
        self.addr_box.append(self.btn_refresh)
        nav_row.append(self.addr_box)

        # Side-by-Side Recessed Crystal-White Live Search Box
        search_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        search_box.add_css_class("aero7-search-box")
        search_box.set_valign(Gtk.Align.CENTER)

        self.search_entry = Gtk.Entry()
        self.search_entry.add_css_class("aero7-search-entry")
        self.search_entry.set_hexpand(True)
        self.search_entry.set_width_chars(19)
        self.search_entry.connect("changed", self._on_search_changed)
        search_box.append(self.search_entry)

        self.btn_search_icon = Gtk.Button()
        self.btn_search_icon.add_css_class("aero7-search-icon-btn")
        self.btn_search_icon.set_child(Gtk.Image.new_from_icon_name("edit-find-symbolic"))
        self.btn_search_icon.connect("clicked", self._on_search_icon_clicked)
        search_box.append(self.btn_search_icon)
        nav_row.append(search_box)

        # Flush-top Zero-Gap Win7 Crystal Caption Capsule (— □ ×) at y=0 top-right
        caption_wrap = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        caption_wrap.add_css_class("aero7-caption-wrap")
        caption_wrap.set_halign(Gtk.Align.END)
        caption_wrap.set_valign(Gtk.Align.START)
        self.win_controls = Gtk.WindowControls(side=Gtk.PackType.END)
        caption_wrap.append(self.win_controls)
        title_overlay.add_overlay(caption_wrap)

        self.set_titlebar(self.titlebar_handle)

        # Etched Double-Bevel Pure-White Client Interior
        self.client_frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.client_frame.add_css_class("aero7-client-frame")
        self.client_frame.set_hexpand(True)
        self.client_frame.set_vexpand(True)
        self.set_child(self.client_frame)

        # Optional transient inline notice banner (e.g., if external helper missing)
        self.notice_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.notice_bar.add_css_class("cp-notice-bar")
        self.notice_bar.set_visible(False)
        self.notice_label = Gtk.Label(xalign=0.0)
        self.notice_label.set_hexpand(True)
        self.notice_label.set_wrap(True)
        self.notice_bar.append(self.notice_label)
        notice_close = Gtk.Button()
        notice_close.add_css_class("aero7-search-icon-btn")
        notice_close.set_child(Gtk.Image.new_from_icon_name("window-close-symbolic"))
        notice_close.connect("clicked", lambda _b: self.notice_bar.set_visible(False))
        self.notice_bar.append(notice_close)
        self.client_frame.append(self.notice_bar)

        # Main Page Stack
        self.page_stack = Gtk.Stack()
        self.page_stack.set_transition_type(Gtk.StackTransitionType.NONE)
        self.page_stack.set_hexpand(True)
        self.page_stack.set_vexpand(True)
        self.client_frame.append(self.page_stack)

    # ------------------------------------------------------------------
    # Popover & Action Dispatch
    # ------------------------------------------------------------------

    def _make_popover(self, parent: Gtk.Widget) -> Gtk.Popover:
        self._close_popover()
        pop = Gtk.Popover()
        pop.add_css_class("aero7-popover")
        pop.set_has_arrow(False)
        pop.set_parent(parent)
        self._active_popover = pop
        return pop

    def _close_popover(self) -> None:
        if self._active_popover is not None:
            try:
                self._active_popover.popdown()
                self._active_popover.unparent()
            except Exception:
                pass
            self._active_popover = None

    def _add_popover_row(
        self,
        box: Gtk.Box,
        label: str,
        callback: Callable[[], Any],
        pop: Gtk.Popover,
        active: bool = False,
        checked: bool | None = None,
    ) -> None:
        btn = Gtk.Button()
        btn.add_css_class("aero7-menu-row")
        if active:
            btn.add_css_class("active-mode")
        prefix = "● " if checked is True else ("   " if checked is False else "")
        lbl = Gtk.Label(label=f"{prefix}{label}", xalign=0.0)
        btn.set_child(lbl)
        btn.connect("clicked", lambda _b: (pop.popdown(), callback()))
        box.append(btn)

    def _show_notice(self, message: str) -> None:
        self.notice_label.set_text(message)
        self.notice_bar.set_visible(True)
        if self._notice_timer_id:
            GLib.source_remove(self._notice_timer_id)
        self._notice_timer_id = GLib.timeout_add_seconds(6, self._hide_notice_timeout)

    def _hide_notice_timeout(self) -> bool:
        self._notice_timer_id = 0
        self.notice_bar.set_visible(False)
        return False

    def _dispatch_action(self, action: tuple[str, str]) -> None:
        kind, target = action
        if kind == "page":
            self.navigate(target, record_history=True)
            return
        if kind == "gcc":
            ok, cmd = spawn_detached(("gnome-control-center",), (target,))
            if not ok:
                self._show_notice(self.i18n.t("notice.launch_missing", cmd=cmd))
            return
        if kind == "app":
            app_map: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
                "taskmgr": (
                    ("~/.local/bin/aero7-taskmgr", "aero7-taskmgr", "gnome-system-monitor"),
                    (),
                ),
                "explorer": (
                    ("~/.local/bin/aero7-explorer", "aero7-explorer", "nautilus"),
                    (),
                ),
                "explorer-home": (
                    ("~/.local/bin/aero7-explorer", "aero7-explorer", "nautilus"),
                    (str(Path.home()),),
                ),
                "gadgets": (
                    ("~/.local/bin/aero7-gadgets", "aero7-gadgets"),
                    (),
                ),
                "aero7-prefs": (
                    ("gnome-extensions",),
                    ("prefs", "aero7-glass@aero7-theme"),
                ),
            }
            cands, args = app_map.get(target, ((target,), ()))
            ok, cmd = spawn_detached(cands, args)
            if not ok:
                self._show_notice(self.i18n.t("notice.launch_missing", cmd=cmd))

    # ------------------------------------------------------------------
    # Navigation, History & Breadcrumb Bar
    # ------------------------------------------------------------------

    def _page_title(self, page_id: str) -> str:
        mapping = {
            "home": "app.title",
            "system": "app.system",
            "personalization": "app.personalization",
            "programs": "app.programs",
            "network": "app.network",
            "power": "app.power",
            "region": "app.region",
            "users": "app.users",
            "sound": "app.sound",
            "display": "app.display",
            "mouse": "app.mouse",
            "default_programs": "app.default_programs",
        }
        return self.i18n.t(mapping.get(page_id, "app.title"))

    def _page_icon(self, page_id: str) -> str:
        mapping = {
            "home": "preferences-system",
            "system": "computer",
            "personalization": "preferences-desktop-wallpaper",
            "programs": "system-software-install",
            "network": "network-workgroup",
            "power": "preferences-system",
            "region": "web-browser",
            "users": "system-users",
            "sound": "audio-x-generic",
            "display": "preferences-desktop-wallpaper",
            "mouse": "preferences-system",
            "default_programs": "system-software-install",
        }
        return mapping.get(page_id, "preferences-system")

    def navigate(
        self,
        page_id: str,
        view_mode: str | None = None,
        record_history: bool = True,
    ) -> None:
        if page_id not in VALID_PAGES:
            page_id = "home"
        if view_mode in VALID_VIEWS:
            self.view_mode = view_mode

        prev_page = self.current_page
        self.current_page = page_id

        # Clear top search when leaving Home search results to a sub-page
        if prev_page == "home" and page_id != "home" and self.search_query:
            self._syncing = True
            self.search_query = ""
            self.search_entry.set_text("")
            self._syncing = False

        if record_history:
            entry = (page_id, self.view_mode)
            if self.history_idx < 0 or self.history[self.history_idx] != entry:
                self.history = self.history[: self.history_idx + 1]
                self.history.append(entry)
                if len(self.history) > 40:
                    self.history = self.history[-40:]
                self.history_idx = len(self.history) - 1

        self._update_nav_buttons()
        self._rebuild_breadcrumbs()
        self._update_search_chrome()

        # Refresh dynamic content on target page
        if page_id == "home":
            self._render_home_content()
        elif page_id == "system":
            self._rebuild_system_page()
        elif page_id == "personalization":
            self._sync_personalization_from_gsettings()
        elif page_id == "programs":
            if not self._pkg_loaded and not self._pkg_loading:
                self._load_packages_async()
        elif page_id == "network":
            self._rebuild_network_page()
        elif page_id == "power":
            self._rebuild_power_page()
        elif page_id == "region":
            self._rebuild_region_page()
        elif page_id == "users":
            self._rebuild_users_page()
        elif page_id == "sound":
            rebuild_sound_page(self)
        elif page_id == "display":
            rebuild_display_page(self)
        elif page_id == "mouse":
            rebuild_mouse_page(self)
        elif page_id == "default_programs":
            rebuild_default_programs_page(self)

        self.page_stack.set_visible_child_name(page_id)

        title = self._page_title(page_id)
        if page_id != "home":
            self.set_title(f"{title} - {self.i18n.t('app.title')}")
        else:
            self.set_title(title)

        icon_name = self._page_icon(page_id)
        self.addr_icon.set_from_icon_name(icon_name)

        # Manage 1s ticking clock only while on Region page
        self._ensure_clock_timer(page_id == "region")

    def go_back(self) -> None:
        if self.history_idx > 0:
            self.history_idx -= 1
            page_id, view_mode = self.history[self.history_idx]
            self.navigate(page_id, view_mode=view_mode, record_history=False)

    def go_forward(self) -> None:
        if self.history_idx + 1 < len(self.history):
            self.history_idx += 1
            page_id, view_mode = self.history[self.history_idx]
            self.navigate(page_id, view_mode=view_mode, record_history=False)

    def refresh_current_page(self) -> None:
        if self.current_page == "programs":
            self._pkg_loaded = False
            self._load_packages_async()
        else:
            self.navigate(self.current_page, view_mode=self.view_mode, record_history=False)

    def _update_nav_buttons(self) -> None:
        self.btn_back.set_sensitive(self.history_idx > 0)
        self.btn_forward.set_sensitive(self.history_idx + 1 < len(self.history))
        self.btn_history.set_sensitive(len(self.history) > 1)
        self.btn_back.set_tooltip_text(self.i18n.t("nav.back"))
        self.btn_forward.set_tooltip_text(self.i18n.t("nav.forward"))
        self.btn_history.set_tooltip_text(self.i18n.t("nav.recent"))
        self.btn_refresh.set_tooltip_text(self.i18n.t("nav.refresh"))

    def _show_history_popover(self, btn: Gtk.Button) -> None:
        pop = self._make_popover(btn)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        if not self.history:
            lbl = Gtk.Label(label=self.i18n.t("nav.no_history"))
            lbl.set_margin_top(4)
            lbl.set_margin_bottom(4)
            lbl.set_margin_start(8)
            lbl.set_margin_end(8)
            box.append(lbl)
        else:
            for idx in range(len(self.history) - 1, -1, -1):
                pg, vm = self.history[idx]
                lbl_txt = self._page_title(pg)
                if pg == "home" and vm != "category":
                    lbl_txt = f"{lbl_txt} ({self.i18n.t('crumb.all_items')})"

                def _jump(i: int = idx, p: str = pg, v: str = vm) -> None:
                    self.history_idx = i
                    self.navigate(p, view_mode=v, record_history=False)

                self._add_popover_row(
                    box,
                    lbl_txt,
                    _jump,
                    pop,
                    active=(idx == self.history_idx),
                    checked=(idx == self.history_idx),
                )
        pop.set_child(box)
        self.nav_bar.set_history_open(True)
        pop.connect("closed", lambda _p: self.nav_bar.set_history_open(False))
        pop.popup()

    def _show_crumb_pages_popover(self, btn: Gtk.Button) -> None:
        pop = self._make_popover(btn)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        items = [
            ("home", "category", self.i18n.t("sidebar.home")),
            ("home", "large", self.i18n.t("crumb.all_items")),
            ("system", None, self.i18n.t("app.system")),
            ("personalization", None, self.i18n.t("app.personalization")),
            ("programs", None, self.i18n.t("app.programs")),
            ("network", None, self.i18n.t("app.network")),
            ("power", None, self.i18n.t("app.power")),
            ("region", None, self.i18n.t("app.region")),
            ("users", None, self.i18n.t("app.users")),
            ("sound", None, self.i18n.t("app.sound")),
            ("display", None, self.i18n.t("app.display")),
            ("mouse", None, self.i18n.t("app.mouse")),
            ("default_programs", None, self.i18n.t("app.default_programs")),
        ]
        for pg, vm, label in items:
            is_cur = (pg == self.current_page) and (vm is None or vm == self.view_mode)
            self._add_popover_row(
                box,
                label,
                lambda p=pg, v=vm: self.navigate(p, view_mode=v, record_history=True),
                pop,
                active=is_cur,
            )
        pop.set_child(box)
        self.nav_bar.set_history_open(True)
        pop.connect("closed", lambda _p: self.nav_bar.set_history_open(False))
        pop.popup()

    def _rebuild_breadcrumbs(self) -> None:
        clear_box(self.crumb_box)

        def _add_crumb(text: str, on_click: Callable[[], Any], current: bool = False) -> None:
            b = Gtk.Button(label=text)
            b.add_css_class("aero7-crumb-btn")
            if current:
                b.add_css_class("current")
            b.connect("clicked", lambda _b: on_click())
            self.crumb_box.append(b)

        def _add_chev() -> None:
            c = Gtk.Button(label="▸")
            c.add_css_class("aero7-crumb-chev")
            c.connect("clicked", self._show_crumb_pages_popover)
            self.crumb_box.append(c)

        is_root_cat = (
            self.current_page == "home"
            and self.view_mode == "category"
            and not self.search_query
        )
        _add_crumb(
            self.i18n.t("crumb.root"),
            lambda: self._go_home_clear("category"),
            current=is_root_cat,
        )
        _add_chev()

        if self.current_page == "home" and self.search_query:
            _add_crumb(
                self.i18n.t("crumb.search"),
                lambda: None,
                current=True,
            )
        elif self.current_page == "home" and self.view_mode != "category":
            _add_crumb(
                self.i18n.t("crumb.all_items"),
                lambda: self._go_home_clear(self.view_mode),
                current=True,
            )
            _add_chev()
        elif self.current_page != "home":
            _add_crumb(
                self.i18n.t("crumb.all_items"),
                lambda: self._go_home_clear("large"),
                current=False,
            )
            _add_chev()
            _add_crumb(
                self._page_title(self.current_page),
                lambda: self.refresh_current_page(),
                current=True,
            )

    def _go_home_clear(self, view_mode: str) -> None:
        if self.search_query:
            self._syncing = True
            self.search_query = ""
            self.search_entry.set_text("")
            self._syncing = False
        self.navigate("home", view_mode=view_mode, record_history=True)

    # ------------------------------------------------------------------
    # Live Search Box
    # ------------------------------------------------------------------

    def _update_search_chrome(self) -> None:
        if self.current_page == "programs":
            self.search_entry.set_placeholder_text(self.i18n.t("search.placeholder_programs"))
        else:
            self.search_entry.set_placeholder_text(self.i18n.t("search.placeholder"))

        has_text = bool(self.search_entry.get_text().strip())
        if has_text:
            self.btn_search_icon.set_child(Gtk.Image.new_from_icon_name("window-close-symbolic"))
            self.btn_search_icon.set_tooltip_text(self.i18n.t("search.clear"))
        else:
            self.btn_search_icon.set_child(Gtk.Image.new_from_icon_name("edit-find-symbolic"))
            self.btn_search_icon.set_tooltip_text(self.i18n.t("search.placeholder"))

    def _on_search_changed(self, entry: Gtk.Entry) -> None:
        if self._syncing:
            return
        q = entry.get_text().strip()
        self._update_search_chrome()

        if self.current_page == "programs":
            self._pkg_filter_text = q
            inline = self._prog_widgets.get("filter_entry")
            if inline is not None and inline.get_text().strip() != q:
                self._syncing = True
                inline.set_text(q)
                self._syncing = False
            self._apply_program_filter()
            return

        self.search_query = q
        if q and self.current_page != "home":
            self.current_page = "home"
            self.page_stack.set_visible_child_name("home")
            self.addr_icon.set_from_icon_name("preferences-system")
            self._ensure_clock_timer(False)
        self._rebuild_breadcrumbs()
        self._render_home_content()

    def _on_search_icon_clicked(self, _btn: Gtk.Button) -> None:
        if self.search_entry.get_text():
            self.search_entry.set_text("")
        else:
            self.search_entry.grab_focus()

    # ------------------------------------------------------------------
    # Reusable Sub-Page Builders (Sidebar + White Content + Blue Rules)
    # ------------------------------------------------------------------

    def _make_section_header(self, title: str) -> Gtk.Box:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        row.add_css_class("cp-section-header")
        row.set_hexpand(True)
        lbl = Gtk.Label(label=title, xalign=0.0)
        lbl.add_css_class("cp-section-title")
        row.append(lbl)
        rule = Gtk.Box()
        rule.add_css_class("cp-section-rule")
        rule.set_hexpand(True)
        rule.set_valign(Gtk.Align.CENTER)
        row.append(rule)
        return row

    def _make_kv_row(self, key_text: str, val_text: str, strong: bool = False) -> Gtk.Box:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        row.set_margin_top(2)
        row.set_margin_bottom(2)
        kl = Gtk.Label(label=key_text, xalign=0.0)
        kl.add_css_class("cp-field-key")
        kl.set_valign(Gtk.Align.START)
        row.append(kl)

        vl = Gtk.Label(label=val_text, xalign=0.0)
        vl.add_css_class("cp-field-val-strong" if strong else "cp-field-val")
        vl.set_wrap(True)
        vl.set_selectable(True)
        vl.set_hexpand(True)
        row.append(vl)
        return row

    def _make_sidebar(
        self,
        active_page: str,
        primary_links: list[tuple[str, Callable[[], Any], bool]],
        see_also_links: list[tuple[str, Callable[[], Any]]],
    ) -> Gtk.Box:
        sb = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        sb.add_css_class("cp-sidebar")
        sb.set_vexpand(True)

        home_btn = Gtk.Button()
        home_btn.add_css_class("cp-sidebar-link")
        home_btn.add_css_class("home-link")
        home_btn.set_cursor_from_name("pointer")
        hl = Gtk.Label(label=self.i18n.t("sidebar.home"), xalign=0.0)
        hl.set_wrap(True)
        home_btn.set_child(hl)
        home_btn.connect("clicked", lambda _b: self._go_home_clear("category"))
        sb.append(home_btn)

        sep1 = Gtk.Box()
        sep1.add_css_class("cp-sidebar-sep")
        sb.append(sep1)

        for label, cb, is_active in primary_links:
            b = Gtk.Button()
            b.add_css_class("cp-sidebar-link")
            if is_active:
                b.add_css_class("active-link")
            b.set_cursor_from_name("pointer")
            lbl = Gtk.Label(label=label, xalign=0.0)
            lbl.set_wrap(True)
            b.set_child(lbl)
            b.connect("clicked", lambda _b, fn=cb: fn())
            sb.append(b)

        spacer = Gtk.Box()
        spacer.set_vexpand(True)
        sb.append(spacer)

        if see_also_links:
            sep2 = Gtk.Box()
            sep2.add_css_class("cp-sidebar-sep")
            sb.append(sep2)

            sa_hdr = Gtk.Label(label=self.i18n.t("sidebar.see_also"), xalign=0.0)
            sa_hdr.add_css_class("cp-sidebar-section")
            sb.append(sa_hdr)

            for label, cb in see_also_links:
                b = Gtk.Button()
                b.add_css_class("cp-sidebar-link")
                b.set_cursor_from_name("pointer")
                lbl = Gtk.Label(label=label, xalign=0.0)
                lbl.set_wrap(True)
                b.set_child(lbl)
                b.connect("clicked", lambda _b, fn=cb: fn())
                sb.append(b)

        return sb

    def _make_subpage_shell(
        self,
        active_page: str,
        primary_links: list[tuple[str, Callable[[], Any], bool]],
        see_also_links: list[tuple[str, Callable[[], Any]]],
        scrollable: bool = True,
    ) -> tuple[Gtk.Box, Gtk.Box]:
        root = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        root.set_hexpand(True)
        root.set_vexpand(True)

        sb = self._make_sidebar(active_page, primary_links, see_also_links)
        root.append(sb)

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        content.add_css_class("cp-content-pane")
        content.set_hexpand(True)
        content.set_vexpand(True)

        if scrollable:
            sw = Gtk.ScrolledWindow()
            sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
            sw.set_hexpand(True)
            sw.set_vexpand(True)
            sw.set_child(content)
            root.append(sw)
        else:
            root.append(content)

        return root, content

    # ------------------------------------------------------------------
    # Build All 8 Pages inside Gtk.Stack
    # ------------------------------------------------------------------

    def _build_pages(self) -> None:
        self._page_containers: dict[str, Gtk.Box] = {}
        for page_id in VALID_PAGES:
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
            box.set_hexpand(True)
            box.set_vexpand(True)
            self._page_containers[page_id] = box
            self.page_stack.add_named(box, page_id)

        self._render_home_content()
        self._rebuild_system_page()
        self._rebuild_personalization_page()
        self._rebuild_programs_page()
        self._rebuild_network_page()
        self._rebuild_power_page()
        self._rebuild_region_page()
        self._rebuild_users_page()

    # ------------------------------------------------------------------
    # Page 0: Control Panel Home (Category / Large Icons / Small Icons / Search)
    # ------------------------------------------------------------------

    def _render_home_content(self) -> None:
        container = self._page_containers["home"]
        clear_box(container)

        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        sw.set_hexpand(True)
        sw.set_vexpand(True)
        container.append(sw)

        canvas = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        canvas.add_css_class("cp-home-canvas")
        canvas.set_hexpand(True)
        canvas.set_vexpand(True)
        sw.set_child(canvas)

        # Header Row: Title + Right-Aligned View-By Dropdown
        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        header.set_hexpand(True)
        canvas.append(header)

        if self.search_query:
            heading = Gtk.Label(
                label=self.i18n.t("search.heading", q=self.search_query),
                xalign=0.0,
            )
            heading.add_css_class("cp-home-heading")
            heading.set_hexpand(True)
            header.append(heading)

            clear_btn = Gtk.Button(label=self.i18n.t("search.back_home"))
            clear_btn.add_css_class("cp-task-link")
            clear_btn.set_cursor_from_name("pointer")
            clear_btn.connect("clicked", lambda _b: self._go_home_clear(self.view_mode))
            header.append(clear_btn)

            self._populate_search_results(canvas, self.search_query)
            return

        heading = Gtk.Label(label=self.i18n.t("home.heading"), xalign=0.0)
        heading.add_css_class("cp-home-heading")
        heading.set_hexpand(True)
        header.append(heading)

        vb_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        vb_box.set_valign(Gtk.Align.CENTER)
        vb_lbl = Gtk.Label(label=self.i18n.t("home.view_by"))
        vb_lbl.add_css_class("cp-viewby-label")
        vb_box.append(vb_lbl)

        view_names = {
            "category": self.i18n.t("view.category"),
            "large": self.i18n.t("view.large"),
            "small": self.i18n.t("view.small"),
        }
        vb_btn = Gtk.Button(label=f"{view_names.get(self.view_mode, '')} ▾")
        vb_btn.add_css_class("cp-viewby-btn")
        vb_btn.set_cursor_from_name("pointer")
        vb_btn.connect("clicked", self._show_viewby_popover)
        vb_box.append(vb_btn)
        header.append(vb_box)

        if self.view_mode == "category":
            self._populate_category_grid(canvas)
        else:
            self._populate_applet_flow(canvas, small=(self.view_mode == "small"))

    def _show_viewby_popover(self, btn: Gtk.Button) -> None:
        pop = self._make_popover(btn)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        for mode, key in (("category", "view.category"), ("large", "view.large"), ("small", "view.small")):
            self._add_popover_row(
                box,
                self.i18n.t(key),
                lambda m=mode: self.navigate("home", view_mode=m, record_history=True),
                pop,
                active=(self.view_mode == mode),
                checked=(self.view_mode == mode),
            )
        pop.set_child(box)
        self.nav_bar.set_history_open(True)
        pop.connect("closed", lambda _p: self.nav_bar.set_history_open(False))
        pop.popup()

    def _populate_category_grid(self, parent: Gtk.Box) -> None:
        grid = Gtk.Grid()
        grid.set_column_homogeneous(True)
        grid.set_column_spacing(36)
        grid.set_row_spacing(22)
        grid.set_hexpand(True)
        parent.append(grid)

        for cat in self._category_specs():
            card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
            card.add_css_class("cp-cat-card")
            card.set_valign(Gtk.Align.START)

            icon_btn = Gtk.Button()
            icon_btn.add_css_class("cp-task-link")
            icon_btn.set_valign(Gtk.Align.START)
            icon_btn.set_cursor_from_name("pointer")
            icon_btn.set_child(make_color_icon(cat["icon"], 48, "cp-cat-icon", fallback=cat["fallback"]))
            icon_btn.connect("clicked", lambda _b, a=cat["action"]: self._dispatch_action(a))
            card.append(icon_btn)

            text_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            text_col.set_hexpand(True)
            card.append(text_col)

            title_btn = Gtk.Button()
            title_btn.add_css_class("cp-cat-title-btn")
            title_btn.set_halign(Gtk.Align.START)
            title_btn.set_cursor_from_name("pointer")
            tlbl = Gtk.Label(label=cat["title"], xalign=0.0)
            tlbl.set_wrap(True)
            title_btn.set_child(tlbl)
            title_btn.connect("clicked", lambda _b, a=cat["action"]: self._dispatch_action(a))
            text_col.append(title_btn)

            for task_label, task_action in cat["tasks"]:
                tbtn = Gtk.Button()
                tbtn.add_css_class("cp-task-link")
                tbtn.set_halign(Gtk.Align.START)
                tbtn.set_cursor_from_name("pointer")
                lbl = Gtk.Label(label=task_label, xalign=0.0)
                lbl.set_wrap(True)
                tbtn.set_child(lbl)
                tbtn.connect("clicked", lambda _b, a=task_action: self._dispatch_action(a))
                text_col.append(tbtn)

            grid.attach(card, cat["col"], cat["row"], 1, 1)

    def _populate_applet_flow(self, parent: Gtk.Box, small: bool = False) -> None:
        flow = Gtk.FlowBox()
        flow.set_selection_mode(Gtk.SelectionMode.NONE)
        flow.set_homogeneous(True)
        flow.set_column_spacing(12 if small else 16)
        flow.set_row_spacing(6 if small else 12)
        flow.set_min_children_per_line(3 if small else 2)
        flow.set_max_children_per_line(4 if small else 3)
        flow.set_hexpand(True)
        parent.append(flow)

        icon_px = 16 if small else 32
        for ap in self._applet_specs():
            btn = Gtk.Button()
            btn.add_css_class("cp-applet-btn")
            if small:
                btn.add_css_class("small-mode")
            btn.set_cursor_from_name("pointer")
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8 if small else 10)
            row.set_valign(Gtk.Align.CENTER)
            row.append(make_color_icon(ap["icon"], icon_px, "cp-cat-icon", fallback=ap["fallback"]))
            lbl = Gtk.Label(label=ap["title"], xalign=0.0)
            lbl.set_ellipsize(Pango.EllipsizeMode.END)
            lbl.set_hexpand(True)
            row.append(lbl)
            btn.set_child(row)
            btn.connect("clicked", lambda _b, a=ap["action"]: self._dispatch_action(a))
            flow.append(btn)

    def _populate_search_results(self, parent: Gtk.Box, query: str) -> None:
        ql = query.lower()
        cat_matches: list[dict[str, Any]] = []
        for cat in self._category_specs():
            matched_tasks = [
                (lbl, act) for (lbl, act) in cat["tasks"]
                if ql in lbl.lower()
            ]
            if ql in cat["title"].lower() or ql in cat["keywords"].lower() or matched_tasks:
                cat_matches.append(
                    {
                        **cat,
                        "tasks": matched_tasks if matched_tasks else cat["tasks"],
                    }
                )

        applet_matches = [
            ap for ap in self._applet_specs()
            if ql in ap["title"].lower() or ql in ap["kw"].lower()
        ]

        total = len(cat_matches) + len(applet_matches)
        if total == 0:
            empty = Gtk.Label(label=self.i18n.t("search.empty", q=query), xalign=0.0)
            empty.add_css_class("cp-empty-state")
            empty.set_margin_top(16)
            parent.append(empty)
            return

        cnt = Gtk.Label(label=self.i18n.t("search.count", n=total), xalign=0.0)
        cnt.add_css_class("cp-page-subtitle")
        parent.append(cnt)

        for cat in cat_matches:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            row.add_css_class("cp-search-result-row")
            row.append(make_color_icon(cat["icon"], 32, "cp-cat-icon", fallback=cat["fallback"]))
            col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            col.set_hexpand(True)

            tb = Gtk.Button()
            tb.add_css_class("cp-cat-title-btn")
            tb.set_halign(Gtk.Align.START)
            tb.set_cursor_from_name("pointer")
            tb.set_child(Gtk.Label(label=cat["title"], xalign=0.0))
            tb.connect("clicked", lambda _b, a=cat["action"]: self._dispatch_action(a))
            col.append(tb)

            for tlabel, tact in cat["tasks"]:
                lb = Gtk.Button()
                lb.add_css_class("cp-task-link")
                lb.set_halign(Gtk.Align.START)
                lb.set_cursor_from_name("pointer")
                lb.set_child(Gtk.Label(label=f"• {tlabel}", xalign=0.0))
                lb.connect("clicked", lambda _b, a=tact: self._dispatch_action(a))
                col.append(lb)

            row.append(col)
            parent.append(row)

        if applet_matches:
            flow = Gtk.FlowBox()
            flow.set_selection_mode(Gtk.SelectionMode.NONE)
            flow.set_homogeneous(True)
            flow.set_column_spacing(14)
            flow.set_row_spacing(10)
            flow.set_max_children_per_line(3)
            flow.set_hexpand(True)
            parent.append(flow)

            for ap in applet_matches:
                btn = Gtk.Button()
                btn.add_css_class("cp-applet-btn")
                btn.set_cursor_from_name("pointer")
                r = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
                r.append(make_color_icon(ap["icon"], 32, "cp-cat-icon", fallback=ap["fallback"]))
                lbl = Gtk.Label(label=ap["title"], xalign=0.0)
                lbl.set_ellipsize(Pango.EllipsizeMode.END)
                r.append(lbl)
                btn.set_child(r)
                btn.connect("clicked", lambda _b, a=ap["action"]: self._dispatch_action(a))
                flow.append(btn)

    # ------------------------------------------------------------------
    # Page 1: System (1:1 Windows 7 System Properties)
    # ------------------------------------------------------------------

    def _rebuild_system_page(self) -> None:
        container = self._page_containers["system"]
        clear_box(container)
        t = self.i18n.t
        info = collect_system_info()

        shell, pane = self._make_subpage_shell(
            "system",
            primary_links=[
                (t("app.taskmgr"), lambda: self._dispatch_action(("app", "taskmgr")), False),
                (t("app.personalization"), lambda: self.navigate("personalization"), False),
                (t("app.network"), lambda: self.navigate("network"), False),
                (t("app.power"), lambda: self.navigate("power"), False),
                (t("app.programs"), lambda: self.navigate("programs"), False),
            ],
            see_also_links=[
                (t("app.region"), lambda: self.navigate("region")),
                (t("app.users"), lambda: self.navigate("users")),
            ],
        )
        container.append(shell)

        # Iconic Windows 7 / AlmaLinux 10 Aurora Edition Banner
        banner_wrap = Gtk.Overlay()
        banner_wrap.add_css_class("cp-sys-banner-wrap")
        banner_wrap.set_hexpand(True)
        banner_wrap.set_child(make_sys_aurora_background())

        banner_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        banner_row.add_css_class("cp-sys-banner-content")
        banner_row.set_valign(Gtk.Align.CENTER)
        banner_row.set_hexpand(True)

        banner_row.append(make_color_icon("computer", 48, "cp-cat-icon"))

        b_text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        b_text.set_hexpand(True)
        b_text.set_valign(Gtk.Align.CENTER)
        bt = Gtk.Label(label=t("sys.banner_title"), xalign=0.0)
        bt.add_css_class("cp-sys-banner-title")
        b_text.append(bt)
        bs = Gtk.Label(label=f"{info['os_pretty']}  •  {t('sys.banner_sub')}", xalign=0.0)
        bs.add_css_class("cp-sys-banner-sub")
        bs.set_ellipsize(Pango.EllipsizeMode.END)
        b_text.append(bs)
        banner_row.append(b_text)

        arch_badge = Gtk.Label(label=f"{info['bits']}-bit")
        arch_badge.add_css_class("cp-sys-arch-badge")
        arch_badge.set_valign(Gtk.Align.CENTER)
        banner_row.append(arch_badge)

        banner_wrap.add_overlay(banner_row)
        pane.append(banner_wrap)

        # Section 1: Edition
        pane.append(self._make_section_header(t("sys.sec_edition")))
        pane.append(self._make_kv_row(t("sys.os"), info["os_pretty"], strong=True))
        pane.append(self._make_kv_row(t("sys.kernel"), f"Linux {info['kernel']}"))
        pane.append(self._make_kv_row(t("sys.desktop"), info["desktop"]))
        pane.append(self._make_kv_row(t("sys.session"), info["session"]))

        # Section 2: System Hardware + Aero7 Experience Index (7.9)
        pane.append(self._make_section_header(t("sys.sec_system")))

        wei_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        wei_row.set_margin_top(2)
        wei_row.set_margin_bottom(4)
        wei_k = Gtk.Label(label=t("sys.rating"), xalign=0.0)
        wei_k.add_css_class("cp-field-key")
        wei_k.set_valign(Gtk.Align.CENTER)
        wei_row.append(wei_k)

        wei_score = Gtk.Label(label="7.9")
        wei_score.add_css_class("cp-wei-badge")
        wei_row.append(wei_score)

        wei_desc = Gtk.Label(label=t("sys.wei_label"), xalign=0.0)
        wei_desc.add_css_class("cp-field-val-strong")
        wei_desc.set_valign(Gtk.Align.CENTER)
        wei_row.append(wei_desc)
        pane.append(wei_row)

        cpu_str = f"{info['cpu_model']} ({t('sys.cores', n=info['cpu_cores'])})"
        pane.append(self._make_kv_row(t("sys.cpu"), cpu_str))

        if info["mem_total_gb"] > 0:
            total_s = f"{info['mem_total_gb']:.2f} GB"
            if info["mem_avail_gb"] > 0:
                ram_s = t("sys.ram_usable", total=total_s, avail=f"{info['mem_avail_gb']:.2f} GB")
            else:
                ram_s = total_s
        else:
            ram_s = "—"
        pane.append(self._make_kv_row(t("sys.ram"), ram_s))
        pane.append(
            self._make_kv_row(
                t("sys.type"),
                t("sys.type_fmt", bits=info["bits"], arch=info["arch"]),
            )
        )

        # Section 3: Computer Name & Runtime Status
        pane.append(self._make_section_header(t("sys.sec_computer")))
        pane.append(self._make_kv_row(t("sys.hostname"), info["hostname"], strong=True))
        pane.append(self._make_kv_row(t("sys.user"), info["username"]))
        pane.append(
            self._make_kv_row(
                t("sys.uptime"),
                t("sys.uptime_fmt", d=info["up_days"], h=info["up_hours"], m=info["up_mins"]),
            )
        )

        # Bottom Action Row
        act_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        act_row.set_margin_top(14)
        act_row.set_halign(Gtk.Align.END)

        btn_ref = Gtk.Button(label=t("sidebar.refresh"))
        btn_ref.add_css_class("aero7-win7-btn")
        btn_ref.connect("clicked", lambda _b: self._rebuild_system_page())
        act_row.append(btn_ref)

        btn_tm = Gtk.Button(label=t("sys.btn_taskmgr"))
        btn_tm.add_css_class("aero7-win7-btn")
        btn_tm.add_css_class("primary")
        btn_tm.connect("clicked", lambda _b: self._dispatch_action(("app", "taskmgr")))
        act_row.append(btn_tm)
        pane.append(act_row)

    # ------------------------------------------------------------------
    # Page 2: Personalization (LIVE Aero7 Glass GSettings Controller)
    # ------------------------------------------------------------------

    def _rebuild_personalization_page(self) -> None:
        container = self._page_containers["personalization"]
        clear_box(container)
        self._pers_widgets = {}
        t = self.i18n.t
        gs = self.gsettings
        has_gs = gs is not None

        shell, pane = self._make_subpage_shell(
            "personalization",
            primary_links=[
                (t("app.personalization"), lambda: None, True),
                (t("app.region"), lambda: self.navigate("region"), False),
                (t("app.gadgets"), lambda: self._dispatch_action(("app", "gadgets")), False),
                (t("cat.appearance.prefs"), lambda: self._dispatch_action(("app", "aero7-prefs")), False),
            ],
            see_also_links=[
                (t("app.system"), lambda: self.navigate("system")),
                (t("app.display"), lambda: self.navigate("display")),
                (t("app.sound"), lambda: self.navigate("sound")),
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

        # Section 1: 8 Glossy Aero7 Glass Swatches
        pane.append(self._make_section_header(t("pers.sec_color")))

        hex_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        hex_lbl = Gtk.Label(label=t("pers.active_hex"), xalign=0.0)
        hex_lbl.add_css_class("cp-page-subtitle")
        hex_row.append(hex_lbl)
        hex_pill = Gtk.Label(label="#246BB2")
        hex_pill.add_css_class("cp-hex-pill")
        hex_row.append(hex_pill)
        pane.append(hex_row)
        self._pers_widgets["hex_pill"] = hex_pill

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
            col.append(make_glass_swatch_tile(sw_hex))
            lbl = Gtk.Label(label=t(f"swatch.{sw_key}"))
            col.append(lbl)
            btn.set_child(col)
            btn.connect("clicked", lambda _b, hx=sw_hex: self._set_glass_color(hx))
            swatch_flow.append(btn)
            swatch_buttons.append((sw_hex, btn))
        self._pers_widgets["swatches"] = swatch_buttons

        # Section 2: Sliders (Shell Blur, Shell Opacity, Window Blur, Window Opacity)
        pane.append(self._make_section_header(t("pers.sec_blur")))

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
                    if not self._syncing and self.gsettings is not None:
                        try:
                            self.gsettings.set_int(k, iv)
                        except Exception:
                            pass
                else:
                    val_lbl.set_text(f"{int(round(v * 100))}%")
                    if not self._syncing and self.gsettings is not None:
                        try:
                            self.gsettings.set_double(k, round(v, 2))
                        except Exception:
                            pass

            sc.connect("value-changed", _on_val)
            sliders_card.append(row)
            slider_map[key] = (sc, vl, is_int, unit)
        self._pers_widgets["sliders"] = slider_map

        # Section 3: Aero7 Visual Effects Toggles
        pane.append(self._make_section_header(t("pers.sec_effects")))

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
                if self._syncing or self.gsettings is None:
                    return
                try:
                    self.gsettings.set_boolean(k, switch.get_active())
                except Exception:
                    pass

            sw.connect("notify::active", _on_sw)
            row.append(sw)
            fx_card.append(row)
            toggle_map[key] = sw
        self._pers_widgets["toggles"] = toggle_map

        # Action Row
        act_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        act_row.set_margin_top(10)
        act_row.set_halign(Gtk.Align.END)

        btn_reset = Gtk.Button(label=t("pers.btn_reset"))
        btn_reset.add_css_class("aero7-win7-btn")
        btn_reset.set_sensitive(has_gs)
        btn_reset.connect("clicked", self._reset_personalization_defaults)
        act_row.append(btn_reset)

        btn_full = Gtk.Button(label=t("pers.btn_full"))
        btn_full.add_css_class("aero7-win7-btn")
        btn_full.add_css_class("primary")
        btn_full.connect("clicked", lambda _b: self._dispatch_action(("app", "aero7-prefs")))
        act_row.append(btn_full)
        pane.append(act_row)

        self._sync_personalization_from_gsettings()

    def _set_glass_color(self, hex_color: str) -> None:
        if self.gsettings is None:
            return
        try:
            self.gsettings.set_string("glass-tint-color", hex_color)
        except Exception:
            pass
        self._sync_personalization_from_gsettings()

    def _reset_personalization_defaults(self, _btn: Gtk.Button) -> None:
        if self.gsettings is None:
            return
        for key in (
            "glass-tint-color",
            "blur-radius",
            "glass-opacity",
            "window-blur-radius",
            "window-glass-opacity",
            "enable-aero-peek",
            "enable-flip3d",
            "enable-hot-track-glow",
            "enable-window-glass",
        ):
            try:
                self.gsettings.reset(key)
            except Exception:
                pass
        self._sync_personalization_from_gsettings()

    def _sync_personalization_from_gsettings(self) -> None:
        if not self._pers_widgets:
            return
        gs = self.gsettings
        prev_sync = self._syncing
        self._syncing = True
        try:
            cur_hex = "#246BB2"
            if gs is not None:
                try:
                    cur_hex = gs.get_string("glass-tint-color") or "#246BB2"
                except Exception:
                    pass
            pill = self._pers_widgets.get("hex_pill")
            if pill is not None:
                pill.set_text(cur_hex.upper())

            for sw_hex, btn in self._pers_widgets.get("swatches", []):
                if sw_hex.upper() == cur_hex.upper():
                    btn.add_css_class("selected")
                else:
                    btn.remove_css_class("selected")

            defaults_num = {
                "blur-radius": 26,
                "glass-opacity": 0.34,
                "window-blur-radius": 22,
                "window-glass-opacity": 0.26,
            }
            for key, (sc, vl, is_int, unit) in self._pers_widgets.get("sliders", {}).items():
                val = defaults_num.get(key, 0)
                if gs is not None:
                    try:
                        val = gs.get_int(key) if is_int else gs.get_double(key)
                    except Exception:
                        pass
                sc.set_value(float(val))
                vl.set_text(f"{int(round(val))} {unit}" if is_int else f"{int(round(float(val) * 100))}%")

            for key, sw in self._pers_widgets.get("toggles", {}).items():
                active = True
                if gs is not None:
                    try:
                        active = gs.get_boolean(key)
                    except Exception:
                        pass
                sw.set_active(active)
        finally:
            self._syncing = prev_sync

    # ------------------------------------------------------------------
    # Page 3: Programs and Features (Real Installed RPM + Flatpak ColumnView)
    # ------------------------------------------------------------------

    def _rebuild_programs_page(self) -> None:
        container = self._page_containers["programs"]
        clear_box(container)
        self._prog_widgets = {}
        t = self.i18n.t

        shell, pane = self._make_subpage_shell(
            "programs",
            primary_links=[
                (t("app.programs"), lambda: None, True),
                (t("app.default_programs"), lambda: self.navigate("default_programs"), False),
                (t("nav.refresh"), self._reload_programs_clicked, False),
                (t("app.gadgets"), lambda: self._dispatch_action(("app", "gadgets")), False),
            ],
            see_also_links=[
                (t("app.system"), lambda: self.navigate("system")),
                (t("app.personalization"), lambda: self.navigate("personalization")),
            ],
            scrollable=False,
        )
        pane.set_spacing(6)
        container.append(shell)

        title = Gtk.Label(label=t("prog.title"), xalign=0.0)
        title.add_css_class("cp-page-title")
        pane.append(title)

        sub = Gtk.Label(label=t("prog.subtitle"), xalign=0.0)
        sub.add_css_class("cp-page-subtitle")
        sub.set_wrap(True)
        pane.append(sub)

        # Ice-Blue Command / Filter Strip
        toolbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        toolbar.add_css_class("cp-sub-toolbar")
        toolbar.set_margin_top(4)
        pane.append(toolbar)

        filter_entry = Gtk.Entry()
        filter_entry.add_css_class("cp-inline-filter")
        filter_entry.set_placeholder_text(t("prog.filter_placeholder"))
        filter_entry.set_text(self._pkg_filter_text)
        filter_entry.connect("changed", self._on_prog_inline_filter_changed)
        toolbar.append(filter_entry)
        self._prog_widgets["filter_entry"] = filter_entry

        src_dd = Gtk.DropDown.new_from_strings([t("prog.source_all"), "RPM", "Flatpak"])
        src_dd.add_css_class("cp-dropdown")
        src_idx = {"ALL": 0, "RPM": 1, "Flatpak": 2}.get(self._pkg_source_filter, 0)
        src_dd.set_selected(src_idx)
        src_dd.connect("notify::selected", self._on_prog_source_changed)
        toolbar.append(src_dd)

        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        toolbar.append(spacer)

        count_lbl = Gtk.Label(label=t("prog.loading"), xalign=1.0)
        count_lbl.add_css_class("cp-page-subtitle")
        toolbar.append(count_lbl)
        self._prog_widgets["count_lbl"] = count_lbl

        # Sortable Gtk.ColumnView inside bordered frame
        frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        frame.add_css_class("cp-pkg-frame")
        frame.set_hexpand(True)
        frame.set_vexpand(True)
        pane.append(frame)

        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        sw.set_hexpand(True)
        sw.set_vexpand(True)
        frame.append(sw)

        if self._pkg_store is None:
            self._pkg_store = Gio.ListStore.new(PackageItem)
        self._pkg_filter = Gtk.CustomFilter.new(self._pkg_match_func)
        filter_model = Gtk.FilterListModel(model=self._pkg_store, filter=self._pkg_filter)

        col_view = Gtk.ColumnView()
        col_view.add_css_class("cp-pkg-view")
        col_view.set_show_column_separators(True)
        col_view.set_show_row_separators(False)

        # Column 1: Name (with package icon + Flatpak badge)
        f_name = Gtk.SignalListItemFactory()

        def _setup_name(_f: Gtk.SignalListItemFactory, li: Gtk.ListItem) -> None:
            box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            box.set_valign(Gtk.Align.CENTER)
            ic = make_color_icon("system-software-install", 16, "cp-cat-icon")
            box.append(ic)
            lbl = Gtk.Label(xalign=0.0)
            lbl.set_ellipsize(Pango.EllipsizeMode.END)
            lbl.set_hexpand(True)
            box.append(lbl)
            tag = Gtk.Label()
            tag.add_css_class("cp-source-tag")
            tag.set_visible(False)
            box.append(tag)
            li.set_child(box)

        def _bind_name(_f: Gtk.SignalListItemFactory, li: Gtk.ListItem) -> None:
            item = li.get_item()
            box = li.get_child()
            if item is None or box is None:
                return
            ic = box.get_first_child()
            lbl = ic.get_next_sibling()
            tag = lbl.get_next_sibling()
            lbl.set_text(item.name)
            if item.source == "Flatpak":
                tag.set_text("Flatpak")
                tag.add_css_class("flatpak")
                tag.set_visible(True)
            else:
                tag.set_visible(False)

        f_name.connect("setup", _setup_name)
        f_name.connect("bind", _bind_name)
        c_name = Gtk.ColumnViewColumn(title=t("prog.col_name"), factory=f_name)
        c_name.set_fixed_width(210)
        c_name.set_resizable(True)
        c_name.set_sorter(Gtk.CustomSorter.new(self._cmp_pkg_name))
        col_view.append_column(c_name)

        def _make_text_col(
            title_txt: str,
            attr: str,
            cmp_fn: Callable[..., int],
            fixed_w: int = 0,
            expand: bool = False,
            xalign: float = 0.0,
        ) -> Gtk.ColumnViewColumn:
            fac = Gtk.SignalListItemFactory()

            def _setup(_f: Gtk.SignalListItemFactory, li: Gtk.ListItem) -> None:
                lbl = Gtk.Label(xalign=xalign)
                lbl.set_ellipsize(Pango.EllipsizeMode.END)
                lbl.set_margin_start(4)
                lbl.set_margin_end(4)
                li.set_child(lbl)

            def _bind(_f: Gtk.SignalListItemFactory, li: Gtk.ListItem, a: str = attr) -> None:
                item = li.get_item()
                lbl = li.get_child()
                if item is not None and lbl is not None:
                    lbl.set_text(str(getattr(item, a, "")))

            fac.connect("setup", _setup)
            fac.connect("bind", _bind)
            col = Gtk.ColumnViewColumn(title=title_txt, factory=fac)
            if fixed_w > 0:
                col.set_fixed_width(fixed_w)
            if expand:
                col.set_expand(True)
            col.set_resizable(True)
            col.set_sorter(Gtk.CustomSorter.new(cmp_fn))
            return col

        col_view.append_column(_make_text_col(t("prog.col_version"), "version", self._cmp_pkg_ver, fixed_w=125))
        col_view.append_column(_make_text_col(t("prog.col_date"), "install_date", self._cmp_pkg_date, fixed_w=98))
        col_view.append_column(_make_text_col(t("prog.col_size"), "size_str", self._cmp_pkg_size, fixed_w=82, xalign=1.0))
        col_view.append_column(_make_text_col(t("prog.col_summary"), "summary", self._cmp_pkg_summary, expand=True))

        sort_model = Gtk.SortListModel(model=filter_model, sorter=col_view.get_sorter())
        self._pkg_selection = Gtk.SingleSelection(model=sort_model)
        self._pkg_selection.connect("notify::selected-item", self._on_pkg_selected)
        col_view.set_model(self._pkg_selection)
        col_view.sort_by_column(c_name, Gtk.SortType.ASCENDING)
        sw.set_child(col_view)

        # Bottom Package Details Strip
        details_bar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        details_bar.add_css_class("cp-pkg-details-bar")
        d_top = Gtk.Label(label=t("prog.select_hint"), xalign=0.0)
        d_top.add_css_class("cp-field-val-strong")
        d_top.set_ellipsize(Pango.EllipsizeMode.END)
        d_sub = Gtk.Label(label="", xalign=0.0)
        d_sub.add_css_class("cp-page-subtitle")
        d_sub.set_ellipsize(Pango.EllipsizeMode.END)
        details_bar.append(d_top)
        details_bar.append(d_sub)
        frame.append(details_bar)
        self._prog_widgets["detail_top"] = d_top
        self._prog_widgets["detail_sub"] = d_sub

        if self._pkg_loaded:
            self._update_program_count_label()

    @staticmethod
    def _cmp_ord(a_val: Any, b_val: Any) -> Gtk.Ordering:
        if a_val < b_val:
            return Gtk.Ordering.SMALLER
        if a_val > b_val:
            return Gtk.Ordering.LARGER
        return Gtk.Ordering.EQUAL

    def _cmp_pkg_name(self, a: PackageItem, b: PackageItem, *_args: Any) -> Gtk.Ordering:
        return self._cmp_ord(a.name.lower(), b.name.lower())

    def _cmp_pkg_ver(self, a: PackageItem, b: PackageItem, *_args: Any) -> Gtk.Ordering:
        return self._cmp_ord(a.version.lower(), b.version.lower())

    def _cmp_pkg_date(self, a: PackageItem, b: PackageItem, *_args: Any) -> Gtk.Ordering:
        return self._cmp_ord(a.install_ts, b.install_ts)

    def _cmp_pkg_size(self, a: PackageItem, b: PackageItem, *_args: Any) -> Gtk.Ordering:
        return self._cmp_ord(a.size_bytes, b.size_bytes)

    def _cmp_pkg_summary(self, a: PackageItem, b: PackageItem, *_args: Any) -> Gtk.Ordering:
        return self._cmp_ord(a.summary.lower(), b.summary.lower())

    def _pkg_match_func(self, item: PackageItem, *_args: Any) -> bool:
        if self._pkg_source_filter != "ALL" and item.source != self._pkg_source_filter:
            return False
        q = self._pkg_filter_text.lower()
        if not q:
            return True
        return q in item.name.lower() or q in item.summary.lower() or q in item.version.lower()

    def _on_prog_inline_filter_changed(self, entry: Gtk.Entry) -> None:
        if self._syncing:
            return
        q = entry.get_text().strip()
        self._pkg_filter_text = q
        if self.current_page == "programs" and self.search_entry.get_text().strip() != q:
            self._syncing = True
            self.search_entry.set_text(q)
            self._syncing = False
            self._update_search_chrome()
        self._apply_program_filter()

    def _on_prog_source_changed(self, dd: Gtk.DropDown, _pspec: Any) -> None:
        idx = dd.get_selected()
        self._pkg_source_filter = ("ALL", "RPM", "Flatpak")[idx] if idx < 3 else "ALL"
        self._apply_program_filter()

    def _apply_program_filter(self) -> None:
        if self._pkg_filter is not None:
            self._pkg_filter.changed(Gtk.FilterChange.DIFFERENT)
        self._update_program_count_label()

    def _update_program_count_label(self) -> None:
        lbl = self._prog_widgets.get("count_lbl")
        if lbl is None or self._pkg_store is None:
            return
        total = self._pkg_store.get_n_items()
        if self._pkg_loading:
            lbl.set_text(self.i18n.t("prog.loading"))
            return
        shown = self._pkg_selection.get_n_items() if self._pkg_selection is not None else total
        if shown == total:
            lbl.set_text(self.i18n.t("prog.count", total=total))
        else:
            lbl.set_text(self.i18n.t("prog.count_filtered", shown=shown, total=total))

    def _on_pkg_selected(self, sel: Gtk.SingleSelection, _pspec: Any) -> None:
        d_top = self._prog_widgets.get("detail_top")
        d_sub = self._prog_widgets.get("detail_sub")
        if d_top is None or d_sub is None:
            return
        item = sel.get_selected_item()
        if item is None:
            d_top.set_text(self.i18n.t("prog.select_hint"))
            d_sub.set_text("")
            return
        d_top.set_text(
            self.i18n.t(
                "prog.detail_fmt",
                name=f"{item.name} [{item.source}]",
                ver=item.version,
                size=item.size_str,
                date=item.install_date,
            )
        )
        d_sub.set_text(item.summary)

    def _reload_programs_clicked(self) -> None:
        self._pkg_loaded = False
        self._load_packages_async()

    def _load_packages_async(self) -> None:
        if self._pkg_loading:
            return
        self._pkg_loading = True
        self._update_program_count_label()

        def _worker() -> None:
            raw = collect_packages_raw()
            GLib.idle_add(self._on_packages_loaded, raw)

        threading.Thread(target=_worker, daemon=True).start()

    def _on_packages_loaded(self, raw: list[dict[str, Any]]) -> bool:
        self._pkg_loading = False
        self._pkg_loaded = True
        self._pkg_raw_cache = raw
        if self._pkg_store is not None:
            items = [
                PackageItem(
                    name=r["name"],
                    version=r["version"],
                    size_bytes=r["size_bytes"],
                    size_str=r["size_str"],
                    install_ts=r["install_ts"],
                    install_date=r["install_date"],
                    summary=r["summary"],
                    source=r["source"],
                )
                for r in raw
            ]
            self._pkg_store.splice(0, self._pkg_store.get_n_items(), items)
        self._update_program_count_label()
        return False

    # ------------------------------------------------------------------
    # Page 4: Network and Sharing Center
    # ------------------------------------------------------------------

    def _rebuild_network_page(self) -> None:
        container = self._page_containers["network"]
        clear_box(container)
        t = self.i18n.t
        info = collect_network_info()

        shell, pane = self._make_subpage_shell(
            "network",
            primary_links=[
                (t("app.network"), lambda: None, True),
                (t("sidebar.refresh"), self._rebuild_network_page, False),
                (t("cat.network.settings"), lambda: self._dispatch_action(("gcc", "network")), False),
            ],
            see_also_links=[
                (t("app.system"), lambda: self.navigate("system")),
                (t("app.privacy"), lambda: self._dispatch_action(("gcc", "privacy"))),
            ],
        )
        container.append(shell)

        title = Gtk.Label(label=t("net.title"), xalign=0.0)
        title.add_css_class("cp-page-title")
        pane.append(title)

        sub = Gtk.Label(label=t("net.subtitle"), xalign=0.0)
        sub.add_css_class("cp-page-subtitle")
        pane.append(sub)

        # Authentic Win7 3-Node Visual Network Diagram Card
        pane.append(self._make_section_header(t("net.sec_map")))
        diag = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        diag.add_css_class("cp-net-diagram-card")
        diag.set_hexpand(True)

        def _make_node(icon: str, node_title: str, node_sub: str) -> Gtk.Box:
            col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            col.set_halign(Gtk.Align.CENTER)
            col.set_valign(Gtk.Align.CENTER)
            col.append(make_color_icon(icon, 42, "cp-cat-icon", fallback="preferences-system"))
            tl = Gtk.Label(label=node_title)
            tl.add_css_class("cp-net-node-title")
            col.append(tl)
            sl = Gtk.Label(label=node_sub)
            sl.add_css_class("cp-net-node-sub")
            col.append(sl)
            return col

        net_sub = info["primary_iface"] or t("net.no_net")
        inet_sub = t("net.connected") if info["has_internet"] else t("net.disconnected")
        diag.append(_make_node("computer", info["hostname"], t("net.this_pc")))
        diag.append(make_net_connector(info["has_network"]))
        diag.append(_make_node("network-workgroup", t("net.network"), net_sub))
        diag.append(make_net_connector(info["has_internet"]))
        diag.append(_make_node("web-browser", t("net.internet"), inet_sub))
        pane.append(diag)

        # Live Network Interfaces List
        pane.append(self._make_section_header(t("net.sec_adapters")))
        adapters = info["adapters"]
        if not adapters:
            empty = Gtk.Label(label=t("net.no_adapters"), xalign=0.0)
            empty.add_css_class("cp-empty-state")
            pane.append(empty)
        else:
            for ad in adapters:
                card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
                card.add_css_class("cp-card")

                top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                top.append(make_color_icon("network-workgroup", 20, "cp-cat-icon"))
                name_lbl = Gtk.Label(label=ad["name"], xalign=0.0)
                name_lbl.add_css_class("cp-field-val-strong")
                name_lbl.set_hexpand(True)
                top.append(name_lbl)

                status_text = f"{t('net.connected')} ({ad['operstate']})" if ad["is_up"] else f"{t('net.disconnected')} ({ad['operstate']})"
                pill = Gtk.Label(label=status_text)
                pill.add_css_class("cp-status-pill")
                pill.add_css_class("online" if ad["is_up"] else "offline")
                top.append(pill)
                card.append(top)

                ipv4_s = ", ".join(ad["ipv4"]) if ad["ipv4"] else t("net.none")
                ipv6_s = ", ".join(ad["ipv6"][:2]) if ad["ipv6"] else t("net.none")
                card.append(self._make_kv_row(t("net.ipv4"), ipv4_s))
                card.append(self._make_kv_row(t("net.ipv6"), ipv6_s))
                card.append(self._make_kv_row(t("net.mac"), ad["mac"]))
                card.append(
                    self._make_kv_row(
                        t("net.traffic"),
                        t(
                            "net.traffic_fmt",
                            rx=format_bytes(ad["rx_bytes"]),
                            tx=format_bytes(ad["tx_bytes"]),
                        ),
                    )
                )
                pane.append(card)

        act_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        act_row.set_margin_top(10)
        act_row.set_halign(Gtk.Align.END)

        btn_ref = Gtk.Button(label=t("sidebar.refresh"))
        btn_ref.add_css_class("aero7-win7-btn")
        btn_ref.connect("clicked", lambda _b: self._rebuild_network_page())
        act_row.append(btn_ref)

        btn_gcc = Gtk.Button(label=t("net.btn_settings"))
        btn_gcc.add_css_class("aero7-win7-btn")
        btn_gcc.add_css_class("primary")
        btn_gcc.connect("clicked", lambda _b: self._dispatch_action(("gcc", "network")))
        act_row.append(btn_gcc)
        pane.append(act_row)

    # ------------------------------------------------------------------
    # Page 5: Power Options
    # ------------------------------------------------------------------

    def _rebuild_power_page(self) -> None:
        container = self._page_containers["power"]
        clear_box(container)
        t = self.i18n.t
        pinfo = collect_power_profiles()

        shell, pane = self._make_subpage_shell(
            "power",
            primary_links=[
                (t("app.power"), lambda: None, True),
                (t("pwr.btn_gnome"), lambda: self._dispatch_action(("gcc", "power")), False),
            ],
            see_also_links=[
                (t("app.system"), lambda: self.navigate("system")),
                (t("app.personalization"), lambda: self.navigate("personalization")),
            ],
        )
        container.append(shell)

        title = Gtk.Label(label=t("pwr.title"), xalign=0.0)
        title.add_css_class("cp-page-title")
        pane.append(title)

        sub = Gtk.Label(label=t("pwr.subtitle"), xalign=0.0)
        sub.add_css_class("cp-page-subtitle")
        pane.append(sub)

        if not pinfo["available"]:
            note = Gtk.Label(label=t("notice.power_unavailable"), xalign=0.0)
            note.add_css_class("cp-notice-bar")
            note.set_wrap(True)
            pane.append(note)

        pane.append(self._make_section_header(t("pwr.sec_plans")))

        plan_defs = [
            ("balanced", t("pwr.balanced"), t("pwr.balanced_desc")),
            ("power-saver", t("pwr.saver"), t("pwr.saver_desc")),
            ("performance", t("pwr.performance"), t("pwr.performance_desc")),
        ]
        group_leader: Gtk.CheckButton | None = None
        plan_cards: dict[str, Gtk.Box] = {}

        for pid, ptitle, pdesc in plan_defs:
            supported = (not pinfo["available"]) or (pid in pinfo["profiles"])
            is_active = pinfo["active"] == pid

            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            card.add_css_class("cp-power-card")
            if is_active:
                card.add_css_class("active-plan")
            plan_cards[pid] = card

            radio = Gtk.CheckButton(label=ptitle)
            radio.add_css_class("cp-radio")
            if group_leader is None:
                group_leader = radio
            else:
                radio.set_group(group_leader)
            radio.set_active(is_active)
            radio.set_sensitive(pinfo["available"] and supported)

            def _on_toggled(btn: Gtk.CheckButton, profile_id: str = pid) -> None:
                if self._syncing or not btn.get_active():
                    return
                for k, c in plan_cards.items():
                    if k == profile_id:
                        c.add_css_class("active-plan")
                    else:
                        c.remove_css_class("active-plan")
                self._apply_power_profile_async(profile_id)

            radio.connect("toggled", _on_toggled)
            card.append(radio)

            desc = Gtk.Label(label=pdesc, xalign=0.0)
            desc.add_css_class("cp-page-subtitle")
            desc.set_wrap(True)
            desc.set_margin_start(22)
            card.append(desc)
            pane.append(card)

        # Display & Screen Blanking (org.gnome.desktop.session idle-delay)
        pane.append(self._make_section_header(t("pwr.sec_display")))

        disp_card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        disp_card.add_css_class("cp-card")
        dlbl = Gtk.Label(label=t("pwr.idle_label"), xalign=0.0)
        dlbl.add_css_class("cp-field-val-strong")
        dlbl.set_hexpand(True)
        disp_card.append(dlbl)

        labels = [t(k) for (_sec, k) in IDLE_DELAY_OPTIONS]
        dd = Gtk.DropDown.new_from_strings(labels)
        dd.add_css_class("cp-dropdown")

        cur_idle = 300
        if self.session_gsettings is not None:
            try:
                cur_idle = int(self.session_gsettings.get_uint("idle-delay"))
            except Exception:
                pass
        else:
            dd.set_sensitive(False)

        sel_idx = 2  # default 5m
        for i, (sec, _k) in enumerate(IDLE_DELAY_OPTIONS):
            if sec == cur_idle:
                sel_idx = i
                break
        dd.set_selected(sel_idx)

        def _on_idle_changed(drop: Gtk.DropDown, _pspec: Any) -> None:
            if self._syncing or self.session_gsettings is None:
                return
            idx = drop.get_selected()
            if 0 <= idx < len(IDLE_DELAY_OPTIONS):
                sec = IDLE_DELAY_OPTIONS[idx][0]
                try:
                    self.session_gsettings.set_uint("idle-delay", sec)
                except Exception:
                    pass

        dd.connect("notify::selected", _on_idle_changed)
        disp_card.append(dd)
        pane.append(disp_card)

        act_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        act_row.set_margin_top(12)
        act_row.set_halign(Gtk.Align.END)
        btn_gcc = Gtk.Button(label=t("pwr.btn_gnome"))
        btn_gcc.add_css_class("aero7-win7-btn")
        btn_gcc.connect("clicked", lambda _b: self._dispatch_action(("gcc", "power")))
        act_row.append(btn_gcc)
        pane.append(act_row)

    def _apply_power_profile_async(self, profile_id: str) -> None:
        exe = shutil.which("powerprofilesctl")
        if not exe:
            return

        def _run() -> None:
            try:
                subprocess.run([exe, "set", profile_id], timeout=4, check=False)
            except Exception:
                pass

        threading.Thread(target=_run, daemon=True).start()

    # ------------------------------------------------------------------
    # Page 6: Clock, Language, and Region (Live Clock + Live Aero7 Languages)
    # ------------------------------------------------------------------

    def _rebuild_region_page(self) -> None:
        container = self._page_containers["region"]
        clear_box(container)
        self._reg_widgets = {}
        t = self.i18n.t
        rinfo = collect_region_info()
        has_gs = self.gsettings is not None

        shell, pane = self._make_subpage_shell(
            "region",
            primary_links=[
                (t("app.region"), lambda: None, True),
                (t("app.personalization"), lambda: self.navigate("personalization"), False),
                (t("reg.btn_datetime"), lambda: self._dispatch_action(("gcc", "datetime")), False),
            ],
            see_also_links=[
                (t("app.system"), lambda: self.navigate("system")),
                (t("reg.btn_region"), lambda: self._dispatch_action(("gcc", "region"))),
            ],
        )
        container.append(shell)

        title = Gtk.Label(label=t("reg.title"), xalign=0.0)
        title.add_css_class("cp-page-title")
        pane.append(title)

        sub = Gtk.Label(label=t("reg.subtitle"), xalign=0.0)
        sub.add_css_class("cp-page-subtitle")
        pane.append(sub)

        # Section 1: Live Analog + Digital Clock & Timezone
        pane.append(self._make_section_header(t("reg.sec_clock")))

        clock_card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=20)
        clock_card.add_css_class("cp-card")
        pane.append(clock_card)

        self._clock_da = make_analog_clock_widget()
        clock_card.append(self._clock_da)

        clock_info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        clock_info.set_hexpand(True)
        clock_info.set_valign(Gtk.Align.CENTER)
        clock_card.append(clock_info)

        self._clock_time_lbl = Gtk.Label(xalign=0.0)
        self._clock_time_lbl.add_css_class("cp-clock-time")
        clock_info.append(self._clock_time_lbl)

        self._clock_date_lbl = Gtk.Label(xalign=0.0)
        self._clock_date_lbl.add_css_class("cp-clock-date")
        clock_info.append(self._clock_date_lbl)

        clock_info.append(self._make_kv_row(t("reg.timezone"), rinfo["timezone"], strong=True))
        clock_info.append(
            self._make_kv_row(
                t("reg.ntp"),
                t("reg.ntp_on") if rinfo["ntp_synced"] else t("reg.ntp_off"),
            )
        )
        self._tick_clock()

        # Section 2: Direct Live Aero7 Theme Language & Plugin Language Dropdowns
        pane.append(self._make_section_header(t("reg.sec_lang")))

        lang_hint = Gtk.Label(label=t("reg.lang_hint"), xalign=0.0)
        lang_hint.add_css_class("cp-page-subtitle")
        lang_hint.set_wrap(True)
        pane.append(lang_hint)

        lang_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        lang_card.add_css_class("cp-card")
        pane.append(lang_card)

        lang_labels = [
            t("reg.lang_auto"),
            "English",
            "简体中文",
            "繁體中文（台灣）",
            "日本語",
            "한국어",
        ]

        for gs_key, label_key in (
            ("theme-language", "reg.theme_lang"),
            ("plugin-language", "reg.plugin_lang"),
        ):
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
            kl = Gtk.Label(label=t(label_key), xalign=0.0)
            kl.add_css_class("cp-field-val-strong")
            kl.set_hexpand(True)
            row.append(kl)

            dd = Gtk.DropDown.new_from_strings(lang_labels)
            dd.add_css_class("cp-dropdown")
            dd.set_sensitive(has_gs)

            cur_code = "auto"
            if self.gsettings is not None:
                try:
                    cur_code = self.gsettings.get_string(gs_key) or "auto"
                except Exception:
                    pass
            idx = LANG_CODES.index(cur_code) if cur_code in LANG_CODES else 0
            dd.set_selected(idx)

            def _on_lang_dd(drop: Gtk.DropDown, _pspec: Any, key: str = gs_key) -> None:
                if self._syncing or self.gsettings is None:
                    return
                sel = drop.get_selected()
                if 0 <= sel < len(LANG_CODES):
                    new_code = LANG_CODES[sel]
                    try:
                        if self.gsettings.get_string(key) != new_code:
                            self.gsettings.set_string(key, new_code)
                    except Exception:
                        pass

            dd.connect("notify::selected", _on_lang_dd)
            row.append(dd)
            lang_card.append(row)
            self._reg_widgets[gs_key] = dd

        act_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        act_row.set_margin_top(10)
        act_row.set_halign(Gtk.Align.END)

        btn_dt = Gtk.Button(label=t("reg.btn_datetime"))
        btn_dt.add_css_class("aero7-win7-btn")
        btn_dt.connect("clicked", lambda _b: self._dispatch_action(("gcc", "datetime")))
        act_row.append(btn_dt)

        btn_rg = Gtk.Button(label=t("reg.btn_region"))
        btn_rg.add_css_class("aero7-win7-btn")
        btn_rg.connect("clicked", lambda _b: self._dispatch_action(("gcc", "region")))
        act_row.append(btn_rg)
        pane.append(act_row)

    def _tick_clock(self) -> bool:
        now = datetime.datetime.now()
        if self._clock_time_lbl is not None:
            self._clock_time_lbl.set_text(now.strftime("%H:%M:%S"))
        if self._clock_date_lbl is not None:
            self._clock_date_lbl.set_text(now.strftime("%Y-%m-%d  (%A)"))
        if self._clock_da is not None:
            self._clock_da.queue_draw()
        return True

    def _ensure_clock_timer(self, active: bool) -> None:
        if active:
            if not self._clock_timer_id:
                self._clock_timer_id = GLib.timeout_add_seconds(1, self._tick_clock)
        else:
            if self._clock_timer_id:
                GLib.source_remove(self._clock_timer_id)
                self._clock_timer_id = 0

    # ------------------------------------------------------------------
    # Page 7: User Accounts
    # ------------------------------------------------------------------

    def _rebuild_users_page(self) -> None:
        container = self._page_containers["users"]
        clear_box(container)
        t = self.i18n.t
        uinfo = collect_user_info()

        shell, pane = self._make_subpage_shell(
            "users",
            primary_links=[
                (t("app.users"), lambda: None, True),
                (t("usr.btn_gnome"), lambda: self._dispatch_action(("gcc", "users")), False),
                (t("usr.btn_home"), lambda: self._dispatch_action(("app", "explorer-home")), False),
            ],
            see_also_links=[
                (t("app.system"), lambda: self.navigate("system")),
                (t("app.privacy"), lambda: self._dispatch_action(("gcc", "privacy"))),
            ],
        )
        container.append(shell)

        title = Gtk.Label(label=t("usr.title"), xalign=0.0)
        title.add_css_class("cp-page-title")
        pane.append(title)

        sub = Gtk.Label(label=t("usr.subtitle"), xalign=0.0)
        sub.add_css_class("cp-page-subtitle")
        pane.append(sub)

        pane.append(self._make_section_header(t("usr.sec_profile")))

        card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=20)
        card.add_css_class("cp-card")
        pane.append(card)

        # Win7 Translucent Glass Portrait Frame (64x64)
        avatar_frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        avatar_frame.add_css_class("cp-user-avatar-frame")
        avatar_frame.set_valign(Gtk.Align.START)
        avatar_widget: Gtk.Widget | None = None
        avatar_candidates: list[Path] = []
        if uinfo["avatar_path"] is not None:
            avatar_candidates.append(Path(str(uinfo["avatar_path"])))
        avatar_candidates.extend([
            Path(__file__).resolve().parent.parent / "common" / "assets" / "user-avatar.png",
            Path.home() / ".local" / "share" / "aero7-apps" / "common" / "assets" / "user-avatar.png",
            Path.home() / ".local" / "share" / "gnome-shell" / "extensions" / "aero7-glass@aero7-theme" / "assets" / "user-avatar.png",
        ])
        for av_cand in avatar_candidates:
            if not av_cand.is_file():
                continue
            try:
                pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(av_cand), 64, 64, True)
                if pb is not None:
                    pic = Gtk.Picture.new_for_paintable(Gdk.Texture.new_for_pixbuf(pb))
                    pic.set_size_request(64, 64)
                    avatar_widget = pic
                    break
            except Exception:
                avatar_widget = None
        if avatar_widget is None:
            avatar_widget = make_color_icon("system-users", 64, "cp-cat-icon", fallback="avatar-default")
        avatar_frame.append(avatar_widget)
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

        info_col.append(self._make_kv_row(t("usr.username"), uinfo["username"], strong=True))
        info_col.append(self._make_kv_row(t("usr.uid_gid"), f"{uinfo['uid']} / {uinfo['gid']}"))
        info_col.append(self._make_kv_row(t("usr.home"), uinfo["home"]))
        info_col.append(self._make_kv_row(t("usr.shell"), uinfo["shell"]))
        groups_str = ", ".join(uinfo["groups"]) if uinfo["groups"] else "—"
        info_col.append(self._make_kv_row(t("usr.groups"), groups_str))

        pane.append(self._make_section_header(t("usr.sec_tasks")))
        act_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        act_row.set_margin_top(6)

        btn_gcc = Gtk.Button(label=t("usr.btn_gnome"))
        btn_gcc.add_css_class("aero7-win7-btn")
        btn_gcc.add_css_class("primary")
        btn_gcc.connect("clicked", lambda _b: self._dispatch_action(("gcc", "users")))
        act_row.append(btn_gcc)

        btn_home = Gtk.Button(label=t("usr.btn_home"))
        btn_home.add_css_class("aero7-win7-btn")
        btn_home.connect("clicked", lambda _b: self._dispatch_action(("app", "explorer-home")))
        act_row.append(btn_home)
        pane.append(act_row)

    # ------------------------------------------------------------------
    # Live GSettings Sync & Keyboard Shortcuts
    # ------------------------------------------------------------------

    def _connect_gsettings_signals(self) -> None:
        if self.gsettings is None:
            return
        try:
            self.gsettings.connect("changed::theme-language", self._on_theme_language_changed)
            self.gsettings.connect("changed::plugin-language", self._on_plugin_language_changed)
            for key in (
                "glass-tint-color",
                "blur-radius",
                "glass-opacity",
                "window-blur-radius",
                "window-glass-opacity",
                "enable-aero-peek",
                "enable-flip3d",
                "enable-hot-track-glow",
                "enable-window-glass",
            ):
                self.gsettings.connect(f"changed::{key}", self._on_personalization_gsettings_changed)
        except Exception:
            pass

    def _on_theme_language_changed(self, *_args: Any) -> None:
        if self._lang_rebuild_pending:
            return
        self._lang_rebuild_pending = True
        GLib.idle_add(self._apply_theme_language_change)

    def _apply_theme_language_change(self) -> bool:
        self._lang_rebuild_pending = False
        self.i18n.refresh()
        prev_sync = self._syncing
        self._syncing = True
        try:
            self._close_popover()
            self._update_nav_buttons()
            self._rebuild_breadcrumbs()
            self._update_search_chrome()
            self._render_home_content()
            self._rebuild_system_page()
            self._rebuild_personalization_page()
            self._rebuild_programs_page()
            self._rebuild_network_page()
            self._rebuild_power_page()
            self._rebuild_region_page()
            self._rebuild_users_page()
            if self.current_page == "sound":
                rebuild_sound_page(self)
            elif self.current_page == "display":
                rebuild_display_page(self)
            elif self.current_page == "mouse":
                rebuild_mouse_page(self)
            elif self.current_page == "default_programs":
                rebuild_default_programs_page(self)
            title = self._page_title(self.current_page)
            if self.current_page != "home":
                self.set_title(f"{title} - {self.i18n.t('app.title')}")
            else:
                self.set_title(title)
        finally:
            self._syncing = prev_sync
        return False

    def _on_plugin_language_changed(self, *_args: Any) -> None:
        dd = self._reg_widgets.get("plugin-language")
        if dd is None or self.gsettings is None:
            return
        prev_sync = self._syncing
        self._syncing = True
        try:
            val = self.gsettings.get_string("plugin-language") or "auto"
            idx = LANG_CODES.index(val) if val in LANG_CODES else 0
            dd.set_selected(idx)
        except Exception:
            pass
        finally:
            self._syncing = prev_sync

    def _on_personalization_gsettings_changed(self, *_args: Any) -> None:
        if not self._syncing:
            self._sync_personalization_from_gsettings()

    def _install_shortcuts(self) -> None:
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
        alt = bool(state & Gdk.ModifierType.ALT_MASK)

        if alt and keyval == Gdk.KEY_Left:
            self.go_back()
            return True
        if alt and keyval == Gdk.KEY_Right:
            self.go_forward()
            return True
        if alt and keyval == Gdk.KEY_Home:
            self._go_home_clear("category")
            return True
        if keyval == Gdk.KEY_F5:
            self.refresh_current_page()
            return True
        if ctrl and keyval in (Gdk.KEY_f, Gdk.KEY_F, Gdk.KEY_e, Gdk.KEY_E):
            self.search_entry.grab_focus()
            return True
        if keyval == Gdk.KEY_Escape and self.search_entry.get_text():
            self.search_entry.set_text("")
            return True
        return False

    def _on_close_request(self, _win: Gtk.Window) -> bool:
        self._ensure_clock_timer(False)
        cleanup_hardware_timers(self)
        if self._notice_timer_id:
            GLib.source_remove(self._notice_timer_id)
            self._notice_timer_id = 0
        self._close_popover()
        return False


# ---------------------------------------------------------------------------
# Gtk.Application Entrypoint
# ---------------------------------------------------------------------------

class Aero7ControlPanelApp(Gtk.Application):
    def __init__(self) -> None:
        super().__init__(
            application_id=APP_ID,
            flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE,
        )

    def do_activate(self) -> None:
        win = self.get_active_window()
        if win is None:
            win = Aero7ControlPanelWindow(self)
        win.present()

    def do_command_line(self, command_line: Gio.ApplicationCommandLine) -> int:
        argv = command_line.get_arguments()[1:]
        req_page: str | None = None
        req_view: str | None = None

        i = 0
        while i < len(argv):
            arg = argv[i].strip()
            if arg.startswith("--page="):
                cand = arg.split("=", 1)[1].strip().lower().replace("-", "_")
                if cand in VALID_PAGES:
                    req_page = cand
            elif arg == "--page" and i + 1 < len(argv):
                i += 1
                cand = argv[i].strip().lower().replace("-", "_")
                if cand in VALID_PAGES:
                    req_page = cand
            elif arg.startswith("--view="):
                cand = arg.split("=", 1)[1].strip().lower()
                if cand in VALID_VIEWS:
                    req_view = cand
            elif arg == "--view" and i + 1 < len(argv):
                i += 1
                cand = argv[i].strip().lower()
                if cand in VALID_VIEWS:
                    req_view = cand
            elif arg.lower().replace("-", "_") in VALID_PAGES and req_page is None:
                req_page = arg.lower().replace("-", "_")
            i += 1

        existing = self.get_active_window()
        if isinstance(existing, Aero7ControlPanelWindow):
            target_page = req_page or existing.current_page
            existing.navigate(target_page, view_mode=req_view, record_history=True)
            existing.present()
        else:
            win = Aero7ControlPanelWindow(
                self,
                initial_page=req_page or "home",
                initial_view=req_view or "category",
            )
            win.present()
        return 0


def main() -> int:
    app = Aero7ControlPanelApp()
    return app.run(sys.argv)


if __name__ == "__main__":
    raise SystemExit(main())
