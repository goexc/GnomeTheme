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
    tokens = [tok for tok in query.lower().split() if tok]

    def _matches_text(haystack: str) -> bool:
        hl = haystack.lower()
        return all(tok in hl for tok in tokens)

    cat_matches: list[dict[str, Any]] = []
    for cat in category_specs(win):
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
        ap for ap in applet_specs(win)
        if _matches_text(ap["title"]) or _matches_text(ap["kw"])
    ]

    total = len(cat_matches) + len(applet_matches)
    if total == 0:
        empty = Gtk.Label(label=win.i18n.t("search.empty", q=query), xalign=0.0)
        empty.add_css_class("cp-empty-state")
        empty.set_margin_top(16)
        parent.append(empty)
        return

    cnt = Gtk.Label(label=win.i18n.t("search.count", n=total), xalign=0.0)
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
        tb.connect("clicked", lambda _b, a=cat["action"]: win._dispatch_action(a))
        col.append(tb)

        for tlabel, tact in cat["tasks"]:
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
