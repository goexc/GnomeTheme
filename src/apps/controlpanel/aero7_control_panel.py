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
import html
import json
import math
import os
import platform
import re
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
    Aero7PropertySheetDialog,
    BaseI18n,
    Win32MenuPopover,
    ensure_aero7_css,
    load_aero7_gsettings,
    make_color_icon,
    show_aero7_info_dialog,
)
import pages_hardware  # noqa: E402
from pages_hardware import (  # noqa: E402
    HW_STRINGS,
    cleanup_hardware_timers,
    rebuild_default_programs_page,
    rebuild_display_page,
    rebuild_mouse_page,
    rebuild_sound_page,
)
from pages_personalize import (  # noqa: E402
    PERS_STRINGS,
    _schema_has_key,
    cleanup_personalize_timers,
    open_desktop_icons_dialog,
    rebuild_change_picture_page,
    rebuild_desktop_background_page,
    rebuild_fonts_page,
    rebuild_personalization_page,
    rebuild_users_page,
    rebuild_window_color_page,
    sync_personalization_from_gsettings,
)


APP_ID = "org.aero7.ControlPanel"
VALID_PAGES = (
    "home",
    "system",
    "personalization",
    "desktop_background",
    "window_color",
    "personalization_sound",
    "programs",
    "network",
    "power",
    "region",
    "users",
    "change_picture",
    "sound",
    "display",
    "mouse",
    "default_programs",
    "fonts",
)
VALID_VIEWS = ("category", "large", "small")
LANG_CODES = ("auto", "en", "zh-CN", "zh-TW", "ja", "ko")

PAGE_ALIASES: dict[str, str] = {
    "personalize": "personalization",
    "wallpaper": "desktop_background",
    "background": "desktop_background",
    "desktop_bg": "desktop_background",
    "wincolor": "window_color",
    "color": "window_color",
    "defaults": "default_programs",
    "default": "default_programs",
    "programs_features": "programs",
    "appwiz": "programs",
    "sysdm": "system",
    "intl": "region",
    "powercfg": "power",
    "ncpa": "network",
    "mmsys": "sound",
    "main": "mouse",
    "desk": "display",
    "user": "users",
    "avatar": "change_picture",
    "picture": "change_picture",
}


def resolve_page_alias(raw: str | None) -> str | None:
    """Resolve canonical Control Panel page IDs and Win7/CLI aliases."""
    if not raw:
        return None
    norm = raw.strip().lower()
    if norm.endswith(".cpl"):
        norm = norm[:-4]
    norm = norm.replace("-", "_")
    mapped = PAGE_ALIASES.get(norm, norm)
    return mapped if mapped in VALID_PAGES else None


def highlight_search_markup(text: str, query: str) -> str:
    """Return Pango-safe markup with case-insensitive query tokens bolded."""
    raw = str(text or "")
    q = (query or "").strip()
    if not q:
        return html.escape(raw)
    tokens = sorted({tok for tok in q.split() if tok}, key=len, reverse=True)
    if not tokens:
        return html.escape(raw)
    pattern = re.compile("|".join(re.escape(tok) for tok in tokens), re.IGNORECASE)
    out: list[str] = []
    last = 0
    for m in pattern.finditer(raw):
        if m.start() > last:
            out.append(html.escape(raw[last:m.start()]))
        out.append(f"<b>{html.escape(m.group(0))}</b>")
        last = m.end()
    if last < len(raw):
        out.append(html.escape(raw[last:]))
    return "".join(out)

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
        "cat.users.change_pic": "Change your account picture",
        "cat.appearance": "Appearance and Personalization",
        "cat.appearance.glass": "Change Aero7 glass color and transparency",
        "cat.appearance.theme": "Change the theme",
        "cat.appearance.bg": "Change desktop background",
        "cat.appearance.fonts": "Preview, manage, and change system fonts",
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
        "app.fonts": "Fonts",
        "app.desktop_background": "Desktop Background",
        "app.window_color": "Window Color and Appearance",
        "app.change_picture": "Change Your Picture",
        "app.printers": "Devices and Printers",
        "app.bluetooth": "Bluetooth",
        "app.privacy": "Privacy & Security",
        # Page: System
        "sys.title": "System",
        "sys.page_heading": "View basic information about your computer",
        "sys.banner_title": "AlmaLinux 10 · Aero7 Glass Ultimate",
        "sys.banner_sub": "Native GTK4 Aero Glass Desktop Environment",
        "sys.sec_edition": "System edition",
        "sys.sec_edition_win7": "Windows edition",
        "sys.sec_system": "System",
        "sys.sec_computer": "Computer name and runtime status",
        "sys.sec_computer_win7": "Computer name, domain, and workgroup settings",
        "sys.sec_activation": "Windows activation",
        "sys.activated": "Aero7 Glass Suite is activated",
        "sys.product_id": "Product ID:",
        "sys.learn_more": "Learn more online...",
        "sys.change_settings": "Change settings",
        "sys.fullname": "Full computer name:",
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
        "prog.heading_win7": "Uninstall or change a program",
        "prog.subtitle": "Browse installed RPM and Flatpak software on this computer. Click a column header to sort.",
        "prog.subtitle_win7": "To uninstall a program, select it from the list and then click Uninstall, Change, or Repair.",
        "prog.cmd_organize": "Organize",
        "prog.cmd_uninstall": "Uninstall",
        "prog.cmd_change": "Change",
        "prog.cmd_repair": "Repair",
        "prog.cmd_clear_filter": "Clear search filter",
        "prog.col_publisher": "Publisher",
        "prog.details_all_title": "Currently installed programs",
        "prog.details_total_size": "Total size: {size}",
        "prog.details_publisher": "Publisher: {pub}",
        "prog.details_version": "Product version: {ver}",
        "prog.details_size": "Size: {size}",
        "prog.details_date": "Installed on: {date}",
        "prog.notice_uninstall": "To uninstall \"{name}\", run in terminal: {cmd}",
        "prog.notice_change": "{name} ({ver}) — {pub}: {summary}",
        "prog.notice_repair": "To reinstall / verify \"{name}\", run in terminal: {cmd}",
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
        "net.page_heading": "View your basic network information and set up connections",
        "net.subtitle": "View your basic network information and live network adapters.",
        "net.sec_map": "View your basic network information",
        "net.full_map": "See full map",
        "net.sec_active_win7": "View your active networks",
        "net.connect_disconnect": "Connect or disconnect",
        "net.access_type": "Access type:",
        "net.access_internet": "Internet",
        "net.access_local": "No Internet access",
        "net.connections": "Connections:",
        "net.work_network": "Work network",
        "net.sec_change": "Change your networking settings",
        "net.task_setup": "Set up a new connection or network",
        "net.task_setup_desc": "Set up a wireless, broadband, dial-up, ad hoc, or VPN connection; or configure a router or access point.",
        "net.task_connect": "Connect to a network",
        "net.task_connect_desc": "Connect or reconnect to a wireless, wired, dial-up, or VPN network connection.",
        "net.task_sharing": "Choose sharing and privacy options",
        "net.task_sharing_desc": "Manage network sharing, firewall, and privacy settings or refresh live adapter status.",
        "net.change_adapter": "Change adapter settings",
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
        "pwr.page_heading": "Select a power plan",
        "pwr.subtitle": "Select a power plan and configure when the display turns off.",
        "pwr.intro": "Power plans can help you maximize your computer's performance or conserve energy. Make a plan active by selecting it, or choose a plan and customize it by changing its power settings.",
        "pwr.sec_plans": "Preferred plans",
        "pwr.change_plan": "Change plan settings",
        "pwr.show_additional": "Show additional plans",
        "pwr.hide_additional": "Hide additional plans",
        "pwr.sidebar_display": "Choose when to turn off the display",
        "pwr.sidebar_sleep": "Change when the computer sleeps",
        "pwr.brightness_label": "Screen brightness:",
        "pwr.brightness_na": "Not supported on this display",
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
        "reg.tab_formats": "Formats",
        "reg.tab_location": "Location",
        "reg.tab_keyboards": "Keyboards and Languages",
        "reg.tab_admin": "Administrative",
        "reg.format_label": "Format:",
        "reg.sec_dt_formats": "Date and time formats",
        "reg.short_date": "Short date:",
        "reg.long_date": "Long date:",
        "reg.short_time": "Short time:",
        "reg.long_time": "Long time:",
        "reg.first_day": "First day of week:",
        "reg.first_day_sun": "Sunday",
        "reg.first_day_mon": "Monday",
        "reg.sec_examples": "Examples",
        "reg.btn_additional": "Additional settings...",
        "reg.location_hint": "Some software, including Windows and desktop services, can provide you with local information based on your current location and time zone.",
        "reg.sec_location": "Current location and time zone",
        "reg.sys_locale": "System locale:",
        "reg.sec_keyboards": "Keyboards and other input languages",
        "reg.keyboards_hint": "Configure input methods, keyboard layouts, and shortcut keys in system settings.",
        "reg.btn_keyboards": "Change keyboards...",
        "reg.sec_display_lang": "Display language",
        "reg.sec_welcome": "Welcome screen and new user accounts",
        "reg.welcome_hint": "Current desktop display language and system locale applied to user sessions.",
        "reg.sec_non_unicode": "Language for non-Unicode programs",
        "reg.encoding_label": "System text encoding:",
        "reg.sidebar_formats": "Change the date, time, or number format",
        "reg.sidebar_lang": "Change display language",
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
        # M13 Shell, Help, Search, System, Programs, Network, Power & Region Dialog
        "nav.addr_history": "Previous locations",
        "help.tooltip": "Get help",
        "help.dialog_title": "Control Panel Help",
        "help.body_default": "Use Control Panel to inspect and adjust system settings, appearance, hardware, installed programs, and display languages.",
        "help.body_system": "View operating system edition, processor, installed memory, computer name, and Aero7 Glass environment details.",
        "help.body_programs": "Select an installed RPM or Flatpak program from the list to reveal Uninstall, Change, and Repair commands and view full package details.",
        "help.body_network": "Inspect active network topology, adapters, IPv4 addresses, and jump directly to GNOME Network or sharing settings.",
        "help.body_power": "Choose a power plan via powerprofilesctl, expand additional plans, or click Change plan settings to adjust display blanking and brightness.",
        "help.body_region": "Configure date/time formats, location, keyboard input, and live 5-language Aero7 display settings, or open the classic 4-tab Region and Language dialog.",
        "search.sec_applets": "All Control Panel Items",
        "sys.sidebar_devmgr": "Device Manager",
        "sys.sidebar_remote": "Remote settings",
        "sys.sidebar_protect": "System protection",
        "sys.sidebar_advanced": "Advanced system settings",
        "sys.notice_hostname": "Computer: {host} ({os}). Open GNOME About settings to edit computer name or system details.",
        "prog.sidebar_updates": "View installed updates",
        "prog.sidebar_features": "Turn system features on or off",
        "prog.cmd_layout": "Layout",
        "prog.cmd_details_pane": "Details pane",
        "prog.view_tooltip": "Change your view",
        "prog.view_details": "Details",
        "prog.view_compact": "Compact list",
        "prog.view_relaxed": "Comfortable rows",
        "prog.count_win7": "{total} programs installed",
        "net.sidebar_sharing": "Change advanced sharing settings",
        "net.task_troubleshoot": "Troubleshoot problems",
        "net.task_troubleshoot_desc": "Diagnose and repair network problems, or inspect live adapter status.",
        "net.diag_ok": "Network connectivity check passed: {iface} is active ({ip}).",
        "net.diag_offline": "No active external network adapter was detected. Open GNOME Network Settings to configure a connection.",
        "net.conn_status_title": "{iface} Status",
        "pwr.sidebar_buttons": "Choose what the power buttons do",
        "pwr.plan_settings_hdr": "Change plan settings (display & brightness)",
        "pwr.hide_plan_settings": "Hide",
        "reg.open_classic_dialog": "Open classic Region and Language dialog...",
        "reg.sort_method_link": "Change sorting method",
        "reg.meaning_symbols_link": "What do the notations mean?",
        "reg.symbols_help_body": "yyyy = 4-digit year, M/MM = month, d/dd = day, dddd = weekday, H/HH = 24-hour, h = 12-hour, mm = minute, ss = second, tt = AM/PM.",
        "reg.online_help_link": "Go online to learn about changing languages and regional formats",
        "reg.location_label": "Current location:",
        "reg.btn_copy_settings": "Copy settings...",
        "reg.btn_change_locale": "Change system locale...",
        "reg.choose_display_lang": "Choose a display language:",
        "reg.dialog_ok": "OK",
        "reg.dialog_cancel": "Cancel",
        "reg.dialog_apply": "Apply",
        "reg.additional_info": "Active system locale: {locale}  ·  Aero7 display language: {lang}. Customize system date/time in GNOME Settings.",
        "reg.notice_applied": "Region and language settings have been applied.",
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
        "cat.users.change_pic": "更改账户图片",
        "cat.appearance": "外观和个性化",
        "cat.appearance.glass": "更改 Aero7 玻璃颜色与透明度",
        "cat.appearance.theme": "更改主题",
        "cat.appearance.bg": "更改桌面背景",
        "cat.appearance.fonts": "预览、管理和更改系统字体",
        "cat.appearance.prefs": "打开 Aero7 完整主题设置",
        "cat.appearance.gadgets": "桌面小工具",
        "cat.clock": "时钟、语言和区域",
        "cat.clock.lang": "更改主题与插件显示语言",
        "cat.clock.time": "查看日期与时区",
        "cat.ease": "轻松访问",
        "cat.ease.a11y": "辅助功能设置",
        # 16 Applets
        "app.system": "系统",
        "app.personalization": "个性化",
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
        "app.fonts": "字体",
        "app.desktop_background": "桌面背景",
        "app.window_color": "窗口颜色和外观",
        "app.change_picture": "更改图片",
        "app.printers": "打印机",
        "app.bluetooth": "蓝牙",
        "app.privacy": "隐私与安全",
        # Page: System
        "sys.title": "系统",
        "sys.page_heading": "查看有关计算机的基本信息",
        "sys.banner_title": "AlmaLinux 10 · Aero7 Glass Ultimate",
        "sys.banner_sub": "原生 GTK4 Aero 透明毛玻璃桌面环境",
        "sys.sec_edition": "系统版本",
        "sys.sec_edition_win7": "Windows 版本",
        "sys.sec_system": "系统",
        "sys.sec_computer": "计算机名与运行状态",
        "sys.sec_computer_win7": "计算机名称、域和工作组设置",
        "sys.sec_activation": "Windows 激活",
        "sys.activated": "Aero7 Glass Suite 已激活",
        "sys.product_id": "产品 ID:",
        "sys.learn_more": "联机了解更多内容...",
        "sys.change_settings": "更改设置",
        "sys.fullname": "计算机全名:",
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
        "prog.heading_win7": "卸载或更改程序",
        "prog.subtitle": "查看本机已安装的 RPM 与 Flatpak 软件包，点击任意列标题即可排序。",
        "prog.subtitle_win7": "若要卸载程序，请从列表中将其选中，然后单击“卸载”、“更改”或“修复”。",
        "prog.cmd_organize": "组织",
        "prog.cmd_uninstall": "卸载",
        "prog.cmd_change": "更改",
        "prog.cmd_repair": "修复",
        "prog.cmd_clear_filter": "清除搜索筛选",
        "prog.col_publisher": "发布者",
        "prog.details_all_title": "当前安装的程序",
        "prog.details_total_size": "总大小: {size}",
        "prog.details_publisher": "发布者: {pub}",
        "prog.details_version": "产品版本: {ver}",
        "prog.details_size": "大小: {size}",
        "prog.details_date": "安装时间: {date}",
        "prog.notice_uninstall": "若要卸载“{name}”，请在终端运行：{cmd}",
        "prog.notice_change": "{name} ({ver}) — {pub}：{summary}",
        "prog.notice_repair": "若要修复 / 重新安装“{name}”，请在终端运行：{cmd}",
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
        "net.page_heading": "查看基本网络信息并设置连接",
        "net.subtitle": "查看基本网络信息并检查实时网络接口状态。",
        "net.sec_map": "查看基本网络信息",
        "net.full_map": "查看完整映射",
        "net.sec_active_win7": "查看活动网络",
        "net.connect_disconnect": "连接或断开连接",
        "net.access_type": "访问类型:",
        "net.access_internet": "Internet",
        "net.access_local": "无 Internet 访问",
        "net.connections": "连接:",
        "net.work_network": "工作网络",
        "net.sec_change": "更改网络设置",
        "net.task_setup": "设置新的连接或网络",
        "net.task_setup_desc": "设置无线、宽带、拨号、临时或 VPN 连接；或配置路由器或访问点。",
        "net.task_connect": "连接到网络",
        "net.task_connect_desc": "连接到或重新连接到无线、有线、宽带或 VPN 网络连接。",
        "net.task_sharing": "选择共享和隐私选项",
        "net.task_sharing_desc": "管理网络共享、防火墙与隐私设置，或刷新实时网络接口状态。",
        "net.change_adapter": "更改适配器设置",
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
        "pwr.page_heading": "选择电源计划",
        "pwr.subtitle": "选择首选电源计划，并配置显示器自动息屏时间。",
        "pwr.intro": "电源计划有助于最大化计算机的性能或者节能。通过选择计划来将其激活，或选择计划并通过更改其电源设置来自定义计划。",
        "pwr.sec_plans": "首选计划",
        "pwr.change_plan": "更改计划设置",
        "pwr.show_additional": "显示附加计划",
        "pwr.hide_additional": "隐藏附加计划",
        "pwr.sidebar_display": "选择关闭显示器的时间",
        "pwr.sidebar_sleep": "更改计算机睡眠时间",
        "pwr.brightness_label": "屏幕亮度:",
        "pwr.brightness_na": "当前显示器不支持亮度调节",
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
        "reg.tab_formats": "格式",
        "reg.tab_location": "位置",
        "reg.tab_keyboards": "键盘和语言",
        "reg.tab_admin": "管理",
        "reg.format_label": "格式(F):",
        "reg.sec_dt_formats": "日期和时间格式",
        "reg.short_date": "短日期(S):",
        "reg.long_date": "长日期(L):",
        "reg.short_time": "短时间(H):",
        "reg.long_time": "长时间(O):",
        "reg.first_day": "一周的第一天(W):",
        "reg.first_day_sun": "星期日",
        "reg.first_day_mon": "星期一",
        "reg.sec_examples": "示例",
        "reg.btn_additional": "其他设置(D)...",
        "reg.location_hint": "为了帮助服务为您提供本地信息（如新闻和天气），请查看或配置当前位置与时区。",
        "reg.sec_location": "当前位置与时区",
        "reg.sys_locale": "系统区域设置:",
        "reg.sec_keyboards": "键盘和其他输入语言",
        "reg.keyboards_hint": "在系统设置中配置输入法、键盘布局及切换快捷键。",
        "reg.btn_keyboards": "更改键盘(C)...",
        "reg.sec_display_lang": "显示语言",
        "reg.sec_welcome": "欢迎屏幕和新用户账户",
        "reg.welcome_hint": "当前用户会话与桌面环境使用的显示语言及区域格式。",
        "reg.sec_non_unicode": "非 Unicode 程序的语言",
        "reg.encoding_label": "系统文本编码:",
        "reg.sidebar_formats": "更改日期、时间或数字格式",
        "reg.sidebar_lang": "更改显示语言",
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
        # M13 Shell, Help, Search, System, Programs, Network, Power & Region Dialog
        "nav.addr_history": "以前的位置",
        "help.tooltip": "获取帮助",
        "help.dialog_title": "控制面板帮助",
        "help.body_default": "使用控制面板查看和调整系统信息、外观个性化、硬件声音、已安装程序以及区域和语言设置。",
        "help.body_system": "查看操作系统版本、处理器、已安装内存、计算机名称及 Aero7 Glass 桌面环境详细信息。",
        "help.body_programs": "在列表中选择任意已安装的 RPM 或 Flatpak 程序后，顶部命令条将动态显示“卸载”、“更改”和“修复”操作，并在底部详情窗格展示完整信息。",
        "help.body_network": "查看当前网络拓扑、活动网络连接、IPv4 地址与流量信息，或快速进入 GNOME 网络与共享设置。",
        "help.body_power": "通过 powerprofilesctl 切换首选电源计划，展开附加计划，或点击“更改计划设置”调节关闭显示器延迟与屏幕亮度。",
        "help.body_region": "配置日期与时间格式、当前位置、键盘与显示语言，并可一键打开经典 4 标签“区域和语言”属性窗口。",
        "search.sec_applets": "所有控制面板项",
        "sys.sidebar_devmgr": "设备管理器",
        "sys.sidebar_remote": "远程设置",
        "sys.sidebar_protect": "系统保护",
        "sys.sidebar_advanced": "高级系统设置",
        "sys.notice_hostname": "计算机：{host}（{os}）。请在 GNOME 系统“关于”中修改设备名称或查看详细系统属性。",
        "prog.sidebar_updates": "查看已安装的更新",
        "prog.sidebar_features": "打开或关闭系统功能",
        "prog.cmd_layout": "布局",
        "prog.cmd_details_pane": "详细信息窗格",
        "prog.view_tooltip": "更改视图",
        "prog.view_details": "详细信息",
        "prog.view_compact": "紧凑列表",
        "prog.view_relaxed": "宽松行距",
        "prog.count_win7": "{total} 个安装的程序",
        "net.sidebar_sharing": "更改高级共享设置",
        "net.task_troubleshoot": "疑难解答",
        "net.task_troubleshoot_desc": "诊断并修复网络问题，或检查实时网络适配器状态。",
        "net.diag_ok": "网络连接诊断正常：活动接口 {iface} 已在线（{ip}）。",
        "net.diag_offline": "未检测到已连接的外部网络适配器。请打开 GNOME 网络设置以配置连接。",
        "net.conn_status_title": "{iface} 状态",
        "pwr.sidebar_buttons": "选择电源按钮的功能",
        "pwr.plan_settings_hdr": "更改计划设置（显示器与屏幕亮度）",
        "pwr.hide_plan_settings": "收起",
        "reg.open_classic_dialog": "打开经典“区域和语言”属性窗口...",
        "reg.sort_method_link": "更改排序方法",
        "reg.meaning_symbols_link": "符号的含义是什么?",
        "reg.symbols_help_body": "yyyy = 四位年份，M/MM = 月份，d/dd = 日期，dddd = 星期，H/HH = 24小时制，h = 12小时制，mm = 分钟，ss = 秒，tt = 上午/下午。",
        "reg.online_help_link": "联机获取更改语言和区域格式的信息",
        "reg.location_label": "当前位置(C):",
        "reg.btn_copy_settings": "复制设置(C)...",
        "reg.btn_change_locale": "更改系统区域设置(S)...",
        "reg.choose_display_lang": "选择显示语言(S):",
        "reg.dialog_ok": "确定",
        "reg.dialog_cancel": "取消",
        "reg.dialog_apply": "应用(A)",
        "reg.additional_info": "当前系统区域设置：{locale}  ·  Aero7 显示语言：{lang}。如需修改系统级时钟与时区，可打开 GNOME 日期与时间设置。",
        "reg.notice_applied": "已应用区域和语言设置。",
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
        "cat.users.change_pic": "變更帳戶圖片",
        "cat.appearance": "外觀及個人化",
        "cat.appearance.glass": "變更 Aero7 玻璃色彩與透明度",
        "cat.appearance.theme": "變更佈景主題",
        "cat.appearance.bg": "變更桌面背景",
        "cat.appearance.fonts": "預覽、管理與變更系統字型",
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
        "app.fonts": "字型",
        "app.desktop_background": "桌面背景",
        "app.window_color": "視窗色彩及外觀",
        "app.change_picture": "變更您的圖片",
        "app.printers": "裝置和印表機",
        "app.bluetooth": "藍牙",
        "app.privacy": "隱私與安全性",
        "sys.title": "系統",
        "sys.page_heading": "檢視電腦的基本資訊",
        "sys.banner_title": "AlmaLinux 10 · Aero7 Glass Ultimate",
        "sys.banner_sub": "原生 GTK4 Aero 透明毛玻璃桌面環境",
        "sys.sec_edition": "系統版本",
        "sys.sec_edition_win7": "Windows 版本",
        "sys.sec_system": "系統",
        "sys.sec_computer": "電腦名稱與執行狀態",
        "sys.sec_computer_win7": "電腦名稱、網域和工作群組設定",
        "sys.sec_activation": "Windows 啟用",
        "sys.activated": "Aero7 Glass Suite 已啟用",
        "sys.product_id": "產品識別碼:",
        "sys.learn_more": "線上深入了解...",
        "sys.change_settings": "變更設定",
        "sys.fullname": "完整電腦名稱:",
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
        "prog.heading_win7": "解除安裝或變更程式",
        "prog.subtitle": "檢視此電腦已安裝的 RPM 與 Flatpak 程式，按一下欄標題即可排序。",
        "prog.subtitle_win7": "若要解除安裝程式，請從清單中選取，然後按一下「解除安裝」、「變更」或「修復」。",
        "prog.cmd_organize": "組合管理",
        "prog.cmd_uninstall": "解除安裝",
        "prog.cmd_change": "變更",
        "prog.cmd_repair": "修復",
        "prog.cmd_clear_filter": "清除搜尋篩選",
        "prog.col_publisher": "發行者",
        "prog.details_all_title": "目前已安裝的程式",
        "prog.details_total_size": "總大小: {size}",
        "prog.details_publisher": "發行者: {pub}",
        "prog.details_version": "產品版本: {ver}",
        "prog.details_size": "大小: {size}",
        "prog.details_date": "安裝日期: {date}",
        "prog.notice_uninstall": "若要解除安裝「{name}」，請於終端機執行：{cmd}",
        "prog.notice_change": "{name} ({ver}) — {pub}：{summary}",
        "prog.notice_repair": "若要修復 / 重新安裝「{name}」，請於終端機執行：{cmd}",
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
        "net.page_heading": "檢視基本網路資訊並設定連線",
        "net.subtitle": "檢視基本網路資訊與即時網路介面卡狀態。",
        "net.sec_map": "檢視基本網路資訊",
        "net.full_map": "查看完整對應",
        "net.sec_active_win7": "檢視您使用中的網路",
        "net.connect_disconnect": "連線或中斷連線",
        "net.access_type": "存取類型:",
        "net.access_internet": "網際網路",
        "net.access_local": "無網際網路存取",
        "net.connections": "連線:",
        "net.work_network": "工作網路",
        "net.sec_change": "變更網路設定",
        "net.task_setup": "設定新的連線或網路",
        "net.task_setup_desc": "設定無線、寬頻、撥號、臨時或 VPN 連線，或設定路由器與存取點。",
        "net.task_connect": "連線到網路",
        "net.task_connect_desc": "連線或重新連線至無線、有線、寬頻或 VPN 網路連線。",
        "net.task_sharing": "選擇共用與隱私選項",
        "net.task_sharing_desc": "管理網路共用、防火牆與隱私設定，或重新整理網路介面卡狀態。",
        "net.change_adapter": "變更介面卡設定",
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
        "pwr.page_heading": "選取電源計畫",
        "pwr.subtitle": "選擇電源計畫，並設定顯示器自動關閉時間。",
        "pwr.intro": "電源計畫可協助您最大化電腦效能或節省電力。選取計畫即可啟用，或變更其電源設定來自訂計畫。",
        "pwr.sec_plans": "慣用計畫",
        "pwr.change_plan": "變更計畫設定",
        "pwr.show_additional": "顯示其他計畫",
        "pwr.hide_additional": "隱藏其他計畫",
        "pwr.sidebar_display": "選擇關閉顯示器的時機",
        "pwr.sidebar_sleep": "變更電腦睡眠的時間",
        "pwr.brightness_label": "螢幕亮度:",
        "pwr.brightness_na": "此顯示器不支援亮度調整",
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
        "reg.tab_formats": "格式",
        "reg.tab_location": "位置",
        "reg.tab_keyboards": "鍵盤及語言",
        "reg.tab_admin": "系統管理",
        "reg.format_label": "格式(F):",
        "reg.sec_dt_formats": "日期和時間格式",
        "reg.short_date": "簡短日期(S):",
        "reg.long_date": "完整日期(L):",
        "reg.short_time": "簡短時間(H):",
        "reg.long_time": "完整時間(O):",
        "reg.first_day": "一週的第一天(W):",
        "reg.first_day_sun": "星期日",
        "reg.first_day_mon": "星期一",
        "reg.sec_examples": "範例",
        "reg.btn_additional": "其他設定(D)...",
        "reg.location_hint": "為協助服務提供當地資訊（如新聞和天氣），請檢視或設定目前位置與時區。",
        "reg.sec_location": "目前位置與時區",
        "reg.sys_locale": "系統地區設定:",
        "reg.sec_keyboards": "鍵盤和其他輸入語言",
        "reg.keyboards_hint": "在系統設定中設定輸入法、鍵盤配置與切換快速鍵。",
        "reg.btn_keyboards": "變更鍵盤(C)...",
        "reg.sec_display_lang": "顯示語言",
        "reg.sec_welcome": "歡迎畫面和新使用者帳戶",
        "reg.welcome_hint": "目前使用者工作階段與桌面環境套用的顯示語言與地區格式。",
        "reg.sec_non_unicode": "非 Unicode 程式的語言",
        "reg.encoding_label": "系統文字編碼:",
        "reg.sidebar_formats": "變更日期、時間或數字格式",
        "reg.sidebar_lang": "變更顯示語言",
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
        # M13 Shell, Help, Search, System, Programs, Network, Power & Region Dialog
        "nav.addr_history": "先前的位置",
        "help.tooltip": "取得說明",
        "help.dialog_title": "控制台說明",
        "help.body_default": "使用控制台檢視並調整系統資訊、外觀個人化、硬體音效、已安裝程式與地區及語言設定。",
        "help.body_system": "檢視作業系統版本、處理器、已安裝記憶體、電腦名稱與 Aero7 Glass 桌面環境資訊。",
        "help.body_programs": "從清單中選取任一已安裝的 RPM 或 Flatpak 程式後，上方命令列會動態顯示「解除安裝」、「變更」與「修復」操作。",
        "help.body_network": "檢視使用中的網路拓撲、介面卡、IPv4 位址與流量資訊，或前往 GNOME 網路與共用設定。",
        "help.body_power": "透過 powerprofilesctl 切換電源計畫、展開其他計畫，或按一下「變更計畫設定」調整顯示器關閉延遲與亮度。",
        "help.body_region": "設定日期與時間格式、目前位置、鍵盤與顯示語言，並可一鍵開啟經典 4 標籤「地區及語言」內容視窗。",
        "search.sec_applets": "所有控制台項目",
        "sys.sidebar_devmgr": "裝置管理員",
        "sys.sidebar_remote": "遠端設定",
        "sys.sidebar_protect": "系統保護",
        "sys.sidebar_advanced": "進階系統設定",
        "sys.notice_hostname": "電腦：{host}（{os}）。請在 GNOME 系統「關於」中編輯裝置名稱或檢視詳細系統資訊。",
        "prog.sidebar_updates": "檢視安裝的更新",
        "prog.sidebar_features": "開啟或關閉系統功能",
        "prog.cmd_layout": "版面配置",
        "prog.cmd_details_pane": "詳細資料窗格",
        "prog.view_tooltip": "變更檢視",
        "prog.view_details": "詳細資料",
        "prog.view_compact": "精簡清單",
        "prog.view_relaxed": "寬鬆列距",
        "prog.count_win7": "{total} 個安裝的程式",
        "net.sidebar_sharing": "變更進階共用設定",
        "net.task_troubleshoot": "疑難排解問題",
        "net.task_troubleshoot_desc": "診斷並修復網路問題，或檢視即時介面卡狀態。",
        "net.diag_ok": "網路連線診斷正常：使用中介面 {iface} 已連線（{ip}）。",
        "net.diag_offline": "未偵測到作用中的外部網路介面卡。請開啟 GNOME 網路設定以進行設定。",
        "net.conn_status_title": "{iface} 狀態",
        "pwr.sidebar_buttons": "選擇按下電源按鈕時的行為",
        "pwr.plan_settings_hdr": "變更計畫設定（顯示器與螢幕亮度）",
        "pwr.hide_plan_settings": "收合",
        "reg.open_classic_dialog": "開啟經典「地區及語言」內容視窗...",
        "reg.sort_method_link": "變更排序方式",
        "reg.meaning_symbols_link": "標記法的意義為何?",
        "reg.symbols_help_body": "yyyy = 四位年份，M/MM = 月份，d/dd = 日期，dddd = 星期，H/HH = 24小時制，h = 12小時制，mm = 分鐘，ss = 秒，tt = 上午/下午。",
        "reg.online_help_link": "線上取得變更語言與地區格式的資訊",
        "reg.location_label": "目前位置(C):",
        "reg.btn_copy_settings": "複製設定(C)...",
        "reg.btn_change_locale": "變更系統地區設定(S)...",
        "reg.choose_display_lang": "選擇顯示語言(S):",
        "reg.dialog_ok": "確定",
        "reg.dialog_cancel": "取消",
        "reg.dialog_apply": "套用(A)",
        "reg.additional_info": "目前系統地區設定：{locale}  ·  Aero7 顯示語言：{lang}。如需調整系統時區，請開啟 GNOME 日期與時間設定。",
        "reg.notice_applied": "已套用地區及語言設定。",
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
        "cat.users.change_pic": "アカウント画像の変更",
        "cat.appearance": "デスクトップのカスタマイズ",
        "cat.appearance.glass": "Aero7 ガラスの色と透明度の変更",
        "cat.appearance.theme": "テーマの変更",
        "cat.appearance.bg": "デスクトップの背景の変更",
        "cat.appearance.fonts": "システムフォントのプレビュー・管理・変更",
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
        "app.fonts": "フォント",
        "app.desktop_background": "デスクトップの背景",
        "app.window_color": "ウィンドウの色とデザイン",
        "app.change_picture": "画像の変更",
        "app.printers": "デバイスとプリンター",
        "app.bluetooth": "Bluetooth",
        "app.privacy": "プライバシーとセキュリティ",
        "sys.title": "システム",
        "sys.page_heading": "コンピューターの基本的な情報の表示",
        "sys.banner_title": "AlmaLinux 10 · Aero7 Glass Ultimate",
        "sys.banner_sub": "ネイティブ GTK4 Aero グラス デスクトップ環境",
        "sys.sec_edition": "システム エディション",
        "sys.sec_edition_win7": "Windows Edition",
        "sys.sec_system": "システム",
        "sys.sec_computer": "コンピューター名と稼働状況",
        "sys.sec_computer_win7": "コンピューター名、ドメインおよびワークグループの設定",
        "sys.sec_activation": "Windows ライセンス認証",
        "sys.activated": "Aero7 Glass Suite はライセンス認証されています",
        "sys.product_id": "プロダクト ID:",
        "sys.learn_more": "オンラインで詳細を表示...",
        "sys.change_settings": "設定の変更",
        "sys.fullname": "フル コンピューター名:",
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
        "prog.heading_win7": "プログラムのアンインストールまたは変更",
        "prog.subtitle": "インストール済みの RPM および Flatpak パッケージを表示します。列見出しで並べ替えできます。",
        "prog.subtitle_win7": "プログラムをアンインストールするには、一覧から選択して [アンインストール]、[変更]、または [修復] をクリックします。",
        "prog.cmd_organize": "整理",
        "prog.cmd_uninstall": "アンインストール",
        "prog.cmd_change": "変更",
        "prog.cmd_repair": "修復",
        "prog.cmd_clear_filter": "検索フィルターをクリア",
        "prog.col_publisher": "発行元",
        "prog.details_all_title": "現在インストールされているプログラム",
        "prog.details_total_size": "合計サイズ: {size}",
        "prog.details_publisher": "発行元: {pub}",
        "prog.details_version": "製品バージョン: {ver}",
        "prog.details_size": "サイズ: {size}",
        "prog.details_date": "インストール日: {date}",
        "prog.notice_uninstall": "「{name}」をアンインストールするには端末で実行してください: {cmd}",
        "prog.notice_change": "{name} ({ver}) — {pub}: {summary}",
        "prog.notice_repair": "「{name}」を再インストール / 修復するには端末で実行してください: {cmd}",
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
        "net.page_heading": "基本ネットワーク情報の表示と接続のセットアップ",
        "net.subtitle": "基本ネットワーク情報の確認とネットワーク アダプター状態の表示。",
        "net.sec_map": "基本ネットワーク情報の表示",
        "net.full_map": "フル マップの表示",
        "net.sec_active_win7": "アクティブなネットワークの表示",
        "net.connect_disconnect": "接続または切断",
        "net.access_type": "アクセスの種類:",
        "net.access_internet": "インターネット",
        "net.access_local": "インターネット アクセスなし",
        "net.connections": "接続:",
        "net.work_network": "社内ネットワーク",
        "net.sec_change": "ネットワーク設定の変更",
        "net.task_setup": "新しい接続またはネットワークのセットアップ",
        "net.task_setup_desc": "ワイヤレス、ブロードバンド、ダイヤルアップ、アドホック、または VPN 接続をセットアップします。",
        "net.task_connect": "ネットワークへの接続",
        "net.task_connect_desc": "ワイヤレス、有線、ダイヤルアップ、または VPN ネットワークに接続または再接続します。",
        "net.task_sharing": "共有とプライバシー オプションの選択",
        "net.task_sharing_desc": "ネットワーク共有、ファイアウォール、プライバシー設定の管理や状態更新を行います。",
        "net.change_adapter": "アダプターの設定の変更",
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
        "pwr.page_heading": "電源プランの選択",
        "pwr.subtitle": "電源プランを選択し、ディスプレイの自動消灯時間を設定します。",
        "pwr.intro": "電源プランを使うと、コンピューターのパフォーマンスを最大化したり、省エネルギーにしたりすることができます。選択してプランを有効にするか、設定を変更してカスタマイズします。",
        "pwr.sec_plans": "お気に入りのプラン",
        "pwr.change_plan": "プラン設定の変更",
        "pwr.show_additional": "追加プランの表示",
        "pwr.hide_additional": "追加プランを隠す",
        "pwr.sidebar_display": "ディスプレイの電源を切る時間の選択",
        "pwr.sidebar_sleep": "コンピューターがスリープ状態になる時間を変更",
        "pwr.brightness_label": "画面の明るさ:",
        "pwr.brightness_na": "このディスプレイでは輝度調整非対応",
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
        "reg.tab_formats": "形式",
        "reg.tab_location": "場所",
        "reg.tab_keyboards": "キーボードと言語",
        "reg.tab_admin": "管理",
        "reg.format_label": "形式(F):",
        "reg.sec_dt_formats": "日付と時刻の形式",
        "reg.short_date": "短い形式(S):",
        "reg.long_date": "長い形式(L):",
        "reg.short_time": "短い時刻(H):",
        "reg.long_time": "長い時刻(O):",
        "reg.first_day": "週の最初の曜日(W):",
        "reg.first_day_sun": "日曜日",
        "reg.first_day_mon": "月曜日",
        "reg.sec_examples": "例",
        "reg.btn_additional": "追加の設定(D)...",
        "reg.location_hint": "ニュースや天気などの地域情報を提供するために、現在の場所とタイムゾーンを確認・設定します。",
        "reg.sec_location": "現在の場所とタイムゾーン",
        "reg.sys_locale": "システム ロケール:",
        "reg.sec_keyboards": "キーボードとその他の入力言語",
        "reg.keyboards_hint": "システム設定で入力方式、キーボード レイアウト、ショートカットを構成します。",
        "reg.btn_keyboards": "キーボードの変更(C)...",
        "reg.sec_display_lang": "表示言語",
        "reg.sec_welcome": "ようこそ画面と新しいユーザー アカウント",
        "reg.welcome_hint": "現在のユーザー セッションとデスクトップ環境に適用されている表示言語と地域形式。",
        "reg.sec_non_unicode": "Unicode 対応ではないプログラムの言語",
        "reg.encoding_label": "システム文字エンコード:",
        "reg.sidebar_formats": "日付、時刻、または数値の形式の変更",
        "reg.sidebar_lang": "表示言語の変更",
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
        # M13 Shell, Help, Search, System, Programs, Network, Power & Region Dialog
        "nav.addr_history": "以前の場所",
        "help.tooltip": "ヘルプを表示",
        "help.dialog_title": "コントロール パネル ヘルプ",
        "help.body_default": "コントロール パネルでシステム情報、個人設定、ハードウェア、プログラム、地域と言語の設定を確認・変更できます。",
        "help.body_system": "OS エディション、プロセッサ、実装メモリ、コンピューター名、Aero7 Glass 環境の詳細を確認できます。",
        "help.body_programs": "一覧から RPM または Flatpak プログラムを選択すると、コマンド バーに「アンインストール」「変更」「修復」が表示されます。",
        "help.body_network": "アクティブなネットワーク トポロジ、アダプター、IPv4 アドレスを確認し、GNOME ネットワーク設定を開けます。",
        "help.body_power": "powerprofilesctl で電源プランを切り替え、追加プランを展開し、「プラン設定の変更」から画面消灯や明るさを調整できます。",
        "help.body_region": "日付・時刻形式、場所、キーボード、Aero7 5 言語表示を設定し、従来の 4 タブ「地域と言語」ダイアログを開けます。",
        "search.sec_applets": "すべてのコントロール パネル項目",
        "sys.sidebar_devmgr": "デバイス マネージャー",
        "sys.sidebar_remote": "リモートの設定",
        "sys.sidebar_protect": "システムの保護",
        "sys.sidebar_advanced": "システムの詳細設定",
        "sys.notice_hostname": "コンピューター: {host} ({os})。デバイス名の変更は GNOME 設定の「詳細」から行えます。",
        "prog.sidebar_updates": "インストールされた更新プログラムを表示",
        "prog.sidebar_features": "システム機能の有効化または無効化",
        "prog.cmd_layout": "レイアウト",
        "prog.cmd_details_pane": "詳細ウィンドウ",
        "prog.view_tooltip": "表示の変更",
        "prog.view_details": "詳細",
        "prog.view_compact": "コンパクト一覧",
        "prog.view_relaxed": "標準の行間",
        "prog.count_win7": "{total} 個のインストール済みプログラム",
        "net.sidebar_sharing": "共有の詳細設定の変更",
        "net.task_troubleshoot": "問題のトラブルシューティング",
        "net.task_troubleshoot_desc": "ネットワークの問題を診断して修復するか、アダプターの状態を確認します。",
        "net.diag_ok": "ネットワーク診断正常: {iface} はオンラインです ({ip})。",
        "net.diag_offline": "アクティブな外部ネットワーク アダプターが見つかりません。GNOME ネットワーク設定で接続を構成してください。",
        "net.conn_status_title": "{iface} の状態",
        "pwr.sidebar_buttons": "電源ボタンの動作を選択する",
        "pwr.plan_settings_hdr": "プラン設定の変更 (ディスプレイと明るさ)",
        "pwr.hide_plan_settings": "折りたたむ",
        "reg.open_classic_dialog": "従来の「地域と言語」ダイアログを開く...",
        "reg.sort_method_link": "並べ替え方法の変更",
        "reg.meaning_symbols_link": "表記の意味",
        "reg.symbols_help_body": "yyyy = 4桁年、M/MM = 月、d/dd = 日、dddd = 曜日、H/HH = 24時間、h = 12時間、mm = 分、ss = 秒、tt = 午前/午後。",
        "reg.online_help_link": "言語と地域形式の変更についてオンラインで詳細を参照",
        "reg.location_label": "現在の場所(C):",
        "reg.btn_copy_settings": "設定のコピー(C)...",
        "reg.btn_change_locale": "システム ロケールの変更(S)...",
        "reg.choose_display_lang": "表示言語の選択(S):",
        "reg.dialog_ok": "OK",
        "reg.dialog_cancel": "キャンセル",
        "reg.dialog_apply": "適用(A)",
        "reg.additional_info": "現在のシステム ロケール: {locale}  ·  Aero7 表示言語: {lang}。システム時刻は GNOME 設定で調整できます。",
        "reg.notice_applied": "地域と言語の設定を適用しました。",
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
        "cat.users.change_pic": "계정 사진 변경",
        "cat.appearance": "모양 및 개인 설정",
        "cat.appearance.glass": "Aero7 글래스 색상 및 투명도 변경",
        "cat.appearance.theme": "테마 변경",
        "cat.appearance.bg": "바탕 화면 배경 변경",
        "cat.appearance.fonts": "시스템 글꼴 미리 보기, 관리 및 변경",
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
        "app.fonts": "글꼴",
        "app.desktop_background": "바탕 화면 배경",
        "app.window_color": "창 색 및 모양",
        "app.change_picture": "사진 변경",
        "app.printers": "장치 및 프린터",
        "app.bluetooth": "블루투스",
        "app.privacy": "개인 정보 및 보안",
        "sys.title": "시스템",
        "sys.page_heading": "컴퓨터에 대한 기본 정보 보기",
        "sys.banner_title": "AlmaLinux 10 · Aero7 Glass Ultimate",
        "sys.banner_sub": "네이티브 GTK4 Aero 글래스 데스크톱 환경",
        "sys.sec_edition": "시스템 버전",
        "sys.sec_edition_win7": "Windows 버전",
        "sys.sec_system": "시스템",
        "sys.sec_computer": "컴퓨터 이름 및 실행 상태",
        "sys.sec_computer_win7": "컴퓨터 이름, 도메인 및 작업 그룹 설정",
        "sys.sec_activation": "Windows 정품 인증",
        "sys.activated": "Aero7 Glass Suite 정품 인증 완료",
        "sys.product_id": "제품 ID:",
        "sys.learn_more": "온라인에서 자세히 보기...",
        "sys.change_settings": "설정 변경",
        "sys.fullname": "전체 컴퓨터 이름:",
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
        "prog.heading_win7": "프로그램 제거 또는 변경",
        "prog.subtitle": "설치된 RPM 및 Flatpak 패키지를 확인합니다. 열 머리글을 클릭하여 정렬할 수 있습니다.",
        "prog.subtitle_win7": "프로그램을 제거하려면 목록에서 선택한 다음 [제거], [변경] 또는 [복구]를 클릭하십시오.",
        "prog.cmd_organize": "구성",
        "prog.cmd_uninstall": "제거",
        "prog.cmd_change": "변경",
        "prog.cmd_repair": "복구",
        "prog.cmd_clear_filter": "검색 필터 지우기",
        "prog.col_publisher": "게시자",
        "prog.details_all_title": "현재 설치된 프로그램",
        "prog.details_total_size": "전체 크기: {size}",
        "prog.details_publisher": "게시자: {pub}",
        "prog.details_version": "제품 버전: {ver}",
        "prog.details_size": "크기: {size}",
        "prog.details_date": "설치 날짜: {date}",
        "prog.notice_uninstall": "\"{name}\"을(를) 제거하려면 터미널에서 실행하십시오: {cmd}",
        "prog.notice_change": "{name} ({ver}) — {pub}: {summary}",
        "prog.notice_repair": "\"{name}\"을(를) 다시 설치/복구하려면 터미널에서 실행하십시오: {cmd}",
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
        "net.page_heading": "기본 네트워크 정보 보기 및 연결 설정",
        "net.subtitle": "기본 네트워크 정보를 확인하고 실시간 네트워크 어댑터 상태를 조회합니다.",
        "net.sec_map": "기본 네트워크 정보 보기",
        "net.full_map": "전체 맵 보기",
        "net.sec_active_win7": "활성 네트워크 보기",
        "net.connect_disconnect": "연결 또는 연결 끊기",
        "net.access_type": "액세스 형식:",
        "net.access_internet": "인터넷",
        "net.access_local": "인터넷 액세스 없음",
        "net.connections": "연결:",
        "net.work_network": "회사 네트워크",
        "net.sec_change": "네트워크 설정 변경",
        "net.task_setup": "새 연결 또는 네트워크 설정",
        "net.task_setup_desc": "무선, 광대역, 전화 접속, 임시 또는 VPN 연결을 설정하거나 라우터를 구성합니다.",
        "net.task_connect": "네트워크에 연결",
        "net.task_connect_desc": "무선, 유선, 전화 접속 또는 VPN 네트워크에 연결하거나 다시 연결합니다.",
        "net.task_sharing": "공유 및 개인 정보 옵션 선택",
        "net.task_sharing_desc": "네트워크 공유, 방화벽 및 개인 정보 설정을 관리하거나 어댑터 상태를 새로 고칩니다.",
        "net.change_adapter": "어댑터 설정 변경",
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
        "pwr.page_heading": "전원 관리 옵션 선택",
        "pwr.subtitle": "전원 관리 옵션을 선택하고 디스플레이 자동 끄기 시간을 설정합니다.",
        "pwr.intro": "전원 관리 옵션을 사용하면 컴퓨터 성능을 최대화하거나 에너지를 절약할 수 있습니다. 옵션을 선택하여 활성화하거나 전원 설정을 변경하여 사용자 지정하십시오.",
        "pwr.sec_plans": "기본 전원 관리 옵션",
        "pwr.change_plan": "설정 변경",
        "pwr.show_additional": "추가 전원 관리 옵션 표시",
        "pwr.hide_additional": "추가 전원 관리 옵션 숨기기",
        "pwr.sidebar_display": "디스플레이를 끄는 시간 설정",
        "pwr.sidebar_sleep": "컴퓨터가 절전 모드로 전환되는 시간 변경",
        "pwr.brightness_label": "화면 밝기:",
        "pwr.brightness_na": "이 디스플레이에서는 밝기 조절이 지원되지 않습니다",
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
        "reg.tab_formats": "형식",
        "reg.tab_location": "위치",
        "reg.tab_keyboards": "키보드 및 언어",
        "reg.tab_admin": "관리자 옵션",
        "reg.format_label": "형식(F):",
        "reg.sec_dt_formats": "날짜 및 시간 형식",
        "reg.short_date": "간단한 날짜(S):",
        "reg.long_date": "자세한 날짜(L):",
        "reg.short_time": "간단한 시간(H):",
        "reg.long_time": "자세한 시간(O):",
        "reg.first_day": "한 주의 시작 요일(W):",
        "reg.first_day_sun": "일요일",
        "reg.first_day_mon": "월요일",
        "reg.sec_examples": "예제",
        "reg.btn_additional": "추가 설정(D)...",
        "reg.location_hint": "일부 소프트웨어 및 서비스가 현지 정보(뉴스, 날씨 등)를 제공할 수 있도록 현재 위치와 표준 시간대를 확인합니다.",
        "reg.sec_location": "현재 위치 및 표준 시간대",
        "reg.sys_locale": "시스템 로캘:",
        "reg.sec_keyboards": "키보드 및 기타 입력 언어",
        "reg.keyboards_hint": "시스템 설정에서 입력기, 키보드 레이아웃 및 단축키를 구성합니다.",
        "reg.btn_keyboards": "키보드 변경(C)...",
        "reg.sec_display_lang": "표시 언어",
        "reg.sec_welcome": "시작 화면 및 새 사용자 계정",
        "reg.welcome_hint": "현재 사용자 세션 및 데스크톱 환경에 적용된 표시 언어와 국가별 형식입니다.",
        "reg.sec_non_unicode": "유니코드를 지원하지 않는 프로그램용 언어",
        "reg.encoding_label": "시스템 텍스트 인코딩:",
        "reg.sidebar_formats": "날짜, 시간 또는 숫자 형식 변경",
        "reg.sidebar_lang": "표시 언어 변경",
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
        # M13 Shell, Help, Search, System, Programs, Network, Power & Region Dialog
        "nav.addr_history": "이전 위치",
        "help.tooltip": "도움말 보기",
        "help.dialog_title": "제어판 도움말",
        "help.body_default": "제어판에서 시스템 정보, 개인 설정, 하드웨어, 설치된 프로그램 및 국가/언어 설정을 확인하고 변경할 수 있습니다.",
        "help.body_system": "운영 체제 버전, 프로세서, 설치된 메모리, 컴퓨터 이름 및 Aero7 Glass 환경 정보를 확인합니다.",
        "help.body_programs": "목록에서 설치된 RPM 또는 Flatpak 프로그램을 선택하면 상단 명령 모음에 제거, 변경, 복구 명령이 동적으로 표시됩니다.",
        "help.body_network": "활성 네트워크 토폴로지, 어댑터, IPv4 주소를 확인하고 GNOME 네트워크 설정으로 바로 이동할 수 있습니다.",
        "help.body_power": "powerprofilesctl로 전원 관리 옵션을 전환하고 추가 옵션을 펼치거나, 설정 변경에서 화면 끄기 시간과 밝기를 조정합니다.",
        "help.body_region": "날짜/시간 형식, 위치, 키보드 및 Aero7 5개 언어 표시 설정을 구성하고 클래식 4탭 국가 및 언어 대화 상자를 열 수 있습니다.",
        "search.sec_applets": "모든 제어판 항목",
        "sys.sidebar_devmgr": "장치 관리자",
        "sys.sidebar_remote": "원격 설정",
        "sys.sidebar_protect": "시스템 보호",
        "sys.sidebar_advanced": "고급 시스템 설정",
        "sys.notice_hostname": "컴퓨터: {host} ({os}). 장치 이름을 변경하려면 GNOME 시스템 정보 설정을 여세요.",
        "prog.sidebar_updates": "설치된 업데이트 보기",
        "prog.sidebar_features": "시스템 기능 켜기/끄기",
        "prog.cmd_layout": "레이아웃",
        "prog.cmd_details_pane": "세부 정보 창",
        "prog.view_tooltip": "보기 변경",
        "prog.view_details": "자세히",
        "prog.view_compact": "간단히 보기",
        "prog.view_relaxed": "넓은 행 간격",
        "prog.count_win7": "설치된 프로그램 {total}개",
        "net.sidebar_sharing": "고급 공유 설정 변경",
        "net.task_troubleshoot": "문제 해결",
        "net.task_troubleshoot_desc": "네트워크 문제를 진단 및 복구하거나 실시간 어댑터 상태를 확인합니다.",
        "net.diag_ok": "네트워크 진단 정상: {iface} 어댑터가 온라인 상태입니다 ({ip}).",
        "net.diag_offline": "활성 외부 네트워크 어댑터가 감지되지 않았습니다. GNOME 네트워크 설정에서 연결을 구성하세요.",
        "net.conn_status_title": "{iface} 상태",
        "pwr.sidebar_buttons": "전원 단추 작동 설정",
        "pwr.plan_settings_hdr": "설정 변경(디스플레이 및 화면 밝기)",
        "pwr.hide_plan_settings": "접기",
        "reg.open_classic_dialog": "클래식 국가 및 언어 대화 상자 열기...",
        "reg.sort_method_link": "정렬 방법 변경",
        "reg.meaning_symbols_link": "표기법의 의미는 무엇입니까?",
        "reg.symbols_help_body": "yyyy = 4자리 연도, M/MM = 월, d/dd = 일, dddd = 요일, H/HH = 24시간, h = 12시간, mm = 분, ss = 초, tt = 오전/오후.",
        "reg.online_help_link": "언어 및 국가별 형식 변경에 대한 자세한 정보(온라인)",
        "reg.location_label": "현재 위치(C):",
        "reg.btn_copy_settings": "설정 복사(C)...",
        "reg.btn_change_locale": "시스템 로캘 변경(S)...",
        "reg.choose_display_lang": "표시 언어 선택(S):",
        "reg.dialog_ok": "확인",
        "reg.dialog_cancel": "취소",
        "reg.dialog_apply": "적용(A)",
        "reg.additional_info": "현재 시스템 로캘: {locale}  ·  Aero7 표시 언어: {lang}. 시스템 날짜/시간은 GNOME 설정에서 조정할 수 있습니다.",
        "reg.notice_applied": "국가 및 언어 설정이 적용되었습니다.",
    },
}

_ALL_STRINGS: dict[str, dict[str, str]] = {
    lang: {**CP_STRINGS.get(lang, {}), **HW_STRINGS.get(lang, {}), **PERS_STRINGS.get(lang, {})}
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

    xdg_sess = (os.environ.get("XDG_SESSION_TYPE") or "").strip().lower()
    if os.environ.get("WAYLAND_DISPLAY") or xdg_sess == "wayland":
        session_type = "Wayland"
    elif os.environ.get("DISPLAY") or xdg_sess == "x11":
        session_type = "X11"
    elif xdg_sess:
        session_type = xdg_sess.capitalize()
    else:
        session_type = "Wayland"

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
                    "%{NAME}\t%{VERSION}-%{RELEASE}\t%{SIZE}\t%{INSTALLTIME}\t%{VENDOR}\t%{SUMMARY}\n",
                ],
                capture_output=True,
                text=True,
                timeout=25,
                check=False,
            )
            for line in res.stdout.splitlines():
                parts = line.split("\t")
                if len(parts) < 6:
                    continue
                name, ver, sz_s, ts_s, vendor, summary = (p.strip() for p in parts[:6])
                if not vendor or vendor == "(none)":
                    vendor = "AlmaLinux"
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
                        "publisher": vendor,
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
                id_parts = [p for p in fp_id.split(".") if p]
                fp_pub = id_parts[1].capitalize() if len(id_parts) >= 2 else "Flatpak"
                rows.append(
                    {
                        "name": fp_name,
                        "version": fp_ver,
                        "size_bytes": sz_bytes,
                        "size_str": fp_sz_raw or format_bytes(sz_bytes),
                        "install_ts": 0,
                        "install_date": "—",
                        "publisher": f"{fp_pub} (Flatpak)",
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

    ip_bin = (
        shutil.which("ip")
        or ("/usr/sbin/ip" if Path("/usr/sbin/ip").is_file() else None)
        or ("/sbin/ip" if Path("/sbin/ip").is_file() else None)
    )
    if ip_bin:
        try:
            rt = subprocess.run(
                [ip_bin, "-j", "route", "show", "default"],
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
                [ip_bin, "-j", "addr"],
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
        try:
            if cand.is_file():
                avatar_path = cand
                break
        except OSError:
            continue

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


def collect_backlight_info() -> dict[str, Any]:
    """Inspect /sys/class/backlight for hardware display brightness support."""
    root = Path("/sys/class/backlight")
    if root.is_dir():
        try:
            for dev in sorted(root.iterdir()):
                cur_p = dev / "brightness"
                max_p = dev / "max_brightness"
                if cur_p.is_file() and max_p.is_file():
                    cur = int(cur_p.read_text(encoding="utf-8").strip())
                    mx = max(1, int(max_p.read_text(encoding="utf-8").strip()))
                    pct = max(5, min(100, int(round(cur * 100.0 / mx))))
                    writable = os.access(cur_p, os.W_OK) or bool(shutil.which("brightnessctl"))
                    return {
                        "available": True,
                        "writable": writable,
                        "pct": pct,
                        "max_val": mx,
                        "device_path": dev,
                    }
        except Exception:
            pass
    return {"available": False, "writable": False, "pct": 80, "max_val": 100, "device_path": None}


def set_backlight_percent_async(info: dict[str, Any], pct: int) -> None:
    """Apply display brightness via brightnessctl or sysfs without blocking UI."""
    clamped = max(5, min(100, int(pct)))
    bctl = shutil.which("brightnessctl")
    dev_path: Path | None = info.get("device_path")
    max_val = max(1, int(info.get("max_val") or 100))

    def _run() -> None:
        if bctl:
            try:
                subprocess.run([bctl, "set", f"{clamped}%"], timeout=3, check=False)
                return
            except Exception:
                pass
        if dev_path is not None:
            try:
                target = max(1, int(round(max_val * clamped / 100.0)))
                (dev_path / "brightness").write_text(str(target), encoding="utf-8")
            except Exception:
                pass

    threading.Thread(target=_run, daemon=True).start()


_WIN7_FALLBACK_CSS_LOADED = False

_WIN7_FALLBACK_CSS = """
/* Priority-813 fallback rules for Track B-1 frozen classes (overridden by controlpanel.css @ 815) */
button.cp-win7-cat-title > label {
  color: #006e12;
  font-size: 11.4pt;
  font-weight: 500;
}
button.cp-win7-cat-title:hover > label {
  color: #008818;
  text-decoration-line: underline;
}
button.cp-win7-link {
  padding: 1px 2px;
  margin: 0;
  border: none;
  border-radius: 2px;
  background-color: transparent;
  background-image: none;
  box-shadow: none;
  color: #0066cc;
  font-size: 9pt;
  font-weight: 400;
}
button.cp-win7-link:hover {
  color: #1680eb;
  text-decoration-line: underline;
}
.cp-win7-section {
  margin-top: 10px;
  margin-bottom: 5px;
}
.cp-win7-sys-sidebar {
  min-width: 204px;
  background-color: transparent;
  background-image: none;
  border-right: 1px solid #c5d7ea;
}
.cp-win7-net-topology {
  padding: 10px 8px 14px 8px;
  background-color: #ffffff;
  background-image: none;
  border: none;
  box-shadow: none;
}
.cp-win7-cmdbar {
  min-height: 30px;
  padding: 2px 10px;
  background-color: #eef4fb;
  background-image: linear-gradient(
    to bottom,
    #f9fcff 0%,
    #eef5fd 48%,
    #e2eefb 50%,
    #eff6fe 100%
  );
  border-top: 1px solid #d5e2f0;
  border-bottom: 1px solid #b8cae0;
}
button.cp-win7-cmd-btn {
  min-height: 24px;
  padding: 2px 10px;
  margin: 1px 1px;
  border-radius: 2px;
  border: 1px solid transparent;
  background-color: transparent;
  background-image: none;
  box-shadow: none;
  color: #1c324a;
  font-size: 9pt;
  font-weight: 400;
}
button.cp-win7-cmd-btn:hover {
  border-color: #8abce6;
  background-image: linear-gradient(to bottom, #f6fbff 0%, #ddf0fe 50%, #cde7fd 100%);
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.92);
  color: #0c2642;
}
button.cp-win7-cmd-btn:disabled {
  color: #8896a4;
}
.cp-win7-cmd-sep {
  min-width: 1px;
  min-height: 16px;
  margin: 4px 4px;
  background-color: #c2d2e4;
}
.cp-win7-sunken-list {
  border: 1px solid #b5c4d4;
  border-top-color: #96a8bc;
  border-radius: 0;
  background-color: #ffffff;
}
.cp-win7-groupbox {
  padding: 8px 12px 10px 12px;
  border-radius: 2px;
  border: 1px solid #d5dfe5;
  background-color: #ffffff;
}
.cp-win7-tab-sheet {
  padding: 14px 16px 14px 16px;
  background-color: #ffffff;
}
.cp-win7-divider {
  min-height: 1px;
  margin: 8px 0;
  background-color: #e2ebf4;
}
button.cp-win7-expand-btn {
  min-width: 20px;
  min-height: 20px;
  padding: 0;
  border-radius: 99px;
  border: 1px solid #9cb4cc;
  background-image: linear-gradient(to bottom, #ffffff 0%, #e4eef9 100%);
  color: #204a78;
  font-size: 9pt;
}
button.cp-win7-expand-btn:hover {
  border-color: #3c7fb1;
  background-image: linear-gradient(to bottom, #f0f9ff 0%, #cde9fc 100%);
}
scale.aero7-win7-scale trough {
  min-height: 4px;
  border-radius: 1px;
  border: 1px solid #b0b8c0;
  background-color: #e6eaee;
}
scale.aero7-win7-scale highlight {
  background-color: #3399ff;
}
scale.aero7-win7-scale slider {
  min-width: 11px;
  min-height: 18px;
  margin: -7px 0;
  border-radius: 2px;
  border: 1px solid #6e7b88;
  background-image: linear-gradient(to bottom, #ffffff 0%, #e6edf5 50%, #cfdbe8 100%);
}
"""


def _ensure_win7_fallback_css() -> None:
    """Install low-priority (813) fallback styles for frozen Track B-1 CSS classes."""
    global _WIN7_FALLBACK_CSS_LOADED
    if _WIN7_FALLBACK_CSS_LOADED:
        return
    display = Gdk.Display.get_default()
    if display is None:
        return
    try:
        provider = Gtk.CssProvider()
        provider.load_from_data(_WIN7_FALLBACK_CSS.encode("utf-8"))
        Gtk.StyleContext.add_provider_for_display(
            display,
            provider,
            Gtk.STYLE_PROVIDER_PRIORITY_USER + 13,
        )
        _WIN7_FALLBACK_CSS_LOADED = True
    except Exception:
        pass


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


def make_uac_shield_icon(size: int = 15) -> Gtk.DrawingArea:
    """Clean-room glossy Windows 7 4-quadrant UAC security shield mini-icon."""
    da = Gtk.DrawingArea()
    da.set_content_width(size)
    da.set_content_height(size)
    da.set_halign(Gtk.Align.CENTER)
    da.set_valign(Gtk.Align.CENTER)

    def _draw(_a: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        if w <= 0 or h <= 0:
            return
        cx = w * 0.5
        pad = 1.1
        top_y = pad + 0.6
        mid_y = h * 0.54
        bot_y = h - pad
        left_x = pad + 0.8
        right_x = w - pad - 0.8

        def _shield_path() -> None:
            cr.move_to(cx, top_y)
            cr.curve_to(cx + (right_x - cx) * 0.55, top_y + 0.6, right_x, top_y + 1.4, right_x, top_y + 2.2)
            cr.line_to(right_x, mid_y)
            cr.curve_to(right_x, h * 0.78, cx + 2.2, bot_y - 0.8, cx, bot_y)
            cr.curve_to(cx - 2.2, bot_y - 0.8, left_x, h * 0.78, left_x, mid_y)
            cr.line_to(left_x, top_y + 2.2)
            cr.curve_to(left_x, top_y + 1.4, cx - (cx - left_x) * 0.55, top_y + 0.6, cx, top_y)
            cr.close_path()

        cr.save()
        _shield_path()
        cr.clip()

        # Classic 4-quadrant blue & gold UAC shield faces
        # Top-left: sapphire blue
        g_tl = cairo.LinearGradient(left_x, top_y, cx, mid_y)
        g_tl.add_color_stop_rgb(0.0, 0.25, 0.58, 0.94)
        g_tl.add_color_stop_rgb(1.0, 0.08, 0.34, 0.74)
        cr.rectangle(0, 0, cx, mid_y)
        cr.set_source(g_tl)
        cr.fill()

        # Top-right: warm gold
        g_tr = cairo.LinearGradient(cx, top_y, right_x, mid_y)
        g_tr.add_color_stop_rgb(0.0, 1.00, 0.86, 0.28)
        g_tr.add_color_stop_rgb(1.0, 0.92, 0.66, 0.08)
        cr.rectangle(cx, 0, w - cx, mid_y)
        cr.set_source(g_tr)
        cr.fill()

        # Bottom-left: warm gold
        g_bl = cairo.LinearGradient(left_x, mid_y, cx, bot_y)
        g_bl.add_color_stop_rgb(0.0, 0.98, 0.80, 0.22)
        g_bl.add_color_stop_rgb(1.0, 0.84, 0.56, 0.06)
        cr.rectangle(0, mid_y, cx, h - mid_y)
        cr.set_source(g_bl)
        cr.fill()

        # Bottom-right: sapphire blue
        g_br = cairo.LinearGradient(cx, mid_y, right_x, bot_y)
        g_br.add_color_stop_rgb(0.0, 0.16, 0.48, 0.88)
        g_br.add_color_stop_rgb(1.0, 0.05, 0.26, 0.62)
        cr.rectangle(cx, mid_y, w - cx, h - mid_y)
        cr.set_source(g_br)
        cr.fill()

        # Crisp internal quadrant divider cross
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.62)
        cr.set_line_width(0.8)
        cr.move_to(cx, top_y)
        cr.line_to(cx, bot_y)
        cr.move_to(left_x, mid_y)
        cr.line_to(right_x, mid_y)
        cr.stroke()

        # Upper glossy glass highlight
        gloss = cairo.LinearGradient(0, top_y, 0, mid_y)
        gloss.add_color_stop_rgba(0.0, 1.0, 1.0, 1.0, 0.52)
        gloss.add_color_stop_rgba(1.0, 1.0, 1.0, 1.0, 0.05)
        cr.rectangle(0, top_y, w, (mid_y - top_y) * 0.85)
        cr.set_source(gloss)
        cr.fill()
        cr.restore()

        # Crisp silver-steel outer rim
        _shield_path()
        cr.set_source_rgba(0.28, 0.36, 0.46, 0.88)
        cr.set_line_width(1.0)
        cr.stroke()

    da.set_draw_func(_draw)
    return da


def make_sys_sidebar_aurora() -> Gtk.DrawingArea:
    """Authentic Win7 System Properties vertical #F1F5FB pane with sweeping bottom aurora waves."""
    area = Gtk.DrawingArea()
    area.set_hexpand(True)
    area.set_vexpand(True)

    def _draw(_a: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        if w <= 0 or h <= 0:
            return
        # Base vertical #F1F5FB ice-blue Win7 sidebar gradient
        bg = cairo.LinearGradient(0, 0, 0, h)
        bg.add_color_stop_rgb(0.0, 0.945, 0.961, 0.984)   # #F1F5FB
        bg.add_color_stop_rgb(0.55, 0.922, 0.951, 0.988)
        bg.add_color_stop_rgb(0.84, 0.863, 0.925, 0.980)
        bg.add_color_stop_rgb(1.0, 0.788, 0.892, 0.969)
        cr.rectangle(0, 0, w, h)
        cr.set_source(bg)
        cr.fill()

        # Bottom-left turquoise-cyan Win7 aurora luminous bloom
        glow = cairo.RadialGradient(w * 0.14, h * 0.94, 4.0, w * 0.24, h * 0.86, max(w, h) * 0.58)
        glow.add_color_stop_rgba(0.0, 0.18, 0.68, 0.90, 0.34)
        glow.add_color_stop_rgba(0.42, 0.32, 0.76, 0.94, 0.18)
        glow.add_color_stop_rgba(1.0, 0.52, 0.84, 0.98, 0.0)
        cr.rectangle(0, 0, w, h)
        cr.set_source(glow)
        cr.fill()

        # Primary diagonal sweeping aurora wave band (lower half)
        cr.save()
        cr.move_to(0, h * 0.56)
        cr.curve_to(w * 0.36, h * 0.44, w * 0.66, h * 0.76, w, h * 0.62)
        cr.line_to(w, h)
        cr.line_to(0, h)
        cr.close_path()
        ribbon1 = cairo.LinearGradient(0, h * 0.48, w, h)
        ribbon1.add_color_stop_rgba(0.0, 0.44, 0.80, 0.96, 0.26)
        ribbon1.add_color_stop_rgba(0.52, 0.24, 0.64, 0.90, 0.22)
        ribbon1.add_color_stop_rgba(1.0, 0.78, 0.92, 0.99, 0.16)
        cr.set_source(ribbon1)
        cr.fill()
        cr.restore()

        # Secondary lower sweeping wave crest (classic Win7 curved aurora fold)
        cr.save()
        cr.move_to(0, h * 0.76)
        cr.curve_to(w * 0.32, h * 0.68, w * 0.72, h * 0.88, w, h * 0.73)
        cr.line_to(w, h)
        cr.line_to(0, h)
        cr.close_path()
        ribbon2 = cairo.LinearGradient(0, h * 0.70, w, h)
        ribbon2.add_color_stop_rgba(0.0, 0.20, 0.64, 0.88, 0.20)
        ribbon2.add_color_stop_rgba(0.60, 0.38, 0.78, 0.95, 0.24)
        ribbon2.add_color_stop_rgba(1.0, 0.92, 0.97, 1.0, 0.14)
        cr.set_source(ribbon2)
        cr.fill()
        cr.restore()

        # Crisp white-ice specular silk arcs sweeping diagonally
        cr.save()
        cr.move_to(0, h * 0.56)
        cr.curve_to(w * 0.36, h * 0.44, w * 0.66, h * 0.76, w, h * 0.62)
        cr.set_line_width(1.6)
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.68)
        cr.stroke()

        cr.move_to(w * 0.08, h * 0.98)
        cr.curve_to(w * 0.34, h * 0.66, w * 0.70, h * 0.56, w, h * 0.34)
        cr.set_line_width(1.4)
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.56)
        cr.stroke()
        cr.restore()

        # Crisp inner right highlight beside the separator border
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.82)
        cr.set_line_width(1.0)
        cr.move_to(w - 0.5, 0)
        cr.line_to(w - 0.5, h)
        cr.stroke()

    area.set_draw_func(_draw)
    return area


def make_sys_edition_orb() -> Gtk.DrawingArea:
    """100% original clean-room 96px glossy Aero7 edition glass orb for System Properties."""
    da = Gtk.DrawingArea()
    da.set_content_width(96)
    da.set_content_height(96)
    da.set_halign(Gtk.Align.END)
    da.set_valign(Gtk.Align.START)

    def _draw(_a: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        cx, cy = w / 2.0, h / 2.0
        r = min(w, h) / 2.0 - 4.0

        # Soft ambient drop shadow
        sh = cairo.RadialGradient(cx, cy + 3.5, r * 0.52, cx, cy + 3.5, r + 4.0)
        sh.add_color_stop_rgba(0.0, 0.04, 0.14, 0.30, 0.36)
        sh.add_color_stop_rgba(1.0, 0.04, 0.14, 0.30, 0.0)
        cr.arc(cx, cy + 3.5, r + 4.0, 0, 2 * math.pi)
        cr.set_source(sh)
        cr.fill()

        # Deep sapphire-to-cyan glossy glass sphere base
        sph = cairo.RadialGradient(cx - r * 0.22, cy - r * 0.28, r * 0.08, cx, cy, r)
        sph.add_color_stop_rgb(0.0, 0.34, 0.70, 0.98)
        sph.add_color_stop_rgb(0.52, 0.08, 0.30, 0.64)
        sph.add_color_stop_rgb(0.86, 0.03, 0.14, 0.34)
        sph.add_color_stop_rgb(1.0, 0.14, 0.44, 0.74)
        cr.arc(cx, cy, r, 0, 2 * math.pi)
        cr.set_source(sph)
        cr.fill()

        # Bottom cyan inner refraction glow
        glow = cairo.RadialGradient(cx, cy + r * 0.64, 2.0, cx, cy + r * 0.56, r * 0.68)
        glow.add_color_stop_rgba(0.0, 0.48, 0.94, 1.0, 0.76)
        glow.add_color_stop_rgba(1.0, 0.20, 0.72, 0.98, 0.0)
        cr.save()
        cr.arc(cx, cy, r - 1.5, 0, 2 * math.pi)
        cr.clip()
        cr.rectangle(0, 0, w, h)
        cr.set_source(glow)
        cr.fill()

        # 4-pane luminous clean-room Aero7 diamond-wave crystal jewel
        panes = [
            (-1, -1, (0.95, 0.34, 0.18), (1.00, 0.62, 0.40)),  # Coral
            (1, -1, (0.46, 0.80, 0.20), (0.72, 0.94, 0.42)),   # Meadow
            (-1, 1, (0.14, 0.64, 0.98), (0.48, 0.86, 1.00)),   # Sky
            (1, 1, (0.98, 0.76, 0.12), (1.00, 0.90, 0.46)),    # Sun
        ]
        gap = 2.8
        pw = r * 0.44
        ph = r * 0.40
        for sx, sy, c_dark, c_light in panes:
            x0 = cx + (gap if sx > 0 else -gap - pw)
            y0 = cy + (gap if sy > 0 else -gap - ph) - 1.0
            wave = -2.4 if sx < 0 else 2.4
            cr.move_to(x0, y0 + wave)
            cr.curve_to(x0 + pw * 0.4, y0 - wave, x0 + pw * 0.6, y0 + wave, x0 + pw, y0 - wave * 0.4)
            cr.line_to(x0 + pw - 1.6, y0 + ph - wave * 0.4)
            cr.curve_to(x0 + pw * 0.6, y0 + ph + wave, x0 + pw * 0.4, y0 + ph - wave, x0 - 1.6, y0 + ph + wave)
            cr.close_path()
            pg = cairo.LinearGradient(x0, y0, x0 + pw, y0 + ph)
            pg.add_color_stop_rgba(0.0, *c_light, 0.96)
            pg.add_color_stop_rgba(1.0, *c_dark, 0.96)
            cr.set_source(pg)
            cr.fill()

        # Curved upper glass dome highlight
        cr.arc(cx, cy - r * 0.56, r * 0.92, 0.15 * math.pi, 0.85 * math.pi)
        gloss = cairo.LinearGradient(0, cy - r, 0, cy + 2.0)
        gloss.add_color_stop_rgba(0.0, 1.0, 1.0, 1.0, 0.72)
        gloss.add_color_stop_rgba(0.65, 1.0, 1.0, 1.0, 0.20)
        gloss.add_color_stop_rgba(1.0, 1.0, 1.0, 1.0, 0.0)
        cr.set_source(gloss)
        cr.fill()
        cr.restore()

        # Outer silver-blue glass rim
        cr.arc(cx, cy, r, 0, 2 * math.pi)
        cr.set_source_rgba(0.54, 0.76, 0.96, 0.88)
        cr.set_line_width(1.6)
        cr.stroke()

    da.set_draw_func(_draw)
    return da


def make_sys_genuine_badge() -> Gtk.DrawingArea:
    """100% original clean-room 96x34px metallic Aero7 Glass genuine seal plaque."""
    da = Gtk.DrawingArea()
    da.set_content_width(96)
    da.set_content_height(34)
    da.set_halign(Gtk.Align.END)
    da.set_valign(Gtk.Align.CENTER)

    def _draw(_a: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        rad = 3.0
        # Rounded rectangle path
        cr.new_sub_path()
        cr.arc(w - rad - 0.8, rad + 0.8, rad, -math.pi / 2, 0)
        cr.arc(w - rad - 0.8, h - rad - 0.8, rad, 0, math.pi / 2)
        cr.arc(rad + 0.8, h - rad - 0.8, rad, math.pi / 2, math.pi)
        cr.arc(rad + 0.8, rad + 0.8, rad, math.pi, 3 * math.pi / 2)
        cr.close_path()

        bg = cairo.LinearGradient(0, 0, w, h)
        bg.add_color_stop_rgb(0.0, 0.14, 0.44, 0.80)
        bg.add_color_stop_rgb(0.48, 0.08, 0.28, 0.60)
        bg.add_color_stop_rgb(1.0, 0.04, 0.16, 0.40)
        cr.set_source(bg)
        cr.fill_preserve()

        # Subtle metallic border
        cr.set_source_rgba(0.60, 0.82, 0.98, 0.90)
        cr.set_line_width(1.0)
        cr.stroke()

        # Upper glass reflection strip
        gloss = cairo.LinearGradient(0, 1, 0, h * 0.50)
        gloss.add_color_stop_rgba(0.0, 1.0, 1.0, 1.0, 0.40)
        gloss.add_color_stop_rgba(1.0, 1.0, 1.0, 1.0, 0.04)
        cr.rectangle(2, 1.5, w - 4, h * 0.46)
        cr.set_source(gloss)
        cr.fill()

        # Luminous cyan star seal on top-right
        sx, sy = w - 12.0, 10.5
        cr.save()
        cr.set_source_rgba(0.88, 0.98, 1.0, 0.96)
        for i in range(5):
            ang = i * (2 * math.pi / 5.0) - math.pi / 2.0
            ang2 = ang + math.pi / 5.0
            ox, oy = sx + math.cos(ang) * 5.0, sy + math.sin(ang) * 5.0
            ix, iy = sx + math.cos(ang2) * 2.1, sy + math.sin(ang2) * 2.1
            if i == 0:
                cr.move_to(ox, oy)
            else:
                cr.line_to(ox, oy)
            cr.line_to(ix, iy)
        cr.close_path()
        cr.fill()
        cr.restore()

        # Clean-room seal caption
        cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        cr.set_font_size(9.4)
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.move_to(7, 15.5)
        cr.show_text("Aero7 Glass")
        cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
        cr.set_font_size(6.6)
        cr.set_source_rgba(0.82, 0.94, 1.0, 0.94)
        cr.move_to(7, 26.5)
        cr.show_text("VERIFIED · GENUINE")

    da.set_draw_func(_draw)
    return da


def make_net_connector(connected: bool, height: int = 38) -> Gtk.DrawingArea:
    """Authentic Win7 thin horizontal steel-blue connector line between Network Map nodes."""
    da = Gtk.DrawingArea()
    da.set_content_width(88)
    da.set_content_height(height)
    da.set_hexpand(True)
    da.set_valign(Gtk.Align.START)

    def _draw(_a: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        # Align cleanly with the vertical midpoint of the 36-40px node icon
        cy = min(20.0, h * 0.5)
        if connected:
            cr.set_source_rgba(0.55, 0.67, 0.78, 0.95)
            cr.set_line_width(1.6)
            cr.move_to(6, cy)
            cr.line_to(w - 6, cy)
            cr.stroke()
            # Delicate 1px ice highlight underneath for crisp Win7 render
            cr.set_source_rgba(0.84, 0.91, 0.97, 0.75)
            cr.set_line_width(1.0)
            cr.move_to(6, cy + 1.2)
            cr.line_to(w - 6, cy + 1.2)
            cr.stroke()
        else:
            cr.set_source_rgba(0.68, 0.73, 0.78, 0.90)
            cr.set_line_width(1.5)
            cr.move_to(6, cy)
            cr.line_to(w - 6, cy)
            cr.stroke()

            # Classic Win7 crisp red circular X badge at midpoint
            cx = w / 2.0
            cr.arc(cx, cy, 8.0, 0, 2 * math.pi)
            cr.set_source_rgb(0.84, 0.18, 0.16)
            cr.fill()
            cr.arc(cx, cy, 8.0, 0, 2 * math.pi)
            cr.set_source_rgb(0.62, 0.10, 0.08)
            cr.set_line_width(1.0)
            cr.stroke()
            cr.set_source_rgb(1.0, 1.0, 1.0)
            cr.set_line_width(1.8)
            cr.move_to(cx - 3.2, cy - 3.2)
            cr.line_to(cx + 3.2, cy + 3.2)
            cr.move_to(cx + 3.2, cy - 3.2)
            cr.line_to(cx - 3.2, cy + 3.2)
            cr.stroke()

    da.set_draw_func(_draw)
    return da


def make_analog_clock_widget(size: int = 88) -> Gtk.DrawingArea:
    """Authentic Windows 7 Control Panel porcelain-and-aqua analog clock face."""
    da = Gtk.DrawingArea()
    da.set_content_width(size)
    da.set_content_height(size)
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
        publisher: str = "",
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
        self.publisher = publisher or source


_REGION_SHORT_DATE_PATTERNS = (
    "yyyy/M/d",
    "yyyy-MM-dd",
    "M/d/yyyy",
    "dd/MM/yyyy",
)
_REGION_LONG_DATE_PATTERNS = (
    "yyyy'年'M'月'd'日'",
    "yyyy'年'M'月'd'日' dddd",
    "dddd, MMMM d, yyyy",
)
_REGION_SHORT_TIME_PATTERNS = (
    "H:mm",
    "HH:mm",
    "h:mm tt",
)
_REGION_LONG_TIME_PATTERNS = (
    "H:mm:ss",
    "HH:mm:ss",
    "h:mm:ss tt",
)
_REGION_LOCATIONS = (
    ("CN", "China / 中国"),
    ("US", "United States / 美国"),
    ("TW", "Taiwan / 中国台湾"),
    ("JP", "Japan / 日本"),
    ("KR", "South Korea / 韩国"),
    ("GB", "United Kingdom / 英国"),
    ("DE", "Germany / 德国"),
    ("FR", "France / 法国"),
    ("CA", "Canada / 加拿大"),
    ("AU", "Australia / 澳大利亚"),
)


def format_region_preview(
    lang: str,
    now: datetime.datetime,
    *,
    short_date_pat: str = "yyyy/M/d",
    long_date_pat: str = "yyyy'年'M'月'd'日'",
    short_time_pat: str = "H:mm",
    long_time_pat: str = "H:mm:ss",
) -> dict[str, str]:
    """Render authentic Windows 7 Region & Language format preview samples."""
    if short_date_pat == "yyyy-MM-dd":
        sd = now.strftime("%Y-%m-%d")
    elif short_date_pat == "M/d/yyyy":
        sd = f"{now.month}/{now.day}/{now.year}"
    elif short_date_pat == "dd/MM/yyyy":
        sd = now.strftime("%d/%m/%Y")
    else:
        sd = f"{now.year}/{now.month}/{now.day}"

    if lang in ("zh-CN", "zh-TW"):
        wk = ("星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日")[now.weekday()]
        if "dddd" in long_date_pat:
            ld = f"{now.year}年{now.month}月{now.day}日 {wk}"
        elif "MMMM" in long_date_pat:
            ld = now.strftime("%A, %B %d, %Y")
        else:
            ld = f"{now.year}年{now.month}月{now.day}日"
    elif lang == "ja":
        wk = ("月", "火", "水", "木", "金", "土", "日")[now.weekday()]
        if "dddd" in long_date_pat:
            ld = f"{now.year}年{now.month}月{now.day}日 ({wk})"
        elif "MMMM" in long_date_pat:
            ld = now.strftime("%A, %B %d, %Y")
        else:
            ld = f"{now.year}年{now.month}月{now.day}日"
    elif lang == "ko":
        wk = ("월요일", "화요일", "수요일", "목요일", "금요일", "토요일", "일요일")[now.weekday()]
        if "MMMM" in long_date_pat:
            ld = now.strftime("%A, %B %d, %Y")
        elif "dddd" in long_date_pat:
            ld = f"{now.year}년 {now.month}월 {now.day}일 {wk}"
        else:
            ld = f"{now.year}년 {now.month}월 {now.day}일"
    else:
        if "年" in long_date_pat:
            ld = f"{now.year}年{now.month}月{now.day}日"
        else:
            ld = now.strftime("%A, %B %d, %Y")

    hr12 = now.hour % 12 or 12
    ampm = "AM" if now.hour < 12 else "PM"
    if short_time_pat == "HH:mm":
        st = now.strftime("%H:%M")
    elif short_time_pat == "h:mm tt":
        st = f"{hr12}:{now.minute:02d} {ampm}"
    else:
        st = f"{now.hour}:{now.minute:02d}"

    if long_time_pat == "HH:mm:ss":
        lt = now.strftime("%H:%M:%S")
    elif long_time_pat == "h:mm:ss tt":
        lt = f"{hr12}:{now.minute:02d}:{now.second:02d} {ampm}"
    else:
        lt = f"{now.hour}:{now.minute:02d}:{now.second:02d}"

    return {
        "short_date": sd,
        "long_date": ld,
        "short_time": st,
        "long_time": lt,
    }


class Aero7RegionPropertiesDialog(Aero7PropertySheetDialog):
    """
    1:1 Windows 7 Ultimate Region and Language (intl.cpl) 4-tab modal Property Sheet:
      - Inherits M12 Aero7PropertySheetDialog (single crimson X close pill, #F0F0F0 sheet,
        white-surface flush tabs, #003399 GroupBoxes, right-aligned OK / Cancel / Apply(A))
      - Tabs: Formats / Location / Keyboards and Languages / Administrative
      - Live dirty-state tracking: Cancel discards staged edits; Apply / OK commits live
        5-language Aero7 GSettings (`theme-language` / `plugin-language`) and format prefs.
    """

    def __init__(
        self,
        parent_win: Aero7ControlPanelWindow,
        initial_tab: int = 0,
    ) -> None:
        self._parent_win = parent_win
        t = parent_win.i18n.t
        super().__init__(
            parent_win,
            title=t("app.region"),
            icon_name="aero7-cp-clock",
            width=418,
            height=518,
            modal=True,
            resizable=False,
            white_client=False,
            ok_label=t("reg.dialog_ok"),
            cancel_label=t("reg.dialog_cancel"),
            apply_label=t("reg.dialog_apply"),
            show_apply=True,
        )
        self.add_css_class("cp-region-props-dialog")
        self._syncing_dlg = True
        self._dlg_clock_timer_id: int = 0
        self._sample_labels: dict[str, Gtk.Label] = {}

        # Read current GSettings & saved preferences
        cur_theme_lang = "auto"
        cur_plugin_lang = "auto"
        if parent_win.gsettings is not None:
            try:
                cur_theme_lang = parent_win.gsettings.get_string("theme-language") or "auto"
            except Exception:
                pass
            try:
                cur_plugin_lang = parent_win.gsettings.get_string("plugin-language") or "auto"
            except Exception:
                pass

        self._staged_theme_lang: str = cur_theme_lang if cur_theme_lang in LANG_CODES else "auto"
        self._staged_plugin_lang: str = cur_plugin_lang if cur_plugin_lang in LANG_CODES else "auto"

        prefs = parent_win._region_prefs
        eff_lang = parent_win.i18n.lang
        default_sd = 2 if eff_lang == "en" else (1 if eff_lang == "ko" else 0)
        default_ld = 2 if eff_lang == "en" else 0
        default_st = 1 if eff_lang in ("en", "ko") else 0
        default_lt = 1 if eff_lang in ("en", "ko") else 0
        default_loc = {"zh-CN": 0, "en": 1, "zh-TW": 2, "ja": 3, "ko": 4}.get(eff_lang, 0)

        self._staged_sd_idx: int = int(prefs.get("sd_idx", default_sd))
        self._staged_ld_idx: int = int(prefs.get("ld_idx", default_ld))
        self._staged_st_idx: int = int(prefs.get("st_idx", default_st))
        self._staged_lt_idx: int = int(prefs.get("lt_idx", default_lt))
        self._staged_fday_idx: int = int(prefs.get("fday_idx", 0))
        self._staged_loc_idx: int = int(prefs.get("loc_idx", default_loc))

        lang_labels = [
            t("reg.lang_auto"),
            "English (United States)",
            "中文(简体，中国)",
            "中文(繁體，台灣)",
            "日本語 (日本)",
            "한국어 (대한민국)",
        ]
        rinfo = collect_region_info()
        sys_locale = os.environ.get("LC_ALL") or os.environ.get("LANG") or "en_US.UTF-8"

        def _make_inline_rule(text: str) -> Gtk.Box:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            row.set_margin_top(4)
            row.set_margin_bottom(2)
            lbl = Gtk.Label(label=text, xalign=0.0)
            lbl.add_css_class("cp-section-title")
            lbl.set_valign(Gtk.Align.CENTER)
            row.append(lbl)
            rule = Gtk.Box()
            rule.add_css_class("cp-section-rule")
            rule.set_hexpand(True)
            rule.set_valign(Gtk.Align.CENTER)
            row.append(rule)
            return row

        def _make_dlg_link(label: str, cb: Callable[[], Any]) -> Gtk.Button:
            btn = Gtk.Button()
            btn.add_css_class("cp-win7-link")
            btn.set_halign(Gtk.Align.START)
            btn.set_focus_on_click(False)
            btn.set_cursor_from_name("pointer")
            lbl = Gtk.Label(label=label, xalign=0.0)
            lbl.set_wrap(True)
            btn.set_child(lbl)
            btn.connect("clicked", lambda _b: cb())
            return btn

        # ---- Tab 0: Formats ----
        tab_fmt = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        fmt_lbl = Gtk.Label(label=t("reg.format_label"), xalign=0.0)
        fmt_lbl.add_css_class("cp-field-val")
        tab_fmt.append(fmt_lbl)

        self._dd_fmt_lang = Gtk.DropDown.new_from_strings(lang_labels)
        self._dd_fmt_lang.add_css_class("cp-dropdown")
        self._dd_fmt_lang.set_hexpand(True)
        self._dd_fmt_lang.set_selected(LANG_CODES.index(self._staged_theme_lang))
        tab_fmt.append(self._dd_fmt_lang)

        sort_link = _make_dlg_link(
            t("reg.sort_method_link"),
            lambda: show_aero7_info_dialog(
                self,
                title=t("app.region"),
                heading=t("reg.sort_method_link"),
                message=t("reg.additional_info", locale=sys_locale, lang=self._effective_preview_lang()),
                icon_name="aero7-cp-clock",
                ok_label=t("reg.dialog_ok"),
                width=390,
            ),
        )
        tab_fmt.append(sort_link)

        tab_fmt.append(_make_inline_rule(t("reg.sec_dt_formats")))

        def _add_combo_row(
            parent_box: Gtk.Box,
            label_text: str,
            items: tuple[str, ...] | list[str],
            selected_idx: int,
            on_change: Callable[[int], None],
        ) -> Gtk.DropDown:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            kl = Gtk.Label(label=label_text, xalign=0.0)
            kl.add_css_class("cp-field-val")
            kl.set_size_request(108, -1)
            row.append(kl)
            dd = Gtk.DropDown.new_from_strings(list(items))
            dd.add_css_class("cp-dropdown")
            dd.set_hexpand(True)
            dd.set_selected(max(0, min(len(items) - 1, selected_idx)))

            def _changed(drop: Gtk.DropDown, _pspec: Any) -> None:
                if self._syncing_dlg:
                    return
                on_change(int(drop.get_selected()))
                self._refresh_examples()
                self.set_dirty(True)

            dd.connect("notify::selected", _changed)
            row.append(dd)
            parent_box.append(row)
            return dd

        self._dd_sd = _add_combo_row(
            tab_fmt,
            t("reg.short_date"),
            _REGION_SHORT_DATE_PATTERNS,
            self._staged_sd_idx,
            lambda idx: setattr(self, "_staged_sd_idx", idx),
        )
        self._dd_ld = _add_combo_row(
            tab_fmt,
            t("reg.long_date"),
            _REGION_LONG_DATE_PATTERNS,
            self._staged_ld_idx,
            lambda idx: setattr(self, "_staged_ld_idx", idx),
        )
        self._dd_st = _add_combo_row(
            tab_fmt,
            t("reg.short_time"),
            _REGION_SHORT_TIME_PATTERNS,
            self._staged_st_idx,
            lambda idx: setattr(self, "_staged_st_idx", idx),
        )
        self._dd_lt = _add_combo_row(
            tab_fmt,
            t("reg.long_time"),
            _REGION_LONG_TIME_PATTERNS,
            self._staged_lt_idx,
            lambda idx: setattr(self, "_staged_lt_idx", idx),
        )
        self._dd_fday = _add_combo_row(
            tab_fmt,
            t("reg.first_day"),
            (t("reg.first_day_sun"), t("reg.first_day_mon")),
            self._staged_fday_idx,
            lambda idx: setattr(self, "_staged_fday_idx", idx),
        )

        sym_link = _make_dlg_link(
            t("reg.meaning_symbols_link"),
            lambda: show_aero7_info_dialog(
                self,
                title=t("reg.meaning_symbols_link"),
                heading=t("reg.sec_dt_formats"),
                message=t("reg.symbols_help_body"),
                icon_name="dialog-information",
                ok_label=t("reg.dialog_ok"),
                width=410,
            ),
        )
        tab_fmt.append(sym_link)

        # Classic Win32 Examples GroupBox
        ex_outer, ex_inner = self.make_groupbox(t("reg.sec_examples"))
        ex_inner.set_spacing(3)
        for key_id, lbl_key in (
            ("short_date", "reg.short_date"),
            ("long_date", "reg.long_date"),
            ("short_time", "reg.short_time"),
            ("long_time", "reg.long_time"),
        ):
            r = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            kl = Gtk.Label(label=t(lbl_key).replace("(S)", "").replace("(L)", "").replace("(H)", "").replace("(O)", ""), xalign=0.0)
            kl.add_css_class("cp-field-val")
            kl.set_size_request(96, -1)
            r.append(kl)
            vl = Gtk.Label(label="", xalign=0.0)
            vl.add_css_class("cp-field-val")
            vl.set_selectable(True)
            vl.set_hexpand(True)
            r.append(vl)
            ex_inner.append(r)
            self._sample_labels[key_id] = vl
        tab_fmt.append(ex_outer)

        add_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        add_row.set_halign(Gtk.Align.END)
        btn_add_set = Gtk.Button(label=t("reg.btn_additional"))
        btn_add_set.add_css_class("aero7-win7-btn")
        btn_add_set.connect(
            "clicked",
            lambda _b: show_aero7_info_dialog(
                self,
                title=t("reg.btn_additional").rstrip("."),
                heading=t("reg.sec_dt_formats"),
                message=t("reg.additional_info", locale=sys_locale, lang=self._effective_preview_lang()),
                icon_name="aero7-cp-clock",
                ok_label=t("reg.dialog_ok"),
                width=410,
            ),
        )
        add_row.append(btn_add_set)
        tab_fmt.append(add_row)

        fmt_spacer = Gtk.Box()
        fmt_spacer.set_vexpand(True)
        tab_fmt.append(fmt_spacer)

        tab_fmt.append(
            _make_dlg_link(
                t("reg.online_help_link"),
                lambda: parent_win._show_page_help("region"),
            )
        )
        self.add_tab(t("reg.tab_formats"), tab_fmt)

        # ---- Tab 1: Location ----
        tab_loc = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        loc_hint = Gtk.Label(label=t("reg.location_hint"), xalign=0.0)
        loc_hint.add_css_class("cp-page-subtitle")
        loc_hint.set_wrap(True)
        tab_loc.append(loc_hint)

        loc_lbl = Gtk.Label(label=t("reg.location_label"), xalign=0.0)
        loc_lbl.add_css_class("cp-field-val")
        tab_loc.append(loc_lbl)

        loc_dd = Gtk.DropDown.new_from_strings([lbl for (_code, lbl) in _REGION_LOCATIONS])
        loc_dd.add_css_class("cp-dropdown")
        loc_dd.set_hexpand(True)
        loc_dd.set_selected(max(0, min(len(_REGION_LOCATIONS) - 1, self._staged_loc_idx)))

        def _on_loc_changed(drop: Gtk.DropDown, _pspec: Any) -> None:
            if self._syncing_dlg:
                return
            self._staged_loc_idx = int(drop.get_selected())
            self.set_dirty(True)

        loc_dd.connect("notify::selected", _on_loc_changed)
        tab_loc.append(loc_dd)

        tz_outer, tz_inner = self.make_groupbox(t("reg.sec_location"))
        tz_inner.append(parent_win._make_kv_row(t("reg.timezone"), rinfo["timezone"], strong=True, key_width=132))
        tz_inner.append(
            parent_win._make_kv_row(
                t("reg.ntp"),
                t("reg.ntp_on") if rinfo["ntp_synced"] else t("reg.ntp_off"),
                key_width=132,
            )
        )
        tz_inner.append(parent_win._make_kv_row(t("reg.sys_locale"), sys_locale, key_width=132))
        tab_loc.append(tz_outer)

        loc_btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        loc_btn_row.set_halign(Gtk.Align.END)
        btn_dt = Gtk.Button(label=t("reg.btn_datetime"))
        btn_dt.add_css_class("aero7-win7-btn")
        btn_dt.connect("clicked", lambda _b: parent_win._dispatch_action(("gcc", "datetime")))
        loc_btn_row.append(btn_dt)
        tab_loc.append(loc_btn_row)
        self.add_tab(t("reg.tab_location"), tab_loc)

        # ---- Tab 2: Keyboards and Languages ----
        tab_kb = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        kb_outer, kb_inner = self.make_groupbox(t("reg.sec_keyboards"))
        kb_hint = Gtk.Label(label=t("reg.keyboards_hint"), xalign=0.0)
        kb_hint.add_css_class("cp-page-subtitle")
        kb_hint.set_wrap(True)
        kb_inner.append(kb_hint)
        kb_btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        kb_btn_row.set_halign(Gtk.Align.START)
        btn_kb = Gtk.Button(label=t("reg.btn_keyboards"))
        btn_kb.add_css_class("aero7-win7-btn")
        btn_kb.connect("clicked", lambda _b: parent_win._dispatch_action(("gcc", "keyboard")))
        kb_btn_row.append(btn_kb)
        kb_inner.append(kb_btn_row)
        tab_kb.append(kb_outer)

        dl_outer, dl_inner = self.make_groupbox(t("reg.sec_display_lang"))
        dl_lbl = Gtk.Label(label=t("reg.choose_display_lang"), xalign=0.0)
        dl_lbl.add_css_class("cp-field-val")
        dl_inner.append(dl_lbl)

        self._dd_disp_lang = Gtk.DropDown.new_from_strings(lang_labels)
        self._dd_disp_lang.add_css_class("cp-dropdown")
        self._dd_disp_lang.set_hexpand(True)
        self._dd_disp_lang.set_sensitive(parent_win.gsettings is not None)
        self._dd_disp_lang.set_selected(LANG_CODES.index(self._staged_theme_lang))
        dl_inner.append(self._dd_disp_lang)

        pl_lbl = Gtk.Label(label=t("reg.plugin_lang"), xalign=0.0)
        pl_lbl.add_css_class("cp-field-val")
        pl_lbl.set_margin_top(4)
        dl_inner.append(pl_lbl)

        self._dd_plugin_lang = Gtk.DropDown.new_from_strings(lang_labels)
        self._dd_plugin_lang.add_css_class("cp-dropdown")
        self._dd_plugin_lang.set_hexpand(True)
        self._dd_plugin_lang.set_sensitive(parent_win.gsettings is not None)
        self._dd_plugin_lang.set_selected(LANG_CODES.index(self._staged_plugin_lang))
        dl_inner.append(self._dd_plugin_lang)

        dl_hint = Gtk.Label(label=t("reg.lang_hint"), xalign=0.0)
        dl_hint.add_css_class("cp-page-subtitle")
        dl_hint.set_wrap(True)
        dl_inner.append(dl_hint)
        tab_kb.append(dl_outer)
        self.add_tab(t("reg.tab_keyboards"), tab_kb)

        # ---- Tab 3: Administrative ----
        tab_adm = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        w_outer, w_inner = self.make_groupbox(t("reg.sec_welcome"))
        w_hint = Gtk.Label(label=t("reg.welcome_hint"), xalign=0.0)
        w_hint.add_css_class("cp-page-subtitle")
        w_hint.set_wrap(True)
        w_inner.append(w_hint)
        w_inner.append(parent_win._make_kv_row(t("reg.theme_lang"), parent_win.i18n.lang, strong=True, key_width=132))
        w_inner.append(parent_win._make_kv_row(t("reg.sys_locale"), sys_locale, key_width=132))
        w_btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        w_btn_row.set_halign(Gtk.Align.START)
        btn_copy = Gtk.Button()
        btn_copy.add_css_class("aero7-win7-btn")
        copy_in = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        copy_in.append(make_uac_shield_icon(14))
        copy_in.append(Gtk.Label(label=t("reg.btn_copy_settings")))
        btn_copy.set_child(copy_in)
        btn_copy.connect("clicked", lambda _b: parent_win._dispatch_action(("gcc", "region")))
        w_btn_row.append(btn_copy)
        w_inner.append(w_btn_row)
        tab_adm.append(w_outer)

        nu_outer, nu_inner = self.make_groupbox(t("reg.sec_non_unicode"))
        nu_inner.append(
            parent_win._make_kv_row(
                t("reg.encoding_label"),
                sys.getdefaultencoding().upper(),
                key_width=132,
            )
        )
        nu_inner.append(parent_win._make_kv_row(t("reg.sys_locale"), sys_locale, key_width=132))
        nu_btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        nu_btn_row.set_halign(Gtk.Align.START)
        btn_loc_chg = Gtk.Button()
        btn_loc_chg.add_css_class("aero7-win7-btn")
        chg_in = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        chg_in.append(make_uac_shield_icon(14))
        chg_in.append(Gtk.Label(label=t("reg.btn_change_locale")))
        btn_loc_chg.set_child(chg_in)
        btn_loc_chg.connect("clicked", lambda _b: parent_win._dispatch_action(("gcc", "region")))
        nu_btn_row.append(btn_loc_chg)
        nu_inner.append(nu_btn_row)
        tab_adm.append(nu_outer)
        self.add_tab(t("reg.tab_admin"), tab_adm)

        # Wire synchronized Format <-> Display Language & Plugin Language dropdowns
        def _on_theme_lang_selected(drop: Gtk.DropDown, _pspec: Any) -> None:
            if self._syncing_dlg:
                return
            sel = int(drop.get_selected())
            if 0 <= sel < len(LANG_CODES):
                self._staged_theme_lang = LANG_CODES[sel]
                self._syncing_dlg = True
                try:
                    if drop is not self._dd_fmt_lang:
                        self._dd_fmt_lang.set_selected(sel)
                    if drop is not self._dd_disp_lang:
                        self._dd_disp_lang.set_selected(sel)
                finally:
                    self._syncing_dlg = False
                self._refresh_examples()
                self.set_dirty(True)

        def _on_plugin_lang_selected(drop: Gtk.DropDown, _pspec: Any) -> None:
            if self._syncing_dlg:
                return
            sel = int(drop.get_selected())
            if 0 <= sel < len(LANG_CODES):
                self._staged_plugin_lang = LANG_CODES[sel]
                self.set_dirty(True)

        self._dd_fmt_lang.connect("notify::selected", _on_theme_lang_selected)
        self._dd_disp_lang.connect("notify::selected", _on_theme_lang_selected)
        self._dd_plugin_lang.connect("notify::selected", _on_plugin_lang_selected)

        self.notebook.set_current_page(max(0, min(3, int(initial_tab))))
        self._syncing_dlg = False
        self._refresh_examples()
        self._dlg_clock_timer_id = GLib.timeout_add_seconds(1, self._tick_examples)
        self.connect("destroy", self._on_dlg_destroy)

    def _effective_preview_lang(self) -> str:
        if self._staged_theme_lang == "auto":
            return self._parent_win.i18n.lang
        return self._staged_theme_lang

    def _refresh_examples(self) -> None:
        now = datetime.datetime.now()
        sd_pat = _REGION_SHORT_DATE_PATTERNS[max(0, min(len(_REGION_SHORT_DATE_PATTERNS) - 1, self._staged_sd_idx))]
        ld_pat = _REGION_LONG_DATE_PATTERNS[max(0, min(len(_REGION_LONG_DATE_PATTERNS) - 1, self._staged_ld_idx))]
        st_pat = _REGION_SHORT_TIME_PATTERNS[max(0, min(len(_REGION_SHORT_TIME_PATTERNS) - 1, self._staged_st_idx))]
        lt_pat = _REGION_LONG_TIME_PATTERNS[max(0, min(len(_REGION_LONG_TIME_PATTERNS) - 1, self._staged_lt_idx))]
        samples = format_region_preview(
            self._effective_preview_lang(),
            now,
            short_date_pat=sd_pat,
            long_date_pat=ld_pat,
            short_time_pat=st_pat,
            long_time_pat=lt_pat,
        )
        for key_id, lbl in self._sample_labels.items():
            if key_id in samples:
                lbl.set_text(samples[key_id])

    def _tick_examples(self) -> bool:
        self._refresh_examples()
        return True

    def on_apply_changes(self) -> bool:
        self._parent_win._region_prefs = {
            "sd_idx": self._staged_sd_idx,
            "ld_idx": self._staged_ld_idx,
            "st_idx": self._staged_st_idx,
            "lt_idx": self._staged_lt_idx,
            "fday_idx": self._staged_fday_idx,
            "loc_idx": self._staged_loc_idx,
        }
        gs = self._parent_win.gsettings
        if gs is not None:
            try:
                if _schema_has_key(gs, "theme-language") and gs.get_string("theme-language") != self._staged_theme_lang:
                    gs.set_string("theme-language", self._staged_theme_lang)
            except Exception:
                pass
            try:
                if _schema_has_key(gs, "plugin-language") and gs.get_string("plugin-language") != self._staged_plugin_lang:
                    gs.set_string("plugin-language", self._staged_plugin_lang)
            except Exception:
                pass
        self._parent_win._show_notice(self._parent_win.i18n.t("reg.notice_applied"))
        return True

    def _on_dlg_destroy(self, *_args: Any) -> None:
        if self._dlg_clock_timer_id:
            try:
                GLib.source_remove(self._dlg_clock_timer_id)
            except Exception:
                pass
            self._dlg_clock_timer_id = 0
        if getattr(self._parent_win, "_region_props_dlg", None) is self:
            self._parent_win._region_props_dlg = None


def open_region_properties_dialog(
    parent_win: Aero7ControlPanelWindow,
    initial_tab: int = 0,
) -> Aero7RegionPropertiesDialog:
    """Open (or focus) the 4-tab Windows 7 Region and Language (intl.cpl) modal property sheet."""
    existing = getattr(parent_win, "_region_props_dlg", None)
    if existing is not None:
        try:
            existing.notebook.set_current_page(max(0, min(3, int(initial_tab))))
            existing.present()
            return existing
        except Exception:
            parent_win._region_props_dlg = None
    dlg = Aero7RegionPropertiesDialog(parent_win, initial_tab=initial_tab)
    parent_win._region_props_dlg = dlg
    dlg.present()
    return dlg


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
        _ensure_win7_fallback_css()
        super().__init__(application=app)
        self.set_default_size(1120, 720)
        self.set_size_request(860, 580)
        self.add_css_class("aero7-cp-window")

        self.gsettings = load_aero7_gsettings()
        self.session_gsettings = load_gnome_session_gsettings()
        self.i18n = BaseI18n(_ALL_STRINGS, self.gsettings)
        self._hw_timers: dict[str, int] = {}
        self._pers_timers: dict[str, int] = {}
        self._font_cache: list[dict[str, Any]] | None = None
        self._font_page_gen: int = 0

        resolved_init = resolve_page_alias(initial_page)
        self.current_page: str = resolved_init or "home"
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
        self._prog_show_details_pane: bool = True
        self._prog_view_density: str = "details"

        # Live widget refs updated on ticks / GSettings / refresh
        self._clock_da: Gtk.DrawingArea | None = None
        self._clock_time_lbl: Gtk.Label | None = None
        self._clock_date_lbl: Gtk.Label | None = None
        self._clock_preview_labels: dict[str, Gtk.Label] = {}
        self._power_show_additional: bool = False
        self._power_show_plan_settings: bool = False
        self._region_active_tab: int = 0
        self._region_props_dlg: Any = None
        self._region_prefs: dict[str, Any] = {}
        self._pers_widgets: dict[str, Any] = {}
        self._reg_widgets: dict[str, Any] = {}
        self._prog_widgets: dict[str, Any] = {}
        self._change_picture_return_page: str = "users"
        self._wc_sync_fn: Callable[[], None] | None = None

        self._build_chrome()
        self._build_pages()
        self._connect_gsettings_signals()
        self._install_shortcuts()

        self.connect("notify::is-active", self._on_window_active_changed)
        self._on_window_active_changed()
        self.connect("close-request", self._on_close_request)
        self.navigate(self.current_page, view_mode=self.view_mode, record_history=True)

    @property
    def _settings(self) -> Gio.Settings | None:
        return self.gsettings

    @property
    def _i18n(self) -> BaseI18n:
        return self.i18n

    def t(self, key: str, **kwargs: Any) -> str:
        return self.i18n.t(key, **kwargs)

    def _on_window_active_changed(self, *_args: Any) -> None:
        active = bool(self.is_active())
        if hasattr(self, "_nav_bar") and hasattr(self._nav_bar, "set_backdrop"):
            self._nav_bar.set_backdrop(not active)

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
                    (t("cat.hardware.sound"), ("sound_dialog", "sounds")),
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
                "keywords": (
                    "users account password admin group family safety avatar picture portrait face gdm "
                    "用户 账户 密码 管理员 头像 图片 帳戶 頭像 アバター ユーザー 계정 사진"
                ),
                "tasks": [
                    (t("cat.users.manage"), ("page", "users")),
                    (t("cat.users.change_pic"), ("page", "change_picture")),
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
                "keywords": (
                    "appearance personalization theme aero glass color blur opacity wallpaper slideshow "
                    "desktop background window color icons architecture characters landscapes nature scenes china "
                    "fonts typeface segoe selawik consolas noto antialiasing hinting cleartype gadgets "
                    "外观 个性化 玻璃 颜色 透明度 主题 建筑 人物 风景 自然 场景 中国 桌面背景 窗口颜色 桌面图标 壁纸 幻灯片 字体 抗锯齿 微调 小工具 "
                    "外觀 佈景主題 投影片 字型 フォント スライドショー 글꼴 슬라이드"
                ),
                "tasks": [
                    (t("cat.appearance.theme"), ("page", "personalization")),
                    (t("cat.appearance.bg"), ("page", "desktop_background")),
                    (t("cat.appearance.fonts"), ("page", "fonts")),
                    (t("cat.appearance.prefs"), ("app", "aero7-prefs")),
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
            {"id": "personalization", "title": t("app.personalization"), "icon": "aero7-cp-personalization", "fallback": "preferences-desktop-wallpaper", "action": ("page", "personalization"), "kw": "personalization aero glass theme color blur wallpaper slideshow custom 外观 个性化 主题 壁纸 幻灯片 佈景主題 スライドショー 테마"},
            {"id": "programs", "title": t("app.programs"), "icon": "aero7-cp-programs", "fallback": "system-software-install", "action": ("page", "programs"), "kw": "programs features rpm flatpak uninstall 程序 软件 卸载"},
            {"id": "network", "title": t("app.network"), "icon": "aero7-cp-network", "fallback": "network-workgroup", "action": ("page", "network"), "kw": "network sharing internet ip mac wifi 网络 共享"},
            {"id": "power", "title": t("app.power"), "icon": "aero7-cp-power", "fallback": "preferences-system", "action": ("page", "power"), "kw": "power battery sleep idle balanced 电源 节能 性能"},
            {"id": "region", "title": t("app.region"), "icon": "aero7-cp-clock", "fallback": "web-browser", "action": ("page", "region"), "kw": "region language clock time timezone 区域 语言 时钟"},
            {"id": "users", "title": t("app.users"), "icon": "aero7-cp-users", "fallback": "system-users", "action": ("page", "users"), "kw": "users account admin password avatar picture face gdm 用户 账户 头像 图片 頭像 アバター 사진"},
            {"id": "fonts", "title": t("app.fonts"), "icon": "aero7-cp-fonts", "fallback": "preferences-desktop-font", "action": ("page", "fonts"), "kw": "fonts typeface family segoe ui selawik consolas noto sans monospace antialiasing hinting cleartype 字体 字体管理 等宽 抗锯齿 微调 字型 フォント 글꼴"},
            {"id": "gadgets", "title": t("app.gadgets"), "icon": "aero7-gadgets", "fallback": "preferences-desktop-wallpaper", "action": ("app", "gadgets"), "kw": "gadgets widgets desktop 桌面小工具"},
            {"id": "taskmgr", "title": t("app.taskmgr"), "icon": "utilities-system-monitor", "fallback": "preferences-system", "action": ("app", "taskmgr"), "kw": "task manager monitor processes cpu 任务管理器"},
            {"id": "explorer", "title": t("app.explorer"), "icon": "system-file-manager", "fallback": "folder", "action": ("app", "explorer"), "kw": "explorer files folder 文件资源管理器"},
            {"id": "sound", "title": t("app.sound"), "icon": "aero7-cp-sound", "fallback": "audio-x-generic", "action": ("sound_dialog", "playback"), "kw": "sound audio volume mute speaker mic pipewire wpctl pactl event scheme aero7-sounds 声音 音量 静音 音效 扬声器 麦克风 音效 サウンド 音量 소리 볼륨"},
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
        self._nav_bar = self.nav_bar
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

        self.btn_addr_drop = Gtk.Button()
        self.btn_addr_drop.add_css_class("aero7-addr-action")
        self.btn_addr_drop.add_css_class("aero7-addr-drop")
        self.btn_addr_drop.set_focus_on_click(False)
        self.btn_addr_drop.set_child(
            make_color_icon("aero7-addr-dropdown", 12, "aero7-bar-icon", fallback="pan-down-symbolic")
        )
        self.btn_addr_drop.connect("clicked", self._show_address_dropdown)
        self.addr_box.append(self.btn_addr_drop)

        self.btn_refresh = Gtk.Button()
        self.btn_refresh.add_css_class("aero7-addr-action")
        self.btn_refresh.set_focus_on_click(False)
        self.btn_refresh.set_child(
            make_color_icon("aero7-addr-refresh", 16, "aero7-bar-icon", fallback="view-refresh-symbolic")
        )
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

    def _make_win32_menu(
        self,
        anchor: Gtk.Widget,
        *,
        min_width: int = 190,
        extra_class: str = "",
    ) -> Win32MenuPopover:
        self._close_popover()
        pop = Win32MenuPopover(anchor, min_width=min_width, extra_class=extra_class)
        self._active_popover = pop
        return pop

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

    def _open_sound_dialog_or_page(
        self,
        initial_tab: str = "playback",
        fallback_page: str = "sound",
    ) -> None:
        """Open Track B-3's 4-tab Win32 Sound Properties dialog when available, else navigate."""
        fn = getattr(pages_hardware, "open_sound_properties_dialog", None)
        if callable(fn):
            try:
                fn(self, initial_tab=initial_tab)
                return
            except TypeError:
                try:
                    fn(self, initial_tab)
                    return
                except TypeError:
                    try:
                        fn(self)
                        return
                    except Exception:
                        pass
            except Exception:
                pass
        self.navigate(fallback_page, record_history=True)

    def _dispatch_action(self, action: tuple[str, str]) -> None:
        kind, target = action
        if kind == "sound_dialog":
            self._open_sound_dialog_or_page(initial_tab=target or "playback", fallback_page="sound")
            return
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
            "desktop_background": "app.desktop_background",
            "window_color": "app.window_color",
            "personalization_sound": "app.sound",
            "programs": "app.programs",
            "network": "app.network",
            "power": "app.power",
            "region": "app.region",
            "users": "app.users",
            "change_picture": "app.change_picture",
            "sound": "app.sound",
            "display": "app.display",
            "mouse": "app.mouse",
            "default_programs": "app.default_programs",
            "fonts": "app.fonts",
        }
        return self.i18n.t(mapping.get(page_id, "app.title"))

    def _page_icon(self, page_id: str) -> str:
        mapping = {
            "home": "preferences-system",
            "system": "computer",
            "personalization": "preferences-desktop-wallpaper",
            "desktop_background": "preferences-desktop-wallpaper",
            "window_color": "preferences-desktop-wallpaper",
            "personalization_sound": "audio-x-generic",
            "programs": "system-software-install",
            "network": "network-workgroup",
            "power": "preferences-system",
            "region": "web-browser",
            "users": "system-users",
            "change_picture": "system-users",
            "sound": "audio-x-generic",
            "display": "preferences-desktop-wallpaper",
            "mouse": "preferences-system",
            "default_programs": "system-software-install",
            "fonts": "preferences-desktop-font",
        }
        if page_id == "fonts":
            display = Gdk.Display.get_default()
            if display is not None:
                theme = Gtk.IconTheme.get_for_display(display)
                if theme.has_icon("aero7-cp-fonts"):
                    return "aero7-cp-fonts"
        return mapping.get(page_id, "preferences-system")

    def _rebuild_personalization_sound_page(self) -> str:
        """
        Invoke Track C's sound sub-page in Personalization context using decoupled getattr,
        supporting both `rebuild_sound_page(win, from_personalization=True)` and the legacy
        1-arg signature, and return whichever stack container was populated.
        """
        ps_container = self._page_containers.get("personalization_sound")
        if ps_container is not None:
            clear_box(ps_container)
        fn = getattr(pages_hardware, "rebuild_sound_page", rebuild_sound_page)
        try:
            fn(self, from_personalization=True)
        except TypeError:
            fn(self)
        if ps_container is not None and ps_container.get_first_child() is not None:
            return "personalization_sound"
        return "sound"

    def navigate(
        self,
        page_id: str,
        view_mode: str | None = None,
        record_history: bool = True,
    ) -> None:
        resolved = resolve_page_alias(page_id)
        page_id = resolved or "home"
        if view_mode in VALID_VIEWS:
            self.view_mode = view_mode

        prev_page = self.current_page
        if prev_page == "window_color" and page_id != "window_color":
            self._wc_sync_fn = None
        if page_id == "change_picture" and prev_page != "change_picture":
            if prev_page in ("personalization", "users", "home"):
                self._change_picture_return_page = prev_page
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
        visible_stack_name = page_id
        if page_id == "home":
            self._render_home_content()
        elif page_id == "system":
            self._rebuild_system_page()
        elif page_id == "personalization":
            self._rebuild_personalization_page()
        elif page_id == "desktop_background":
            rebuild_desktop_background_page(self)
        elif page_id == "window_color":
            rebuild_window_color_page(self)
        elif page_id == "personalization_sound":
            visible_stack_name = self._rebuild_personalization_sound_page()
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
        elif page_id == "change_picture":
            rebuild_change_picture_page(self, collect_user_info)
        elif page_id == "sound":
            rebuild_sound_page(self)
        elif page_id == "display":
            rebuild_display_page(self)
        elif page_id == "mouse":
            rebuild_mouse_page(self)
        elif page_id == "default_programs":
            rebuild_default_programs_page(self)
        elif page_id == "fonts":
            rebuild_fonts_page(self)

        self.page_stack.set_visible_child_name(visible_stack_name)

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
        elif self.current_page == "personalization":
            self._rebuild_personalization_page()
        elif self.current_page == "fonts":
            rebuild_fonts_page(self, force_rescan=True)
        else:
            self.navigate(self.current_page, view_mode=self.view_mode, record_history=False)

    def _update_nav_buttons(self) -> None:
        self.btn_back.set_sensitive(self.history_idx > 0)
        self.btn_forward.set_sensitive(self.history_idx + 1 < len(self.history))
        self.btn_history.set_sensitive(len(self.history) > 1)
        self.btn_back.set_tooltip_text(self.i18n.t("nav.back"))
        self.btn_forward.set_tooltip_text(self.i18n.t("nav.forward"))
        self.btn_history.set_tooltip_text(self.i18n.t("nav.recent"))
        self.btn_addr_drop.set_tooltip_text(self.i18n.t("nav.addr_history"))
        self.btn_refresh.set_tooltip_text(self.i18n.t("nav.refresh"))

    def _show_history_popover(self, btn: Gtk.Button) -> None:
        pop = self._make_win32_menu(btn, min_width=210)
        if not self.history:
            pop.add_item(self.i18n.t("nav.no_history"), sensitive=False)
        else:
            for idx in range(len(self.history) - 1, -1, -1):
                pg, vm = self.history[idx]
                lbl_txt = self._page_title(pg)
                if pg == "home" and vm != "category":
                    lbl_txt = f"{lbl_txt} ({self.i18n.t('crumb.all_items')})"

                def _jump(i: int = idx, p: str = pg, v: str = vm) -> None:
                    self.history_idx = i
                    self.navigate(p, view_mode=v, record_history=False)

                is_cur = idx == self.history_idx
                pop.add_item(
                    lbl_txt,
                    _jump,
                    checked=is_cur,
                    radio=True,
                    bold=is_cur,
                )
        self.nav_bar.set_history_open(True)
        pop.connect("closed", lambda _p: self.nav_bar.set_history_open(False))
        pop.popup()

    def _show_address_dropdown(self, btn: Gtk.Button) -> None:
        pop = self._make_win32_menu(btn, min_width=240)
        is_home_cat = self.current_page == "home" and self.view_mode == "category"
        is_home_all = self.current_page == "home" and self.view_mode != "category"
        pop.add_item(
            self.i18n.t("crumb.root"),
            lambda: self._go_home_clear("category"),
            icon_name="preferences-system",
            checked=is_home_cat,
            radio=True,
            bold=is_home_cat,
        )
        pop.add_item(
            self.i18n.t("crumb.all_items"),
            lambda: self._go_home_clear("large"),
            icon_name="preferences-system",
            checked=is_home_all,
            radio=True,
            bold=is_home_all,
        )

        # Show deduplicated recent visited sub-pages, followed by key Control Panel sections
        seen: set[str] = {"home"}
        recent_pages: list[str] = []
        for pg, _vm in reversed(self.history):
            if pg not in seen and pg in VALID_PAGES:
                seen.add(pg)
                recent_pages.append(pg)
        if recent_pages:
            pop.add_separator()
            for pg in recent_pages[:8]:
                is_cur = pg == self.current_page
                pop.add_item(
                    self._page_title(pg),
                    lambda p=pg: self.navigate(p, record_history=True),
                    icon_name=self._page_icon(pg),
                    checked=is_cur,
                    radio=True,
                    bold=is_cur,
                )

        pop.add_separator()
        for pg in ("system", "personalization", "programs", "network", "power", "region", "users"):
            if pg in seen:
                continue
            is_cur = pg == self.current_page
            pop.add_item(
                self._page_title(pg),
                lambda p=pg: self.navigate(p, record_history=True),
                icon_name=self._page_icon(pg),
                checked=is_cur,
                radio=True,
                bold=is_cur,
            )
        pop.popup()

    def _show_crumb_pages_popover(self, btn: Gtk.Button, scope: str = "root") -> None:
        pop = self._make_win32_menu(btn, min_width=220)
        scope_map: dict[str, list[tuple[str, str | None, str]]] = {
            "cat.system": [
                ("system", None, self.i18n.t("app.system")),
                ("power", None, self.i18n.t("app.power")),
            ],
            "cat.network": [
                ("network", None, self.i18n.t("app.network")),
            ],
            "cat.hardware": [
                ("power", None, self.i18n.t("app.power")),
                ("sound", None, self.i18n.t("app.sound")),
                ("display", None, self.i18n.t("app.display")),
                ("mouse", None, self.i18n.t("app.mouse")),
            ],
            "cat.programs": [
                ("programs", None, self.i18n.t("app.programs")),
                ("default_programs", None, self.i18n.t("app.default_programs")),
            ],
            "cat.users": [
                ("users", None, self.i18n.t("app.users")),
                ("change_picture", None, self.i18n.t("app.change_picture")),
            ],
            "cat.appearance": [
                ("personalization", None, self.i18n.t("app.personalization")),
                ("desktop_background", None, self.i18n.t("app.desktop_background")),
                ("window_color", None, self.i18n.t("app.window_color")),
                ("fonts", None, self.i18n.t("app.fonts")),
            ],
            "cat.clock": [
                ("region", None, self.i18n.t("app.region")),
            ],
            "personalization": [
                ("desktop_background", None, self.i18n.t("app.desktop_background")),
                ("window_color", None, self.i18n.t("app.window_color")),
                ("personalization_sound", None, self.i18n.t("app.sound")),
            ],
        }
        items = scope_map.get(scope)
        if not items:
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
                ("fonts", None, self.i18n.t("app.fonts")),
            ]
        for idx, (pg, vm, label) in enumerate(items):
            if scope == "root" and idx == 2:
                pop.add_separator()
            is_cur = (pg == self.current_page) and (vm is None or vm == self.view_mode)
            pop.add_item(
                label,
                lambda p=pg, v=vm: self.navigate(p, view_mode=v, record_history=True),
                icon_name=self._page_icon(pg),
                checked=is_cur,
                radio=True,
                bold=is_cur,
            )
        pop.popup()

    def _rebuild_breadcrumbs(self) -> None:
        clear_box(self.crumb_box)

        def _add_crumb(text: str, on_click: Callable[[], Any], current: bool = False) -> None:
            b = Gtk.Button(label=text)
            b.add_css_class("aero7-crumb-btn")
            b.set_focus_on_click(False)
            if current:
                b.add_css_class("current")
            b.connect("clicked", lambda _b: on_click())
            self.crumb_box.append(b)

        def _add_chev(scope: str = "root") -> None:
            c = Gtk.Button(label="▸")
            c.add_css_class("aero7-crumb-chev")
            c.set_focus_on_click(False)
            c.connect("clicked", lambda btn, sc=scope: self._show_crumb_pages_popover(btn, scope=sc))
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
        _add_chev("root")

        cat_parent_map = {
            "system": "cat.system",
            "network": "cat.network",
            "power": "cat.hardware",
            "sound": "cat.hardware",
            "display": "cat.hardware",
            "mouse": "cat.hardware",
            "programs": "cat.programs",
            "default_programs": "cat.programs",
            "region": "cat.clock",
            "users": "cat.users",
            "fonts": "cat.appearance",
        }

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
            _add_chev("root")
        elif self.current_page == "personalization":
            _add_crumb(
                self.i18n.t("cat.appearance"),
                lambda: self._go_home_clear("category"),
                current=False,
            )
            _add_chev("cat.appearance")
            _add_crumb(
                self.i18n.t("app.personalization"),
                lambda: self.refresh_current_page(),
                current=True,
            )
        elif self.current_page in ("desktop_background", "window_color", "personalization_sound"):
            _add_crumb(
                self.i18n.t("cat.appearance"),
                lambda: self._go_home_clear("category"),
                current=False,
            )
            _add_chev("cat.appearance")
            _add_crumb(
                self.i18n.t("app.personalization"),
                lambda: self.navigate("personalization", record_history=True),
                current=False,
            )
            _add_chev("personalization")
            _add_crumb(
                self._page_title(self.current_page),
                lambda: self.refresh_current_page(),
                current=True,
            )
        elif self.current_page == "change_picture":
            _add_crumb(
                self.i18n.t("cat.users"),
                lambda: self.navigate("users", record_history=True),
                current=False,
            )
            _add_chev("cat.users")
            _add_crumb(
                self.i18n.t("app.users"),
                lambda: self.navigate("users", record_history=True),
                current=False,
            )
            _add_chev("cat.users")
            _add_crumb(
                self.i18n.t("app.change_picture"),
                lambda: self.refresh_current_page(),
                current=True,
            )
        elif self.current_page != "home":
            parent_key = cat_parent_map.get(self.current_page)
            if self.view_mode == "category" and parent_key:
                _add_crumb(
                    self.i18n.t(parent_key),
                    lambda: self._go_home_clear("category"),
                    current=False,
                )
                _add_chev(parent_key)
            else:
                _add_crumb(
                    self.i18n.t("crumb.all_items"),
                    lambda: self._go_home_clear("large"),
                    current=False,
                )
                _add_chev("root")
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
            self.btn_search_icon.set_child(
                make_color_icon("aero7-search-clear", 14, "aero7-bar-icon", fallback="window-close-symbolic")
            )
            self.btn_search_icon.set_tooltip_text(self.i18n.t("search.clear"))
        else:
            self.btn_search_icon.set_child(
                make_color_icon("aero7-search-lens", 16, "aero7-bar-icon", fallback="edit-find-symbolic")
            )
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

    def _make_section_header(
        self,
        title: str,
        right_widget: Gtk.Widget | None = None,
    ) -> Gtk.Box:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        row.add_css_class("cp-section-header")
        row.set_hexpand(True)
        lbl = Gtk.Label(label=title, xalign=0.0)
        lbl.add_css_class("cp-section-title")
        lbl.set_valign(Gtk.Align.CENTER)
        row.append(lbl)
        rule = Gtk.Box()
        rule.add_css_class("cp-section-rule")
        rule.set_hexpand(True)
        rule.set_valign(Gtk.Align.CENTER)
        row.append(rule)
        if right_widget is not None:
            right_widget.set_valign(Gtk.Align.CENTER)
            row.append(right_widget)
        return row

    def _make_help_button(self, page_id: str) -> Gtk.Button:
        """Authentic Windows 7 18px glossy sapphire circular '?' help button."""
        btn = Gtk.Button()
        btn.add_css_class("cp-win7-help-btn")
        btn.set_focus_on_click(False)
        btn.set_cursor_from_name("pointer")
        btn.set_tooltip_text(self.i18n.t("help.tooltip"))
        btn.set_child(
            make_color_icon("aero7-help-orb", 18, "cp-help-orb-icon", fallback="help-about-symbolic")
        )
        btn.connect("clicked", lambda _b, pid=page_id: self._show_page_help(pid))
        return btn

    def _show_page_help(self, page_id: str) -> None:
        t = self.i18n.t
        body_key_map = {
            "system": "help.body_system",
            "programs": "help.body_programs",
            "network": "help.body_network",
            "power": "help.body_power",
            "region": "help.body_region",
        }
        body_key = body_key_map.get(page_id, "help.body_default")
        show_aero7_info_dialog(
            self,
            title=t("help.dialog_title"),
            heading=self._page_title(page_id),
            message=t(body_key),
            icon_name="aero7-help-orb",
            title_icon="aero7-help-orb",
            ok_label=t("reg.dialog_ok"),
            width=420,
        )

    def _make_win7_link(
        self,
        label: str,
        on_click: Callable[[], Any],
        icon_name: str | None = None,
        wrap: bool = True,
        uac: bool = False,
        markup: str | None = None,
    ) -> Gtk.Button:
        btn = Gtk.Button()
        btn.add_css_class("cp-task-link")
        btn.add_css_class("cp-win7-link")
        btn.set_halign(Gtk.Align.START)
        btn.set_focus_on_click(False)
        btn.set_cursor_from_name("pointer")
        if uac or icon_name:
            inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
            inner.set_valign(Gtk.Align.CENTER)
            if uac:
                inner.append(make_uac_shield_icon(15))
            elif icon_name:
                inner.append(make_color_icon(icon_name, 16, "cp-cat-icon"))
            lbl = Gtk.Label(xalign=0.0)
            if markup is not None:
                lbl.set_markup(markup)
            else:
                lbl.set_text(label)
            lbl.set_wrap(wrap)
            inner.append(lbl)
            btn.set_child(inner)
        else:
            lbl = Gtk.Label(xalign=0.0)
            if markup is not None:
                lbl.set_markup(markup)
            else:
                lbl.set_text(label)
            lbl.set_wrap(wrap)
            btn.set_child(lbl)
        btn.connect("clicked", lambda _b: on_click())
        return btn

    def _make_groupbox(self, title: str) -> tuple[Gtk.Box, Gtk.Box]:
        """Classic Win32 GroupBox with blue title and subtle 1px #D5DFE5 frame."""
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        outer.set_hexpand(True)
        lbl = Gtk.Label(label=title, xalign=0.0)
        lbl.add_css_class("cp-win7-group-title")
        outer.append(lbl)
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        body.add_css_class("cp-win7-groupbox")
        body.set_hexpand(True)
        outer.append(body)
        return outer, body

    def _make_kv_row(
        self,
        key_text: str,
        val_text: str,
        strong: bool = False,
        key_width: int = 0,
    ) -> Gtk.Box:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        row.set_margin_top(2)
        row.set_margin_bottom(2)
        kl = Gtk.Label(label=key_text, xalign=0.0)
        kl.add_css_class("cp-field-key")
        if key_width > 0:
            kl.set_size_request(key_width, -1)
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
        primary_links: list[tuple[Any, ...]],
        see_also_links: list[tuple[str, Callable[[], Any]]],
        sidebar_style: str = "default",
    ) -> Gtk.Widget:
        sb = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        if sidebar_style == "system":
            sb.set_margin_top(16)
            sb.set_margin_bottom(14)
            sb.set_margin_start(14)
            sb.set_margin_end(12)
        else:
            sb.add_css_class("cp-sidebar")
        sb.set_vexpand(True)

        home_btn = Gtk.Button()
        home_btn.add_css_class("cp-sidebar-link")
        home_btn.add_css_class("home-link")
        home_btn.set_focus_on_click(False)
        home_btn.set_cursor_from_name("pointer")
        home_btn.set_margin_bottom(12)
        hl = Gtk.Label(label=self.i18n.t("sidebar.home"), xalign=0.0)
        hl.set_wrap(True)
        home_btn.set_child(hl)
        home_btn.connect("clicked", lambda _b: self._go_home_clear("category"))
        sb.append(home_btn)

        for entry in primary_links:
            label = str(entry[0])
            cb = entry[1]
            is_active = bool(entry[2]) if len(entry) > 2 else False
            icon_tag = str(entry[3]) if len(entry) > 3 and entry[3] else ""

            b = Gtk.Button()
            b.add_css_class("cp-sidebar-link")
            if is_active:
                b.add_css_class("active-link")
            b.set_focus_on_click(False)
            b.set_cursor_from_name("pointer")
            if icon_tag:
                row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
                row.set_valign(Gtk.Align.CENTER)
                if icon_tag == "uac":
                    row.append(make_uac_shield_icon(14))
                else:
                    row.append(make_color_icon(icon_tag, 15, "cp-cat-icon"))
                lbl = Gtk.Label(label=label, xalign=0.0)
                lbl.set_wrap(True)
                row.append(lbl)
                b.set_child(row)
            else:
                lbl = Gtk.Label(label=label, xalign=0.0)
                lbl.set_wrap(True)
                b.set_child(lbl)
            b.connect("clicked", lambda _b, fn=cb: fn())
            sb.append(b)

        spacer = Gtk.Box()
        spacer.set_vexpand(True)
        sb.append(spacer)

        if see_also_links:
            sa_hdr = Gtk.Label(label=self.i18n.t("sidebar.see_also"), xalign=0.0)
            sa_hdr.add_css_class("cp-sidebar-section")
            sa_hdr.set_margin_top(10)
            sb.append(sa_hdr)

            for label, cb in see_also_links:
                b = Gtk.Button()
                b.add_css_class("cp-sidebar-link")
                b.set_focus_on_click(False)
                b.set_cursor_from_name("pointer")
                lbl = Gtk.Label(label=label, xalign=0.0)
                lbl.set_wrap(True)
                b.set_child(lbl)
                b.connect("clicked", lambda _b, fn=cb: fn())
                sb.append(b)

        if sidebar_style == "system":
            overlay = Gtk.Overlay()
            overlay.add_css_class("cp-win7-sys-sidebar")
            overlay.set_vexpand(True)
            overlay.set_size_request(206, -1)
            overlay.set_child(make_sys_sidebar_aurora())
            overlay.add_overlay(sb)
            return overlay

        return sb

    def _make_subpage_shell(
        self,
        active_page: str,
        primary_links: list[tuple[Any, ...]],
        see_also_links: list[tuple[str, Callable[[], Any]]],
        scrollable: bool = True,
        sidebar_style: str = "default",
        show_help: bool = True,
    ) -> tuple[Gtk.Box, Gtk.Box]:
        root = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        root.set_hexpand(True)
        root.set_vexpand(True)

        sb = self._make_sidebar(
            active_page,
            primary_links,
            see_also_links,
            sidebar_style=sidebar_style,
        )
        root.append(sb)

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        content.add_css_class("cp-content-pane")
        content.set_hexpand(True)
        content.set_vexpand(True)

        right_widget: Gtk.Widget
        if scrollable:
            sw = Gtk.ScrolledWindow()
            sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
            sw.set_hexpand(True)
            sw.set_vexpand(True)
            sw.set_child(content)
            right_widget = sw
        else:
            right_widget = content

        if show_help:
            right_overlay = Gtk.Overlay()
            right_overlay.set_hexpand(True)
            right_overlay.set_vexpand(True)
            right_overlay.set_child(right_widget)

            help_btn = self._make_help_button(active_page)
            help_btn.set_halign(Gtk.Align.END)
            help_btn.set_valign(Gtk.Align.START)
            help_btn.set_margin_top(8)
            help_btn.set_margin_end(12)
            right_overlay.add_overlay(help_btn)
            root.append(right_overlay)
        else:
            root.append(right_widget)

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

        canvas = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        canvas.add_css_class("cp-home-canvas")
        if self.search_query:
            canvas.add_css_class("mode-search")
        elif self.view_mode == "category":
            canvas.add_css_class("mode-category")
        else:
            canvas.add_css_class("mode-icons")
        canvas.set_hexpand(True)
        canvas.set_vexpand(True)
        sw.set_child(canvas)

        # Header Row: Authentic Win7 Royal-Blue 14pt Title + Right-Aligned View-By Control
        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        header.add_css_class("cp-home-header")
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

            clear_btn = self._make_win7_link(
                self.i18n.t("search.back_home"),
                lambda: self._go_home_clear(self.view_mode),
            )
            clear_btn.set_valign(Gtk.Align.CENTER)
            header.append(clear_btn)

            self._populate_search_results(canvas, self.search_query)
            return

        heading = Gtk.Label(label=self.i18n.t("home.heading"), xalign=0.0)
        heading.add_css_class("cp-home-heading")
        heading.set_hexpand(True)
        header.append(heading)

        vb_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=3)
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
        vb_btn.set_focus_on_click(False)
        vb_btn.set_cursor_from_name("pointer")
        vb_btn.connect("clicked", self._show_viewby_popover)
        vb_box.append(vb_btn)
        header.append(vb_box)

        if self.view_mode == "category":
            self._populate_category_grid(canvas)
        else:
            self._populate_applet_flow(canvas, small=(self.view_mode == "small"))

    def _show_viewby_popover(self, btn: Gtk.Button) -> None:
        pop = self._make_win32_menu(btn, min_width=156)
        for mode, key in (("category", "view.category"), ("large", "view.large"), ("small", "view.small")):
            is_cur = self.view_mode == mode
            pop.add_item(
                self.i18n.t(key),
                lambda m=mode: self.navigate("home", view_mode=m, record_history=True),
                checked=is_cur,
                radio=True,
                bold=is_cur,
            )
        pop.popup()

    def _populate_category_grid(self, parent: Gtk.Box) -> None:
        # Pure-white cardless centered balanced 2x4 Win7 Category Grid
        grid_wrap = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        grid_wrap.set_hexpand(True)
        grid_wrap.set_halign(Gtk.Align.FILL)
        grid_wrap.set_margin_top(10)
        grid_wrap.set_margin_start(16)
        grid_wrap.set_margin_end(16)

        grid = Gtk.Grid()
        grid.add_css_class("cp-category-grid")
        grid.set_column_homogeneous(True)
        grid.set_column_spacing(56)
        grid.set_row_spacing(20)
        grid.set_hexpand(True)
        grid_wrap.append(grid)
        parent.append(grid_wrap)

        for cat in self._category_specs():
            cell = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            cell.add_css_class("cp-cat-cell")
            cell.set_valign(Gtk.Align.START)

            icon_btn = Gtk.Button()
            icon_btn.add_css_class("cp-task-link")
            icon_btn.add_css_class("cp-win7-link")
            icon_btn.set_valign(Gtk.Align.START)
            icon_btn.set_focus_on_click(False)
            icon_btn.set_cursor_from_name("pointer")
            icon_btn.set_child(make_color_icon(cat["icon"], 48, "cp-cat-icon", fallback=cat["fallback"]))
            icon_btn.connect("clicked", lambda _b, a=cat["action"]: self._dispatch_action(a))
            cell.append(icon_btn)

            text_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
            text_col.set_hexpand(True)
            cell.append(text_col)

            title_btn = Gtk.Button()
            title_btn.add_css_class("cp-cat-title-btn")
            title_btn.add_css_class("cp-win7-cat-title")
            title_btn.set_halign(Gtk.Align.START)
            title_btn.set_focus_on_click(False)
            title_btn.set_cursor_from_name("pointer")
            tlbl = Gtk.Label(label=cat["title"], xalign=0.0)
            tlbl.set_wrap(True)
            title_btn.set_child(tlbl)
            title_btn.connect("clicked", lambda _b, a=cat["action"]: self._dispatch_action(a))
            text_col.append(title_btn)

            for task_label, task_action in cat["tasks"]:
                tbtn = self._make_win7_link(
                    task_label,
                    lambda a=task_action: self._dispatch_action(a),
                )
                tbtn.add_css_class("cp-cat-subtask")
                text_col.append(tbtn)

            grid.attach(cell, cat["col"], cat["row"], 1, 1)

    def _populate_applet_flow(self, parent: Gtk.Box, small: bool = False) -> None:
        # Pure-white high-density Win7 Large Icons (32px, 4-5 cols) & Small Icons (16px, 5-6 cols)
        flow = Gtk.FlowBox()
        flow.add_css_class("cp-applet-flow")
        flow.set_selection_mode(Gtk.SelectionMode.NONE)
        flow.set_homogeneous(True)
        flow.set_column_spacing(6 if small else 8)
        flow.set_row_spacing(2 if small else 4)
        flow.set_min_children_per_line(5 if small else 4)
        flow.set_max_children_per_line(6 if small else 5)
        flow.set_margin_top(2)
        flow.set_hexpand(True)
        parent.append(flow)

        icon_px = 16 if small else 32
        for ap in self._applet_specs():
            btn = Gtk.Button()
            btn.add_css_class("cp-applet-btn")
            if small:
                btn.add_css_class("small-mode")
            btn.set_focus_on_click(False)
            btn.set_cursor_from_name("pointer")
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6 if small else 8)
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
        tokens = [tok for tok in query.lower().split() if tok]

        def _matches_text(haystack: str) -> bool:
            hl = haystack.lower()
            return all(tok in hl for tok in tokens)

        cat_matches: list[dict[str, Any]] = []
        for cat in self._category_specs():
            matched_tasks = [
                (lbl, act) for (lbl, act) in cat["tasks"]
                if _matches_text(lbl)
            ]
            if _matches_text(cat["title"]) or _matches_text(cat["keywords"]) or matched_tasks:
                cat_matches.append(
                    {
                        **cat,
                        "tasks": matched_tasks if matched_tasks else cat["tasks"],
                    }
                )

        applet_matches = [
            ap for ap in self._applet_specs()
            if _matches_text(ap["title"]) or _matches_text(ap["kw"])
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

        # Pure-white cardless Win7 categorized blue/green search result groups with bold highlights
        for idx, cat in enumerate(cat_matches):
            if idx > 0:
                div = Gtk.Box()
                div.add_css_class("cp-win7-divider")
                parent.append(div)
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            row.add_css_class("cp-search-group")
            row.set_margin_top(3)
            row.set_margin_bottom(3)
            ic = make_color_icon(cat["icon"], 32, "cp-cat-icon", fallback=cat["fallback"])
            ic.set_valign(Gtk.Align.START)
            row.append(ic)
            col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
            col.set_hexpand(True)

            tb = Gtk.Button()
            tb.add_css_class("cp-cat-title-btn")
            tb.add_css_class("cp-win7-cat-title")
            tb.set_halign(Gtk.Align.START)
            tb.set_focus_on_click(False)
            tb.set_cursor_from_name("pointer")
            tlbl = Gtk.Label(xalign=0.0)
            tlbl.set_markup(highlight_search_markup(cat["title"], query))
            tb.set_child(tlbl)
            tb.connect("clicked", lambda _b, a=cat["action"]: self._dispatch_action(a))
            col.append(tb)

            for tlabel, tact in cat["tasks"]:
                lb = self._make_win7_link(
                    tlabel,
                    lambda a=tact: self._dispatch_action(a),
                    markup=highlight_search_markup(tlabel, query),
                )
                lb.add_css_class("cp-cat-subtask")
                col.append(lb)

            row.append(col)
            parent.append(row)

        if applet_matches:
            parent.append(self._make_section_header(self.i18n.t("search.sec_applets")))
            flow = Gtk.FlowBox()
            flow.set_selection_mode(Gtk.SelectionMode.NONE)
            flow.set_homogeneous(True)
            flow.set_column_spacing(8)
            flow.set_row_spacing(4)
            flow.set_min_children_per_line(4)
            flow.set_max_children_per_line(5)
            flow.set_margin_top(2)
            flow.set_hexpand(True)
            parent.append(flow)

            for ap in applet_matches:
                btn = Gtk.Button()
                btn.add_css_class("cp-applet-btn")
                btn.set_focus_on_click(False)
                btn.set_cursor_from_name("pointer")
                r = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                r.set_valign(Gtk.Align.CENTER)
                r.append(make_color_icon(ap["icon"], 32, "cp-cat-icon", fallback=ap["fallback"]))
                lbl = Gtk.Label(xalign=0.0)
                lbl.set_markup(highlight_search_markup(ap["title"], query))
                lbl.set_ellipsize(Pango.EllipsizeMode.END)
                lbl.set_hexpand(True)
                r.append(lbl)
                btn.set_child(r)
                btn.connect("clicked", lambda _b, a=ap["action"]: self._dispatch_action(a))
                flow.append(btn)

    # ------------------------------------------------------------------
    # Page 1: System (1:1 Windows 7 System Properties - Aurora Sidebar + Pure White Sections)
    # ------------------------------------------------------------------

    def _rebuild_system_page(self) -> None:
        container = self._page_containers["system"]
        clear_box(container)
        t = self.i18n.t
        info = collect_system_info()

        shell, pane = self._make_subpage_shell(
            "system",
            primary_links=[
                (t("sys.sidebar_devmgr"), lambda: self._dispatch_action(("app", "taskmgr")), False, "uac"),
                (t("sys.sidebar_remote"), lambda: self.navigate("network"), False, "uac"),
                (t("sys.sidebar_protect"), lambda: self.navigate("programs"), False, "uac"),
                (t("sys.sidebar_advanced"), lambda: self._dispatch_action(("gcc", "system")), False, "uac"),
            ],
            see_also_links=[
                (t("app.personalization"), lambda: self.navigate("personalization")),
                (t("app.power"), lambda: self.navigate("power")),
                (t("app.region"), lambda: self.navigate("region")),
                (t("app.users"), lambda: self.navigate("users")),
            ],
            sidebar_style="system",
        )
        pane.set_spacing(5)
        container.append(shell)

        # Page Heading (Win7 Royal Blue, zero modern banner card)
        heading = Gtk.Label(label=t("sys.page_heading"), xalign=0.0)
        heading.add_css_class("cp-page-title")
        heading.set_margin_bottom(4)
        pane.append(heading)

        # Section 1: Windows Edition + Right-Side 96px Glossy Clean-Room Aero7 Orb
        pane.append(self._make_section_header(t("sys.sec_edition_win7")))
        ed_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=18)
        ed_row.set_margin_start(18)
        ed_row.set_margin_end(8)
        ed_row.set_margin_top(2)
        ed_row.set_margin_bottom(4)

        ed_text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        ed_text.set_hexpand(True)
        ed_text.set_valign(Gtk.Align.START)

        ed_title = Gtk.Label(label=t("sys.banner_title"), xalign=0.0)
        ed_title.add_css_class("cp-field-val-strong")
        ed_title.set_selectable(True)
        ed_text.append(ed_title)

        ed_os = Gtk.Label(label=f"{info['os_pretty']}  ({info['desktop']})", xalign=0.0)
        ed_os.add_css_class("cp-field-val")
        ed_os.set_wrap(True)
        ed_os.set_selectable(True)
        ed_text.append(ed_os)

        ed_kern = Gtk.Label(
            label=f"Linux {info['kernel']}  ·  {info['session']}  ·  {t('sys.banner_sub')}",
            xalign=0.0,
        )
        ed_kern.add_css_class("cp-field-val")
        ed_kern.set_wrap(True)
        ed_kern.set_selectable(True)
        ed_text.append(ed_kern)

        ed_row.append(ed_text)
        ed_row.append(make_sys_edition_orb())
        pane.append(ed_row)

        # Section 2: System (Aligned Fixed-Width Label Column + Compact WEI Score)
        pane.append(self._make_section_header(t("sys.sec_system")))
        sys_block = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        sys_block.set_margin_start(18)
        sys_block.set_margin_bottom(4)

        wei_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        wei_row.set_margin_top(2)
        wei_row.set_margin_bottom(2)
        wei_k = Gtk.Label(label=t("sys.rating"), xalign=0.0)
        wei_k.add_css_class("cp-field-key")
        wei_k.set_size_request(164, -1)
        wei_k.set_valign(Gtk.Align.CENTER)
        wei_row.append(wei_k)

        wei_val_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        wei_val_box.set_valign(Gtk.Align.CENTER)
        wei_score = Gtk.Label(label="7.9")
        wei_score.add_css_class("cp-wei-badge")
        wei_val_box.append(wei_score)

        wei_link = self._make_win7_link(
            t("sys.wei_label"),
            lambda: self._dispatch_action(("app", "taskmgr")),
        )
        wei_link.set_valign(Gtk.Align.CENTER)
        wei_val_box.append(wei_link)
        wei_row.append(wei_val_box)
        sys_block.append(wei_row)

        cpu_str = f"{info['cpu_model']} ({t('sys.cores', n=info['cpu_cores'])})"
        sys_block.append(self._make_kv_row(t("sys.cpu"), cpu_str, key_width=164))

        if info["mem_total_gb"] > 0:
            total_s = f"{info['mem_total_gb']:.2f} GB"
            if info["mem_avail_gb"] > 0:
                ram_s = t("sys.ram_usable", total=total_s, avail=f"{info['mem_avail_gb']:.2f} GB")
            else:
                ram_s = total_s
        else:
            ram_s = "—"
        sys_block.append(self._make_kv_row(t("sys.ram"), ram_s, key_width=164))
        sys_block.append(
            self._make_kv_row(
                t("sys.type"),
                t("sys.type_fmt", bits=info["bits"], arch=info["arch"]),
                key_width=164,
            )
        )
        sys_block.append(
            self._make_kv_row(
                t("sys.desktop"),
                f"{info['desktop']} ({info['session']})",
                key_width=164,
            )
        )
        pane.append(sys_block)

        # Section 3: Computer Name, Domain, and Workgroup Settings
        pane.append(self._make_section_header(t("sys.sec_computer_win7")))
        comp_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
        comp_row.set_margin_start(18)
        comp_row.set_margin_end(8)
        comp_row.set_margin_bottom(4)

        comp_kv = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        comp_kv.set_hexpand(True)
        comp_kv.append(self._make_kv_row(t("sys.hostname"), info["hostname"], key_width=164))
        comp_kv.append(self._make_kv_row(t("sys.fullname"), info["hostname"], key_width=164))
        comp_kv.append(self._make_kv_row(t("sys.user"), info["username"], key_width=164))
        comp_kv.append(
            self._make_kv_row(
                t("sys.uptime"),
                t("sys.uptime_fmt", d=info["up_days"], h=info["up_hours"], m=info["up_mins"]),
                key_width=164,
            )
        )
        comp_row.append(comp_kv)

        comp_actions = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        comp_actions.set_valign(Gtk.Align.START)
        comp_actions.set_halign(Gtk.Align.END)

        def _on_change_settings() -> None:
            self._show_notice(
                t("sys.notice_hostname", host=info["hostname"], os=info["os_pretty"])
            )
            self._dispatch_action(("gcc", "system"))

        chg_btn = self._make_win7_link(
            t("sys.change_settings"),
            _on_change_settings,
            uac=True,
            wrap=False,
        )
        chg_btn.set_halign(Gtk.Align.END)
        comp_actions.append(chg_btn)
        tm_btn = self._make_win7_link(
            t("sys.btn_taskmgr"),
            lambda: self._dispatch_action(("app", "taskmgr")),
            icon_name="utilities-system-monitor",
            wrap=False,
        )
        tm_btn.set_halign(Gtk.Align.END)
        comp_actions.append(tm_btn)
        comp_row.append(comp_actions)
        pane.append(comp_row)

        # Section 4: Windows Activation + Bottom-Right 96x34px Clean-Room Genuine Seal
        pane.append(self._make_section_header(t("sys.sec_activation")))
        act_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
        act_row.set_margin_start(18)
        act_row.set_margin_end(8)
        act_row.set_margin_top(2)

        act_left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        act_left.set_hexpand(True)
        act_left.set_valign(Gtk.Align.START)

        act_status = Gtk.Label(label=t("sys.activated"), xalign=0.0)
        act_status.add_css_class("cp-field-val")
        act_status.set_selectable(True)
        act_left.append(act_status)

        act_left.append(
            self._make_kv_row(
                t("sys.product_id"),
                f"AERO7-{info['arch'].upper()}-{info['bits']}BIT-CLEANROOM",
                key_width=164,
            )
        )
        act_left.append(
            self._make_kv_row(
                t("sys.kernel"),
                f"Linux {info['kernel']}",
                key_width=164,
            )
        )
        act_row.append(act_left)

        seal_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        seal_col.set_halign(Gtk.Align.END)
        seal_col.set_valign(Gtk.Align.END)
        seal_col.append(make_sys_genuine_badge())
        learn_link = self._make_win7_link(
            t("sys.learn_more"),
            lambda: self._dispatch_action(("app", "aero7-prefs")),
            wrap=False,
        )
        learn_link.set_halign(Gtk.Align.END)
        seal_col.append(learn_link)
        act_row.append(seal_col)
        pane.append(act_row)

    # ------------------------------------------------------------------
    # Page 2: Personalization (Delegated to pages_personalize.py - M3.4)
    # ------------------------------------------------------------------

    def _rebuild_personalization_page(self) -> None:
        rebuild_personalization_page(self, make_glass_swatch_tile)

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
            "streak-intensity",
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
        sync_personalization_from_gsettings(self)

    # ------------------------------------------------------------------
    # Page 3: Programs and Features (1:1 Win7 Command Bar + ColumnView + Details Pane)
    # ------------------------------------------------------------------

    def _rebuild_programs_page(self) -> None:
        container = self._page_containers["programs"]
        clear_box(container)
        self._prog_widgets = {}
        t = self.i18n.t

        root = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        root.set_hexpand(True)
        root.set_vexpand(True)

        sb = self._make_sidebar(
            "programs",
            primary_links=[
                (t("prog.sidebar_updates"), self._reload_programs_clicked, False),
                (t("prog.sidebar_features"), lambda: self._dispatch_action(("gcc", "applications")), False, "uac"),
                (t("app.default_programs"), lambda: self.navigate("default_programs"), False),
                (t("app.gadgets"), lambda: self._dispatch_action(("app", "gadgets")), False),
            ],
            see_also_links=[
                (t("app.system"), lambda: self.navigate("system")),
                (t("app.personalization"), lambda: self.navigate("personalization")),
            ],
        )
        root.append(sb)

        pane = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        pane.set_hexpand(True)
        pane.set_vexpand(True)
        root.append(pane)
        container.append(root)

        # Pure-white Win7 header ("Uninstall or change a program")
        hdr_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        hdr_box.set_margin_start(20)
        hdr_box.set_margin_end(20)
        hdr_box.set_margin_top(14)
        hdr_box.set_margin_bottom(10)

        title = Gtk.Label(label=t("prog.heading_win7"), xalign=0.0)
        title.add_css_class("cp-page-title")
        hdr_box.append(title)

        sub = Gtk.Label(label=t("prog.subtitle_win7"), xalign=0.0)
        sub.add_css_class("cp-page-subtitle")
        sub.set_wrap(True)
        hdr_box.append(sub)
        pane.append(hdr_box)

        # Authentic Full-Width 36px Ice-Blue Win7 Command Bar:
        #   Left: Organize v (always visible) + [Uninstall | Change | Repair] (shown only when selected)
        #   Right: View switcher v + 18px Win7 blue circular '?' help button
        toolbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        toolbar.add_css_class("cp-sub-toolbar")
        toolbar.add_css_class("cp-win7-cmdbar")
        toolbar.add_css_class("cp-prog-cmdbar")
        pane.append(toolbar)

        btn_org = Gtk.Button(label=f"{t('prog.cmd_organize')} ▾")
        btn_org.add_css_class("cp-win7-cmd-btn")
        btn_org.set_focus_on_click(False)
        btn_org.set_cursor_from_name("pointer")
        btn_org.connect("clicked", self._show_prog_organize_popover)
        toolbar.append(btn_org)

        sel_actions_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        sel_actions_box.set_visible(False)

        cmd_sep = Gtk.Box()
        cmd_sep.add_css_class("cp-win7-cmd-sep")
        cmd_sep.set_valign(Gtk.Align.CENTER)
        sel_actions_box.append(cmd_sep)

        for action_id, label_key in (
            ("uninstall", "prog.cmd_uninstall"),
            ("change", "prog.cmd_change"),
            ("repair", "prog.cmd_repair"),
        ):
            cbtn = Gtk.Button(label=t(label_key))
            cbtn.add_css_class("cp-win7-cmd-btn")
            cbtn.set_focus_on_click(False)
            cbtn.set_cursor_from_name("pointer")
            cbtn.set_sensitive(False)
            cbtn.connect("clicked", lambda _b, aid=action_id: self._on_prog_cmd_action(aid))
            sel_actions_box.append(cbtn)
            self._prog_widgets[f"btn_{action_id}"] = cbtn

        toolbar.append(sel_actions_box)
        self._prog_widgets["sel_actions_box"] = sel_actions_box

        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        toolbar.append(spacer)

        # Right-side Win7 Command Bar View Switcher + Blue Circular '?' Help Button
        btn_view = Gtk.Button()
        btn_view.add_css_class("cp-win7-cmd-btn")
        btn_view.add_css_class("cp-prog-view-btn")
        btn_view.set_focus_on_click(False)
        btn_view.set_cursor_from_name("pointer")
        btn_view.set_tooltip_text(t("prog.view_tooltip"))
        view_inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=3)
        view_inner.set_valign(Gtk.Align.CENTER)
        view_inner.append(
            make_color_icon("aero7-view-details", 16, "aero7-bar-icon", fallback="view-list-symbolic")
        )
        view_inner.append(
            make_color_icon("aero7-addr-dropdown", 10, "aero7-bar-icon", fallback="pan-down-symbolic")
        )
        btn_view.set_child(view_inner)
        btn_view.connect("clicked", self._show_prog_view_popover)
        toolbar.append(btn_view)

        help_btn = self._make_help_button("programs")
        help_btn.set_valign(Gtk.Align.CENTER)
        help_btn.set_margin_start(4)
        help_btn.set_margin_end(2)
        toolbar.append(help_btn)

        # Sunken White Sortable Gtk.ColumnView (5 authentic Win7 columns)
        frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        frame.add_css_class("cp-pkg-frame")
        frame.add_css_class("cp-win7-sunken-list")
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
        if self._prog_view_density == "compact":
            col_view.add_css_class("density-compact")
        elif self._prog_view_density == "relaxed":
            col_view.add_css_class("density-relaxed")
        col_view.set_show_column_separators(True)
        col_view.set_show_row_separators(False)
        self._prog_widgets["col_view"] = col_view

        # Column 1: Name (16px icon + crisp label, zero modern colored pills)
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
            li.set_child(box)

        def _bind_name(_f: Gtk.SignalListItemFactory, li: Gtk.ListItem) -> None:
            item = li.get_item()
            box = li.get_child()
            if item is None or box is None:
                return
            ic = box.get_first_child()
            lbl = ic.get_next_sibling()
            if lbl is not None:
                lbl.set_text(item.name)

        f_name.connect("setup", _setup_name)
        f_name.connect("bind", _bind_name)
        c_name = Gtk.ColumnViewColumn(title=t("prog.col_name"), factory=f_name)
        c_name.set_fixed_width(280)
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

        col_view.append_column(_make_text_col(t("prog.col_publisher"), "publisher", self._cmp_pkg_pub, fixed_w=190))
        col_view.append_column(_make_text_col(t("prog.col_date"), "install_date", self._cmp_pkg_date, fixed_w=104))
        col_view.append_column(_make_text_col(t("prog.col_size"), "size_str", self._cmp_pkg_size, fixed_w=88, xalign=1.0))
        col_view.append_column(_make_text_col(t("prog.col_version"), "version", self._cmp_pkg_ver, expand=True))

        sort_model = Gtk.SortListModel(model=filter_model, sorter=col_view.get_sorter())
        self._pkg_selection = Gtk.SingleSelection(model=sort_model)
        self._pkg_selection.set_autoselect(False)
        self._pkg_selection.set_can_unselect(True)
        self._pkg_selection.set_selected(Gtk.INVALID_LIST_POSITION)
        self._pkg_selection.connect("notify::selected-item", self._on_pkg_selected)
        col_view.set_model(self._pkg_selection)
        col_view.sort_by_column(c_name, Gtk.SortType.ASCENDING)
        sw.set_child(col_view)

        # Bottom 66px Flush Ice-Blue Win7 Details Pane (1:1 aligned with M12 Explorer)
        details_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        details_bar.add_css_class("cp-pkg-details-bar")
        details_bar.set_size_request(-1, 66)
        details_bar.set_valign(Gtk.Align.END)
        details_bar.set_vexpand(False)
        details_bar.set_visible(self._prog_show_details_pane)

        d_icon = make_color_icon(
            "aero7-cp-programs",
            32,
            "cp-cat-icon",
            fallback="system-software-install",
        )
        d_icon.set_valign(Gtk.Align.CENTER)
        details_bar.append(d_icon)

        d_text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        d_text.set_hexpand(True)
        d_text.set_valign(Gtk.Align.CENTER)

        d_row1 = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
        d_top = Gtk.Label(label=t("prog.details_all_title"), xalign=0.0)
        d_top.add_css_class("cp-details-primary")
        d_top.set_ellipsize(Pango.EllipsizeMode.END)
        d_row1.append(d_top)

        d_meta1 = Gtk.Label(label="", xalign=0.0)
        d_meta1.add_css_class("cp-details-meta")
        d_meta1.set_ellipsize(Pango.EllipsizeMode.END)
        d_meta1.set_hexpand(True)
        d_row1.append(d_meta1)
        d_text.append(d_row1)

        d_sub = Gtk.Label(label=t("prog.loading") if not self._pkg_loaded else "", xalign=0.0)
        d_sub.add_css_class("cp-details-sub")
        d_sub.set_ellipsize(Pango.EllipsizeMode.END)
        d_text.append(d_sub)

        details_bar.append(d_text)
        pane.append(details_bar)
        self._prog_widgets["details_bar"] = details_bar
        self._prog_widgets["detail_top"] = d_top
        self._prog_widgets["detail_meta1"] = d_meta1
        self._prog_widgets["detail_sub"] = d_sub

        if self._pkg_loaded:
            self._update_prog_details_summary()

    def _show_prog_organize_popover(self, btn: Gtk.Button) -> None:
        t = self.i18n.t
        pop = self._make_win32_menu(btn, min_width=196)
        for src_id, label in (
            ("ALL", t("prog.source_all")),
            ("RPM", "RPM"),
            ("Flatpak", "Flatpak"),
        ):
            is_cur = self._pkg_source_filter == src_id
            pop.add_item(
                label,
                lambda s=src_id: self._set_prog_source_filter(s),
                checked=is_cur,
                radio=True,
                bold=is_cur,
            )
        pop.add_separator()

        def _build_layout_sub(sub: Win32MenuPopover) -> None:
            sub.add_item(
                t("prog.cmd_details_pane"),
                self._toggle_prog_details_pane,
                checked=self._prog_show_details_pane,
            )

        pop.add_submenu(t("prog.cmd_layout"), _build_layout_sub, icon_name="aero7-cmd-layout")
        pop.add_separator()
        pop.add_item(
            t("nav.refresh"),
            self._reload_programs_clicked,
            icon_name="aero7-addr-refresh",
            shortcut="F5",
        )
        if self._pkg_filter_text:
            pop.add_item(
                t("prog.cmd_clear_filter"),
                lambda: self.search_entry.set_text(""),
                icon_name="aero7-search-clear",
            )
        pop.popup()

    def _show_prog_view_popover(self, btn: Gtk.Button) -> None:
        t = self.i18n.t
        pop = self._make_win32_menu(btn, min_width=176)
        for mode_id, lbl_key in (
            ("details", "prog.view_details"),
            ("compact", "prog.view_compact"),
            ("relaxed", "prog.view_relaxed"),
        ):
            is_cur = self._prog_view_density == mode_id
            pop.add_item(
                t(lbl_key),
                lambda m=mode_id: self._set_prog_view_density(m),
                checked=is_cur,
                radio=True,
                bold=is_cur,
            )
        pop.add_separator()
        pop.add_item(
            t("prog.cmd_details_pane"),
            self._toggle_prog_details_pane,
            checked=self._prog_show_details_pane,
        )
        pop.popup()

    def _set_prog_view_density(self, density: str) -> None:
        self._prog_view_density = density
        cv = self._prog_widgets.get("col_view")
        if cv is not None:
            cv.remove_css_class("density-compact")
            cv.remove_css_class("density-relaxed")
            if density == "compact":
                cv.add_css_class("density-compact")
            elif density == "relaxed":
                cv.add_css_class("density-relaxed")

    def _toggle_prog_details_pane(self) -> None:
        self._prog_show_details_pane = not self._prog_show_details_pane
        bar = self._prog_widgets.get("details_bar")
        if bar is not None:
            bar.set_visible(self._prog_show_details_pane)

    def _set_prog_source_filter(self, src_id: str) -> None:
        self._pkg_source_filter = src_id
        self._apply_program_filter()

    def _on_prog_cmd_action(self, action_id: str) -> None:
        if self._pkg_selection is None:
            return
        item = self._pkg_selection.get_selected_item()
        if item is None:
            return
        t = self.i18n.t
        if action_id == "uninstall":
            cmd = f"flatpak uninstall {item.name}" if item.source == "Flatpak" else f"sudo dnf remove {item.name}"
            self._show_notice(t("prog.notice_uninstall", name=item.name, cmd=cmd))
        elif action_id == "change":
            self._show_notice(
                t(
                    "prog.notice_change",
                    name=item.name,
                    ver=item.version,
                    pub=item.publisher,
                    summary=item.summary or item.source,
                )
            )
        elif action_id == "repair":
            cmd = "flatpak repair" if item.source == "Flatpak" else f"sudo dnf reinstall {item.name}"
            self._show_notice(t("prog.notice_repair", name=item.name, cmd=cmd))

    def _update_prog_details_summary(self) -> None:
        d_top = self._prog_widgets.get("detail_top")
        d_meta1 = self._prog_widgets.get("detail_meta1")
        d_sub = self._prog_widgets.get("detail_sub")
        if d_top is None or d_meta1 is None or d_sub is None or self._pkg_store is None:
            return
        if self._pkg_loading:
            d_top.set_text(self.i18n.t("prog.details_all_title"))
            d_meta1.set_text("")
            d_sub.set_text(self.i18n.t("prog.loading"))
            return
        total_n = self._pkg_store.get_n_items()
        shown_n = self._pkg_selection.get_n_items() if self._pkg_selection is not None else total_n
        if shown_n == total_n:
            total_bytes = sum(int(r.get("size_bytes") or 0) for r in self._pkg_raw_cache)
            count_text = self.i18n.t("prog.count_win7", total=total_n)
        else:
            total_bytes = 0
            if self._pkg_selection is not None:
                for idx in range(shown_n):
                    it = self._pkg_selection.get_item(idx)
                    if it is not None:
                        total_bytes += int(getattr(it, "size_bytes", 0) or 0)
            count_text = self.i18n.t("prog.count_filtered", shown=shown_n, total=total_n)
        d_top.set_text(self.i18n.t("prog.details_all_title"))
        d_meta1.set_text(self.i18n.t("prog.details_total_size", size=format_bytes(total_bytes)))
        d_sub.set_text(count_text)

    @staticmethod
    def _cmp_ord(a_val: Any, b_val: Any) -> Gtk.Ordering:
        if a_val < b_val:
            return Gtk.Ordering.SMALLER
        if a_val > b_val:
            return Gtk.Ordering.LARGER
        return Gtk.Ordering.EQUAL

    def _cmp_pkg_name(self, a: PackageItem, b: PackageItem, *_args: Any) -> Gtk.Ordering:
        return self._cmp_ord(a.name.lower(), b.name.lower())

    def _cmp_pkg_pub(self, a: PackageItem, b: PackageItem, *_args: Any) -> Gtk.Ordering:
        return self._cmp_ord(a.publisher.lower(), b.publisher.lower())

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
        return (
            q in item.name.lower()
            or q in item.publisher.lower()
            or q in item.summary.lower()
            or q in item.version.lower()
        )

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
        if self._pkg_selection is None or self._pkg_selection.get_selected_item() is None:
            self._update_prog_details_summary()

    def _update_program_count_label(self) -> None:
        lbl = self._prog_widgets.get("count_lbl")
        if lbl is None:
            if self._pkg_selection is None or self._pkg_selection.get_selected_item() is None:
                self._update_prog_details_summary()
            return
        if self._pkg_store is None:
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
        d_meta1 = self._prog_widgets.get("detail_meta1")
        d_sub = self._prog_widgets.get("detail_sub")
        sel_box = self._prog_widgets.get("sel_actions_box")
        item = sel.get_selected_item()
        has_sel = item is not None
        if sel_box is not None:
            sel_box.set_visible(has_sel)
        for k in ("btn_uninstall", "btn_change", "btn_repair"):
            btn = self._prog_widgets.get(k)
            if btn is not None:
                btn.set_sensitive(has_sel)
        if d_top is None or d_sub is None:
            return
        if item is None:
            self._update_prog_details_summary()
            return
        t = self.i18n.t
        d_top.set_text(item.name)
        if d_meta1 is not None:
            d_meta1.set_text(
                f"{t('prog.details_publisher', pub=item.publisher)}    "
                f"{t('prog.details_version', ver=item.version)}    "
                f"{t('prog.details_size', size=item.size_str)}"
            )
        sub_parts = [t("prog.details_date", date=item.install_date)]
        if item.summary:
            sub_parts.append(item.summary)
        d_sub.set_text("  ·  ".join(sub_parts))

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
                    publisher=r.get("publisher", r["source"]),
                )
                for r in raw
            ]
            self._pkg_store.splice(0, self._pkg_store.get_n_items(), items)
        if self._pkg_selection is not None:
            self._pkg_selection.set_selected(Gtk.INVALID_LIST_POSITION)
        self._update_program_count_label()
        if self._pkg_selection is None or self._pkg_selection.get_selected_item() is None:
            self._update_prog_details_summary()
        return False

    # ------------------------------------------------------------------
    # Page 4: Network and Sharing Center (1:1 Win7 Cardless Horizontal Topology)
    # ------------------------------------------------------------------

    def _rebuild_network_page(self) -> None:
        container = self._page_containers["network"]
        clear_box(container)
        t = self.i18n.t
        info = collect_network_info()

        shell, pane = self._make_subpage_shell(
            "network",
            primary_links=[
                (t("net.change_adapter"), lambda: self._dispatch_action(("gcc", "network")), False),
                (t("net.sidebar_sharing"), lambda: self._dispatch_action(("gcc", "privacy")), False),
                (t("sidebar.refresh"), self._rebuild_network_page, False),
            ],
            see_also_links=[
                (t("app.system"), lambda: self.navigate("system")),
                (t("app.privacy"), lambda: self._dispatch_action(("gcc", "privacy"))),
                (t("app.region"), lambda: self.navigate("region")),
            ],
        )
        pane.set_spacing(4)
        container.append(shell)

        title = Gtk.Label(label=t("net.page_heading"), xalign=0.0)
        title.add_css_class("cp-page-title")
        pane.append(title)

        # Top 1:1 Win7 Compact Horizontal 3-Node Topology (~82px tall, zero card chrome)
        topo_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        topo_row.add_css_class("cp-win7-net-topology")
        topo_row.set_hexpand(True)

        diag = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        diag.set_hexpand(True)
        diag.set_margin_start(10)

        def _make_node(icon: str, node_title: str, node_sub: str = "") -> Gtk.Box:
            col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
            col.set_halign(Gtk.Align.CENTER)
            col.set_valign(Gtk.Align.START)
            col.set_size_request(104, -1)
            ic = make_color_icon(icon, 36, "cp-cat-icon", fallback="preferences-system")
            ic.set_halign(Gtk.Align.CENTER)
            col.append(ic)
            tl = Gtk.Label(label=node_title)
            tl.add_css_class("cp-net-node-title")
            tl.set_halign(Gtk.Align.CENTER)
            tl.set_ellipsize(Pango.EllipsizeMode.END)
            col.append(tl)
            if node_sub:
                sl = Gtk.Label(label=node_sub)
                sl.add_css_class("cp-net-node-sub")
                sl.set_halign(Gtk.Align.CENTER)
                sl.set_ellipsize(Pango.EllipsizeMode.END)
                col.append(sl)
            return col

        diag.append(_make_node("computer", info["hostname"], f"({t('net.this_pc')})"))
        diag.append(make_net_connector(info["has_network"], height=36))
        diag.append(_make_node("network-workgroup", t("net.network"), info["primary_iface"] or t("net.no_net")))
        diag.append(make_net_connector(info["has_internet"], height=36))
        diag.append(
            _make_node(
                "web-browser",
                t("net.internet"),
                "" if info["has_internet"] else t("net.disconnected"),
            )
        )
        topo_row.append(diag)

        map_link = self._make_win7_link(t("net.full_map"), self._rebuild_network_page, wrap=False)
        map_link.set_valign(Gtk.Align.START)
        map_link.set_margin_start(10)
        map_link.set_margin_top(2)
        topo_row.append(map_link)
        pane.append(topo_row)

        # Middle Section: View your active networks (Compact 2-column rows matching Win7 density)
        conn_link = self._make_win7_link(
            t("net.connect_disconnect"),
            lambda: self._dispatch_action(("gcc", "network")),
            wrap=False,
        )
        pane.append(self._make_section_header(t("net.sec_active_win7"), right_widget=conn_link))

        adapters = [a for a in info["adapters"] if not a["is_loopback"]]
        if not adapters:
            adapters = info["adapters"]

        def _show_adapter_status(ad_info: dict[str, Any]) -> None:
            ipv4_txt = ", ".join(ad_info["ipv4"]) if ad_info["ipv4"] else t("net.none")
            traffic_txt = t(
                "net.traffic_fmt",
                rx=format_bytes(ad_info["rx_bytes"]),
                tx=format_bytes(ad_info["tx_bytes"]),
            )
            msg = (
                f"{t('net.ipv4')} {ipv4_txt}\n"
                f"{t('net.mac')} {ad_info['mac']}\n"
                f"{t('net.traffic')} {traffic_txt}"
            )
            show_aero7_info_dialog(
                self,
                title=t("net.conn_status_title", iface=ad_info["name"]),
                heading=ad_info["name"],
                message=msg,
                icon_name="network-wired",
                title_icon="network-workgroup",
                ok_label=t("reg.dialog_ok"),
                width=410,
            )

        if not adapters:
            empty = Gtk.Label(label=t("net.no_adapters"), xalign=0.0)
            empty.add_css_class("cp-empty-state")
            empty.set_margin_start(14)
            pane.append(empty)
        else:
            for idx, ad in enumerate(adapters):
                if idx > 0:
                    div = Gtk.Box()
                    div.add_css_class("cp-win7-divider")
                    div.set_margin_start(14)
                    div.set_margin_top(2)
                    div.set_margin_bottom(2)
                    pane.append(div)

                ipv4_s = ", ".join(ad["ipv4"]) if ad["ipv4"] else t("net.none")
                tip_txt = (
                    f"{t('net.ipv4')} {ipv4_s}  |  {t('net.mac')} {ad['mac']}  |  "
                    + t(
                        "net.traffic_fmt",
                        rx=format_bytes(ad["rx_bytes"]),
                        tx=format_bytes(ad["tx_bytes"]),
                    )
                )

                net_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=20)
                net_row.add_css_class("cp-net-active-row")
                net_row.set_margin_start(14)
                net_row.set_margin_top(2)
                net_row.set_margin_bottom(2)
                net_row.set_tooltip_text(tip_txt)

                # Left column: 32px Network Icon + Name + Network Profile link
                left_col = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
                left_col.set_size_request(216, -1)
                left_col.set_valign(Gtk.Align.CENTER)
                left_col.append(make_color_icon("network-workgroup", 32, "cp-cat-icon"))

                left_txt = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
                left_txt.set_valign(Gtk.Align.CENTER)
                nt_lbl = Gtk.Label(label=t("net.network") if idx == 0 else ad["name"], xalign=0.0)
                nt_lbl.add_css_class("cp-field-val-strong")
                left_txt.append(nt_lbl)
                sub_txt = t("net.work_network") if ad["is_up"] else f"{t('net.disconnected')} ({ad['operstate']})"
                sub_btn = self._make_win7_link(
                    sub_txt,
                    lambda a=ad: _show_adapter_status(a),
                    wrap=False,
                )
                left_txt.append(sub_btn)
                left_col.append(left_txt)
                net_row.append(left_col)

                # Right column: Compact 2-line Win7 Access type / Connections (+ inline IPv4 readout)
                right_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
                right_col.set_hexpand(True)
                right_col.set_valign(Gtk.Align.CENTER)

                acc_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
                ak = Gtk.Label(label=t("net.access_type"), xalign=0.0)
                ak.add_css_class("cp-field-key")
                ak.add_css_class("cp-net-kv-key")
                ak.set_size_request(86, -1)
                acc_row.append(ak)
                access_str = t("net.access_internet") if (ad["is_up"] and info["has_internet"]) else t("net.access_local")
                av = Gtk.Label(label=access_str, xalign=0.0)
                av.add_css_class("cp-field-val")
                acc_row.append(av)
                if ad["ipv4"]:
                    ip_hint = Gtk.Label(label=f"  ({ad['ipv4'][0]})", xalign=0.0)
                    ip_hint.add_css_class("cp-net-node-sub")
                    ip_hint.set_ellipsize(Pango.EllipsizeMode.END)
                    acc_row.append(ip_hint)
                right_col.append(acc_row)

                conn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
                ck = Gtk.Label(label=t("net.connections"), xalign=0.0)
                ck.add_css_class("cp-field-key")
                ck.add_css_class("cp-net-kv-key")
                ck.set_size_request(86, -1)
                ck.set_valign(Gtk.Align.CENTER)
                conn_row.append(ck)
                conn_val = self._make_win7_link(
                    ad["name"],
                    lambda a=ad: _show_adapter_status(a),
                    icon_name="network-wired",
                    wrap=False,
                )
                conn_val.set_valign(Gtk.Align.CENTER)
                conn_row.append(conn_val)
                right_col.append(conn_row)

                net_row.append(right_col)
                pane.append(net_row)

        # Bottom Section: Change your networking settings (4 classic 32px-icon Win7 task rows, zero clipping)
        pane.append(self._make_section_header(t("net.sec_change")))

        def _run_net_troubleshoot() -> None:
            fresh = collect_network_info()
            up_ads = [a for a in fresh["adapters"] if not a["is_loopback"] and a["is_up"]]
            if up_ads:
                first = up_ads[0]
                ip_s = first["ipv4"][0] if first["ipv4"] else first["operstate"]
                self._show_notice(t("net.diag_ok", iface=first["name"], ip=ip_s))
            else:
                self._show_notice(t("net.diag_offline"))

        change_tasks: list[tuple[str, str, str, str, Callable[[], Any]]] = [
            ("aero7-cp-network", "network-wired", t("net.task_setup"), t("net.task_setup_desc"), lambda: self._dispatch_action(("gcc", "network"))),
            ("network-workgroup", "network-workgroup", t("net.task_connect"), t("net.task_connect_desc"), lambda: self._dispatch_action(("gcc", "network"))),
            ("aero7-cp-privacy", "preferences-system", t("net.task_sharing"), t("net.task_sharing_desc"), lambda: self._dispatch_action(("gcc", "privacy"))),
            ("dialog-information", "dialog-information", t("net.task_troubleshoot"), t("net.task_troubleshoot_desc"), _run_net_troubleshoot),
        ]
        for icon_name, fallback, task_title, task_desc, cb in change_tasks:
            trow = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            trow.set_margin_start(14)
            trow.set_margin_top(2)
            trow.set_margin_bottom(2)
            ic = make_color_icon(icon_name, 32, "cp-cat-icon", fallback=fallback)
            ic.set_valign(Gtk.Align.START)
            trow.append(ic)

            tcol = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
            tcol.set_hexpand(True)
            tlink = self._make_win7_link(task_title, cb)
            tcol.append(tlink)
            tdesc = Gtk.Label(label=task_desc, xalign=0.0)
            tdesc.add_css_class("cp-page-subtitle")
            tdesc.set_wrap(True)
            tcol.append(tdesc)
            trow.append(tcol)
            pane.append(trow)

    # ------------------------------------------------------------------
    # Page 5: Power Options (1:1 Win7 Cardless Radio Plans + Collapsible Additional Plans)
    # ------------------------------------------------------------------

    def _rebuild_power_page(self) -> None:
        container = self._page_containers["power"]
        clear_box(container)
        t = self.i18n.t
        pinfo = collect_power_profiles()
        bl_info = collect_backlight_info()

        if pinfo["active"] == "performance":
            self._power_show_additional = True

        idle_dd_ref: list[Gtk.DropDown] = []
        plan_settings_box_ref: list[Gtk.Box] = []

        def _toggle_plan_settings(force_open: bool = False) -> None:
            if force_open:
                self._power_show_plan_settings = True
            else:
                self._power_show_plan_settings = not self._power_show_plan_settings
            if plan_settings_box_ref:
                plan_settings_box_ref[0].set_visible(self._power_show_plan_settings)
            if self._power_show_plan_settings and idle_dd_ref:
                idle_dd_ref[0].grab_focus()

        shell, pane = self._make_subpage_shell(
            "power",
            primary_links=[
                (t("pwr.sidebar_buttons"), lambda: self._dispatch_action(("gcc", "power")), False),
                (t("pwr.sidebar_display"), lambda: _toggle_plan_settings(force_open=True), False),
                (t("pwr.sidebar_sleep"), lambda: _toggle_plan_settings(force_open=True), False),
                (t("pwr.btn_gnome"), lambda: self._dispatch_action(("gcc", "power")), False),
            ],
            see_also_links=[
                (t("app.personalization"), lambda: self.navigate("personalization")),
                (t("app.users"), lambda: self.navigate("users")),
                (t("app.system"), lambda: self.navigate("system")),
            ],
        )
        pane.set_spacing(6)
        container.append(shell)

        title = Gtk.Label(label=t("pwr.page_heading"), xalign=0.0)
        title.add_css_class("cp-page-title")
        pane.append(title)

        intro = Gtk.Label(label=t("pwr.intro"), xalign=0.0)
        intro.add_css_class("cp-page-subtitle")
        intro.set_wrap(True)
        intro.set_max_width_chars(76)
        pane.append(intro)

        # Win7 Classic Plan Column (aligned preferred plans + collapsible additional plans)
        plan_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        plan_col.set_size_request(560, -1)
        plan_col.set_halign(Gtk.Align.START)
        pane.append(plan_col)

        # Preferred Plans Section (Pure white, inline rule, zero cards)
        plan_col.append(self._make_section_header(t("pwr.sec_plans")))

        group_leader: Gtk.CheckButton | None = None
        plan_radios: list[Gtk.CheckButton] = []

        def _sync_radio_bold() -> None:
            for r in plan_radios:
                if r.get_active():
                    r.add_css_class("active-plan-radio")
                else:
                    r.remove_css_class("active-plan-radio")

        def _make_plan_row(pid: str, ptitle: str, pdesc: str) -> Gtk.Box:
            nonlocal group_leader
            supported = (not pinfo["available"]) or (pid in pinfo["profiles"])
            is_active = pinfo["active"] == pid

            row_wrap = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            row_wrap.set_margin_start(10)
            row_wrap.set_margin_top(4)
            row_wrap.set_margin_bottom(6)

            top_line = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            radio = Gtk.CheckButton(label=ptitle)
            radio.add_css_class("cp-radio")
            if is_active:
                radio.add_css_class("active-plan-radio")
            if group_leader is None:
                group_leader = radio
            else:
                radio.set_group(group_leader)
            radio.set_active(is_active)
            radio.set_sensitive(pinfo["available"] and supported)
            if not pinfo["available"]:
                radio.set_tooltip_text(t("notice.power_unavailable"))
            radio.set_hexpand(True)
            plan_radios.append(radio)

            def _on_toggled(btn: Gtk.CheckButton, profile_id: str = pid) -> None:
                _sync_radio_bold()
                if self._syncing or not btn.get_active():
                    return
                if not pinfo["available"]:
                    self._show_notice(t("notice.power_unavailable"))
                    return
                self._apply_power_profile_async(profile_id)

            radio.connect("toggled", _on_toggled)
            top_line.append(radio)

            chg_link = self._make_win7_link(
                t("pwr.change_plan"),
                lambda: _toggle_plan_settings(force_open=False),
                wrap=False,
            )
            chg_link.set_valign(Gtk.Align.CENTER)
            top_line.append(chg_link)
            row_wrap.append(top_line)

            desc = Gtk.Label(label=pdesc, xalign=0.0)
            desc.add_css_class("cp-page-subtitle")
            desc.set_wrap(True)
            desc.set_margin_start(22)
            row_wrap.append(desc)
            return row_wrap

        plan_col.append(_make_plan_row("balanced", t("pwr.balanced"), t("pwr.balanced_desc")))
        plan_col.append(_make_plan_row("power-saver", t("pwr.saver"), t("pwr.saver_desc")))

        # Collapsible "Show additional plans" Section (1:1 Win7 inline rule + circular v/^ button)
        add_btn = Gtk.Button(label="⌃" if self._power_show_additional else "⌄")
        add_btn.add_css_class("cp-win7-expand-btn")
        add_btn.set_focus_on_click(False)
        add_btn.set_cursor_from_name("pointer")
        add_btn.set_valign(Gtk.Align.CENTER)

        add_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        add_hdr.add_css_class("cp-section-header")
        add_hdr.set_hexpand(True)

        add_lbl = Gtk.Label(
            label=t("pwr.hide_additional") if self._power_show_additional else t("pwr.show_additional"),
            xalign=0.0,
        )
        add_lbl.add_css_class("cp-section-title")
        add_lbl.set_valign(Gtk.Align.CENTER)
        add_hdr.append(add_lbl)

        add_rule = Gtk.Box()
        add_rule.add_css_class("cp-section-rule")
        add_rule.set_hexpand(True)
        add_rule.set_valign(Gtk.Align.CENTER)
        add_hdr.append(add_rule)
        add_hdr.append(add_btn)
        plan_col.append(add_hdr)

        add_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        add_box.append(_make_plan_row("performance", t("pwr.performance"), t("pwr.performance_desc")))
        add_box.set_visible(self._power_show_additional)
        plan_col.append(add_box)

        def _toggle_additional(_b: Gtk.Button) -> None:
            self._power_show_additional = not self._power_show_additional
            add_box.set_visible(self._power_show_additional)
            add_btn.set_label("⌃" if self._power_show_additional else "⌄")
            add_lbl.set_text(
                t("pwr.hide_additional") if self._power_show_additional else t("pwr.show_additional")
            )

        add_btn.connect("clicked", _toggle_additional)

        # Collapsible "Change plan settings" Display & Brightness Drawer (collapsed by default for 1:1 Win7 parity)
        plan_settings_wrap = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        plan_settings_wrap.set_margin_top(10)
        plan_settings_wrap.set_visible(self._power_show_plan_settings)
        plan_settings_box_ref.append(plan_settings_wrap)

        hide_link = self._make_win7_link(
            t("pwr.hide_plan_settings"),
            lambda: _toggle_plan_settings(force_open=False),
            wrap=False,
        )
        plan_settings_wrap.append(
            self._make_section_header(t("pwr.plan_settings_hdr"), right_widget=hide_link)
        )

        disp_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        disp_box.set_margin_start(12)
        disp_box.set_margin_top(2)

        idle_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        dlbl = Gtk.Label(label=t("pwr.idle_label"), xalign=0.0)
        dlbl.add_css_class("cp-field-key")
        dlbl.set_size_request(210, -1)
        idle_row.append(dlbl)

        labels = [t(k) for (_sec, k) in IDLE_DELAY_OPTIONS]
        dd = Gtk.DropDown.new_from_strings(labels)
        dd.add_css_class("cp-dropdown")
        idle_dd_ref.append(dd)

        cur_idle = 300
        if self.session_gsettings is not None:
            try:
                cur_idle = int(self.session_gsettings.get_uint("idle-delay"))
            except Exception:
                pass
        else:
            dd.set_sensitive(False)

        sel_idx = 2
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
        idle_row.append(dd)
        disp_box.append(idle_row)

        # Compact Win7 Screen Brightness Bar (uses frozen .aero7-win7-scale)
        br_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        br_lbl = Gtk.Label(label=t("pwr.brightness_label"), xalign=0.0)
        br_lbl.add_css_class("cp-field-key")
        br_lbl.set_size_request(210, -1)
        br_row.append(br_lbl)

        br_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 5.0, 100.0, 5.0)
        br_scale.add_css_class("aero7-win7-scale")
        br_scale.set_draw_value(False)
        br_scale.set_size_request(190, -1)
        br_scale.set_value(float(bl_info["pct"]))
        br_scale.set_sensitive(bool(bl_info["available"] and bl_info["writable"]))
        br_row.append(br_scale)

        br_val_lbl = Gtk.Label(
            label=f"{bl_info['pct']}%" if bl_info["available"] else t("pwr.brightness_na"),
            xalign=0.0,
        )
        br_val_lbl.add_css_class("cp-page-subtitle")
        br_row.append(br_val_lbl)

        def _on_brightness_changed(sc: Gtk.Scale) -> None:
            val = int(round(sc.get_value()))
            br_val_lbl.set_text(f"{val}%")
            if bl_info["available"] and bl_info["writable"]:
                set_backlight_percent_async(bl_info, val)

        br_scale.connect("value-changed", _on_brightness_changed)
        disp_box.append(br_row)

        adv_link = self._make_win7_link(
            t("pwr.btn_gnome"),
            lambda: self._dispatch_action(("gcc", "power")),
        )
        adv_link.set_margin_top(2)
        disp_box.append(adv_link)

        plan_settings_wrap.append(disp_box)
        plan_col.append(plan_settings_wrap)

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
    # Page 6: Region and Language (1:1 Win32 4-Tab Property Sheet + Live 5-Language Sync)
    # ------------------------------------------------------------------

    def _format_region_samples(self, now: datetime.datetime) -> dict[str, str]:
        lang = self.i18n.lang
        if lang in ("zh-CN", "zh-TW"):
            wk = ("星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日")[now.weekday()]
            return {
                "short_date_pat": "yyyy/M/d",
                "long_date_pat": "yyyy'年'M'月'd'日'",
                "short_time_pat": "H:mm",
                "long_time_pat": "H:mm:ss",
                "short_date": f"{now.year}/{now.month}/{now.day}",
                "long_date": f"{now.year}年{now.month}月{now.day}日 {wk}",
                "short_time": f"{now.hour}:{now.minute:02d}",
                "long_time": f"{now.hour}:{now.minute:02d}:{now.second:02d}",
                "first_day": self.i18n.t("reg.first_day_sun"),
            }
        if lang == "ja":
            wk = ("月", "火", "水", "木", "金", "土", "日")[now.weekday()]
            return {
                "short_date_pat": "yyyy/MM/dd",
                "long_date_pat": "yyyy'年'M'月'd'日'",
                "short_time_pat": "H:mm",
                "long_time_pat": "H:mm:ss",
                "short_date": now.strftime("%Y/%m/%d"),
                "long_date": f"{now.year}年{now.month}月{now.day}日 ({wk})",
                "short_time": f"{now.hour}:{now.minute:02d}",
                "long_time": f"{now.hour}:{now.minute:02d}:{now.second:02d}",
                "first_day": self.i18n.t("reg.first_day_sun"),
            }
        if lang == "ko":
            wk = ("월요일", "화요일", "수요일", "목요일", "금요일", "토요일", "일요일")[now.weekday()]
            return {
                "short_date_pat": "yyyy-MM-dd",
                "long_date_pat": "yyyy'년' M'월' d'일' dddd",
                "short_time_pat": "HH:mm",
                "long_time_pat": "HH:mm:ss",
                "short_date": now.strftime("%Y-%m-%d"),
                "long_date": f"{now.year}년 {now.month}월 {now.day}일 {wk}",
                "short_time": now.strftime("%H:%M"),
                "long_time": now.strftime("%H:%M:%S"),
                "first_day": self.i18n.t("reg.first_day_sun"),
            }
        return {
            "short_date_pat": "M/d/yyyy",
            "long_date_pat": "dddd, MMMM d, yyyy",
            "short_time_pat": "HH:mm",
            "long_time_pat": "HH:mm:ss",
            "short_date": f"{now.month}/{now.day}/{now.year}",
            "long_date": now.strftime("%A, %B %d, %Y"),
            "short_time": now.strftime("%H:%M"),
            "long_time": now.strftime("%H:%M:%S"),
            "first_day": self.i18n.t("reg.first_day_sun"),
        }

    def open_region_properties_dialog(self, initial_tab: int = 0) -> Aero7RegionPropertiesDialog:
        """Open the 4-tab classic Win32 Region and Language (intl.cpl) modal property sheet."""
        return open_region_properties_dialog(self, initial_tab=initial_tab)

    def _rebuild_region_page(self) -> None:
        container = self._page_containers["region"]
        clear_box(container)
        self._reg_widgets = {}
        self._clock_preview_labels = {}
        t = self.i18n.t
        rinfo = collect_region_info()
        has_gs = self.gsettings is not None

        nb_ref: list[Gtk.Notebook] = []

        def _select_tab(idx: int) -> None:
            self._region_active_tab = idx
            if nb_ref:
                nb_ref[0].set_current_page(idx)

        shell, pane = self._make_subpage_shell(
            "region",
            primary_links=[
                (t("app.region"), lambda: self.open_region_properties_dialog(0), True),
                (t("reg.sidebar_formats"), lambda: self.open_region_properties_dialog(0), False),
                (t("reg.sidebar_lang"), lambda: self.open_region_properties_dialog(2), False),
                (t("reg.btn_datetime"), lambda: self._dispatch_action(("gcc", "datetime")), False),
            ],
            see_also_links=[
                (t("app.personalization"), lambda: self.navigate("personalization")),
                (t("app.system"), lambda: self.navigate("system")),
                (t("reg.btn_region"), lambda: self._dispatch_action(("gcc", "region"))),
            ],
        )
        pane.set_spacing(8)
        container.append(shell)

        hdr_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        hdr_row.set_margin_end(26)
        title = Gtk.Label(label=t("app.region"), xalign=0.0)
        title.add_css_class("cp-page-title")
        title.set_hexpand(True)
        hdr_row.append(title)

        btn_classic = Gtk.Button(label=t("reg.open_classic_dialog"))
        btn_classic.add_css_class("aero7-win7-btn")
        btn_classic.add_css_class("primary")
        btn_classic.connect("clicked", lambda _b: self.open_region_properties_dialog(self._region_active_tab))
        hdr_row.append(btn_classic)
        pane.append(hdr_row)

        lang_labels = [
            t("reg.lang_auto"),
            "English",
            "简体中文",
            "繁體中文（台灣）",
            "日本語",
            "한국어",
        ]

        def _make_lang_dropdown(gs_key: str) -> Gtk.DropDown:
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
            return dd

        # Compact Classic Win32 4-Tab Property Sheet (Formats / Location / Keyboards & Languages / Administrative)
        sheet_wrap = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        sheet_wrap.set_size_request(620, -1)
        sheet_wrap.set_halign(Gtk.Align.START)
        pane.append(sheet_wrap)

        nb = Gtk.Notebook()
        nb.add_css_class("aero7-tabs")
        nb.set_hexpand(True)
        nb_ref.append(nb)

        # ---- Tab 0: Formats ----
        tab_fmt = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        tab_fmt.add_css_class("cp-win7-tab-sheet")

        fmt_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        fmt_lbl = Gtk.Label(label=t("reg.format_label"), xalign=0.0)
        fmt_lbl.add_css_class("cp-field-key")
        fmt_lbl.set_size_request(146, -1)
        fmt_row.append(fmt_lbl)
        dd_fmt = _make_lang_dropdown("theme-language")
        dd_fmt.set_hexpand(True)
        fmt_row.append(dd_fmt)
        tab_fmt.append(fmt_row)

        now = datetime.datetime.now()
        samples = self._format_region_samples(now)

        tab_fmt.append(self._make_section_header(t("reg.sec_dt_formats")))
        pat_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        pat_box.set_margin_start(8)
        pat_box.append(self._make_kv_row(t("reg.short_date"), samples["short_date_pat"], key_width=146))
        pat_box.append(self._make_kv_row(t("reg.long_date"), samples["long_date_pat"], key_width=146))
        pat_box.append(self._make_kv_row(t("reg.short_time"), samples["short_time_pat"], key_width=146))
        pat_box.append(self._make_kv_row(t("reg.long_time"), samples["long_time_pat"], key_width=146))
        pat_box.append(self._make_kv_row(t("reg.first_day"), samples["first_day"], key_width=146))
        tab_fmt.append(pat_box)

        ex_outer, ex_body = self._make_groupbox(t("reg.sec_examples"))
        ex_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
        ex_left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        ex_left.set_hexpand(True)

        for key_id, lbl_key in (
            ("short_date", "reg.short_date"),
            ("long_date", "reg.long_date"),
            ("short_time", "reg.short_time"),
            ("long_time", "reg.long_time"),
        ):
            r = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            kl = Gtk.Label(label=t(lbl_key), xalign=0.0)
            kl.add_css_class("cp-field-key")
            kl.set_size_request(126, -1)
            r.append(kl)
            vl = Gtk.Label(label=samples[key_id], xalign=0.0)
            vl.add_css_class("cp-field-val")
            vl.set_selectable(True)
            r.append(vl)
            ex_left.append(r)
            self._clock_preview_labels[key_id] = vl

        self._clock_date_lbl = self._clock_preview_labels["long_date"]
        self._clock_time_lbl = self._clock_preview_labels["long_time"]
        ex_row.append(ex_left)

        self._clock_da = make_analog_clock_widget(size=72)
        ex_row.append(self._clock_da)
        ex_body.append(ex_row)
        tab_fmt.append(ex_outer)

        fmt_act = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        fmt_act.set_halign(Gtk.Align.END)
        btn_add = Gtk.Button(label=t("reg.btn_additional"))
        btn_add.add_css_class("aero7-win7-btn")
        btn_add.connect("clicked", lambda _b: self.open_region_properties_dialog(0))
        fmt_act.append(btn_add)
        tab_fmt.append(fmt_act)

        nb.append_page(tab_fmt, Gtk.Label(label=t("reg.tab_formats")))

        # ---- Tab 1: Location ----
        tab_loc = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        tab_loc.add_css_class("cp-win7-tab-sheet")

        loc_hint = Gtk.Label(label=t("reg.location_hint"), xalign=0.0)
        loc_hint.add_css_class("cp-page-subtitle")
        loc_hint.set_wrap(True)
        tab_loc.append(loc_hint)

        loc_outer, loc_body = self._make_groupbox(t("reg.sec_location"))
        loc_body.append(self._make_kv_row(t("reg.timezone"), rinfo["timezone"], strong=True, key_width=156))
        loc_body.append(
            self._make_kv_row(
                t("reg.ntp"),
                t("reg.ntp_on") if rinfo["ntp_synced"] else t("reg.ntp_off"),
                key_width=156,
            )
        )
        sys_locale = os.environ.get("LC_ALL") or os.environ.get("LANG") or "en_US.UTF-8"
        loc_body.append(self._make_kv_row(t("reg.sys_locale"), sys_locale, key_width=156))
        tab_loc.append(loc_outer)

        loc_act = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        loc_act.set_halign(Gtk.Align.END)
        btn_loc_dt = Gtk.Button(label=t("reg.btn_datetime"))
        btn_loc_dt.add_css_class("aero7-win7-btn")
        btn_loc_dt.connect("clicked", lambda _b: self._dispatch_action(("gcc", "datetime")))
        loc_act.append(btn_loc_dt)
        tab_loc.append(loc_act)

        nb.append_page(tab_loc, Gtk.Label(label=t("reg.tab_location")))

        # ---- Tab 2: Keyboards and Languages ----
        tab_kb = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        tab_kb.add_css_class("cp-win7-tab-sheet")

        kb_outer, kb_body = self._make_groupbox(t("reg.sec_keyboards"))
        kb_hint = Gtk.Label(label=t("reg.keyboards_hint"), xalign=0.0)
        kb_hint.add_css_class("cp-page-subtitle")
        kb_hint.set_wrap(True)
        kb_body.append(kb_hint)
        kb_btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        kb_btn_row.set_halign(Gtk.Align.START)
        btn_kb = Gtk.Button(label=t("reg.btn_keyboards"))
        btn_kb.add_css_class("aero7-win7-btn")
        btn_kb.connect("clicked", lambda _b: self._dispatch_action(("gcc", "keyboard")))
        kb_btn_row.append(btn_kb)
        kb_body.append(kb_btn_row)
        tab_kb.append(kb_outer)

        dl_outer, dl_body = self._make_groupbox(t("reg.sec_display_lang"))
        for gs_key, label_key in (
            ("theme-language", "reg.theme_lang"),
            ("plugin-language", "reg.plugin_lang"),
        ):
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            kl = Gtk.Label(label=t(label_key), xalign=0.0)
            kl.add_css_class("cp-field-key")
            kl.set_size_request(156, -1)
            row.append(kl)
            dd = _make_lang_dropdown(gs_key)
            dd.set_hexpand(True)
            row.append(dd)
            dl_body.append(row)
            self._reg_widgets[gs_key] = dd

        dl_hint = Gtk.Label(label=t("reg.lang_hint"), xalign=0.0)
        dl_hint.add_css_class("cp-page-subtitle")
        dl_hint.set_wrap(True)
        dl_body.append(dl_hint)
        tab_kb.append(dl_outer)

        nb.append_page(tab_kb, Gtk.Label(label=t("reg.tab_keyboards")))

        # ---- Tab 3: Administrative ----
        tab_adm = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        tab_adm.add_css_class("cp-win7-tab-sheet")

        w_outer, w_body = self._make_groupbox(t("reg.sec_welcome"))
        w_hint = Gtk.Label(label=t("reg.welcome_hint"), xalign=0.0)
        w_hint.add_css_class("cp-page-subtitle")
        w_hint.set_wrap(True)
        w_body.append(w_hint)
        w_body.append(self._make_kv_row(t("reg.theme_lang"), self.i18n.lang, strong=True, key_width=156))
        w_body.append(self._make_kv_row(t("reg.sys_locale"), sys_locale, key_width=156))
        tab_adm.append(w_outer)

        nu_outer, nu_body = self._make_groupbox(t("reg.sec_non_unicode"))
        nu_body.append(
            self._make_kv_row(
                t("reg.encoding_label"),
                sys.getdefaultencoding().upper(),
                key_width=156,
            )
        )
        nu_btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        nu_btn_row.set_halign(Gtk.Align.START)
        btn_rg = Gtk.Button(label=t("reg.btn_region"))
        btn_rg.add_css_class("aero7-win7-btn")
        btn_rg.connect("clicked", lambda _b: self._dispatch_action(("gcc", "region")))
        nu_btn_row.append(btn_rg)
        nu_body.append(nu_btn_row)
        tab_adm.append(nu_outer)

        nb.append_page(tab_adm, Gtk.Label(label=t("reg.tab_admin")))

        nb.set_current_page(max(0, min(3, self._region_active_tab)))

        def _on_switch_page(_nb: Gtk.Notebook, _page: Gtk.Widget, page_num: int) -> None:
            self._region_active_tab = int(page_num)

        nb.connect("switch-page", _on_switch_page)
        sheet_wrap.append(nb)

        # Compact bottom dialog action links matching classic Win7 Region & Language
        foot_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        foot_row.set_halign(Gtk.Align.END)
        btn_dt = Gtk.Button(label=t("reg.btn_datetime"))
        btn_dt.add_css_class("aero7-win7-btn")
        btn_dt.connect("clicked", lambda _b: self._dispatch_action(("gcc", "datetime")))
        foot_row.append(btn_dt)

        btn_rg2 = Gtk.Button(label=t("reg.btn_region"))
        btn_rg2.add_css_class("aero7-win7-btn")
        btn_rg2.connect("clicked", lambda _b: self._dispatch_action(("gcc", "region")))
        foot_row.append(btn_rg2)
        sheet_wrap.append(foot_row)

        self._tick_clock()

    def _tick_clock(self) -> bool:
        now = datetime.datetime.now()
        if self._clock_preview_labels:
            samples = self._format_region_samples(now)
            for k, lbl in self._clock_preview_labels.items():
                if k in samples:
                    lbl.set_text(samples[k])
        else:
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
    # Page 7: User Accounts (Delegated to pages_personalize.py - M3.2)
    # ------------------------------------------------------------------

    def _rebuild_users_page(self) -> None:
        rebuild_users_page(self, collect_user_info)

    # ------------------------------------------------------------------
    # Live GSettings Sync & Keyboard Shortcuts
    # ------------------------------------------------------------------

    def _connect_gsettings_signals(self) -> None:
        if self.gsettings is None:
            return
        try:
            if _schema_has_key(self.gsettings, "theme-language"):
                self.gsettings.connect("changed::theme-language", self._on_theme_language_changed)
            if _schema_has_key(self.gsettings, "plugin-language"):
                self.gsettings.connect("changed::plugin-language", self._on_plugin_language_changed)
            for key in (
                "glass-tint-color",
                "blur-radius",
                "glass-opacity",
                "window-blur-radius",
                "window-glass-opacity",
                "streak-intensity",
                "enable-glass-transparency",
                "enable-aero-peek",
                "enable-flip3d",
                "enable-hot-track-glow",
                "enable-window-glass",
            ):
                if _schema_has_key(self.gsettings, key):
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
            elif self.current_page == "personalization_sound":
                vis = self._rebuild_personalization_sound_page()
                self.page_stack.set_visible_child_name(vis)
            elif self.current_page == "desktop_background":
                rebuild_desktop_background_page(self)
            elif self.current_page == "window_color":
                rebuild_window_color_page(self)
            elif self.current_page == "change_picture":
                rebuild_change_picture_page(self, collect_user_info)
            elif self.current_page == "display":
                rebuild_display_page(self)
            elif self.current_page == "mouse":
                rebuild_mouse_page(self)
            elif self.current_page == "default_programs":
                rebuild_default_programs_page(self)
            elif self.current_page == "fonts":
                rebuild_fonts_page(self)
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
        cleanup_personalize_timers(self)
        if self._notice_timer_id:
            GLib.source_remove(self._notice_timer_id)
            self._notice_timer_id = 0
        if self._region_props_dlg is not None:
            try:
                self._region_props_dlg.close()
            except Exception:
                pass
            self._region_props_dlg = None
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
        req_dialog: str | None = None

        i = 0
        while i < len(argv):
            arg = argv[i].strip()
            if arg.startswith("--page="):
                cand = resolve_page_alias(arg.split("=", 1)[1])
                if cand is not None:
                    req_page = cand
            elif arg == "--page" and i + 1 < len(argv):
                i += 1
                cand = resolve_page_alias(argv[i])
                if cand is not None:
                    req_page = cand
            elif arg.startswith("--view="):
                cand_v = arg.split("=", 1)[1].strip().lower()
                if cand_v in VALID_VIEWS:
                    req_view = cand_v
            elif arg == "--view" and i + 1 < len(argv):
                i += 1
                cand_v = argv[i].strip().lower()
                if cand_v in VALID_VIEWS:
                    req_view = cand_v
            elif arg.startswith("--dialog="):
                req_dialog = arg.split("=", 1)[1].strip().lower()
            elif arg == "--dialog" and i + 1 < len(argv):
                i += 1
                req_dialog = argv[i].strip().lower()
            elif not arg.startswith("-") and req_page is None:
                cand = resolve_page_alias(arg)
                if cand is not None:
                    req_page = cand
            i += 1

        existing = self.get_active_window()
        if isinstance(existing, Aero7ControlPanelWindow):
            target_page = req_page or existing.current_page
            existing.navigate(target_page, view_mode=req_view, record_history=True)
            existing.present()
            win = existing
        else:
            win = Aero7ControlPanelWindow(
                self,
                initial_page=req_page or "home",
                initial_view=req_view or "category",
            )
            win.present()

        if req_dialog in ("region", "intl", "intl.cpl"):
            GLib.idle_add(lambda w=win: (w.open_region_properties_dialog(0), False)[1])
        elif req_dialog in ("sound", "mmsys", "mmsys.cpl"):
            GLib.idle_add(
                lambda w=win: (
                    w._open_sound_dialog_or_page(initial_tab="playback", fallback_page="sound"),
                    False,
                )[1]
            )
        elif req_dialog in ("sounds", "sound_schemes"):
            GLib.idle_add(
                lambda w=win: (
                    w._open_sound_dialog_or_page(initial_tab="sounds", fallback_page="sound"),
                    False,
                )[1]
            )
        elif req_dialog in ("mouse", "main", "main.cpl"):
            GLib.idle_add(
                lambda w=win: (
                    pages_hardware.open_mouse_properties_dialog(w, initial_tab="pointers"),
                    False,
                )[1]
            )
        elif req_dialog in ("deskicons", "desktop_icons", "desk.cpl"):
            GLib.idle_add(
                lambda w=win: (open_desktop_icons_dialog(w), False)[1]
            )
        return 0


def main() -> int:
    app = Aero7ControlPanelApp()
    return app.run(sys.argv)


if __name__ == "__main__":
    raise SystemExit(main())
