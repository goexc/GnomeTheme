"""Bilingual (zh-CN / en) i18n catalog for wgestures-daemon with 100% key parity."""

from __future__ import annotations

from typing import Any

SUPPORTED_LANGUAGES: tuple[str, ...] = ("zh-CN", "en")
DEFAULT_LANGUAGE: str = "zh-CN"

TRANSLATIONS: dict[str, dict[str, str]] = {
    "zh-CN": {
        # App & Status
        "app.name": "WGestures",
        "status.paused": "已暂停",
        "status.resumed": "已恢复",
        "status.recording": "正在录制手势...",
        "status.unrecognized": "未识别手势",
        "status.volume": "音量 {percent}%",
        "status.muted": "已静音",
        "status.unmuted": "已取消静音 ({percent}%)",
        "status.lua_unavailable": "未找到系统 liblua-5.4.so，无法执行 Lua 脚本",
        "status.lua_timeout": "Lua 脚本执行超时（已中止）",
        "status.command_failed": "命令执行失败：{error}",
        # Command type names & descriptions
        "cmd.hotkey.name": "快捷键",
        "cmd.hotkey.desc": "快捷键：{combo}",
        "cmd.send_text.name": "发送文本/按键",
        "cmd.send_text.desc": "发送文本：{preview}",
        "cmd.window_control.name": "窗口控制",
        "cmd.window_control.maximize_restore": "最大化/还原窗口",
        "cmd.window_control.minimize": "最小化窗口",
        "cmd.window_control.close": "关闭窗口",
        "cmd.window_control.toggle_top_most": "切换窗口置顶",
        "cmd.window_control.dock_left": "窗口停靠左侧",
        "cmd.window_control.dock_right": "窗口停靠右侧",
        "cmd.task_switcher.name": "交互式任务切换",
        "cmd.task_switcher.desc": "任务切换（滚轮选择窗口）",
        "cmd.audio_volume.name": "音量控制",
        "cmd.audio_volume.desc": "音量调节（步进 {delta}%）",
        "cmd.web_search.name": "Web 搜索",
        "cmd.web_search.desc": "使用 {engine} 搜索",
        "cmd.goto_url.name": "打开网址",
        "cmd.goto_url.desc": "打开网址：{url}",
        "cmd.open_file.name": "打开文件/应用",
        "cmd.open_file.desc": "打开：{path}",
        "cmd.cmd.name": "运行命令",
        "cmd.cmd.desc": "命令：{summary}",
        "cmd.lua_script.name": "Lua 脚本",
        "cmd.lua_script.desc": "Lua 脚本",
        "cmd.pause.name": "暂停/恢复 WGestures",
        "cmd.pause.desc": "切换 WGestures 暂停状态",
        "cmd.do_nothing.name": "无操作",
        "cmd.do_nothing.desc": "无操作",
        # Default engines
        "engine.bing": "必应",
        "engine.google": "Google",
        "engine.baidu": "百度",
        # Default global gesture names
        "preset.copy": "复制",
        "preset.paste": "粘贴",
        "preset.paste_enter": "粘贴并回车",
        "preset.cut": "剪切",
        "preset.undo": "撤销",
        "preset.backspace": "退格",
        "preset.delete": "删除",
        "preset.enter": "回车",
        "preset.web_search": "Web 搜索",
        "preset.maximize_restore": "最大化/还原",
        "preset.minimize": "最小化",
        "preset.fullscreen": "全屏",
        "preset.close_tab_window": "关闭标签/窗口",
        "preset.quit_app": "退出应用",
        "preset.force_kill": "强制结束进程",
        "preset.toggle_top_most": "窗口置顶",
        "preset.activities": "活动概览/开始",
        "preset.show_desktop": "显示桌面",
        "preset.switch_last_window": "切换上一个窗口",
        "preset.task_switcher_up": "交互式任务切换（上滚）",
        "preset.task_switcher_down": "交互式任务切换（下滚）",
        "preset.next_workspace": "下一个工作区",
        "preset.prev_workspace": "上一个工作区",
        "preset.forward": "前进",
        "preset.back": "后退",
        "preset.address_bar": "地址栏",
        "preset.bookmark": "添加书签",
        "preset.new_tab": "新标签",
        "preset.reopen_tab": "恢复关闭标签",
        "preset.refresh": "刷新",
        "preset.hard_refresh": "强制刷新",
        "preset.scroll_top": "跳到顶部",
        "preset.scroll_bottom": "跳到底部",
        "preset.prev_tab": "上一标签",
        "preset.next_tab": "下一标签",
        "preset.close_tab": "关闭标签",
        "preset.zoom_in": "放大",
        "preset.zoom_out": "缩小",
        "preset.zoom_reset": "重置缩放",
        "preset.mute_toggle": "静音切换",
        "preset.volume_up": "音量增大",
        "preset.volume_down": "音量减小",
        "preset.media_play_pause": "播放/暂停",
        "preset.media_prev": "上一曲",
        "preset.media_next": "下一曲",
        # Per-app preset names
        "preset.app.ptyxis": "终端 (Ptyxis)",
        "preset.app.gnome_terminal": "GNOME 终端",
        "preset.app.nautilus": "文件管理器 (Nautilus)",
        "preset.app.term_copy": "终端复制",
        "preset.app.term_paste": "终端粘贴",
        "preset.app.new_window": "新窗口",
        "preset.app.rename": "重命名",
        # Rub edge comments
        "preset.edge.settings": "设置",
        "preset.edge.lock_screen": "锁屏",
        "preset.edge.system_monitor": "系统监视器",
    },
    "en": {
        # App & Status
        "app.name": "WGestures",
        "status.paused": "Paused",
        "status.resumed": "Resumed",
        "status.recording": "Recording gesture...",
        "status.unrecognized": "Unrecognized gesture",
        "status.volume": "Volume {percent}%",
        "status.muted": "Muted",
        "status.unmuted": "Unmuted ({percent}%)",
        "status.lua_unavailable": "System liblua-5.4.so not found; cannot run Lua script",
        "status.lua_timeout": "Lua script execution timed out (aborted)",
        "status.command_failed": "Command failed: {error}",
        # Command type names & descriptions
        "cmd.hotkey.name": "HotKey",
        "cmd.hotkey.desc": "HotKey: {combo}",
        "cmd.send_text.name": "Send Text / Keys",
        "cmd.send_text.desc": "Send Text: {preview}",
        "cmd.window_control.name": "Window Control",
        "cmd.window_control.maximize_restore": "Maximize / Restore Window",
        "cmd.window_control.minimize": "Minimize Window",
        "cmd.window_control.close": "Close Window",
        "cmd.window_control.toggle_top_most": "Toggle Always on Top",
        "cmd.window_control.dock_left": "Dock Window Left",
        "cmd.window_control.dock_right": "Dock Window Right",
        "cmd.task_switcher.name": "Task Switcher",
        "cmd.task_switcher.desc": "Task Switcher (wheel to select window)",
        "cmd.audio_volume.name": "Audio Volume",
        "cmd.audio_volume.desc": "Volume Control (step {delta}%)",
        "cmd.web_search.name": "Web Search",
        "cmd.web_search.desc": "Search with {engine}",
        "cmd.goto_url.name": "Open URL",
        "cmd.goto_url.desc": "Open URL: {url}",
        "cmd.open_file.name": "Open File / App",
        "cmd.open_file.desc": "Open: {path}",
        "cmd.cmd.name": "Run Command",
        "cmd.cmd.desc": "Command: {summary}",
        "cmd.lua_script.name": "Lua Script",
        "cmd.lua_script.desc": "Lua Script",
        "cmd.pause.name": "Pause / Resume WGestures",
        "cmd.pause.desc": "Toggle WGestures pause state",
        "cmd.do_nothing.name": "Do Nothing",
        "cmd.do_nothing.desc": "Do Nothing",
        # Default engines
        "engine.bing": "Bing",
        "engine.google": "Google",
        "engine.baidu": "Baidu",
        # Default global gesture names
        "preset.copy": "Copy",
        "preset.paste": "Paste",
        "preset.paste_enter": "Paste & Enter",
        "preset.cut": "Cut",
        "preset.undo": "Undo",
        "preset.backspace": "Backspace",
        "preset.delete": "Delete",
        "preset.enter": "Enter",
        "preset.web_search": "Web Search",
        "preset.maximize_restore": "Maximize / Restore",
        "preset.minimize": "Minimize",
        "preset.fullscreen": "Fullscreen",
        "preset.close_tab_window": "Close Tab / Window",
        "preset.quit_app": "Quit Application",
        "preset.force_kill": "Force Kill Process",
        "preset.toggle_top_most": "Always on Top",
        "preset.activities": "Activities Overview",
        "preset.show_desktop": "Show Desktop",
        "preset.switch_last_window": "Switch Last Window",
        "preset.task_switcher_up": "Task Switcher (Wheel Up)",
        "preset.task_switcher_down": "Task Switcher (Wheel Down)",
        "preset.next_workspace": "Next Workspace",
        "preset.prev_workspace": "Previous Workspace",
        "preset.forward": "Forward",
        "preset.back": "Back",
        "preset.address_bar": "Address Bar",
        "preset.bookmark": "Bookmark",
        "preset.new_tab": "New Tab",
        "preset.reopen_tab": "Reopen Closed Tab",
        "preset.refresh": "Refresh",
        "preset.hard_refresh": "Hard Refresh",
        "preset.scroll_top": "Scroll to Top",
        "preset.scroll_bottom": "Scroll to Bottom",
        "preset.prev_tab": "Previous Tab",
        "preset.next_tab": "Next Tab",
        "preset.close_tab": "Close Tab",
        "preset.zoom_in": "Zoom In",
        "preset.zoom_out": "Zoom Out",
        "preset.zoom_reset": "Reset Zoom",
        "preset.mute_toggle": "Toggle Mute",
        "preset.volume_up": "Volume Up",
        "preset.volume_down": "Volume Down",
        "preset.media_play_pause": "Play / Pause",
        "preset.media_prev": "Previous Track",
        "preset.media_next": "Next Track",
        # Per-app preset names
        "preset.app.ptyxis": "Terminal (Ptyxis)",
        "preset.app.gnome_terminal": "GNOME Terminal",
        "preset.app.nautilus": "Files (Nautilus)",
        "preset.app.term_copy": "Terminal Copy",
        "preset.app.term_paste": "Terminal Paste",
        "preset.app.new_window": "New Window",
        "preset.app.rename": "Rename",
        # Rub edge comments
        "preset.edge.settings": "Settings",
        "preset.edge.lock_screen": "Lock Screen",
        "preset.edge.system_monitor": "System Monitor",
    },
}


def normalize_language(lang: str | None) -> str:
    """Normalize a locale string to one of SUPPORTED_LANGUAGES."""
    if not lang:
        return DEFAULT_LANGUAGE
    lowered = lang.strip().lower().replace("_", "-")
    if lowered.startswith("zh"):
        return "zh-CN"
    if lowered.startswith("en"):
        return "en"
    return DEFAULT_LANGUAGE


def tr(key: str, lang: str = DEFAULT_LANGUAGE, **kwargs: Any) -> str:
    """Translate a message key in the requested language with optional format args."""
    norm_lang = normalize_language(lang)
    table = TRANSLATIONS.get(norm_lang, TRANSLATIONS[DEFAULT_LANGUAGE])
    template = table.get(key) or TRANSLATIONS[DEFAULT_LANGUAGE].get(key) or key
    if kwargs:
        try:
            return template.format(**kwargs)
        except (KeyError, ValueError):
            return template
    return template


def verify_key_parity() -> tuple[set[str], set[str]]:
    """Return (missing_in_en, missing_in_zh) sets; both must be empty."""
    zh_keys = set(TRANSLATIONS["zh-CN"].keys())
    en_keys = set(TRANSLATIONS["en"].keys())
    return (zh_keys - en_keys, en_keys - zh_keys)
