#!/usr/bin/env python3
"""
Aero7 Control Panel - Classic 5-Tab System Properties Modal Property Sheet (`sysdm.cpl`).

Provides authentic Windows 7 System Properties tabs built on `Aero7PropertySheetDialog`:
  0. Computer Name     — Hostname, workgroup, chassis, and async `Change...` via `pkexec hostnamectl`
  1. Hardware          — Device Manager hardware summary (CPU, motherboard/DMI, PCI devices)
  2. Advanced          — Performance (`Aero7VisualEffectsDialog`), User Profiles, Startup & Recovery,
                         and `Environment Variables...` (`Aero7EnvVarsDialog` -> `~/.config/environment.d/90-aero7.conf`)
  3. System Protection — Disk volumes usage & Linux snapshot/restore tool status
  4. Remote            — Remote Assistance & Remote Desktop / SSH (`grdctl` / `gnome-remote-desktop` / `sshd`)
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path
from typing import Any, Callable, Mapping

_HAS_GTK = False

try:
    import gi

    gi.require_version("Gtk", "4.0")
    gi.require_version("Gio", "2.0")
    gi.require_version("Pango", "1.0")
    from gi.repository import Gio, GLib, Gtk, Pango  # noqa: E402

    from common.aero7_window import (  # noqa: E402
        Aero7DialogWindow,
        Aero7PropertySheetDialog,
        BaseI18n,
        load_aero7_gsettings,
        make_color_icon,
        make_dialog_footer,
        normalize_lang,
        show_aero7_info_dialog,
        show_aero7_prompt_dialog,
    )
    from .. import ensure_controlpanel_css  # noqa: E402
    from ..backend.system_backend import collect_sysdm_info  # noqa: E402
    from ..cp_i18n import CP_STRINGS as _CP_STRINGS  # noqa: E402
    from .devmgmt_dialog import open_device_manager_dialog  # noqa: E402

    _HAS_GTK = True
except Exception:
    _HAS_GTK = False
    _CP_STRINGS = {}  # type: ignore[assignment]
    open_device_manager_dialog = None  # type: ignore[assignment]
    Gio = None  # type: ignore[assignment]
    GLib = None  # type: ignore[assignment]
    Gtk = None  # type: ignore[assignment]
    Pango = None  # type: ignore[assignment]
    Aero7DialogWindow = object  # type: ignore[assignment,misc]
    Aero7PropertySheetDialog = object  # type: ignore[assignment,misc]

    def normalize_lang(code: str | None) -> str:
        low = (code or "en").lower().replace("_", "-")
        if low.startswith(("zh-tw", "zh-hk", "zh-hant")):
            return "zh-TW"
        if low.startswith("zh"):
            return "zh-CN"
        if low.startswith("ja"):
            return "ja"
        if low.startswith("ko"):
            return "ko"
        return "en"

    def load_aero7_gsettings() -> Any:
        return None

    class BaseI18n:  # type: ignore[no-redef]
        def __init__(self, strings: dict[str, dict[str, str]], settings: Any = None) -> None:
            self._strings = strings
            self.settings = settings
            self.lang = "en"

        def t(self, key: str, **kwargs: Any) -> str:
            tbl = self._strings.get(self.lang) or self._strings.get("en", {})
            raw = tbl.get(key) or self._strings.get("en", {}).get(key) or key
            if kwargs:
                try:
                    return raw.format(**kwargs)
                except Exception:
                    return raw
            return raw

    def collect_sysdm_info() -> dict[str, Any]:
        return {
            "hostname": "localhost",
            "workgroup": "WORKGROUP",
            "os_pretty": "Linux",
            "kernel": "6.x",
            "arch": "x86_64",
            "bits": "64",
            "desktop": "GNOME",
            "session": "Wayland",
            "cpu_model": "CPU",
            "cpu_cores": 4,
            "mem_total_gb": 8.0,
            "mem_avail_gb": 4.0,
            "swap_total_mb": 2048,
            "swap_free_mb": 2048,
            "chassis": "desktop",
            "hardware_vendor": "Generic PC",
            "hardware_model": "x86_64",
            "pci_devices": [],
            "default_target": "graphical.target",
            "volumes": [],
            "snapshot_tools": [],
            "sshd_state": "inactive",
            "grd_state": "inactive",
            "username": "user",
            "home_dir": "/home/user",
        }


SYSDM_TABS: tuple[str, ...] = (
    "computer_name",
    "hardware",
    "advanced",
    "protection",
    "remote",
)

ENV_D_DEFAULT_PATH = Path.home() / ".config" / "environment.d" / "90-aero7.conf"

# ---------------------------------------------------------------------------
# Visual Effects Schema Specs & Presets (Pure Testable Helpers)
# ---------------------------------------------------------------------------

GNOME_INTERFACE_SCHEMA = "org.gnome.desktop.interface"
AERO7_GLASS_SCHEMA = "org.gnome.shell.extensions.aero7-glass"

# Each entry: (effect_id, schema_id, gsettings_key, i18n_label_key, default_value)
VISUAL_EFFECT_SPECS: tuple[tuple[str, str, str, str, bool], ...] = (
    ("enable-animations", GNOME_INTERFACE_SCHEMA, "enable-animations", "sysdm.vfx.opt_desktop_anim", True),
    ("enable-glass-transparency", AERO7_GLASS_SCHEMA, "enable-glass-transparency", "sysdm.vfx.opt_glass_transp", True),
    ("enable-window-animations", AERO7_GLASS_SCHEMA, "enable-window-animations", "sysdm.vfx.opt_win_anim", True),
    ("enable-aero-peek", AERO7_GLASS_SCHEMA, "enable-aero-peek", "sysdm.vfx.opt_aero_peek", True),
    ("enable-blur", AERO7_GLASS_SCHEMA, "enable-blur", "sysdm.vfx.opt_blur", True),
    ("enable-window-shadows", AERO7_GLASS_SCHEMA, "enable-window-shadows", "sysdm.vfx.opt_shadows", True),
)

VISUAL_EFFECTS_PRESETS: tuple[str, ...] = ("auto", "appearance", "performance", "custom")


SYSDM_STRINGS: dict[str, dict[str, str]] = {
    "en": {
        "sysdm.title": "System Properties",
        "sysdm.tab.computer_name": "Computer Name",
        "sysdm.tab.hardware": "Hardware",
        "sysdm.tab.advanced": "Advanced",
        "sysdm.tab.protection": "System Protection",
        "sysdm.tab.remote": "Remote",
        "sysdm.ok": "OK",
        "sysdm.cancel": "Cancel",
        "sysdm.apply": "Apply",
        "sysdm.cn.intro": "Linux uses the following information to identify your computer on the network.",
        "sysdm.cn.full_name": "Full computer name:",
        "sysdm.cn.workgroup": "Workgroup:",
        "sysdm.cn.chassis": "Chassis:",
        "sysdm.cn.change_desc": "To rename this computer, click Change.",
        "sysdm.cn.change_btn": "Change...",
        "sysdm.cn.prompt_title": "Computer Name Changes",
        "sysdm.cn.prompt_label": "Enter a new hostname (letters, digits, hyphens):",
        "sysdm.cn.invalid": "Invalid hostname \"{host}\". Use only letters, digits, and hyphens.",
        "sysdm.cn.updated": "Hostname updated to \"{host}\".",
        "sysdm.cn.failed": "Could not update hostname:\n{error}",
        "sysdm.hw.devmgr_group": "Device Manager",
        "sysdm.hw.devmgr_desc": "The Device Manager lists all the hardware devices installed on your computer.",
        "sysdm.hw.platform": "System Platform:",
        "sysdm.hw.processor": "Processor:",
        "sysdm.hw.pci_hdr": "Detected PCI / Hardware Devices:",
        "sysdm.hw.no_pci": "No PCI enumeration data available in this environment.",
        "sysdm.adv.perf_group": "Performance",
        "sysdm.adv.perf_desc": "Visual effects, processor scheduling, memory usage, and virtual memory.",
        "sysdm.adv.perf_mem": "Memory: {ram:.2f} GB RAM  ·  Swap: {swap} MB",
        "sysdm.adv.perf_btn": "Settings...",
        "sysdm.adv.profiles_group": "User Profiles",
        "sysdm.adv.profiles_desc": "Current user: {user} ({home})",
        "sysdm.adv.startup_group": "Startup and Recovery",
        "sysdm.adv.startup_desc": "Kernel: Linux {kernel}  ·  Default target: {target}",
        "sysdm.adv.env_btn": "Environment Variables...",
        "sysdm.prot.group": "Protection Settings",
        "sysdm.prot.desc": "Available drives and Linux snapshot tools for system restore points.",
        "sysdm.prot.tools": "Installed snapshot tools: {tools}",
        "sysdm.prot.tools_none": "No snapshot manager (snapper / timeshift / btrfs) detected.",
        "sysdm.prot.drive_row": "{mount} — {used} GB used / {total} GB total ({free} GB free)",
        "sysdm.rem.assist_group": "Remote Assistance",
        "sysdm.rem.assist_chk": "Allow Remote Assistance connections to this computer",
        "sysdm.rem.rdp_group": "Remote Desktop & SSH",
        "sysdm.rem.rdp_off": "Don't allow connections to this computer",
        "sysdm.rem.rdp_any": "Allow connections from computers running any version of Remote Desktop",
        "sysdm.rem.rdp_nla": "Allow connections only from computers running Remote Desktop with NLA",
        "sysdm.rem.status": "SSH daemon (sshd): {sshd}  ·  GNOME Remote Desktop: {grd}",
        "sysdm.rem.applying": "Applying remote access settings...",
        "sysdm.rem.failed": "Could not apply remote desktop settings:\n{error}",
        # Environment Variables Dialog
        "sysdm.env.title": "Environment Variables",
        "sysdm.env.user_group": "User variables for {user}",
        "sysdm.env.sys_group": "System variables",
        "sysdm.env.col_var": "Variable",
        "sysdm.env.col_val": "Value",
        "sysdm.env.btn_new": "New...",
        "sysdm.env.btn_edit": "Edit...",
        "sysdm.env.btn_delete": "Delete",
        "sysdm.env.new_title": "New User Variable",
        "sysdm.env.edit_title": "Edit User Variable",
        "sysdm.env.var_name": "Variable name:",
        "sysdm.env.var_value": "Variable value:",
        "sysdm.env.invalid_name": "Invalid variable name \"{name}\". Use letters, digits, and underscores (cannot start with a digit).",
        "sysdm.env.save_failed": "Could not save ~/.config/environment.d/90-aero7.conf:\n{error}",
        "sysdm.env.empty": "(No custom user variables in ~/.config/environment.d/90-aero7.conf)",
        # Performance Options -> Visual Effects Dialog
        "sysdm.vfx.title": "Performance Options",
        "sysdm.vfx.tab": "Visual Effects",
        "sysdm.vfx.intro": "Select the settings you want to use for the appearance and performance of Aero7 Glass on this computer.",
        "sysdm.vfx.rad_auto": "Let Windows choose what's best for my computer",
        "sysdm.vfx.rad_appearance": "Adjust for best appearance",
        "sysdm.vfx.rad_performance": "Adjust for best performance",
        "sysdm.vfx.rad_custom": "Custom:",
        "sysdm.vfx.opt_desktop_anim": "Animate controls and elements inside windows (GNOME Animations)",
        "sysdm.vfx.opt_glass_transp": "Enable transparent Aero Glass chrome",
        "sysdm.vfx.opt_win_anim": "Animate windows when minimizing and maximizing",
        "sysdm.vfx.opt_aero_peek": "Enable Aero Peek live desktop previews",
        "sysdm.vfx.opt_blur": "Enable real-time frosted glass blur behind surfaces",
        "sysdm.vfx.opt_shadows": "Show shadows and hover glow under windows",
    },
    "zh-CN": {
        "sysdm.title": "系统属性",
        "sysdm.tab.computer_name": "计算机名",
        "sysdm.tab.hardware": "硬件",
        "sysdm.tab.advanced": "高级",
        "sysdm.tab.protection": "系统保护",
        "sysdm.tab.remote": "远程",
        "sysdm.ok": "确定",
        "sysdm.cancel": "取消",
        "sysdm.apply": "应用(A)",
        "sysdm.cn.intro": "Linux 使用以下信息在网络中标识这台计算机。",
        "sysdm.cn.full_name": "计算机全名:",
        "sysdm.cn.workgroup": "工作组:",
        "sysdm.cn.chassis": "设备类型:",
        "sysdm.cn.change_desc": "要重命名这台计算机，请单击“更改”。",
        "sysdm.cn.change_btn": "更改(C)...",
        "sysdm.cn.prompt_title": "计算机名更改",
        "sysdm.cn.prompt_label": "输入新的主机名(仅限字母、数字和连字符)：",
        "sysdm.cn.invalid": "无效的主机名“{host}”。请仅使用字母、数字和连字符。",
        "sysdm.cn.updated": "主机名已更新为“{host}”。",
        "sysdm.cn.failed": "无法更新主机名：\n{error}",
        "sysdm.hw.devmgr_group": "设备管理器",
        "sysdm.hw.devmgr_desc": "设备管理器列出安装在计算机上的所有硬件设备。",
        "sysdm.hw.platform": "系统平台:",
        "sysdm.hw.processor": "处理器:",
        "sysdm.hw.pci_hdr": "检测到的 PCI / 硬件设备:",
        "sysdm.hw.no_pci": "当前环境中没有可用的 PCI 设备列表。",
        "sysdm.adv.perf_group": "性能",
        "sysdm.adv.perf_desc": "视觉效果、处理器计划、内存使用以及虚拟内存。",
        "sysdm.adv.perf_mem": "内存: {ram:.2f} GB RAM  ·  交换空间: {swap} MB",
        "sysdm.adv.perf_btn": "设置(S)...",
        "sysdm.adv.profiles_group": "用户配置文件",
        "sysdm.adv.profiles_desc": "当前用户: {user} ({home})",
        "sysdm.adv.startup_group": "启动和故障恢复",
        "sysdm.adv.startup_desc": "内核: Linux {kernel}  ·  默认目标: {target}",
        "sysdm.adv.env_btn": "环境变量(N)...",
        "sysdm.prot.group": "保护设置",
        "sysdm.prot.desc": "可用于系统还原点的磁盘卷和 Linux 快照工具。",
        "sysdm.prot.tools": "已安装的快照工具: {tools}",
        "sysdm.prot.tools_none": "未检测到快照管理器 (snapper / timeshift / btrfs)。",
        "sysdm.prot.drive_row": "{mount} — 已用 {used} GB / 共 {total} GB (可用 {free} GB)",
        "sysdm.rem.assist_group": "远程协助",
        "sysdm.rem.assist_chk": "允许远程协助连接这台计算机(R)",
        "sysdm.rem.rdp_group": "远程桌面与 SSH",
        "sysdm.rem.rdp_off": "不允许连接到这台计算机(D)",
        "sysdm.rem.rdp_any": "允许运行任意版本远程桌面的计算机连接(L)",
        "sysdm.rem.rdp_nla": "仅允许运行使用网络级别身份验证的远程桌面的计算机连接(N)",
        "sysdm.rem.status": "SSH 服务 (sshd): {sshd}  ·  GNOME 远程桌面: {grd}",
        "sysdm.rem.applying": "正在应用远程访问设置...",
        "sysdm.rem.failed": "无法应用远程桌面设置：\n{error}",
        "sysdm.env.title": "环境变量",
        "sysdm.env.user_group": "{user} 的用户变量(U)",
        "sysdm.env.sys_group": "系统变量(S)",
        "sysdm.env.col_var": "变量",
        "sysdm.env.col_val": "值",
        "sysdm.env.btn_new": "新建(N)...",
        "sysdm.env.btn_edit": "编辑(E)...",
        "sysdm.env.btn_delete": "删除(D)",
        "sysdm.env.new_title": "新建用户变量",
        "sysdm.env.edit_title": "编辑用户变量",
        "sysdm.env.var_name": "变量名(N):",
        "sysdm.env.var_value": "变量值(V):",
        "sysdm.env.invalid_name": "无效的变量名“{name}”。请仅使用字母、数字和下划线（不能以数字开头）。",
        "sysdm.env.save_failed": "无法保存 ~/.config/environment.d/90-aero7.conf：\n{error}",
        "sysdm.env.empty": "（~/.config/environment.d/90-aero7.conf 中暂无自定义用户变量）",
        "sysdm.vfx.title": "性能选项",
        "sysdm.vfx.tab": "视觉效果",
        "sysdm.vfx.intro": "选择要用于此计算机上 Aero7 Glass 外观和性能的设置。",
        "sysdm.vfx.rad_auto": "让 Windows 选择计算机的最佳设置(L)",
        "sysdm.vfx.rad_appearance": "调整为最佳外观(B)",
        "sysdm.vfx.rad_performance": "调整为最佳性能(P)",
        "sysdm.vfx.rad_custom": "自定义(C):",
        "sysdm.vfx.opt_desktop_anim": "窗口内的动画控件和元素 (GNOME 动画)",
        "sysdm.vfx.opt_glass_transp": "启用透明 Aero 玻璃边框",
        "sysdm.vfx.opt_win_anim": "最小化和最大化窗口时显示动画",
        "sysdm.vfx.opt_aero_peek": "启用 Aero Peek 实时桌面预览",
        "sysdm.vfx.opt_blur": "启用窗口与任务栏实时毛玻璃模糊",
        "sysdm.vfx.opt_shadows": "在窗口下显示阴影与悬停光晕",
    },
    "zh-TW": {
        "sysdm.title": "系統內容",
        "sysdm.tab.computer_name": "電腦名稱",
        "sysdm.tab.hardware": "硬體",
        "sysdm.tab.advanced": "進階",
        "sysdm.tab.protection": "系統保護",
        "sysdm.tab.remote": "遠端",
        "sysdm.ok": "確定",
        "sysdm.cancel": "取消",
        "sysdm.apply": "套用(A)",
        "sysdm.cn.intro": "Linux 使用下列資訊在網路上識別這台電腦。",
        "sysdm.cn.full_name": "完整電腦名稱:",
        "sysdm.cn.workgroup": "工作群組:",
        "sysdm.cn.chassis": "裝置類型:",
        "sysdm.cn.change_desc": "若要重新命名這台電腦，請按一下 [變更]。",
        "sysdm.cn.change_btn": "變更(C)...",
        "sysdm.cn.prompt_title": "電腦名稱變更",
        "sysdm.cn.prompt_label": "輸入新的主機名稱 (僅限英文字母、數字與連字號)：",
        "sysdm.cn.invalid": "無效的主機名稱「{host}」。請僅使用英文字母、數字與連字號。",
        "sysdm.cn.updated": "主機名稱已更新為「{host}」。",
        "sysdm.cn.failed": "無法更新主機名稱：\n{error}",
        "sysdm.hw.devmgr_group": "裝置管理員",
        "sysdm.hw.devmgr_desc": "裝置管理員會列出安裝在電腦上的所有硬體裝置。",
        "sysdm.hw.platform": "系統平台:",
        "sysdm.hw.processor": "處理器:",
        "sysdm.hw.pci_hdr": "偵測到的 PCI / 硬體裝置:",
        "sysdm.hw.no_pci": "目前環境中沒有可用的 PCI 裝置資料。",
        "sysdm.adv.perf_group": "效能",
        "sysdm.adv.perf_desc": "視覺效果、處理器排程、記憶體使用量及虛擬記憶體。",
        "sysdm.adv.perf_mem": "記憶體: {ram:.2f} GB RAM  ·  交換空間: {swap} MB",
        "sysdm.adv.perf_btn": "設定(S)...",
        "sysdm.adv.profiles_group": "使用者設定檔",
        "sysdm.adv.profiles_desc": "目前使用者: {user} ({home})",
        "sysdm.adv.startup_group": "啟動及修復",
        "sysdm.adv.startup_desc": "核心: Linux {kernel}  ·  預設目標: {target}",
        "sysdm.adv.env_btn": "環境變數(N)...",
        "sysdm.prot.group": "保護設定",
        "sysdm.prot.desc": "可供系統還原點使用的磁碟區與 Linux 快照工具。",
        "sysdm.prot.tools": "已安裝的快照工具: {tools}",
        "sysdm.prot.tools_none": "未偵測到快照管理員 (snapper / timeshift / btrfs)。",
        "sysdm.prot.drive_row": "{mount} — 已使用 {used} GB / 總計 {total} GB (可用 {free} GB)",
        "sysdm.rem.assist_group": "遠端協助",
        "sysdm.rem.assist_chk": "允許遠端協助連線到這台電腦(R)",
        "sysdm.rem.rdp_group": "遠端桌面與 SSH",
        "sysdm.rem.rdp_off": "不允許連線到此電腦(D)",
        "sysdm.rem.rdp_any": "允許執行任何版本遠端桌面的電腦進行連線(L)",
        "sysdm.rem.rdp_nla": "僅允許執行使用網路層級驗證遠端桌面的電腦進行連線(N)",
        "sysdm.rem.status": "SSH 服務 (sshd): {sshd}  ·  GNOME 遠端桌面: {grd}",
        "sysdm.rem.applying": "正在套用遠端存取設定...",
        "sysdm.rem.failed": "無法套用遠端桌面設定：\n{error}",
        "sysdm.env.title": "環境變數",
        "sysdm.env.user_group": "{user} 的使用者變數(U)",
        "sysdm.env.sys_group": "系統變數(S)",
        "sysdm.env.col_var": "變數",
        "sysdm.env.col_val": "值",
        "sysdm.env.btn_new": "新增(N)...",
        "sysdm.env.btn_edit": "編輯(E)...",
        "sysdm.env.btn_delete": "刪除(D)",
        "sysdm.env.new_title": "新增使用者變數",
        "sysdm.env.edit_title": "編輯使用者變數",
        "sysdm.env.var_name": "變數名稱(N):",
        "sysdm.env.var_value": "變數值(V):",
        "sysdm.env.invalid_name": "無效的變數名稱「{name}」。請僅使用英文字母、數字與底線（不可由數字開頭）。",
        "sysdm.env.save_failed": "無法儲存 ~/.config/environment.d/90-aero7.conf：\n{error}",
        "sysdm.env.empty": "（~/.config/environment.d/90-aero7.conf 中尚無自訂使用者變數）",
        "sysdm.vfx.title": "效能選項",
        "sysdm.vfx.tab": "視覺效果",
        "sysdm.vfx.intro": "選取您要用於此電腦上 Aero7 Glass 外觀與效能的設定。",
        "sysdm.vfx.rad_auto": "讓 Windows 選擇對我的電腦最佳的設定(L)",
        "sysdm.vfx.rad_appearance": "調整為最佳外觀(B)",
        "sysdm.vfx.rad_performance": "調整為最佳效能(P)",
        "sysdm.vfx.rad_custom": "自訂(C):",
        "sysdm.vfx.opt_desktop_anim": "視窗內的動畫控制項與元素 (GNOME 動畫)",
        "sysdm.vfx.opt_glass_transp": "啟用透明 Aero 玻璃邊框",
        "sysdm.vfx.opt_win_anim": "最小化與最大化視窗時顯示動畫",
        "sysdm.vfx.opt_aero_peek": "啟用 Aero Peek 即時桌面預覽",
        "sysdm.vfx.opt_blur": "啟用視窗與工作列即時毛玻璃模糊",
        "sysdm.vfx.opt_shadows": "在視窗下方顯示陰影與懸停光暈",
    },
    "ja": {
        "sysdm.title": "システムのプロパティ",
        "sysdm.tab.computer_name": "コンピューター名",
        "sysdm.tab.hardware": "ハードウェア",
        "sysdm.tab.advanced": "詳細設定",
        "sysdm.tab.protection": "システムの保護",
        "sysdm.tab.remote": "リモート",
        "sysdm.ok": "OK",
        "sysdm.cancel": "キャンセル",
        "sysdm.apply": "適用(A)",
        "sysdm.cn.intro": "Linux は、ネットワーク上でこのコンピューターを識別するために次の情報を使用します。",
        "sysdm.cn.full_name": "フル コンピューター名:",
        "sysdm.cn.workgroup": "ワークグループ:",
        "sysdm.cn.chassis": "シャーシ:",
        "sysdm.cn.change_desc": "このコンピューターの名前を変更するには、[変更] をクリックします。",
        "sysdm.cn.change_btn": "変更(C)...",
        "sysdm.cn.prompt_title": "コンピューター名の変更",
        "sysdm.cn.prompt_label": "新しいホスト名を入力してください (英数字とハイフン):",
        "sysdm.cn.invalid": "ホスト名 \"{host}\" は無効です。英数字とハイフンのみを使用してください。",
        "sysdm.cn.updated": "ホスト名を \"{host}\" に更新しました。",
        "sysdm.cn.failed": "ホスト名を更新できませんでした:\n{error}",
        "sysdm.hw.devmgr_group": "デバイス マネージャー",
        "sysdm.hw.devmgr_desc": "デバイス マネージャーは、コンピューターにインストールされているすべてのハードウェアを一覧表示します。",
        "sysdm.hw.platform": "システム プラットフォーム:",
        "sysdm.hw.processor": "プロセッサ:",
        "sysdm.hw.pci_hdr": "検出された PCI / ハードウェア デバイス:",
        "sysdm.hw.no_pci": "この環境では PCI デバイス一覧を取得できません。",
        "sysdm.adv.perf_group": "パフォーマンス",
        "sysdm.adv.perf_desc": "視覚効果、プロセッサのスケジュール、メモリ使用、および仮想メモリ。",
        "sysdm.adv.perf_mem": "メモリ: {ram:.2f} GB RAM  ·  スワップ: {swap} MB",
        "sysdm.adv.perf_btn": "設定(S)...",
        "sysdm.adv.profiles_group": "ユーザー プロファイル",
        "sysdm.adv.profiles_desc": "現在のユーザー: {user} ({home})",
        "sysdm.adv.startup_group": "起動と回復",
        "sysdm.adv.startup_desc": "カーネル: Linux {kernel}  ·  既定ターゲット: {target}",
        "sysdm.adv.env_btn": "環境変数(N)...",
        "sysdm.prot.group": "保護設定",
        "sysdm.prot.desc": "システムの復元ポイントに使用可能なドライブと Linux スナップショット ツール。",
        "sysdm.prot.tools": "インストール済みスナップショット ツール: {tools}",
        "sysdm.prot.tools_none": "スナップショット ツール (snapper / timeshift / btrfs) が見つかりません。",
        "sysdm.prot.drive_row": "{mount} — 使用 {used} GB / 合計 {total} GB (空き {free} GB)",
        "sysdm.rem.assist_group": "リモート アシスタンス",
        "sysdm.rem.assist_chk": "このコンピューターへのリモート アシスタンス接続を許可する(R)",
        "sysdm.rem.rdp_group": "リモート デスクトップと SSH",
        "sysdm.rem.rdp_off": "このコンピューターへの接続を許可しない(D)",
        "sysdm.rem.rdp_any": "すべてのバージョンのリモート デスクトップを実行しているコンピューターからの接続を許可する(L)",
        "sysdm.rem.rdp_nla": "ネットワーク レベル認証でリモート デスクトップを実行しているコンピューターからの接続のみ許可する(N)",
        "sysdm.rem.status": "SSH デーモン (sshd): {sshd}  ·  GNOME リモート デスクトップ: {grd}",
        "sysdm.rem.applying": "リモート アクセス設定を適用しています...",
        "sysdm.rem.failed": "リモート デスクトップ設定を適用できませんでした:\n{error}",
        "sysdm.env.title": "環境変数",
        "sysdm.env.user_group": "{user} のユーザー環境変数(U)",
        "sysdm.env.sys_group": "システム環境変数(S)",
        "sysdm.env.col_var": "変数",
        "sysdm.env.col_val": "値",
        "sysdm.env.btn_new": "新規(N)...",
        "sysdm.env.btn_edit": "編集(E)...",
        "sysdm.env.btn_delete": "削除(D)",
        "sysdm.env.new_title": "新しいユーザー変数",
        "sysdm.env.edit_title": "ユーザー変数の編集",
        "sysdm.env.var_name": "変数名(N):",
        "sysdm.env.var_value": "変数値(V):",
        "sysdm.env.invalid_name": "無効な変数名 \"{name}\" です。英数字とアンダースコアのみを使用してください。",
        "sysdm.env.save_failed": "~/.config/environment.d/90-aero7.conf を保存できませんでした:\n{error}",
        "sysdm.env.empty": "(~/.config/environment.d/90-aero7.conf にカスタム ユーザー変数はありません)",
        "sysdm.vfx.title": "パフォーマンス オプション",
        "sysdm.vfx.tab": "視覚効果",
        "sysdm.vfx.intro": "このコンピューターでの Aero7 Glass のデザインとパフォーマンスに適用する設定を選択してください。",
        "sysdm.vfx.rad_auto": "コンピューターに応じて最適なものを自動的に選択する(L)",
        "sysdm.vfx.rad_appearance": "デザインを優先する(B)",
        "sysdm.vfx.rad_performance": "パフォーマンスを優先する(P)",
        "sysdm.vfx.rad_custom": "カスタム(C):",
        "sysdm.vfx.opt_desktop_anim": "ウィンドウ内のコントロールと要素をアニメーション表示する (GNOME アニメーション)",
        "sysdm.vfx.opt_glass_transp": "半透明の Aero グラスを有効にする",
        "sysdm.vfx.opt_win_anim": "最小化および最大化するときにウィンドウをアニメーション表示する",
        "sysdm.vfx.opt_aero_peek": "Aero Peek のライブ デスクトップ プレビューを有効にする",
        "sysdm.vfx.opt_blur": "サーフェス背後のリアルタイムすりガラスぼかしを有効にする",
        "sysdm.vfx.opt_shadows": "ウィンドウの下に影とホバー グローを表示する",
    },
    "ko": {
        "sysdm.title": "시스템 속성",
        "sysdm.tab.computer_name": "컴퓨터 이름",
        "sysdm.tab.hardware": "하드웨어",
        "sysdm.tab.advanced": "고급",
        "sysdm.tab.protection": "시스템 보호",
        "sysdm.tab.remote": "원격",
        "sysdm.ok": "확인",
        "sysdm.cancel": "취소",
        "sysdm.apply": "적용(A)",
        "sysdm.cn.intro": "Linux에서는 네트워크에서 이 컴퓨터를 식별하기 위해 다음 정보를 사용합니다.",
        "sysdm.cn.full_name": "전체 컴퓨터 이름:",
        "sysdm.cn.workgroup": "작업 그룹:",
        "sysdm.cn.chassis": "섀시:",
        "sysdm.cn.change_desc": "이 컴퓨터의 이름을 바꾸려면 [변경]을 클릭하십시오.",
        "sysdm.cn.change_btn": "변경(C)...",
        "sysdm.cn.prompt_title": "컴퓨터 이름 변경",
        "sysdm.cn.prompt_label": "새 호스트 이름을 입력하십시오 (영문자, 숫자, 하이픈):",
        "sysdm.cn.invalid": "잘못된 호스트 이름 \"{host}\"입니다. 영문자, 숫자, 하이픈만 사용하십시오.",
        "sysdm.cn.updated": "호스트 이름이 \"{host}\"(으)로 업데이트되었습니다.",
        "sysdm.cn.failed": "호스트 이름을 업데이트할 수 없습니다:\n{error}",
        "sysdm.hw.devmgr_group": "장치 관리자",
        "sysdm.hw.devmgr_desc": "장치 관리자에는 컴퓨터에 설치된 모든 하드웨어 장치가 나열됩니다.",
        "sysdm.hw.platform": "시스템 플랫폼:",
        "sysdm.hw.processor": "프로세서:",
        "sysdm.hw.pci_hdr": "검색된 PCI / 하드웨어 장치:",
        "sysdm.hw.no_pci": "이 환경에서는 PCI 장치 목록을 가져올 수 없습니다.",
        "sysdm.adv.perf_group": "성능",
        "sysdm.adv.perf_desc": "시각 효과, 프로세서 일정, 메모리 사용 및 가상 메모리.",
        "sysdm.adv.perf_mem": "메모리: {ram:.2f} GB RAM  ·  스왑: {swap} MB",
        "sysdm.adv.perf_btn": "설정(S)...",
        "sysdm.adv.profiles_group": "사용자 프로필",
        "sysdm.adv.profiles_desc": "현재 사용자: {user} ({home})",
        "sysdm.adv.startup_group": "시작 및 복구",
        "sysdm.adv.startup_desc": "커널: Linux {kernel}  ·  기본 대상: {target}",
        "sysdm.adv.env_btn": "환경 변수(N)...",
        "sysdm.prot.group": "보호 설정",
        "sysdm.prot.desc": "시스템 복원 지점에 사용할 수 있는 드라이브 및 Linux 스냅샷 도구입니다.",
        "sysdm.prot.tools": "설치된 스냅샷 도구: {tools}",
        "sysdm.prot.tools_none": "스냅샷 관리자(snapper / timeshift / btrfs)가 감지되지 않았습니다.",
        "sysdm.prot.drive_row": "{mount} — 사용 {used} GB / 전체 {total} GB (여유 {free} GB)",
        "sysdm.rem.assist_group": "원격 지원",
        "sysdm.rem.assist_chk": "이 컴퓨터에 대한 원격 지원 연결 허용(R)",
        "sysdm.rem.rdp_group": "원격 데스크톱 및 SSH",
        "sysdm.rem.rdp_off": "이 컴퓨터에 대한 연결 허용 안 함(D)",
        "sysdm.rem.rdp_any": "모든 버전의 원격 데스크톱을 실행 중인 컴퓨터에서 연결 허용(L)",
        "sysdm.rem.rdp_nla": "네트워크 수준 인증을 사용하여 원격 데스크톱을 실행 중인 컴퓨터에서만 연결 허용(N)",
        "sysdm.rem.status": "SSH 데몬 (sshd): {sshd}  ·  GNOME 원격 데스크톱: {grd}",
        "sysdm.rem.applying": "원격 액세스 설정을 적용하는 중...",
        "sysdm.rem.failed": "원격 데스크톱 설정을 적용할 수 없습니다:\n{error}",
        "sysdm.env.title": "환경 변수",
        "sysdm.env.user_group": "{user}에 대한 사용자 변수(U)",
        "sysdm.env.sys_group": "시스템 변수(S)",
        "sysdm.env.col_var": "변수",
        "sysdm.env.col_val": "값",
        "sysdm.env.btn_new": "새로 만들기(N)...",
        "sysdm.env.btn_edit": "편집(E)...",
        "sysdm.env.btn_delete": "삭제(D)",
        "sysdm.env.new_title": "새 사용자 변수",
        "sysdm.env.edit_title": "사용자 변수 편집",
        "sysdm.env.var_name": "변수 이름(N):",
        "sysdm.env.var_value": "변수 값(V):",
        "sysdm.env.invalid_name": "잘못된 변수 이름 \"{name}\"입니다. 영문자, 숫자 및 밑줄만 사용하십시오.",
        "sysdm.env.save_failed": "~/.config/environment.d/90-aero7.conf 파일을 저장할 수 없습니다:\n{error}",
        "sysdm.env.empty": "(~/.config/environment.d/90-aero7.conf에 사용자 정의 변수가 없습니다)",
        "sysdm.vfx.title": "성능 옵션",
        "sysdm.vfx.tab": "시각 효과",
        "sysdm.vfx.intro": "이 컴퓨터의 Aero7 Glass 모양 및 성능에 사용할 설정을 선택하십시오.",
        "sysdm.vfx.rad_auto": "내 컴퓨터에 가장 좋은 설정을 자동으로 선택(L)",
        "sysdm.vfx.rad_appearance": "최적 모양으로 조정(B)",
        "sysdm.vfx.rad_performance": "최적 성능으로 조정(P)",
        "sysdm.vfx.rad_custom": "사용자 지정(C):",
        "sysdm.vfx.opt_desktop_anim": "창 내부의 컨트롤 및 요소 애니메이션 (GNOME 애니메이션)",
        "sysdm.vfx.opt_glass_transp": "투명 Aero 유리 테두리 사용",
        "sysdm.vfx.opt_win_anim": "창을 최소화하거나 최대화할 때 애니메이션 표시",
        "sysdm.vfx.opt_aero_peek": "Aero Peek 실시간 바탕 화면 미리 보기 사용",
        "sysdm.vfx.opt_blur": "표면 뒤 실시간 반투명 흐림 효과 사용",
        "sysdm.vfx.opt_shadows": "창 아래 그림자 및 호버 광채 표시",
    },
}


# ---------------------------------------------------------------------------
# Pure Testable Helpers: Hostname, environment.d, Remote Commands, Visual FX
# ---------------------------------------------------------------------------

_HOSTNAME_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?$")
_ENV_VAR_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_ENV_NEEDS_QUOTE_RE = re.compile(r'[\s#"\'\\$\r\n]')


def is_valid_hostname(name: str) -> bool:
    """Validate RFC 1123 single-label hostname for `hostnamectl set-hostname`."""
    return bool(_HOSTNAME_RE.match((name or "").strip()))


def is_valid_env_var_name(name: str) -> bool:
    """Validate POSIX environment variable identifier."""
    return bool(_ENV_VAR_NAME_RE.match((name or "").strip()))


_ENV_UNESCAPE_MAP = {'"': '"', "\\": "\\", "n": "\n", "t": "\t", "r": "\r"}


def _unescape_double_quoted(inner: str) -> str:
    return re.sub(r"\\(.)", lambda m: _ENV_UNESCAPE_MAP.get(m.group(1), "\\" + m.group(1)), inner)


def parse_env_d_text(text: str) -> dict[str, str]:
    """Parse systemd `environment.d(5)` `KEY=VALUE` configuration text into a dict."""
    out: dict[str, str] = {}
    for raw_line in (text or "").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export ") and "=" in line:
            line = line[7:].strip()
        if "=" not in line:
            continue
        key_raw, val_raw = line.split("=", 1)
        key = key_raw.strip()
        if not is_valid_env_var_name(key):
            continue
        val = val_raw.strip()
        if len(val) >= 2 and val[0] == '"' and val[-1] == '"':
            val = _unescape_double_quoted(val[1:-1])
        elif len(val) >= 2 and val[0] == "'" and val[-1] == "'":
            val = val[1:-1]
        out[key] = val
    return out


def parse_env_d_file(path: Path | str) -> dict[str, str]:
    """Load and parse a systemd `environment.d` `.conf` file (returns `{}` if missing)."""
    p = Path(path)
    if not p.is_file():
        return {}
    try:
        return parse_env_d_text(p.read_text(encoding="utf-8", errors="replace"))
    except OSError:
        return {}


def format_env_d_text(env_vars: Mapping[str, str]) -> str:
    """Serialize a mapping of environment variables into systemd `environment.d(5)` LF text."""
    lines = [
        "# Managed by Aero7 Control Panel (System Properties -> Environment Variables)",
    ]
    for key in sorted(env_vars.keys()):
        if not is_valid_env_var_name(key):
            raise ValueError(f"Invalid environment variable name: {key!r}")
        val = str(env_vars[key])
        if not val or _ENV_NEEDS_QUOTE_RE.search(val):
            escaped = (
                val.replace("\\", r"\\")
                .replace('"', r"\"")
                .replace("\n", r"\n")
                .replace("\t", r"\t")
            )
            lines.append(f'{key}="{escaped}"')
        else:
            lines.append(f"{key}={val}")
    return "\n".join(lines) + "\n"


def write_env_d_file(path: Path | str, env_vars: Mapping[str, str]) -> None:
    """Atomically write a systemd `environment.d` `.conf` file using pure Unix LF."""
    p = Path(path)
    content = format_env_d_text(env_vars)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="\n",
            dir=str(p.parent),
            prefix=f".{p.name}.",
            suffix=".tmp",
            delete=False,
        ) as tf:
            tmp_path = tf.name
            tf.write(content)
            tf.flush()
            try:
                os.fsync(tf.fileno())
            except OSError:
                pass
        os.replace(tmp_path, str(p))
        tmp_path = None
    finally:
        if tmp_path is not None:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass


def build_remote_apply_commands(
    allow_assist: bool,
    rdp_mode: str,
    *,
    has_grdctl: bool | None = None,
    has_systemctl: bool | None = None,
    has_pkexec: bool | None = None,
) -> list[list[str]]:
    """
    Build deterministic argv commands to enable/disable GNOME Remote Desktop (`grdctl` /
    `systemctl --user`) or fallback `sshd` according to the Remote tab controls.
    """
    mode = (rdp_mode or "off").strip().lower()
    if mode not in ("off", "any", "nla"):
        raise ValueError(f"Invalid Remote Desktop mode: {rdp_mode!r}")

    grdctl_ok = bool(shutil.which("grdctl")) if has_grdctl is None else bool(has_grdctl)
    sysd_ok = bool(shutil.which("systemctl")) if has_systemctl is None else bool(has_systemctl)
    pkexec_ok = bool(shutil.which("pkexec")) if has_pkexec is None else bool(has_pkexec)

    cmds: list[list[str]] = []
    rdp_enabled = mode in ("any", "nla")

    if grdctl_ok:
        cmds.append(["grdctl", "rdp", "enable" if rdp_enabled else "disable"])
        if sysd_ok:
            if rdp_enabled or allow_assist:
                cmds.append(["systemctl", "--user", "enable", "--now", "gnome-remote-desktop.service"])
            else:
                cmds.append(["systemctl", "--user", "disable", "--now", "gnome-remote-desktop.service"])
    elif sysd_ok:
        if rdp_enabled or allow_assist:
            cmds.append(["systemctl", "--user", "enable", "--now", "gnome-remote-desktop.service"])
            if rdp_enabled:
                ssh_cmd = ["systemctl", "enable", "--now", "sshd"]
                cmds.append(["pkexec", *ssh_cmd] if pkexec_ok else ssh_cmd)
        else:
            cmds.append(["systemctl", "--user", "disable", "--now", "gnome-remote-desktop.service"])
            ssh_cmd = ["systemctl", "disable", "--now", "sshd"]
            cmds.append(["pkexec", *ssh_cmd] if pkexec_ok else ssh_cmd)

    return cmds


def _schema_has_key_safe(gs: Any, key: str) -> bool:
    if gs is None:
        return False
    try:
        props = getattr(gs, "props", None)
        schema = getattr(props, "settings_schema", None) if props is not None else None
        if schema is not None and hasattr(schema, "has_key"):
            return bool(schema.has_key(key))
    except Exception:
        return False
    has_key_fn = getattr(gs, "has_key", None)
    if callable(has_key_fn):
        try:
            return bool(has_key_fn(key))
        except Exception:
            return False
    return True


def _load_schema_safe(schema_id: str) -> Any | None:
    if Gio is None:
        return None
    try:
        src = Gio.SettingsSchemaSource.get_default()
        if src and src.lookup(schema_id, True):
            return Gio.Settings.new(schema_id)
    except Exception:
        pass
    return None


def compute_visual_effects_preset(
    preset: str,
    current: Mapping[str, bool] | None = None,
) -> dict[str, bool]:
    """Compute the boolean map for Visual Effects presets (`auto`, `appearance`, `performance`, `custom`)."""
    p = (preset or "auto").strip().lower()
    if p == "appearance":
        return {eid: True for eid, _s, _k, _lbl, _d in VISUAL_EFFECT_SPECS}
    if p == "performance":
        return {eid: False for eid, _s, _k, _lbl, _d in VISUAL_EFFECT_SPECS}
    if p == "auto":
        return {eid: bool(default_val) for eid, _s, _k, _lbl, default_val in VISUAL_EFFECT_SPECS}
    if p == "custom":
        base = {eid: bool(default_val) for eid, _s, _k, _lbl, default_val in VISUAL_EFFECT_SPECS}
        if current:
            for eid in base:
                if eid in current:
                    base[eid] = bool(current[eid])
        return base
    raise ValueError(f"Unsupported Visual Effects preset: {preset!r}")


def detect_visual_effects_preset(state: Mapping[str, bool]) -> str:
    """Classify a Visual Effects boolean map into `appearance`, `performance`, or `custom`."""
    vals = [bool(state.get(eid, default_val)) for eid, _s, _k, _lbl, default_val in VISUAL_EFFECT_SPECS]
    if all(vals):
        return "appearance"
    if not any(vals):
        return "performance"
    return "custom"


def read_visual_effects_state(
    *,
    iface_gs: Any | None = None,
    aero7_gs: Any | None = None,
) -> dict[str, bool]:
    """Read live Visual Effects flags from GNOME interface + Aero7 Glass GSettings safely."""
    i_gs = iface_gs if iface_gs is not None else _load_schema_safe(GNOME_INTERFACE_SCHEMA)
    a_gs = aero7_gs if aero7_gs is not None else load_aero7_gsettings()

    result: dict[str, bool] = {}
    for eid, schema_id, key, _lbl, default_val in VISUAL_EFFECT_SPECS:
        gs = i_gs if schema_id == GNOME_INTERFACE_SCHEMA else a_gs
        val = default_val
        if gs is not None:
            try:
                if _schema_has_key_safe(gs, key):
                    val = bool(gs.get_boolean(key))
                elif key == "enable-blur" and _schema_has_key_safe(gs, "blur-radius"):
                    val = int(gs.get_int("blur-radius")) > 0
                elif key == "enable-window-shadows" and _schema_has_key_safe(gs, "enable-hot-track-glow"):
                    val = bool(gs.get_boolean("enable-hot-track-glow"))
            except Exception:
                val = default_val
        result[eid] = val
    return result


def apply_visual_effects_state(
    state: Mapping[str, bool],
    *,
    iface_gs: Any | None = None,
    aero7_gs: Any | None = None,
) -> dict[str, bool]:
    """Write Visual Effects flags directly to GNOME interface + Aero7 Glass GSettings safely."""
    i_gs = iface_gs if iface_gs is not None else _load_schema_safe(GNOME_INTERFACE_SCHEMA)
    a_gs = aero7_gs if aero7_gs is not None else load_aero7_gsettings()

    applied: dict[str, bool] = {}
    for eid, schema_id, key, _lbl, default_val in VISUAL_EFFECT_SPECS:
        val = bool(state.get(eid, default_val))
        gs = i_gs if schema_id == GNOME_INTERFACE_SCHEMA else a_gs
        if gs is not None:
            try:
                if _schema_has_key_safe(gs, key):
                    gs.set_boolean(key, val)
                    applied[eid] = val
                elif key == "enable-blur":
                    if _schema_has_key_safe(gs, "enable-window-glass"):
                        gs.set_boolean("enable-window-glass", val)
                    if _schema_has_key_safe(gs, "blur-radius"):
                        gs.set_int("blur-radius", 10 if val else 0)
                    if _schema_has_key_safe(gs, "window-blur-radius"):
                        gs.set_int("window-blur-radius", 6 if val else 0)
                    applied[eid] = val
                elif key == "enable-window-shadows" and _schema_has_key_safe(gs, "enable-hot-track-glow"):
                    gs.set_boolean("enable-hot-track-glow", val)
                    applied[eid] = val
            except Exception:
                pass
    return applied


def resolve_sysdm_i18n(i18n: Any | None = None, settings: Any | None = None) -> BaseI18n:
    gs = settings if settings is not None else getattr(i18n, "settings", None)
    if gs is None:
        gs = load_aero7_gsettings()
    merged: dict[str, dict[str, str]] = {}
    for lang, tbl in SYSDM_STRINGS.items():
        base = dict(_CP_STRINGS.get(lang, {})) if isinstance(_CP_STRINGS, dict) else {}
        base.update(tbl)
        merged[lang] = base
    local = BaseI18n(merged, gs)
    caller_lang = getattr(i18n, "lang", None)
    if isinstance(caller_lang, str) and caller_lang:
        local.lang = normalize_lang(caller_lang)
    return local


# ---------------------------------------------------------------------------
# System Protection Snapshot / Restore-Point Parsers & Detectors (Pure Stdlib)
# ---------------------------------------------------------------------------

_TIMESHIFT_ROW_RE = re.compile(
    r"^\s*\d+\s*>\s*(\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2})\s+(\S+)\s*(.*)$"
)
_BTRFS_SNAP_RE = re.compile(
    r"ID\s+(\d+)\s+.*?(?:otime\s+(\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2})\s+)?.*?path\s+(.+)$"
)


def parse_snapper_list(text: str) -> list[dict[str, str]]:
    """Parse `snapper list` / `snapper -c root list` output into restore-point dicts."""
    points: list[dict[str, str]] = []
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line or "|" not in line:
            continue
        if set(line.replace("|", "").replace("+", "").replace("-", "").strip()) == set():
            continue
        cols = [c.strip() for c in line.split("|")]
        if len(cols) < 4:
            continue
        snap_id = cols[0].rstrip("*+- ")
        if not snap_id.isdigit() or snap_id == "0":
            continue
        snap_type = cols[1]
        if len(cols) >= 7:
            date_str = cols[3]
            desc = cols[6]
        else:
            date_str = cols[2]
            desc = cols[3]
        if desc.lower() == "current" and not date_str:
            continue
        points.append(
            {
                "id": snap_id,
                "provider": "snapper",
                "type": snap_type or "single",
                "date": date_str or "—",
                "description": desc or f"Snapshot #{snap_id}",
            }
        )
    return points


def parse_timeshift_list(text: str) -> list[dict[str, str]]:
    """Parse `timeshift --list` output into restore-point dicts."""
    points: list[dict[str, str]] = []
    for raw in (text or "").splitlines():
        m = _TIMESHIFT_ROW_RE.match(raw)
        if not m:
            continue
        snap_name, tags, desc = m.groups()
        date_fmt = snap_name.replace("_", " ", 1)
        if " " in date_fmt:
            d_part, t_part = date_fmt.split(" ", 1)
            date_fmt = f"{d_part} {t_part.replace('-', ':')}"
        points.append(
            {
                "id": snap_name,
                "provider": "timeshift",
                "type": tags.strip() or "O",
                "date": date_fmt,
                "description": (desc or "").strip() or snap_name,
            }
        )
    return points


def parse_btrfs_subvolume_list(text: str) -> list[dict[str, str]]:
    """Parse `btrfs subvolume list -s /` output into restore-point dicts."""
    points: list[dict[str, str]] = []
    for raw in (text or "").splitlines():
        line = raw.strip()
        m = _BTRFS_SNAP_RE.match(line)
        if not m:
            continue
        sub_id, otime, path = m.groups()
        points.append(
            {
                "id": sub_id,
                "provider": "btrfs",
                "type": "snapshot",
                "date": (otime or "").strip() or "—",
                "description": path.strip(),
            }
        )
    return points


def parse_lvm_snapshots(text: str) -> list[dict[str, str]]:
    """Parse `lvs --noheadings --separator=| -o lv_name,vg_name,origin,lv_size,lv_time`."""
    points: list[dict[str, str]] = []
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line or "|" not in line:
            continue
        cols = [c.strip() for c in line.split("|")]
        if len(cols) < 3:
            continue
        lv_name, vg_name, origin = cols[0], cols[1], cols[2]
        if not origin:
            continue
        lv_size = cols[3] if len(cols) > 3 else ""
        lv_time = cols[4] if len(cols) > 4 else ""
        points.append(
            {
                "id": f"{vg_name}/{lv_name}" if vg_name else lv_name,
                "provider": "lvm",
                "type": f"origin:{origin}",
                "date": lv_time or "—",
                "description": f"{vg_name}/{lv_name} ({lv_size})".strip(),
            }
        )
    return points


def _probe_cmd_ro(argv: list[str], timeout: float = 4.0) -> tuple[int, str, str]:
    try:
        res = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        return int(res.returncode), res.stdout or "", res.stderr or ""
    except (OSError, subprocess.SubprocessError) as exc:
        return 127, "", str(exc)


def detect_restore_providers(
    *,
    which_fn: Callable[[str], str | None] = shutil.which,
    run_fn: Callable[[list[str]], tuple[int, str, str]] | None = None,
    volumes: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """
    Pure read-only probe for Linux system restore/snapshot providers:
    `snapper`, `timeshift`, `btrfs` subvolumes, and `lvm` snapshots.
    """
    runner = run_fn or (lambda argv: _probe_cmd_ro(argv, timeout=4.0))
    installed: list[str] = []
    active_provider: str | None = None
    configured = False
    restore_points: list[dict[str, str]] = []

    # 1. Snapper
    if which_fn("snapper"):
        installed.append("snapper")
        rc_cfg, out_cfg, _ = runner(["snapper", "list-configs"])
        has_cfg = rc_cfg == 0 and any("|" in ln and "/" in ln for ln in out_cfg.splitlines())
        rc_ls, out_ls, _ = runner(["snapper", "-c", "root", "list"])
        if rc_ls != 0:
            rc_ls, out_ls, _ = runner(["snapper", "list"])
        pts = parse_snapper_list(out_ls) if rc_ls == 0 else []
        if has_cfg or pts:
            active_provider = "snapper"
            configured = True
            restore_points.extend(pts)

    # 2. Timeshift
    if which_fn("timeshift"):
        installed.append("timeshift")
        rc_ts, out_ts, _ = runner(["timeshift", "--list"])
        pts = parse_timeshift_list(out_ts) if rc_ts == 0 else []
        if pts or (rc_ts == 0 and "snapshots" in out_ts.lower()):
            if active_provider is None:
                active_provider = "timeshift"
            if pts:
                configured = True
            restore_points.extend(pts)

    # 3. Btrfs snapshots
    if which_fn("btrfs"):
        installed.append("btrfs")
        rc_bt, out_bt, _ = runner(["btrfs", "subvolume", "list", "-s", "/"])
        pts = parse_btrfs_subvolume_list(out_bt) if rc_bt == 0 else []
        if pts:
            if active_provider is None:
                active_provider = "btrfs"
            configured = True
            restore_points.extend(pts)

    # 4. LVM snapshots
    if which_fn("lvs"):
        installed.append("lvm")
        rc_lv, out_lv, _ = runner(
            ["lvs", "--noheadings", "--separator=|", "-o", "lv_name,vg_name,origin,lv_size,lv_time"]
        )
        pts = parse_lvm_snapshots(out_lv) if rc_lv == 0 else []
        if pts:
            if active_provider is None:
                active_provider = "lvm"
            configured = True
            restore_points.extend(pts)

    vol_list = list(volumes) if volumes else [{"mount": "/", "used_gb": 0.0, "total_gb": 0.0, "free_gb": 0.0}]
    drives: list[dict[str, Any]] = []
    for vol in vol_list:
        mp = str(vol.get("mount") or "/")
        label = "Local Disk (/)" if mp == "/" else f"Volume ({mp})"
        prot_on = bool(configured and mp == "/")
        drives.append(
            {
                "mount": mp,
                "label": label,
                "protection_on": prot_on,
                "used_gb": float(vol.get("used_gb") or 0.0),
                "total_gb": float(vol.get("total_gb") or 0.0),
                "free_gb": float(vol.get("free_gb") or 0.0),
            }
        )

    if configured and active_provider:
        status_note = f"{active_provider} ({len(restore_points)} restore points)"
    elif installed:
        status_note = f"Installed ({', '.join(installed)}), not yet configured"
    else:
        status_note = "No snapshot provider installed"

    return {
        "providers": installed,
        "active_provider": active_provider,
        "configured": configured,
        "protection_on": configured,
        "restore_points": restore_points,
        "drives": drives,
        "status_note": status_note,
    }


def sanitize_restore_description(description: str) -> str:
    """Validate and clean a user-entered restore point description."""
    cleaned = re.sub(r"[\x00-\x1f\x7f]+", " ", (description or "")).strip()
    if not cleaned:
        raise ValueError("Restore point description cannot be empty")
    if cleaned.startswith("-"):
        raise ValueError("Restore point description cannot start with '-'")
    return cleaned[:120]


def build_create_restore_point_cmd(provider: str, description: str) -> list[str]:
    """Build safe list-form `pkexec` command to create a restore point (zero XDG_RUNTIME_DIR)."""
    prov = (provider or "").strip().lower()
    desc = sanitize_restore_description(description)
    if prov == "snapper":
        return ["pkexec", "snapper", "create", "--description", desc]
    if prov == "timeshift":
        return ["pkexec", "timeshift", "--create", "--comments", desc]
    raise ValueError(f"Unsupported restore point provider for creation: {provider!r}")


def build_configure_protection_cmd(provider: str, enable: bool, max_usage_pct: int = 10) -> list[str]:
    """Build safe non-destructive `pkexec` command to configure Snapper space limit / timeline."""
    prov = (provider or "").strip().lower()
    pct = max(1, min(50, int(max_usage_pct)))
    if prov == "snapper":
        if enable:
            return ["pkexec", "snapper", "-c", "root", "set-config", f"SPACE_LIMIT={pct / 100.0:.2f}"]
        return ["pkexec", "snapper", "-c", "root", "set-config", "TIMELINE_CREATE=no"]
    raise ValueError(f"Unsupported restore point provider for configuration: {provider!r}")


class Aero7ProtectionConfigureDialog(Aero7DialogWindow):
    """Win7 System Protection 'Configure...' modal for restore settings & disk space usage."""

    def __init__(
        self,
        parent: Any | None,
        prot_state: dict[str, Any],
        *,
        i18n: Any | None = None,
        on_changed: Callable[[], None] | None = None,
    ) -> None:
        if not _HAS_GTK:
            raise RuntimeError("GTK4 / PyGObject is required to instantiate Aero7ProtectionConfigureDialog")
        ensure_controlpanel_css()
        self.i18n = resolve_sysdm_i18n(i18n or getattr(parent, "i18n", None))
        self._prot = dict(prot_state)
        self._on_changed = on_changed
        self._destroyed = False
        t = self.i18n.t

        super().__init__(
            parent,
            title=t("sysprot.cfg.title"),
            icon_name="drive-harddisk",
            width=450,
            height=-1,
            modal=True,
            resizable=False,
            white_client=False,
        )
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        body.set_margin_top(12)
        body.set_margin_bottom(8)
        body.set_margin_start(14)
        body.set_margin_end(14)

        active_prov = self._prot.get("active_provider")
        prov_lbl = Gtk.Label(
            label=t("sysprot.provider_active", provider=active_prov)
            if active_prov
            else t("sysprot.provider_none"),
            xalign=0.0,
        )
        prov_lbl.add_css_class("cp-field-val-strong")
        prov_lbl.set_wrap(True)
        body.append(prov_lbl)

        grp_r = Gtk.Frame(label=t("sysprot.cfg.group"))
        grp_r.add_css_class("aero7-propsheet-groupbox")
        in_r = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        in_r.set_margin_top(8)
        in_r.set_margin_bottom(8)
        in_r.set_margin_start(10)
        in_r.set_margin_end(10)

        self.rad_on = Gtk.CheckButton(label=t("sysprot.cfg.turn_on"))
        self.rad_off = Gtk.CheckButton(label=t("sysprot.cfg.turn_off"))
        self.rad_off.set_group(self.rad_on)
        self.rad_on.set_active(bool(self._prot.get("protection_on")))
        self.rad_off.set_active(not bool(self._prot.get("protection_on")))
        in_r.append(self.rad_on)
        in_r.append(self.rad_off)
        grp_r.set_child(in_r)
        body.append(grp_r)

        grp_u = Gtk.Frame(label=t("sysprot.cfg.usage_group"))
        grp_u.add_css_class("aero7-propsheet-groupbox")
        in_u = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        in_u.set_margin_top(8)
        in_u.set_margin_bottom(8)
        in_u.set_margin_start(10)
        in_u.set_margin_end(10)

        u_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        u_row.append(Gtk.Label(label=t("sysprot.cfg.max_usage"), xalign=0.0))
        self.scale_usage = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 1, 50, 1)
        self.scale_usage.set_value(10)
        self.scale_usage.set_hexpand(True)
        self.lbl_pct = Gtk.Label(label="10%")
        self.scale_usage.connect(
            "value-changed",
            lambda s: self.lbl_pct.set_text(f"{int(round(s.get_value()))}%"),
        )
        u_row.append(self.scale_usage)
        u_row.append(self.lbl_pct)
        in_u.append(u_row)
        grp_u.set_child(in_u)
        body.append(grp_u)

        can_apply = active_prov == "snapper"
        if not can_apply:
            self.rad_on.set_sensitive(False)
            self.rad_off.set_sensitive(False)
            self.scale_usage.set_sensitive(False)
            hint_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            hint_box.add_css_class("cp-sysprot-hint-box")
            hl = Gtk.Label(label=t("sysprot.cfg.install_hint"), xalign=0.0)
            hl.set_wrap(True)
            hl.set_selectable(True)
            hint_box.append(hl)
            body.append(hint_box)

        self.client_box.append(body)
        actions = []
        if can_apply:
            actions.append((t("sysprot.cfg.apply"), lambda _b: self._on_apply(), True))
        actions.append((t("sysprot.cfg.close"), lambda _b: self.close(), not can_apply))
        footer, _ = make_dialog_footer(actions)
        self.client_box.append(footer)
        self.connect("destroy", lambda *_a: setattr(self, "_destroyed", True))

    def _on_apply(self) -> None:
        prov = str(self._prot.get("active_provider") or "")
        enable = bool(self.rad_on.get_active())
        pct = int(round(self.scale_usage.get_value()))
        try:
            cmd = build_configure_protection_cmd(prov, enable, pct)
        except ValueError as exc:
            show_aero7_info_dialog(self, self.i18n.t("sysprot.cfg.title"), str(exc))
            return

        def _worker() -> None:
            rc, out, err = _probe_cmd_ro(cmd, timeout=25.0)

            def _done() -> bool:
                if self._destroyed:
                    return False
                if rc == 0:
                    if callable(self._on_changed):
                        self._on_changed()
                    self.close()
                else:
                    msg = (err or out or f"Exit status {rc}").strip()
                    show_aero7_info_dialog(
                        self,
                        self.i18n.t("sysprot.cfg.title"),
                        self.i18n.t("sysprot.err_create", error=msg),
                    )
                return False

            GLib.idle_add(_done)

        threading.Thread(target=_worker, daemon=True, name="aero7-sysprot-cfg").start()


# ---------------------------------------------------------------------------
# Win7 Environment Variables Modal (`Aero7EnvVarsDialog`)
# ---------------------------------------------------------------------------

class Aero7EnvVarsDialog(Aero7DialogWindow):
    """
    Authentic Windows 7 Environment Variables modal dialog:
      - Top group: User variables persisted atomically in `~/.config/environment.d/90-aero7.conf`
        with `New...`, `Edit...`, and `Delete` actions.
      - Bottom group: Read-only System variables from `os.environ`.
    """

    def __init__(
        self,
        parent: Any | None,
        *,
        i18n: Any | None = None,
        env_path: Path | str = ENV_D_DEFAULT_PATH,
        username: str | None = None,
    ) -> None:
        if not _HAS_GTK:
            raise RuntimeError("GTK4 / PyGObject is required to instantiate Aero7EnvVarsDialog")
        ensure_controlpanel_css()
        self.i18n = resolve_sysdm_i18n(i18n or getattr(parent, "i18n", None))
        self.env_path = Path(env_path)
        self._username = username or os.environ.get("USER") or "user"
        self.user_vars: dict[str, str] = parse_env_d_file(self.env_path)
        self._selected_key: str | None = None
        self._row_key_map: dict[Any, str] = {}
        t = self.i18n.t

        super().__init__(
            parent,
            title=t("sysdm.env.title"),
            icon_name="computer",
            width=478,
            height=524,
            modal=True,
            resizable=True,
            white_client=False,
            close_on_escape=True,
        )
        self.add_css_class("cp-sysdm-env-dialog")

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        body.add_css_class("aero7-dialog-body")
        body.add_css_class("gray-bg")
        body.set_vexpand(True)

        # User variables GroupBox
        u_grp, u_in = Aero7PropertySheetDialog.make_groupbox(
            t("sysdm.env.user_group", user=self._username)
        )
        u_in.set_spacing(6)
        u_in.append(self._make_list_header(t("sysdm.env.col_var"), t("sysdm.env.col_val")))

        u_sunken = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        u_sunken.add_css_class("cp-win7-sunken-list")
        u_sw = Gtk.ScrolledWindow()
        u_sw.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        u_sw.set_min_content_height(132)
        u_sw.set_vexpand(True)
        self._user_listbox = Gtk.ListBox()
        self._user_listbox.add_css_class("cp-env-list")
        self._user_listbox.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self._user_listbox.connect("row-selected", self._on_user_row_selected)
        self._user_listbox.connect("row-activated", lambda _lb, _r: self._open_var_editor(edit_mode=True))
        u_sw.set_child(self._user_listbox)
        u_sunken.append(u_sw)
        u_in.append(u_sunken)

        u_btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        u_btns.set_halign(Gtk.Align.END)
        self.btn_new = Gtk.Button(label=t("sysdm.env.btn_new"))
        self.btn_new.add_css_class("aero7-win7-btn")
        self.btn_new.connect("clicked", lambda _b: self._open_var_editor(edit_mode=False))
        u_btns.append(self.btn_new)

        self.btn_edit = Gtk.Button(label=t("sysdm.env.btn_edit"))
        self.btn_edit.add_css_class("aero7-win7-btn")
        self.btn_edit.set_sensitive(False)
        self.btn_edit.connect("clicked", lambda _b: self._open_var_editor(edit_mode=True))
        u_btns.append(self.btn_edit)

        self.btn_delete = Gtk.Button(label=t("sysdm.env.btn_delete"))
        self.btn_delete.add_css_class("aero7-win7-btn")
        self.btn_delete.set_sensitive(False)
        self.btn_delete.connect("clicked", lambda _b: self._delete_selected_var())
        u_btns.append(self.btn_delete)
        u_in.append(u_btns)
        body.append(u_grp)

        # System variables GroupBox (read-only from os.environ)
        s_grp, s_in = Aero7PropertySheetDialog.make_groupbox(t("sysdm.env.sys_group"))
        s_in.set_spacing(6)
        s_in.append(self._make_list_header(t("sysdm.env.col_var"), t("sysdm.env.col_val")))

        s_sunken = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        s_sunken.add_css_class("cp-win7-sunken-list")
        s_sw = Gtk.ScrolledWindow()
        s_sw.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        s_sw.set_min_content_height(132)
        s_sw.set_vexpand(True)
        sys_lb = Gtk.ListBox()
        sys_lb.add_css_class("cp-env-list")
        sys_lb.set_selection_mode(Gtk.SelectionMode.SINGLE)
        for k in sorted(os.environ.keys()):
            row = Gtk.ListBoxRow()
            row.set_child(self._make_kv_cell(k, os.environ.get(k, "")))
            sys_lb.append(row)
        s_sw.set_child(sys_lb)
        s_sunken.append(s_sw)
        s_in.append(s_sunken)
        body.append(s_grp)

        self.client_box.append(body)
        self.add_footer_buttons(
            [
                (t("sysdm.ok"), self._on_save_and_close, True),
                (t("sysdm.cancel"), self.close, False),
            ]
        )
        self._rebuild_user_rows()

    def _make_list_header(self, col1: str, col2: str) -> Gtk.Box:
        hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        hdr.add_css_class("cp-env-hdr")
        l1 = Gtk.Label(label=col1, xalign=0.0)
        l1.add_css_class("cp-field-key")
        l1.set_size_request(144, -1)
        l2 = Gtk.Label(label=col2, xalign=0.0)
        l2.add_css_class("cp-field-key")
        l2.set_hexpand(True)
        hdr.append(l1)
        hdr.append(l2)
        return hdr

    def _make_kv_cell(self, key: str, val: str) -> Gtk.Box:
        row_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        row_box.set_margin_top(2)
        row_box.set_margin_bottom(2)
        row_box.set_margin_start(6)
        row_box.set_margin_end(6)
        kl = Gtk.Label(label=key, xalign=0.0)
        kl.set_size_request(144, -1)
        kl.set_ellipsize(Pango.EllipsizeMode.END)
        vl = Gtk.Label(label=val, xalign=0.0)
        vl.set_hexpand(True)
        vl.set_ellipsize(Pango.EllipsizeMode.END)
        vl.set_tooltip_text(f"{key}={val}")
        row_box.append(kl)
        row_box.append(vl)
        return row_box

    def _rebuild_user_rows(self) -> None:
        while True:
            ch = self._user_listbox.get_first_child()
            if ch is None:
                break
            self._user_listbox.remove(ch)
        self._row_key_map.clear()
        self._selected_key = None
        self.btn_edit.set_sensitive(False)
        self.btn_delete.set_sensitive(False)

        if not self.user_vars:
            empty_row = Gtk.ListBoxRow()
            empty_row.set_selectable(False)
            lbl = Gtk.Label(label=self.i18n.t("sysdm.env.empty"), xalign=0.0)
            lbl.add_css_class("aero7-dialog-sub")
            lbl.set_margin_top(6)
            lbl.set_margin_bottom(6)
            lbl.set_margin_start(8)
            empty_row.set_child(lbl)
            self._user_listbox.append(empty_row)
            return

        for k in sorted(self.user_vars.keys()):
            row = Gtk.ListBoxRow()
            row.set_child(self._make_kv_cell(k, self.user_vars[k]))
            self._row_key_map[row] = k
            self._user_listbox.append(row)

    def _on_user_row_selected(self, _lb: Gtk.ListBox, row: Gtk.ListBoxRow | None) -> None:
        key = self._row_key_map.get(row) if row is not None else None
        self._selected_key = key
        has_sel = key is not None
        self.btn_edit.set_sensitive(has_sel)
        self.btn_delete.set_sensitive(has_sel)

    def _open_var_editor(self, *, edit_mode: bool) -> None:
        t = self.i18n.t
        orig_key = self._selected_key if edit_mode else None
        if edit_mode and not orig_key:
            return

        dlg = Aero7DialogWindow(
            self,
            title=t("sysdm.env.edit_title" if edit_mode else "sysdm.env.new_title"),
            icon_name="computer",
            width=410,
            height=-1,
            modal=True,
            resizable=False,
            white_client=False,
            close_on_escape=True,
        )
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        body.add_css_class("aero7-dialog-body")
        body.add_css_class("gray-bg")

        r1 = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        l1 = Gtk.Label(label=t("sysdm.env.var_name"), xalign=0.0)
        l1.set_size_request(110, -1)
        ent_name = Gtk.Entry()
        ent_name.set_hexpand(True)
        if orig_key:
            ent_name.set_text(orig_key)
        r1.append(l1)
        r1.append(ent_name)
        body.append(r1)

        r2 = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        l2 = Gtk.Label(label=t("sysdm.env.var_value"), xalign=0.0)
        l2.set_size_request(110, -1)
        ent_val = Gtk.Entry()
        ent_val.set_hexpand(True)
        if orig_key:
            ent_val.set_text(self.user_vars.get(orig_key, ""))
        r2.append(l2)
        r2.append(ent_val)
        body.append(r2)
        dlg.client_box.append(body)

        def _commit() -> None:
            new_key = ent_name.get_text().strip()
            new_val = ent_val.get_text()
            if not is_valid_env_var_name(new_key):
                show_aero7_info_dialog(
                    dlg,
                    title=t("sysdm.env.title"),
                    message=t("sysdm.env.invalid_name", name=new_key),
                    icon_name="dialog-warning",
                    ok_label=t("sysdm.ok"),
                )
                return
            if orig_key and orig_key != new_key:
                self.user_vars.pop(orig_key, None)
            self.user_vars[new_key] = new_val
            self._rebuild_user_rows()
            dlg.close()

        ent_name.connect("activate", lambda _e: _commit())
        ent_val.connect("activate", lambda _e: _commit())
        dlg.add_footer_buttons(
            [
                (t("sysdm.ok"), _commit, True),
                (t("sysdm.cancel"), dlg.close, False),
            ]
        )
        dlg.present()
        (ent_val if edit_mode else ent_name).grab_focus()

    def _delete_selected_var(self) -> None:
        if not self._selected_key:
            return
        self.user_vars.pop(self._selected_key, None)
        self._rebuild_user_rows()

    def _on_save_and_close(self) -> None:
        try:
            write_env_d_file(self.env_path, self.user_vars)
        except Exception as exc:
            t = self.i18n.t
            show_aero7_info_dialog(
                self,
                title=t("sysdm.env.title"),
                message=t("sysdm.env.save_failed", error=str(exc)),
                icon_name="dialog-error",
                ok_label=t("sysdm.ok"),
            )
            return
        self.close()


# ---------------------------------------------------------------------------
# Win7 Performance Options -> Visual Effects Modal (`Aero7VisualEffectsDialog`)
# ---------------------------------------------------------------------------

class Aero7VisualEffectsDialog(Aero7PropertySheetDialog):
    """
    Authentic Windows 7 `Performance Options -> Visual Effects` modal bound directly
    to `org.gnome.desktop.interface` and `org.gnome.shell.extensions.aero7-glass`.
    """

    def __init__(
        self,
        parent: Any | None,
        *,
        i18n: Any | None = None,
        iface_gs: Any | None = None,
        aero7_gs: Any | None = None,
    ) -> None:
        if not _HAS_GTK:
            raise RuntimeError("GTK4 / PyGObject is required to instantiate Aero7VisualEffectsDialog")
        ensure_controlpanel_css()
        self.i18n = resolve_sysdm_i18n(i18n or getattr(parent, "i18n", None))
        self._iface_gs = iface_gs
        self._aero7_gs = aero7_gs
        self._syncing = False
        self.effect_checks: dict[str, Gtk.CheckButton] = {}
        t = self.i18n.t

        super().__init__(
            parent,
            title=t("sysdm.vfx.title"),
            icon_name="preferences-desktop-effects",
            width=446,
            height=468,
            modal=True,
            resizable=False,
            ok_label=t("sysdm.ok"),
            cancel_label=t("sysdm.cancel"),
            apply_label=t("sysdm.apply"),
        )
        self.add_css_class("cp-sysdm-vfx-dialog")

        self.rad_auto: Gtk.CheckButton | None = None
        self.rad_appearance: Gtk.CheckButton | None = None
        self.rad_performance: Gtk.CheckButton | None = None
        self.rad_custom: Gtk.CheckButton | None = None

        self.add_tab(t("sysdm.vfx.tab"), self._build_visual_effects_tab())

    def _build_visual_effects_tab(self) -> Gtk.Widget:
        t = self.i18n.t
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)

        intro = Gtk.Label(label=t("sysdm.vfx.intro"), xalign=0.0)
        intro.set_wrap(True)
        page.append(intro)

        self.rad_auto = Gtk.CheckButton(label=t("sysdm.vfx.rad_auto"))
        self.rad_appearance = Gtk.CheckButton(label=t("sysdm.vfx.rad_appearance"))
        self.rad_performance = Gtk.CheckButton(label=t("sysdm.vfx.rad_performance"))
        self.rad_custom = Gtk.CheckButton(label=t("sysdm.vfx.rad_custom"))
        self.rad_appearance.set_group(self.rad_auto)
        self.rad_performance.set_group(self.rad_auto)
        self.rad_custom.set_group(self.rad_auto)

        for preset_id, rad in (
            ("auto", self.rad_auto),
            ("appearance", self.rad_appearance),
            ("performance", self.rad_performance),
            ("custom", self.rad_custom),
        ):
            rad.connect("toggled", self._on_preset_toggled, preset_id)
            page.append(rad)

        sunken = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        sunken.add_css_class("cp-win7-sunken-list")
        sunken.set_vexpand(True)

        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        sw.set_min_content_height(178)
        sw.set_vexpand(True)

        chk_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        chk_box.set_margin_top(6)
        chk_box.set_margin_bottom(6)
        chk_box.set_margin_start(8)
        chk_box.set_margin_end(8)

        live_state = read_visual_effects_state(iface_gs=self._iface_gs, aero7_gs=self._aero7_gs)
        self._syncing = True
        try:
            for eid, _schema_id, _key, lbl_key, default_val in VISUAL_EFFECT_SPECS:
                chk = Gtk.CheckButton(label=t(lbl_key))
                chk.set_active(bool(live_state.get(eid, default_val)))
                chk.connect("toggled", self._on_effect_toggled)
                self.effect_checks[eid] = chk
                chk_box.append(chk)

            detected = detect_visual_effects_preset(live_state)
            if detected == "appearance":
                self.rad_appearance.set_active(True)
            elif detected == "performance":
                self.rad_performance.set_active(True)
            else:
                self.rad_custom.set_active(True)
        finally:
            self._syncing = False

        sw.set_child(chk_box)
        sunken.append(sw)
        page.append(sunken)
        return page

    def _on_preset_toggled(self, btn: Gtk.CheckButton, preset_id: str) -> None:
        if self._syncing or not btn.get_active():
            return
        if preset_id in ("auto", "appearance", "performance"):
            target = compute_visual_effects_preset(preset_id)
            self._syncing = True
            try:
                for eid, val in target.items():
                    chk = self.effect_checks.get(eid)
                    if chk is not None:
                        chk.set_active(bool(val))
            finally:
                self._syncing = False
        self.set_dirty(True)

    def _on_effect_toggled(self, _btn: Gtk.CheckButton) -> None:
        if self._syncing:
            return
        self._syncing = True
        try:
            if self.rad_custom is not None:
                self.rad_custom.set_active(True)
        finally:
            self._syncing = False
        self.set_dirty(True)

    def get_current_effect_state(self) -> dict[str, bool]:
        return {eid: bool(chk.get_active()) for eid, chk in self.effect_checks.items()}

    def on_apply_changes(self) -> bool:
        apply_visual_effects_state(
            self.get_current_effect_state(),
            iface_gs=self._iface_gs,
            aero7_gs=self._aero7_gs,
        )
        return True


# ---------------------------------------------------------------------------
# Classic 5-Tab System Properties Sheet (`Aero7SystemPropertiesDialog`)
# ---------------------------------------------------------------------------

class Aero7SystemPropertiesDialog(Aero7PropertySheetDialog):
    """
    Authentic Windows 7 5-Tab System Properties Dialog (`sysdm.cpl`):
      0. Computer Name
      1. Hardware
      2. Advanced
      3. System Protection
      4. Remote
    """

    def __init__(
        self,
        parent: Any | None,
        *,
        initial_tab: int = 0,
        i18n: Any | None = None,
        info: dict[str, Any] | None = None,
    ) -> None:
        if not _HAS_GTK:
            raise RuntimeError("GTK4 / PyGObject is required to instantiate Aero7SystemPropertiesDialog")
        ensure_controlpanel_css()
        self._cp_win = parent
        self.i18n = resolve_sysdm_i18n(i18n or getattr(parent, "i18n", None))
        self.info = dict(info) if info is not None else collect_sysdm_info()
        t = self.i18n.t

        super().__init__(
            parent,
            title=t("sysdm.title"),
            icon_name="computer",
            width=468,
            height=520,
            modal=True,
            resizable=False,
            ok_label=t("sysdm.ok"),
            cancel_label=t("sysdm.cancel"),
            apply_label=t("sysdm.apply"),
        )
        self.add_css_class("cp-sysdm-dialog")
        self._lbl_hostname: Any | None = None
        self._btn_change_host: Any | None = None
        self.chk_remote_assist: Any | None = None
        self.rad_rdp_off: Any | None = None
        self.rad_rdp_any: Any | None = None
        self.rad_rdp_nla: Any | None = None
        self._lbl_remote_status: Any | None = None
        self._remote_dirty: bool = False

        self.add_tab(t("sysdm.tab.computer_name"), self._build_computer_name_tab())
        self.add_tab(t("sysdm.tab.hardware"), self._build_hardware_tab())
        self.add_tab(t("sysdm.tab.advanced"), self._build_advanced_tab())
        self.add_tab(t("sysdm.tab.protection"), self._build_protection_tab())
        self.add_tab(t("sysdm.tab.remote"), self._build_remote_tab())

        tab_idx = max(0, min(4, int(initial_tab)))
        self.notebook.set_current_page(tab_idx)

    def _kv_row(self, key_text: str, val_text: str) -> tuple[Gtk.Box, Gtk.Label]:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        kl = Gtk.Label(label=key_text, xalign=0.0)
        kl.add_css_class("cp-field-key")
        kl.set_size_request(138, -1)
        vl = Gtk.Label(label=val_text, xalign=0.0)
        vl.add_css_class("cp-field-val")
        vl.set_selectable(True)
        vl.set_wrap(True)
        vl.set_hexpand(True)
        row.append(kl)
        row.append(vl)
        return row, vl

    def _build_computer_name_tab(self) -> Gtk.Widget:
        t = self.i18n.t
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)

        hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        hdr.append(make_color_icon("computer", 32, "aero7-app-icon"))
        intro = Gtk.Label(label=t("sysdm.cn.intro"), xalign=0.0)
        intro.set_wrap(True)
        intro.set_hexpand(True)
        hdr.append(intro)
        page.append(hdr)

        row_hn, lbl_hn = self._kv_row(t("sysdm.cn.full_name"), str(self.info["hostname"]))
        self._lbl_hostname = lbl_hn
        page.append(row_hn)
        row_wg, _ = self._kv_row(t("sysdm.cn.workgroup"), str(self.info["workgroup"]))
        page.append(row_wg)
        row_ch, _ = self._kv_row(t("sysdm.cn.chassis"), str(self.info["chassis"]))
        page.append(row_ch)

        page.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))

        chg_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        chg_lbl = Gtk.Label(label=t("sysdm.cn.change_desc"), xalign=0.0)
        chg_lbl.set_wrap(True)
        chg_lbl.set_hexpand(True)
        chg_row.append(chg_lbl)

        btn_chg = Gtk.Button(label=t("sysdm.cn.change_btn"))
        btn_chg.add_css_class("aero7-win7-btn")
        btn_chg.connect("clicked", lambda _b: self._prompt_rename_host())
        self._btn_change_host = btn_chg
        chg_row.append(btn_chg)
        page.append(chg_row)
        return page

    def _prompt_rename_host(self) -> None:
        t = self.i18n.t

        def _apply_name(new_host: str) -> None:
            cleaned = new_host.strip()
            if not is_valid_hostname(cleaned):
                show_aero7_info_dialog(
                    self,
                    title=t("sysdm.cn.prompt_title"),
                    message=t("sysdm.cn.invalid", host=cleaned),
                    icon_name="dialog-warning",
                    ok_label=t("sysdm.ok"),
                )
                return

            if self._btn_change_host is not None:
                self._btn_change_host.set_sensitive(False)

            def _worker() -> None:
                ok = True
                err_msg = ""
                if shutil.which("hostnamectl"):
                    cmd = ["hostnamectl", "set-hostname", cleaned]
                    if shutil.which("pkexec"):
                        cmd = ["pkexec", *cmd]
                    try:
                        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=20, check=False)
                        if proc.returncode != 0:
                            ok = False
                            err_msg = (proc.stderr or proc.stdout or f"exit {proc.returncode}").strip()
                    except Exception as exc:
                        ok = False
                        err_msg = str(exc)

                def _done() -> bool:
                    if self._btn_change_host is not None:
                        self._btn_change_host.set_sensitive(True)
                    if not ok:
                        show_aero7_info_dialog(
                            self,
                            title=t("sysdm.cn.prompt_title"),
                            message=t("sysdm.cn.failed", error=err_msg),
                            icon_name="dialog-error",
                            ok_label=t("sysdm.ok"),
                        )
                        return False
                    self.info["hostname"] = cleaned
                    if self._lbl_hostname is not None:
                        self._lbl_hostname.set_text(cleaned)
                    show_aero7_info_dialog(
                        self,
                        title=t("sysdm.cn.prompt_title"),
                        message=t("sysdm.cn.updated", host=cleaned),
                        icon_name="dialog-information",
                        ok_label=t("sysdm.ok"),
                    )
                    return False

                GLib.idle_add(_done)

            threading.Thread(target=_worker, name="aero7-sysdm-hostname", daemon=True).start()

        show_aero7_prompt_dialog(
            self,
            title=t("sysdm.cn.prompt_title"),
            default_text=str(self.info["hostname"]),
            on_ok=_apply_name,
            prompt_label=t("sysdm.cn.prompt_label"),
            icon_name="computer",
            ok_label=t("sysdm.ok"),
            cancel_label=t("sysdm.cancel"),
            select_stem=False,
        )

    def _build_hardware_tab(self) -> Gtk.Widget:
        t = self.i18n.t
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)

        grp, inner = self.make_groupbox(t("sysdm.hw.devmgr_group"))
        desc = Gtk.Label(label=t("sysdm.hw.devmgr_desc"), xalign=0.0)
        desc.set_wrap(True)
        inner.append(desc)

        plat = f"{self.info['hardware_vendor']} {self.info['hardware_model']}".strip()
        row_p, _ = self._kv_row(t("sysdm.hw.platform"), plat)
        inner.append(row_p)
        row_c, _ = self._kv_row(
            t("sysdm.hw.processor"),
            f"{self.info['cpu_model']} ({self.info['cpu_cores']}x)",
        )
        inner.append(row_c)
        if callable(open_device_manager_dialog):
            dm_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
            dm_row.set_halign(Gtk.Align.END)
            dm_row.set_margin_top(4)
            btn_dm = Gtk.Button(label=t("sysprot.hw_open_devmgr"))
            btn_dm.add_css_class("aero7-win7-btn")
            btn_dm.connect(
                "clicked",
                lambda _b: open_device_manager_dialog(self._cp_win or self),
            )
            dm_row.append(btn_dm)
            inner.append(dm_row)
        page.append(grp)

        pci_hdr = Gtk.Label(label=t("sysdm.hw.pci_hdr"), xalign=0.0)
        pci_hdr.add_css_class("cp-field-key")
        page.append(pci_hdr)

        sunken = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        sunken.add_css_class("cp-win7-sunken-list")
        sunken.set_vexpand(True)

        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        sw.set_min_content_height(170)
        sw.set_vexpand(True)

        dev_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        dev_box.set_margin_top(6)
        dev_box.set_margin_bottom(6)
        dev_box.set_margin_start(8)
        dev_box.set_margin_end(8)
        devs = self.info.get("pci_devices") or []
        if devs:
            for d in devs:
                dl = Gtk.Label(label=str(d), xalign=0.0)
                dl.set_ellipsize(Pango.EllipsizeMode.END)
                dl.set_selectable(True)
                dev_box.append(dl)
        else:
            nl = Gtk.Label(label=t("sysdm.hw.no_pci"), xalign=0.0)
            nl.add_css_class("aero7-dialog-sub")
            dev_box.append(nl)
        sw.set_child(dev_box)
        sunken.append(sw)
        page.append(sunken)
        return page

    def _build_advanced_tab(self) -> Gtk.Widget:
        t = self.i18n.t
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)

        grp_p, in_p = self.make_groupbox(t("sysdm.adv.perf_group"))
        dp = Gtk.Label(label=t("sysdm.adv.perf_desc"), xalign=0.0)
        dp.set_wrap(True)
        in_p.append(dp)
        mp = Gtk.Label(
            label=t(
                "sysdm.adv.perf_mem",
                ram=float(self.info.get("mem_total_gb", 0.0)),
                swap=int(self.info.get("swap_total_mb", 0)),
            ),
            xalign=0.0,
        )
        mp.add_css_class("cp-field-val")
        in_p.append(mp)
        btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        btn_row.set_halign(Gtk.Align.END)
        btn_fx = Gtk.Button(label=t("sysdm.adv.perf_btn"))
        btn_fx.add_css_class("aero7-win7-btn")
        btn_fx.connect("clicked", lambda _b: self._open_visual_effects())
        btn_row.append(btn_fx)
        in_p.append(btn_row)
        page.append(grp_p)

        grp_u, in_u = self.make_groupbox(t("sysdm.adv.profiles_group"))
        du = Gtk.Label(
            label=t("sysdm.adv.profiles_desc", user=self.info["username"], home=self.info["home_dir"]),
            xalign=0.0,
        )
        du.set_wrap(True)
        in_u.append(du)
        page.append(grp_u)

        grp_s, in_s = self.make_groupbox(t("sysdm.adv.startup_group"))
        ds = Gtk.Label(
            label=t("sysdm.adv.startup_desc", kernel=self.info["kernel"], target=self.info["default_target"]),
            xalign=0.0,
        )
        ds.set_wrap(True)
        in_s.append(ds)
        page.append(grp_s)

        env_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        env_row.set_halign(Gtk.Align.END)
        env_row.set_margin_top(4)
        btn_env = Gtk.Button(label=t("sysdm.adv.env_btn"))
        btn_env.add_css_class("aero7-win7-btn")
        btn_env.connect("clicked", lambda _b: self._open_env_vars())
        env_row.append(btn_env)
        page.append(env_row)
        return page

    def _open_visual_effects(self) -> None:
        dlg = Aero7VisualEffectsDialog(self, i18n=self.i18n)
        dlg.present()

    def _open_env_vars(self) -> None:
        dlg = Aero7EnvVarsDialog(
            self,
            i18n=self.i18n,
            username=str(self.info.get("username") or ""),
        )
        dlg.present()

    def _build_protection_tab(self) -> Gtk.Widget:
        t = self.i18n.t
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self._prot_state: dict[str, Any] = detect_restore_providers(
            volumes=list(self.info.get("volumes") or [])
        )

        # Group 1: System Restore + existing restore points list
        grp_sr, in_sr = self.make_groupbox(t("sysprot.restore_group"))
        sr_desc = Gtk.Label(label=t("sysprot.restore_desc"), xalign=0.0)
        sr_desc.set_wrap(True)
        in_sr.append(sr_desc)

        self._prot_provider_lbl = Gtk.Label(label="", xalign=0.0)
        self._prot_provider_lbl.add_css_class("cp-field-val")
        self._prot_provider_lbl.set_wrap(True)
        in_sr.append(self._prot_provider_lbl)

        self._prot_points_hdr = Gtk.Label(label="", xalign=0.0)
        self._prot_points_hdr.add_css_class("cp-field-key")
        in_sr.append(self._prot_points_hdr)

        pts_sunken = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        pts_sunken.add_css_class("cp-mmc-sunken")
        pts_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        pts_hdr.add_css_class("cp-disk-table-hdr")
        h_dt = Gtk.Label(label=t("sysprot.col_date"), xalign=0.0)
        h_dt.set_size_request(130, -1)
        h_ds = Gtk.Label(label=t("sysprot.col_desc"), xalign=0.0)
        h_ds.set_hexpand(True)
        h_pr = Gtk.Label(label=t("sysprot.col_type"), xalign=0.0)
        h_pr.set_size_request(70, -1)
        pts_hdr.append(h_dt)
        pts_hdr.append(h_ds)
        pts_hdr.append(h_pr)
        pts_sunken.append(pts_hdr)

        pts_sw = Gtk.ScrolledWindow()
        pts_sw.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        pts_sw.set_min_content_height(96)
        self._prot_points_list = Gtk.ListBox()
        self._prot_points_list.add_css_class("cp-mmc-tree")
        self._prot_points_list.set_selection_mode(Gtk.SelectionMode.SINGLE)
        pts_sw.set_child(self._prot_points_list)
        pts_sunken.append(pts_sw)
        in_sr.append(pts_sunken)
        page.append(grp_sr)

        # Group 2: Protection Settings drive table + Configure... / Create...
        grp_ps, in_ps = self.make_groupbox(t("sysprot.settings_group"))
        drv_sunken = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        drv_sunken.add_css_class("cp-mmc-sunken")
        drv_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        drv_hdr.add_css_class("cp-disk-table-hdr")
        hd1 = Gtk.Label(label=t("sysprot.col_drive"), xalign=0.0)
        hd1.set_hexpand(True)
        hd2 = Gtk.Label(label=t("sysprot.col_protection"), xalign=0.0)
        hd2.set_size_request(86, -1)
        drv_hdr.append(hd1)
        drv_hdr.append(hd2)
        drv_sunken.append(drv_hdr)

        self._prot_drives_list = Gtk.ListBox()
        self._prot_drives_list.add_css_class("cp-mmc-tree")
        self._prot_drives_list.set_selection_mode(Gtk.SelectionMode.SINGLE)
        drv_sunken.append(self._prot_drives_list)
        in_ps.append(drv_sunken)

        btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        btn_row.set_halign(Gtk.Align.END)
        btn_row.set_margin_top(4)

        btn_cfg = Gtk.Button(label=t("sysprot.btn_configure"))
        btn_cfg.add_css_class("aero7-win7-btn")
        btn_cfg.connect("clicked", lambda _b: self._open_protection_configure())
        btn_row.append(btn_cfg)

        btn_create = Gtk.Button(label=t("sysprot.btn_create"))
        btn_create.add_css_class("aero7-win7-btn")
        btn_create.connect("clicked", lambda _b: self._prompt_create_restore_point())
        btn_row.append(btn_create)
        in_ps.append(btn_row)
        page.append(grp_ps)

        self._render_protection_state()
        return page

    def _render_protection_state(self) -> None:
        t = self.i18n.t
        st = self._prot_state
        prov = st.get("active_provider")
        if prov:
            self._prot_provider_lbl.set_text(t("sysprot.provider_active", provider=prov))
        else:
            self._prot_provider_lbl.set_text(t("sysprot.provider_none"))

        pts = list(st.get("restore_points") or [])
        self._prot_points_hdr.set_text(t("sysprot.points_count", n=len(pts)))

        while True:
            ch = self._prot_points_list.get_first_child()
            if ch is None:
                break
            self._prot_points_list.remove(ch)

        if not pts:
            row = Gtk.ListBoxRow()
            row.set_selectable(False)
            el = Gtk.Label(label=t("sysprot.points_empty"), xalign=0.0)
            el.add_css_class("aero7-dialog-sub")
            el.set_margin_start(6)
            el.set_margin_top(4)
            el.set_margin_bottom(4)
            row.set_child(el)
            self._prot_points_list.append(row)
        else:
            for pt in pts:
                row = Gtk.ListBoxRow()
                hb = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
                hb.set_margin_start(4)
                hb.set_margin_end(4)
                l1 = Gtk.Label(label=str(pt.get("date") or "—"), xalign=0.0)
                l1.set_size_request(130, -1)
                l1.set_ellipsize(Pango.EllipsizeMode.END)
                l2 = Gtk.Label(label=str(pt.get("description") or ""), xalign=0.0)
                l2.set_hexpand(True)
                l2.set_ellipsize(Pango.EllipsizeMode.END)
                l3 = Gtk.Label(label=str(pt.get("provider") or ""), xalign=0.0)
                l3.set_size_request(70, -1)
                hb.append(l1)
                hb.append(l2)
                hb.append(l3)
                row.set_child(hb)
                self._prot_points_list.append(row)

        while True:
            ch = self._prot_drives_list.get_first_child()
            if ch is None:
                break
            self._prot_drives_list.remove(ch)

        for drv in st.get("drives") or []:
            row = Gtk.ListBoxRow()
            hb = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            hb.set_margin_start(6)
            hb.set_margin_end(6)
            dl = Gtk.Label(label=str(drv.get("label") or drv.get("mount") or "/"), xalign=0.0)
            dl.set_hexpand(True)
            pl = Gtk.Label(
                label=t("sysprot.prot_on") if drv.get("protection_on") else t("sysprot.prot_off"),
                xalign=0.0,
            )
            pl.set_size_request(86, -1)
            hb.append(dl)
            hb.append(pl)
            row.set_child(hb)
            self._prot_drives_list.append(row)

    def _refresh_protection_async(self) -> None:
        vols = list(self.info.get("volumes") or [])

        def _worker() -> None:
            fresh = detect_restore_providers(volumes=vols)

            def _apply() -> bool:
                if self.get_visible():
                    self._prot_state = fresh
                    self._render_protection_state()
                return False

            GLib.idle_add(_apply)

        threading.Thread(target=_worker, daemon=True, name="aero7-sysprot-refresh").start()

    def _open_protection_configure(self) -> None:
        dlg = Aero7ProtectionConfigureDialog(
            self,
            self._prot_state,
            i18n=self.i18n,
            on_changed=self._refresh_protection_async,
        )
        dlg.present()

    def _prompt_create_restore_point(self) -> None:
        t = self.i18n.t
        active_prov = self._prot_state.get("active_provider")
        creatable = active_prov if active_prov in ("snapper", "timeshift") else None
        if creatable is None:
            for cand in ("snapper", "timeshift"):
                if cand in (self._prot_state.get("providers") or []):
                    creatable = cand
                    break

        if creatable is None:
            show_aero7_info_dialog(
                self,
                title=t("sysprot.create.title"),
                message=f"{t('sysprot.provider_none')}\n\n{t('sysprot.cfg.install_hint')}",
                icon_name="dialog-information",
                ok_label=t("sysdm.ok"),
            )
            return

        def _on_resp(text: str | None) -> None:
            if text is None:
                return
            try:
                cmd = build_create_restore_point_cmd(creatable, text)
                desc = sanitize_restore_description(text)
            except ValueError as exc:
                show_aero7_info_dialog(
                    self,
                    title=t("sysprot.create.title"),
                    message=str(exc),
                    icon_name="dialog-warning",
                    ok_label=t("sysdm.ok"),
                )
                return

            def _worker() -> None:
                rc, out, err = _probe_cmd_ro(cmd, timeout=60.0)

                def _done() -> bool:
                    if rc == 0:
                        self._refresh_protection_async()
                        show_aero7_info_dialog(
                            self,
                            title=t("sysprot.create.title"),
                            message=t("sysprot.create_ok", desc=desc),
                            icon_name="dialog-information",
                            ok_label=t("sysdm.ok"),
                        )
                    else:
                        msg = (err or out or f"Exit status {rc}").strip()
                        show_aero7_info_dialog(
                            self,
                            title=t("sysprot.create.title"),
                            message=t("sysprot.err_create", error=msg),
                            icon_name="dialog-warning",
                            ok_label=t("sysdm.ok"),
                        )
                    return False

                GLib.idle_add(_done)

            threading.Thread(target=_worker, daemon=True, name="aero7-sysprot-create").start()

        show_aero7_prompt_dialog(
            self,
            t("sysprot.create.title"),
            t("sysprot.create.prompt"),
            initial_text=t("sysprot.create.default_desc"),
            on_response=_on_resp,
            select_stem=False,
        )

    def _mark_remote_dirty(self, *_args: Any) -> None:
        self._remote_dirty = True
        self.set_dirty(True)

    def _build_remote_tab(self) -> Gtk.Widget:
        t = self.i18n.t
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)

        grp_a, in_a = self.make_groupbox(t("sysdm.rem.assist_group"))
        chk = Gtk.CheckButton(label=t("sysdm.rem.assist_chk"))
        chk.set_active(self.info.get("grd_state") == "active")
        chk.connect("toggled", self._mark_remote_dirty)
        self.chk_remote_assist = chk
        in_a.append(chk)
        page.append(grp_a)

        grp_r, in_r = self.make_groupbox(t("sysdm.rem.rdp_group"))
        rb_off = Gtk.CheckButton(label=t("sysdm.rem.rdp_off"))
        rb_any = Gtk.CheckButton(label=t("sysdm.rem.rdp_any"))
        rb_nla = Gtk.CheckButton(label=t("sysdm.rem.rdp_nla"))
        rb_any.set_group(rb_off)
        rb_nla.set_group(rb_off)
        self.rad_rdp_off = rb_off
        self.rad_rdp_any = rb_any
        self.rad_rdp_nla = rb_nla

        is_active = self.info.get("sshd_state") == "active" or self.info.get("grd_state") == "active"
        if is_active:
            rb_nla.set_active(True)
        else:
            rb_off.set_active(True)
        for rb in (rb_off, rb_any, rb_nla):
            rb.connect("toggled", self._mark_remote_dirty)
            in_r.append(rb)

        st_lbl = Gtk.Label(
            label=t("sysdm.rem.status", sshd=self.info.get("sshd_state", "unknown"), grd=self.info.get("grd_state", "unknown")),
            xalign=0.0,
        )
        st_lbl.add_css_class("aero7-dialog-sub")
        st_lbl.set_wrap(True)
        st_lbl.set_margin_top(6)
        self._lbl_remote_status = st_lbl
        in_r.append(st_lbl)
        page.append(grp_r)
        return page

    def get_selected_rdp_mode(self) -> str:
        if self.rad_rdp_any is not None and self.rad_rdp_any.get_active():
            return "any"
        if self.rad_rdp_nla is not None and self.rad_rdp_nla.get_active():
            return "nla"
        return "off"

    def on_apply_changes(self) -> bool:
        if not self._remote_dirty:
            return True
        self._remote_dirty = False
        allow_assist = bool(self.chk_remote_assist is not None and self.chk_remote_assist.get_active())
        rdp_mode = self.get_selected_rdp_mode()
        cmds = build_remote_apply_commands(allow_assist, rdp_mode)
        if not cmds:
            return True

        t = self.i18n.t
        if self._lbl_remote_status is not None:
            self._lbl_remote_status.set_text(t("sysdm.rem.applying"))

        def _worker() -> None:
            errors: list[str] = []
            for cmd in cmds:
                try:
                    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=15, check=False)
                    if proc.returncode != 0:
                        msg = (proc.stderr or proc.stdout or f"exit {proc.returncode}").strip()
                        errors.append(f"{' '.join(cmd)}: {msg}")
                except Exception as exc:
                    errors.append(f"{' '.join(cmd)}: {exc}")

            fresh = collect_sysdm_info()

            def _done() -> bool:
                self.info["sshd_state"] = fresh.get("sshd_state", self.info.get("sshd_state", "unknown"))
                self.info["grd_state"] = fresh.get("grd_state", self.info.get("grd_state", "unknown"))
                if self._lbl_remote_status is not None:
                    self._lbl_remote_status.set_text(
                        t(
                            "sysdm.rem.status",
                            sshd=self.info.get("sshd_state", "unknown"),
                            grd=self.info.get("grd_state", "unknown"),
                        )
                    )
                if errors and self.get_visible():
                    show_aero7_info_dialog(
                        self,
                        title=t("sysdm.tab.remote"),
                        message=t("sysdm.rem.failed", error="\n".join(errors)),
                        icon_name="dialog-warning",
                        ok_label=t("sysdm.ok"),
                    )
                return False

            GLib.idle_add(_done)

        threading.Thread(target=_worker, name="aero7-sysdm-remote", daemon=True).start()
        return True


def open_system_properties_dialog(
    win: Any | None,
    *,
    initial_tab: int = 0,
) -> Aero7SystemPropertiesDialog:
    """Present the authentic 5-tab Windows 7 System Properties (`sysdm.cpl`) dialog."""
    dlg = Aero7SystemPropertiesDialog(
        win,
        initial_tab=initial_tab,
        i18n=getattr(win, "i18n", None),
    )
    dlg.present()
    return dlg


__all__ = [
    "SYSDM_TABS",
    "SYSDM_STRINGS",
    "ENV_D_DEFAULT_PATH",
    "GNOME_INTERFACE_SCHEMA",
    "AERO7_GLASS_SCHEMA",
    "VISUAL_EFFECT_SPECS",
    "VISUAL_EFFECTS_PRESETS",
    "is_valid_hostname",
    "is_valid_env_var_name",
    "parse_env_d_text",
    "parse_env_d_file",
    "format_env_d_text",
    "write_env_d_file",
    "build_remote_apply_commands",
    "compute_visual_effects_preset",
    "detect_visual_effects_preset",
    "read_visual_effects_state",
    "apply_visual_effects_state",
    "resolve_sysdm_i18n",
    "parse_snapper_list",
    "parse_timeshift_list",
    "parse_btrfs_subvolume_list",
    "parse_lvm_snapshots",
    "detect_restore_providers",
    "sanitize_restore_description",
    "build_create_restore_point_cmd",
    "build_configure_protection_cmd",
    "Aero7ProtectionConfigureDialog",
    "Aero7EnvVarsDialog",
    "Aero7VisualEffectsDialog",
    "Aero7SystemPropertiesDialog",
    "open_system_properties_dialog",
]
