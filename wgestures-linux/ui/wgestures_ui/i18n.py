"""Bilingual (zh-CN / en) i18n registry with 100% key parity and live hot-reload."""

from __future__ import annotations

import locale
import os
from typing import Callable

SUPPORTED_LANGUAGES = ("zh-CN", "en")

TRANSLATIONS: dict[str, dict[str, str]] = {
    "zh-CN": {
        # App & Window
        "app.name": "WGestures",
        "app.title": "WGestures 设置",
        "app.subtitle": "面向 AlmaLinux 10 GNOME 的开源净室 WGestures 1.8.5.0 复刻版",
        "tab.gestures": "手势",
        "tab.hotzones": "触发角 & 摩擦边",
        "tab.general": "常规",
        "tab.about": "关于",

        # Common buttons / labels
        "common.ok": "确定",
        "common.cancel": "取消",
        "common.close": "关闭",
        "common.add": "添加",
        "common.edit": "编辑",
        "common.remove": "删除",
        "common.delete": "删除",
        "common.duplicate": "复制一份",
        "common.clear": "清除",
        "common.browse": "浏览...",
        "common.test": "测试",
        "common.refresh": "刷新状态",
        "common.more": "更多",
        "common.name": "名称",
        "common.enabled": "已启用",
        "common.disabled": "已禁用",
        "common.unassigned": "无操作",
        "common.none": "无",
        "common.yes": "是",
        "common.no": "否",
        "common.saved": "配置已保存",
        "common.test_ok": "已发送测试执行",
        "common.test_offline": "守护进程未运行，无法测试执行",
        "common.test_failed": "执行失败：{err}",

        # Gestures Tab
        "gestures.global_app": "(全局)",
        "gestures.global_desc": "作用于所有未单独禁用或覆盖的应用程序",
        "gestures.app_add": "+ 添加",
        "gestures.app_edit": "编辑",
        "gestures.app_remove": "- 删除",
        "gestures.app_disabled_badge": "禁用",
        "gestures.disable_for_app": "禁用手势",
        "gestures.inherit_global": "继承全局手势",
        "gestures.add_gesture": "+ 添加手势",
        "gestures.modify_gesture": "修改手势",
        "gestures.delete_gesture": "- 删除",
        "gestures.col_mnemonic": "手势",
        "gestures.col_name": "名称",
        "gestures.col_action": "执行操作",
        "gestures.empty_list": "当前应用暂无手势，点击「+ 添加手势」新建。",
        "gestures.no_selection": "请选择一条手势以配置其执行操作。",
        "gestures.execute_on_modifier": "修饰键立即执行",
        "gestures.execute_on_modifier_tip": "画手势期间按下滚轮或鼠标修饰键时立即触发，无需松开触发键",
        "gestures.action_type": "操作类型",
        "gestures.intent_name": "手势名称",
        "gestures.menu_export": "导出配置 (JSON)...",
        "gestures.menu_import_merge": "导入配置（合并）...",
        "gestures.menu_import_replace": "导入配置（覆盖）...",
        "gestures.menu_restore_defaults": "恢复出厂默认手势...",
        "gestures.export_title": "导出 WGestures 原生 JSON 配置",
        "gestures.import_title": "导入 WGestures 原生 JSON 配置",
        "gestures.export_success": "已导出配置到：{path}",
        "gestures.import_success": "配置导入成功。",
        "gestures.import_error": "导入失败：{err}",
        "gestures.export_error": "导出失败：{err}",
        "gestures.restore_confirm_title": "恢复默认手势？",
        "gestures.restore_confirm_body": "将把全局手势、示例应用规则、触发角与摩擦边恢复为 Linux 出厂默认配置，当前自定义手势将被替换。",
        "gestures.restore_done": "已恢复 Linux 出厂默认手势。",
        "gestures.delete_app_title": "删除应用规则？",
        "gestures.delete_app_body": "确定要删除应用「{name}」及其全部手势规则吗？",

        # HotZones Tab
        "hotzones.enable_corners": "启用触发角",
        "hotzones.enable_edges": "启用摩擦边",
        "hotzones.override_gnome_tl": "接管 GNOME 原生左上角热区",
        "hotzones.override_gnome_tl_tip": "启用后屏蔽 GNOME 左上角活动概览热区，改由 WGestures 触发角响应（关闭扩展时自动还原）",
        "hotzones.diagram_hint": "点击屏幕 4 个角或 4 条边配置对应动作（悬停查看当前绑定）",
        "hotzones.selected_prefix": "当前选中：",
        "hotzones.corner_left_top": "左上角",
        "hotzones.corner_right_top": "右上角",
        "hotzones.corner_left_bottom": "左下角",
        "hotzones.corner_right_bottom": "右下角",
        "hotzones.edge_top": "顶部摩擦边",
        "hotzones.edge_bottom": "底部摩擦边",
        "hotzones.edge_left": "左侧摩擦边",
        "hotzones.edge_right": "右侧摩擦边",
        "hotzones.short_lt": "左上",
        "hotzones.short_rt": "右上",
        "hotzones.short_lb": "左下",
        "hotzones.short_rb": "右下",
        "hotzones.short_top": "上边",
        "hotzones.short_bottom": "下边",
        "hotzones.short_left": "左边",
        "hotzones.short_right": "右边",
        "hotzones.zone_disabled_note": "该类型热区当前未启用，勾选上方开关后生效。",

        # General Tab
        "general.sec_trigger": "触发与识别",
        "general.sec_visual": "视觉外观",
        "general.sec_system": "系统与热键",
        "general.trigger_buttons": "触发按键",
        "general.btn_right": "右键",
        "general.btn_middle": "中键",
        "general.btn_x": "X1 & X2 侧键",
        "general.btn_super": "Win (Super) 键",
        "general.enable_8_dir": "允许 8 方向斜线识别",
        "general.initial_valid_move": "启动死区（像素）",
        "general.effective_move": "有效步长（像素）",
        "general.initial_stay_timeout": "起始停留超时（右键拖拽兼容）",
        "general.stay_timeout": "轨迹中途停留超时",
        "general.perform_normal_on_timeout": "超时后补发普通点击",
        "general.unit_px": "px",
        "general.unit_ms": "ms",
        "general.prefer_cursor_window": "总是作用于指针下方窗口",
        "general.disable_in_fullscreen": "全屏应用时自动禁用",
        "general.show_path": "显示手势轨迹",
        "general.show_command_name": "显示手势名称与状态 HUD",
        "general.fade_out": "结束时播放平滑淡出动画",
        "general.color_main": "主色 / 右键轨迹",
        "general.color_middle": "中键轨迹颜色",
        "general.color_x": "侧键 (X1/X2) 轨迹",
        "general.color_unrecognized": "未识别轨迹颜色",
        "general.reset_colors": "恢复默认配色",
        "general.pick_color_title": "选择轨迹颜色",
        "general.auto_start": "登录时开机自启动",
        "general.tray_icon_visible": "在 GNOME 顶栏显示托盘图标",
        "general.pause_hotkey": "全局暂停快捷键",
        "general.language": "界面语言",
        "general.lang_zh": "简体中文 (zh-CN)",
        "general.lang_en": "English (en)",

        # About Tab
        "about.version": "版本 {version}",
        "about.open_quickstart": "打开快速入门",
        "about.diag_title": "运行架构诊断",
        "about.diag_daemon": "核心守护进程 (org.wgestures.Daemon)",
        "about.diag_inputd": "内核输入代理 (wgestures-inputd)",
        "about.diag_shell": "GNOME Shell 伴生扩展 (ShellBridge)",
        "about.diag_active_app": "当前前台窗口",
        "about.status_running": "运行中",
        "about.status_paused": "已暂停",
        "about.status_connected": "已连接",
        "about.status_offline": "未连接 / 离线",
        "about.offline_hint": "服务离线时仍可完整编辑并保存设置；启动 wgestures-daemon 与 Shell 扩展后自动激活手势。",
        "about.changelog_title": "更新日志与说明",
        "about.changelog_body": (
            "v0.1.0 (2026-12-13)\n"
            "• 面向 AlmaLinux 10（GNOME 47–49 Wayland）的开源净室三层混合架构。\n"
            "• 支持右键 / 中键 / X1 / X2 / Super 键触发、4/8 方向与 7 种修饰键立即执行。\n"
            "• 内置全部 12 类原生命令（含 PipeWire 音量实时 HUD 与嵌入式 Lua 5.4 沙箱）。\n"
            "• 支持跨多屏触发角 & 摩擦边、指针下窗口规则及 100% 中英双语实时热切换。\n"
            "• 遵循原版 WGestures 1.8.5.0 浅色扁平视觉规范，与默认 GNOME 及 Aero7 和平共存。"
        ),

        # 12 Command Types
        "cmd.hotkey": "执行快捷键",
        "cmd.send_text": "发送文本 / 按键序列",
        "cmd.window_control": "窗口控制",
        "cmd.task_switcher": "交互式任务切换器",
        "cmd.audio_volume": "音量调节 / 静音",
        "cmd.web_search": "Web 搜索",
        "cmd.goto_url": "打开网址",
        "cmd.open_file": "打开文件或程序",
        "cmd.cmd": "运行 Shell 命令",
        "cmd.lua_script": "Lua 5.4 脚本",
        "cmd.pause": "暂停 / 恢复 WGestures",
        "cmd.do_nothing": "无操作（忽略手势）",

        # Command Parameter Views
        "cmdview.hotkey_label": "快捷键组合",
        "cmdview.hotkey_prompt": "按下快捷键... (Esc 取消)",
        "cmdview.hotkey_empty": "点击录制快捷键",
        "cmdview.hotkey_quick": "特殊键",
        "cmdview.hotkey_hint": "点击按钮后直接按下组合键；受系统拦截的特殊键（如 Super / Alt+Tab / 媒体键）可通过右侧菜单快速填入。",
        "cmdview.sendtext_label": "发送内容",
        "cmdview.sendtext_hint": "支持 ^ (Ctrl)、+ (Shift)、% (Alt)、{enter}、{tab}、{esc}、{sleep 200} 及任意中文/UTF-8 文本。",
        "cmdview.winop_label": "窗口操作",
        "cmdview.winop_maximize_restore": "最大化 / 还原",
        "cmdview.winop_minimize": "最小化",
        "cmdview.winop_close": "关闭窗口",
        "cmdview.winop_toggle_top_most": "切换窗口置顶",
        "cmdview.winop_dock_left": "左半屏贴靠",
        "cmdview.winop_dock_right": "右半屏贴靠",
        "cmdview.task_switcher_desc": "按住触发键并滚动滚轮可像原生 Alt+Tab 一样连续切换窗口，松开触发键即激活目标窗口。",
        "cmdview.volume_delta": "单次滚轮步进",
        "cmdview.volume_desc": "普通触发时切换系统静音；配合滚轮修饰键（▲/▼）时按设定步进调节 PipeWire 音量并在 HUD 实时显示。",
        "cmdview.web_engine": "搜索引擎",
        "cmdview.web_engine_custom": "自定义",
        "cmdview.web_name": "显示名称",
        "cmdview.web_url": "搜索地址模板",
        "cmdview.web_url_hint": "使用 {0} 作为关键词占位符，例如 https://www.bing.com/search?q={0}",
        "cmdview.web_browser": "指定浏览器（可选）",
        "cmdview.web_browser_placeholder": "留空使用系统默认浏览器",
        "cmdview.url_label": "目标网址",
        "cmdview.url_placeholder": "https://example.com",
        "cmdview.file_label": "文件或程序路径",
        "cmdview.file_placeholder": "/usr/bin/gnome-terminal 或文件路径",
        "cmdview.file_dialog_title": "选择文件或可执行程序",
        "cmdview.cmd_code": "Bash 命令 / 脚本",
        "cmdview.cmd_hint": "首行 # 描述 可自动摘要；内置变量：$WG_PROCID $WG_WINID $WG_STARTPOINT_X/Y $WG_ENDPOINT_X/Y",
        "cmdview.cmd_show_window": "在终端窗口中显示输出",
        "cmdview.cmd_auto_cwd": "自动继承目标窗口工作目录",
        "cmdview.lua_tab_script": "主脚本",
        "cmdview.lua_tab_init": "初始化脚本",
        "cmdview.lua_tab_recognized": "识别时",
        "cmdview.lua_tab_modifier": "修饰键",
        "cmdview.lua_tab_ended": "结束时",
        "cmdview.lua_handle_mods": "启用修饰键生命周期钩子 (on_recognized / on_modifier / on_ended)",
        "cmdview.lua_hint": "全局 API：Context (StartX/Y, EndX/Y, ProcId, WinId, AppId, Title) 与 WG (SendKeys, HotKey, WindowAction, Exec, Get/SetClipboard, ReportStatus, Sleep)；单次执行限时 5s。",
        "cmdview.pause_desc": "立即切换 WGestures 的暂停 / 运行状态（也可通过常规页配置的全局快捷键恢复）。",
        "cmdview.nothing_desc": "吞噬该手势但不执行任何动作；在应用专属规则中可用于屏蔽某条继承自全局的手势。",

        # Summaries
        "summary.hotkey_empty": "(未设置快捷键)",
        "summary.send_text": "发送: {text}",
        "summary.audio_volume": "音量调节 (±{delta}%)",
        "summary.web_search": "搜索: {engine}",
        "summary.goto_url": "网址: {url}",
        "summary.open_file": "打开: {path}",
        "summary.cmd": "命令: {code}",
        "summary.lua": "Lua 脚本",
        "summary.lua_mods": "Lua 脚本 (修饰键)",

        # EditGestureDialog
        "dlg.gesture_add_title": "添加手势",
        "dlg.gesture_edit_title": "修改手势",
        "dlg.gesture_live_status": "实时录制已开启：在屏幕任意位置按住触发键划出手势即可捕获",
        "dlg.gesture_offline_status": "守护进程未连接：可直接在下方虚线框内按住右键滑动，或使用下方按钮手动组合",
        "dlg.gesture_draw_prompt": "请划出手势...",
        "dlg.gesture_conflict": "冲突：与当前范围中的「{name}」手势完全相同",
        "dlg.gesture_empty_err": "请先划出或组合一个有效手势（至少包含方向或修饰键）",
        "dlg.gesture_manual_trigger": "触发键",
        "dlg.gesture_manual_dirs": "方向",
        "dlg.gesture_manual_mod": "修饰键",
        "dlg.gesture_backspace": "退格",
        "dlg.gesture_name_label": "手势名称",
        "dlg.gesture_name_placeholder": "例如：关闭标签、复制、放大",

        # Trigger & Modifier names
        "trigger.right": "右键 (◑)",
        "trigger.middle": "中键 (●)",
        "trigger.x1": "侧键 X1",
        "trigger.x2": "侧键 X2",
        "trigger.super": "Super 键 (◑)",
        "mod.none": "无修饰键",
        "mod.wheel_up": "上滚 (▲)",
        "mod.wheel_down": "下滚 (▼)",
        "mod.middle": "中键 (●)",
        "mod.left": "左键 (◐)",
        "mod.right": "右键 (◑)",
        "mod.x1": "侧键 X1",
        "mod.x2": "侧键 X2",

        # EditAppDialog
        "dlg.app_add_title": "添加应用程序",
        "dlg.app_edit_title": "编辑应用程序",
        "dlg.app_pick_window": "十字瞄准选取目标窗口",
        "dlg.app_picking": "请点击屏幕上任意目标窗口（按 Esc 或右键取消）...",
        "dlg.app_pick_cancelled": "已取消窗口选取。",
        "dlg.app_pick_done": "已捕获窗口：{name}",
        "dlg.app_shell_offline": "GNOME Shell 伴生扩展未连接，无法使用跨窗十字瞄准；请从下方已安装应用选择或浏览可执行文件。",
        "dlg.app_choose_installed": "从已安装应用选择...",
        "dlg.app_browse_exe": "浏览可执行文件...",
        "dlg.app_installed_title": "选择已安装应用",
        "dlg.app_search_placeholder": "搜索应用名称或 App ID...",
        "dlg.app_display_name": "显示名称",
        "dlg.app_match_section": "窗口匹配规则（至少填写一项）",
        "dlg.app_id": "App ID (.desktop)",
        "dlg.app_wm_class": "WM_CLASS",
        "dlg.app_exe_path": "可执行文件路径",
        "dlg.app_icon_name": "图标名称",
        "dlg.app_validation_err": "请填写显示名称，并至少填写 App ID、WM_CLASS 或可执行文件路径之一。",
        "dlg.app_exe_dialog_title": "选择应用程序可执行文件",

        # SearchBox
        "searchbox.title": "WGestures Web 搜索",
        "searchbox.placeholder": "使用 {engine} 搜索...（回车搜索，Esc 取消）",
        "searchbox.search_btn": "搜索",

        # QuickStart
        "quickstart.title": "WGestures 快速入门",
        "quickstart.prev": "上一页",
        "quickstart.next": "下一页",
        "quickstart.finish": "开始使用",
        "quickstart.open_settings": "打开设置",
        "quickstart.gesture_tip": "提示：支持直接按左右方向键，或用鼠标手势 ◑ ← / ◑ → 翻页、◑ ↓ → 关闭本窗口",
        "quickstart.s1_title": "欢迎使用 WGestures for Linux",
        "quickstart.s1_body": "只需按住鼠标右键（或中键 / 侧键 / Super 键），在屏幕任意位置轻松划动并松开，即可瞬间触发常用操作。短按右键仍会正常弹出菜单，按住静止 200ms 自动转为原生右键拖拽。",
        "quickstart.s2_title": "一眼看懂手势助记符",
        "quickstart.s2_body": "每条手势由「触发键 + 方向序列 + 可选修饰键」组成。例如 ◑ ↓ → 表示按住右键先向下再向右；◑ ▲ 表示按住右键向上滚动滚轮；开启「修饰键立即执行」即可连续滚轮切标签或调音量。",
        "quickstart.s3_title": "开箱即用的经典效率手势",
        "quickstart.s3_body": "我们已为 AlmaLinux GNOME 预置好日常高频手势：↑ 复制、↓ 粘贴、↓→ 关闭标签、↗ 最大化/还原、←/→ 前进后退、右键+滚轮切标签、↑→↓+滚轮实时调节 PipeWire 音量并显示 HUD。",
        "quickstart.s4_title": "触发角与屏幕摩擦边",
        "quickstart.s4_body": "把指针轻轻推向显示器 4 个角落，或紧贴屏幕外沿快速来回摩擦，即可无按键触发锁屏、系统监视器、切换窗口或打开设置。跨多显示器时自动忽略拼接内边，全屏游戏/视频时可一键静默。",
        "quickstart.s5_title": "一切就绪，马上试试吧！",
        "quickstart.s5_body": "你随时可以点击顶栏托盘图标或再次启动 WGestures 打开设置窗口，为 Firefox、终端、文件管理器等应用单独定制专属手势或 Lua 5.4 脚本。现在就试着划出 ◑ ↓ → 关闭引导，或点击下方按钮进入设置。",
    },
    "en": {
        # App & Window
        "app.name": "WGestures",
        "app.title": "WGestures Settings",
        "app.subtitle": "Clean-room open-source WGestures 1.8.5.0 port for AlmaLinux 10 GNOME",
        "tab.gestures": "Gestures",
        "tab.hotzones": "Hot Corners & Edges",
        "tab.general": "General",
        "tab.about": "About",

        # Common buttons / labels
        "common.ok": "OK",
        "common.cancel": "Cancel",
        "common.close": "Close",
        "common.add": "Add",
        "common.edit": "Edit",
        "common.remove": "Remove",
        "common.delete": "Delete",
        "common.duplicate": "Duplicate",
        "common.clear": "Clear",
        "common.browse": "Browse...",
        "common.test": "Test",
        "common.refresh": "Refresh Status",
        "common.more": "More",
        "common.name": "Name",
        "common.enabled": "Enabled",
        "common.disabled": "Disabled",
        "common.unassigned": "Unassigned",
        "common.none": "None",
        "common.yes": "Yes",
        "common.no": "No",
        "common.saved": "Configuration saved",
        "common.test_ok": "Test command dispatched",
        "common.test_offline": "Daemon is offline; cannot execute test command",
        "common.test_failed": "Execution failed: {err}",

        # Gestures Tab
        "gestures.global_app": "(Global)",
        "gestures.global_desc": "Applies to all applications unless overridden or disabled",
        "gestures.app_add": "+ Add",
        "gestures.app_edit": "Edit",
        "gestures.app_remove": "- Remove",
        "gestures.app_disabled_badge": "Off",
        "gestures.disable_for_app": "Disable gestures",
        "gestures.inherit_global": "Inherit global gestures",
        "gestures.add_gesture": "+ Add Gesture",
        "gestures.modify_gesture": "Modify Gesture",
        "gestures.delete_gesture": "- Delete",
        "gestures.col_mnemonic": "Gesture",
        "gestures.col_name": "Name",
        "gestures.col_action": "Action",
        "gestures.empty_list": "No gestures yet. Click '+ Add Gesture' to create one.",
        "gestures.no_selection": "Select a gesture to configure its action.",
        "gestures.execute_on_modifier": "Execute on modifier immediately",
        "gestures.execute_on_modifier_tip": "Trigger immediately when scrolling or clicking a modifier button without releasing the trigger",
        "gestures.action_type": "Action Type",
        "gestures.intent_name": "Gesture Name",
        "gestures.menu_export": "Export JSON Backup...",
        "gestures.menu_import_merge": "Import JSON (Merge)...",
        "gestures.menu_import_replace": "Import JSON (Replace)...",
        "gestures.menu_restore_defaults": "Restore Default Gestures...",
        "gestures.export_title": "Export WGestures Native JSON Configuration",
        "gestures.import_title": "Import WGestures Native JSON Configuration",
        "gestures.export_success": "Configuration exported to: {path}",
        "gestures.import_success": "Configuration imported successfully.",
        "gestures.import_error": "Import failed: {err}",
        "gestures.export_error": "Export failed: {err}",
        "gestures.restore_confirm_title": "Restore Default Gestures?",
        "gestures.restore_confirm_body": "This will reset global gestures, sample app rules, hot corners, and rub edges to the default Linux presets.",
        "gestures.restore_done": "Default Linux gestures restored.",
        "gestures.delete_app_title": "Remove Application?",
        "gestures.delete_app_body": "Remove application '{name}' and all of its gesture rules?",

        # HotZones Tab
        "hotzones.enable_corners": "Enable Hot Corners",
        "hotzones.enable_edges": "Enable Rub Edges",
        "hotzones.override_gnome_tl": "Override GNOME Top-Left Hot Corner",
        "hotzones.override_gnome_tl_tip": "Take over GNOME's default top-left Overview hot corner while enabled (restored automatically on disable)",
        "hotzones.diagram_hint": "Select any of the 4 screen corners or 4 outer edges to configure its action (hover for summary)",
        "hotzones.selected_prefix": "Selected: ",
        "hotzones.corner_left_top": "Top-Left Corner",
        "hotzones.corner_right_top": "Top-Right Corner",
        "hotzones.corner_left_bottom": "Bottom-Left Corner",
        "hotzones.corner_right_bottom": "Bottom-Right Corner",
        "hotzones.edge_top": "Top Rub Edge",
        "hotzones.edge_bottom": "Bottom Rub Edge",
        "hotzones.edge_left": "Left Rub Edge",
        "hotzones.edge_right": "Right Rub Edge",
        "hotzones.short_lt": "TL",
        "hotzones.short_rt": "TR",
        "hotzones.short_lb": "BL",
        "hotzones.short_rb": "BR",
        "hotzones.short_top": "Top",
        "hotzones.short_bottom": "Bottom",
        "hotzones.short_left": "Left",
        "hotzones.short_right": "Right",
        "hotzones.zone_disabled_note": "This hot-zone category is currently turned off. Enable the checkbox above to activate it.",

        # General Tab
        "general.sec_trigger": "Trigger & Recognition",
        "general.sec_visual": "Visual Appearance",
        "general.sec_system": "System & Hotkey",
        "general.trigger_buttons": "Trigger Buttons",
        "general.btn_right": "Right Button",
        "general.btn_middle": "Middle Button",
        "general.btn_x": "X1 & X2 Buttons",
        "general.btn_super": "Win (Super) Key",
        "general.enable_8_dir": "Allow 8-direction diagonals",
        "general.initial_valid_move": "Start dead zone",
        "general.effective_move": "Effective step length",
        "general.initial_stay_timeout": "Initial stay timeout (right-drag)",
        "general.stay_timeout": "Mid-gesture stay timeout",
        "general.perform_normal_on_timeout": "Perform normal click on timeout",
        "general.unit_px": "px",
        "general.unit_ms": "ms",
        "general.prefer_cursor_window": "Always act on window under cursor",
        "general.disable_in_fullscreen": "Disable in fullscreen apps",
        "general.show_path": "Show gesture trail",
        "general.show_command_name": "Show command name & status HUD",
        "general.fade_out": "Smooth fade-out animation",
        "general.color_main": "Main / Right Trail",
        "general.color_middle": "Middle Button Trail",
        "general.color_x": "X1 / X2 Trail",
        "general.color_unrecognized": "Unrecognized Trail",
        "general.reset_colors": "Reset Default Colors",
        "general.pick_color_title": "Choose Trail Color",
        "general.auto_start": "Start automatically at login",
        "general.tray_icon_visible": "Show GNOME top-bar tray icon",
        "general.pause_hotkey": "Global Pause Hotkey",
        "general.language": "Interface Language",
        "general.lang_zh": "简体中文 (zh-CN)",
        "general.lang_en": "English (en)",

        # About Tab
        "about.version": "Version {version}",
        "about.open_quickstart": "Open Quick Start",
        "about.diag_title": "Runtime Diagnostics",
        "about.diag_daemon": "Core Daemon (org.wgestures.Daemon)",
        "about.diag_inputd": "Input Proxy (wgestures-inputd)",
        "about.diag_shell": "GNOME Shell Extension (ShellBridge)",
        "about.diag_active_app": "Active Window",
        "about.status_running": "Running",
        "about.status_paused": "Paused",
        "about.status_connected": "Connected",
        "about.status_offline": "Offline",
        "about.offline_hint": "You can still edit and save all settings offline. Start wgestures-daemon and enable the Shell extension to activate gestures.",
        "about.changelog_title": "Release Notes",
        "about.changelog_body": (
            "v0.1.0 (2026-12-13)\n"
            "• Clean-room 3-layer hybrid architecture for AlmaLinux 10 (GNOME 47-49 Wayland).\n"
            "• Supports Right / Middle / X1 / X2 / Super triggers, 4/8 directions, and 7 modifiers with immediate repeat.\n"
            "• Includes all 12 native command types (PipeWire volume HUD, embedded Lua 5.4 sandbox, interactive Alt+Tab).\n"
            "• Multi-monitor hot corners & rub edges, window-under-cursor rules, and instant zh-CN / en language switching.\n"
            "• Classic WGestures 1.8.5.0 light-flat UI; coexists cleanly with stock GNOME and Aero7 Glass."
        ),

        # 12 Command Types
        "cmd.hotkey": "HotKey Shortcut",
        "cmd.send_text": "Send Text / Keys",
        "cmd.window_control": "Window Control",
        "cmd.task_switcher": "Task Switcher",
        "cmd.audio_volume": "Audio Volume / Mute",
        "cmd.web_search": "Web Search",
        "cmd.goto_url": "Open URL",
        "cmd.open_file": "Open File / App",
        "cmd.cmd": "Shell Command",
        "cmd.lua_script": "Lua 5.4 Script",
        "cmd.pause": "Pause / Resume WGestures",
        "cmd.do_nothing": "Do Nothing",

        # Command Parameter Views
        "cmdview.hotkey_label": "Key Combination",
        "cmdview.hotkey_prompt": "Press shortcut... (Esc to cancel)",
        "cmdview.hotkey_empty": "Click to record shortcut",
        "cmdview.hotkey_quick": "Special",
        "cmdview.hotkey_hint": "Click and press your key combination. For WM-intercepted keys (Super, Alt+Tab, media keys), use the Special menu.",
        "cmdview.sendtext_label": "Text / Key Sequence",
        "cmdview.sendtext_hint": "Supports ^ (Ctrl), + (Shift), % (Alt), {enter}, {tab}, {esc}, {sleep 200}, and any UTF-8 text.",
        "cmdview.winop_label": "Window Operation",
        "cmdview.winop_maximize_restore": "Maximize / Restore",
        "cmdview.winop_minimize": "Minimize",
        "cmdview.winop_close": "Close Window",
        "cmdview.winop_toggle_top_most": "Toggle Always on Top",
        "cmdview.winop_dock_left": "Snap to Left Half",
        "cmdview.winop_dock_right": "Snap to Right Half",
        "cmdview.task_switcher_desc": "Hold the trigger and scroll the wheel to interactively cycle windows via Alt+Tab; release to focus.",
        "cmdview.volume_delta": "Wheel Step Size",
        "cmdview.volume_desc": "Toggles mute on normal trigger; adjusts PipeWire volume by step with live HUD feedback when triggered with wheel modifiers.",
        "cmdview.web_engine": "Search Engine",
        "cmdview.web_engine_custom": "Custom",
        "cmdview.web_name": "Engine Name",
        "cmdview.web_url": "URL Template",
        "cmdview.web_url_hint": "Use {0} as query placeholder, e.g. https://www.bing.com/search?q={0}",
        "cmdview.web_browser": "Custom Browser (optional)",
        "cmdview.web_browser_placeholder": "Leave empty for system default browser",
        "cmdview.url_label": "Target URL",
        "cmdview.url_placeholder": "https://example.com",
        "cmdview.file_label": "File or Executable Path",
        "cmdview.file_placeholder": "/usr/bin/gnome-terminal or file path",
        "cmdview.file_dialog_title": "Select File or Executable",
        "cmdview.cmd_code": "Bash Command / Script",
        "cmdview.cmd_hint": "First-line '# summary' sets caption. Env vars: $WG_PROCID $WG_WINID $WG_STARTPOINT_X/Y $WG_ENDPOINT_X/Y",
        "cmdview.cmd_show_window": "Show output in terminal window",
        "cmdview.cmd_auto_cwd": "Inherit target window working directory",
        "cmdview.lua_tab_script": "Script",
        "cmdview.lua_tab_init": "Init",
        "cmdview.lua_tab_recognized": "On Recognized",
        "cmdview.lua_tab_modifier": "On Modifier",
        "cmdview.lua_tab_ended": "On Ended",
        "cmdview.lua_handle_mods": "Enable modifier lifecycle hooks (on_recognized / on_modifier / on_ended)",
        "cmdview.lua_hint": "Globals: Context (StartX/Y, EndX/Y, ProcId, WinId, AppId, Title) & WG (SendKeys, HotKey, WindowAction, Exec, Get/SetClipboard, ReportStatus, Sleep); 5s timeout guard.",
        "cmdview.pause_desc": "Toggles WGestures paused/active state immediately (resume anytime via your global pause hotkey).",
        "cmdview.nothing_desc": "Absorbs this gesture with no action; useful in app-specific rules to suppress an inherited global gesture.",

        # Summaries
        "summary.hotkey_empty": "(No shortcut)",
        "summary.send_text": "Send: {text}",
        "summary.audio_volume": "Volume (±{delta}%)",
        "summary.web_search": "Search: {engine}",
        "summary.goto_url": "URL: {url}",
        "summary.open_file": "Open: {path}",
        "summary.cmd": "Shell: {code}",
        "summary.lua": "Lua Script",
        "summary.lua_mods": "Lua Script (Modifiers)",

        # EditGestureDialog
        "dlg.gesture_add_title": "Add Gesture",
        "dlg.gesture_edit_title": "Modify Gesture",
        "dlg.gesture_live_status": "Live capture active: hold any trigger button anywhere on screen and draw a gesture",
        "dlg.gesture_offline_status": "Daemon offline: right-drag inside the box below or build the gesture manually",
        "dlg.gesture_draw_prompt": "Draw a gesture...",
        "dlg.gesture_conflict": "Conflict: matches existing gesture '{name}' in this scope",
        "dlg.gesture_empty_err": "Draw or build a valid gesture (at least one direction or modifier)",
        "dlg.gesture_manual_trigger": "Trigger",
        "dlg.gesture_manual_dirs": "Directions",
        "dlg.gesture_manual_mod": "Modifier",
        "dlg.gesture_backspace": "Back",
        "dlg.gesture_name_label": "Gesture Name",
        "dlg.gesture_name_placeholder": "e.g. Close Tab, Copy, Zoom In",

        # Trigger & Modifier names
        "trigger.right": "Right (◑)",
        "trigger.middle": "Middle (●)",
        "trigger.x1": "Side X1",
        "trigger.x2": "Side X2",
        "trigger.super": "Super Key (◑)",
        "mod.none": "None",
        "mod.wheel_up": "Wheel Up (▲)",
        "mod.wheel_down": "Wheel Down (▼)",
        "mod.middle": "Middle (●)",
        "mod.left": "Left (◐)",
        "mod.right": "Right (◑)",
        "mod.x1": "Side X1",
        "mod.x2": "Side X2",

        # EditAppDialog
        "dlg.app_add_title": "Add Application",
        "dlg.app_edit_title": "Edit Application",
        "dlg.app_pick_window": "Pick Target Window",
        "dlg.app_picking": "Click any window on screen (press Esc or right-click to cancel)...",
        "dlg.app_pick_cancelled": "Window picking cancelled.",
        "dlg.app_pick_done": "Captured window: {name}",
        "dlg.app_shell_offline": "GNOME Shell extension is offline; crosshair picking is unavailable. Choose an installed app or browse an executable below.",
        "dlg.app_choose_installed": "Choose Installed App...",
        "dlg.app_browse_exe": "Browse Executable...",
        "dlg.app_installed_title": "Select Installed Application",
        "dlg.app_search_placeholder": "Filter by app name or App ID...",
        "dlg.app_display_name": "Display Name",
        "dlg.app_match_section": "Match Criteria (at least one required)",
        "dlg.app_id": "App ID (.desktop)",
        "dlg.app_wm_class": "WM_CLASS",
        "dlg.app_exe_path": "Executable Path",
        "dlg.app_icon_name": "Icon Name",
        "dlg.app_validation_err": "Enter a display name and at least one match rule (App ID, WM_CLASS, or executable path).",
        "dlg.app_exe_dialog_title": "Select Application Executable",

        # SearchBox
        "searchbox.title": "WGestures Web Search",
        "searchbox.placeholder": "Search with {engine}... (Enter to search, Esc to cancel)",
        "searchbox.search_btn": "Search",

        # QuickStart
        "quickstart.title": "WGestures Quick Start",
        "quickstart.prev": "Previous",
        "quickstart.next": "Next",
        "quickstart.finish": "Finish",
        "quickstart.open_settings": "Open Settings",
        "quickstart.gesture_tip": "Tip: Use Left/Right keys or draw ◑ ← / ◑ → to flip slides, and ◑ ↓ → to close",
        "quickstart.s1_title": "Welcome to WGestures for Linux",
        "quickstart.s1_body": "Hold the Right Mouse Button (or Middle / X1 / X2 / Super), glide anywhere on screen, and release to trigger actions effortlessly. Short clicks still open context menus, and holding still for 200ms seamlessly enters native right-drag.",
        "quickstart.s2_title": "Reading Gesture Mnemonics",
        "quickstart.s2_body": "Each gesture combines Trigger + Directions + optional Modifier. For instance, ◑ ↓ → means Right-drag Down then Right; ◑ ▲ means Right-hold + Wheel Up. Enable 'Execute on modifier' to repeat actions continuously with the scroll wheel.",
        "quickstart.s3_title": "Ready-to-Use Productivity Presets",
        "quickstart.s3_body": "Classic gestures are preconfigured for AlmaLinux GNOME: ↑ Copy, ↓ Paste, ↓→ Close Tab, ↗ Maximize/Restore, ←/→ Back & Forward, Right+Wheel Switch Tabs, and ↑→↓+Wheel for live PipeWire volume control with HUD feedback.",
        "quickstart.s4_title": "Hot Corners & Screen Rub Edges",
        "quickstart.s4_body": "Nudge your pointer into any of the 4 screen corners or rub quickly along any outer screen edge to lock screen, open System Monitor, switch apps, or open Settings. Shared inner edges between multi-monitors are ignored automatically.",
        "quickstart.s5_title": "You Are All Set!",
        "quickstart.s5_body": "Click the top-bar tray icon or launch WGestures anytime to customize per-app gestures for Firefox, Terminal, Files, or write Lua 5.4 scripts. Try drawing ◑ ↓ → right now to close this guide, or open Settings below.",
    },
}


def normalize_language(lang: str | None) -> str:
    """Normalize a locale or language tag to 'zh-CN' or 'en'."""
    if not lang:
        env_lang = os.environ.get("LC_ALL") or os.environ.get("LANG") or ""
        if not env_lang:
            try:
                env_lang = locale.getlocale()[0] or ""
            except Exception:
                env_lang = ""
        lang = env_lang
    low = lang.strip().lower().replace("_", "-")
    if low.startswith("zh"):
        return "zh-CN"
    return "en"


_current_language: str = "zh-CN"
_listeners: list[Callable[[str], None]] = []


def get_language() -> str:
    """Return active UI language code ('zh-CN' or 'en')."""
    return _current_language


def set_language(lang: str) -> str:
    """Set active UI language and notify all subscribed widgets immediately."""
    global _current_language
    normalized = normalize_language(lang)
    changed = normalized != _current_language
    _current_language = normalized
    if changed:
        for cb in list(_listeners):
            try:
                cb(_current_language)
            except Exception:
                pass
    return _current_language


def subscribe(callback: Callable[[str], None]) -> Callable[[], None]:
    """Subscribe to live language changes; returns an unsubscribe callable."""
    if callback not in _listeners:
        _listeners.append(callback)

    def _unsubscribe() -> None:
        try:
            _listeners.remove(callback)
        except ValueError:
            pass

    return _unsubscribe


def t(key: str, **kwargs: object) -> str:
    """Translate key in the active language with optional str.format kwargs."""
    table = TRANSLATIONS.get(_current_language, TRANSLATIONS["en"])
    text = table.get(key)
    if text is None:
        text = TRANSLATIONS["en"].get(key, key)
    if kwargs:
        try:
            return text.format(**kwargs)
        except Exception:
            return text
    return text
