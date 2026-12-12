#!/usr/bin/env python3
"""
Aero7 Control Panel - Hardware, Sound, Display, Mouse & Default Programs Sub-Pages.
Modular extension for aero7_control_panel.py (Track C-2 / M3.5).

Provides 4 real, actionable Windows 7 Ultimate Control Panel sub-pages:
  1. sound            - PipeWire (wpctl / pactl) output & input volume/mute/device switcher
                        + org.gnome.desktop.sound Aero7-Sounds theme & live event preview
  2. display          - Live monitor topology & resolution/scale cards, GNOME text-scaling-factor,
                        Night Light toggle/temperature, and GNOME Display settings shortcut
  3. mouse            - Live GNOME mouse speed, accel profile, natural scroll, left-handed mode
                        with Cairo button diagram, XCursor theme & size (24/32/48) live preview
  4. default_programs - Real gio mime viewer & switcher for browser, file manager, text editor,
                        photo viewer, video player & audio player (Aero7 Suite + PotPlayer Linux)

Zero third-party pip dependencies (Python 3 stdlib + PyGObject GTK4 / Gio / Gdk / Cairo / Pango).
Full 5-language support (en, zh-CN, zh-TW, ja, ko) synced live to Aero7 GSettings.
"""

from __future__ import annotations

import configparser
import math
import os
import re
import shutil
import struct
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any, Callable

import cairo
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gio", "2.0")
gi.require_version("Pango", "1.0")

from gi.repository import Gdk, Gio, GLib, Gtk, Pango  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from common.aero7_window import make_color_icon  # noqa: E402


# ---------------------------------------------------------------------------
# Constants: Sound Events, Display Scaling, Cursor Preview Roles & MIME Groups
# ---------------------------------------------------------------------------

SOUND_EVENTS: list[tuple[str, str]] = [
    ("system-ready", "snd.ev.system_ready"),
    ("desktop-login", "snd.ev.desktop_login"),
    ("desktop-logout", "snd.ev.desktop_logout"),
    ("system-shutdown", "snd.ev.system_shutdown"),
    ("dialog-error", "snd.ev.dialog_error"),
    ("dialog-warning", "snd.ev.dialog_warning"),
    ("dialog-information", "snd.ev.dialog_information"),
    ("bell", "snd.ev.bell"),
    ("audio-volume-change", "snd.ev.volume_change"),
    ("device-added", "snd.ev.device_added"),
    ("device-removed", "snd.ev.device_removed"),
    ("trash-empty", "snd.ev.trash_empty"),
    ("message-new-instant", "snd.ev.message"),
    ("battery-low", "snd.ev.battery_low"),
    ("complete", "snd.ev.complete"),
]

TEXT_SCALE_PRESETS: list[tuple[float, str, str]] = [
    (1.00, "disp.scale_100", "disp.scale_100_desc"),
    (1.25, "disp.scale_125", "disp.scale_125_desc"),
    (1.50, "disp.scale_150", "disp.scale_150_desc"),
]

CURSOR_SIZES: tuple[int, ...] = (24, 32, 48)

CURSOR_PREVIEW_ROLES: list[tuple[str, str, tuple[str, ...], str]] = [
    ("default", "mouse.cur_normal", ("left_ptr", "default", "arrow"), "default"),
    ("pointer", "mouse.cur_link", ("hand2", "pointer", "hand1", "hand"), "pointer"),
    ("text", "mouse.cur_text", ("xterm", "text", "ibeam"), "text"),
    ("progress", "mouse.cur_bg", ("left_ptr_watch", "progress", "half-busy"), "progress"),
    ("wait", "mouse.cur_busy", ("watch", "wait"), "wait"),
    ("move", "mouse.cur_move", ("fleur", "move", "all-scroll"), "move"),
]

ACCEL_PROFILES: tuple[tuple[str, str], ...] = (
    ("default", "mouse.accel_default"),
    ("adaptive", "mouse.accel_adaptive"),
    ("flat", "mouse.accel_flat"),
)

DEFAULT_APP_CATEGORIES: list[dict[str, Any]] = [
    {
        "id": "browser",
        "title_key": "defp.cat.browser",
        "desc_key": "defp.cat.browser_desc",
        "icon": "web-browser",
        "fallback": "web-browser",
        "probe_mime": "x-scheme-handler/http",
        "apply_mimes": ("x-scheme-handler/http", "x-scheme-handler/https", "text/html"),
        "preferred": (
            "org.mozilla.firefox.desktop",
            "firefox.desktop",
            "google-chrome.desktop",
            "chromium-browser.desktop",
            "org.gnome.Epiphany.desktop",
        ),
    },
    {
        "id": "file_manager",
        "title_key": "defp.cat.files",
        "desc_key": "defp.cat.files_desc",
        "icon": "system-file-manager",
        "fallback": "folder",
        "probe_mime": "inode/directory",
        "apply_mimes": ("inode/directory", "x-scheme-handler/trash"),
        "preferred": (
            "org.aero7.Explorer.desktop",
            "org.gnome.Nautilus.desktop",
        ),
    },
    {
        "id": "text_editor",
        "title_key": "defp.cat.editor",
        "desc_key": "defp.cat.editor_desc",
        "icon": "org.gnome.TextEditor",
        "fallback": "text-x-generic",
        "probe_mime": "text/plain",
        "apply_mimes": ("text/plain",),
        "preferred": (
            "org.aero7.Notepad.desktop",
            "org.gnome.TextEditor.desktop",
            "org.gnome.gedit.desktop",
        ),
    },
    {
        "id": "photo_viewer",
        "title_key": "defp.cat.photos",
        "desc_key": "defp.cat.photos_desc",
        "icon": "aero7-photoviewer",
        "fallback": "image-x-generic",
        "probe_mime": "image/png",
        "apply_mimes": (
            "image/png",
            "image/jpeg",
            "image/webp",
            "image/gif",
            "image/bmp",
            "image/svg+xml",
        ),
        "preferred": (
            "org.aero7.PhotoViewer.desktop",
            "org.gnome.Loupe.desktop",
            "org.gnome.eog.desktop",
        ),
    },
    {
        "id": "video_player",
        "title_key": "defp.cat.video",
        "desc_key": "defp.cat.video_desc",
        "icon": "video-x-generic",
        "fallback": "video-x-generic",
        "probe_mime": "video/mp4",
        "apply_mimes": (
            "video/mp4",
            "video/x-matroska",
            "video/webm",
            "video/x-msvideo",
            "video/quicktime",
            "video/x-flv",
            "video/mpeg",
            "video/mp2t",
            "video/ogg",
            "video/x-ms-wmv",
        ),
        "preferred": (
            "org.potplayer.Linux.desktop",
            "org.gnome.Totem.desktop",
            "org.gnome.Showtime.desktop",
            "vlc.desktop",
            "mpv.desktop",
        ),
    },
    {
        "id": "audio_player",
        "title_key": "defp.cat.audio",
        "desc_key": "defp.cat.audio_desc",
        "icon": "audio-x-generic",
        "fallback": "audio-x-generic",
        "probe_mime": "audio/mpeg",
        "apply_mimes": (
            "audio/mpeg",
            "audio/flac",
            "audio/x-flac",
            "audio/wav",
            "audio/x-wav",
            "audio/ogg",
            "audio/opus",
            "audio/aac",
            "audio/mp4",
        ),
        "preferred": (
            "org.potplayer.Linux.desktop",
            "org.gnome.Decibels.desktop",
            "org.gnome.Rhythmbox3.desktop",
            "vlc.desktop",
            "mpv.desktop",
        ),
    },
]

AERO7_COMPANIONS: tuple[tuple[str, str, str], ...] = (
    ("org.aero7.Explorer.desktop", "defp.comp.explorer", "file_manager"),
    ("org.aero7.PhotoViewer.desktop", "defp.comp.photoviewer", "photo_viewer"),
    ("org.aero7.Notepad.desktop", "defp.comp.notepad", "text_editor"),
    ("org.potplayer.Linux.desktop", "defp.comp.potplayer", "video_player"),
)


# ---------------------------------------------------------------------------
# 5-Language Localization Dictionary (Validated by preflight.py --strict-i18n)
# ---------------------------------------------------------------------------

HW_STRINGS: dict[str, dict[str, str]] = {
    "en": {
        # --- Sound Page ---
        "snd.title": "Sound",
        "snd.subtitle": "Adjust output and input volume, switch default audio devices, and customize Aero7 system event sounds.",
        "snd.sec_output": "Playback (Output Device)",
        "snd.sec_input": "Recording (Input Device)",
        "snd.sec_scheme": "Sound Scheme & Event Sounds",
        "snd.sec_events": "Program Events Preview",
        "snd.backend_fmt": "Audio engine: {backend}",
        "snd.backend_unavailable": "Neither wpctl (PipeWire) nor pactl (PulseAudio) responded. Volume and device controls are currently read-only.",
        "snd.device_label": "Default device:",
        "snd.volume_label": "Volume:",
        "snd.mute_label": "Mute:",
        "snd.muted": "Muted",
        "snd.unmuted": "Active",
        "snd.no_devices": "No audio devices detected",
        "snd.test_tone": "Test",
        "snd.event_sounds": "Enable Windows / GNOME system event sounds",
        "snd.input_feedback": "Enable UI click and input feedback sounds",
        "snd.scheme_label": "Sound scheme:",
        "snd.use_aero7": "Use Aero7-Sounds",
        "snd.aero7_installed": "Aero7-Sounds installed ({n} event sounds)",
        "snd.aero7_missing": "Aero7-Sounds not installed (using system sound theme)",
        "snd.gsettings_missing": "GNOME sound schema (org.gnome.desktop.sound) is unavailable.",
        "snd.events_hint": "Click Test to preview any system event sound from the active sound scheme.",
        "snd.file_ready": "Ready",
        "snd.file_fallback": "System fallback",
        "snd.btn_test": "Test",
        "snd.btn_gnome": "Open GNOME Sound Settings...",
        "snd.notice_device_set": "Default audio device switched to \"{name}\".",
        "snd.notice_scheme_set": "Sound scheme switched to \"{name}\".",
        "snd.notice_player_missing": "Neither canberra-gtk-play nor paplay is installed to preview sounds.",
        "snd.notice_event_missing": "No audio file found for event \"{ev}\" in the selected sound scheme.",
        "snd.ev.system_ready": "Windows Startup Chime (System Ready)",
        "snd.ev.desktop_login": "Windows Logon",
        "snd.ev.desktop_logout": "Windows Logoff",
        "snd.ev.system_shutdown": "Windows Shutdown",
        "snd.ev.dialog_error": "Critical Stop (Error)",
        "snd.ev.dialog_warning": "Exclamation (Warning)",
        "snd.ev.dialog_information": "Asterisk (Information)",
        "snd.ev.bell": "Default Beep",
        "snd.ev.volume_change": "Volume Adjust Feedback",
        "snd.ev.device_added": "Device Connect",
        "snd.ev.device_removed": "Device Disconnect",
        "snd.ev.trash_empty": "Empty Recycle Bin",
        "snd.ev.message": "Notification / Instant Message",
        "snd.ev.battery_low": "Low Battery Alarm",
        "snd.ev.complete": "Task Complete",
        # --- Display Page ---
        "disp.title": "Display",
        "disp.subtitle": "View connected monitors, resolution and scaling details, adjust text size, and configure Night Light.",
        "disp.sec_monitors": "Connected Displays & Resolution",
        "disp.sec_scaling": "Make it easier to read what's on your screen (Text Scaling)",
        "disp.sec_nightlight": "Night Light (Blue Light Filter)",
        "disp.sec_actions": "System Display Configuration",
        "disp.primary_badge": "Primary",
        "disp.session_fmt": "Session: {session}  •  Displays: {count}",
        "disp.fractional_on": "Fractional scaling: Enabled",
        "disp.fractional_off": "Fractional scaling: Standard integer",
        "disp.no_monitors": "No monitor information was reported by GDK.",
        "disp.resolution": "Resolution:",
        "disp.logical_fmt": "{phys_w} × {phys_h}  (Logical {log_w} × {log_h})",
        "disp.scale": "Display scale:",
        "disp.refresh": "Refresh rate:",
        "disp.position": "Position:",
        "disp.physical": "Physical size:",
        "disp.unknown": "Unknown",
        "disp.scale_100": "Smaller - 100% (default)",
        "disp.scale_100_desc": "Standard crisp desktop text size for 1080p and native DPI monitors.",
        "disp.scale_125": "Medium - 125%",
        "disp.scale_125_desc": "Recommended comfortable readability on 2K (2560×1440) displays.",
        "disp.scale_150": "Larger - 150%",
        "disp.scale_150_desc": "Larger interface text for high-DPI screens or distant viewing.",
        "disp.scale_custom_label": "Fine-tune text scaling factor:",
        "disp.scale_reset": "Reset 100%",
        "disp.scale_preview_title": "Text size preview:",
        "disp.scale_preview_sample": "Aero7 Glass Ultimate — The quick brown fox jumps over 1234567890.",
        "disp.nl_enable": "Enable Night Light (warmer display colors at night)",
        "disp.nl_temp": "Color temperature:",
        "disp.nl_temp_fmt": "{k} K",
        "disp.nl_warm": "Warmer",
        "disp.nl_neutral": "Neutral",
        "disp.nl_auto": "Schedule automatically (Sunset to Sunrise)",
        "disp.nl_unavailable": "Night Light schema (org.gnome.settings-daemon.plugins.color) was not found.",
        "disp.btn_gnome": "Open GNOME Display Settings (Resolution & Layout)...",
        "disp.btn_personalization": "Window Color & Aero7 Glass...",
        # --- Mouse & Pointers Page ---
        "mouse.title": "Mouse & Pointers",
        "mouse.subtitle": "Configure pointer speed, scrolling direction, primary button layout, and Aero7 cursor theme and size.",
        "mouse.sec_motion": "Pointer Speed & Scrolling",
        "mouse.sec_buttons": "Button Configuration",
        "mouse.sec_cursors": "Cursor Theme & Size",
        "mouse.sec_preview": "Pointer Scheme Live Preview",
        "mouse.speed_label": "Pointer speed:",
        "mouse.slow": "Slow",
        "mouse.fast": "Fast",
        "mouse.speed_reset": "Default",
        "mouse.accel_label": "Acceleration profile:",
        "mouse.accel_default": "System Default",
        "mouse.accel_adaptive": "Adaptive (Enhanced Pointer Precision)",
        "mouse.accel_flat": "Flat (Raw 1:1 linear input)",
        "mouse.natural_scroll": "Natural scrolling (content tracks wheel direction)",
        "mouse.left_handed": "Switch primary and secondary buttons (Left-handed mode)",
        "mouse.left_handed_hint": "Select this option to make the right button the primary click button.",
        "mouse.primary_left": "Primary: Left Button",
        "mouse.primary_right": "Primary: Right Button",
        "mouse.theme_label": "Cursor scheme:",
        "mouse.size_label": "Cursor size:",
        "mouse.size_24": "24 px (Standard)",
        "mouse.size_32": "32 px (Aero7 Default)",
        "mouse.size_48": "48 px (Large)",
        "mouse.size_current_fmt": "Active: {px} px",
        "mouse.use_aero7": "Use Aero7-Cursors",
        "mouse.preview_hint": "Showing rendered pointers from the selected scheme at {px} px. Hover any tile to test live.",
        "mouse.cur_normal": "Normal Select",
        "mouse.cur_link": "Link Select",
        "mouse.cur_text": "Text Select",
        "mouse.cur_bg": "Working",
        "mouse.cur_busy": "Busy",
        "mouse.cur_move": "Move",
        "mouse.schema_missing": "GNOME mouse schema (org.gnome.desktop.peripherals.mouse) was not found.",
        "mouse.notice_theme_set": "Cursor scheme switched to \"{name}\" ({px} px).",
        "mouse.btn_gnome": "Open GNOME Mouse & Touchpad Settings...",
        # --- Default Programs Page ---
        "defp.title": "Default Programs",
        "defp.subtitle": "Choose the default applications used to open web links, folders, text files, photos, videos, and music via gio mime.",
        "defp.sec_apps": "Set Default Applications by Category",
        "defp.sec_companions": "Aero7 Suite & Companion Media Player Status",
        "defp.cat.browser": "Web Browser",
        "defp.cat.browser_desc": "HTTP / HTTPS links and HTML web pages",
        "defp.cat.files": "File Manager",
        "defp.cat.files_desc": "Folders (inode/directory) and Recycle Bin",
        "defp.cat.editor": "Text Editor",
        "defp.cat.editor_desc": "Plain text documents (text/plain)",
        "defp.cat.photos": "Photo Viewer",
        "defp.cat.photos_desc": "PNG, JPEG, WebP, GIF, BMP, and SVG images",
        "defp.cat.video": "Video Player",
        "defp.cat.video_desc": "MP4, MKV, WebM, AVI, MOV, and WMV videos",
        "defp.cat.audio": "Music & Audio Player",
        "defp.cat.audio_desc": "MP3, FLAC, WAV, OGG, Opus, and AAC audio",
        "defp.none_set": "Not configured",
        "defp.no_candidates": "No registered applications found",
        "defp.mime_count_fmt": "{n} file types",
        "defp.comp.explorer": "Aero7 Explorer",
        "defp.comp.photoviewer": "Aero7 Photo Viewer",
        "defp.comp.notepad": "Aero7 Notepad",
        "defp.comp.potplayer": "PotPlayer Linux",
        "defp.status_installed": "Installed",
        "defp.status_not_installed": "Not installed",
        "defp.btn_restore_aero7": "Restore Aero7 Suite Defaults",
        "defp.btn_set_potplayer": "Set PotPlayer as Default Media Player",
        "defp.btn_gnome": "Open GNOME Default Apps...",
        "defp.notice_applied": "Default {category} set to \"{app}\" ({n} MIME types updated).",
        "defp.notice_failed": "Failed to update default {category} via gio mime.",
        "defp.notice_aero7_restored": "Restored Aero7 Suite default associations ({n} categories updated).",
        "defp.notice_aero7_none": "No installed Aero7 desktop entries were found to apply.",
        "defp.notice_potplayer_set": "PotPlayer Linux is now the default Video and Audio player.",
        "defp.notice_potplayer_missing": "PotPlayer Linux (org.potplayer.Linux.desktop) is not installed.",
    },
    "zh-CN": {
        # --- Sound Page ---
        "snd.title": "声音",
        "snd.subtitle": "调节系统输出与输入音量、切换默认音频设备，并管理 Aero7 系统事件音效方案与试听。",
        "snd.sec_output": "播放（输出设备）",
        "snd.sec_input": "录制（输入设备）",
        "snd.sec_scheme": "声音方案与事件音效",
        "snd.sec_events": "程序事件音效试听",
        "snd.backend_fmt": "音频引擎：{backend}",
        "snd.backend_unavailable": "未检测到可用的 wpctl（PipeWire）或 pactl（PulseAudio）服务，音量与设备控制当前为只读状态。",
        "snd.device_label": "默认设备：",
        "snd.volume_label": "音量：",
        "snd.mute_label": "静音：",
        "snd.muted": "已静音",
        "snd.unmuted": "正常",
        "snd.no_devices": "未检测到音频设备",
        "snd.test_tone": "试音",
        "snd.event_sounds": "启用系统事件音效（登录、提示、错误等）",
        "snd.input_feedback": "启用界面点击与输入反馈音效",
        "snd.scheme_label": "声音方案：",
        "snd.use_aero7": "启用 Aero7-Sounds",
        "snd.aero7_installed": "Aero7-Sounds 已安装（含 {n} 个事件音效）",
        "snd.aero7_missing": "未检测到 Aero7-Sounds（当前使用系统默认音效主题）",
        "snd.gsettings_missing": "未找到 GNOME 声音配置架构（org.gnome.desktop.sound）。",
        "snd.events_hint": "点击“试听”即可播放当前声音方案中对应的系统事件音效。",
        "snd.file_ready": "已就绪",
        "snd.file_fallback": "系统回退",
        "snd.btn_test": "试听",
        "snd.btn_gnome": "打开 GNOME 声音设置...",
        "snd.notice_device_set": "默认音频设备已切换为“{name}”。",
        "snd.notice_scheme_set": "声音方案已切换为“{name}”。",
        "snd.notice_player_missing": "当前系统未安装 canberra-gtk-play 或 paplay，无法试听音效。",
        "snd.notice_event_missing": "在所选声音方案中未找到事件“{ev}”对应的音效文件。",
        "snd.ev.system_ready": "Windows 开机启动和弦（System Ready）",
        "snd.ev.desktop_login": "Windows 登录音效",
        "snd.ev.desktop_logout": "Windows 注销音效",
        "snd.ev.system_shutdown": "Windows 关机音效",
        "snd.ev.dialog_error": "关键性停止（错误提示）",
        "snd.ev.dialog_warning": "感叹号（警告提示）",
        "snd.ev.dialog_information": "星号（系统信息）",
        "snd.ev.bell": "默认响声",
        "snd.ev.volume_change": "音量调节提示音",
        "snd.ev.device_added": "设备连接",
        "snd.ev.device_removed": "设备断开连接",
        "snd.ev.trash_empty": "清空回收站",
        "snd.ev.message": "系统通知 / 即时消息",
        "snd.ev.battery_low": "电池电量不足警报",
        "snd.ev.complete": "任务完成提示",
        # --- Display Page ---
        "disp.title": "显示",
        "disp.subtitle": "查看当前显示器分辨率与缩放信息，调整 GNOME 文本缩放比例、夜间模式并快速打开系统显示配置。",
        "disp.sec_monitors": "已连接的显示器与分辨率",
        "disp.sec_scaling": "更改文本、应用和其他项目的大小（文本缩放）",
        "disp.sec_nightlight": "夜间模式（护眼色温）",
        "disp.sec_actions": "系统显示配置",
        "disp.primary_badge": "主显示器",
        "disp.session_fmt": "显示会话：{session}  •  显示器数量：{count}",
        "disp.fractional_on": "分数缩放：已启用",
        "disp.fractional_off": "分数缩放：标准整数倍",
        "disp.no_monitors": "GDK 未返回显示器信息。",
        "disp.resolution": "分辨率：",
        "disp.logical_fmt": "{phys_w} × {phys_h}  （逻辑 {log_w} × {log_h}）",
        "disp.scale": "显示缩放：",
        "disp.refresh": "刷新率：",
        "disp.position": "屏幕坐标：",
        "disp.physical": "物理尺寸：",
        "disp.unknown": "未知",
        "disp.scale_100": "较小 - 100%（默认）",
        "disp.scale_100_desc": "适合 1080p 及原生标准 DPI 显示器的清晰文字比例。",
        "disp.scale_125": "中等 - 125%",
        "disp.scale_125_desc": "推荐用于 2K（2560×1440）高分辨率显示器的舒适阅读比例。",
        "disp.scale_150": "较大 - 150%",
        "disp.scale_150_desc": "适合高分屏或较远观看距离的更大界面字体。",
        "disp.scale_custom_label": "微调文本缩放比例：",
        "disp.scale_reset": "恢复 100%",
        "disp.scale_preview_title": "文字缩放实时预览：",
        "disp.scale_preview_sample": "Aero7 Glass Ultimate — 清晰锐利的桌面文字预览 1234567890。",
        "disp.nl_enable": "启用夜间模式（在夜间使用更柔和的暖色调）",
        "disp.nl_temp": "色温调节：",
        "disp.nl_temp_fmt": "{k} K",
        "disp.nl_warm": "更暖",
        "disp.nl_neutral": "标准",
        "disp.nl_auto": "按日落至日出自动调度",
        "disp.nl_unavailable": "未找到夜间模式配置架构（org.gnome.settings-daemon.plugins.color）。",
        "disp.btn_gnome": "打开 GNOME 系统显示设置（分辨率与多屏排列）...",
        "disp.btn_personalization": "窗口颜色与 Aero7 玻璃外观...",
        # --- Mouse & Pointers Page ---
        "mouse.title": "鼠标与指针",
        "mouse.subtitle": "实时调整 GNOME 鼠标指针速度、自然滚动、左手习惯，以及 Aero7 光标主题与尺寸预览。",
        "mouse.sec_motion": "指针移动速度与滚轮",
        "mouse.sec_buttons": "鼠标按键配置",
        "mouse.sec_cursors": "光标主题与尺寸",
        "mouse.sec_preview": "指针方案实时预览",
        "mouse.speed_label": "指针移动速度：",
        "mouse.slow": "慢",
        "mouse.fast": "快",
        "mouse.speed_reset": "默认",
        "mouse.accel_label": "指针加速模式：",
        "mouse.accel_default": "系统默认",
        "mouse.accel_adaptive": "自适应（提高指针精确度）",
        "mouse.accel_flat": "平坦（无加速 1:1 原始输入）",
        "mouse.natural_scroll": "启用自然滚动（内容随滚轮方向移动）",
        "mouse.left_handed": "切换主要和次要按钮（左手模式）",
        "mouse.left_handed_hint": "启用后将鼠标右键设为主要单击按钮，适合左手使用习惯。",
        "mouse.primary_left": "主键：鼠标左键",
        "mouse.primary_right": "主键：鼠标右键",
        "mouse.theme_label": "光标方案：",
        "mouse.size_label": "光标尺寸：",
        "mouse.size_24": "24 px（标准）",
        "mouse.size_32": "32 px（Aero7 默认）",
        "mouse.size_48": "48 px（大号）",
        "mouse.size_current_fmt": "当前：{px} px",
        "mouse.use_aero7": "使用 Aero7-Cursors",
        "mouse.preview_hint": "当前正按 {px} px 渲染所选光标方案的真实指针图形；将鼠标悬停在任意卡片上可即时体验。",
        "mouse.cur_normal": "正常选择",
        "mouse.cur_link": "链接选择",
        "mouse.cur_text": "文本选择",
        "mouse.cur_bg": "后台运行",
        "mouse.cur_busy": "忙",
        "mouse.cur_move": "移动",
        "mouse.schema_missing": "未找到 GNOME 鼠标配置架构（org.gnome.desktop.peripherals.mouse）。",
        "mouse.notice_theme_set": "光标方案已切换为“{name}”（{px} px）。",
        "mouse.btn_gnome": "打开 GNOME 鼠标和触摸板设置...",
        # --- Default Programs Page ---
        "defp.title": "默认程序",
        "defp.subtitle": "基于 gio mime 查看与切换浏览器、文件管理器、文本编辑器、图片查看器、视频与音频播放器，全面兼容 Aero7 全家桶与 PotPlayer。",
        "defp.sec_apps": "按类别设置默认应用程序",
        "defp.sec_companions": "Aero7 全家桶与伴生播放器状态",
        "defp.cat.browser": "Web 浏览器",
        "defp.cat.browser_desc": "HTTP / HTTPS 网页链接与 HTML 文档",
        "defp.cat.files": "文件管理器",
        "defp.cat.files_desc": "文件夹（inode/directory）与回收站",
        "defp.cat.editor": "文本编辑器",
        "defp.cat.editor_desc": "纯文本文档（text/plain）",
        "defp.cat.photos": "图片查看器",
        "defp.cat.photos_desc": "PNG、JPEG、WebP、GIF、BMP、SVG 图像",
        "defp.cat.video": "视频播放器",
        "defp.cat.video_desc": "MP4、MKV、WebM、AVI、MOV、WMV 视频",
        "defp.cat.audio": "音乐与音频播放器",
        "defp.cat.audio_desc": "MP3、FLAC、WAV、OGG、Opus、AAC 音频",
        "defp.none_set": "未配置",
        "defp.no_candidates": "未找到已注册应用程序",
        "defp.mime_count_fmt": "关联 {n} 种类型",
        "defp.comp.explorer": "Aero7 文件资源管理器",
        "defp.comp.photoviewer": "Aero7 照片查看器",
        "defp.comp.notepad": "Aero7 记事本",
        "defp.comp.potplayer": "PotPlayer 播放器",
        "defp.status_installed": "已安装",
        "defp.status_not_installed": "未安装",
        "defp.btn_restore_aero7": "一键恢复 Aero7 全家桶默认关联",
        "defp.btn_set_potplayer": "将 PotPlayer 设为默认音视频播放器",
        "defp.btn_gnome": "打开 GNOME 默认应用设置...",
        "defp.notice_applied": "已将默认{category}设为“{app}”（已更新 {n} 项 MIME 关联）。",
        "defp.notice_failed": "通过 gio mime 更新默认{category}失败。",
        "defp.notice_aero7_restored": "已恢复 Aero7 全家桶默认关联（更新了 {n} 个类别）。",
        "defp.notice_aero7_none": "未检测到已安装的 Aero7 桌面应用项。",
        "defp.notice_potplayer_set": "已将 PotPlayer 设为默认视频与音频播放器。",
        "defp.notice_potplayer_missing": "当前未安装 PotPlayer（未找到 org.potplayer.Linux.desktop）。",
    },
    "zh-TW": {
        # --- Sound Page ---
        "snd.title": "音效",
        "snd.subtitle": "調整系統輸出與輸入音量、切換預設音訊裝置，並自訂 Aero7 系統事件音效配置與試聽。",
        "snd.sec_output": "播放（輸出裝置）",
        "snd.sec_input": "錄製（輸入裝置）",
        "snd.sec_scheme": "音效配置與事件音效",
        "snd.sec_events": "程式事件音效試聽",
        "snd.backend_fmt": "音訊引擎：{backend}",
        "snd.backend_unavailable": "找不到可用的 wpctl（PipeWire）或 pactl（PulseAudio）服務，音量與裝置控制目前為唯讀狀態。",
        "snd.device_label": "預設裝置：",
        "snd.volume_label": "音量：",
        "snd.mute_label": "靜音：",
        "snd.muted": "已靜音",
        "snd.unmuted": "正常",
        "snd.no_devices": "未偵測到音訊裝置",
        "snd.test_tone": "測試",
        "snd.event_sounds": "啟用系統事件音效（登入、提示、錯誤等）",
        "snd.input_feedback": "啟用介面點按與輸入回饋音效",
        "snd.scheme_label": "音效配置：",
        "snd.use_aero7": "套用 Aero7-Sounds",
        "snd.aero7_installed": "已安裝 Aero7-Sounds（含 {n} 個事件音效）",
        "snd.aero7_missing": "未安裝 Aero7-Sounds（目前使用系統音效主題）",
        "snd.gsettings_missing": "找不到 GNOME 音效結構描述（org.gnome.desktop.sound）。",
        "snd.events_hint": "按一下「試聽」即可播放目前音效配置中對應的事件音效。",
        "snd.file_ready": "已就緒",
        "snd.file_fallback": "系統回退",
        "snd.btn_test": "試聽",
        "snd.btn_gnome": "開啟 GNOME 音效設定...",
        "snd.notice_device_set": "預設音訊裝置已切換為「{name}」。",
        "snd.notice_scheme_set": "音效配置已切換為「{name}」。",
        "snd.notice_player_missing": "系統未安裝 canberra-gtk-play 或 paplay，無法試聽音效。",
        "snd.notice_event_missing": "在所選音效配置中找不到事件「{ev}」的音效檔案。",
        "snd.ev.system_ready": "Windows 開機啟動音效（System Ready）",
        "snd.ev.desktop_login": "Windows 登入音效",
        "snd.ev.desktop_logout": "Windows 登出音效",
        "snd.ev.system_shutdown": "Windows 關機音效",
        "snd.ev.dialog_error": "重大停止（錯誤）",
        "snd.ev.dialog_warning": "驚嘆號（警告）",
        "snd.ev.dialog_information": "星號（資訊）",
        "snd.ev.bell": "預設嗶聲",
        "snd.ev.volume_change": "音量調整提示音",
        "snd.ev.device_added": "裝置連線",
        "snd.ev.device_removed": "裝置中斷連線",
        "snd.ev.trash_empty": "清理資源回收筒",
        "snd.ev.message": "系統通知 / 即時訊息",
        "snd.ev.battery_low": "低電量警示",
        "snd.ev.complete": "作業完成提示",
        # --- Display Page ---
        "disp.title": "顯示",
        "disp.subtitle": "檢視已連接顯示器的解析度與縮放資訊，調整 GNOME 文字縮放、夜燈模式並快速開啟系統顯示設定。",
        "disp.sec_monitors": "已連接的顯示器與解析度",
        "disp.sec_scaling": "讓螢幕上的內容更容易閱讀（文字縮放）",
        "disp.sec_nightlight": "夜燈模式（護眼色溫）",
        "disp.sec_actions": "系統顯示設定",
        "disp.primary_badge": "主要顯示器",
        "disp.session_fmt": "顯示工作階段：{session}  •  顯示器數量：{count}",
        "disp.fractional_on": "分數縮放：已啟用",
        "disp.fractional_off": "分數縮放：標準整數倍",
        "disp.no_monitors": "GDK 未回報顯示器資訊。",
        "disp.resolution": "解析度：",
        "disp.logical_fmt": "{phys_w} × {phys_h}  （邏輯 {log_w} × {log_h}）",
        "disp.scale": "顯示縮放：",
        "disp.refresh": "重新整理頻率：",
        "disp.position": "螢幕座標：",
        "disp.physical": "實體尺寸：",
        "disp.unknown": "未知",
        "disp.scale_100": "較小 - 100%（預設）",
        "disp.scale_100_desc": "適合 1080p 與原生標準 DPI 顯示器的清晰文字比例。",
        "disp.scale_125": "中等 - 125%",
        "disp.scale_125_desc": "建議用於 2K（2560×1440）顯示器的舒適閱讀比例。",
        "disp.scale_150": "較大 - 150%",
        "disp.scale_150_desc": "適合高解析度螢幕或較遠觀看距離的較大介面字體。",
        "disp.scale_custom_label": "微調文字縮放倍率：",
        "disp.scale_reset": "重設 100%",
        "disp.scale_preview_title": "文字縮放即時預覽：",
        "disp.scale_preview_sample": "Aero7 Glass Ultimate — 清晰銳利的桌面文字預覽 1234567890。",
        "disp.nl_enable": "啟用夜燈模式（夜間使用較柔和的暖色調）",
        "disp.nl_temp": "色溫調整：",
        "disp.nl_temp_fmt": "{k} K",
        "disp.nl_warm": "較暖",
        "disp.nl_neutral": "標準",
        "disp.nl_auto": "依日落至日出自動排程",
        "disp.nl_unavailable": "找不到夜燈模式結構描述（org.gnome.settings-daemon.plugins.color）。",
        "disp.btn_gnome": "開啟 GNOME 系統顯示設定（解析度與排列）...",
        "disp.btn_personalization": "視窗色彩與 Aero7 玻璃外觀...",
        # --- Mouse & Pointers Page ---
        "mouse.title": "滑鼠與指標",
        "mouse.subtitle": "即時調整 GNOME 滑鼠指標速度、自然捲動、左手模式，以及 Aero7 游標主題與尺寸預覽。",
        "mouse.sec_motion": "指標移動速度與捲動",
        "mouse.sec_buttons": "滑鼠按鈕設定",
        "mouse.sec_cursors": "指標主題與尺寸",
        "mouse.sec_preview": "指標配置即時預覽",
        "mouse.speed_label": "指標移動速度：",
        "mouse.slow": "慢",
        "mouse.fast": "快",
        "mouse.speed_reset": "預設",
        "mouse.accel_label": "指標加速模式：",
        "mouse.accel_default": "系統預設",
        "mouse.accel_adaptive": "自動調整（增強指標精準度）",
        "mouse.accel_flat": "線性平坦（無加速 1:1 輸入）",
        "mouse.natural_scroll": "啟用自然捲動（內容跟隨滾輪方向移動）",
        "mouse.left_handed": "切換主要和次要按鈕（左手模式）",
        "mouse.left_handed_hint": "選取此選項會將滑鼠右鍵設為主要點按按鈕。",
        "mouse.primary_left": "主鍵：滑鼠左鍵",
        "mouse.primary_right": "主鍵：滑鼠右鍵",
        "mouse.theme_label": "指標配置：",
        "mouse.size_label": "指標尺寸：",
        "mouse.size_24": "24 px（標準）",
        "mouse.size_32": "32 px（Aero7 預設）",
        "mouse.size_48": "48 px（大型）",
        "mouse.size_current_fmt": "目前：{px} px",
        "mouse.use_aero7": "套用 Aero7-Cursors",
        "mouse.preview_hint": "目前以 {px} px 顯示所選指標配置的真實游標；將游標移至卡片上即可即時體驗。",
        "mouse.cur_normal": "正常選擇",
        "mouse.cur_link": "連結選擇",
        "mouse.cur_text": "文字選擇",
        "mouse.cur_bg": "背景作業",
        "mouse.cur_busy": "忙碌",
        "mouse.cur_move": "移動",
        "mouse.schema_missing": "找不到 GNOME 滑鼠結構描述（org.gnome.desktop.peripherals.mouse）。",
        "mouse.notice_theme_set": "指標配置已切換為「{name}」（{px} px）。",
        "mouse.btn_gnome": "開啟 GNOME 滑鼠與觸控板設定...",
        # --- Default Programs Page ---
        "defp.title": "預設程式",
        "defp.subtitle": "透過 gio mime 檢視與切換瀏覽器、檔案管理員、文字編輯器、相片檢視器、影片與音訊播放器，完整支援 Aero7 套件與 PotPlayer。",
        "defp.sec_apps": "依類別設定預設應用程式",
        "defp.sec_companions": "Aero7 套件與伴生播放器狀態",
        "defp.cat.browser": "網頁瀏覽器",
        "defp.cat.browser_desc": "HTTP / HTTPS 連結與 HTML 網頁",
        "defp.cat.files": "檔案管理員",
        "defp.cat.files_desc": "資料夾（inode/directory）與資源回收筒",
        "defp.cat.editor": "文字編輯器",
        "defp.cat.editor_desc": "純文字文件（text/plain）",
        "defp.cat.photos": "相片檢視器",
        "defp.cat.photos_desc": "PNG、JPEG、WebP、GIF、BMP 與 SVG 圖片",
        "defp.cat.video": "影片播放器",
        "defp.cat.video_desc": "MP4、MKV、WebM、AVI、MOV 與 WMV 影片",
        "defp.cat.audio": "音樂與音訊播放器",
        "defp.cat.audio_desc": "MP3、FLAC、WAV、OGG、Opus 與 AAC 音訊",
        "defp.none_set": "尚未設定",
        "defp.no_candidates": "找不到已註冊的應用程式",
        "defp.mime_count_fmt": "關聯 {n} 種格式",
        "defp.comp.explorer": "Aero7 檔案總管",
        "defp.comp.photoviewer": "Aero7 相片檢視器",
        "defp.comp.notepad": "Aero7 記事本",
        "defp.comp.potplayer": "PotPlayer 播放器",
        "defp.status_installed": "已安裝",
        "defp.status_not_installed": "未安裝",
        "defp.btn_restore_aero7": "還原 Aero7 套件預設關聯",
        "defp.btn_set_potplayer": "將 PotPlayer 設為預設影音播放器",
        "defp.btn_gnome": "開啟 GNOME 預設應用程式設定...",
        "defp.notice_applied": "已將預設{category}設為「{app}」（更新了 {n} 個 MIME 類型）。",
        "defp.notice_failed": "無法透過 gio mime 更新預設{category}。",
        "defp.notice_aero7_restored": "已還原 Aero7 套件預設關聯（更新了 {n} 個類別）。",
        "defp.notice_aero7_none": "找不到已安裝的 Aero7 應用程式項目。",
        "defp.notice_potplayer_set": "已將 PotPlayer 設為預設影片與音訊播放器。",
        "defp.notice_potplayer_missing": "尚未安裝 PotPlayer（找不到 org.potplayer.Linux.desktop）。",
    },
    "ja": {
        # --- Sound Page ---
        "snd.title": "サウンド",
        "snd.subtitle": "出力・入力音量の調整、既定オーディオ デバイスの切り替え、および Aero7 イベント サウンドの試聴を行います。",
        "snd.sec_output": "再生（出力デバイス）",
        "snd.sec_input": "録音（入力デバイス）",
        "snd.sec_scheme": "サウンド設定とイベント サウンド",
        "snd.sec_events": "プログラム イベントの試聴",
        "snd.backend_fmt": "オーディオ エンジン: {backend}",
        "snd.backend_unavailable": "wpctl（PipeWire）または pactl（PulseAudio）が応答しません。音量およびデバイス制御は読み取り専用です。",
        "snd.device_label": "既定のデバイス:",
        "snd.volume_label": "音量:",
        "snd.mute_label": "ミュート:",
        "snd.muted": "ミュート中",
        "snd.unmuted": "有効",
        "snd.no_devices": "オーディオ デバイスが検出されませんでした",
        "snd.test_tone": "テスト",
        "snd.event_sounds": "システム イベント サウンドを有効にする",
        "snd.input_feedback": "UI クリックおよび入力フィードバック音を有効にする",
        "snd.scheme_label": "サウンド設定:",
        "snd.use_aero7": "Aero7-Sounds を使用",
        "snd.aero7_installed": "Aero7-Sounds インストール済み（{n} 個のサウンド）",
        "snd.aero7_missing": "Aero7-Sounds 未インストール（システム標準を使用中）",
        "snd.gsettings_missing": "GNOME サウンド スキーマ（org.gnome.desktop.sound）が見つかりません。",
        "snd.events_hint": "「テスト」をクリックすると、選択中のサウンド設定からイベント音を再生します。",
        "snd.file_ready": "利用可能",
        "snd.file_fallback": "システム既定",
        "snd.btn_test": "テスト",
        "snd.btn_gnome": "GNOME サウンド設定を開く...",
        "snd.notice_device_set": "既定のオーディオ デバイスを「{name}」に切り替えました。",
        "snd.notice_scheme_set": "サウンド設定を「{name}」に切り替えました。",
        "snd.notice_player_missing": "サウンド試聴用の canberra-gtk-play または paplay がインストールされていません。",
        "snd.notice_event_missing": "選択中のサウンド設定にイベント「{ev}」の音声ファイルが見つかりません。",
        "snd.ev.system_ready": "Windows スタートアップ チャイム（System Ready）",
        "snd.ev.desktop_login": "Windows ログオン",
        "snd.ev.desktop_logout": "Windows ログオフ",
        "snd.ev.system_shutdown": "Windows シャットダウン",
        "snd.ev.dialog_error": "システム エラー",
        "snd.ev.dialog_warning": "メッセージ（警告）",
        "snd.ev.dialog_information": "メッセージ（情報）",
        "snd.ev.bell": "一般の警告音",
        "snd.ev.volume_change": "音量調整フィードバック",
        "snd.ev.device_added": "デバイスの接続",
        "snd.ev.device_removed": "デバイスの切断",
        "snd.ev.trash_empty": "ごみ箱を空にする",
        "snd.ev.message": "通知 / インスタント メッセージ",
        "snd.ev.battery_low": "バッテリ低下アラーム",
        "snd.ev.complete": "処理の完了",
        # --- Display Page ---
        "disp.title": "ディスプレイ",
        "disp.subtitle": "接続中のモニター解像度と拡大率を確認し、テキスト スケーリングや夜間モードを設定します。",
        "disp.sec_monitors": "接続されたディスプレイと解像度",
        "disp.sec_scaling": "画面上のテキストを読みやすくする（テキスト スケーリング）",
        "disp.sec_nightlight": "夜間モード（ブルーライト軽減）",
        "disp.sec_actions": "システム ディスプレイ構成",
        "disp.primary_badge": "プライマリ",
        "disp.session_fmt": "セッション: {session}  •  ディスプレイ数: {count}",
        "disp.fractional_on": "分数スケーリング: 有効",
        "disp.fractional_off": "分数スケーリング: 標準整数",
        "disp.no_monitors": "GDK からモニター情報を取得できませんでした。",
        "disp.resolution": "解像度:",
        "disp.logical_fmt": "{phys_w} × {phys_h}  （論理 {log_w} × {log_h}）",
        "disp.scale": "表示スケール:",
        "disp.refresh": "リフレッシュ レート:",
        "disp.position": "配置座標:",
        "disp.physical": "物理サイズ:",
        "disp.unknown": "不明",
        "disp.scale_100": "小 - 100%（既定）",
        "disp.scale_100_desc": "1080p や標準 DPI モニター向けの標準文字サイズです。",
        "disp.scale_125": "中 - 125%",
        "disp.scale_125_desc": "2K（2560×1440）ディスプレイで快適に読める推奨サイズです。",
        "disp.scale_150": "大 - 150%",
        "disp.scale_150_desc": "高精細モニターや離れた距離からの視認性に適した大きい文字サイズです。",
        "disp.scale_custom_label": "テキスト拡大率の微調整:",
        "disp.scale_reset": "100% に戻す",
        "disp.scale_preview_title": "テキスト サイズのプレビュー:",
        "disp.scale_preview_sample": "Aero7 Glass Ultimate — 鮮明なデスクトップ文字プレビュー 1234567890。",
        "disp.nl_enable": "夜間モードを有効にする（夜間に暖色系の表示にする）",
        "disp.nl_temp": "色温度:",
        "disp.nl_temp_fmt": "{k} K",
        "disp.nl_warm": "暖色",
        "disp.nl_neutral": "標準",
        "disp.nl_auto": "日の入りから日の出まで自動的に切り替える",
        "disp.nl_unavailable": "夜間モード スキーマ（org.gnome.settings-daemon.plugins.color）が見つかりません。",
        "disp.btn_gnome": "GNOME ディスプレイ設定を開く（解像度と配置）...",
        "disp.btn_personalization": "ウィンドウの色と Aero7 ガラス設定...",
        # --- Mouse & Pointers Page ---
        "mouse.title": "マウスとポインター",
        "mouse.subtitle": "ポインター速度、ナチュラル スクロール、左手モード、および Aero7 カーソル テーマとサイズを設定します。",
        "mouse.sec_motion": "ポインター速度とスクロール",
        "mouse.sec_buttons": "ボタンの構成",
        "mouse.sec_cursors": "カーソル テーマとサイズ",
        "mouse.sec_preview": "ポインター設定のライブ プレビュー",
        "mouse.speed_label": "ポインターの速度:",
        "mouse.slow": "遅く",
        "mouse.fast": "速く",
        "mouse.speed_reset": "既定",
        "mouse.accel_label": "加速プロファイル:",
        "mouse.accel_default": "システム既定",
        "mouse.accel_adaptive": "適応型（ポインターの精度を高める）",
        "mouse.accel_flat": "フラット（加速なし 1:1 入力）",
        "mouse.natural_scroll": "ナチュラル スクロール（コンテンツがホイール方向に移動）",
        "mouse.left_handed": "主と副のボタンを切り替える（左手モード）",
        "mouse.left_handed_hint": "このチェック ボックスをオンにすると、右ボタンが主な操作ボタンになります。",
        "mouse.primary_left": "主ボタン: 左ボタン",
        "mouse.primary_right": "主ボタン: 右ボタン",
        "mouse.theme_label": "カーソル設定:",
        "mouse.size_label": "カーソル サイズ:",
        "mouse.size_24": "24 px（標準）",
        "mouse.size_32": "32 px（Aero7 既定）",
        "mouse.size_48": "48 px（大）",
        "mouse.size_current_fmt": "現在: {px} px",
        "mouse.use_aero7": "Aero7-Cursors を使用",
        "mouse.preview_hint": "選択中のカーソル設定を {px} px でレンダリングしています。各タイルにカーソルを合わせると実際に確認できます。",
        "mouse.cur_normal": "通常の選択",
        "mouse.cur_link": "リンクの選択",
        "mouse.cur_text": "テキスト選択",
        "mouse.cur_bg": "バックグラウンド",
        "mouse.cur_busy": "待ち状態",
        "mouse.cur_move": "移動",
        "mouse.schema_missing": "GNOME マウス スキーマ（org.gnome.desktop.peripherals.mouse）が見つかりません。",
        "mouse.notice_theme_set": "カーソル設定を「{name}」（{px} px）に変更しました。",
        "mouse.btn_gnome": "GNOME マウスとタッチパッド設定を開く...",
        # --- Default Programs Page ---
        "defp.title": "既定のプログラム",
        "defp.subtitle": "gio mime を使用してブラウザー、ファイル マネージャー、テキスト エディター、フォト、動画・音楽プレーヤーの既定アプリを切り替えます。",
        "defp.sec_apps": "カテゴリ別の既定のアプリケーション",
        "defp.sec_companions": "Aero7 スイートおよび PotPlayer の導入状況",
        "defp.cat.browser": "Web ブラウザー",
        "defp.cat.browser_desc": "HTTP / HTTPS リンクおよび HTML ページ",
        "defp.cat.files": "ファイル マネージャー",
        "defp.cat.files_desc": "フォルダー（inode/directory）とごみ箱",
        "defp.cat.editor": "テキスト エディター",
        "defp.cat.editor_desc": "プレーン テキスト ファイル（text/plain）",
        "defp.cat.photos": "フォト ビューアー",
        "defp.cat.photos_desc": "PNG、JPEG、WebP、GIF、BMP、SVG 画像",
        "defp.cat.video": "ビデオ プレーヤー",
        "defp.cat.video_desc": "MP4、MKV、WebM、AVI、MOV、WMV 動画",
        "defp.cat.audio": "ミュージック / オーディオ プレーヤー",
        "defp.cat.audio_desc": "MP3、FLAC、WAV、OGG、Opus、AAC 音声",
        "defp.none_set": "未設定",
        "defp.no_candidates": "登録済みのアプリが見つかりません",
        "defp.mime_count_fmt": "{n} 種類を関連付け",
        "defp.comp.explorer": "Aero7 エクスプローラー",
        "defp.comp.photoviewer": "Aero7 フォト ビューアー",
        "defp.comp.notepad": "Aero7 メモ帳",
        "defp.comp.potplayer": "PotPlayer Linux",
        "defp.status_installed": "インストール済み",
        "defp.status_not_installed": "未インストール",
        "defp.btn_restore_aero7": "Aero7 スイートの既定関連付けを復元",
        "defp.btn_set_potplayer": "PotPlayer を既定のメディア プレーヤーに設定",
        "defp.btn_gnome": "GNOME 既定のアプリ設定を開く...",
        "defp.notice_applied": "既定の{category}を「{app}」に設定しました（{n} 個の MIME タイプを更新）。",
        "defp.notice_failed": "gio mime による既定の{category}の更新に失敗しました。",
        "defp.notice_aero7_restored": "Aero7 スイートの既定関連付けを復元しました（{n} カテゴリを更新）。",
        "defp.notice_aero7_none": "適用可能な Aero7 デスクトップ アプリが見つかりませんでした。",
        "defp.notice_potplayer_set": "PotPlayer Linux を既定の動画・音声プレーヤーに設定しました。",
        "defp.notice_potplayer_missing": "PotPlayer Linux（org.potplayer.Linux.desktop）はインストールされていません。",
    },
    "ko": {
        # --- Sound Page ---
        "snd.title": "소리",
        "snd.subtitle": "출력 및 입력 볼륨을 조절하고 기본 오디오 장치를 전환하며 Aero7 시스템 이벤트 소리를 미리 듣습니다.",
        "snd.sec_output": "재생 (출력 장치)",
        "snd.sec_input": "녹음 (입력 장치)",
        "snd.sec_scheme": "소리 구성표 및 이벤트 소리",
        "snd.sec_events": "프로그램 이벤트 미리 듣기",
        "snd.backend_fmt": "오디오 엔진: {backend}",
        "snd.backend_unavailable": "wpctl(PipeWire) 또는 pactl(PulseAudio) 서비스에 연결할 수 없어 볼륨 및 장치 제어가 읽기 전용으로 표시됩니다.",
        "snd.device_label": "기본 장치:",
        "snd.volume_label": "볼륨:",
        "snd.mute_label": "음소거:",
        "snd.muted": "음소거됨",
        "snd.unmuted": "활성",
        "snd.no_devices": "감지된 오디오 장치가 없습니다",
        "snd.test_tone": "테스트",
        "snd.event_sounds": "시스템 이벤트 소리 사용",
        "snd.input_feedback": "UI 클릭 및 입력 피드백 소리 사용",
        "snd.scheme_label": "소리 구성표:",
        "snd.use_aero7": "Aero7-Sounds 사용",
        "snd.aero7_installed": "Aero7-Sounds 설치됨 ({n}개 이벤트 소리)",
        "snd.aero7_missing": "Aero7-Sounds 미설치 (시스템 기본 테마 사용 중)",
        "snd.gsettings_missing": "GNOME 소리 스키마(org.gnome.desktop.sound)를 찾을 수 없습니다.",
        "snd.events_hint": "테스트를 클릭하면 현재 소리 구성표의 해당 이벤트 소리를 바로 재생합니다.",
        "snd.file_ready": "준비됨",
        "snd.file_fallback": "시스템 기본값",
        "snd.btn_test": "테스트",
        "snd.btn_gnome": "GNOME 소리 설정 열기...",
        "snd.notice_device_set": "기본 오디오 장치가 \"{name}\"(으)로 변경되었습니다.",
        "snd.notice_scheme_set": "소리 구성표가 \"{name}\"(으)로 변경되었습니다.",
        "snd.notice_player_missing": "소리를 미리 들을 canberra-gtk-play 또는 paplay가 설치되어 있지 않습니다.",
        "snd.notice_event_missing": "선택한 소리 구성표에서 이벤트 \"{ev}\"의 오디오 파일을 찾을 수 없습니다.",
        "snd.ev.system_ready": "Windows 시작 차임 (System Ready)",
        "snd.ev.desktop_login": "Windows 로그온",
        "snd.ev.desktop_logout": "Windows 로그오프",
        "snd.ev.system_shutdown": "Windows 종료",
        "snd.ev.dialog_error": "치명적 오류",
        "snd.ev.dialog_warning": "경고 알림",
        "snd.ev.dialog_information": "정보 알림",
        "snd.ev.bell": "기본 경고음",
        "snd.ev.volume_change": "볼륨 조절 알림음",
        "snd.ev.device_added": "장치 연결",
        "snd.ev.device_removed": "장치 연결 해제",
        "snd.ev.trash_empty": "휴지통 비우기",
        "snd.ev.message": "알림 / 인스턴트 메시지",
        "snd.ev.battery_low": "배터리 부족 경고",
        "snd.ev.complete": "작업 완료",
        # --- Display Page ---
        "disp.title": "디스플레이",
        "disp.subtitle": "연결된 모니터 해상도와 배율 정보를 확인하고 텍스트 배율, 야간 모드 및 시스템 디스플레이 설정을 관리합니다.",
        "disp.sec_monitors": "연결된 디스플레이 및 해상도",
        "disp.sec_scaling": "화면의 텍스트 및 항목 크기 조정 (텍스트 배율)",
        "disp.sec_nightlight": "야간 모드 (블루라이트 필터)",
        "disp.sec_actions": "시스템 디스플레이 구성",
        "disp.primary_badge": "주 모니터",
        "disp.session_fmt": "세션: {session}  •  디스플레이: {count}개",
        "disp.fractional_on": "소수점 배율: 사용함",
        "disp.fractional_off": "소수점 배율: 표준 정수",
        "disp.no_monitors": "GDK에서 모니터 정보를 보고하지 않았습니다.",
        "disp.resolution": "해상도:",
        "disp.logical_fmt": "{phys_w} × {phys_h}  (논리 {log_w} × {log_h})",
        "disp.scale": "디스플레이 배율:",
        "disp.refresh": "재생 빈도:",
        "disp.position": "위치 좌표:",
        "disp.physical": "물리적 크기:",
        "disp.unknown": "알 수 없음",
        "disp.scale_100": "작게 - 100% (기본값)",
        "disp.scale_100_desc": "1080p 및 표준 DPI 모니터에 적합한 선명한 기본 텍스트 크기입니다.",
        "disp.scale_125": "중간 - 125%",
        "disp.scale_125_desc": "2K(2560×1440) 디스플레이에서 편안한 가독성을 위한 권장 크기입니다.",
        "disp.scale_150": "크게 - 150%",
        "disp.scale_150_desc": "고해상도 화면이나 먼 거리에서 보기 편한 큰 인터페이스 글꼴입니다.",
        "disp.scale_custom_label": "텍스트 배율 미세 조정:",
        "disp.scale_reset": "100% 초기화",
        "disp.scale_preview_title": "텍스트 크기 미리 보기:",
        "disp.scale_preview_sample": "Aero7 Glass Ultimate — 선명한 데스크톱 글꼴 미리 보기 1234567890.",
        "disp.nl_enable": "야간 모드 켜기 (야간에 따뜻한 색온도 적용)",
        "disp.nl_temp": "색온도:",
        "disp.nl_temp_fmt": "{k} K",
        "disp.nl_warm": "따뜻하게",
        "disp.nl_neutral": "표준",
        "disp.nl_auto": "일몰에서 일출까지 자동 예약",
        "disp.nl_unavailable": "야간 모드 스키마(org.gnome.settings-daemon.plugins.color)를 찾을 수 없습니다.",
        "disp.btn_gnome": "GNOME 시스템 디스플레이 설정 열기 (해상도 및 배열)...",
        "disp.btn_personalization": "창 색 및 Aero7 글래스 모양...",
        # --- Mouse & Pointers Page ---
        "mouse.title": "마우스 및 포인터",
        "mouse.subtitle": "GNOME 마우스 포인터 속도, 자연스러운 스크롤, 왼손잡이 모드, 커서 테마 및 크기를 실시간으로 설정합니다.",
        "mouse.sec_motion": "포인터 속도 및 스크롤",
        "mouse.sec_buttons": "단추 구성",
        "mouse.sec_cursors": "커서 테마 및 크기",
        "mouse.sec_preview": "포인터 구성표 실시간 미리 보기",
        "mouse.speed_label": "포인터 속도:",
        "mouse.slow": "느리게",
        "mouse.fast": "빠르게",
        "mouse.speed_reset": "기본값",
        "mouse.accel_label": "가속 프로필:",
        "mouse.accel_default": "시스템 기본값",
        "mouse.accel_adaptive": "적응형 (포인터 정확도 향상)",
        "mouse.accel_flat": "플랫 (가속 없음 1:1 입력)",
        "mouse.natural_scroll": "자연스러운 스크롤 (휠 방향으로 콘텐츠 이동)",
        "mouse.left_handed": "기본 단추와 보조 단추 바꾸기 (왼손잡이 모드)",
        "mouse.left_handed_hint": "선택하면 오른쪽 단추가 기본 클릭 단추로 동작합니다.",
        "mouse.primary_left": "기본 단추: 왼쪽 단추",
        "mouse.primary_right": "기본 단추: 오른쪽 단추",
        "mouse.theme_label": "커서 구성표:",
        "mouse.size_label": "커서 크기:",
        "mouse.size_24": "24 px (표준)",
        "mouse.size_32": "32 px (Aero7 기본값)",
        "mouse.size_48": "48 px (크게)",
        "mouse.size_current_fmt": "현재: {px} px",
        "mouse.use_aero7": "Aero7-Cursors 사용",
        "mouse.preview_hint": "선택한 커서 구성표의 실제 포인터를 {px} px 크기로 렌더링했습니다. 타일에 마우스를 올려 직접 확인하세요.",
        "mouse.cur_normal": "일반 선택",
        "mouse.cur_link": "연결 선택",
        "mouse.cur_text": "텍스트 선택",
        "mouse.cur_bg": "백그라운드 작업",
        "mouse.cur_busy": "사용 중",
        "mouse.cur_move": "이동",
        "mouse.schema_missing": "GNOME 마우스 스키마(org.gnome.desktop.peripherals.mouse)를 찾을 수 없습니다.",
        "mouse.notice_theme_set": "커서 구성표가 \"{name}\"({px} px)(으)로 변경되었습니다.",
        "mouse.btn_gnome": "GNOME 마우스 및 터치패드 설정 열기...",
        # --- Default Programs Page ---
        "defp.title": "기본 프로그램",
        "defp.subtitle": "gio mime을 통해 웹 브라우저, 파일 관리자, 텍스트 편집기, 사진 뷰어, 동영상 및 오디오 기본 앱을 확인하고 전환합니다.",
        "defp.sec_apps": "카테고리별 기본 응용 프로그램 설정",
        "defp.sec_companions": "Aero7 제품군 및 PotPlayer 설치 상태",
        "defp.cat.browser": "웹 브라우저",
        "defp.cat.browser_desc": "HTTP / HTTPS 링크 및 HTML 웹 페이지",
        "defp.cat.files": "파일 관리자",
        "defp.cat.files_desc": "폴더(inode/directory) 및 휴지통",
        "defp.cat.editor": "텍스트 편집기",
        "defp.cat.editor_desc": "일반 텍스트 문서(text/plain)",
        "defp.cat.photos": "사진 뷰어",
        "defp.cat.photos_desc": "PNG, JPEG, WebP, GIF, BMP, SVG 이미지",
        "defp.cat.video": "동영상 플레이어",
        "defp.cat.video_desc": "MP4, MKV, WebM, AVI, MOV, WMV 동영상",
        "defp.cat.audio": "음악 및 오디오 플레이어",
        "defp.cat.audio_desc": "MP3, FLAC, WAV, OGG, Opus, AAC 오디오",
        "defp.none_set": "설정되지 않음",
        "defp.no_candidates": "등록된 앱이 없습니다",
        "defp.mime_count_fmt": "{n}개 형식 연결",
        "defp.comp.explorer": "Aero7 파일 탐색기",
        "defp.comp.photoviewer": "Aero7 사진 뷰어",
        "defp.comp.notepad": "Aero7 메모장",
        "defp.comp.potplayer": "PotPlayer Linux",
        "defp.status_installed": "설치됨",
        "defp.status_not_installed": "미설치",
        "defp.btn_restore_aero7": "Aero7 제품군 기본 연결 복원",
        "defp.btn_set_potplayer": "PotPlayer를 기본 미디어 플레이어로 설정",
        "defp.btn_gnome": "GNOME 기본 앱 설정 열기...",
        "defp.notice_applied": "기본 {category}이(가) \"{app}\"(으)로 설정되었습니다 ({n}개 MIME 형식 업데이트).",
        "defp.notice_failed": "gio mime을 통해 기본 {category}을(를) 업데이트하지 못했습니다.",
        "defp.notice_aero7_restored": "Aero7 제품군 기본 연결을 복원했습니다 ({n}개 카테고리 업데이트).",
        "defp.notice_aero7_none": "적용할 설치된 Aero7 앱 항목을 찾지 못했습니다.",
        "defp.notice_potplayer_set": "PotPlayer Linux가 기본 동영상 및 오디오 플레이어로 설정되었습니다.",
        "defp.notice_potplayer_missing": "PotPlayer Linux(org.potplayer.Linux.desktop)가 설치되어 있지 않습니다.",
    },
}


# ---------------------------------------------------------------------------
# Shared Low-Level Helpers (GSettings, Subprocess, Widget Cleanup, Timers)
# ---------------------------------------------------------------------------

def _c_env() -> dict[str, str]:
    env = os.environ.copy()
    env["LC_ALL"] = "C"
    env["LANG"] = "C"
    return env


def _run_cmd(cmd: list[str], timeout: float = 3.0) -> tuple[int, str]:
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            env=_c_env(),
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


def load_gsettings_schema(schema_id: str) -> Gio.Settings | None:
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


def _schedule_debounced(
    win: Any,
    timer_key: str,
    delay_ms: int,
    callback: Callable[[], None],
) -> None:
    timers: dict[str, int] = getattr(win, "_hw_timers", None)
    if timers is None:
        timers = {}
        win._hw_timers = timers
    old_id = timers.pop(timer_key, 0)
    if old_id:
        try:
            GLib.source_remove(old_id)
        except Exception:
            pass

    def _fire() -> bool:
        timers.pop(timer_key, None)
        callback()
        return False

    timers[timer_key] = GLib.timeout_add(delay_ms, _fire)


def cleanup_hardware_timers(win: Any) -> None:
    """Cancel any pending debounced slider timers on window close."""
    timers: dict[str, int] | None = getattr(win, "_hw_timers", None)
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
# Backend 1: Audio (PipeWire wpctl + PulseAudio pactl) & Sound Themes
# ---------------------------------------------------------------------------

def _parse_wpctl_volume(text: str) -> tuple[int, bool] | None:
    m = re.search(r"Volume:\s*([0-9]+(?:\.[0-9]+)?)", text)
    if not m:
        return None
    vol = int(round(float(m.group(1)) * 100.0))
    vol = max(0, min(150, vol))
    muted = "[MUTED]" in text.upper()
    return vol, muted


def _parse_wpctl_status(text: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    sinks: list[dict[str, Any]] = []
    sources: list[dict[str, Any]] = []
    in_audio = False
    section: str | None = None

    for raw_line in text.splitlines():
        if not raw_line.strip():
            section = None
            continue
        # Top-level category headings have no leading tree characters or spaces
        if not raw_line[0].isspace() and raw_line[0] not in "│├└─":
            head = raw_line.strip().lower()
            in_audio = head == "audio"
            section = None
            continue
        if not in_audio:
            continue

        cleaned = re.sub(r"^[│├└─\s]+", "", raw_line).strip()
        if not cleaned:
            section = None
            continue
        low = cleaned.lower()
        if low.endswith(":"):
            if low == "sinks:":
                section = "sinks"
            elif low == "sources:":
                section = "sources"
            else:
                section = None
            continue

        if section in ("sinks", "sources"):
            m = re.match(r"^(\*)?\s*(\d+)\.\s+(.+?)(?:\s+\[.*\])?$", cleaned)
            if m:
                item = {
                    "id": m.group(2),
                    "name": m.group(3).strip(),
                    "default": bool(m.group(1)),
                }
                if section == "sinks":
                    sinks.append(item)
                else:
                    sources.append(item)

    return sinks, sources


def _parse_pactl_devices(text: str, default_name: str, skip_monitors: bool = False) -> list[dict[str, Any]]:
    devices: list[dict[str, Any]] = []
    fallback_monitors: list[dict[str, Any]] = []
    blocks = re.split(r"(?m)^(?:Sink|Source)\s+#\d+\s*$", text)
    for blk in blocks[1:]:
        name_m = re.search(r"^\s*Name:\s*(.+)$", blk, re.MULTILINE)
        if not name_m:
            continue
        dev_name = name_m.group(1).strip()
        desc_m = re.search(r"^\s*Description:\s*(.+)$", blk, re.MULTILINE)
        desc = desc_m.group(1).strip() if desc_m else dev_name
        mute_m = re.search(r"^\s*Mute:\s*(\w+)", blk, re.MULTILINE)
        muted = bool(mute_m and mute_m.group(1).lower() == "yes")
        vol_m = re.search(r"^\s*Volume:.*?(\d+)%", blk, re.MULTILINE)
        vol = int(vol_m.group(1)) if vol_m else 50
        item = {
            "id": dev_name,
            "name": desc,
            "default": dev_name == default_name,
            "volume": max(0, min(150, vol)),
            "muted": muted,
        }
        if skip_monitors and (dev_name.endswith(".monitor") or desc.lower().startswith("monitor of ")):
            fallback_monitors.append(item)
        else:
            devices.append(item)

    return devices if devices else fallback_monitors


def collect_audio_state() -> dict[str, Any]:
    state: dict[str, Any] = {
        "available": False,
        "backend": "",
        "sinks": [],
        "sources": [],
        "output_vol": 65,
        "output_muted": False,
        "input_vol": 65,
        "input_muted": False,
    }

    wpctl = shutil.which("wpctl")
    if wpctl:
        rc_st, out_st = _run_cmd([wpctl, "status"])
        rc_sv, out_sv = _run_cmd([wpctl, "get-volume", "@DEFAULT_AUDIO_SINK@"])
        rc_iv, out_iv = _run_cmd([wpctl, "get-volume", "@DEFAULT_AUDIO_SOURCE@"])
        sinks, sources = _parse_wpctl_status(out_st) if rc_st == 0 else ([], [])
        sv = _parse_wpctl_volume(out_sv) if rc_sv == 0 else None
        iv = _parse_wpctl_volume(out_iv) if rc_iv == 0 else None
        if sinks or sv is not None:
            state["available"] = True
            state["backend"] = "wpctl"
            state["sinks"] = sinks
            state["sources"] = sources
            if sv is not None:
                state["output_vol"], state["output_muted"] = sv
            if iv is not None:
                state["input_vol"], state["input_muted"] = iv
            return state

    pactl = shutil.which("pactl")
    if pactl:
        rc_info, out_info = _run_cmd([pactl, "info"])
        if rc_info == 0:
            ds_m = re.search(r"^Default Sink:\s*(.+)$", out_info, re.MULTILINE)
            di_m = re.search(r"^Default Source:\s*(.+)$", out_info, re.MULTILINE)
            def_sink = ds_m.group(1).strip() if ds_m else ""
            def_src = di_m.group(1).strip() if di_m else ""
            _, out_sinks = _run_cmd([pactl, "list", "sinks"])
            _, out_srcs = _run_cmd([pactl, "list", "sources"])
            sinks = _parse_pactl_devices(out_sinks, def_sink, skip_monitors=False)
            sources = _parse_pactl_devices(out_srcs, def_src, skip_monitors=True)
            state["available"] = True
            state["backend"] = "pactl"
            state["sinks"] = sinks
            state["sources"] = sources
            for s in sinks:
                if s["default"]:
                    state["output_vol"] = s["volume"]
                    state["output_muted"] = s["muted"]
                    break
            for s in sources:
                if s["default"]:
                    state["input_vol"] = s["volume"]
                    state["input_muted"] = s["muted"]
                    break
            return state

    return state


def _apply_audio_volume(backend: str, is_input: bool, pct: int) -> None:
    pct = max(0, min(100, int(pct)))
    if backend == "wpctl":
        exe = shutil.which("wpctl")
        if exe:
            target = "@DEFAULT_AUDIO_SOURCE@" if is_input else "@DEFAULT_AUDIO_SINK@"
            _run_cmd([exe, "set-volume", "-l", "1.0", target, f"{pct / 100.0:.2f}"])
            return
    exe = shutil.which("pactl")
    if exe:
        sub = "set-source-volume" if is_input else "set-sink-volume"
        target = "@DEFAULT_SOURCE@" if is_input else "@DEFAULT_SINK@"
        _run_cmd([exe, sub, target, f"{pct}%"])


def _apply_audio_mute(backend: str, is_input: bool, muted: bool) -> None:
    flag = "1" if muted else "0"
    if backend == "wpctl":
        exe = shutil.which("wpctl")
        if exe:
            target = "@DEFAULT_AUDIO_SOURCE@" if is_input else "@DEFAULT_AUDIO_SINK@"
            _run_cmd([exe, "set-mute", target, flag])
            return
    exe = shutil.which("pactl")
    if exe:
        sub = "set-source-mute" if is_input else "set-sink-mute"
        target = "@DEFAULT_SOURCE@" if is_input else "@DEFAULT_SINK@"
        _run_cmd([exe, sub, target, flag])


def _apply_default_audio_device(backend: str, is_input: bool, device_id: str) -> None:
    if not device_id:
        return
    if backend == "wpctl":
        exe = shutil.which("wpctl")
        if exe:
            _run_cmd([exe, "set-default", str(device_id)])
            return
    exe = shutil.which("pactl")
    if exe:
        sub = "set-default-source" if is_input else "set-default-sink"
        _run_cmd([exe, sub, str(device_id)])


def discover_sound_themes() -> list[dict[str, Any]]:
    roots = [
        Path.home() / ".local" / "share" / "sounds",
        Path("/usr/local/share/sounds"),
        Path("/usr/share/sounds"),
    ]
    found: dict[str, dict[str, Any]] = {}
    for root in roots:
        if not root.is_dir():
            continue
        try:
            entries = sorted(root.iterdir(), key=lambda p: p.name.lower())
        except OSError:
            continue
        for d in entries:
            if not d.is_dir() or d.name.startswith("."):
                continue
            stereo = d / "stereo"
            idx_file = d / "index.theme"
            if not stereo.is_dir() and not idx_file.is_file():
                continue
            count = 0
            if stereo.is_dir():
                try:
                    count = sum(
                        1
                        for f in stereo.iterdir()
                        if f.is_file() and f.suffix.lower() in (".wav", ".oga", ".ogg", ".flac")
                    )
                except OSError:
                    count = 0
            if d.name in found:
                # Merge sound count if user dir overrides system dir
                if count > found[d.name]["count"]:
                    found[d.name]["count"] = count
                continue
            disp_name = d.name
            if idx_file.is_file():
                cp = configparser.ConfigParser(interpolation=None)
                try:
                    cp.read(idx_file, encoding="utf-8")
                    if cp.has_option("Sound Theme", "Name"):
                        disp_name = cp.get("Sound Theme", "Name").strip() or d.name
                except Exception:
                    pass
            found[d.name] = {
                "id": d.name,
                "label": disp_name,
                "path": d,
                "count": count,
            }

    themes = list(found.values())
    themes.sort(
        key=lambda x: (
            0 if x["id"] == "Aero7-Sounds" else (1 if x["id"] == "freedesktop" else 2),
            x["id"].lower(),
        )
    )
    return themes


def find_sound_event_file(theme_name: str, event_id: str) -> Path | None:
    search_themes = [t for t in (theme_name, "freedesktop") if t]
    seen: set[str] = set()
    ordered_themes: list[str] = []
    for tn in search_themes:
        if tn not in seen:
            seen.add(tn)
            ordered_themes.append(tn)

    roots = [
        Path.home() / ".local" / "share" / "sounds",
        Path("/usr/local/share/sounds"),
        Path("/usr/share/sounds"),
    ]
    exts = (".wav", ".oga", ".ogg", ".flac")
    for tn in ordered_themes:
        for root in roots:
            stereo = root / tn / "stereo"
            if not stereo.is_dir():
                continue
            for ext in exts:
                cand = stereo / f"{event_id}{ext}"
                if cand.is_file():
                    return cand
    return None


def play_sound_event_async(
    theme_name: str,
    event_id: str,
    on_error: Callable[[str], None] | None = None,
) -> None:
    sound_file = find_sound_event_file(theme_name, event_id)
    canberra = shutil.which("canberra-gtk-play")
    paplay = shutil.which("paplay")
    pwplay = shutil.which("pw-play")

    if not canberra and not paplay and not pwplay:
        if on_error:
            on_error("player_missing")
        return

    cmd: list[str] | None = None
    if canberra:
        if sound_file is not None:
            cmd = [canberra, "-f", str(sound_file)]
        else:
            cmd = [canberra, "-i", event_id]
    elif sound_file is not None and paplay:
        cmd = [paplay, str(sound_file)]
    elif sound_file is not None and pwplay:
        cmd = [pwplay, str(sound_file)]
    else:
        if on_error:
            on_error("event_missing")
        return

    def _worker() -> None:
        try:
            subprocess.Popen(
                cmd,
                start_new_session=True,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except Exception:
            if on_error:
                GLib.idle_add(on_error, "player_missing")

    threading.Thread(target=_worker, daemon=True).start()


# ---------------------------------------------------------------------------
# Backend 2: Displays (GDK4 + Optional Mutter DisplayConfig D-Bus)
# ---------------------------------------------------------------------------

def _probe_mutter_display_config() -> dict[str, dict[str, Any]]:
    """Optional fast D-Bus query to enrich primary status, physical mode & fractional scale."""
    info: dict[str, dict[str, Any]] = {}
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        res = bus.call_sync(
            "org.gnome.Mutter.DisplayConfig",
            "/org/gnome/Mutter/DisplayConfig",
            "org.gnome.Mutter.DisplayConfig",
            "GetCurrentState",
            None,
            None,
            Gio.DBusCallFlags.NONE,
            400,
            None,
        )
        if res is None:
            return info
        unpacked = res.unpack()
        if not isinstance(unpacked, tuple) or len(unpacked) < 3:
            return info
        _serial, monitors, logical_monitors = unpacked[0], unpacked[1], unpacked[2]

        # Extract current physical mode per connector
        for mon in monitors:
            spec, modes = mon[0], mon[1]
            connector = str(spec[0])
            entry: dict[str, Any] = {
                "vendor": str(spec[1]) if len(spec) > 1 else "",
                "product": str(spec[2]) if len(spec) > 2 else "",
                "primary": False,
                "scale": None,
                "phys_w": 0,
                "phys_h": 0,
                "refresh": 0.0,
            }
            for mode in modes:
                m_props = mode[6] if len(mode) > 6 and isinstance(mode[6], dict) else {}
                if m_props.get("is-current"):
                    entry["phys_w"] = int(mode[1])
                    entry["phys_h"] = int(mode[2])
                    entry["refresh"] = float(mode[3])
                    break
            info[connector] = entry

        for lm in logical_monitors:
            if len(lm) < 6:
                continue
            scale = float(lm[2])
            is_primary = bool(lm[4])
            lm_mons = lm[5]
            for mspec in lm_mons:
                conn = str(mspec[0])
                if conn in info:
                    info[conn]["primary"] = is_primary
                    info[conn]["scale"] = scale
    except Exception:
        pass
    return info


def collect_display_info() -> dict[str, Any]:
    monitors_out: list[dict[str, Any]] = []
    mutter_map = _probe_mutter_display_config()

    display = Gdk.Display.get_default()
    if display is not None:
        mon_list = display.get_monitors()
        n = mon_list.get_n_items() if mon_list is not None else 0
        for idx in range(n):
            mon = mon_list.get_item(idx)
            if mon is None:
                continue
            geom = mon.get_geometry()
            conn = mon.get_connector() or f"Display-{idx + 1}"
            desc = mon.get_description() or ""
            mfg = mon.get_manufacturer() or ""
            model = mon.get_model() or ""
            title = desc.strip() or " ".join(p for p in (mfg, model) if p).strip() or conn

            scale_val = 1.0
            if hasattr(mon, "get_scale"):
                try:
                    scale_val = float(mon.get_scale())
                except Exception:
                    scale_val = float(mon.get_scale_factor())
            else:
                scale_val = float(mon.get_scale_factor())

            refresh_hz = 0.0
            try:
                mhz = int(mon.get_refresh_rate())
                if mhz > 0:
                    refresh_hz = mhz / 1000.0
            except Exception:
                pass

            w_mm = int(mon.get_width_mm() or 0)
            h_mm = int(mon.get_height_mm() or 0)
            diag_in = round(math.hypot(w_mm, h_mm) / 25.4, 1) if (w_mm > 0 and h_mm > 0) else 0.0

            log_w = int(geom.width)
            log_h = int(geom.height)
            phys_w = int(round(log_w * scale_val))
            phys_h = int(round(log_h * scale_val))
            is_primary = idx == 0

            mm = mutter_map.get(conn)
            if mm:
                if mm.get("phys_w") and mm.get("phys_h"):
                    phys_w = int(mm["phys_w"])
                    phys_h = int(mm["phys_h"])
                if mm.get("scale"):
                    scale_val = float(mm["scale"])
                if mm.get("refresh") and float(mm["refresh"]) > 0:
                    refresh_hz = float(mm["refresh"])
                is_primary = bool(mm.get("primary"))

            monitors_out.append(
                {
                    "index": idx + 1,
                    "connector": conn,
                    "title": title,
                    "x": int(geom.x),
                    "y": int(geom.y),
                    "log_w": log_w,
                    "log_h": log_h,
                    "phys_w": phys_w,
                    "phys_h": phys_h,
                    "scale": scale_val,
                    "refresh_hz": refresh_hz,
                    "w_mm": w_mm,
                    "h_mm": h_mm,
                    "diag_in": diag_in,
                    "primary": is_primary,
                }
            )

    # Ensure at least one monitor is marked primary if monitors exist
    if monitors_out and not any(m["primary"] for m in monitors_out):
        monitors_out[0]["primary"] = True

    fractional = False
    mutter_gs = load_gsettings_schema("org.gnome.mutter")
    if _schema_has_key(mutter_gs, "experimental-features"):
        try:
            feats = list(mutter_gs.get_strv("experimental-features"))
            fractional = "scale-monitor-framebuffer" in feats
        except Exception:
            pass

    session = (os.environ.get("XDG_SESSION_TYPE") or "wayland").upper()
    return {
        "monitors": monitors_out,
        "fractional": fractional,
        "session": session,
    }


def make_monitor_topology_widget(monitors: list[dict[str, Any]]) -> Gtk.DrawingArea:
    """Classic Windows 7 Screen Resolution glossy blue monitor layout diagram."""
    da = Gtk.DrawingArea()
    da.set_content_height(124)
    da.set_hexpand(True)

    def _draw(_a: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        if w <= 0 or h <= 0:
            return
        # Soft recessed Win7 preview stage backdrop
        bg = cairo.LinearGradient(0, 0, 0, h)
        bg.add_color_stop_rgb(0.0, 0.94, 0.97, 1.0)
        bg.add_color_stop_rgb(1.0, 0.87, 0.92, 0.98)
        cr.rectangle(0.5, 0.5, w - 1, h - 1)
        cr.set_source(bg)
        cr.fill_preserve()
        cr.set_source_rgb(0.75, 0.83, 0.92)
        cr.set_line_width(1.0)
        cr.stroke()

        items = monitors or [
            {"index": 1, "x": 0, "y": 0, "log_w": 1920, "log_h": 1080, "phys_w": 1920, "phys_h": 1080, "primary": True}
        ]
        min_x = min(m["x"] for m in items)
        min_y = min(m["y"] for m in items)
        max_x = max(m["x"] + max(1, m["log_w"]) for m in items)
        max_y = max(m["y"] + max(1, m["log_h"]) for m in items)
        span_w = max(1.0, float(max_x - min_x))
        span_h = max(1.0, float(max_y - min_y))

        pad_x = 26.0
        pad_top = 14.0
        pad_bot = 24.0
        avail_w = max(40.0, w - pad_x * 2)
        avail_h = max(40.0, h - pad_top - pad_bot)
        scale = min(avail_w / span_w, avail_h / span_h)
        ox = (w - span_w * scale) / 2.0
        oy = pad_top + (avail_h - span_h * scale) / 2.0

        for m in items:
            rx = ox + (m["x"] - min_x) * scale + 2.0
            ry = oy + (m["y"] - min_y) * scale + 2.0
            rw = max(56.0, m["log_w"] * scale - 4.0)
            rh = max(36.0, m["log_h"] * scale - 4.0)

            # Monitor stand
            stand_w = min(22.0, rw * 0.24)
            base_w = min(44.0, rw * 0.44)
            cx = rx + rw / 2.0
            cr.set_source_rgb(0.46, 0.56, 0.68)
            cr.rectangle(cx - stand_w / 2.0, ry + rh, stand_w, 7.0)
            cr.fill()
            cr.rectangle(cx - base_w / 2.0, ry + rh + 6.0, base_w, 3.5)
            cr.fill()

            # Bezel + glossy Aero screen
            bezel = cairo.LinearGradient(rx, ry, rx, ry + rh)
            if m.get("primary"):
                bezel.add_color_stop_rgb(0.0, 0.20, 0.56, 0.88)
                bezel.add_color_stop_rgb(0.5, 0.12, 0.43, 0.75)
                bezel.add_color_stop_rgb(1.0, 0.16, 0.52, 0.82)
            else:
                bezel.add_color_stop_rgb(0.0, 0.40, 0.62, 0.82)
                bezel.add_color_stop_rgb(1.0, 0.26, 0.48, 0.70)
            cr.rectangle(rx, ry, rw, rh)
            cr.set_source(bezel)
            cr.fill()

            # Gloss reflection top band
            gloss = cairo.LinearGradient(rx, ry, rx, ry + rh * 0.48)
            gloss.add_color_stop_rgba(1.0, 1.0, 1.0, 1.0, 0.04)
            gloss.add_color_stop_rgba(0.0, 1.0, 1.0, 1.0, 0.34)
            cr.rectangle(rx + 2, ry + 2, rw - 4, rh * 0.46)
            cr.set_source(gloss)
            cr.fill()

            # Outer crisp dark monitor border + inner highlight
            cr.set_line_width(1.5)
            cr.set_source_rgb(0.10, 0.24, 0.42)
            cr.rectangle(rx + 0.75, ry + 0.75, rw - 1.5, rh - 1.5)
            cr.stroke()

            # Monitor index number + resolution
            cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
            cr.set_font_size(min(22.0, rh * 0.38))
            num_txt = str(m["index"])
            ext = cr.text_extents(num_txt)
            cr.set_source_rgba(0.0, 0.10, 0.24, 0.55)
            cr.move_to(cx - ext.width / 2.0 + 1, ry + rh * 0.52 + 1)
            cr.show_text(num_txt)
            cr.set_source_rgb(1.0, 1.0, 1.0)
            cr.move_to(cx - ext.width / 2.0, ry + rh * 0.52)
            cr.show_text(num_txt)

            res_txt = f"{m['phys_w']}×{m['phys_h']}"
            cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
            cr.set_font_size(9.5)
            rext = cr.text_extents(res_txt)
            if rext.width < rw - 8:
                cr.set_source_rgba(0.92, 0.97, 1.0, 0.95)
                cr.move_to(cx - rext.width / 2.0, ry + rh - 7.0)
                cr.show_text(res_txt)

    da.set_draw_func(_draw)
    return da


def make_kelvin_swatch(get_kelvin: Callable[[], int]) -> Gtk.DrawingArea:
    """Small warm-to-neutral color preview swatch for Night Light temperature."""
    da = Gtk.DrawingArea()
    da.set_content_width(28)
    da.set_content_height(18)
    da.set_valign(Gtk.Align.CENTER)

    def _draw(_a: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        k = max(1700, min(6500, get_kelvin()))
        t = (k - 1700.0) / (6500.0 - 1700.0)
        # Interpolate amber warm (1700K) -> crisp daylight white (6500K)
        r = 1.0
        g = 0.56 + 0.42 * t
        b = 0.18 + 0.80 * t
        cr.rectangle(1, 1, w - 2, h - 2)
        cr.set_source_rgb(r, g, b)
        cr.fill()
        cr.set_line_width(1.0)
        cr.set_source_rgb(0.48, 0.58, 0.70)
        cr.rectangle(0.5, 0.5, w - 1, h - 1)
        cr.stroke()

    da.set_draw_func(_draw)
    return da


# ---------------------------------------------------------------------------
# Backend 3: Mouse, Cursor Theme Discovery & Native XCursor Binary Preview
# ---------------------------------------------------------------------------

def discover_cursor_themes() -> list[dict[str, Any]]:
    roots = [
        Path.home() / ".local" / "share" / "icons",
        Path.home() / ".icons",
        Path("/usr/local/share/icons"),
        Path("/usr/share/icons"),
    ]
    found: dict[str, dict[str, Any]] = {}
    for root in roots:
        if not root.is_dir():
            continue
        try:
            entries = sorted(root.iterdir(), key=lambda p: p.name.lower())
        except OSError:
            continue
        for d in entries:
            if not d.is_dir() or d.name.startswith("."):
                continue
            cdir = d / "cursors"
            if not cdir.is_dir():
                continue
            try:
                has_files = any(cdir.iterdir())
            except OSError:
                has_files = False
            if not has_files:
                continue
            if d.name in found:
                continue
            label = d.name
            inherits: list[str] = []
            idx_file = d / "index.theme"
            if idx_file.is_file():
                cp = configparser.ConfigParser(interpolation=None)
                try:
                    cp.read(idx_file, encoding="utf-8")
                    if cp.has_option("Icon Theme", "Name"):
                        label = cp.get("Icon Theme", "Name").strip() or d.name
                    if cp.has_option("Icon Theme", "Inherits"):
                        inherits = [
                            s.strip()
                            for s in cp.get("Icon Theme", "Inherits").split(",")
                            if s.strip()
                        ]
                except Exception:
                    pass
            found[d.name] = {
                "id": d.name,
                "label": label,
                "path": d,
                "inherits": inherits,
            }

    themes = list(found.values())
    themes.sort(
        key=lambda x: (
            0 if x["id"] == "Aero7-Cursors" else (1 if x["id"] == "Adwaita" else 2),
            x["id"].lower(),
        )
    )
    return themes


def _read_xcursor_surface(path: Path, target_size: int) -> cairo.ImageSurface | None:
    """Parse a standard X11/Wayland binary XCursor file into a premultiplied ARGB32 Cairo surface."""
    XCUR_IMAGE_TYPE = 0xFFFD0002
    try:
        data = path.read_bytes()
    except OSError:
        return None
    if len(data) < 16 or data[:4] != b"Xcur":
        return None
    _magic, hdr_size, _ver, ntoc = struct.unpack_from("<4sIII", data, 0)
    if hdr_size < 16 or ntoc == 0 or hdr_size + ntoc * 12 > len(data):
        return None

    best_pos = -1
    best_dist = 10**9
    for i in range(ntoc):
        ctype, subtype, pos = struct.unpack_from("<III", data, hdr_size + i * 12)
        if ctype != XCUR_IMAGE_TYPE:
            continue
        dist = abs(int(subtype) - target_size)
        if dist < best_dist:
            best_dist = dist
            best_pos = pos

    if best_pos < 0 or best_pos + 36 > len(data):
        return None

    chunk_hdr, ctype, _sub, _cver, w, h, _xh, _yh, _delay = struct.unpack_from(
        "<IIIIIIIII", data, best_pos
    )
    if ctype != XCUR_IMAGE_TYPE or w <= 0 or h <= 0 or w > 256 or h > 256:
        return None
    pix_start = best_pos + chunk_hdr
    pix_len = w * h * 4
    if pix_start + pix_len > len(data):
        return None

    stride = cairo.ImageSurface.format_stride_for_width(cairo.FORMAT_ARGB32, w)
    if stride != w * 4:
        return None
    buf = bytearray(data[pix_start : pix_start + pix_len])
    if sys.byteorder != "little":
        for off in range(0, len(buf), 4):
            buf[off : off + 4] = buf[off : off + 4][::-1]
    try:
        tmp = cairo.ImageSurface.create_for_data(buf, cairo.FORMAT_ARGB32, w, h, stride)
        owned = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
        ctx = cairo.Context(owned)
        ctx.set_source_surface(tmp, 0, 0)
        ctx.paint()
        tmp.finish()
        return owned
    except Exception:
        return None


def _resolve_cursor_surface(
    themes_by_id: dict[str, dict[str, Any]],
    theme_id: str,
    aliases: tuple[str, ...],
    target_size: int,
) -> cairo.ImageSurface | None:
    visited: set[str] = set()
    queue: list[str] = [theme_id]
    while queue:
        cur_id = queue.pop(0)
        if cur_id in visited:
            continue
        visited.add(cur_id)
        tinfo = themes_by_id.get(cur_id)
        if not tinfo:
            continue
        cdir: Path = tinfo["path"] / "cursors"
        for name in aliases:
            cand = cdir / name
            if cand.is_file():
                surf = _read_xcursor_surface(cand, target_size)
                if surf is not None:
                    return surf
        for inh in tinfo.get("inherits", []):
            if inh not in visited:
                queue.append(inh)
    return None


def _draw_fallback_cursor_vector(cr: cairo.Context, role: str, cx: float, cy: float, px: float) -> None:
    """Clean Aero-style procedural fallback pointer when XCursor binary is unavailable."""
    s = px / 32.0
    cr.save()
    cr.translate(cx - 10.0 * s, cy - 12.0 * s)
    cr.scale(s, s)

    if role == "text":
        cr.set_line_width(2.0)
        cr.set_source_rgb(0.10, 0.14, 0.20)
        cr.move_to(10, 3)
        cr.line_to(10, 23)
        cr.move_to(6, 3)
        cr.line_to(14, 3)
        cr.move_to(6, 23)
        cr.line_to(14, 23)
        cr.stroke()
    elif role == "wait":
        cr.set_line_width(3.0)
        cr.set_source_rgba(0.12, 0.56, 0.88, 0.35)
        cr.arc(11, 13, 8.5, 0, math.tau)
        cr.stroke()
        cr.set_source_rgb(0.10, 0.64, 0.94)
        cr.arc(11, 13, 8.5, -math.pi * 0.4, math.pi * 0.75)
        cr.stroke()
    elif role == "move":
        cr.set_line_width(2.0)
        cr.set_source_rgb(0.12, 0.24, 0.40)
        cr.move_to(11, 3)
        cr.line_to(11, 23)
        cr.move_to(1, 13)
        cr.line_to(21, 13)
        cr.stroke()
        for dx, dy in ((0, -10), (0, 10), (-10, 0), (10, 0)):
            cr.arc(11 + dx, 13 + dy, 2.2, 0, math.tau)
            cr.fill()
    else:
        # Classic white Aero arrow with crisp dark outline
        cr.move_to(3, 2)
        cr.line_to(3, 21)
        cr.line_to(8, 16.5)
        cr.line_to(11.5, 24)
        cr.line_to(14.5, 22.5)
        cr.line_to(11, 15.2)
        cr.line_to(17.5, 15.2)
        cr.close_path()
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.fill_preserve()
        cr.set_line_width(1.6)
        cr.set_source_rgb(0.10, 0.16, 0.26)
        cr.stroke()
        if role == "progress":
            cr.set_line_width(2.2)
            cr.set_source_rgb(0.12, 0.66, 0.96)
            cr.arc(19.5, 19.5, 4.8, 0, math.tau * 0.75)
            cr.stroke()
        elif role == "pointer":
            cr.set_source_rgb(0.16, 0.56, 0.90)
            cr.arc(18.5, 6.0, 2.8, 0, math.tau)
            cr.fill()
    cr.restore()


def make_mouse_diagram_widget(is_left_handed: Callable[[], bool]) -> Gtk.DrawingArea:
    """Classic Windows 7 Mouse Properties button highlight diagram (Left vs Right primary)."""
    da = Gtk.DrawingArea()
    da.set_content_width(68)
    da.set_content_height(78)
    da.set_valign(Gtk.Align.CENTER)

    def _draw(_a: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        left_hand = is_left_handed()
        cx = w / 2.0
        # Mouse body rounded capsule
        bx, by, bw, bh = cx - 22.0, 6.0, 44.0, 64.0
        r = 18.0

        def _rounded_body() -> None:
            cr.new_sub_path()
            cr.arc(bx + bw - r, by + r, r, -math.pi / 2, 0)
            cr.arc(bx + bw - r, by + bh - r, r, 0, math.pi / 2)
            cr.arc(bx + r, by + bh - r, r, math.pi / 2, math.pi)
            cr.arc(bx + r, by + r, r, math.pi, 3 * math.pi / 2)
            cr.close_path()

        _rounded_body()
        body_grad = cairo.LinearGradient(bx, by, bx, by + bh)
        body_grad.add_color_stop_rgb(0.0, 0.98, 0.99, 1.0)
        body_grad.add_color_stop_rgb(1.0, 0.85, 0.90, 0.96)
        cr.set_source(body_grad)
        cr.fill()

        # Clip to mouse body and highlight primary button
        cr.save()
        _rounded_body()
        cr.clip()
        btn_grad = cairo.LinearGradient(bx, by, bx, by + 30.0)
        btn_grad.add_color_stop_rgb(0.0, 0.36, 0.72, 0.98)
        btn_grad.add_color_stop_rgb(1.0, 0.14, 0.48, 0.82)
        cr.set_source(btn_grad)
        if left_hand:
            cr.rectangle(cx, by, bw / 2.0, 30.0)
        else:
            cr.rectangle(bx, by, bw / 2.0, 30.0)
        cr.fill()

        # Divider lines
        cr.set_source_rgb(0.45, 0.56, 0.68)
        cr.set_line_width(1.0)
        cr.move_to(bx, by + 30.0)
        cr.line_to(bx + bw, by + 30.0)
        cr.move_to(cx, by)
        cr.line_to(cx, by + 30.0)
        cr.stroke()
        cr.restore()

        # Scroll wheel pill
        cr.set_source_rgb(0.32, 0.42, 0.54)
        cr.rectangle(cx - 2.5, by + 8.0, 5.0, 12.0)
        cr.fill()

        # Outer mouse border
        _rounded_body()
        cr.set_line_width(1.4)
        cr.set_source_rgb(0.30, 0.44, 0.60)
        cr.stroke()

    da.set_draw_func(_draw)
    return da


# ---------------------------------------------------------------------------
# Backend 4: Default Programs (gio mime + Desktop Entry Metadata)
# ---------------------------------------------------------------------------

def _desktop_search_dirs() -> list[Path]:
    dirs = [
        Path.home() / ".local" / "share" / "applications",
        Path("/usr/local/share/applications"),
        Path("/usr/share/applications"),
    ]
    for extra in os.environ.get("XDG_DATA_DIRS", "").split(":"):
        if extra:
            p = Path(extra) / "applications"
            if p not in dirs:
                dirs.append(p)
    return dirs


def find_desktop_file(desktop_id: str) -> Path | None:
    if not desktop_id:
        return None
    for d in _desktop_search_dirs():
        cand = d / desktop_id
        try:
            if cand.is_file():
                return cand
        except OSError:
            continue
    return None


def resolve_desktop_app_meta(desktop_id: str) -> dict[str, str]:
    """Return human-readable Name, Icon, and badge for a .desktop ID."""
    meta = {
        "id": desktop_id,
        "name": desktop_id.removesuffix(".desktop"),
        "icon": "application-x-executable",
        "tag": "",
    }
    if desktop_id.startswith("org.aero7."):
        meta["tag"] = "Aero7"
    elif desktop_id == "org.potplayer.Linux.desktop":
        meta["tag"] = "PotPlayer"

    # Try Gio.DesktopAppInfo first (honors localized Name[])
    try:
        dai = Gio.DesktopAppInfo.new(desktop_id)
        if dai is None:
            fpath = find_desktop_file(desktop_id)
            if fpath is not None:
                dai = Gio.DesktopAppInfo.new_from_filename(str(fpath))
        if dai is not None:
            name = dai.get_display_name() or dai.get_name()
            if name:
                meta["name"] = name
            gicon = dai.get_icon()
            if gicon is not None and hasattr(gicon, "get_names"):
                names = gicon.get_names()
                if names:
                    meta["icon"] = names[0]
            elif gicon is not None:
                meta["icon"] = gicon.to_string() or meta["icon"]
            return meta
    except Exception:
        pass

    # Fallback direct INI parse for local .desktop files
    fpath = find_desktop_file(desktop_id)
    if fpath is not None:
        cp = configparser.ConfigParser(interpolation=None)
        try:
            cp.read(fpath, encoding="utf-8")
            if cp.has_section("Desktop Entry"):
                if cp.has_option("Desktop Entry", "Name"):
                    meta["name"] = cp.get("Desktop Entry", "Name").strip() or meta["name"]
                if cp.has_option("Desktop Entry", "Icon"):
                    meta["icon"] = cp.get("Desktop Entry", "Icon").strip() or meta["icon"]
        except Exception:
            pass
    return meta


def query_gio_mime(probe_mime: str, preferred_ids: tuple[str, ...] = ()) -> tuple[str, list[dict[str, str]]]:
    """Query default handler and candidate applications for a MIME type via `gio mime` + Gio.AppInfo."""
    default_id = ""
    cand_ids: list[str] = []

    gio_exe = shutil.which("gio")
    if gio_exe:
        rc, out = _run_cmd([gio_exe, "mime", probe_mime])
        if rc == 0 and out:
            for line in out.splitlines():
                stripped = line.strip()
                if not stripped:
                    continue
                if stripped.startswith("Default application for"):
                    if ":" in stripped:
                        val = stripped.split(":", 1)[1].strip()
                        if val.endswith(".desktop"):
                            default_id = val
                elif stripped.endswith(".desktop") and " " not in stripped:
                    if stripped not in cand_ids:
                        cand_ids.append(stripped)

    # Supplement with Gio.AppInfo so all installed handlers appear reliably
    try:
        if not default_id:
            def_app = Gio.AppInfo.get_default_for_type(probe_mime, False)
            if def_app is not None and def_app.get_id():
                default_id = str(def_app.get_id())
        for app_info in Gio.AppInfo.get_all_for_type(probe_mime):
            aid = app_info.get_id()
            if aid and aid.endswith(".desktop") and aid not in cand_ids:
                cand_ids.append(str(aid))
    except Exception:
        pass

    # Ensure installed preferred Aero7 / PotPlayer / system apps are always discoverable
    for pid in preferred_ids:
        if pid not in cand_ids and find_desktop_file(pid) is not None:
            cand_ids.insert(0, pid)

    if default_id and default_id not in cand_ids:
        cand_ids.insert(0, default_id)

    # Order: current default first, then preferred companions, then remaining alphabetically
    pref_rank = {pid: idx for idx, pid in enumerate(preferred_ids)}
    metas = [resolve_desktop_app_meta(cid) for cid in cand_ids]
    metas.sort(
        key=lambda m: (
            0 if m["id"] == default_id else 1,
            pref_rank.get(m["id"], 999),
            m["name"].lower(),
        )
    )
    return default_id, metas


def apply_gio_mime_default(mime_types: tuple[str, ...], desktop_id: str) -> tuple[bool, int]:
    """Apply a default desktop handler across all MIME types in a category via `gio mime`."""
    if not desktop_id:
        return False, 0
    gio_exe = shutil.which("gio")
    xdg_exe = shutil.which("xdg-mime")
    updated = 0
    for mt in mime_types:
        ok = False
        if gio_exe:
            rc, _ = _run_cmd([gio_exe, "mime", mt, desktop_id], timeout=4.0)
            ok = rc == 0
        if not ok and xdg_exe:
            rc, _ = _run_cmd([xdg_exe, "default", desktop_id, mt], timeout=4.0)
            ok = rc == 0
        if ok:
            updated += 1
    return updated > 0, updated


# ---------------------------------------------------------------------------
# Sub-Page 1: Sound (PipeWire / PulseAudio + Aero7-Sounds Event Preview)
# ---------------------------------------------------------------------------

def rebuild_sound_page(win: Any) -> None:
    container = win._page_containers["sound"]
    _clear_box(container)
    t = win.i18n.t

    audio = collect_audio_state()
    sound_gs = load_gsettings_schema("org.gnome.desktop.sound")
    themes = discover_sound_themes()

    shell, pane = win._make_subpage_shell(
        "sound",
        primary_links=[
            (t("app.sound"), lambda: None, True),
            (t("app.display"), lambda: win.navigate("display"), False),
            (t("app.mouse"), lambda: win.navigate("mouse"), False),
            (t("snd.btn_gnome"), lambda: win._dispatch_action(("gcc", "sound")), False),
        ],
        see_also_links=[
            (t("app.personalization"), lambda: win.navigate("personalization")),
            (t("app.power"), lambda: win.navigate("power")),
            (t("app.default_programs"), lambda: win.navigate("default_programs")),
        ],
    )
    container.append(shell)

    hdr_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
    title = Gtk.Label(label=t("snd.title"), xalign=0.0)
    title.add_css_class("cp-page-title")
    title.set_hexpand(True)
    hdr_row.append(title)
    if audio["available"]:
        eng_pill = Gtk.Label(label=t("snd.backend_fmt", backend=audio["backend"]))
        eng_pill.add_css_class("cp-meta-pill")
        eng_pill.set_valign(Gtk.Align.CENTER)
        hdr_row.append(eng_pill)
    pane.append(hdr_row)

    sub = Gtk.Label(label=t("snd.subtitle"), xalign=0.0)
    sub.add_css_class("cp-page-subtitle")
    sub.set_wrap(True)
    pane.append(sub)

    if not audio["available"]:
        warn = Gtk.Label(label=t("snd.backend_unavailable"), xalign=0.0)
        warn.add_css_class("cp-notice-bar")
        warn.set_wrap(True)
        pane.append(warn)

    # Helper to build Output or Input audio card
    def _build_device_section(is_input: bool) -> None:
        sec_key = "snd.sec_input" if is_input else "snd.sec_output"
        pane.append(win._make_section_header(t(sec_key)))

        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        card.add_css_class("cp-card")
        pane.append(card)

        devs: list[dict[str, Any]] = audio["sources"] if is_input else audio["sinks"]
        vol_init = int(audio["input_vol"] if is_input else audio["output_vol"])
        muted_init = bool(audio["input_muted"] if is_input else audio["output_muted"])
        backend = audio["backend"]

        # Row 1: Default Device DropDown
        dev_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        dlbl = Gtk.Label(label=t("snd.device_label"), xalign=0.0)
        dlbl.add_css_class("cp-field-key")
        dev_row.append(dlbl)

        dev_labels = [d["name"] for d in devs] if devs else [t("snd.no_devices")]
        dev_dd = Gtk.DropDown.new_from_strings(dev_labels)
        dev_dd.add_css_class("cp-dropdown")
        dev_dd.set_hexpand(True)
        dev_dd.set_sensitive(audio["available"] and bool(devs))
        sel_idx = 0
        for i, d in enumerate(devs):
            if d.get("default"):
                sel_idx = i
                break
        dev_dd.set_selected(sel_idx)
        dev_row.append(dev_dd)
        card.append(dev_row)

        # Row 2: Volume Slider + Mute Toggle + Optional Output Test button
        vol_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        vlbl = Gtk.Label(label=t("snd.volume_label"), xalign=0.0)
        vlbl.add_css_class("cp-field-key")
        vol_row.append(vlbl)

        sc = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0.0, 100.0, 1.0)
        sc.add_css_class("cp-slider")
        sc.set_draw_value(False)
        sc.set_digits(0)
        sc.set_hexpand(True)
        sc.set_value(min(100, max(0, vol_init)))
        sc.set_sensitive(audio["available"])
        vol_row.append(sc)

        pct_lbl = Gtk.Label(label=f"{vol_init}%", xalign=1.0)
        pct_lbl.add_css_class("cp-slider-val")
        vol_row.append(pct_lbl)

        mute_btn = Gtk.ToggleButton()
        mute_btn.add_css_class("aero7-win7-btn")
        mute_btn.add_css_class("cp-mute-btn")
        mute_btn.set_active(muted_init)
        mute_btn.set_sensitive(audio["available"])

        def _refresh_mute_label(is_m: bool) -> None:
            icon_nm = (
                "microphone-sensitivity-muted-symbolic"
                if (is_input and is_m)
                else (
                    "audio-input-microphone-symbolic"
                    if is_input
                    else ("audio-volume-muted-symbolic" if is_m else "audio-volume-high-symbolic")
                )
            )
            box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
            box.append(Gtk.Image.new_from_icon_name(icon_nm))
            box.append(Gtk.Label(label=t("snd.muted") if is_m else t("snd.unmuted")))
            mute_btn.set_child(box)
            if is_m:
                mute_btn.add_css_class("is-muted")
            else:
                mute_btn.remove_css_class("is-muted")

        _refresh_mute_label(muted_init)
        vol_row.append(mute_btn)

        if not is_input:
            test_btn = Gtk.Button(label=t("snd.test_tone"))
            test_btn.add_css_class("aero7-win7-btn")
            test_btn.set_sensitive(audio["available"])

            def _on_test_out(_b: Gtk.Button) -> None:
                cur_theme = "Aero7-Sounds"
                if sound_gs is not None and _schema_has_key(sound_gs, "theme-name"):
                    try:
                        cur_theme = sound_gs.get_string("theme-name") or "Aero7-Sounds"
                    except Exception:
                        pass
                play_sound_event_async(
                    cur_theme,
                    "audio-volume-change",
                    on_error=lambda code: win._show_notice(
                        t("snd.notice_player_missing")
                        if code == "player_missing"
                        else t("snd.notice_event_missing", ev="audio-volume-change")
                    ),
                )

            test_btn.connect("clicked", _on_test_out)
            vol_row.append(test_btn)

        card.append(vol_row)

        def _on_vol_changed(scale: Gtk.Scale) -> None:
            val = int(round(scale.get_value()))
            pct_lbl.set_text(f"{val}%")
            if win._syncing or not audio["available"]:
                return
            tkey = "snd_in_vol" if is_input else "snd_out_vol"
            _schedule_debounced(
                win,
                tkey,
                45,
                lambda v=val: threading.Thread(
                    target=_apply_audio_volume, args=(backend, is_input, v), daemon=True
                ).start(),
            )

        sc.connect("value-changed", _on_vol_changed)

        def _on_mute_toggled(btn: Gtk.ToggleButton) -> None:
            is_m = btn.get_active()
            _refresh_mute_label(is_m)
            if win._syncing or not audio["available"]:
                return
            threading.Thread(
                target=_apply_audio_mute, args=(backend, is_input, is_m), daemon=True
            ).start()

        mute_btn.connect("toggled", _on_mute_toggled)

        def _on_device_changed(drop: Gtk.DropDown, _pspec: Any) -> None:
            if win._syncing or not audio["available"] or not devs:
                return
            idx = drop.get_selected()
            if 0 <= idx < len(devs):
                chosen = devs[idx]

                def _switch() -> None:
                    _apply_default_audio_device(backend, is_input, chosen["id"])
                    refreshed = collect_audio_state()

                    def _update_ui() -> bool:
                        if sc.get_root() is None:
                            return False
                        prev = win._syncing
                        win._syncing = True
                        try:
                            nv = int(refreshed["input_vol"] if is_input else refreshed["output_vol"])
                            nm = bool(refreshed["input_muted"] if is_input else refreshed["output_muted"])
                            sc.set_value(min(100, max(0, nv)))
                            pct_lbl.set_text(f"{nv}%")
                            mute_btn.set_active(nm)
                            _refresh_mute_label(nm)
                        finally:
                            win._syncing = prev
                        win._show_notice(t("snd.notice_device_set", name=chosen["name"]))
                        return False

                    GLib.idle_add(_update_ui)

                threading.Thread(target=_switch, daemon=True).start()

        dev_dd.connect("notify::selected", _on_device_changed)

    _build_device_section(is_input=False)
    _build_device_section(is_input=True)

    # Section 3: org.gnome.desktop.sound Scheme & Event Toggles
    pane.append(win._make_section_header(t("snd.sec_scheme")))

    has_sgs = sound_gs is not None
    if not has_sgs:
        swarn = Gtk.Label(label=t("snd.gsettings_missing"), xalign=0.0)
        swarn.add_css_class("cp-notice-bar")
        swarn.set_wrap(True)
        pane.append(swarn)

    cur_theme_id = "freedesktop"
    ev_enabled = True
    in_fb_enabled = False
    if sound_gs is not None:
        try:
            cur_theme_id = sound_gs.get_string("theme-name") or "freedesktop"
        except Exception:
            pass
        try:
            ev_enabled = bool(sound_gs.get_boolean("event-sounds"))
        except Exception:
            pass
        if _schema_has_key(sound_gs, "input-feedback-sounds"):
            try:
                in_fb_enabled = bool(sound_gs.get_boolean("input-feedback-sounds"))
            except Exception:
                pass

    theme_ids = [th["id"] for th in themes]
    if cur_theme_id and cur_theme_id not in theme_ids:
        themes.append({"id": cur_theme_id, "label": cur_theme_id, "path": None, "count": 0})
        theme_ids.append(cur_theme_id)
    if not themes:
        themes.append({"id": "freedesktop", "label": "freedesktop", "path": None, "count": 0})
        theme_ids.append("freedesktop")

    aero7_theme = next((th for th in themes if th["id"] == "Aero7-Sounds"), None)

    scheme_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    scheme_card.add_css_class("cp-card")
    pane.append(scheme_card)

    # Aero7-Sounds installation status banner inside scheme card
    status_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
    status_pill = Gtk.Label(
        label=(
            t("snd.aero7_installed", n=aero7_theme["count"])
            if aero7_theme is not None
            else t("snd.aero7_missing")
        )
    )
    status_pill.add_css_class("cp-status-pill")
    status_pill.add_css_class("online" if aero7_theme is not None else "offline")
    status_row.append(status_pill)
    spacer = Gtk.Box()
    spacer.set_hexpand(True)
    status_row.append(spacer)

    # Active theme state reference shared with Event Preview list
    active_theme_ref = [cur_theme_id]
    event_status_labels: dict[str, Gtk.Label] = {}

    def _refresh_event_badges() -> None:
        tn = active_theme_ref[0]
        for ev_id, lbl in event_status_labels.items():
            found_p = find_sound_event_file(tn, ev_id)
            in_cur = found_p is not None and tn in found_p.parts
            lbl.set_text(t("snd.file_ready") if in_cur else t("snd.file_fallback"))
            if in_cur:
                lbl.add_css_class("ready")
            else:
                lbl.remove_css_class("ready")

    # Scheme selector row
    sch_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
    sch_lbl = Gtk.Label(label=t("snd.scheme_label"), xalign=0.0)
    sch_lbl.add_css_class("cp-field-key")
    sch_row.append(sch_lbl)

    theme_labels = [
        f"{th['label']} ({th['count']})" if th["count"] > 0 else th["label"] for th in themes
    ]
    sch_dd = Gtk.DropDown.new_from_strings(theme_labels)
    sch_dd.add_css_class("cp-dropdown")
    sch_dd.set_hexpand(True)
    sch_dd.set_sensitive(has_sgs)
    cur_t_idx = theme_ids.index(cur_theme_id) if cur_theme_id in theme_ids else 0
    sch_dd.set_selected(cur_t_idx)
    sch_row.append(sch_dd)

    if aero7_theme is not None and has_sgs:
        use_a7_btn = Gtk.Button(label=t("snd.use_aero7"))
        use_a7_btn.add_css_class("aero7-win7-btn")
        use_a7_btn.set_sensitive(cur_theme_id != "Aero7-Sounds")

        def _pick_aero7(_b: Gtk.Button) -> None:
            if "Aero7-Sounds" in theme_ids:
                sch_dd.set_selected(theme_ids.index("Aero7-Sounds"))

        use_a7_btn.connect("clicked", _pick_aero7)
        status_row.append(use_a7_btn)
    else:
        use_a7_btn = None

    scheme_card.append(status_row)
    scheme_card.append(sch_row)

    def _on_scheme_changed(drop: Gtk.DropDown, _pspec: Any) -> None:
        if win._syncing or sound_gs is None:
            return
        idx = drop.get_selected()
        if 0 <= idx < len(themes):
            tid = themes[idx]["id"]
            active_theme_ref[0] = tid
            try:
                sound_gs.set_string("theme-name", tid)
            except Exception:
                pass
            if use_a7_btn is not None:
                use_a7_btn.set_sensitive(tid != "Aero7-Sounds")
            _refresh_event_badges()
            win._show_notice(t("snd.notice_scheme_set", name=themes[idx]["label"]))

    sch_dd.connect("notify::selected", _on_scheme_changed)

    # Toggle 1: event-sounds
    ev_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
    ev_lbl = Gtk.Label(label=t("snd.event_sounds"), xalign=0.0)
    ev_lbl.add_css_class("cp-field-val")
    ev_lbl.set_hexpand(True)
    ev_lbl.set_wrap(True)
    ev_row.append(ev_lbl)
    ev_sw = Gtk.Switch()
    ev_sw.add_css_class("cp-switch")
    ev_sw.set_valign(Gtk.Align.CENTER)
    ev_sw.set_active(ev_enabled)
    ev_sw.set_sensitive(has_sgs)

    def _on_ev_sw(sw: Gtk.Switch, _pspec: Any) -> None:
        if win._syncing or sound_gs is None:
            return
        try:
            sound_gs.set_boolean("event-sounds", sw.get_active())
        except Exception:
            pass

    ev_sw.connect("notify::active", _on_ev_sw)
    ev_row.append(ev_sw)
    scheme_card.append(ev_row)

    # Toggle 2: input-feedback-sounds
    if _schema_has_key(sound_gs, "input-feedback-sounds"):
        fb_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        fb_lbl = Gtk.Label(label=t("snd.input_feedback"), xalign=0.0)
        fb_lbl.add_css_class("cp-field-val")
        fb_lbl.set_hexpand(True)
        fb_lbl.set_wrap(True)
        fb_row.append(fb_lbl)
        fb_sw = Gtk.Switch()
        fb_sw.add_css_class("cp-switch")
        fb_sw.set_valign(Gtk.Align.CENTER)
        fb_sw.set_active(in_fb_enabled)
        fb_sw.set_sensitive(has_sgs)

        def _on_fb_sw(sw: Gtk.Switch, _pspec: Any) -> None:
            if win._syncing or sound_gs is None:
                return
            try:
                sound_gs.set_boolean("input-feedback-sounds", sw.get_active())
            except Exception:
                pass

        fb_sw.connect("notify::active", _on_fb_sw)
        fb_row.append(fb_sw)
        scheme_card.append(fb_row)

    # Section 4: Program Events Audition List
    pane.append(win._make_section_header(t("snd.sec_events")))

    ev_hint = Gtk.Label(label=t("snd.events_hint"), xalign=0.0)
    ev_hint.add_css_class("cp-page-subtitle")
    ev_hint.set_wrap(True)
    pane.append(ev_hint)

    ev_frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
    ev_frame.add_css_class("cp-event-list")
    pane.append(ev_frame)

    for ev_id, ev_key in SOUND_EVENTS:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        row.add_css_class("cp-event-row")

        ico = Gtk.Image.new_from_icon_name("audio-volume-high-symbolic")
        ico.set_pixel_size(14)
        row.append(ico)

        name_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        name_col.set_hexpand(True)
        nl = Gtk.Label(label=t(ev_key), xalign=0.0)
        nl.add_css_class("cp-field-val-strong")
        name_col.append(nl)
        idl = Gtk.Label(label=ev_id, xalign=0.0)
        idl.add_css_class("cp-event-id")
        name_col.append(idl)
        row.append(name_col)

        st_lbl = Gtk.Label(label="")
        st_lbl.add_css_class("cp-event-badge")
        st_lbl.set_valign(Gtk.Align.CENTER)
        row.append(st_lbl)
        event_status_labels[ev_id] = st_lbl

        play_btn = Gtk.Button()
        play_btn.add_css_class("aero7-win7-btn")
        play_btn.add_css_class("cp-play-btn")
        play_btn.set_valign(Gtk.Align.CENTER)
        pbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        pbox.append(Gtk.Image.new_from_icon_name("media-playback-start-symbolic"))
        pbox.append(Gtk.Label(label=t("snd.btn_test")))
        play_btn.set_child(pbox)

        def _on_play(_b: Gtk.Button, eid: str = ev_id) -> None:
            play_sound_event_async(
                active_theme_ref[0],
                eid,
                on_error=lambda code, ev=eid: win._show_notice(
                    t("snd.notice_player_missing")
                    if code == "player_missing"
                    else t("snd.notice_event_missing", ev=ev)
                ),
            )

        play_btn.connect("clicked", _on_play)
        row.append(play_btn)
        ev_frame.append(row)

    _refresh_event_badges()

    act_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    act_row.set_margin_top(10)
    act_row.set_halign(Gtk.Align.END)
    btn_gcc = Gtk.Button(label=t("snd.btn_gnome"))
    btn_gcc.add_css_class("aero7-win7-btn")
    btn_gcc.connect("clicked", lambda _b: win._dispatch_action(("gcc", "sound")))
    act_row.append(btn_gcc)
    pane.append(act_row)


# ---------------------------------------------------------------------------
# Sub-Page 2: Display (Monitors, Text Scaling Factor & Night Light)
# ---------------------------------------------------------------------------

def rebuild_display_page(win: Any) -> None:
    container = win._page_containers["display"]
    _clear_box(container)
    t = win.i18n.t

    dinfo = collect_display_info()
    monitors: list[dict[str, Any]] = dinfo["monitors"]
    iface_gs = load_gsettings_schema("org.gnome.desktop.interface")
    color_gs = load_gsettings_schema("org.gnome.settings-daemon.plugins.color")

    shell, pane = win._make_subpage_shell(
        "display",
        primary_links=[
            (t("app.display"), lambda: None, True),
            (t("app.personalization"), lambda: win.navigate("personalization"), False),
            (t("app.sound"), lambda: win.navigate("sound"), False),
            (t("app.mouse"), lambda: win.navigate("mouse"), False),
            (t("disp.btn_gnome"), lambda: win._dispatch_action(("gcc", "display")), False),
        ],
        see_also_links=[
            (t("app.power"), lambda: win.navigate("power")),
            (t("app.system"), lambda: win.navigate("system")),
        ],
    )
    container.append(shell)

    hdr_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
    title = Gtk.Label(label=t("disp.title"), xalign=0.0)
    title.add_css_class("cp-page-title")
    title.set_hexpand(True)
    hdr_row.append(title)

    sess_pill = Gtk.Label(
        label=t("disp.session_fmt", session=dinfo["session"], count=len(monitors))
    )
    sess_pill.add_css_class("cp-meta-pill")
    sess_pill.set_valign(Gtk.Align.CENTER)
    hdr_row.append(sess_pill)
    pane.append(hdr_row)

    sub = Gtk.Label(label=t("disp.subtitle"), xalign=0.0)
    sub.add_css_class("cp-page-subtitle")
    sub.set_wrap(True)
    pane.append(sub)

    # Section 1: Monitor Layout Preview & Per-Monitor Specs
    pane.append(win._make_section_header(t("disp.sec_monitors")))

    pane.append(make_monitor_topology_widget(monitors))

    frac_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    frac_pill = Gtk.Label(
        label=t("disp.fractional_on") if dinfo["fractional"] else t("disp.fractional_off")
    )
    frac_pill.add_css_class("cp-status-pill")
    frac_pill.add_css_class("online" if dinfo["fractional"] else "offline")
    frac_row.append(frac_pill)
    pane.append(frac_row)

    if not monitors:
        empty = Gtk.Label(label=t("disp.no_monitors"), xalign=0.0)
        empty.add_css_class("cp-page-subtitle")
        pane.append(empty)
    else:
        for mon in monitors:
            mcard = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            mcard.add_css_class("cp-card")

            mhead = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            mhead.append(make_color_icon("preferences-desktop-wallpaper", 24, "cp-cat-icon"))
            mtitle = Gtk.Label(
                label=f"{mon['index']}. {mon['title']}  ({mon['connector']})",
                xalign=0.0,
            )
            mtitle.add_css_class("cp-field-val-strong")
            mtitle.set_hexpand(True)
            mhead.append(mtitle)
            if mon["primary"]:
                pb = Gtk.Label(label=t("disp.primary_badge"))
                pb.add_css_class("cp-admin-badge")
                mhead.append(pb)
            mcard.append(mhead)

            if abs(mon["scale"] - 1.0) > 0.01:
                res_str = t(
                    "disp.logical_fmt",
                    phys_w=mon["phys_w"],
                    phys_h=mon["phys_h"],
                    log_w=mon["log_w"],
                    log_h=mon["log_h"],
                )
            else:
                res_str = f"{mon['phys_w']} × {mon['phys_h']}"
            mcard.append(win._make_kv_row(t("disp.resolution"), res_str, strong=True))
            mcard.append(win._make_kv_row(t("disp.scale"), f"{int(round(mon['scale'] * 100))}%"))
            ref_str = f"{mon['refresh_hz']:.2f} Hz" if mon["refresh_hz"] > 0 else t("disp.unknown")
            mcard.append(win._make_kv_row(t("disp.refresh"), ref_str))
            mcard.append(win._make_kv_row(t("disp.position"), f"({mon['x']}, {mon['y']})"))
            if mon["diag_in"] > 0:
                mcard.append(
                    win._make_kv_row(
                        t("disp.physical"),
                        f"{mon['diag_in']}\"  ({mon['w_mm']} × {mon['h_mm']} mm)",
                    )
                )
            pane.append(mcard)

    # Section 2: GNOME Text Scaling Factor
    pane.append(win._make_section_header(t("disp.sec_scaling")))

    has_iface = _schema_has_key(iface_gs, "text-scaling-factor")
    cur_scale = 1.0
    if has_iface and iface_gs is not None:
        try:
            cur_scale = float(iface_gs.get_double("text-scaling-factor"))
        except Exception:
            cur_scale = 1.0
    cur_scale = max(0.75, min(2.0, round(cur_scale, 2)))

    radio_cards: dict[float, tuple[Gtk.Box, Gtk.CheckButton]] = {}
    group_leader: Gtk.CheckButton | None = None

    preview_lbl = Gtk.Label(xalign=0.0)
    preview_lbl.set_wrap(True)

    def _update_preview(factor: float) -> None:
        attrs = Pango.AttrList()
        attrs.insert(Pango.attr_scale_new(factor))
        preview_lbl.set_attributes(attrs)
        preview_lbl.set_text(t("disp.scale_preview_sample"))

    scale_slider = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0.75, 2.00, 0.05)
    scale_slider.add_css_class("cp-slider")
    scale_slider.set_draw_value(False)
    scale_slider.set_digits(2)
    scale_slider.set_hexpand(True)
    scale_slider.set_value(cur_scale)
    scale_slider.set_sensitive(has_iface)

    scale_val_lbl = Gtk.Label(label=f"{int(round(cur_scale * 100))}%", xalign=1.0)
    scale_val_lbl.add_css_class("cp-slider-val")

    def _apply_text_scale(factor: float, from_slider: bool = False) -> None:
        clamped = max(0.75, min(2.0, round(factor, 2)))
        prev = win._syncing
        win._syncing = True
        try:
            scale_val_lbl.set_text(f"{int(round(clamped * 100))}%")
            if not from_slider:
                scale_slider.set_value(clamped)
            for pf, (card_box, rad) in radio_cards.items():
                matched = abs(clamped - pf) < 0.02
                if matched:
                    card_box.add_css_class("active-plan")
                    rad.set_active(True)
                else:
                    card_box.remove_css_class("active-plan")
            _update_preview(clamped)
        finally:
            win._syncing = prev

        if has_iface and iface_gs is not None:
            try:
                iface_gs.set_double("text-scaling-factor", clamped)
            except Exception:
                pass

    for preset_val, title_key, desc_key in TEXT_SCALE_PRESETS:
        pcard = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        pcard.add_css_class("cp-power-card")
        is_match = abs(cur_scale - preset_val) < 0.02
        if is_match:
            pcard.add_css_class("active-plan")

        rad = Gtk.CheckButton(label=t(title_key))
        rad.add_css_class("cp-radio")
        if group_leader is None:
            group_leader = rad
        else:
            rad.set_group(group_leader)
        rad.set_active(is_match)
        rad.set_sensitive(has_iface)

        def _on_preset_toggled(btn: Gtk.CheckButton, pv: float = preset_val) -> None:
            if win._syncing or not btn.get_active():
                return
            _apply_text_scale(pv, from_slider=False)

        rad.connect("toggled", _on_preset_toggled)
        pcard.append(rad)

        pdesc = Gtk.Label(label=t(desc_key), xalign=0.0)
        pdesc.add_css_class("cp-page-subtitle")
        pdesc.set_wrap(True)
        pdesc.set_margin_start(22)
        pcard.append(pdesc)

        radio_cards[preset_val] = (pcard, rad)
        pane.append(pcard)

    # Fine-tune slider + Live Preview card
    tune_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    tune_card.add_css_class("cp-card")
    pane.append(tune_card)

    srow = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
    slbl = Gtk.Label(label=t("disp.scale_custom_label"), xalign=0.0)
    slbl.add_css_class("cp-field-key")
    srow.append(slbl)
    srow.append(scale_slider)
    srow.append(scale_val_lbl)

    btn_reset_sc = Gtk.Button(label=t("disp.scale_reset"))
    btn_reset_sc.add_css_class("aero7-win7-btn")
    btn_reset_sc.set_sensitive(has_iface)
    btn_reset_sc.connect("clicked", lambda _b: _apply_text_scale(1.0, from_slider=False))
    srow.append(btn_reset_sc)
    tune_card.append(srow)

    def _on_scale_slider(sc: Gtk.Scale) -> None:
        if win._syncing:
            return
        _apply_text_scale(sc.get_value(), from_slider=True)

    scale_slider.connect("value-changed", _on_scale_slider)

    prev_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    prev_box.add_css_class("cp-text-preview-box")
    pt = Gtk.Label(label=t("disp.scale_preview_title"), xalign=0.0)
    pt.add_css_class("cp-page-subtitle")
    prev_box.append(pt)
    prev_box.append(preview_lbl)
    tune_card.append(prev_box)
    _update_preview(cur_scale)

    # Section 3: Night Light (org.gnome.settings-daemon.plugins.color)
    pane.append(win._make_section_header(t("disp.sec_nightlight")))

    has_nl = _schema_has_key(color_gs, "night-light-enabled")
    if not has_nl:
        nl_warn = Gtk.Label(label=t("disp.nl_unavailable"), xalign=0.0)
        nl_warn.add_css_class("cp-notice-bar")
        nl_warn.set_wrap(True)
        pane.append(nl_warn)

    nl_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    nl_card.add_css_class("cp-card")
    pane.append(nl_card)

    nl_enabled = False
    nl_temp = 3700
    nl_auto = True
    if has_nl and color_gs is not None:
        try:
            nl_enabled = bool(color_gs.get_boolean("night-light-enabled"))
        except Exception:
            pass
        if _schema_has_key(color_gs, "night-light-temperature"):
            try:
                nl_temp = int(color_gs.get_uint("night-light-temperature"))
            except Exception:
                nl_temp = 3700
        if _schema_has_key(color_gs, "night-light-schedule-automatic"):
            try:
                nl_auto = bool(color_gs.get_boolean("night-light-schedule-automatic"))
            except Exception:
                nl_auto = True
    nl_temp = max(1700, min(6500, nl_temp))

    nl_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
    nl_lbl = Gtk.Label(label=t("disp.nl_enable"), xalign=0.0)
    nl_lbl.add_css_class("cp-field-val-strong")
    nl_lbl.set_hexpand(True)
    nl_lbl.set_wrap(True)
    nl_row.append(nl_lbl)

    nl_sw = Gtk.Switch()
    nl_sw.add_css_class("cp-switch")
    nl_sw.set_valign(Gtk.Align.CENTER)
    nl_sw.set_active(nl_enabled)
    nl_sw.set_sensitive(has_nl)
    nl_row.append(nl_sw)
    nl_card.append(nl_row)

    # Temperature slider
    temp_ref = [nl_temp]
    k_swatch = make_kelvin_swatch(lambda: temp_ref[0])

    temp_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
    tlbl = Gtk.Label(label=t("disp.nl_temp"), xalign=0.0)
    tlbl.add_css_class("cp-field-key")
    temp_row.append(tlbl)

    warm_l = Gtk.Label(label=t("disp.nl_warm"))
    warm_l.add_css_class("cp-page-subtitle")
    temp_row.append(warm_l)

    temp_sc = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 1700.0, 6500.0, 100.0)
    temp_sc.add_css_class("cp-slider")
    temp_sc.set_draw_value(False)
    temp_sc.set_digits(0)
    temp_sc.set_hexpand(True)
    temp_sc.set_value(nl_temp)
    temp_sc.set_sensitive(has_nl and _schema_has_key(color_gs, "night-light-temperature"))
    temp_row.append(temp_sc)

    neut_l = Gtk.Label(label=t("disp.nl_neutral"))
    neut_l.add_css_class("cp-page-subtitle")
    temp_row.append(neut_l)

    temp_row.append(k_swatch)
    temp_val = Gtk.Label(label=t("disp.nl_temp_fmt", k=nl_temp), xalign=1.0)
    temp_val.add_css_class("cp-slider-val")
    temp_row.append(temp_val)
    nl_card.append(temp_row)

    def _on_nl_sw(sw: Gtk.Switch, _pspec: Any) -> None:
        if win._syncing or color_gs is None:
            return
        try:
            color_gs.set_boolean("night-light-enabled", sw.get_active())
        except Exception:
            pass

    nl_sw.connect("notify::active", _on_nl_sw)

    def _on_temp_changed(sc: Gtk.Scale) -> None:
        kv = int(round(sc.get_value() / 100.0) * 100)
        temp_ref[0] = kv
        temp_val.set_text(t("disp.nl_temp_fmt", k=kv))
        k_swatch.queue_draw()
        if win._syncing or color_gs is None:
            return
        try:
            color_gs.set_uint("night-light-temperature", kv)
        except Exception:
            pass

    temp_sc.connect("value-changed", _on_temp_changed)

    if _schema_has_key(color_gs, "night-light-schedule-automatic"):
        auto_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        auto_lbl = Gtk.Label(label=t("disp.nl_auto"), xalign=0.0)
        auto_lbl.add_css_class("cp-field-val")
        auto_lbl.set_hexpand(True)
        auto_lbl.set_wrap(True)
        auto_row.append(auto_lbl)
        auto_sw = Gtk.Switch()
        auto_sw.add_css_class("cp-switch")
        auto_sw.set_valign(Gtk.Align.CENTER)
        auto_sw.set_active(nl_auto)
        auto_sw.set_sensitive(has_nl)

        def _on_auto_sw(sw: Gtk.Switch, _pspec: Any) -> None:
            if win._syncing or color_gs is None:
                return
            try:
                color_gs.set_boolean("night-light-schedule-automatic", sw.get_active())
            except Exception:
                pass

        auto_sw.connect("notify::active", _on_auto_sw)
        auto_row.append(auto_sw)
        nl_card.append(auto_row)

    # Section 4: System Display Settings Actions
    pane.append(win._make_section_header(t("disp.sec_actions")))
    act_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
    act_row.set_margin_top(6)

    btn_gcc = Gtk.Button(label=t("disp.btn_gnome"))
    btn_gcc.add_css_class("aero7-win7-btn")
    btn_gcc.add_css_class("primary")
    btn_gcc.connect("clicked", lambda _b: win._dispatch_action(("gcc", "display")))
    act_row.append(btn_gcc)

    btn_pers = Gtk.Button(label=t("disp.btn_personalization"))
    btn_pers.add_css_class("aero7-win7-btn")
    btn_pers.connect("clicked", lambda _b: win.navigate("personalization"))
    act_row.append(btn_pers)
    pane.append(act_row)


# ---------------------------------------------------------------------------
# Sub-Page 3: Mouse & Pointers (Speed, Scroll, Left-Handed, XCursor Preview)
# ---------------------------------------------------------------------------

def rebuild_mouse_page(win: Any) -> None:
    container = win._page_containers["mouse"]
    _clear_box(container)
    t = win.i18n.t

    mouse_gs = load_gsettings_schema("org.gnome.desktop.peripherals.mouse")
    iface_gs = load_gsettings_schema("org.gnome.desktop.interface")
    cursor_themes = discover_cursor_themes()

    shell, pane = win._make_subpage_shell(
        "mouse",
        primary_links=[
            (t("app.mouse"), lambda: None, True),
            (t("app.sound"), lambda: win.navigate("sound"), False),
            (t("app.display"), lambda: win.navigate("display"), False),
            (t("mouse.btn_gnome"), lambda: win._dispatch_action(("gcc", "mouse")), False),
        ],
        see_also_links=[
            (t("app.personalization"), lambda: win.navigate("personalization")),
            (t("app.system"), lambda: win.navigate("system")),
            (t("cat.ease"), lambda: win._dispatch_action(("gcc", "universal-access"))),
        ],
    )
    container.append(shell)

    title = Gtk.Label(label=t("mouse.title"), xalign=0.0)
    title.add_css_class("cp-page-title")
    pane.append(title)

    sub = Gtk.Label(label=t("mouse.subtitle"), xalign=0.0)
    sub.add_css_class("cp-page-subtitle")
    sub.set_wrap(True)
    pane.append(sub)

    has_mgs = mouse_gs is not None
    if not has_mgs:
        warn = Gtk.Label(label=t("mouse.schema_missing"), xalign=0.0)
        warn.add_css_class("cp-notice-bar")
        warn.set_wrap(True)
        pane.append(warn)

    # Read current mouse values
    cur_speed = 0.0
    cur_nat_scroll = False
    cur_left_handed = False
    cur_accel = "default"
    if mouse_gs is not None:
        if _schema_has_key(mouse_gs, "speed"):
            try:
                cur_speed = max(-1.0, min(1.0, float(mouse_gs.get_double("speed"))))
            except Exception:
                pass
        if _schema_has_key(mouse_gs, "natural-scroll"):
            try:
                cur_nat_scroll = bool(mouse_gs.get_boolean("natural-scroll"))
            except Exception:
                pass
        if _schema_has_key(mouse_gs, "left-handed"):
            try:
                cur_left_handed = bool(mouse_gs.get_boolean("left-handed"))
            except Exception:
                pass
        if _schema_has_key(mouse_gs, "accel-profile"):
            try:
                cur_accel = mouse_gs.get_string("accel-profile") or "default"
            except Exception:
                pass

    # Section 1: Pointer Speed & Scrolling
    pane.append(win._make_section_header(t("mouse.sec_motion")))

    motion_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    motion_card.add_css_class("cp-card")
    pane.append(motion_card)

    sp_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
    sp_lbl = Gtk.Label(label=t("mouse.speed_label"), xalign=0.0)
    sp_lbl.add_css_class("cp-field-key")
    sp_row.append(sp_lbl)

    slow_l = Gtk.Label(label=t("mouse.slow"))
    slow_l.add_css_class("cp-page-subtitle")
    sp_row.append(slow_l)

    sp_sc = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, -1.0, 1.0, 0.05)
    sp_sc.add_css_class("cp-slider")
    sp_sc.set_draw_value(False)
    sp_sc.set_digits(2)
    sp_sc.set_hexpand(True)
    sp_sc.set_value(cur_speed)
    sp_sc.set_sensitive(has_mgs and _schema_has_key(mouse_gs, "speed"))
    sp_row.append(sp_sc)

    fast_l = Gtk.Label(label=t("mouse.fast"))
    fast_l.add_css_class("cp-page-subtitle")
    sp_row.append(fast_l)

    sp_val = Gtk.Label(label=f"{cur_speed:+.2f}", xalign=1.0)
    sp_val.add_css_class("cp-slider-val")
    sp_row.append(sp_val)

    sp_reset = Gtk.Button(label=t("mouse.speed_reset"))
    sp_reset.add_css_class("aero7-win7-btn")
    sp_reset.set_sensitive(has_mgs and _schema_has_key(mouse_gs, "speed"))
    sp_reset.connect("clicked", lambda _b: sp_sc.set_value(0.0))
    sp_row.append(sp_reset)
    motion_card.append(sp_row)

    def _on_speed(sc: Gtk.Scale) -> None:
        v = round(sc.get_value(), 2)
        sp_val.set_text(f"{v:+.2f}")
        if win._syncing or mouse_gs is None:
            return
        try:
            mouse_gs.set_double("speed", v)
        except Exception:
            pass

    sp_sc.connect("value-changed", _on_speed)

    # Acceleration profile dropdown (if supported by schema)
    if _schema_has_key(mouse_gs, "accel-profile"):
        ac_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        ac_lbl = Gtk.Label(label=t("mouse.accel_label"), xalign=0.0)
        ac_lbl.add_css_class("cp-field-key")
        ac_row.append(ac_lbl)

        ac_ids = [aid for aid, _k in ACCEL_PROFILES]
        ac_dd = Gtk.DropDown.new_from_strings([t(k) for _aid, k in ACCEL_PROFILES])
        ac_dd.add_css_class("cp-dropdown")
        ac_dd.set_hexpand(True)
        ac_dd.set_selected(ac_ids.index(cur_accel) if cur_accel in ac_ids else 0)

        def _on_accel(drop: Gtk.DropDown, _pspec: Any) -> None:
            if win._syncing or mouse_gs is None:
                return
            idx = drop.get_selected()
            if 0 <= idx < len(ac_ids):
                try:
                    mouse_gs.set_string("accel-profile", ac_ids[idx])
                except Exception:
                    pass

        ac_dd.connect("notify::selected", _on_accel)
        ac_row.append(ac_dd)
        motion_card.append(ac_row)

    # Natural scrolling switch
    ns_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
    ns_lbl = Gtk.Label(label=t("mouse.natural_scroll"), xalign=0.0)
    ns_lbl.add_css_class("cp-field-val")
    ns_lbl.set_hexpand(True)
    ns_lbl.set_wrap(True)
    ns_row.append(ns_lbl)

    ns_sw = Gtk.Switch()
    ns_sw.add_css_class("cp-switch")
    ns_sw.set_valign(Gtk.Align.CENTER)
    ns_sw.set_active(cur_nat_scroll)
    ns_sw.set_sensitive(has_mgs and _schema_has_key(mouse_gs, "natural-scroll"))

    def _on_ns(sw: Gtk.Switch, _pspec: Any) -> None:
        if win._syncing or mouse_gs is None:
            return
        try:
            mouse_gs.set_boolean("natural-scroll", sw.get_active())
        except Exception:
            pass

    ns_sw.connect("notify::active", _on_ns)
    ns_row.append(ns_sw)
    motion_card.append(ns_row)

    # Section 2: Button Configuration (Left-Handed Mode + Live Cairo Mouse Graphic)
    pane.append(win._make_section_header(t("mouse.sec_buttons")))

    btn_card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=18)
    btn_card.add_css_class("cp-card")
    pane.append(btn_card)

    lh_ref = [cur_left_handed]
    mouse_da = make_mouse_diagram_widget(lambda: lh_ref[0])
    btn_card.append(mouse_da)

    btn_info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    btn_info.set_hexpand(True)
    btn_info.set_valign(Gtk.Align.CENTER)
    btn_card.append(btn_info)

    lh_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
    lh_lbl = Gtk.Label(label=t("mouse.left_handed"), xalign=0.0)
    lh_lbl.add_css_class("cp-field-val-strong")
    lh_lbl.set_hexpand(True)
    lh_lbl.set_wrap(True)
    lh_row.append(lh_lbl)

    lh_sw = Gtk.Switch()
    lh_sw.add_css_class("cp-switch")
    lh_sw.set_valign(Gtk.Align.CENTER)
    lh_sw.set_active(cur_left_handed)
    lh_sw.set_sensitive(has_mgs and _schema_has_key(mouse_gs, "left-handed"))
    lh_row.append(lh_sw)
    btn_info.append(lh_row)

    lh_hint = Gtk.Label(label=t("mouse.left_handed_hint"), xalign=0.0)
    lh_hint.add_css_class("cp-page-subtitle")
    lh_hint.set_wrap(True)
    btn_info.append(lh_hint)

    lh_badge = Gtk.Label(
        label=t("mouse.primary_right") if cur_left_handed else t("mouse.primary_left"),
        xalign=0.0,
    )
    lh_badge.add_css_class("cp-admin-badge")
    lh_badge.set_halign(Gtk.Align.START)
    btn_info.append(lh_badge)

    def _on_lh(sw: Gtk.Switch, _pspec: Any) -> None:
        active = sw.get_active()
        lh_ref[0] = active
        lh_badge.set_text(t("mouse.primary_right") if active else t("mouse.primary_left"))
        mouse_da.queue_draw()
        if win._syncing or mouse_gs is None:
            return
        try:
            mouse_gs.set_boolean("left-handed", active)
        except Exception:
            pass

    lh_sw.connect("notify::active", _on_lh)

    # Section 3: Cursor Theme & Size (24 / 32 / 48) + Live Preview
    pane.append(win._make_section_header(t("mouse.sec_cursors")))

    has_cur_gs = _schema_has_key(iface_gs, "cursor-theme") and _schema_has_key(iface_gs, "cursor-size")
    cur_theme = "Aero7-Cursors"
    cur_size = 32
    if has_cur_gs and iface_gs is not None:
        try:
            cur_theme = iface_gs.get_string("cursor-theme") or "Adwaita"
        except Exception:
            cur_theme = "Adwaita"
        try:
            cur_size = int(iface_gs.get_int("cursor-size"))
        except Exception:
            cur_size = 32

    theme_ids = [th["id"] for th in cursor_themes]
    if cur_theme and cur_theme not in theme_ids:
        cursor_themes.append({"id": cur_theme, "label": cur_theme, "path": Path("/nonexistent"), "inherits": []})
        theme_ids.append(cur_theme)
    if not cursor_themes:
        cursor_themes.append({"id": "Adwaita", "label": "Adwaita", "path": Path("/nonexistent"), "inherits": []})
        theme_ids.append("Adwaita")
    themes_by_id = {th["id"]: th for th in cursor_themes}

    cur_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
    cur_card.add_css_class("cp-card")
    pane.append(cur_card)

    state_theme = [cur_theme]
    state_size = [cur_size]

    # Theme dropdown row
    th_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
    th_lbl = Gtk.Label(label=t("mouse.theme_label"), xalign=0.0)
    th_lbl.add_css_class("cp-field-key")
    th_row.append(th_lbl)

    th_labels = [
        f"{th['label']} ({th['id']})" if th["label"].lower() != th["id"].lower() else th["id"]
        for th in cursor_themes
    ]
    th_dd = Gtk.DropDown.new_from_strings(th_labels)
    th_dd.add_css_class("cp-dropdown")
    th_dd.set_hexpand(True)
    th_dd.set_sensitive(has_cur_gs)
    th_dd.set_selected(theme_ids.index(cur_theme) if cur_theme in theme_ids else 0)
    th_row.append(th_dd)

    use_a7_cur: Gtk.Button | None = None
    if "Aero7-Cursors" in theme_ids and has_cur_gs:
        use_a7_cur = Gtk.Button(label=t("mouse.use_aero7"))
        use_a7_cur.add_css_class("aero7-win7-btn")
        use_a7_cur.set_sensitive(cur_theme != "Aero7-Cursors")
        use_a7_cur.connect(
            "clicked",
            lambda _b: th_dd.set_selected(theme_ids.index("Aero7-Cursors")),
        )
        th_row.append(use_a7_cur)
    cur_card.append(th_row)

    # Size selector row (24 / 32 / 48)
    sz_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
    sz_lbl = Gtk.Label(label=t("mouse.size_label"), xalign=0.0)
    sz_lbl.add_css_class("cp-field-key")
    sz_row.append(sz_lbl)

    size_buttons: dict[int, Gtk.Button] = {}
    size_keys = {24: "mouse.size_24", 32: "mouse.size_32", 48: "mouse.size_48"}
    for sz in CURSOR_SIZES:
        b = Gtk.Button(label=t(size_keys[sz]))
        b.add_css_class("cp-size-btn")
        b.set_cursor_from_name("pointer")
        b.set_sensitive(has_cur_gs)
        if cur_size == sz:
            b.add_css_class("selected")
        sz_row.append(b)
        size_buttons[sz] = b

    sz_active_pill = Gtk.Label(label=t("mouse.size_current_fmt", px=cur_size))
    sz_active_pill.add_css_class("cp-meta-pill")
    sz_active_pill.set_valign(Gtk.Align.CENTER)
    sz_row.append(sz_active_pill)
    cur_card.append(sz_row)

    # Section 4: Pointer Scheme Live Preview Strip
    pane.append(win._make_section_header(t("mouse.sec_preview")))

    prev_hint = Gtk.Label(label=t("mouse.preview_hint", px=cur_size), xalign=0.0)
    prev_hint.add_css_class("cp-page-subtitle")
    prev_hint.set_wrap(True)
    pane.append(prev_hint)

    prev_flow = Gtk.FlowBox()
    prev_flow.set_selection_mode(Gtk.SelectionMode.NONE)
    prev_flow.set_homogeneous(True)
    prev_flow.set_min_children_per_line(3)
    prev_flow.set_max_children_per_line(6)
    prev_flow.set_column_spacing(10)
    prev_flow.set_row_spacing(10)
    pane.append(prev_flow)

    preview_areas: list[tuple[str, tuple[str, ...], Gtk.DrawingArea]] = []
    cached_surfaces: dict[str, cairo.ImageSurface | None] = {}

    def _reload_cursor_surfaces() -> None:
        tid = state_theme[0]
        sz = state_size[0]
        cached_surfaces.clear()
        for role, _lkey, aliases, _css_cur in CURSOR_PREVIEW_ROLES:
            cached_surfaces[role] = _resolve_cursor_surface(themes_by_id, tid, aliases, sz)
        prev_hint.set_text(t("mouse.preview_hint", px=sz))
        for _r, _al, da in preview_areas:
            da.queue_draw()

    for role, lkey, aliases, css_cur in CURSOR_PREVIEW_ROLES:
        tile = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        tile.add_css_class("cp-cursor-tile")
        tile.set_cursor_from_name(css_cur)

        da = Gtk.DrawingArea()
        da.set_content_width(64)
        da.set_content_height(60)
        da.set_halign(Gtk.Align.CENTER)
        da.set_valign(Gtk.Align.CENTER)

        def _draw_cur(
            _a: Gtk.DrawingArea,
            cr: cairo.Context,
            w: int,
            h: int,
            r_id: str = role,
        ) -> None:
            # Subtle Win7 ice-blue checkerboard stage so white and dark cursors both pop
            cell = 8
            for yy in range(0, h, cell):
                for xx in range(0, w, cell):
                    even = ((xx // cell) + (yy // cell)) % 2 == 0
                    cr.set_source_rgb(0.95, 0.97, 1.0) if even else cr.set_source_rgb(0.89, 0.93, 0.98)
                    cr.rectangle(xx, yy, cell, cell)
                    cr.fill()

            target_px = float(max(16, min(52, state_size[0])))
            surf = cached_surfaces.get(r_id)
            if surf is not None:
                sw = float(max(1, surf.get_width()))
                sh = float(max(1, surf.get_height()))
                scale = target_px / max(sw, sh)
                dw = sw * scale
                dh = sh * scale
                cr.save()
                cr.translate((w - dw) / 2.0, (h - dh) / 2.0)
                cr.scale(scale, scale)
                cr.set_source_surface(surf, 0, 0)
                cr.paint()
                cr.restore()
            else:
                _draw_fallback_cursor_vector(cr, r_id, w / 2.0, h / 2.0, target_px)

            cr.set_line_width(1.0)
            cr.set_source_rgb(0.76, 0.84, 0.92)
            cr.rectangle(0.5, 0.5, w - 1, h - 1)
            cr.stroke()

        da.set_draw_func(_draw_cur)
        tile.append(da)

        rlbl = Gtk.Label(label=t(lkey))
        rlbl.add_css_class("cp-cursor-label")
        rlbl.set_ellipsize(Pango.EllipsizeMode.END)
        tile.append(rlbl)
        prev_flow.append(tile)
        preview_areas.append((role, aliases, da))

    _reload_cursor_surfaces()

    def _apply_cursor_settings(new_theme: str, new_size: int) -> None:
        state_theme[0] = new_theme
        state_size[0] = new_size
        sz_active_pill.set_text(t("mouse.size_current_fmt", px=new_size))
        for sz, btn in size_buttons.items():
            if sz == new_size:
                btn.add_css_class("selected")
            else:
                btn.remove_css_class("selected")
        if use_a7_cur is not None:
            use_a7_cur.set_sensitive(new_theme != "Aero7-Cursors")
        if has_cur_gs and iface_gs is not None:
            try:
                iface_gs.set_string("cursor-theme", new_theme)
                iface_gs.set_int("cursor-size", new_size)
            except Exception:
                pass
        _reload_cursor_surfaces()
        win._show_notice(t("mouse.notice_theme_set", name=new_theme, px=new_size))

    def _on_theme_dd(drop: Gtk.DropDown, _pspec: Any) -> None:
        if win._syncing:
            return
        idx = drop.get_selected()
        if 0 <= idx < len(theme_ids):
            _apply_cursor_settings(theme_ids[idx], state_size[0])

    th_dd.connect("notify::selected", _on_theme_dd)

    for sz, btn in size_buttons.items():
        btn.connect("clicked", lambda _b, s=sz: _apply_cursor_settings(state_theme[0], s))

    act_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    act_row.set_margin_top(10)
    act_row.set_halign(Gtk.Align.END)
    btn_gcc = Gtk.Button(label=t("mouse.btn_gnome"))
    btn_gcc.add_css_class("aero7-win7-btn")
    btn_gcc.connect("clicked", lambda _b: win._dispatch_action(("gcc", "mouse")))
    act_row.append(btn_gcc)
    pane.append(act_row)


# ---------------------------------------------------------------------------
# Sub-Page 4: Default Programs (gio mime + Aero7 Suite & PotPlayer Linux)
# ---------------------------------------------------------------------------

def rebuild_default_programs_page(win: Any) -> None:
    container = win._page_containers["default_programs"]
    _clear_box(container)
    t = win.i18n.t

    shell, pane = win._make_subpage_shell(
        "default_programs",
        primary_links=[
            (t("app.default_programs"), lambda: None, True),
            (t("app.programs"), lambda: win.navigate("programs"), False),
            (t("nav.refresh"), lambda: rebuild_default_programs_page(win), False),
            (t("defp.btn_gnome"), lambda: win._dispatch_action(("gcc", "default-apps")), False),
        ],
        see_also_links=[
            (t("app.sound"), lambda: win.navigate("sound")),
            (t("app.display"), lambda: win.navigate("display")),
            (t("app.mouse"), lambda: win.navigate("mouse")),
        ],
    )
    container.append(shell)

    title = Gtk.Label(label=t("defp.title"), xalign=0.0)
    title.add_css_class("cp-page-title")
    pane.append(title)

    sub = Gtk.Label(label=t("defp.subtitle"), xalign=0.0)
    sub.add_css_class("cp-page-subtitle")
    sub.set_wrap(True)
    pane.append(sub)

    # Section 1: Category-by-Category Default Application Selectors
    pane.append(win._make_section_header(t("defp.sec_apps")))

    for spec in DEFAULT_APP_CATEGORIES:
        cat_title = t(spec["title_key"])
        default_id, candidates = query_gio_mime(spec["probe_mime"], spec["preferred"])

        card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        card.add_css_class("cp-card")
        card.add_css_class("cp-default-app-card")

        ico = make_color_icon(spec["icon"], 32, "cp-cat-icon", fallback=spec["fallback"])
        ico.set_valign(Gtk.Align.CENTER)
        card.append(ico)

        info_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        info_col.set_hexpand(True)
        info_col.set_valign(Gtk.Align.CENTER)

        top_line = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        clbl = Gtk.Label(label=cat_title, xalign=0.0)
        clbl.add_css_class("cp-field-val-strong")
        top_line.append(clbl)

        mc_pill = Gtk.Label(label=t("defp.mime_count_fmt", n=len(spec["apply_mimes"])))
        mc_pill.add_css_class("cp-meta-pill")
        top_line.append(mc_pill)
        info_col.append(top_line)

        dlbl = Gtk.Label(label=t(spec["desc_key"]), xalign=0.0)
        dlbl.add_css_class("cp-page-subtitle")
        dlbl.set_wrap(True)
        info_col.append(dlbl)

        cur_meta = next((c for c in candidates if c["id"] == default_id), None)
        id_line = Gtk.Label(
            label=default_id if default_id else t("defp.none_set"),
            xalign=0.0,
        )
        id_line.add_css_class("cp-event-id")
        info_col.append(id_line)
        card.append(info_col)

        if candidates:
            labels = [
                f"{c['name']}  [{c['tag']}]" if c["tag"] else c["name"]
                for c in candidates
            ]
            dd = Gtk.DropDown.new_from_strings(labels)
            dd.add_css_class("cp-dropdown")
            dd.set_valign(Gtk.Align.CENTER)
            sel_idx = 0
            if cur_meta is not None:
                sel_idx = candidates.index(cur_meta)
            dd.set_selected(sel_idx)

            def _on_app_selected(
                drop: Gtk.DropDown,
                _pspec: Any,
                cands: list[dict[str, str]] = candidates,
                mimes: tuple[str, ...] = spec["apply_mimes"],
                ctitle: str = cat_title,
                desktop_lbl: Gtk.Label = id_line,
            ) -> None:
                if win._syncing:
                    return
                idx = drop.get_selected()
                if 0 <= idx < len(cands):
                    chosen = cands[idx]
                    desktop_lbl.set_text(chosen["id"])

                    def _apply_worker() -> None:
                        ok, count = apply_gio_mime_default(mimes, chosen["id"])

                        def _done() -> bool:
                            if container.get_root() is None:
                                return False
                            if ok:
                                win._show_notice(
                                    t(
                                        "defp.notice_applied",
                                        category=ctitle,
                                        app=chosen["name"],
                                        n=count,
                                    )
                                )
                            else:
                                win._show_notice(t("defp.notice_failed", category=ctitle))
                            return False

                        GLib.idle_add(_done)

                    threading.Thread(target=_apply_worker, daemon=True).start()

            dd.connect("notify::selected", _on_app_selected)
            card.append(dd)
        else:
            no_lbl = Gtk.Label(label=t("defp.no_candidates"))
            no_lbl.add_css_class("cp-page-subtitle")
            no_lbl.set_valign(Gtk.Align.CENTER)
            card.append(no_lbl)

        pane.append(card)

    # Section 2: Aero7 Suite & PotPlayer Linux Companion Quick Integration
    pane.append(win._make_section_header(t("defp.sec_companions")))

    comp_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    comp_card.add_css_class("cp-card")
    pane.append(comp_card)

    comp_flow = Gtk.FlowBox()
    comp_flow.set_selection_mode(Gtk.SelectionMode.NONE)
    comp_flow.set_homogeneous(True)
    comp_flow.set_min_children_per_line(2)
    comp_flow.set_max_children_per_line(4)
    comp_flow.set_column_spacing(10)
    comp_flow.set_row_spacing(8)
    comp_card.append(comp_flow)

    installed_map: dict[str, bool] = {}
    for did, name_key, _cat_id in AERO7_COMPANIONS:
        is_inst = find_desktop_file(did) is not None
        installed_map[did] = is_inst

        cbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        cbox.add_css_class("cp-companion-chip")
        nl = Gtk.Label(label=t(name_key), xalign=0.0)
        nl.add_css_class("cp-field-val-strong")
        nl.set_ellipsize(Pango.EllipsizeMode.END)
        cbox.append(nl)

        st = Gtk.Label(label=t("defp.status_installed") if is_inst else t("defp.status_not_installed"))
        st.add_css_class("cp-status-pill")
        st.add_css_class("online" if is_inst else "offline")
        st.set_halign(Gtk.Align.START)
        cbox.append(st)
        comp_flow.append(cbox)

    # Action buttons
    act_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
    act_row.set_margin_top(6)

    btn_restore_a7 = Gtk.Button(label=t("defp.btn_restore_aero7"))
    btn_restore_a7.add_css_class("aero7-win7-btn")
    btn_restore_a7.add_css_class("primary")

    def _restore_aero7(_b: Gtk.Button) -> None:
        cat_by_id = {c["id"]: c for c in DEFAULT_APP_CATEGORIES}
        targets = [
            ("org.aero7.Explorer.desktop", cat_by_id["file_manager"]["apply_mimes"]),
            ("org.aero7.Notepad.desktop", cat_by_id["text_editor"]["apply_mimes"]),
            ("org.aero7.PhotoViewer.desktop", cat_by_id["photo_viewer"]["apply_mimes"]),
        ]

        def _worker() -> None:
            cats_done = 0
            for did, mimes in targets:
                if find_desktop_file(did) is not None:
                    ok, _ = apply_gio_mime_default(mimes, did)
                    if ok:
                        cats_done += 1

            def _done() -> bool:
                if container.get_root() is None:
                    return False
                if win.current_page == "default_programs":
                    rebuild_default_programs_page(win)
                if cats_done > 0:
                    win._show_notice(t("defp.notice_aero7_restored", n=cats_done))
                else:
                    win._show_notice(t("defp.notice_aero7_none"))
                return False

            GLib.idle_add(_done)

        threading.Thread(target=_worker, daemon=True).start()

    btn_restore_a7.connect("clicked", _restore_aero7)
    act_row.append(btn_restore_a7)

    has_pot = installed_map.get("org.potplayer.Linux.desktop", False)
    btn_pot = Gtk.Button(label=t("defp.btn_set_potplayer"))
    btn_pot.add_css_class("aero7-win7-btn")
    btn_pot.set_sensitive(has_pot)

    def _set_potplayer(_b: Gtk.Button) -> None:
        if not has_pot:
            win._show_notice(t("defp.notice_potplayer_missing"))
            return
        cat_by_id = {c["id"]: c for c in DEFAULT_APP_CATEGORIES}
        all_media = (
            cat_by_id["video_player"]["apply_mimes"] + cat_by_id["audio_player"]["apply_mimes"]
        )

        def _worker() -> None:
            ok, _ = apply_gio_mime_default(all_media, "org.potplayer.Linux.desktop")

            def _done() -> bool:
                if container.get_root() is None:
                    return False
                if win.current_page == "default_programs":
                    rebuild_default_programs_page(win)
                if ok:
                    win._show_notice(t("defp.notice_potplayer_set"))
                else:
                    win._show_notice(t("defp.notice_failed", category=t("defp.cat.video")))
                return False

            GLib.idle_add(_done)

        threading.Thread(target=_worker, daemon=True).start()

    btn_pot.connect("clicked", _set_potplayer)
    act_row.append(btn_pot)

    btn_gcc = Gtk.Button(label=t("defp.btn_gnome"))
    btn_gcc.add_css_class("aero7-win7-btn")
    btn_gcc.connect("clicked", lambda _b: win._dispatch_action(("gcc", "default-apps")))
    act_row.append(btn_gcc)

    pane.append(act_row)
