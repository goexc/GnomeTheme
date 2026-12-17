#!/usr/bin/env python3
"""
Aero7 Control Panel - Home Page (Category View, Large/Small Icons View, Live Search Results).
"""

from __future__ import annotations

from typing import Any

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Pango", "1.0")

from gi.repository import Gtk, Pango  # noqa: E402

from common.aero7_window import BaseI18n, make_color_icon  # noqa: E402
from ..cp_i18n import ALL_STRINGS, LANGS, TASK_SEARCH_STRINGS  # noqa: E402
from ..backend.system_backend import (  # noqa: E402
    clear_box,
    highlight_search_markup,
)


_HOME_EXTRA_STRINGS: dict[str, dict[str, str]] = {
    "en": {
        "app.timedate": "Date and Time",
        "app.keyboard": "Keyboard",
        "app.folder_options": "Folder Options",
        "cat.hardware.keyboard": "Keyboard repeat and cursor blink speed",
    },
    "zh-CN": {
        "app.timedate": "日期和时间",
        "app.keyboard": "键盘",
        "app.folder_options": "文件夹选项",
        "cat.hardware.keyboard": "键盘重复速度和光标闪烁速度",
    },
    "zh-TW": {
        "app.timedate": "日期和時間",
        "app.keyboard": "鍵盤",
        "app.folder_options": "資料夾選項",
        "cat.hardware.keyboard": "鍵盤重複速率與游標閃爍速率",
    },
    "ja": {
        "app.timedate": "日付と時刻",
        "app.keyboard": "キーボード",
        "app.folder_options": "フォルダー オプション",
        "cat.hardware.keyboard": "キーボードの反復速度とカーソル点滅速度",
    },
    "ko": {
        "app.timedate": "날짜 및 시간",
        "app.keyboard": "키보드",
        "app.folder_options": "폴더 옵션",
        "cat.hardware.keyboard": "키보드 반복 속도 및 커서 깜박임 속도",
    },
}


def _home_extra_t(win: Any) -> Any:
    return BaseI18n(_HOME_EXTRA_STRINGS, getattr(win, "gsettings", None)).t


def _all_5lang_labels(key: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for lg in LANGS:
        val = (
            TASK_SEARCH_STRINGS.get(lg, {}).get(key)
            or ALL_STRINGS.get(lg, {}).get(key)
            or _HOME_EXTRA_STRINGS.get(lg, {}).get(key)
            or TASK_SEARCH_STRINGS["en"].get(key)
            or ALL_STRINGS["en"].get(key)
            or _HOME_EXTRA_STRINGS["en"].get(key)
            or key
        )
        out[lg] = val
    return out


# ---------------------------------------------------------------------------
# Granular Windows 7 Per-Task Verb Search Index (43 Tasks Across All 8 Categories)
# ---------------------------------------------------------------------------

_RAW_TASK_SEARCH_SPECS: tuple[dict[str, Any], ...] = (
    # 1. System and Security
    {
        "id": "power_sleep",
        "category_id": "cat_system",
        "group_id": "power",
        "applet_key": "app.power",
        "icon": "aero7-cp-power",
        "fallback": "preferences-system",
        "applet_action": ("page", "power"),
        "title_key": "ts.power_sleep",
        "action": ("page", "power"),
        "synonyms": "sleep suspend standby idle dim screen power 睡眠 休眠 待机 電源 スリープ 절전",
    },
    {
        "id": "power_plan",
        "category_id": "cat_system",
        "group_id": "power",
        "applet_key": "app.power",
        "icon": "aero7-cp-power",
        "fallback": "preferences-system",
        "applet_action": ("page", "power"),
        "title_key": "ts.power_plan",
        "action": ("page", "power"),
        "synonyms": "power plan battery balanced performance saver energy 电源 计划 电池 节能 性能 電源 プラン 전원",
    },
    {
        "id": "firewall_status",
        "category_id": "cat_system",
        "group_id": "firewall",
        "applet_key": "ts.grp.firewall",
        "icon": "aero7-cp-security",
        "fallback": "security-high",
        "applet_action": ("page", "firewall"),
        "title_key": "ts.firewall_status",
        "action": ("page", "firewall"),
        "synonyms": "firewall firewall.cpl wf.msc ports firewalld ufw allow program security 防火墙 端口 防火牆 ファイアウォール 방화벽",
    },
    {
        "id": "defender_status",
        "category_id": "cat_system",
        "group_id": "action_center",
        "applet_key": "ts.grp.action_center",
        "icon": "aero7-cp-security",
        "fallback": "security-high",
        "applet_action": ("page", "system"),
        "title_key": "ts.defender_status",
        "action": ("page", "system"),
        "synonyms": "defender antivirus malware security action center protection 卫士 杀毒 安全 操作中心 セキュリティ 보안 디펜더",
    },
    {
        "id": "sys_info",
        "category_id": "cat_system",
        "group_id": "system",
        "applet_key": "app.system",
        "icon": "aero7-cp-system",
        "fallback": "computer",
        "applet_action": ("page", "system"),
        "title_key": "ts.sys_info",
        "action": ("page", "system"),
        "synonyms": "system ram memory cpu processor specs os kernel computer 系统 内存 处理器 電腦 システム 시스템",
    },
    {
        "id": "sys_rename",
        "category_id": "cat_system",
        "group_id": "system",
        "applet_key": "app.system",
        "icon": "aero7-cp-system",
        "fallback": "computer",
        "applet_action": ("page", "system"),
        "title_key": "ts.sys_rename",
        "action": ("sysdm_dialog", "computer_name"),
        "synonyms": "rename computer hostname domain workgroup sysdm 计算机名 主机名 コンピューター名 컴퓨터 이름",
    },
    {
        "id": "sys_device_mgr",
        "category_id": "cat_system",
        "group_id": "system",
        "applet_key": "app.system",
        "icon": "aero7-cp-system",
        "fallback": "computer",
        "applet_action": ("devmgmt_dialog", ""),
        "title_key": "ts.sys_device_mgr",
        "action": ("devmgmt_dialog", ""),
        "synonyms": "device devices device manager hardware driver devmgmt devmgmt.msc 设备管理器 驱动 裝置管理員 デバイス マネージャー 장치 관리자",
    },
    {
        "id": "sys_disk_mgmt",
        "category_id": "cat_system",
        "group_id": "admin_tools",
        "applet_key": "ts.grp.admin_tools",
        "icon": "drive-harddisk",
        "fallback": "drive-harddisk",
        "applet_action": ("diskmgmt_dialog", ""),
        "title_key": "ts.sys_disk_mgmt",
        "action": ("diskmgmt_dialog", ""),
        "synonyms": "disk disks disk management diskmgmt diskmgmt.msc partition partitions format volume storage drive hard drive 磁盘管理 分区 硬盘 磁碟管理 磁碟分割 ディスクの管理 パーティション 디스크 관리 파티션",
    },
    {
        "id": "sys_advanced",
        "category_id": "cat_system",
        "group_id": "system",
        "applet_key": "app.system",
        "icon": "aero7-cp-system",
        "fallback": "computer",
        "applet_action": ("page", "system"),
        "title_key": "ts.sys_advanced",
        "action": ("sysdm_dialog", "advanced"),
        "synonyms": "advanced system environment variables virtual memory swap performance 高级系统设置 环境变量 進階 詳細設定 고급",
    },
    {
        "id": "sys_backup_restore",
        "category_id": "cat_system",
        "group_id": "backup",
        "applet_key": "ts.grp.backup",
        "icon": "aero7-cp-security",
        "fallback": "drive-harddisk",
        "applet_action": ("sysdm_dialog", "protection"),
        "title_key": "ts.sys_backup_restore",
        "action": ("sysdm_dialog", "protection"),
        "synonyms": "backup restore recovery snapshot system protection 备份 还原 恢复 系統保護 バックアップ 復元 백업 복원",
    },
    {
        "id": "sys_remote",
        "category_id": "cat_system",
        "group_id": "system",
        "applet_key": "app.system",
        "icon": "aero7-cp-system",
        "fallback": "computer",
        "applet_action": ("page", "system"),
        "title_key": "ts.sys_remote",
        "action": ("sysdm_dialog", "remote"),
        "synonyms": "remote desktop rdp ssh remote access 远程 远程桌面 遠端 リモート 원격",
    },
    {
        "id": "sys_update",
        "category_id": "cat_system",
        "group_id": "update",
        "applet_key": "ts.grp.update",
        "icon": "aero7-cp-security",
        "fallback": "system-software-update",
        "applet_action": ("page", "programs"),
        "title_key": "ts.sys_update",
        "action": ("page", "programs"),
        "synonyms": "update updates windows update upgrade patch dnf 更新 升级 補丁 アップデート 업데이트",
    },
    {
        "id": "sys_taskmgr",
        "category_id": "cat_system",
        "group_id": "taskmgr",
        "applet_key": "app.taskmgr",
        "icon": "utilities-system-monitor",
        "fallback": "preferences-system",
        "applet_action": ("app", "taskmgr"),
        "title_key": "ts.sys_taskmgr",
        "action": ("app", "taskmgr"),
        "synonyms": "task manager process processes cpu memory kill monitor 任务管理器 进程 工作管理員 タスク マネージャー 작업 관리자",
    },
    # 2. Network and Internet
    {
        "id": "net_status",
        "category_id": "cat_network",
        "group_id": "network",
        "applet_key": "app.network",
        "icon": "aero7-cp-network",
        "fallback": "network-workgroup",
        "applet_action": ("page", "network"),
        "title_key": "ts.net_status",
        "action": ("page", "network"),
        "synonyms": "network internet ethernet status ip mac adapter sharing 网络 互联网 状态 網路 ネットワーク 네트워크",
    },
    {
        "id": "net_wifi",
        "category_id": "cat_network",
        "group_id": "network",
        "applet_key": "app.network",
        "icon": "aero7-cp-network",
        "fallback": "network-wireless",
        "applet_action": ("page", "network"),
        "title_key": "ts.net_wifi",
        "action": ("gcc", "wifi"),
        "synonyms": "wifi wi-fi wireless wlan ssid hotspot 无线 无线网络 無線 ワイヤレス 와이파이 무선",
    },
    {
        "id": "net_vpn",
        "category_id": "cat_network",
        "group_id": "network",
        "applet_key": "app.network",
        "icon": "aero7-cp-network",
        "fallback": "network-vpn",
        "applet_action": ("page", "network"),
        "title_key": "ts.net_vpn",
        "action": ("gcc", "network"),
        "synonyms": "vpn virtual private network wireguard openvpn dial-up tunnel 虚拟专用网络 連線 接続 연결",
    },
    {
        "id": "net_proxy",
        "category_id": "cat_network",
        "group_id": "network",
        "applet_key": "app.network",
        "icon": "aero7-cp-network",
        "fallback": "network-workgroup",
        "applet_action": ("page", "network"),
        "title_key": "ts.net_proxy",
        "action": ("gcc", "network"),
        "synonyms": "proxy http socks internet options pac 代理 代理服务器 代理伺服器 プロキシ 프록시",
    },
    # 3. Hardware and Sound
    {
        "id": "hw_mouse_pointer",
        "category_id": "cat_hardware",
        "group_id": "mouse",
        "applet_key": "app.mouse",
        "icon": "aero7-cp-mouse",
        "fallback": "input-mouse",
        "applet_action": ("page", "mouse"),
        "title_key": "ts.hw_mouse_pointer",
        "action": ("mouse_dialog", "pointers"),
        "synonyms": "cursor pointer mouse aero cursor scheme main.cpl 鼠标 指针 光标 滑鼠 指標 マウス ポインター カーソル 마우스 포인터 커서",
    },
    {
        "id": "hw_mouse_speed",
        "category_id": "cat_hardware",
        "group_id": "mouse",
        "applet_key": "app.mouse",
        "icon": "aero7-cp-mouse",
        "fallback": "input-mouse",
        "applet_action": ("page", "mouse"),
        "title_key": "ts.hw_mouse_speed",
        "action": ("page", "mouse"),
        "synonyms": "mouse speed wheel scroll double click left handed touchpad buttons 鼠标 速度 滚轮 双击 左手 滑鼠 マウス 마우스",
    },
    {
        "id": "hw_display_res",
        "category_id": "cat_hardware",
        "group_id": "display",
        "applet_key": "app.display",
        "icon": "aero7-cp-display",
        "fallback": "preferences-desktop-display",
        "applet_action": ("page", "display"),
        "title_key": "ts.hw_display_res",
        "action": ("page", "display"),
        "synonyms": "resolution screen monitor display refresh rate hdmi 分辨率 屏幕 显示器 解析度 解像度 画面 해상도 디스플레이",
    },
    {
        "id": "hw_display_dpi",
        "category_id": "cat_hardware",
        "group_id": "display",
        "applet_key": "app.display",
        "icon": "aero7-cp-display",
        "fallback": "preferences-desktop-display",
        "applet_action": ("page", "display"),
        "title_key": "ts.hw_display_dpi",
        "action": ("page", "display"),
        "synonyms": "dpi scale scaling text size larger smaller night light display 缩放 文字大小 夜间模式 縮放 スケーリング 배율 텍스트 크기",
    },
    {
        "id": "hw_sound_volume",
        "category_id": "cat_hardware",
        "group_id": "sound",
        "applet_key": "app.sound",
        "icon": "aero7-cp-sound",
        "fallback": "audio-x-generic",
        "applet_action": ("sound_dialog", "playback"),
        "title_key": "ts.hw_sound_volume",
        "action": ("sound_dialog", "playback"),
        "synonyms": "sound volume audio speaker mute microphone playback recording pipewire mmsys 声音 音量 静音 扬声器 麦克风 音效 サウンド 音量 소리 볼륨",
    },
    {
        "id": "hw_sound_scheme",
        "category_id": "cat_hardware",
        "group_id": "sound",
        "applet_key": "app.sound",
        "icon": "aero7-cp-sound",
        "fallback": "audio-x-generic",
        "applet_action": ("sound_dialog", "sounds"),
        "title_key": "ts.hw_sound_scheme",
        "action": ("sound_dialog", "sounds"),
        "synonyms": "sound scheme system sounds event chime notification aero7-sounds 声音方案 提示音 音效 サウンド 構成 소리 구성표",
    },
    {
        "id": "hw_keyboard",
        "category_id": "cat_hardware",
        "group_id": "keyboard",
        "applet_key": "app.keyboard",
        "icon": "input-keyboard",
        "fallback": "input-keyboard",
        "applet_action": ("keyboard_dialog", "speed"),
        "title_key": "ts.hw_keyboard",
        "action": ("keyboard_dialog", "speed"),
        "synonyms": "keyboard repeat delay rate cursor blink typing 键盘 重复 光标 闪烁 鍵盤 キーボード カーソル 키보드 커서",
    },
    {
        "id": "hw_printers",
        "category_id": "cat_hardware",
        "group_id": "printers",
        "applet_key": "app.printers",
        "icon": "aero7-cp-printers",
        "fallback": "printer",
        "applet_action": ("gcc", "printers"),
        "title_key": "ts.hw_printers",
        "action": ("gcc", "printers"),
        "synonyms": "printer printers scanner print devices 打印机 扫描仪 印表機 プリンター 프린터",
    },
    {
        "id": "hw_bluetooth",
        "category_id": "cat_hardware",
        "group_id": "bluetooth",
        "applet_key": "app.bluetooth",
        "icon": "aero7-cp-bluetooth",
        "fallback": "bluetooth",
        "applet_action": ("gcc", "bluetooth"),
        "title_key": "ts.hw_bluetooth",
        "action": ("gcc", "bluetooth"),
        "synonyms": "bluetooth wireless headphones pair devices 蓝牙 藍牙 ブルートゥース 블루투스",
    },
    # 4. Programs
    {
        "id": "prog_uninstall",
        "category_id": "cat_programs",
        "group_id": "programs",
        "applet_key": "app.programs",
        "icon": "aero7-cp-programs",
        "fallback": "system-software-install",
        "applet_action": ("page", "programs"),
        "title_key": "ts.prog_uninstall",
        "action": ("page", "programs"),
        "synonyms": "program programs uninstall remove software rpm flatpak packages appwiz 程序 卸载 软件 刪除 程式集 プログラム アンインストール 프로그램 제거",
    },
    {
        "id": "prog_defaults",
        "category_id": "cat_programs",
        "group_id": "default_programs",
        "applet_key": "app.default_programs",
        "icon": "aero7-cp-defaults",
        "fallback": "system-software-install",
        "applet_action": ("page", "default_programs"),
        "title_key": "ts.prog_defaults",
        "action": ("page", "default_programs"),
        "synonyms": "default default programs file association mime open with browser player potplayer 默认程序 文件关联 預設程式 既定のプログラム 関連付け 기본 프로그램 연결",
    },
    {
        "id": "prog_gadgets",
        "category_id": "cat_programs",
        "group_id": "gadgets",
        "applet_key": "app.gadgets",
        "icon": "aero7-gadgets",
        "fallback": "preferences-desktop-wallpaper",
        "applet_action": ("app", "gadgets"),
        "title_key": "ts.prog_gadgets",
        "action": ("app", "gadgets"),
        "synonyms": "gadget gadgets desktop widgets clock cpu meter 桌面小工具 小工具 ガジェット 가젯",
    },
    # 5. User Accounts and Family Safety
    {
        "id": "user_account",
        "category_id": "cat_users",
        "group_id": "users",
        "applet_key": "app.users",
        "icon": "aero7-cp-users",
        "fallback": "system-users",
        "applet_action": ("page", "users"),
        "title_key": "ts.user_account",
        "action": ("page", "users"),
        "synonyms": "user users account accounts profile admin administrator group 用户 账户 管理员 使用者 帳戶 ユーザー アカウント 사용자 계정",
    },
    {
        "id": "user_password",
        "category_id": "cat_users",
        "group_id": "users",
        "applet_key": "app.users",
        "icon": "aero7-cp-users",
        "fallback": "system-users",
        "applet_action": ("page", "users"),
        "title_key": "ts.user_password",
        "action": ("page", "users"),
        "synonyms": "password passphrase login credentials account 密码 登录 密碼 パスワード 암호 비밀번호",
    },
    {
        "id": "user_picture",
        "category_id": "cat_users",
        "group_id": "users",
        "applet_key": "app.users",
        "icon": "aero7-cp-users",
        "fallback": "system-users",
        "applet_action": ("page", "users"),
        "title_key": "ts.user_picture",
        "action": ("page", "change_picture"),
        "synonyms": "account picture avatar portrait photo face icon user 头像 账户图片 頭像 アバター 계정 사진",
    },
    {
        "id": "user_uac",
        "category_id": "cat_users",
        "group_id": "users",
        "applet_key": "app.users",
        "icon": "aero7-cp-privacy",
        "fallback": "dialog-password",
        "applet_action": ("gcc", "privacy"),
        "title_key": "ts.user_uac",
        "action": ("gcc", "privacy"),
        "synonyms": "uac user account control elevation sudo admin privacy lock screen 用户账户控制 隐私 權限 ユーザー アカウント制御 プライバシー 사용자 계정 컨트롤 개인 정보",
    },
    # 6. Appearance and Personalization (ADR-0001: zero screensaver)
    {
        "id": "app_theme",
        "category_id": "cat_appearance",
        "group_id": "personalization",
        "applet_key": "app.personalization",
        "icon": "aero7-cp-personalization",
        "fallback": "preferences-desktop-wallpaper",
        "applet_action": ("page", "personalization"),
        "title_key": "ts.app_theme",
        "action": ("page", "personalization"),
        "synonyms": "theme themes aero personalization appearance visual style 主题 个性化 外观 佈景主題 テーマ 個人設定 테마 개인 설정",
    },
    {
        "id": "app_wallpaper",
        "category_id": "cat_appearance",
        "group_id": "personalization",
        "applet_key": "app.personalization",
        "icon": "aero7-cp-personalization",
        "fallback": "preferences-desktop-wallpaper",
        "applet_action": ("page", "personalization"),
        "title_key": "ts.app_wallpaper",
        "action": ("page", "desktop_background"),
        "synonyms": "wallpaper desktop background slideshow picture image 壁纸 桌面背景 幻灯片 桌布 壁紙 背景 スライドショー 배경 무늬 바탕 화면",
    },
    {
        "id": "app_window_color",
        "category_id": "cat_appearance",
        "group_id": "personalization",
        "applet_key": "app.personalization",
        "icon": "aero7-cp-personalization",
        "fallback": "preferences-desktop-wallpaper",
        "applet_action": ("page", "personalization"),
        "title_key": "ts.app_window_color",
        "action": ("page", "window_color"),
        "synonyms": "color window color glass tint transparency blur opacity hue saturation 颜色 窗口颜色 玻璃 透明度 色彩 色 透明 색 창 색 유리",
    },
    {
        "id": "app_fonts",
        "category_id": "cat_appearance",
        "group_id": "fonts",
        "applet_key": "app.fonts",
        "icon": "aero7-cp-fonts",
        "fallback": "preferences-desktop-font",
        "applet_action": ("page", "fonts"),
        "title_key": "ts.app_fonts",
        "action": ("page", "fonts"),
        "synonyms": "font fonts typeface cleartype segoe hinting antialiasing 字体 字型 抗锯齿 フォント 글꼴",
    },
    {
        "id": "app_deskicons",
        "category_id": "cat_appearance",
        "group_id": "personalization",
        "applet_key": "app.personalization",
        "icon": "aero7-cp-personalization",
        "fallback": "user-desktop",
        "applet_action": ("page", "personalization"),
        "title_key": "ts.app_deskicons",
        "action": ("deskicons_dialog", ""),
        "synonyms": "desktop icons computer recycle bin network user files 桌面图标 回收站 桌面圖示 デスクトップ アイコン 바탕 화면 아이콘",
    },
    {
        "id": "app_folder_opts",
        "category_id": "cat_appearance",
        "group_id": "folder_options",
        "applet_key": "app.folder_options",
        "icon": "folder",
        "fallback": "folder",
        "applet_action": ("folder_options", ""),
        "title_key": "ts.app_folder_opts",
        "action": ("folder_options", ""),
        "synonyms": "folder folder options hidden files extensions single click explorer search 文件夹选项 隐藏文件 扩展名 資料夾選項 フォルダー オプション 폴더 옵션",
    },
    {
        "id": "app_taskbar",
        "category_id": "cat_appearance",
        "group_id": "taskbar",
        "applet_key": "pers.sidebar.taskbar_start",
        "icon": "aero7-cp-appearance",
        "fallback": "preferences-desktop-wallpaper",
        "applet_action": ("taskbar_dialog", "taskbar"),
        "title_key": "ts.app_taskbar",
        "action": ("taskbar_dialog", "taskbar"),
        "synonyms": "taskbar superbar auto-hide lock aero peek notification area tray combine 任务栏 自动隐藏 锁定 通知区域 托盘 工作列 タスク バー 작업 표시줄",
    },
    {
        "id": "app_start_menu",
        "category_id": "cat_appearance",
        "group_id": "taskbar",
        "applet_key": "pers.sidebar.taskbar_start",
        "icon": "aero7-cp-appearance",
        "fallback": "preferences-desktop-wallpaper",
        "applet_action": ("taskbar_dialog", "start_menu"),
        "title_key": "ts.app_start_menu",
        "action": ("taskbar_dialog", "start_menu"),
        "synonyms": "start menu start jump lists recent power button 开始菜单 開始功能表 スタート メニュー 시작 메뉴",
    },
    # 7. Clock, Language, and Region
    {
        "id": "clk_datetime",
        "category_id": "cat_clock",
        "group_id": "timedate",
        "applet_key": "app.timedate",
        "icon": "aero7-cp-clock",
        "fallback": "preferences-system-time",
        "applet_action": ("timedate_dialog", "datetime"),
        "title_key": "ts.clk_datetime",
        "action": ("timedate_dialog", "datetime"),
        "synonyms": "date time clock timezone time zone ntp additional clocks timedate 日期 时间 时钟 时区 日期和時間 日付 時刻 タイム ゾーン 날짜 시간 시계",
    },
    {
        "id": "clk_region_lang",
        "category_id": "cat_clock",
        "group_id": "region",
        "applet_key": "app.region",
        "icon": "aero7-cp-clock",
        "fallback": "web-browser",
        "applet_action": ("page", "region"),
        "title_key": "ts.clk_region_lang",
        "action": ("page", "region"),
        "synonyms": "language region locale keyboard layout formats intl 语言 区域 地区 格式 語言 地區 言語 地域 언어 국가 지역",
    },
    # 8. Ease of Access
    {
        "id": "ease_a11y",
        "category_id": "cat_ease",
        "group_id": "ease",
        "applet_key": "ts.grp.ease",
        "icon": "aero7-cp-ease",
        "fallback": "preferences-desktop-accessibility",
        "applet_action": ("gcc", "universal-access"),
        "title_key": "ts.ease_a11y",
        "action": ("gcc", "universal-access"),
        "synonyms": "ease of access accessibility high contrast screen reader magnifier universal access 轻松访问 辅助功能 无障碍 高对比度 輕鬆存取 簡単操作 접근성",
    },
)


TASK_SEARCH_CATALOG: tuple[dict[str, Any], ...] = tuple(
    {
        **spec,
        "labels": _all_5lang_labels(spec["title_key"]),
        "applet_labels": _all_5lang_labels(spec["applet_key"]),
    }
    for spec in _RAW_TASK_SEARCH_SPECS
)


def search_control_panel_tasks(
    query: str,
    *,
    lang: str = "en",
    i18n: Any | None = None,
) -> list[dict[str, Any]]:
    """
    Match `query` against `TASK_SEARCH_CATALOG` and return ONLY matching task verbs
    grouped under their green `#006E12` applet/category headings (never dumping
    unrelated sibling tasks).
    """
    tokens = [tok for tok in (query or "").strip().lower().split() if tok]
    if not tokens:
        return []

    eff_lang = lang if lang in LANGS else "en"

    def _resolve_label(entry: dict[str, Any], key_field: str, labels_field: str) -> str:
        if i18n is not None and hasattr(i18n, "t"):
            k = entry[key_field]
            val = i18n.t(k)
            if val and val != k:
                return val
        return entry[labels_field].get(eff_lang) or entry[labels_field]["en"]

    groups: dict[str, dict[str, Any]] = {}
    group_order: list[str] = []

    for entry in TASK_SEARCH_CATALOG:
        task_label = _resolve_label(entry, "title_key", "labels")
        applet_label = _resolve_label(entry, "applet_key", "applet_labels")
        haystack = " ".join(
            (
                task_label,
                entry["labels"].get("en", ""),
                applet_label,
                entry["applet_labels"].get("en", ""),
                entry["synonyms"],
            )
        ).lower()
        if not all(tok in haystack for tok in tokens):
            continue

        gid = entry["group_id"]
        if gid not in groups:
            groups[gid] = {
                "group_id": gid,
                "category_id": entry["category_id"],
                "title": applet_label,
                "icon": entry["icon"],
                "fallback": entry["fallback"],
                "action": entry["applet_action"],
                "tasks": [],
            }
            group_order.append(gid)
        groups[gid]["tasks"].append(
            {
                "id": entry["id"],
                "label": task_label,
                "action": entry["action"],
            }
        )

    return [groups[gid] for gid in group_order]


def category_specs(win: Any) -> list[dict[str, Any]]:
    t = win.i18n.t
    et = _home_extra_t(win)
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
            "keywords": "system security status firewall cpu ram power disk partition task manager 系统 安全 防火墙 电源 磁盘管理 任务管理器",
            "tasks": [
                (t("cat.system.info"), ("page", "system")),
                (t("cat.system.firewall"), ("page", "firewall")),
                (t("cat.system.power"), ("page", "power")),
                (t("cat.system.diskmgmt"), ("diskmgmt_dialog", "")),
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
                (t("cat.hardware.devmgmt"), ("devmgmt_dialog", "")),
                (t("cat.hardware.sound"), ("sound_dialog", "sounds")),
                (t("cat.hardware.display"), ("page", "display")),
                (t("cat.hardware.mouse"), ("page", "mouse")),
                (et("cat.hardware.keyboard"), ("keyboard_dialog", "speed")),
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
                "taskbar start menu superbar notification area tray icons balloon auto-hide lock peek "
                "folder options hidden files extensions single click double click "
                "外观 个性化 玻璃 颜色 透明度 主题 建筑 人物 风景 自然 场景 中国 桌面背景 窗口颜色 桌面图标 壁纸 幻灯片 字体 抗锯齿 微调 小工具 "
                "任务栏 开始菜单 通知区域 托盘图标 气球 自动隐藏 锁定 文件夹选项 隐藏文件 扩展名 "
                "外觀 佈景主題 投影片 字型 工作列 開始功能表 資料夾選項 フォント スライドショー タスクバー スタートメニュー フォルダー オプション 글꼴 슬라이드 작업 표시줄 시작 메뉴 폴더 옵션"
            ),
            "tasks": [
                (t("cat.appearance.theme"), ("page", "personalization")),
                (t("cat.appearance.bg"), ("page", "desktop_background")),
                (t("cat.appearance.fonts"), ("page", "fonts")),
                (t("pers.sidebar.taskbar_start"), ("taskbar_dialog", "taskbar")),
                (et("app.folder_options"), ("folder_options", "")),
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
                (t("cat.clock.time"), ("timedate_dialog", "datetime")),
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


def applet_specs(win: Any) -> list[dict[str, Any]]:
    t = win.i18n.t
    et = _home_extra_t(win)
    return [
        {"id": "system", "title": t("app.system"), "icon": "aero7-cp-system", "fallback": "computer", "action": ("page", "system"), "kw": "system cpu ram os kernel info 系统 信息"},
        {"id": "devmgmt", "title": t("app.devmgmt"), "icon": "aero7-cp-system", "fallback": "computer", "action": ("devmgmt_dialog", ""), "kw": "device manager devmgmt devmgmt.msc hardware driver pci usb 设备管理器 驱动 裝置管理員 デバイス マネージャー 장치 관리자"},
        {"id": "diskmgmt", "title": t("app.diskmgmt"), "icon": "drive-harddisk", "fallback": "drive-harddisk", "action": ("diskmgmt_dialog", ""), "kw": "disk management diskmgmt diskmgmt.msc partition volume drive hard disk 磁盘管理 分区 磁碟管理 ディスクの管理 디스크 관리"},
        {"id": "firewall", "title": t("app.firewall"), "icon": "aero7-cp-security", "fallback": "security-high", "action": ("page", "firewall"), "kw": "windows firewall firewall.cpl wf.msc firewalld ports security 防火墙 端口 防火牆 ファイアウォール 방화벽"},
        {"id": "personalization", "title": t("app.personalization"), "icon": "aero7-cp-personalization", "fallback": "preferences-desktop-wallpaper", "action": ("page", "personalization"), "kw": "personalization aero glass theme color blur wallpaper slideshow custom 外观 个性化 主题 壁纸 幻灯片 佈景主題 スライドショー 테마"},
        {"id": "taskbar", "title": t("pers.sidebar.taskbar_start"), "icon": "aero7-cp-appearance", "fallback": "preferences-desktop-wallpaper", "action": ("taskbar_dialog", "taskbar"), "kw": "taskbar start menu superbar notification area tray icons balloon peek auto-hide lock 任务栏 开始菜单 通知区域 托盘图标 气球 自动隐藏 锁定 工作列 開始功能表 タスクバー スタートメニュー 작업 표시줄 시작 메뉴"},
        {"id": "programs", "title": t("app.programs"), "icon": "aero7-cp-programs", "fallback": "system-software-install", "action": ("page", "programs"), "kw": "programs features rpm flatpak uninstall 程序 软件 卸载"},
        {"id": "network", "title": t("app.network"), "icon": "aero7-cp-network", "fallback": "network-workgroup", "action": ("page", "network"), "kw": "network sharing internet ip mac wifi 网络 共享"},
        {"id": "power", "title": t("app.power"), "icon": "aero7-cp-power", "fallback": "preferences-system", "action": ("page", "power"), "kw": "power battery sleep idle balanced 电源 节能 性能"},
        {"id": "timedate", "title": et("app.timedate"), "icon": "aero7-cp-clock", "fallback": "preferences-system-time", "action": ("timedate_dialog", "datetime"), "kw": "date time clock timezone ntp additional clocks 日期 时间 时钟 时区 附加时钟 日期和時間 日付と時刻 날짜 시간"},
        {"id": "region", "title": t("app.region"), "icon": "aero7-cp-clock", "fallback": "web-browser", "action": ("page", "region"), "kw": "region language clock time timezone 区域 语言 时钟"},
        {"id": "users", "title": t("app.users"), "icon": "aero7-cp-users", "fallback": "system-users", "action": ("page", "users"), "kw": "users account admin password avatar picture face gdm 用户 账户 头像 图片 頭像 アバター 사진"},
        {"id": "fonts", "title": t("app.fonts"), "icon": "aero7-cp-fonts", "fallback": "preferences-desktop-font", "action": ("page", "fonts"), "kw": "fonts typeface family segoe ui selawik consolas noto sans monospace antialiasing hinting cleartype 字体 字体管理 等宽 抗锯齿 微调 字型 フォント 글꼴"},
        {"id": "gadgets", "title": t("app.gadgets"), "icon": "aero7-gadgets", "fallback": "preferences-desktop-wallpaper", "action": ("app", "gadgets"), "kw": "gadgets widgets desktop 桌面小工具"},
        {"id": "taskmgr", "title": t("app.taskmgr"), "icon": "utilities-system-monitor", "fallback": "preferences-system", "action": ("app", "taskmgr"), "kw": "task manager monitor processes cpu 任务管理器"},
        {"id": "explorer", "title": t("app.explorer"), "icon": "system-file-manager", "fallback": "folder", "action": ("app", "explorer"), "kw": "explorer files folder 文件资源管理器"},
        {"id": "folder_options", "title": et("app.folder_options"), "icon": "folder", "fallback": "folder", "action": ("folder_options", ""), "kw": "folder options hidden files extensions explorer view search 文件夹选项 隐藏文件 扩展名 資料夾選項 フォルダー オプション 폴더 옵션"},
        {"id": "sound", "title": t("app.sound"), "icon": "aero7-cp-sound", "fallback": "audio-x-generic", "action": ("sound_dialog", "playback"), "kw": "sound audio volume mute speaker mic pipewire wpctl pactl event scheme aero7-sounds 声音 音量 静音 音效 扬声器 麦克风 音效 サウンド 音量 소리 볼륨"},
        {"id": "display", "title": t("app.display"), "icon": "aero7-cp-display", "fallback": "preferences-desktop-wallpaper", "action": ("page", "display"), "kw": "display monitor screen resolution scale dpi text scaling night light 显示 分辨率 缩放 夜间模式 顯示 解析度 夜燈 ディスプレイ 解像度 夜間モード 디스플레이 해상도 야간 모드"},
        {"id": "mouse", "title": t("app.mouse"), "icon": "aero7-cp-mouse", "fallback": "preferences-system", "action": ("page", "mouse"), "kw": "mouse pointer cursor theme size speed natural scroll left handed keyboard aero7-cursors adwaita 鼠标 指针 光标 速度 自然滚动 左手 键盘 滑鼠 指標 マウス ポインター カーソル 마우스 포인터 커서"},
        {"id": "keyboard", "title": et("app.keyboard"), "icon": "input-keyboard", "fallback": "input-keyboard", "action": ("keyboard_dialog", "speed"), "kw": "keyboard repeat delay rate cursor blink hardware 键盘 重复 延迟 光标 闪烁 鍵盤 キーボード 키보드"},
        {"id": "default_programs", "title": t("app.default_programs"), "icon": "aero7-cp-defaults", "fallback": "system-software-install", "action": ("page", "default_programs"), "kw": "default programs mime file association browser file manager editor photo video audio potplayer explorer notepad 默认程序 文件关联 浏览器 编辑器 图片 视频 音频 預設程式 既定のプログラム 기본 프로그램"},
        {"id": "printers", "title": t("app.printers"), "icon": "aero7-cp-printers", "fallback": "printer", "action": ("gcc", "printers"), "kw": "printer devices scan 打印机 设备"},
        {"id": "bluetooth", "title": t("app.bluetooth"), "icon": "aero7-cp-bluetooth", "fallback": "network-workgroup", "action": ("gcc", "bluetooth"), "kw": "bluetooth wireless devices 蓝牙"},
        {"id": "privacy", "title": t("app.privacy"), "icon": "aero7-cp-privacy", "fallback": "dialog-information", "action": ("gcc", "privacy"), "kw": "privacy security lock screen 隐私 安全"},
    ]


def render_home_content(win: Any) -> None:
    container = win._page_containers["home"]
    clear_box(container)

    sw = Gtk.ScrolledWindow()
    sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    sw.set_hexpand(True)
    sw.set_vexpand(True)
    container.append(sw)

    canvas = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
    canvas.add_css_class("cp-home-canvas")
    if win.search_query:
        canvas.add_css_class("mode-search")
    elif win.view_mode == "category":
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

    if win.search_query:
        heading = Gtk.Label(
            label=win.i18n.t("search.heading", q=win.search_query),
            xalign=0.0,
        )
        heading.add_css_class("cp-home-heading")
        heading.set_hexpand(True)
        header.append(heading)

        clear_btn = win._make_win7_link(
            win.i18n.t("search.back_home"),
            lambda: win._go_home_clear(win.view_mode),
        )
        clear_btn.set_valign(Gtk.Align.CENTER)
        header.append(clear_btn)

        populate_search_results(win, canvas, win.search_query)
        return

    heading = Gtk.Label(label=win.i18n.t("home.heading"), xalign=0.0)
    heading.add_css_class("cp-home-heading")
    heading.set_hexpand(True)
    header.append(heading)

    vb_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=3)
    vb_box.set_valign(Gtk.Align.CENTER)
    vb_lbl = Gtk.Label(label=win.i18n.t("home.view_by"))
    vb_lbl.add_css_class("cp-viewby-label")
    vb_box.append(vb_lbl)

    view_names = {
        "category": win.i18n.t("view.category"),
        "large": win.i18n.t("view.large"),
        "small": win.i18n.t("view.small"),
    }
    vb_btn = Gtk.Button(label=f"{view_names.get(win.view_mode, '')} ▾")
    vb_btn.add_css_class("cp-viewby-btn")
    vb_btn.set_focus_on_click(False)
    vb_btn.set_cursor_from_name("pointer")
    vb_btn.connect("clicked", lambda b: show_viewby_popover(win, b))
    vb_box.append(vb_btn)
    header.append(vb_box)

    if win.view_mode == "category":
        populate_category_grid(win, canvas)
    else:
        populate_applet_flow(win, canvas, small=(win.view_mode == "small"))


def show_viewby_popover(win: Any, btn: Gtk.Button) -> None:
    pop = win._make_win32_menu(btn, min_width=156)
    for mode, key in (("category", "view.category"), ("large", "view.large"), ("small", "view.small")):
        is_cur = win.view_mode == mode
        pop.add_item(
            win.i18n.t(key),
            lambda m=mode: win.navigate("home", view_mode=m, record_history=True),
            checked=is_cur,
            radio=True,
            bold=is_cur,
        )
    pop.popup()


def populate_category_grid(win: Any, parent: Gtk.Box) -> None:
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

    for cat in category_specs(win):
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
        icon_btn.connect("clicked", lambda _b, a=cat["action"]: win._dispatch_action(a))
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
        title_btn.connect("clicked", lambda _b, a=cat["action"]: win._dispatch_action(a))
        text_col.append(title_btn)

        for task_label, task_action in cat["tasks"]:
            tbtn = win._make_win7_link(
                task_label,
                lambda a=task_action: win._dispatch_action(a),
            )
            tbtn.add_css_class("cp-cat-subtask")
            text_col.append(tbtn)

        grid.attach(cell, cat["col"], cat["row"], 1, 1)


def populate_applet_flow(win: Any, parent: Gtk.Box, small: bool = False) -> None:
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
    for ap in applet_specs(win):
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
        btn.connect("clicked", lambda _b, a=ap["action"]: win._dispatch_action(a))
        flow.append(btn)


def populate_search_results(win: Any, parent: Gtk.Box, query: str) -> None:
    lang = getattr(win.i18n, "lang", "en")
    task_groups = search_control_panel_tasks(query, lang=lang, i18n=win.i18n)

    tokens = [tok for tok in query.lower().split() if tok]

    def _matches_text(haystack: str) -> bool:
        hl = haystack.lower()
        return all(tok in hl for tok in tokens)

    matched_task_count = sum(len(grp["tasks"]) for grp in task_groups)
    matched_group_ids = {grp["group_id"] for grp in task_groups}
    applet_matches = [
        ap for ap in applet_specs(win)
        if ap["id"] not in matched_group_ids
        and (_matches_text(ap["title"]) or _matches_text(ap["kw"]))
    ]

    total = matched_task_count + len(applet_matches)
    if total == 0:
        empty = Gtk.Label(label=win.i18n.t("search.empty", q=query), xalign=0.0)
        empty.add_css_class("cp-empty-state")
        empty.set_margin_top(16)
        parent.append(empty)
        return

    cnt = Gtk.Label(label=win.i18n.t("search.count", n=total), xalign=0.0)
    cnt.add_css_class("cp-page-subtitle")
    parent.append(cnt)

    # Authentic Win7 Control Panel search: ONLY matching task verbs grouped under green #006E12 headings
    for idx, grp in enumerate(task_groups):
        if idx > 0:
            div = Gtk.Box()
            div.add_css_class("cp-win7-divider")
            parent.append(div)
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        row.add_css_class("cp-search-group")
        row.set_margin_top(3)
        row.set_margin_bottom(3)
        ic = make_color_icon(grp["icon"], 32, "cp-cat-icon", fallback=grp["fallback"])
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
        tlbl.set_markup(highlight_search_markup(grp["title"], query))
        tb.set_child(tlbl)
        tb.connect("clicked", lambda _b, a=grp["action"]: win._dispatch_action(a))
        col.append(tb)

        for task in grp["tasks"]:
            tlabel = task["label"]
            tact = task["action"]
            lb = win._make_win7_link(
                tlabel,
                lambda a=tact: win._dispatch_action(a),
                markup=highlight_search_markup(tlabel, query),
            )
            lb.add_css_class("cp-cat-subtask")
            col.append(lb)

        row.append(col)
        parent.append(row)

    if applet_matches:
        parent.append(win._make_section_header(win.i18n.t("search.sec_applets")))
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
            btn.connect("clicked", lambda _b, a=ap["action"]: win._dispatch_action(a))
            flow.append(btn)
