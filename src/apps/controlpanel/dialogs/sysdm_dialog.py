#!/usr/bin/env python3
"""
Aero7 Control Panel - Classic 5-Tab System Properties Modal Property Sheet (`sysdm.cpl`).

Provides authentic Windows 7 System Properties tabs built on `Aero7PropertySheetDialog`:
  0. Computer Name — Hostname, workgroup, chassis, and `Change...` via `pkexec hostnamectl`
  1. Hardware      — Device Manager hardware summary (CPU, motherboard/DMI, PCI devices)
  2. Advanced      — Performance (RAM/Swap + Aero Glass link), User Profiles, Startup & Recovery
  3. System Protection — Disk volumes usage & Linux snapshot/restore tool status
  4. Remote        — Remote Assistance & Remote Desktop / SSH (`sshd` / `gnome-remote-desktop`)
"""

from __future__ import annotations

import re
import shutil
import subprocess
from typing import Any

_HAS_GTK = False

try:
    import gi

    gi.require_version("Gtk", "4.0")
    gi.require_version("Pango", "1.0")
    from gi.repository import Gtk, Pango  # noqa: E402

    from common.aero7_window import (  # noqa: E402
        Aero7PropertySheetDialog,
        BaseI18n,
        load_aero7_gsettings,
        make_color_icon,
        normalize_lang,
        show_aero7_info_dialog,
        show_aero7_prompt_dialog,
    )
    from .. import ensure_controlpanel_css  # noqa: E402
    from ..backend.system_backend import collect_sysdm_info  # noqa: E402

    _HAS_GTK = True
except Exception:
    _HAS_GTK = False
    Gtk = None  # type: ignore[assignment]
    Pango = None  # type: ignore[assignment]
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
        "sysdm.adv.perf_btn": "Visual Effects...",
        "sysdm.adv.profiles_group": "User Profiles",
        "sysdm.adv.profiles_desc": "Current user: {user} ({home})",
        "sysdm.adv.startup_group": "Startup and Recovery",
        "sysdm.adv.startup_desc": "Kernel: Linux {kernel}  ·  Default target: {target}",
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
        "sysdm.adv.perf_btn": "视觉效果设置...",
        "sysdm.adv.profiles_group": "用户配置文件",
        "sysdm.adv.profiles_desc": "当前用户: {user} ({home})",
        "sysdm.adv.startup_group": "启动和故障恢复",
        "sysdm.adv.startup_desc": "内核: Linux {kernel}  ·  默认目标: {target}",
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
        "sysdm.adv.perf_btn": "視覺效果設定...",
        "sysdm.adv.profiles_group": "使用者設定檔",
        "sysdm.adv.profiles_desc": "目前使用者: {user} ({home})",
        "sysdm.adv.startup_group": "啟動及修復",
        "sysdm.adv.startup_desc": "核心: Linux {kernel}  ·  預設目標: {target}",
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
        "sysdm.adv.perf_btn": "視覚効果の設定...",
        "sysdm.adv.profiles_group": "ユーザー プロファイル",
        "sysdm.adv.profiles_desc": "現在のユーザー: {user} ({home})",
        "sysdm.adv.startup_group": "起動と回復",
        "sysdm.adv.startup_desc": "カーネル: Linux {kernel}  ·  既定ターゲット: {target}",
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
        "sysdm.adv.perf_btn": "시각 효과 설정...",
        "sysdm.adv.profiles_group": "사용자 프로필",
        "sysdm.adv.profiles_desc": "현재 사용자: {user} ({home})",
        "sysdm.adv.startup_group": "시작 및 복구",
        "sysdm.adv.startup_desc": "커널: Linux {kernel}  ·  기본 대상: {target}",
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
    },
}


_HOSTNAME_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?$")


def is_valid_hostname(name: str) -> bool:
    """Validate RFC 1123 single-label hostname for `hostnamectl set-hostname`."""
    return bool(_HOSTNAME_RE.match((name or "").strip()))


def resolve_sysdm_i18n(i18n: Any | None = None, settings: Any | None = None) -> BaseI18n:
    gs = settings if settings is not None else getattr(i18n, "settings", None)
    if gs is None:
        gs = load_aero7_gsettings()
    local = BaseI18n(SYSDM_STRINGS, gs)
    caller_lang = getattr(i18n, "lang", None)
    if isinstance(caller_lang, str) and caller_lang:
        local.lang = normalize_lang(caller_lang)
    return local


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
            height=504,
            modal=True,
            resizable=False,
            ok_label=t("sysdm.ok"),
            cancel_label=t("sysdm.cancel"),
            apply_label=t("sysdm.apply"),
        )
        self.add_css_class("cp-sysdm-dialog")
        self._lbl_hostname: Any | None = None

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
            if shutil.which("hostnamectl"):
                cmd = ["hostnamectl", "set-hostname", cleaned]
                if shutil.which("pkexec"):
                    cmd = ["pkexec", *cmd]
                try:
                    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=15, check=False)
                    if proc.returncode != 0:
                        err = (proc.stderr or proc.stdout or f"exit {proc.returncode}").strip()
                        show_aero7_info_dialog(
                            self,
                            title=t("sysdm.cn.prompt_title"),
                            message=t("sysdm.cn.failed", error=err),
                            icon_name="dialog-error",
                            ok_label=t("sysdm.ok"),
                        )
                        return
                except Exception as exc:
                    show_aero7_info_dialog(
                        self,
                        title=t("sysdm.cn.prompt_title"),
                        message=t("sysdm.cn.failed", error=str(exc)),
                        icon_name="dialog-error",
                        ok_label=t("sysdm.ok"),
                    )
                    return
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
        return page

    def _open_visual_effects(self) -> None:
        cp = self._cp_win
        self.close()
        if cp is not None and hasattr(cp, "navigate"):
            cp.navigate("window_color", record_history=True)

    def _build_protection_tab(self) -> Gtk.Widget:
        t = self.i18n.t
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)

        grp, inner = self.make_groupbox(t("sysdm.prot.group"))
        desc = Gtk.Label(label=t("sysdm.prot.desc"), xalign=0.0)
        desc.set_wrap(True)
        inner.append(desc)

        tools = self.info.get("snapshot_tools") or []
        tools_text = t("sysdm.prot.tools", tools=", ".join(tools)) if tools else t("sysdm.prot.tools_none")
        tl = Gtk.Label(label=tools_text, xalign=0.0)
        tl.add_css_class("cp-field-val")
        tl.set_wrap(True)
        inner.append(tl)

        sunken = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        sunken.add_css_class("cp-win7-sunken-list")
        sunken.set_margin_top(4)
        for vol in self.info.get("volumes") or []:
            vl = Gtk.Label(
                label=t(
                    "sysdm.prot.drive_row",
                    mount=vol["mount"],
                    used=vol["used_gb"],
                    total=vol["total_gb"],
                    free=vol["free_gb"],
                ),
                xalign=0.0,
            )
            vl.set_margin_top(6)
            vl.set_margin_bottom(6)
            vl.set_margin_start(8)
            vl.set_margin_end(8)
            sunken.append(vl)
        inner.append(sunken)
        page.append(grp)
        return page

    def _build_remote_tab(self) -> Gtk.Widget:
        t = self.i18n.t
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)

        grp_a, in_a = self.make_groupbox(t("sysdm.rem.assist_group"))
        chk = Gtk.CheckButton(label=t("sysdm.rem.assist_chk"))
        chk.set_active(self.info.get("grd_state") == "active")
        chk.connect("toggled", lambda _b: self.set_dirty(True))
        in_a.append(chk)
        page.append(grp_a)

        grp_r, in_r = self.make_groupbox(t("sysdm.rem.rdp_group"))
        rb_off = Gtk.CheckButton(label=t("sysdm.rem.rdp_off"))
        rb_any = Gtk.CheckButton(label=t("sysdm.rem.rdp_any"))
        rb_nla = Gtk.CheckButton(label=t("sysdm.rem.rdp_nla"))
        rb_any.set_group(rb_off)
        rb_nla.set_group(rb_off)
        is_active = self.info.get("sshd_state") == "active" or self.info.get("grd_state") == "active"
        if is_active:
            rb_nla.set_active(True)
        else:
            rb_off.set_active(True)
        for rb in (rb_off, rb_any, rb_nla):
            rb.connect("toggled", lambda _b: self.set_dirty(True))
            in_r.append(rb)

        st_lbl = Gtk.Label(
            label=t("sysdm.rem.status", sshd=self.info.get("sshd_state", "unknown"), grd=self.info.get("grd_state", "unknown")),
            xalign=0.0,
        )
        st_lbl.add_css_class("aero7-dialog-sub")
        st_lbl.set_wrap(True)
        st_lbl.set_margin_top(6)
        in_r.append(st_lbl)
        page.append(grp_r)
        return page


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
    "is_valid_hostname",
    "resolve_sysdm_i18n",
    "Aero7SystemPropertiesDialog",
    "open_system_properties_dialog",
]
