#!/usr/bin/env python3
"""
Aero7 Explorer - Classic Windows 7 Three-Tab File & Folder Properties Dialog
('General' / 'Permissions' / 'Details')

Provides:
  - Pure-Python POSIX metadata, disk-usage estimation, permission matrix helpers,
    read-only/hidden attribute helpers, and iterative directory stats calculation
    (zero third-party pip dependencies).
  - Pure-Python stdlib image dimension parser (`parse_image_dimensions`) for
    PNG / JPEG / GIF / BMP / WebP headers (zero Pillow dependency) and
    `read_detail_rows(path, meta, i18n)` backing the Win7 'Details' tab.
  - `Aero7PropertiesDialog`:
      * Inherits `Aero7PropertySheetDialog` when exported by `aero7_window.py`
        (Track E1), seamlessly degrading to `Aero7DialogWindow` otherwise.
      * Classic Win32 #F0F0F0 Property Sheet with flush white-faced top tabs,
        Win32 blue-title GroupBoxes, and bottom right-aligned OK / Cancel / Apply(A).
      * Tab 1 ('General'): 32px icon + editable filename entry, Type/Location/Size
        (with exact bytes)/Size on disk/Contains/Timestamps, and Read-only/Hidden
        attributes synchronized with Permissions & filename.
      * Tab 2 ('Permissions'): Owner/Group, interactive 3x3 Owner/Group/Others
        Read/Write/Execute matrix, and quick executable toggle.
      * Tab 3 ('Details'): Classic two-column scrollable Property | Value table.
"""

from __future__ import annotations

import datetime
import importlib
import inspect
import math
import mimetypes
import os
import shutil
import stat
import struct
import subprocess
import sys
import threading
import time
import types
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Callable, Sequence

try:
    import cairo
except Exception:
    cairo = None  # type: ignore[assignment]

try:
    import grp
    import pwd
except ImportError:  # Windows / non-POSIX dev hosts
    grp = None  # type: ignore[assignment]
    pwd = None  # type: ignore[assignment]

def _bootstrap_common_path() -> None:
    here = Path(__file__).resolve().parent
    candidates = (
        here.parent / "apps" / "common",
        Path.home() / ".local" / "share" / "aero7-apps" / "common",
        Path("/usr/share/aero7-glass-suite/apps/common"),
        here,
    )
    for cand in reversed(candidates):
        if cand.is_dir():
            s = str(cand)
            if s not in sys.path:
                sys.path.insert(0, s)


_HAS_GTK = False
_HAS_PROPSHEET_BASE = False
_PROPS_CSS_LOADED = False

try:
    import gi

    gi.require_version("Gtk", "4.0")
    gi.require_version("Gdk", "4.0")
    gi.require_version("Gio", "2.0")
    from gi.repository import Gdk, Gio, GLib, Gtk, Pango  # noqa: E402

    _bootstrap_common_path()
    import aero7_window as _a7w  # noqa: E402

    Aero7DialogWindow = _a7w.Aero7DialogWindow
    make_color_icon = _a7w.make_color_icon
    show_aero7_info_dialog = _a7w.show_aero7_info_dialog
    _PropSheetCls = getattr(_a7w, "Aero7PropertySheetDialog", None)
    if _PropSheetCls is not None:
        _BasePropertySheetDialog = _PropSheetCls
        _HAS_PROPSHEET_BASE = True
    else:
        _BasePropertySheetDialog = Aero7DialogWindow
        _HAS_PROPSHEET_BASE = False

    _HAS_GTK = True
except Exception:
    _HAS_GTK = False
    _HAS_PROPSHEET_BASE = False


ROLE_BITS: tuple[tuple[str, tuple[int, int, int]], ...] = (
    ("owner", (stat.S_IRUSR, stat.S_IWUSR, stat.S_IXUSR)),
    ("group", (stat.S_IRGRP, stat.S_IWGRP, stat.S_IXGRP)),
    ("others", (stat.S_IROTH, stat.S_IWOTH, stat.S_IXOTH)),
)

_ALL_WRITE_BITS = stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH

# 5-language fallback table for M12 keys when Track E2 i18n keys are not yet merged
# or when called headlessly with a minimal stub i18n object.
_FALLBACK_STRINGS: dict[str, dict[str, str]] = {
    "en": {
        "dlg.ok": "OK",
        "dlg.cancel": "Cancel",
        "dlg.apply": "Apply(A)",
        "dlg.props_title": "{name} Properties",
        "dlg.rename_error_title": "Cannot Rename",
        "dlg.rename_error_msg": "Could not rename \"{name}\":\n{error}",
        "col.name": "Name",
        "col.type": "Type",
        "details.type_lbl": "Type:",
        "details.loc_lbl": "Location:",
        "details.size_lbl": "Size:",
        "details.mod_lbl": "Modified:",
        "details.perms_lbl": "Permissions:",
        "props.tab_general": "General",
        "props.tab_permissions": "Permissions",
        "props.tab_details": "Details",
        "props.col_property": "Property",
        "props.col_value": "Value",
        "props.dimensions": "Dimensions",
        "props.width": "Width",
        "props.height": "Height",
        "props.mime_type": "MIME type",
        "props.detail_name": "Name",
        "props.detail_type": "Item type",
        "props.detail_folder": "Folder path",
        "props.size_on_disk_lbl": "Size on disk:",
        "props.contains_lbl": "Contains:",
        "props.contains_val": "{files} Files, {folders} Folders",
        "props.size_bytes": "{human} ({exact} bytes)",
        "props.created_lbl": "Created:",
        "props.accessed_lbl": "Accessed:",
        "props.attributes_lbl": "Attributes:",
        "props.attr_readonly": "Read-only(R)",
        "props.attr_hidden": "Hidden(H)",
        "props.attr_normal": "Normal",
        "props.owner_group_hdr": "Ownership",
        "props.owner_lbl": "Owner:",
        "props.group_lbl": "Group:",
        "props.perm_matrix_hdr": "Access permissions",
        "props.col_role": "Role",
        "props.col_read": "Read",
        "props.col_write": "Write",
        "props.col_exec": "Execute",
        "props.role_owner": "Owner",
        "props.role_group": "Group",
        "props.role_others": "Others",
        "props.allow_exec": "Allow executing file as program",
        "props.readonly_note": "You do not have permission to change permissions for this item.",
        "props.chmod_error_title": "Permission Error",
        "props.chmod_error_msg": "Could not update permissions:\n{error}",
        "props.calculating": "Calculating...",
        "props.details_empty": "No detailed metadata available for this item.",
        "props.invalid_name": "File name cannot be empty or contain path separators.",
        "props.name_exists": "An item named \"{name}\" already exists in this location.",
        "type.folder": "File folder",
        "type.file": "File",
        "props.multi_title": "Properties",
        "props.multi_summary": "{files} Files, {folders} Folders",
        "props.multi_selected_items": "{count} items selected",
        "props.multi_types": "Multiple Types",
        "props.all_of_type": "All of type {type}",
        "props.multi_locations": "Multiple locations",
        "props.all_in_location": "All in {loc}",
        "props.opens_with_lbl": "Opens with:",
        "props.change_btn": "Change...",
        "props.unknown_app": "Unknown application",
        "props.used_space_lbl": "Used space:",
        "props.free_space_lbl": "Free space:",
        "props.capacity_lbl": "Capacity:",
        "props.filesystem_lbl": "File system:",
        "props.tab_security": "Security",
        "props.sec_object_name": "Object name:",
        "props.sec_principals_hdr": "Group or user names:",
        "props.sec_edit_hint": "To change permissions, click Edit.",
        "props.sec_edit_btn": "Edit...",
        "props.sec_editing_active": "Editing unlocked — click Apply or OK to save.",
        "props.sec_perms_for": "Permissions for {principal}",
        "props.sec_allow": "Allow",
        "props.sec_deny": "Deny",
        "props.sec_perm_full": "Full control",
        "props.sec_perm_modify": "Modify",
        "props.sec_perm_rx": "Read & execute",
        "props.sec_perm_read": "Read",
        "props.sec_perm_write": "Write",
        "props.sec_everyone": "Everyone",
        "props.sec_kind_user": "user",
        "props.sec_kind_group": "group",
        "props.sec_kind_other": "other",
        "props.sec_multi_note": "Permissions shown reflect the first selected item; changes apply to all selected items.",
        "props.sec_perm_denied_msg": "Permission denied while updating security settings:\n{error}",
    },
    "zh-CN": {
        "dlg.ok": "确定",
        "dlg.cancel": "取消",
        "dlg.apply": "应用(A)",
        "dlg.props_title": "{name} 属性",
        "dlg.rename_error_title": "无法重命名",
        "dlg.rename_error_msg": "无法重命名“{name}”：\n{error}",
        "col.name": "名称",
        "col.type": "类型",
        "details.type_lbl": "类型:",
        "details.loc_lbl": "位置:",
        "details.size_lbl": "大小:",
        "details.mod_lbl": "修改时间:",
        "details.perms_lbl": "权限:",
        "props.tab_general": "常规",
        "props.tab_permissions": "权限",
        "props.tab_details": "详细信息",
        "props.col_property": "属性",
        "props.col_value": "值",
        "props.dimensions": "分辨率",
        "props.width": "宽度",
        "props.height": "高度",
        "props.mime_type": "MIME 类型",
        "props.detail_name": "名称",
        "props.detail_type": "项目类型",
        "props.detail_folder": "文件夹路径",
        "props.size_on_disk_lbl": "占用空间:",
        "props.contains_lbl": "包含:",
        "props.contains_val": "{files} 个文件，{folders} 个文件夹",
        "props.size_bytes": "{human} ({exact} 字节)",
        "props.created_lbl": "创建时间:",
        "props.accessed_lbl": "访问时间:",
        "props.attributes_lbl": "属性:",
        "props.attr_readonly": "只读(R)",
        "props.attr_hidden": "隐藏(H)",
        "props.attr_normal": "常规",
        "props.owner_group_hdr": "所有者与用户组",
        "props.owner_lbl": "所有者:",
        "props.group_lbl": "所属组:",
        "props.perm_matrix_hdr": "访问权限",
        "props.col_role": "对象",
        "props.col_read": "读取",
        "props.col_write": "写入",
        "props.col_exec": "执行",
        "props.role_owner": "所有者",
        "props.role_group": "用户组",
        "props.role_others": "其他用户",
        "props.allow_exec": "允许作为程序执行文件",
        "props.readonly_note": "您没有更改此项目权限的权限。",
        "props.chmod_error_title": "权限错误",
        "props.chmod_error_msg": "无法更新权限：\n{error}",
        "props.calculating": "正在计算...",
        "props.details_empty": "此项目没有可用的详细元数据。",
        "props.invalid_name": "文件名不能为空或包含路径分隔符。",
        "props.name_exists": "此位置已存在名为“{name}”的项目。",
        "type.folder": "文件夹",
        "type.file": "文件",
        "props.multi_title": "属性",
        "props.multi_summary": "{files} 个文件，{folders} 个文件夹",
        "props.multi_selected_items": "已选择 {count} 个项目",
        "props.multi_types": "多种类型",
        "props.all_of_type": "全部为 {type}",
        "props.multi_locations": "多个位置",
        "props.all_in_location": "全部位于 {loc}",
        "props.opens_with_lbl": "打开方式:",
        "props.change_btn": "更改(C)...",
        "props.unknown_app": "未知应用程序",
        "props.used_space_lbl": "已用空间:",
        "props.free_space_lbl": "可用空间:",
        "props.capacity_lbl": "容量:",
        "props.filesystem_lbl": "文件系统:",
        "props.tab_security": "安全",
        "props.sec_object_name": "对象名称:",
        "props.sec_principals_hdr": "组或用户名(G):",
        "props.sec_edit_hint": "要更改权限，请单击“编辑”。",
        "props.sec_edit_btn": "编辑(E)...",
        "props.sec_editing_active": "已解锁编辑 — 单击“应用”或“确定”保存。",
        "props.sec_perms_for": "{principal} 的权限(P)",
        "props.sec_allow": "允许",
        "props.sec_deny": "拒绝",
        "props.sec_perm_full": "完全控制",
        "props.sec_perm_modify": "修改",
        "props.sec_perm_rx": "读取和执行",
        "props.sec_perm_read": "读取",
        "props.sec_perm_write": "写入",
        "props.sec_everyone": "Everyone",
        "props.sec_kind_user": "用户",
        "props.sec_kind_group": "组",
        "props.sec_kind_other": "其他",
        "props.sec_multi_note": "显示的权限基于首个所选项目；更改将应用于所有所选项目。",
        "props.sec_perm_denied_msg": "更新安全设置时权限被拒绝：\n{error}",
    },
    "zh-TW": {
        "dlg.ok": "確定",
        "dlg.cancel": "取消",
        "dlg.apply": "套用(A)",
        "dlg.props_title": "{name} 內容",
        "dlg.rename_error_title": "無法重新命名",
        "dlg.rename_error_msg": "無法重新命名「{name}」：\n{error}",
        "col.name": "名稱",
        "col.type": "類型",
        "details.type_lbl": "類型:",
        "details.loc_lbl": "位置:",
        "details.size_lbl": "大小:",
        "details.mod_lbl": "修改日期:",
        "details.perms_lbl": "權限:",
        "props.tab_general": "一般",
        "props.tab_permissions": "權限",
        "props.tab_details": "詳細資料",
        "props.col_property": "內容",
        "props.col_value": "值",
        "props.dimensions": "尺寸",
        "props.width": "寬度",
        "props.height": "高度",
        "props.mime_type": "MIME 類型",
        "props.detail_name": "名稱",
        "props.detail_type": "項目類型",
        "props.detail_folder": "資料夾路徑",
        "props.size_on_disk_lbl": "磁碟大小:",
        "props.contains_lbl": "包含:",
        "props.contains_val": "{files} 個檔案，{folders} 個資料夾",
        "props.size_bytes": "{human} ({exact} 位元組)",
        "props.created_lbl": "建立日期:",
        "props.accessed_lbl": "存取日期:",
        "props.attributes_lbl": "屬性:",
        "props.attr_readonly": "唯讀(R)",
        "props.attr_hidden": "隱藏(H)",
        "props.attr_normal": "一般",
        "props.owner_group_hdr": "擁有權",
        "props.owner_lbl": "擁有者:",
        "props.group_lbl": "群組:",
        "props.perm_matrix_hdr": "存取權限",
        "props.col_role": "對象",
        "props.col_read": "讀取",
        "props.col_write": "寫入",
        "props.col_exec": "執行",
        "props.role_owner": "擁有者",
        "props.role_group": "群組",
        "props.role_others": "其他使用者",
        "props.allow_exec": "允許檔案作為程式執行",
        "props.readonly_note": "您沒有變更此項目權限的權限。",
        "props.chmod_error_title": "權限錯誤",
        "props.chmod_error_msg": "無法更新權限：\n{error}",
        "props.calculating": "正在計算...",
        "props.details_empty": "此項目沒有可用的詳細中繼資料。",
        "props.invalid_name": "檔案名稱不可為空或包含路徑分隔符號。",
        "props.name_exists": "此位置已存在名為「{name}」的項目。",
        "type.folder": "檔案資料夾",
        "type.file": "檔案",
        "props.multi_title": "內容",
        "props.multi_summary": "{files} 個檔案，{folders} 個資料夾",
        "props.multi_selected_items": "已選取 {count} 個項目",
        "props.multi_types": "多種類型",
        "props.all_of_type": "全部為 {type}",
        "props.multi_locations": "多個位置",
        "props.all_in_location": "全部位於 {loc}",
        "props.opens_with_lbl": "開啟檔案:",
        "props.change_btn": "變更(C)...",
        "props.unknown_app": "未知的應用程式",
        "props.used_space_lbl": "已使用空間:",
        "props.free_space_lbl": "可用空間:",
        "props.capacity_lbl": "容量:",
        "props.filesystem_lbl": "檔案系統:",
        "props.tab_security": "安全性",
        "props.sec_object_name": "物件名稱:",
        "props.sec_principals_hdr": "群組或使用者名稱(G):",
        "props.sec_edit_hint": "若要變更權限，請按一下 [編輯]。",
        "props.sec_edit_btn": "編輯(E)...",
        "props.sec_editing_active": "已解鎖編輯 — 按一下 [套用] 或 [確定] 儲存。",
        "props.sec_perms_for": "{principal} 的權限(P)",
        "props.sec_allow": "允許",
        "props.sec_deny": "拒絕",
        "props.sec_perm_full": "完全控制",
        "props.sec_perm_modify": "修改",
        "props.sec_perm_rx": "讀取和執行",
        "props.sec_perm_read": "讀取",
        "props.sec_perm_write": "寫入",
        "props.sec_everyone": "Everyone",
        "props.sec_kind_user": "使用者",
        "props.sec_kind_group": "群組",
        "props.sec_kind_other": "其他",
        "props.sec_multi_note": "顯示的權限以第一個選取項目為準；變更將套用至所有選取項目。",
        "props.sec_perm_denied_msg": "更新安全性設定時存取被拒：\n{error}",
    },
    "ja": {
        "dlg.ok": "OK",
        "dlg.cancel": "キャンセル",
        "dlg.apply": "適用(A)",
        "dlg.props_title": "{name} のプロパティ",
        "dlg.rename_error_title": "名前を変更できません",
        "dlg.rename_error_msg": "「{name}」の名前を変更できませんでした:\n{error}",
        "col.name": "名前",
        "col.type": "種類",
        "details.type_lbl": "種類:",
        "details.loc_lbl": "場所:",
        "details.size_lbl": "サイズ:",
        "details.mod_lbl": "更新日時:",
        "details.perms_lbl": "アクセス権:",
        "props.tab_general": "全般",
        "props.tab_permissions": "アクセス権",
        "props.tab_details": "詳細",
        "props.col_property": "プロパティ",
        "props.col_value": "値",
        "props.dimensions": "大きさ",
        "props.width": "幅",
        "props.height": "高さ",
        "props.mime_type": "MIME の種類",
        "props.detail_name": "名前",
        "props.detail_type": "項目の種類",
        "props.detail_folder": "フォルダー パス",
        "props.size_on_disk_lbl": "ディスク上のサイズ:",
        "props.contains_lbl": "内容:",
        "props.contains_val": "ファイル: {files}、フォルダー: {folders}",
        "props.size_bytes": "{human} ({exact} バイト)",
        "props.created_lbl": "作成日時:",
        "props.accessed_lbl": "アクセス日時:",
        "props.attributes_lbl": "属性:",
        "props.attr_readonly": "読み取り専用(R)",
        "props.attr_hidden": "隠しファイル(H)",
        "props.attr_normal": "標準",
        "props.owner_group_hdr": "所有者",
        "props.owner_lbl": "所有者:",
        "props.group_lbl": "グループ:",
        "props.perm_matrix_hdr": "アクセス権",
        "props.col_role": "対象",
        "props.col_read": "読み取り",
        "props.col_write": "書き込み",
        "props.col_exec": "実行",
        "props.role_owner": "所有者",
        "props.role_group": "グループ",
        "props.role_others": "その他",
        "props.allow_exec": "プログラムとして実行可能",
        "props.readonly_note": "この項目のアクセス権を変更する権限がありません。",
        "props.chmod_error_title": "アクセス権エラー",
        "props.chmod_error_msg": "アクセス権を更新できませんでした:\n{error}",
        "props.calculating": "計算中...",
        "props.details_empty": "この項目の詳細メタデータはありません。",
        "props.invalid_name": "ファイル名を空にしたり、パス区切り文字を含めることはできません。",
        "props.name_exists": "この場所には既に「{name}」が存在します。",
        "type.folder": "ファイル フォルダー",
        "type.file": "ファイル",
        "props.multi_title": "プロパティ",
        "props.multi_summary": "ファイル: {files}、フォルダー: {folders}",
        "props.multi_selected_items": "{count} 個の項目を選択",
        "props.multi_types": "複数の種類",
        "props.all_of_type": "すべて {type}",
        "props.multi_locations": "複数の場所",
        "props.all_in_location": "すべて {loc} 内",
        "props.opens_with_lbl": "プログラム:",
        "props.change_btn": "変更(C)...",
        "props.unknown_app": "不明なアプリケーション",
        "props.used_space_lbl": "使用領域:",
        "props.free_space_lbl": "空き領域:",
        "props.capacity_lbl": "容量:",
        "props.filesystem_lbl": "ファイル システム:",
        "props.tab_security": "セキュリティ",
        "props.sec_object_name": "オブジェクト名:",
        "props.sec_principals_hdr": "グループ名またはユーザー名(G):",
        "props.sec_edit_hint": "アクセス許可を変更するには、[編集] をクリックします。",
        "props.sec_edit_btn": "編集(E)...",
        "props.sec_editing_active": "編集ロック解除済み — [適用] または [OK] で保存します。",
        "props.sec_perms_for": "{principal} のアクセス許可(P)",
        "props.sec_allow": "許可",
        "props.sec_deny": "拒否",
        "props.sec_perm_full": "フル コントロール",
        "props.sec_perm_modify": "変更",
        "props.sec_perm_rx": "読み取りと実行",
        "props.sec_perm_read": "読み取り",
        "props.sec_perm_write": "書き込み",
        "props.sec_everyone": "Everyone",
        "props.sec_kind_user": "ユーザー",
        "props.sec_kind_group": "グループ",
        "props.sec_kind_other": "その他",
        "props.sec_multi_note": "表示されるアクセス許可は最初の選択項目に基づきます。変更は選択したすべての項目に適用されます。",
        "props.sec_perm_denied_msg": "セキュリティ設定の更新中にアクセスが拒否されました:\n{error}",
    },
    "ko": {
        "dlg.ok": "확인",
        "dlg.cancel": "취소",
        "dlg.apply": "적용(A)",
        "dlg.props_title": "{name} 속성",
        "dlg.rename_error_title": "이름을 바꿀 수 없음",
        "dlg.rename_error_msg": "\"{name}\"의 이름을 바꿀 수 없습니다:\n{error}",
        "col.name": "이름",
        "col.type": "유형",
        "details.type_lbl": "파일 형식:",
        "details.loc_lbl": "위치:",
        "details.size_lbl": "크기:",
        "details.mod_lbl": "수정한 날짜:",
        "details.perms_lbl": "권한:",
        "props.tab_general": "일반",
        "props.tab_permissions": "권한",
        "props.tab_details": "자세히",
        "props.col_property": "속성",
        "props.col_value": "값",
        "props.dimensions": "크기(해상도)",
        "props.width": "너비",
        "props.height": "높이",
        "props.mime_type": "MIME 형식",
        "props.detail_name": "이름",
        "props.detail_type": "항목 유형",
        "props.detail_folder": "폴더 경로",
        "props.size_on_disk_lbl": "디스크 할당 크기:",
        "props.contains_lbl": "내용:",
        "props.contains_val": "파일 {files}개, 폴더 {folders}개",
        "props.size_bytes": "{human} ({exact} 바이트)",
        "props.created_lbl": "만든 날짜:",
        "props.accessed_lbl": "액세스한 날짜:",
        "props.attributes_lbl": "특성:",
        "props.attr_readonly": "읽기 전용(R)",
        "props.attr_hidden": "숨김(H)",
        "props.attr_normal": "일반",
        "props.owner_group_hdr": "소유권",
        "props.owner_lbl": "소유자:",
        "props.group_lbl": "그룹:",
        "props.perm_matrix_hdr": "액세스 권한",
        "props.col_role": "대상",
        "props.col_read": "읽기",
        "props.col_write": "쓰기",
        "props.col_exec": "실행",
        "props.role_owner": "소유자",
        "props.role_group": "그룹",
        "props.role_others": "기타",
        "props.allow_exec": "파일을 프로그램으로 실행 허용",
        "props.readonly_note": "이 항목의 권한을 변경할 수 있는 권한이 없습니다.",
        "props.chmod_error_title": "권한 오류",
        "props.chmod_error_msg": "권한을 업데이트할 수 없습니다:\n{error}",
        "props.calculating": "계산 중...",
        "props.details_empty": "이 항목에 대한 자세한 메타데이터가 없습니다.",
        "props.invalid_name": "파일 이름은 비워 두거나 경로 구분 기호를 포함할 수 없습니다.",
        "props.name_exists": "이 위치에 \"{name}\" 항목이 이미 있습니다.",
        "type.folder": "파일 폴더",
        "type.file": "파일",
        "props.multi_title": "속성",
        "props.multi_summary": "파일 {files}개, 폴더 {folders}개",
        "props.multi_selected_items": "{count}개 항목 선택됨",
        "props.multi_types": "여러 유형",
        "props.all_of_type": "모두 {type}",
        "props.multi_locations": "여러 위치",
        "props.all_in_location": "모두 {loc}에 있음",
        "props.opens_with_lbl": "연결 프로그램:",
        "props.change_btn": "변경(C)...",
        "props.unknown_app": "알 수 없는 응용 프로그램",
        "props.used_space_lbl": "사용 중인 공간:",
        "props.free_space_lbl": "사용 가능한 공간:",
        "props.capacity_lbl": "용량:",
        "props.filesystem_lbl": "파일 시스템:",
        "props.tab_security": "보안",
        "props.sec_object_name": "개체 이름:",
        "props.sec_principals_hdr": "그룹 또는 사용자 이름(G):",
        "props.sec_edit_hint": "권한을 변경하려면 [편집]을 클릭하십시오.",
        "props.sec_edit_btn": "편집(E)...",
        "props.sec_editing_active": "편집 잠금 해제됨 — 저장하려면 [적용] 또는 [확인]을 클릭하십시오.",
        "props.sec_perms_for": "{principal}의 사용 권한(P)",
        "props.sec_allow": "허용",
        "props.sec_deny": "거부",
        "props.sec_perm_full": "모든 권한",
        "props.sec_perm_modify": "수정",
        "props.sec_perm_rx": "읽기 및 실행",
        "props.sec_perm_read": "읽기",
        "props.sec_perm_write": "쓰기",
        "props.sec_everyone": "Everyone",
        "props.sec_kind_user": "사용자",
        "props.sec_kind_group": "그룹",
        "props.sec_kind_other": "기타",
        "props.sec_multi_note": "표시된 권한은 첫 번째 선택한 항목을 기준으로 하며, 변경 내용은 선택한 모든 항목에 적용됩니다.",
        "props.sec_perm_denied_msg": "보안 설정을 업데이트하는 동안 권한이 거부되었습니다:\n{error}",
    },
}

_EXT_MIME_FALLBACK: dict[str, str] = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".jpe": "image/jpeg",
    ".gif": "image/gif",
    ".bmp": "image/bmp",
    ".dib": "image/bmp",
    ".webp": "image/webp",
    ".svg": "image/svg+xml",
    ".ico": "image/x-icon",
    ".tif": "image/tiff",
    ".tiff": "image/tiff",
    ".txt": "text/plain",
    ".md": "text/markdown",
    ".markdown": "text/markdown",
    ".json": "application/json",
    ".xml": "application/xml",
    ".yaml": "application/x-yaml",
    ".yml": "application/x-yaml",
    ".toml": "application/toml",
    ".ini": "text/plain",
    ".cfg": "text/plain",
    ".conf": "text/plain",
    ".py": "text/x-python",
    ".js": "text/javascript",
    ".mjs": "text/javascript",
    ".ts": "text/typescript",
    ".sh": "application/x-shellscript",
    ".bash": "application/x-shellscript",
    ".css": "text/css",
    ".html": "text/html",
    ".htm": "text/html",
    ".desktop": "application/x-desktop",
    ".zip": "application/zip",
    ".tar": "application/x-tar",
    ".gz": "application/gzip",
    ".tgz": "application/gzip",
    ".bz2": "application/x-bzip2",
    ".xz": "application/x-xz",
    ".7z": "application/x-7z-compressed",
    ".pdf": "application/pdf",
    ".mp3": "audio/mpeg",
    ".flac": "audio/flac",
    ".wav": "audio/wav",
    ".ogg": "audio/ogg",
    ".mp4": "video/mp4",
    ".mkv": "video/x-matroska",
    ".webm": "video/webm",
}

# Properties dialog styles now live in explorer.css (loaded at canonical APP_CSS_PRIORITY = 812)
_PROPS_EXTRA_CSS = ""


def _ensure_props_css() -> None:
    global _PROPS_CSS_LOADED
    if _PROPS_CSS_LOADED or not _HAS_GTK:
        return
    css_path = Path(__file__).resolve().parent / "explorer.css"
    ensure_fn = getattr(_a7w, "ensure_aero7_css", None)
    if callable(ensure_fn):
        ensure_fn(css_path if css_path.is_file() else None)
    load_fn = getattr(_a7w, "load_app_css", None)
    if callable(load_fn) and css_path.is_file():
        load_fn(css_path)
    _PROPS_CSS_LOADED = True


def _normalize_lang_code(code: str | None) -> str:
    if not code:
        return "en"
    low = str(code).lower().replace("_", "-")
    if low.startswith("zh-tw") or low.startswith("zh-hk") or low.startswith("zh-hant"):
        return "zh-TW"
    if low.startswith("zh"):
        return "zh-CN"
    if low.startswith("ja"):
        return "ja"
    if low.startswith("ko"):
        return "ko"
    return "en"


def _tr(i18n: Any, key: str, **kwargs: Any) -> str:
    """Resolve i18n key via i18n.t() first, falling back to 5-language defaults."""
    if i18n is not None and hasattr(i18n, "t"):
        try:
            res = i18n.t(key, **kwargs)
            if isinstance(res, str) and res and res != key:
                return res
        except Exception:
            pass
    lang = _normalize_lang_code(getattr(i18n, "lang", "en") if i18n is not None else "en")
    table = _FALLBACK_STRINGS.get(lang, _FALLBACK_STRINGS["en"])
    raw = table.get(key) or _FALLBACK_STRINGS["en"].get(key) or key
    if kwargs:
        try:
            return raw.format(**kwargs)
        except Exception:
            return raw
    return raw


def _strip_colon(label: str) -> str:
    return label.rstrip(":： ").strip()


@dataclass
class PosixFileMeta:
    exists: bool
    is_dir: bool
    size: int
    mtime: float
    atime: float
    raw_mode: int
    imode: int
    symbolic: str
    octal: str
    owner: str
    group: str
    can_chmod: bool
    ctime: float = 0.0
    size_on_disk: int = 0


def format_size(size: int) -> str:
    if size < 0:
        return "0 B"
    if size < 1024:
        return f"{size} B"
    val = float(size)
    for unit in ("KB", "MB", "GB", "TB"):
        val /= 1024.0
        if val < 1024.0 or unit == "TB":
            return f"{val:.1f} {unit}" if val < 100 else f"{val:.0f} {unit}"
    return f"{size} B"


def format_mtime(ts: float) -> str:
    if ts <= 0:
        return "—"
    try:
        return datetime.datetime.fromtimestamp(ts).strftime("%Y/%m/%d %H:%M")
    except Exception:
        return "—"


def compute_size_on_disk(logical_size: int, st: os.stat_result | None = None) -> int:
    """
    Estimate physical disk allocation in bytes:
      - Uses POSIX st_blocks * 512 when available and meaningful.
      - Falls back to 4 KiB cluster-aligned allocation on non-POSIX hosts.
    """
    if logical_size <= 0:
        return 0
    if st is not None:
        blocks = getattr(st, "st_blocks", None)
        if isinstance(blocks, int) and blocks > 0:
            return blocks * 512
    return ((logical_size + 4095) // 4096) * 4096


def compute_dir_stats(
    root_path: str | Path,
    cancel_event: threading.Event | None = None,
    on_progress: Callable[[int, int, int], None] | None = None,
    progress_interval: float = 0.08,
) -> tuple[int, int, int]:
    """
    Iteratively calculate (total_bytes, file_count, folder_count) under root_path.
    Does not follow symlinks (prevents infinite cycles) and stops immediately on cancel_event.
    """
    def _wrap_progress(total_b: int, _disk_b: int, files: int, folders: int) -> None:
        if on_progress is not None:
            on_progress(total_b, files, folders)

    total_bytes, _disk_bytes, file_count, folder_count = compute_dir_stats_with_disk(
        root_path,
        cancel_event=cancel_event,
        on_progress=_wrap_progress if on_progress is not None else None,
        progress_interval=progress_interval,
    )
    return total_bytes, file_count, folder_count


def compute_dir_stats_with_disk(
    root_path: str | Path,
    cancel_event: threading.Event | None = None,
    on_progress: Callable[[int, int, int, int], None] | None = None,
    progress_interval: float = 0.08,
) -> tuple[int, int, int, int]:
    """
    Iteratively calculate (total_bytes, total_disk_bytes, file_count, folder_count)
    under root_path without following symlinks.
    """
    total_bytes = 0
    total_disk_bytes = 0
    file_count = 0
    folder_count = 0
    stack: list[str] = [str(root_path)]
    last_emit = time.monotonic()

    while stack:
        if cancel_event is not None and cancel_event.is_set():
            break
        cur = stack.pop()
        try:
            with os.scandir(cur) as it:
                for entry in it:
                    if cancel_event is not None and cancel_event.is_set():
                        break
                    try:
                        if entry.is_symlink():
                            file_count += 1
                            try:
                                st = entry.stat(follow_symlinks=False)
                                total_bytes += st.st_size
                                total_disk_bytes += compute_size_on_disk(st.st_size, st)
                            except OSError:
                                pass
                        elif entry.is_dir(follow_symlinks=False):
                            folder_count += 1
                            stack.append(entry.path)
                        else:
                            file_count += 1
                            try:
                                st = entry.stat(follow_symlinks=False)
                                total_bytes += st.st_size
                                total_disk_bytes += compute_size_on_disk(st.st_size, st)
                            except OSError:
                                pass
                    except OSError:
                        continue
                    if on_progress is not None:
                        now = time.monotonic()
                        if now - last_emit >= progress_interval:
                            last_emit = now
                            on_progress(total_bytes, total_disk_bytes, file_count, folder_count)
        except OSError:
            continue

    if on_progress is not None and (cancel_event is None or not cancel_event.is_set()):
        on_progress(total_bytes, total_disk_bytes, file_count, folder_count)
    return total_bytes, total_disk_bytes, file_count, folder_count


def read_posix_meta(path: str | Path | None) -> PosixFileMeta | None:
    """Read local file/directory stat metadata, owner/group names, and chmod eligibility."""
    if not path:
        return None
    p = Path(path)
    try:
        st = p.stat()
    except OSError:
        try:
            st = p.lstat()
        except OSError:
            return None

    imode = stat.S_IMODE(st.st_mode)
    owner_name = str(st.st_uid)
    group_name = str(st.st_gid)
    if pwd is not None:
        try:
            owner_name = pwd.getpwuid(st.st_uid).pw_name
        except KeyError:
            pass
    if grp is not None:
        try:
            group_name = grp.getgrgid(st.st_gid).gr_name
        except KeyError:
            pass

    geteuid = getattr(os, "geteuid", None)
    if geteuid is not None:
        euid = geteuid()
        can_chmod = (euid == 0) or (euid == st.st_uid)
    else:
        can_chmod = True

    if stat.S_ISLNK(st.st_mode):
        can_chmod = False

    is_dir = stat.S_ISDIR(st.st_mode)
    logical_size = 0 if is_dir else st.st_size
    birth = getattr(st, "st_birthtime", None)
    ctime = float(birth) if isinstance(birth, (int, float)) and birth > 0 else float(st.st_ctime)

    return PosixFileMeta(
        exists=True,
        is_dir=is_dir,
        size=logical_size,
        mtime=st.st_mtime,
        atime=st.st_atime,
        raw_mode=st.st_mode,
        imode=imode,
        symbolic=stat.filemode(st.st_mode),
        octal=f"{imode:04o}",
        owner=owner_name,
        group=group_name,
        can_chmod=can_chmod,
        ctime=ctime,
        size_on_disk=0 if is_dir else compute_size_on_disk(logical_size, st),
    )


def build_mode_from_matrix(
    base_imode: int,
    matrix: dict[str, tuple[bool, bool, bool]],
) -> int:
    """Combine preserved special bits (setuid/setgid/sticky) with updated rwx flags."""
    special = base_imode & ~0o777
    rwx = 0
    for role, (r_bit, w_bit, x_bit) in ROLE_BITS:
        r_on, w_on, x_on = matrix.get(role, (False, False, False))
        if r_on:
            rwx |= r_bit
        if w_on:
            rwx |= w_bit
        if x_on:
            rwx |= x_bit
    return special | rwx


def format_mode_preview(raw_mode: int, new_imode: int) -> tuple[str, str]:
    """Return (symbolic_str, octal_str) reflecting new_imode on original file type bits."""
    ftype = stat.S_IFMT(raw_mode)
    sym = stat.filemode(ftype | new_imode)
    return sym, f"{new_imode:04o}"


def is_readonly_mode(imode: int) -> bool:
    """True when all POSIX write bits (owner/group/others) are cleared."""
    return (imode & _ALL_WRITE_BITS) == 0


def apply_readonly_to_mode(imode: int, readonly: bool) -> int:
    """Return updated permission mode with read-only state applied cleanly."""
    if readonly:
        return imode & ~_ALL_WRITE_BITS
    return imode | stat.S_IWUSR


def is_hidden_name(name: str) -> bool:
    """True for POSIX dotfile names (excluding '.' and '..')."""
    return bool(name) and name.startswith(".") and name not in (".", "..")


def toggle_hidden_name(name: str, hidden: bool) -> str:
    """Return filename with leading dot toggled according to hidden flag."""
    if not name or name in (".", ".."):
        return name
    if hidden:
        return name if name.startswith(".") else f".{name}"
    stripped = name.lstrip(".")
    return stripped if stripped else name


def guess_mime_type(path: str | Path, is_dir: bool = False) -> str:
    """Guess MIME type using Python stdlib mimetypes + clean extension fallbacks."""
    if is_dir:
        return "inode/directory"
    p = Path(path)
    low_name = p.name.lower()
    if low_name.endswith(".tar.gz") or low_name.endswith(".tgz"):
        return "application/gzip"
    if low_name.endswith(".tar.bz2") or low_name.endswith(".tbz2"):
        return "application/x-bzip2"
    if low_name.endswith(".tar.xz") or low_name.endswith(".txz"):
        return "application/x-xz"
    ext = p.suffix.lower()
    if ext in _EXT_MIME_FALLBACK:
        return _EXT_MIME_FALLBACK[ext]
    guessed, _encoding = mimetypes.guess_type(str(p))
    if guessed:
        return guessed
    return "application/octet-stream"


def _parse_jpeg_dimensions(fp: Any) -> tuple[int, int] | None:
    """Incrementally scan JPEG segments to extract (width, height) from SOF markers."""
    sof_markers = {
        0xC0, 0xC1, 0xC2, 0xC3,
        0xC5, 0xC6, 0xC7,
        0xC9, 0xCA, 0xCB,
        0xCD, 0xCE, 0xCF,
    }
    fp.seek(2)
    max_segments = 512
    for _ in range(max_segments):
        byte = fp.read(1)
        if not byte:
            return None
        # Find 0xFF marker prefix
        while byte != b"\xff":
            byte = fp.read(1)
            if not byte:
                return None
        # Skip repeated 0xFF fill bytes
        while byte == b"\xff":
            byte = fp.read(1)
            if not byte:
                return None
        marker = byte[0]
        if marker in (0xD9, 0xDA):  # EOI or SOS (compressed entropy data starts)
            return None
        if marker == 0x00 or marker == 0x01 or (0xD0 <= marker <= 0xD8):
            continue
        len_bytes = fp.read(2)
        if len(len_bytes) < 2:
            return None
        seg_len = struct.unpack(">H", len_bytes)[0]
        if seg_len < 2:
            return None
        if marker in sof_markers:
            if seg_len < 7:
                return None
            sof = fp.read(5)
            if len(sof) < 5:
                return None
            height, width = struct.unpack(">HH", sof[1:5])
            if width > 0 and height > 0:
                return (width, height)
            return None
        fp.seek(seg_len - 2, os.SEEK_CUR)
    return None


def _parse_webp_dimensions(head: bytes) -> tuple[int, int] | None:
    """Parse RIFF WEBP (VP8 / VP8L / VP8X) dimensions from header bytes."""
    if len(head) < 25 or head[:4] != b"RIFF" or head[8:12] != b"WEBP":
        return None
    chunk = head[12:16]
    if chunk == b"VP8X" and len(head) >= 30:
        w = 1 + int.from_bytes(head[24:27], "little")
        h = 1 + int.from_bytes(head[27:30], "little")
        return (w, h) if (w > 0 and h > 0) else None
    if chunk == b"VP8L" and len(head) >= 25 and head[20] == 0x2F:
        bits = struct.unpack("<I", head[21:25])[0]
        w = (bits & 0x3FFF) + 1
        h = ((bits >> 14) & 0x3FFF) + 1
        return (w, h) if (w > 0 and h > 0) else None
    if chunk == b"VP8 " and len(head) >= 30 and head[23:26] == b"\x9d\x01\x2a":
        raw_w, raw_h = struct.unpack("<HH", head[26:30])
        w = raw_w & 0x3FFF
        h = raw_h & 0x3FFF
        return (w, h) if (w > 0 and h > 0) else None
    return None


def parse_image_dimensions(path: str | Path | None) -> tuple[int, int] | None:
    """
    Pure-stdlib image header parser returning (width, height) for PNG, JPEG, GIF,
    BMP, and WebP files without Pillow or external dependencies.
    Returns None if unreadable, non-image, or malformed.
    """
    if not path:
        return None
    p = Path(path)
    try:
        if not p.is_file():
            return None
        with open(p, "rb") as fp:
            head = fp.read(32)
            if len(head) < 10:
                return None

            # PNG: 8-byte signature + length(4) + 'IHDR'(4) + width(4) + height(4)
            if head.startswith(b"\x89PNG\r\n\x1a\n") and len(head) >= 24 and head[12:16] == b"IHDR":
                w, h = struct.unpack(">II", head[16:24])
                return (w, h) if (w > 0 and h > 0) else None

            # GIF: 'GIF87a' / 'GIF89a' + little-endian uint16 width, height
            if head[:6] in (b"GIF87a", b"GIF89a"):
                w, h = struct.unpack("<HH", head[6:10])
                return (w, h) if (w > 0 and h > 0) else None

            # BMP: 'BM' + 14-byte file header + DIB header
            if head[:2] == b"BM" and len(head) >= 22:
                dib_size = struct.unpack("<I", head[14:18])[0]
                if dib_size == 12:
                    w, h = struct.unpack("<HH", head[18:22])
                    return (w, h) if (w > 0 and h > 0) else None
                if dib_size >= 40 and len(head) >= 26:
                    w, h = struct.unpack("<ii", head[18:26])
                    h = abs(h)
                    return (w, h) if (w > 0 and h > 0) else None
                return None

            # WebP: RIFF....WEBP
            if head[:4] == b"RIFF" and len(head) >= 16 and head[8:12] == b"WEBP":
                return _parse_webp_dimensions(head)

            # JPEG: 0xFF 0xD8 SOI marker
            if head[:2] == b"\xff\xd8":
                return _parse_jpeg_dimensions(fp)
    except OSError:
        return None
    except Exception:
        return None
    return None


def read_detail_rows(
    path: str | Path | None,
    meta: PosixFileMeta | None,
    i18n: Any,
) -> list[tuple[str, str]]:
    """
    Build classic Windows 7 'Details' tab two-column (Property, Value) rows.
    Uses pure Python stdlib (zero Pillow / GTK dependencies), including PNG/JPEG/GIF/BMP/WebP
    header dimension parsing (e.g. '2560 × 1440').
    """
    if meta is None and path:
        meta = read_posix_meta(path)
    if not path and meta is None:
        return []

    rows: list[tuple[str, str]] = []
    p = Path(path) if path else None
    is_dir = bool(meta.is_dir) if meta is not None else bool(p and p.is_dir())

    if p is not None:
        rows.append((_strip_colon(_tr(i18n, "props.detail_name")), p.name or str(p)))
        if is_dir:
            item_type = _tr(i18n, "type.folder")
        else:
            ext = p.suffix
            base_type = _tr(i18n, "type.file")
            item_type = f"{ext.lstrip('.').upper()} {base_type} ({ext})" if ext else base_type
        rows.append((_strip_colon(_tr(i18n, "props.detail_type")), item_type))
        rows.append((_strip_colon(_tr(i18n, "props.detail_folder")), str(p.parent)))
        rows.append((_strip_colon(_tr(i18n, "props.mime_type")), guess_mime_type(p, is_dir=is_dir)))

        if not is_dir:
            dims = parse_image_dimensions(p)
            if dims is not None:
                w, h = dims
                rows.append((_strip_colon(_tr(i18n, "props.dimensions")), f"{w} × {h}"))
                rows.append((_strip_colon(_tr(i18n, "props.width")), f"{w} px"))
                rows.append((_strip_colon(_tr(i18n, "props.height")), f"{h} px"))

    if meta is not None:
        if not is_dir:
            rows.append(
                (
                    _strip_colon(_tr(i18n, "details.size_lbl")),
                    _tr(i18n, "props.size_bytes", human=format_size(meta.size), exact=f"{meta.size:,}"),
                )
            )
            disk_sz = meta.size_on_disk if meta.size_on_disk > 0 else compute_size_on_disk(meta.size)
            rows.append(
                (
                    _strip_colon(_tr(i18n, "props.size_on_disk_lbl")),
                    _tr(i18n, "props.size_bytes", human=format_size(disk_sz), exact=f"{disk_sz:,}"),
                )
            )
        if meta.ctime > 0:
            rows.append((_strip_colon(_tr(i18n, "props.created_lbl")), format_mtime(meta.ctime)))
        if meta.mtime > 0:
            rows.append((_strip_colon(_tr(i18n, "details.mod_lbl")), format_mtime(meta.mtime)))
        if meta.atime > 0:
            rows.append((_strip_colon(_tr(i18n, "props.accessed_lbl")), format_mtime(meta.atime)))

        rows.append((_strip_colon(_tr(i18n, "props.owner_lbl")), meta.owner))
        rows.append((_strip_colon(_tr(i18n, "props.group_lbl")), meta.group))
        rows.append((_strip_colon(_tr(i18n, "details.perms_lbl")), f"{meta.symbolic} ({meta.octal})"))

        attr_parts: list[str] = []
        if is_readonly_mode(meta.imode):
            attr_parts.append(_tr(i18n, "props.attr_readonly").replace("(R)", "").strip())
        if p is not None and is_hidden_name(p.name):
            attr_parts.append(_tr(i18n, "props.attr_hidden").replace("(H)", "").strip())
        attr_val = ", ".join(attr_parts) if attr_parts else _tr(i18n, "props.attr_normal")
        rows.append((_strip_colon(_tr(i18n, "props.attributes_lbl")), attr_val))

    return rows


@dataclass
class MultiItemSummary:
    """Aggregated metadata summary for multi-selection Win7 Properties dialog."""

    item_count: int
    file_count: int
    folder_count: int
    total_bytes: int
    total_size_on_disk: int
    common_location: str
    type_summary: str
    has_dirs: bool
    paths: tuple[str, ...]


def aggregate_entries_summary(
    entries: Sequence[Any],
    i18n: Any = None,
    *,
    recursive: bool = False,
    cancel_event: threading.Event | None = None,
    on_progress: Callable[[int, int, int, int], None] | None = None,
) -> MultiItemSummary:
    """
    Aggregate item count, combined file/folder counts, total size, size on disk,
    common location, and type label for a multi-item selection.

    Works headlessly with `fs.FileEntry`, duck-typed entries, or `Path`/`str` items.
    When `recursive=True`, directory entries are traversed iteratively (cancellable)
    so total bytes and nested file/folder counts match Windows 7 Properties.
    """
    file_count = 0
    folder_count = 0
    total_bytes = 0
    total_disk = 0
    parents: set[str] = set()
    type_keys: set[str] = set()
    paths: list[str] = []
    dir_paths: list[str] = []

    for item in entries:
        if cancel_event is not None and cancel_event.is_set():
            break
        if isinstance(item, (str, Path)):
            p = Path(item)
            path_str: str | None = str(p)
            try:
                st = p.lstat()
                is_dir = stat.S_ISDIR(st.st_mode)
                sz = 0 if is_dir else st.st_size
                disk_sz = 0 if is_dir else compute_size_on_disk(sz, st)
            except OSError:
                is_dir = p.is_dir()
                sz = 0
                disk_sz = 0
            type_key = "type.folder" if is_dir else "type.file"
            uri_str = ""
        else:
            path_str = getattr(item, "path", None)
            is_dir = bool(getattr(item, "is_dir", False))
            type_key = str(getattr(item, "type_key", "type.folder" if is_dir else "type.file"))
            uri_str = str(getattr(item, "uri", "") or "")
            sz = 0
            disk_sz = 0
            if not is_dir:
                if path_str:
                    try:
                        st = os.lstat(path_str)
                        sz = st.st_size
                        disk_sz = compute_size_on_disk(sz, st)
                    except OSError:
                        sz = max(0, int(getattr(item, "size", 0) or 0))
                        disk_sz = compute_size_on_disk(sz)
                else:
                    sz = max(0, int(getattr(item, "size", 0) or 0))
                    disk_sz = compute_size_on_disk(sz)

        type_keys.add(type_key)
        if path_str:
            paths.append(path_str)
            parents.add(str(Path(path_str).parent))
        elif uri_str:
            parents.add(uri_str.rsplit("/", 1)[0] or uri_str)

        if is_dir:
            folder_count += 1
            if path_str:
                dir_paths.append(path_str)
        else:
            file_count += 1
            total_bytes += sz
            total_disk += disk_sz

    if recursive and dir_paths:
        base_bytes = total_bytes
        base_disk = total_disk
        base_files = file_count
        base_folders = folder_count
        acc_bytes = 0
        acc_disk = 0
        acc_files = 0
        acc_folders = 0
        for dp in dir_paths:
            if cancel_event is not None and cancel_event.is_set():
                break

            def _sub_progress(
                sb: int,
                sd: int,
                sf: int,
                sdir: int,
                _ab: int = acc_bytes,
                _ad: int = acc_disk,
                _af: int = acc_files,
                _adir: int = acc_folders,
            ) -> None:
                if on_progress is not None:
                    on_progress(
                        base_bytes + _ab + sb,
                        base_disk + _ad + sd,
                        base_files + _af + sf,
                        base_folders + _adir + sdir,
                    )

            sb, sd, sf, sdir = compute_dir_stats_with_disk(
                dp,
                cancel_event=cancel_event,
                on_progress=_sub_progress if on_progress is not None else None,
            )
            acc_bytes += sb
            acc_disk += sd
            acc_files += sf
            acc_folders += sdir

        total_bytes = base_bytes + acc_bytes
        total_disk = base_disk + acc_disk
        file_count = base_files + acc_files
        folder_count = base_folders + acc_folders
        if on_progress is not None and (cancel_event is None or not cancel_event.is_set()):
            on_progress(total_bytes, total_disk, file_count, folder_count)

    if len(parents) == 1:
        only_parent = next(iter(parents))
        common_location = _tr(i18n, "props.all_in_location", loc=only_parent)
    elif len(parents) > 1:
        common_location = _tr(i18n, "props.multi_locations")
    else:
        common_location = "—"

    if len(type_keys) == 1:
        only_tk = next(iter(type_keys))
        type_summary = _tr(i18n, "props.all_of_type", type=_tr(i18n, only_tk))
    else:
        type_summary = _tr(i18n, "props.multi_types")

    return MultiItemSummary(
        item_count=len(entries),
        file_count=file_count,
        folder_count=folder_count,
        total_bytes=total_bytes,
        total_size_on_disk=total_disk,
        common_location=common_location,
        type_summary=type_summary,
        has_dirs=bool(dir_paths),
        paths=tuple(paths),
    )


def get_drive_usage_info(entry: Any) -> dict[str, Any] | None:
    """
    Detect if `entry` represents a drive or filesystem mountpoint and return
    `{used_bytes, free_bytes, total_bytes, used_fraction, fs_type, mount_path}`,
    or None for ordinary files and subdirectories.
    """
    if entry is None:
        return None
    total = int(getattr(entry, "total_bytes", 0) or 0)
    mount_path = getattr(entry, "mount_path", None) or getattr(entry, "path", None)
    is_drive_obj = hasattr(entry, "mount_path") and total > 0
    if not is_drive_obj:
        if not mount_path or not bool(getattr(entry, "is_dir", False)):
            return None
        try:
            if not (str(mount_path) == "/" or os.path.ismount(str(mount_path))):
                return None
        except OSError:
            return None

    used = int(getattr(entry, "used_bytes", 0) or 0)
    free = int(getattr(entry, "free_bytes", 0) or 0)
    if total <= 0 and mount_path:
        try:
            du = shutil.disk_usage(str(mount_path))
            total, used, free = int(du.total), int(du.used), int(du.free)
        except OSError:
            return None
    if total <= 0:
        return None

    fs_type = "Linux"
    if mount_path and os.path.isfile("/proc/mounts"):
        try:
            norm_mp = os.path.realpath(str(mount_path))
            best_len = -1
            with open("/proc/mounts", "r", encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    parts = line.split()
                    if len(parts) >= 3:
                        mp = parts[1].replace("\\040", " ")
                        if norm_mp == mp or (mp != "/" and norm_mp.startswith(mp + "/")) or mp == "/":
                            if len(mp) > best_len:
                                best_len = len(mp)
                                fs_type = parts[2].upper()
        except Exception:
            pass

    frac = max(0.0, min(1.0, float(used) / float(total)))
    return {
        "used_bytes": used,
        "free_bytes": free,
        "total_bytes": total,
        "used_fraction": frac,
        "fs_type": fs_type,
        "mount_path": str(mount_path or "/"),
    }


def draw_win7_drive_pie_chart(cr: Any, width: int, height: int, used_fraction: float) -> None:
    """
    Render the iconic Windows 7 Drive Properties 3D beveled Used (blue) / Free (magenta)
    elliptical pie chart via Cairo.
    """
    if width <= 8 or height <= 8:
        return
    frac = max(0.0, min(1.0, float(used_fraction)))
    cx = float(width) * 0.5
    cy = float(height) * 0.44
    rx = min(float(width) * 0.42, 78.0)
    ry = rx * 0.50
    depth = max(10.0, min(18.0, float(height) * 0.16))

    start_a = -math.pi * 0.5
    split_a = start_a + frac * 2.0 * math.pi
    end_a = start_a + 2.0 * math.pi

    def _draw_disk_slice(a0: float, a1: float, y_off: float, rgb: tuple[float, float, float]) -> None:
        if a1 - a0 <= 1e-4:
            return
        cr.save()
        cr.translate(cx, cy + y_off)
        cr.scale(1.0, ry / rx)
        cr.move_to(0.0, 0.0)
        cr.arc(0.0, 0.0, rx, a0, a1)
        cr.close_path()
        cr.set_source_rgb(*rgb)
        cr.fill()
        cr.restore()

    # Soft drop shadow under 3D disk
    cr.save()
    cr.translate(cx, cy + depth + 4.0)
    cr.scale(1.0, (ry / rx) * 0.96)
    cr.arc(0.0, 0.0, rx * 1.02, 0.0, 2.0 * math.pi)
    cr.set_source_rgba(0.10, 0.14, 0.22, 0.16)
    cr.fill()
    cr.restore()

    # 3D extruded wall (stack layers bottom-up for smooth bevel without clipping artifacts)
    steps = max(6, int(round(depth)))
    for i in range(steps, 0, -1):
        dy = float(i) * (depth / float(steps))
        _draw_disk_slice(start_a, split_a, dy, (0.08, 0.36, 0.64))
        _draw_disk_slice(split_a, end_a, dy, (0.64, 0.11, 0.45))

    # Top faces: Win7 signature Blue (#2688DC) for Used, Magenta (#DC2C98) for Free
    _draw_disk_slice(start_a, split_a, 0.0, (0.15, 0.53, 0.86))
    _draw_disk_slice(split_a, end_a, 0.0, (0.86, 0.18, 0.60))

    # Crisp glass highlight & outline rim on top ellipse
    cr.save()
    cr.translate(cx, cy)
    cr.scale(1.0, ry / rx)
    cr.arc(0.0, 0.0, rx, 0.0, 2.0 * math.pi)
    cr.set_source_rgba(1.0, 1.0, 1.0, 0.22)
    cr.set_line_width(1.5)
    cr.stroke()
    cr.restore()


# ---------------------------------------------------------------------------
# Authentic Win7 Security Tab Engine (POSIX Mode Bits + getfacl / setfacl ACL)
# ---------------------------------------------------------------------------

SECURITY_PERMS: tuple[tuple[str, str], ...] = (
    ("full_control", "props.sec_perm_full"),
    ("modify", "props.sec_perm_modify"),
    ("read_execute", "props.sec_perm_rx"),
    ("read", "props.sec_perm_read"),
    ("write", "props.sec_perm_write"),
)


@dataclass
class AclPrincipal:
    """Single POSIX/ACL principal row for the Win7 Security tab."""

    kind: str  # "owner" | "group" | "other" | "named_user" | "named_group"
    name: str
    display_name: str
    read: bool
    write: bool
    execute: bool
    is_extended: bool = False
    acl_spec_prefix: str = ""


def format_rwx_perms(r: bool, w: bool, x: bool) -> str:
    """Return 3-char POSIX permission triple such as 'rwx', 'r-x', or '---'."""
    return ("r" if r else "-") + ("w" if w else "-") + ("x" if x else "-")


def _parse_rwx_triple(raw: str) -> tuple[bool, bool, bool]:
    s = (raw or "").strip().lower()
    return ("r" in s, "w" in s, "x" in s)


def rwx_to_security_allow_map(r: bool, w: bool, x: bool) -> dict[str, bool]:
    """Map POSIX (r, w, x) flags to Win7 Security tab Allow checkboxes."""
    return {
        "full_control": bool(r and w and x),
        "modify": bool(r and w),
        "read_execute": bool(r and x),
        "read": bool(r),
        "write": bool(w),
    }


def apply_security_perm_toggle(
    rwx: tuple[bool, bool, bool],
    perm_key: str,
    *,
    allow: bool,
    active: bool,
) -> tuple[bool, bool, bool]:
    """
    Compute updated POSIX `(read, write, execute)` bits after toggling a Win7
    Security tab `Allow` or `Deny` checkbox for `perm_key`.
    """
    r, w, x = bool(rwx[0]), bool(rwx[1]), bool(rwx[2])
    if allow:
        if active:
            if perm_key == "full_control":
                return (True, True, True)
            if perm_key == "modify":
                return (True, True, x)
            if perm_key == "read_execute":
                return (True, w, True)
            if perm_key == "read":
                return (True, w, x)
            if perm_key == "write":
                return (r, True, x)
        else:
            if perm_key == "full_control":
                return (r, w, False) if (r and w and x) else (r, w, x)
            if perm_key == "modify":
                return (r, False, x)
            if perm_key == "read_execute":
                return (r, w, False)
            if perm_key == "read":
                return (False, w, x)
            if perm_key == "write":
                return (r, False, x)
    else:
        if active:
            if perm_key == "full_control":
                return (False, False, False)
            if perm_key == "modify":
                return (r, False, x)
            if perm_key == "read_execute":
                return (False, w, False)
            if perm_key == "read":
                return (False, w, x)
            if perm_key == "write":
                return (r, False, x)
    return (r, w, x)


def _format_principal_display(kind: str, name: str, i18n: Any = None) -> str:
    if kind in ("owner", "named_user"):
        return f"{name} ({_tr(i18n, 'props.sec_kind_user')})"
    if kind in ("group", "named_group"):
        return f"{name} ({_tr(i18n, 'props.sec_kind_group')})"
    everyone = _tr(i18n, "props.sec_everyone")
    return f"{everyone} ({_tr(i18n, 'props.sec_kind_other')})"


def build_posix_principals_from_meta(
    meta: PosixFileMeta,
    *,
    i18n: Any = None,
) -> list[AclPrincipal]:
    """Construct base Owner / Group / Everyone principals directly from `os.stat` mode bits."""
    im = meta.imode
    return [
        AclPrincipal(
            kind="owner",
            name=meta.owner,
            display_name=_format_principal_display("owner", meta.owner, i18n),
            read=bool(im & stat.S_IRUSR),
            write=bool(im & stat.S_IWUSR),
            execute=bool(im & stat.S_IXUSR),
            is_extended=False,
        ),
        AclPrincipal(
            kind="group",
            name=meta.group,
            display_name=_format_principal_display("group", meta.group, i18n),
            read=bool(im & stat.S_IRGRP),
            write=bool(im & stat.S_IWGRP),
            execute=bool(im & stat.S_IXGRP),
            is_extended=False,
        ),
        AclPrincipal(
            kind="other",
            name="Everyone",
            display_name=_format_principal_display("other", "Everyone", i18n),
            read=bool(im & stat.S_IROTH),
            write=bool(im & stat.S_IWOTH),
            execute=bool(im & stat.S_IXOTH),
            is_extended=False,
        ),
    ]


def parse_getfacl_output(
    stdout: str,
    owner_name: str = "",
    group_name: str = "",
    *,
    i18n: Any = None,
) -> list[AclPrincipal]:
    """
    Parse `getfacl -p --omit-header <path>` output into ordered `AclPrincipal`
    entries: Owner, Group, Everyone (other), plus extended named user/group ACLs.
    """
    owner_p: AclPrincipal | None = None
    group_p: AclPrincipal | None = None
    other_p: AclPrincipal | None = None
    named_users: list[AclPrincipal] = []
    named_groups: list[AclPrincipal] = []

    for raw_line in (stdout or "").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("default:"):
            continue
        # Strip inline `#effective:...` comment after permissions field
        if "#" in line:
            line = line.split("#", 1)[0].strip()
        parts = line.split(":")
        if len(parts) < 3:
            continue
        tag = parts[0].strip().lower()
        qual = parts[1].strip()
        perm_str = parts[2].strip()
        if tag == "mask":
            continue
        r, w, x = _parse_rwx_triple(perm_str)
        if tag == "user":
            if not qual:
                nm = owner_name or "owner"
                owner_p = AclPrincipal(
                    kind="owner",
                    name=nm,
                    display_name=_format_principal_display("owner", nm, i18n),
                    read=r,
                    write=w,
                    execute=x,
                    is_extended=False,
                )
            else:
                named_users.append(
                    AclPrincipal(
                        kind="named_user",
                        name=qual,
                        display_name=_format_principal_display("named_user", qual, i18n),
                        read=r,
                        write=w,
                        execute=x,
                        is_extended=True,
                        acl_spec_prefix=f"u:{qual}",
                    )
                )
        elif tag == "group":
            if not qual:
                nm = group_name or "group"
                group_p = AclPrincipal(
                    kind="group",
                    name=nm,
                    display_name=_format_principal_display("group", nm, i18n),
                    read=r,
                    write=w,
                    execute=x,
                    is_extended=False,
                )
            else:
                named_groups.append(
                    AclPrincipal(
                        kind="named_group",
                        name=qual,
                        display_name=_format_principal_display("named_group", qual, i18n),
                        read=r,
                        write=w,
                        execute=x,
                        is_extended=True,
                        acl_spec_prefix=f"g:{qual}",
                    )
                )
        elif tag == "other":
            other_p = AclPrincipal(
                kind="other",
                name="Everyone",
                display_name=_format_principal_display("other", "Everyone", i18n),
                read=r,
                write=w,
                execute=x,
                is_extended=False,
            )

    ordered: list[AclPrincipal] = []
    if owner_p is not None:
        ordered.append(owner_p)
    if group_p is not None:
        ordered.append(group_p)
    if other_p is not None:
        ordered.append(other_p)
    ordered.extend(named_users)
    ordered.extend(named_groups)
    return ordered


def read_security_principals(
    path: str | Path | None,
    meta: PosixFileMeta | None = None,
    *,
    i18n: Any = None,
    use_getfacl: bool = True,
) -> list[AclPrincipal]:
    """
    Read POSIX + extended ACL principals for `path`.
    Uses `getfacl -p --omit-header` when available, with clean fallback to `os.stat`.
    """
    m = meta if meta is not None else read_posix_meta(path)
    if m is None:
        return []
    if use_getfacl and path:
        getfacl_bin = shutil.which("getfacl")
        if getfacl_bin:
            try:
                proc = subprocess.run(
                    [getfacl_bin, "-p", "--omit-header", str(path)],
                    capture_output=True,
                    text=True,
                    timeout=3.0,
                    check=False,
                )
                if proc.returncode == 0 and proc.stdout.strip():
                    parsed = parse_getfacl_output(
                        proc.stdout,
                        owner_name=m.owner,
                        group_name=m.group,
                        i18n=i18n,
                    )
                    if parsed:
                        return parsed
            except Exception:
                pass
    return build_posix_principals_from_meta(m, i18n=i18n)


def compute_updated_posix_mode(
    base_imode: int,
    principals: Sequence[AclPrincipal],
) -> int:
    """
    Preserve special POSIX bits (setuid/setgid/sticky) and compute the updated
    9-bit rwxrwxrwx mode from Owner/Group/Other `AclPrincipal` entries.
    """
    special = base_imode & ~0o777
    rwx = base_imode & 0o777
    bit_map = {
        "owner": (stat.S_IRUSR, stat.S_IWUSR, stat.S_IXUSR),
        "group": (stat.S_IRGRP, stat.S_IWGRP, stat.S_IXGRP),
        "other": (stat.S_IROTH, stat.S_IWOTH, stat.S_IXOTH),
    }
    for p in principals:
        bits = bit_map.get(p.kind)
        if bits is None:
            continue
        r_bit, w_bit, x_bit = bits
        rwx &= ~(r_bit | w_bit | x_bit)
        if p.read:
            rwx |= r_bit
        if p.write:
            rwx |= w_bit
        if p.execute:
            rwx |= x_bit
    return special | rwx


def apply_security_principals(
    path: str | Path,
    base_imode: int,
    principals: Sequence[AclPrincipal],
    *,
    setfacl_bin: str | None = None,
) -> tuple[int, list[str]]:
    """
    Commit `principals` to `path` via `os.chmod` (for Owner/Group/Other) and
    `setfacl -m` (for named POSIX ACL entries when `setfacl` is available).
    Raises `PermissionError` / `OSError` cleanly on failure.
    """
    new_imode = compute_updated_posix_mode(base_imode, principals)
    if new_imode != base_imode:
        os.chmod(path, new_imode)

    applied_acls: list[str] = []
    ext_entries = [p for p in principals if p.is_extended and p.acl_spec_prefix]
    if ext_entries:
        bin_path = setfacl_bin if setfacl_bin is not None else shutil.which("setfacl")
        if bin_path:
            specs = [
                f"{p.acl_spec_prefix}:{format_rwx_perms(p.read, p.write, p.execute)}"
                for p in ext_entries
            ]
            proc = subprocess.run(
                [bin_path, "-m", ",".join(specs), str(path)],
                capture_output=True,
                text=True,
                timeout=3.0,
                check=False,
            )
            if proc.returncode != 0:
                err_txt = (proc.stderr or proc.stdout or f"setfacl exited {proc.returncode}").strip()
                raise PermissionError(err_txt)
            applied_acls.extend(specs)

    return new_imode, applied_acls


def apply_batch_attributes(
    paths: Sequence[str | Path],
    *,
    readonly: bool | None = None,
    hidden: bool | None = None,
    security_principals: Sequence[AclPrincipal] | None = None,
) -> tuple[list[str], list[tuple[str, str]]]:
    """
    Apply batch Read-only, Hidden (POSIX dot-prefix), and/or Security ACL updates
    across `paths`. Never crashes on permission failures; returns `(updated_paths, errors)`.
    """
    updated: list[str] = []
    errors: list[tuple[str, str]] = []

    for raw in paths:
        cur_path = Path(raw)
        cur_str = str(cur_path)
        item_changed = False

        try:
            if security_principals is not None:
                meta = read_posix_meta(cur_str)
                if meta is not None:
                    new_imode, applied_acls = apply_security_principals(
                        cur_str,
                        meta.imode,
                        security_principals,
                    )
                    if new_imode != meta.imode or applied_acls:
                        item_changed = True

            if readonly is not None:
                meta = read_posix_meta(cur_str)
                if meta is not None:
                    new_imode = apply_readonly_to_mode(meta.imode, readonly)
                    if new_imode != meta.imode:
                        os.chmod(cur_str, new_imode)
                        item_changed = True

            if hidden is not None:
                old_name = cur_path.name
                new_name = toggle_hidden_name(old_name, hidden)
                if new_name != old_name:
                    target = cur_path.parent / new_name
                    if target.exists() or target.is_symlink():
                        errors.append((cur_str, f"Target already exists: {new_name}"))
                    else:
                        os.rename(cur_path, target)
                        cur_path = target
                        cur_str = str(target)
                        item_changed = True
        except OSError as exc:
            errors.append((cur_str, str(exc)))
            continue

        if item_changed:
            updated.append(cur_str)

    return updated, errors


def _coerce_entry_item(item: Any) -> Any:
    """Normalize a raw `str`/`Path` into a duck-typed FileEntry-compatible object."""
    if not isinstance(item, (str, Path)):
        return item
    p = Path(item)
    try:
        st = p.lstat()
        is_dir = stat.S_ISDIR(st.st_mode)
        sz = 0 if is_dir else st.st_size
        mtime = float(st.st_mtime)
    except OSError:
        is_dir = p.is_dir()
        sz = 0
        mtime = 0.0
    name = p.name or str(p)
    try:
        uri = p.resolve().as_uri()
    except Exception:
        uri = f"file://{p}"
    return types.SimpleNamespace(
        name=name,
        display_name=name,
        path=str(p),
        uri=uri,
        is_dir=is_dir,
        is_hidden=is_hidden_name(name),
        size=sz,
        mtime=mtime,
        icon_name="folder" if is_dir else "text-x-generic",
        type_key="type.folder" if is_dir else "type.file",
        content_type="inode/directory" if is_dir else "",
    )


if _HAS_GTK:

    class Aero7PropertiesDialog(_BasePropertySheetDialog):
        """
        Classic Windows 7 Ultimate Multi-Tab ('General' / 'Security' / 'Permissions' / 'Details')
        File, Folder & Batch Properties Dialog.

        Inherits `Aero7PropertySheetDialog` when provided by Track E1 (`aero7_window.py`),
        and seamlessly falls back to `Aero7DialogWindow` with equivalent Win32 #F0F0F0
        Property Sheet chrome otherwise.
        """

        def __init__(
            self,
            parent: Gtk.Window | None,
            entry: Any = None,
            i18n: Any = None,
            on_changed: Callable[[], None] | None = None,
            *,
            path: str | Path | None = None,
            paths: Sequence[str | Path] | None = None,
        ) -> None:
            _ensure_props_css()
            self.i18n = i18n
            self._on_changed = on_changed

            # Accept `entry` (FileEntry, str/Path, or Sequence), `path=...`, or `paths=...`
            raw_source: Any = entry
            if raw_source is None:
                if paths is not None:
                    raw_source = list(paths)
                elif path is not None:
                    raw_source = path

            if isinstance(raw_source, (list, tuple)):
                entry_list = [_coerce_entry_item(it) for it in raw_source]
                if len(entry_list) == 1:
                    self._multi_entries: list[Any] = []
                    self.entry = entry_list[0]
                    self._is_multi = False
                else:
                    self._multi_entries = entry_list
                    self.entry = entry_list[0] if entry_list else None
                    self._is_multi = True
            else:
                self._multi_entries = []
                self.entry = _coerce_entry_item(raw_source) if raw_source is not None else None
                self._is_multi = False

            if self._is_multi:
                self._multi_summary: MultiItemSummary | None = aggregate_entries_summary(
                    self._multi_entries,
                    self.i18n,
                    recursive=False,
                )
                title_text = self._t("props.multi_title")
                icon_name = "folder" if self._multi_summary.folder_count else "text-x-generic"
            else:
                self._multi_summary = None
                entry_display = getattr(self.entry, "display_name", None) or getattr(self.entry, "name", "")
                title_text = self._t("dlg.props_title", name=entry_display)
                icon_name = getattr(self.entry, "icon_name", None) or "system-file-manager"

            init_kwargs: dict[str, Any] = {
                "title": title_text,
                "icon_name": icon_name,
                "width": 438,
                "height": -1,
                "modal": True,
                "resizable": False,
                "white_client": False,
                "close_on_escape": True,
            }
            if _HAS_PROPSHEET_BASE:
                sig_params = inspect.signature(_BasePropertySheetDialog.__init__).parameters
                optional_map = {
                    "ok_label": self._t("dlg.ok"),
                    "cancel_label": self._t("dlg.cancel"),
                    "apply_label": self._t("dlg.apply"),
                    "show_close_button": True,
                }
                for k, v in optional_map.items():
                    if k in sig_params:
                        init_kwargs[k] = v
                filtered = {k: v for k, v in init_kwargs.items() if k in sig_params}
                super().__init__(parent, **filtered)
            else:
                super().__init__(parent, **init_kwargs)

            self._cancel_event = threading.Event()
            self._alive = True
            self._syncing_state = False
            self._multi_ro_initial: bool | None = None
            self._multi_ro_dirty: bool = False
            self._multi_hidden_initial: bool | None = None
            self._multi_hidden_dirty: bool = False
            self._sec_principals: list[AclPrincipal] = []
            self._sec_initial_principals: list[AclPrincipal] = []
            self._sec_selected_idx: int = 0
            self._sec_unlocked: bool = False
            self._sec_dirty: bool = False
            self._sec_explicit_deny: dict[int, set[str]] = {}
            self._sec_checks: dict[str, tuple[Gtk.CheckButton, Gtk.CheckButton]] = {}
            self._sec_perms_hdr_lbl: Gtk.Label | None = None
            self._sec_status_lbl: Gtk.Label | None = None
            self._btn_sec_edit: Gtk.Button | None = None
            self._sec_listbox: Gtk.ListBox | None = None
            if self._is_multi:
                self._meta = None
                self._disk_imode = 0
                self._orig_name = ""
                self._can_rename = False
                first_p = (
                    self._multi_summary.paths[0]
                    if (self._multi_summary and self._multi_summary.paths)
                    else None
                )
                self._sec_principals = read_security_principals(first_p, i18n=self.i18n)
                self._sec_initial_principals = [replace(p) for p in self._sec_principals]
            else:
                entry_path = getattr(self.entry, "path", None) or getattr(self.entry, "mount_path", None)
                self._drive_info: dict[str, Any] | None = get_drive_usage_info(self.entry)
                self._meta = read_posix_meta(entry_path)
                self._disk_imode = self._meta.imode if self._meta else 0
                self._orig_name = (
                    getattr(self.entry, "name", "")
                    if self._drive_info is not None and hasattr(self.entry, "mount_path")
                    else (
                        Path(entry_path).name
                        if entry_path
                        else (getattr(self.entry, "name", "") or getattr(self.entry, "display_name", ""))
                    )
                )
                self._can_rename = False if self._drive_info is not None else self._check_can_rename(entry_path)
                self._sec_principals = read_security_principals(
                    entry_path,
                    self._meta,
                    i18n=self.i18n,
                )
                self._sec_initial_principals = [replace(p) for p in self._sec_principals]

            self._perm_checks: dict[str, tuple[Gtk.CheckButton, Gtk.CheckButton, Gtk.CheckButton]] = {}
            self._chk_exec_program: Gtk.CheckButton | None = None
            self._chk_readonly: Gtk.CheckButton | None = None
            self._chk_hidden: Gtk.CheckButton | None = None
            self._name_entry: Gtk.Entry | None = None
            self._details_rows_box: Gtk.Box | None = None
            self._btn_apply: Gtk.Button | None = None
            self.lbl_multi_summary_hdr: Gtk.Label | None = None

            self._setup_sheet_chrome()
            self._populate_tabs()
            self._sync_footer_labels()

            self.connect("close-request", self._on_close_request)
            self.connect("destroy", self._on_destroy)

            if self._is_multi and self._multi_summary and self._multi_summary.has_dirs:
                self._start_multi_stats_worker()
            elif (
                not self._is_multi
                and getattr(self, "_drive_info", None) is None
                and bool(getattr(self.entry, "is_dir", False))
                and getattr(self.entry, "path", None)
            ):
                self._start_dir_stats_worker(self.entry.path)

            self.present()

        def _t(self, key: str, **kwargs: Any) -> str:
            return _tr(self.i18n, key, **kwargs)

        @staticmethod
        def _check_can_rename(path_str: str | None) -> bool:
            if not path_str:
                return False
            p = Path(path_str)
            if str(p) == str(p.parent):
                return False
            return p.parent.is_dir() and os.access(str(p.parent), os.W_OK)

        def _setup_sheet_chrome(self) -> None:
            """Ensure Win32 Property Sheet notebook & OK/Cancel/Apply footer exist."""
            if _HAS_PROPSHEET_BASE and hasattr(self, "notebook") and hasattr(self, "add_tab"):
                self.notebook.add_css_class("aero7-props-notebook")
                self._btn_apply = getattr(self, "btn_apply", None)
                return

            self.client_box.add_css_class("aero7-win7-propsheet")
            wrap = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
            wrap.add_css_class("aero7-props-sheet-wrap")
            wrap.set_vexpand(True)

            self.notebook = Gtk.Notebook()
            self.notebook.add_css_class("aero7-tabs")
            self.notebook.add_css_class("aero7-propsheet-tabs")
            self.notebook.add_css_class("aero7-props-notebook")
            self.notebook.set_vexpand(True)
            wrap.append(self.notebook)
            self.client_box.append(wrap)

            btns = self.add_footer_buttons(
                [
                    (self._t("dlg.ok"), self._on_ok, True),
                    (self._t("dlg.cancel"), self.close, False),
                    (self._t("dlg.apply"), self._on_apply, False),
                ]
            )
            self.btn_ok, self.btn_cancel, self.btn_apply = btns[0], btns[1], btns[2]
            self._btn_apply = self.btn_apply
            self.btn_apply.set_sensitive(False)
            self.btn_ok.grab_focus()

        def _sync_footer_labels(self) -> None:
            for attr, key in (("btn_ok", "dlg.ok"), ("btn_cancel", "dlg.cancel"), ("btn_apply", "dlg.apply")):
                btn = getattr(self, attr, None)
                if isinstance(btn, Gtk.Button):
                    btn.set_label(self._t(key))
            if self._btn_apply is None:
                self._btn_apply = getattr(self, "btn_apply", None)
            self._set_sheet_dirty(False)

        def _add_sheet_tab(self, title: str, content: Gtk.Widget) -> int:
            if _HAS_PROPSHEET_BASE and hasattr(super(), "add_tab"):
                return int(super().add_tab(title, content))
            return int(self.notebook.append_page(content, Gtk.Label(label=title)))

        def _make_sheet_groupbox(self, title: str) -> tuple[Gtk.Widget, Gtk.Box]:
            if _HAS_PROPSHEET_BASE and hasattr(super(), "make_groupbox"):
                return super().make_groupbox(title)
            frame = Gtk.Frame()
            frame.add_css_class("cp-win7-groupbox")
            lbl = Gtk.Label(label=f" {title} ")
            lbl.add_css_class("cp-win7-group-title")
            frame.set_label_widget(lbl)
            inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            inner.add_css_class("aero7-props-group-inner")
            frame.set_child(inner)
            return frame, inner

        def _set_sheet_dirty(self, dirty: bool) -> None:
            if _HAS_PROPSHEET_BASE and hasattr(super(), "set_dirty"):
                super().set_dirty(dirty)
            if self._btn_apply is not None:
                self._btn_apply.set_sensitive(bool(dirty))

        def _populate_tabs(self) -> None:
            if self._is_multi:
                self._add_sheet_tab(self._t("props.tab_general"), self._build_multi_general_tab())
                self._add_sheet_tab(self._t("props.tab_security"), self._build_security_tab())
                return
            self._add_sheet_tab(self._t("props.tab_general"), self._build_general_tab())
            self._add_sheet_tab(self._t("props.tab_security"), self._build_security_tab())
            self._add_sheet_tab(self._t("props.tab_permissions"), self._build_permissions_tab())
            self._add_sheet_tab(self._t("props.tab_details"), self._build_details_tab())

        def _build_multi_general_tab(self) -> Gtk.Widget:
            t = self._t
            summary = self._multi_summary or aggregate_entries_summary(self._multi_entries, self.i18n)

            page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
            page.add_css_class("aero7-props-page")

            hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            ico_name = "folder" if summary.folder_count else "text-x-generic"
            ico = make_color_icon(ico_name, 32, "aero7-file-icon")
            ico.set_valign(Gtk.Align.CENTER)
            hdr.append(ico)

            hcol = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            hcol.set_hexpand(True)
            hcol.set_valign(Gtk.Align.CENTER)
            lbl_sum = Gtk.Label(
                label=t("props.multi_summary", files=summary.file_count, folders=summary.folder_count),
                xalign=0.0,
            )
            lbl_sum.add_css_class("aero7-details-primary")
            self.lbl_multi_summary_hdr = lbl_sum
            hcol.append(lbl_sum)

            lbl_cnt = Gtk.Label(
                label=t("props.multi_selected_items", count=summary.item_count),
                xalign=0.0,
            )
            lbl_cnt.add_css_class("aero7-details-sub")
            hcol.append(lbl_cnt)
            hdr.append(hcol)
            page.append(hdr)

            page.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))

            grid = Gtk.Grid(column_spacing=14, row_spacing=6)
            row_idx = 0

            def _add_row(key_text: str, val_text: str) -> Gtk.Label:
                nonlocal row_idx
                kl = Gtk.Label(label=key_text, xalign=0.0)
                kl.add_css_class("aero7-details-key")
                kl.set_valign(Gtk.Align.START)
                vl = Gtk.Label(label=val_text, xalign=0.0)
                vl.add_css_class("aero7-details-val")
                vl.set_selectable(True)
                vl.set_wrap(True)
                vl.set_max_width_chars(36)
                vl.set_hexpand(True)
                grid.attach(kl, 0, row_idx, 1, 1)
                grid.attach(vl, 1, row_idx, 1, 1)
                row_idx += 1
                return vl

            _add_row(t("details.type_lbl"), summary.type_summary)
            _add_row(t("details.loc_lbl"), summary.common_location)

            if summary.has_dirs:
                init_sz = t("props.calculating")
                self.lbl_size_val = _add_row(t("details.size_lbl"), init_sz)
                self.lbl_size_on_disk_val = _add_row(t("props.size_on_disk_lbl"), init_sz)
                self.lbl_contains_val = _add_row(t("props.contains_lbl"), init_sz)
            else:
                self.lbl_size_val = _add_row(
                    t("details.size_lbl"),
                    t("props.size_bytes", human=format_size(summary.total_bytes), exact=f"{summary.total_bytes:,}"),
                )
                self.lbl_size_on_disk_val = _add_row(
                    t("props.size_on_disk_lbl"),
                    t(
                        "props.size_bytes",
                        human=format_size(summary.total_size_on_disk),
                        exact=f"{summary.total_size_on_disk:,}",
                    ),
                )
                self.lbl_contains_val = _add_row(
                    t("props.contains_lbl"),
                    t("props.contains_val", files=summary.file_count, folders=summary.folder_count),
                )

            sep = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
            sep.set_margin_top(2)
            sep.set_margin_bottom(2)
            grid.attach(sep, 0, row_idx, 2, 1)
            row_idx += 1

            # Batch Read-only attribute across selected writable local items
            metas = [m for p in summary.paths if (m := read_posix_meta(p)) is not None and m.can_chmod]
            attr_kl = Gtk.Label(label=t("props.attributes_lbl"), xalign=0.0)
            attr_kl.add_css_class("aero7-details-key")
            attr_kl.set_valign(Gtk.Align.CENTER)

            attr_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
            attr_box.add_css_class("aero7-props-attr-row")

            chk_ro = Gtk.CheckButton(label=t("props.attr_readonly"))
            if metas:
                ro_states = {is_readonly_mode(m.imode) for m in metas}
                if len(ro_states) == 1:
                    val = next(iter(ro_states))
                    chk_ro.set_active(val)
                    self._multi_ro_initial = val
                else:
                    chk_ro.set_inconsistent(True)
                    self._multi_ro_initial = None
                chk_ro.set_sensitive(True)
            else:
                chk_ro.set_sensitive(False)
            chk_ro.connect("toggled", self._on_multi_readonly_toggled)
            self._chk_readonly = chk_ro
            attr_box.append(chk_ro)

            # Batch Hidden attribute (POSIX dotfile toggle) across selected local items
            renameable_paths = [p for p in summary.paths if self._check_can_rename(p)]
            chk_hid = Gtk.CheckButton(label=t("props.attr_hidden"))
            if renameable_paths:
                hid_states = {is_hidden_name(Path(p).name) for p in renameable_paths}
                if len(hid_states) == 1:
                    hval = next(iter(hid_states))
                    chk_hid.set_active(hval)
                    self._multi_hidden_initial = hval
                else:
                    chk_hid.set_inconsistent(True)
                    self._multi_hidden_initial = None
                chk_hid.set_sensitive(True)
            else:
                chk_hid.set_sensitive(False)
            chk_hid.connect("toggled", self._on_multi_hidden_toggled)
            self._chk_hidden = chk_hid
            attr_box.append(chk_hid)

            grid.attach(attr_kl, 0, row_idx, 1, 1)
            grid.attach(attr_box, 1, row_idx, 1, 1)

            page.append(grid)
            return page

        def _resolve_default_app_name(self, mime_type: str) -> str:
            try:
                if mime_type and hasattr(Gio, "AppInfo"):
                    app = Gio.AppInfo.get_default_for_type(mime_type, False)
                    if app is not None:
                        return str(app.get_display_name() or app.get_name() or self._t("props.unknown_app"))
            except Exception:
                pass
            return self._t("props.unknown_app")

        def _on_change_opens_with(self, mime_type: str) -> None:
            target = getattr(self.entry, "path", None) or getattr(self.entry, "uri", "")
            if not target:
                return
            try:
                ow_mod = importlib.import_module("open_with_dialog")
                show_fn = getattr(ow_mod, "show_open_with_dialog", None)
                if callable(show_fn):
                    show_fn(
                        self,
                        target,
                        mime_type=mime_type,
                        i18n=self.i18n,
                        default_always_use=True,
                        on_launched=lambda app, _def: (
                            self._opens_with_lbl.set_text(
                                str(app.get_display_name() or app.get_name() or self._t("props.unknown_app"))
                            )
                            if getattr(self, "_opens_with_lbl", None) is not None
                            else None
                        ),
                    )
            except Exception:
                pass

        def _on_multi_readonly_toggled(self, chk: Gtk.CheckButton) -> None:
            if self._syncing_state:
                return
            if chk.get_inconsistent():
                chk.set_inconsistent(False)
            self._multi_ro_dirty = (
                self._multi_ro_initial is None or chk.get_active() != self._multi_ro_initial
            )
            self._set_sheet_dirty(self._is_dirty())

        def _on_multi_hidden_toggled(self, chk: Gtk.CheckButton) -> None:
            if self._syncing_state:
                return
            if chk.get_inconsistent():
                chk.set_inconsistent(False)
            self._multi_hidden_dirty = (
                self._multi_hidden_initial is None or chk.get_active() != self._multi_hidden_initial
            )
            self._set_sheet_dirty(self._is_dirty())

        def _can_edit_security(self) -> bool:
            if self._is_multi:
                if not self._multi_summary or not self._multi_summary.paths:
                    return False
                return any(
                    (m := read_posix_meta(p)) is not None and m.can_chmod
                    for p in self._multi_summary.paths
                )
            return bool(self._meta and self._meta.can_chmod and getattr(self.entry, "path", None))

        def _build_security_tab(self) -> Gtk.Widget:
            """Authentic Windows 7 Properties 'Security' tab backed by POSIX mode bits + getfacl/setfacl."""
            t = self._t
            page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            page.add_css_class("aero7-props-page")
            page.add_css_class("aero7-sec-page")

            # Top Object Name row
            obj_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            obj_kl = Gtk.Label(label=t("props.sec_object_name"), xalign=0.0)
            obj_kl.add_css_class("aero7-details-key")
            obj_row.append(obj_kl)
            if self._is_multi and self._multi_summary is not None:
                obj_txt = t(
                    "props.multi_summary",
                    files=self._multi_summary.file_count,
                    folders=self._multi_summary.folder_count,
                )
            else:
                obj_txt = str(
                    getattr(self.entry, "path", None)
                    or getattr(self.entry, "mount_path", None)
                    or self._orig_name
                    or "—"
                )
            obj_vl = Gtk.Label(label=obj_txt, xalign=0.0)
            obj_vl.add_css_class("aero7-details-val")
            obj_vl.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
            obj_vl.set_selectable(True)
            obj_vl.set_hexpand(True)
            obj_row.append(obj_vl)
            page.append(obj_row)

            # Group or user names list
            princ_lbl = Gtk.Label(label=t("props.sec_principals_hdr"), xalign=0.0)
            princ_lbl.add_css_class("aero7-sec-section-lbl")
            page.append(princ_lbl)

            princ_frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
            princ_frame.add_css_class("cp-win7-sunken-list")
            princ_frame.add_css_class("aero7-sec-list-frame")

            princ_scroll = Gtk.ScrolledWindow()
            princ_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
            princ_scroll.set_min_content_height(96)
            princ_scroll.set_max_content_height(116)

            lb = Gtk.ListBox()
            lb.add_css_class("aero7-sec-principals-list")
            lb.set_selection_mode(Gtk.SelectionMode.SINGLE)
            self._sec_listbox = lb

            for idx, princ in enumerate(self._sec_principals):
                row_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
                row_box.add_css_class("aero7-sec-principal-row")
                ico_name = (
                    "system-users"
                    if princ.kind in ("group", "named_group", "other")
                    else "avatar-default"
                )
                ico = make_color_icon(ico_name, 16, "aero7-nav-icon")
                row_box.append(ico)
                lbl = Gtk.Label(label=princ.display_name, xalign=0.0)
                lbl.add_css_class("aero7-details-val")
                lbl.set_ellipsize(Pango.EllipsizeMode.END)
                lbl.set_hexpand(True)
                row_box.append(lbl)
                row = Gtk.ListBoxRow()
                row.set_child(row_box)
                lb.append(row)

            lb.connect("row-selected", self._on_sec_principal_selected)
            princ_scroll.set_child(lb)
            princ_frame.append(princ_scroll)
            page.append(princ_frame)

            # Edit... action bar
            edit_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            edit_hint = Gtk.Label(label=t("props.sec_edit_hint"), xalign=0.0)
            edit_hint.add_css_class("aero7-details-key")
            edit_hint.set_hexpand(True)
            edit_hint.set_wrap(True)
            self._sec_status_lbl = edit_hint
            edit_row.append(edit_hint)

            btn_edit = Gtk.Button(label=t("props.sec_edit_btn"))
            btn_edit.add_css_class("aero7-win7-btn")
            btn_edit.set_size_request(82, -1)
            btn_edit.set_sensitive(bool(self._sec_principals) and self._can_edit_security())
            btn_edit.connect("clicked", self._on_sec_edit_clicked)
            self._btn_sec_edit = btn_edit
            edit_row.append(btn_edit)
            page.append(edit_row)

            # Bottom permissions Allow / Deny matrix
            perms_frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
            perms_frame.add_css_class("cp-win7-sunken-list")
            perms_frame.add_css_class("aero7-sec-table")

            hdr_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            hdr_bar.add_css_class("aero7-props-details-header")
            first_name = self._sec_principals[0].display_name if self._sec_principals else "—"
            hdr_lbl = Gtk.Label(label=t("props.sec_perms_for", principal=first_name), xalign=0.0)
            hdr_lbl.add_css_class("aero7-props-details-col")
            hdr_lbl.set_hexpand(True)
            hdr_lbl.set_ellipsize(Pango.EllipsizeMode.END)
            self._sec_perms_hdr_lbl = hdr_lbl
            hdr_bar.append(hdr_lbl)

            for col_key in ("props.sec_allow", "props.sec_deny"):
                cl = Gtk.Label(label=t(col_key), xalign=0.5)
                cl.add_css_class("aero7-props-details-col")
                cl.set_size_request(54, -1)
                hdr_bar.append(cl)
            perms_frame.append(hdr_bar)

            self._sec_checks = {}
            for r_idx, (perm_key, perm_lbl_key) in enumerate(SECURITY_PERMS):
                row_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                row_box.add_css_class("aero7-sec-perm-row")
                if r_idx % 2 == 1:
                    row_box.add_css_class("alt")

                pl = Gtk.Label(label=t(perm_lbl_key), xalign=0.0)
                pl.add_css_class("aero7-details-val")
                pl.set_hexpand(True)
                row_box.append(pl)

                chk_allow = Gtk.CheckButton()
                chk_allow.set_halign(Gtk.Align.CENTER)
                chk_allow.set_size_request(54, -1)
                chk_allow.set_sensitive(False)
                chk_allow.connect("toggled", self._on_sec_perm_toggled, perm_key, True)
                row_box.append(chk_allow)

                chk_deny = Gtk.CheckButton()
                chk_deny.set_halign(Gtk.Align.CENTER)
                chk_deny.set_size_request(54, -1)
                chk_deny.set_sensitive(False)
                chk_deny.connect("toggled", self._on_sec_perm_toggled, perm_key, False)
                row_box.append(chk_deny)

                self._sec_checks[perm_key] = (chk_allow, chk_deny)
                perms_frame.append(row_box)

            page.append(perms_frame)

            if self._is_multi:
                note = Gtk.Label(label=t("props.sec_multi_note"), xalign=0.0)
                note.add_css_class("aero7-perm-note")
                note.set_wrap(True)
                note.set_max_width_chars(46)
                page.append(note)
            elif not self._can_edit_security():
                note = Gtk.Label(label=t("props.readonly_note"), xalign=0.0)
                note.add_css_class("aero7-perm-note")
                note.set_wrap(True)
                note.set_max_width_chars(46)
                page.append(note)

            if self._sec_principals:
                first_row = lb.get_row_at_index(0)
                if first_row is not None:
                    lb.select_row(first_row)
                self._refresh_security_table()

            return page

        def _on_sec_principal_selected(self, _lb: Gtk.ListBox, row: Gtk.ListBoxRow | None) -> None:
            if row is None:
                return
            idx = row.get_index()
            if 0 <= idx < len(self._sec_principals):
                self._sec_selected_idx = idx
                self._refresh_security_table()

        def _on_sec_edit_clicked(self, _btn: Gtk.Button) -> None:
            if not self._can_edit_security():
                show_aero7_info_dialog(
                    self,
                    title=self._t("props.chmod_error_title"),
                    message=self._t("props.readonly_note"),
                    icon_name="dialog-error",
                    ok_label=self._t("dlg.ok"),
                )
                return
            self._sec_unlocked = True
            if self._btn_sec_edit is not None:
                self._btn_sec_edit.set_sensitive(False)
            if self._sec_status_lbl is not None:
                self._sec_status_lbl.set_text(self._t("props.sec_editing_active"))
            self._refresh_security_table()

        def _refresh_security_table(self) -> None:
            if not self._sec_principals or not (0 <= self._sec_selected_idx < len(self._sec_principals)):
                return
            princ = self._sec_principals[self._sec_selected_idx]
            if self._sec_perms_hdr_lbl is not None:
                self._sec_perms_hdr_lbl.set_text(
                    self._t("props.sec_perms_for", principal=princ.display_name)
                )
            allow_map = rwx_to_security_allow_map(princ.read, princ.write, princ.execute)
            deny_set = self._sec_explicit_deny.get(self._sec_selected_idx, set())
            can_edit = self._sec_unlocked and self._can_edit_security()

            prev_sync = self._syncing_state
            self._syncing_state = True
            try:
                for perm_key, (chk_allow, chk_deny) in self._sec_checks.items():
                    is_allowed = allow_map.get(perm_key, False)
                    chk_allow.set_active(is_allowed)
                    chk_deny.set_active((perm_key in deny_set) and not is_allowed)
                    chk_allow.set_sensitive(can_edit)
                    chk_deny.set_sensitive(can_edit)
            finally:
                self._syncing_state = prev_sync

        def _on_sec_perm_toggled(
            self,
            chk: Gtk.CheckButton,
            perm_key: str,
            is_allow: bool,
        ) -> None:
            if self._syncing_state or not self._sec_unlocked:
                return
            if not (0 <= self._sec_selected_idx < len(self._sec_principals)):
                return
            princ = self._sec_principals[self._sec_selected_idx]
            active = chk.get_active()
            deny_set = self._sec_explicit_deny.setdefault(self._sec_selected_idx, set())

            new_r, new_w, new_x = apply_security_perm_toggle(
                (princ.read, princ.write, princ.execute),
                perm_key,
                allow=is_allow,
                active=active,
            )
            princ.read, princ.write, princ.execute = new_r, new_w, new_x

            if is_allow and active:
                if perm_key == "full_control":
                    deny_set.clear()
                else:
                    deny_set.discard(perm_key)
                    deny_set.discard("full_control")
            elif not is_allow:
                if active:
                    deny_set.add(perm_key)
                else:
                    deny_set.discard(perm_key)

            self._sec_dirty = self._has_security_diff()
            self._refresh_security_table()

            # Keep single-file Permissions matrix & Read-only checkbox synchronized
            if not self._is_multi and princ.kind in ("owner", "group", "other"):
                role_key = "others" if princ.kind == "other" else princ.kind
                if role_key in self._perm_checks:
                    self._syncing_state = True
                    try:
                        cr, cw, cx = self._perm_checks[role_key]
                        cr.set_active(princ.read)
                        cw.set_active(princ.write)
                        cx.set_active(princ.execute)
                        if self._chk_exec_program is not None and role_key == "owner":
                            self._chk_exec_program.set_active(princ.execute)
                        self._refresh_dirty_and_preview()
                    finally:
                        self._syncing_state = False
                    return

            self._set_sheet_dirty(self._is_dirty())

        def _has_security_diff(self) -> bool:
            if len(self._sec_principals) != len(self._sec_initial_principals):
                return True
            for cur, orig in zip(self._sec_principals, self._sec_initial_principals):
                if (cur.read, cur.write, cur.execute) != (orig.read, orig.write, orig.execute):
                    return True
            return False

        def _sync_security_from_imode(self, imode: int) -> None:
            bit_map = {
                "owner": (stat.S_IRUSR, stat.S_IWUSR, stat.S_IXUSR),
                "group": (stat.S_IRGRP, stat.S_IWGRP, stat.S_IXGRP),
                "other": (stat.S_IROTH, stat.S_IWOTH, stat.S_IXOTH),
            }
            for princ in self._sec_principals:
                bits = bit_map.get(princ.kind)
                if bits is not None:
                    princ.read = bool(imode & bits[0])
                    princ.write = bool(imode & bits[1])
                    princ.execute = bool(imode & bits[2])
            self._sec_dirty = self._has_security_diff()
            self._refresh_security_table()

        def _build_general_tab(self) -> Gtk.Widget:
            t = self._t
            entry = self.entry
            meta = self._meta

            page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
            page.add_css_class("aero7-props-page")

            # Classic Win7 top row: 32px icon + editable filename entry
            hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            ico = make_color_icon(entry.icon_name or "text-x-generic", 32, "aero7-file-icon")
            ico.set_valign(Gtk.Align.CENTER)
            hdr.append(ico)

            name_entry = Gtk.Entry()
            name_entry.add_css_class("aero7-dialog-entry")
            name_entry.set_text(self._orig_name)
            name_entry.set_hexpand(True)
            name_entry.set_valign(Gtk.Align.CENTER)
            name_entry.set_editable(self._can_rename)
            name_entry.set_sensitive(True)
            name_entry.connect("changed", self._on_name_changed)
            name_entry.connect("activate", lambda _e: self._on_ok())
            self._name_entry = name_entry
            hdr.append(name_entry)
            page.append(hdr)

            page.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))

            grid = Gtk.Grid(column_spacing=14, row_spacing=6)
            row_idx = 0

            def _add_row(key_text: str, val_text: str) -> Gtk.Label:
                nonlocal row_idx
                kl = Gtk.Label(label=key_text, xalign=0.0)
                kl.add_css_class("aero7-details-key")
                kl.set_valign(Gtk.Align.START)
                vl = Gtk.Label(label=val_text, xalign=0.0)
                vl.add_css_class("aero7-details-val")
                vl.set_selectable(True)
                vl.set_wrap(True)
                vl.set_max_width_chars(36)
                vl.set_hexpand(True)
                grid.attach(kl, 0, row_idx, 1, 1)
                grid.attach(vl, 1, row_idx, 1, 1)
                row_idx += 1
                return vl

            def _add_sep() -> None:
                nonlocal row_idx
                sep = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
                sep.set_margin_top(2)
                sep.set_margin_bottom(2)
                grid.attach(sep, 0, row_idx, 2, 1)
                row_idx += 1

            # Type + Opens with (single file) / Drive Used+Free 3D Pie Chart (drive/mount)
            is_dir_entry = bool(getattr(entry, "is_dir", False)) or hasattr(entry, "mount_path")
            drive_info = getattr(self, "_drive_info", None)
            type_key = getattr(entry, "type_key", "type.folder" if is_dir_entry else "type.file")
            type_label = t(type_key)
            if not is_dir_entry and getattr(entry, "name", ""):
                ext = Path(entry.name).suffix
                if ext:
                    type_label = f"{type_label} ({ext})"
            _add_row(t("details.type_lbl"), type_label)

            if not is_dir_entry and getattr(entry, "path", None):
                mime_t = guess_file_mime = guess_mime_type(entry.path, getattr(entry, "content_type", None))
                ow_kl = Gtk.Label(label=t("props.opens_with_lbl"), xalign=0.0)
                ow_kl.add_css_class("aero7-details-key")
                ow_kl.set_valign(Gtk.Align.CENTER)

                ow_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                ow_row.set_hexpand(True)
                self._opens_with_lbl = Gtk.Label(label=self._resolve_default_app_name(mime_t), xalign=0.0)
                self._opens_with_lbl.add_css_class("aero7-details-val")
                self._opens_with_lbl.set_hexpand(True)
                self._opens_with_lbl.set_ellipsize(Pango.EllipsizeMode.END)
                ow_row.append(self._opens_with_lbl)

                btn_chg = Gtk.Button(label=t("props.change_btn"))
                btn_chg.add_css_class("aero7-win7-btn")
                btn_chg.connect("clicked", lambda _b, mt=mime_t: self._on_change_opens_with(mt))
                ow_row.append(btn_chg)

                grid.attach(ow_kl, 0, row_idx, 1, 1)
                grid.attach(ow_row, 1, row_idx, 1, 1)
                row_idx += 1

            if drive_info is not None:
                _add_row(t("props.filesystem_lbl"), drive_info["fs_type"])
                _add_sep()
                used_b = int(drive_info["used_bytes"])
                free_b = int(drive_info["free_bytes"])
                tot_b = int(drive_info["total_bytes"])
                _add_row(
                    t("props.used_space_lbl"),
                    t("props.size_bytes", human=format_size(used_b), exact=f"{used_b:,}"),
                )
                _add_row(
                    t("props.free_space_lbl"),
                    t("props.size_bytes", human=format_size(free_b), exact=f"{free_b:,}"),
                )
                _add_sep()
                _add_row(
                    t("props.capacity_lbl"),
                    t("props.size_bytes", human=format_size(tot_b), exact=f"{tot_b:,}"),
                )
                self.lbl_size_val = None
                self.lbl_size_on_disk_val = None
                self.lbl_contains_val = None

                pie = Gtk.DrawingArea()
                pie.add_css_class("aero7-props-drive-pie")
                pie.set_content_width(240)
                pie.set_content_height(112)
                pie.set_hexpand(True)
                pie.set_draw_func(
                    lambda _a, cr, w, h, f=drive_info["used_fraction"]: draw_win7_drive_pie_chart(cr, w, h, f)
                )
                page.append(grid)
                page.append(pie)
                return page

            entry_path = getattr(entry, "path", None)
            loc_val = str(Path(entry_path).parent) if entry_path else getattr(entry, "uri", "")
            _add_row(t("details.loc_lbl"), loc_val)

            # Size + Size on disk + Contains (folders)
            if is_dir_entry:
                init_size = t("props.calculating") if entry_path else "—"
                self.lbl_size_val = _add_row(t("details.size_lbl"), init_size)
                self.lbl_size_on_disk_val = _add_row(t("props.size_on_disk_lbl"), init_size)
                self.lbl_contains_val: Gtk.Label | None = _add_row(t("props.contains_lbl"), init_size)
            else:
                sz = meta.size if meta else max(0, int(getattr(entry, "size", 0) or 0))
                disk_sz = meta.size_on_disk if meta else compute_size_on_disk(sz)
                self.lbl_size_val = _add_row(
                    t("details.size_lbl"),
                    t("props.size_bytes", human=format_size(sz), exact=f"{sz:,}"),
                )
                self.lbl_size_on_disk_val = _add_row(
                    t("props.size_on_disk_lbl"),
                    t("props.size_bytes", human=format_size(disk_sz), exact=f"{disk_sz:,}"),
                )
                self.lbl_contains_val = None

            _add_sep()

            # Timestamps (Created / Modified / Accessed)
            if meta is not None and meta.ctime > 0:
                _add_row(t("props.created_lbl"), format_mtime(meta.ctime))
            mtime = meta.mtime if meta else entry.mtime
            _add_row(t("details.mod_lbl"), format_mtime(mtime))
            if meta is not None:
                _add_row(t("props.accessed_lbl"), format_mtime(meta.atime))

            _add_sep()

            # Classic Win7 Attributes row: Read-only(R) & Hidden(H)
            attr_kl = Gtk.Label(label=t("props.attributes_lbl"), xalign=0.0)
            attr_kl.add_css_class("aero7-details-key")
            attr_kl.set_valign(Gtk.Align.CENTER)

            attr_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
            attr_box.add_css_class("aero7-props-attr-row")

            can_chmod = bool(meta and meta.can_chmod and entry.path)
            chk_ro = Gtk.CheckButton(label=t("props.attr_readonly"))
            chk_ro.set_active(bool(meta and is_readonly_mode(meta.imode)))
            chk_ro.set_sensitive(can_chmod)
            chk_ro.connect("toggled", self._on_readonly_toggled)
            self._chk_readonly = chk_ro
            attr_box.append(chk_ro)

            chk_hid = Gtk.CheckButton(label=t("props.attr_hidden"))
            chk_hid.set_active(is_hidden_name(self._orig_name))
            chk_hid.set_sensitive(self._can_rename)
            chk_hid.connect("toggled", self._on_hidden_toggled)
            self._chk_hidden = chk_hid
            attr_box.append(chk_hid)

            grid.attach(attr_kl, 0, row_idx, 1, 1)
            grid.attach(attr_box, 1, row_idx, 1, 1)
            row_idx += 1

            page.append(grid)
            return page

        def _resolve_default_app_name(self, mime_type: str) -> str:
            try:
                if mime_type and hasattr(Gio, "AppInfo"):
                    app = Gio.AppInfo.get_default_for_type(mime_type, False)
                    if app is not None:
                        return str(app.get_display_name() or app.get_name() or self._t("props.unknown_app"))
            except Exception:
                pass
            return self._t("props.unknown_app")

        def _on_change_opens_with(self, mime_type: str) -> None:
            target = getattr(self.entry, "path", None) or getattr(self.entry, "uri", "")
            if not target:
                return
            try:
                ow_mod = importlib.import_module("open_with_dialog")
                show_fn = getattr(ow_mod, "show_open_with_dialog", None)
                if callable(show_fn):
                    show_fn(
                        self,
                        target,
                        mime_type=mime_type,
                        i18n=self.i18n,
                        default_always_use=True,
                        on_launched=lambda app, _def: (
                            self._opens_with_lbl.set_text(
                                str(app.get_display_name() or app.get_name() or self._t("props.unknown_app"))
                            )
                            if getattr(self, "_opens_with_lbl", None) is not None
                            else None
                        ),
                    )
            except Exception:
                pass

        def _build_permissions_tab(self) -> Gtk.Widget:
            t = self._t
            entry = self.entry
            meta = self._meta

            page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
            page.add_css_class("aero7-props-page")

            # Compact header with 32px icon + name + live octal/symbolic badge
            hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            ico = make_color_icon(entry.icon_name or "text-x-generic", 32, "aero7-file-icon")
            ico.set_valign(Gtk.Align.CENTER)
            hdr.append(ico)

            hcol = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            hcol.set_hexpand(True)
            self.lbl_perm_name = Gtk.Label(label=self._orig_name, xalign=0.0)
            self.lbl_perm_name.add_css_class("aero7-details-primary")
            self.lbl_perm_name.set_ellipsize(Pango.EllipsizeMode.END)
            hcol.append(self.lbl_perm_name)

            mode_str = f"{meta.symbolic}  ({meta.octal})" if meta else "—"
            self.lbl_perm_badge = Gtk.Label(label=mode_str, xalign=0.0)
            self.lbl_perm_badge.add_css_class("aero7-perm-badge")
            self.lbl_perm_badge.set_selectable(True)
            hcol.append(self.lbl_perm_badge)
            hdr.append(hcol)
            page.append(hdr)

            # Owner / Group Win32 GroupBox
            og_frame, og_inner = self._make_sheet_groupbox(t("props.owner_group_hdr"))
            og_grid = Gtk.Grid(column_spacing=14, row_spacing=4)
            for idx, (k_key, val_txt) in enumerate(
                (
                    ("props.owner_lbl", meta.owner if meta else "—"),
                    ("props.group_lbl", meta.group if meta else "—"),
                )
            ):
                kl = Gtk.Label(label=t(k_key), xalign=0.0)
                kl.add_css_class("aero7-details-key")
                vl = Gtk.Label(label=val_txt, xalign=0.0)
                vl.add_css_class("aero7-details-val")
                vl.set_selectable(True)
                og_grid.attach(kl, 0, idx, 1, 1)
                og_grid.attach(vl, 1, idx, 1, 1)
            og_inner.append(og_grid)
            page.append(og_frame)

            # Access permissions 3x3 matrix inside Win32 GroupBox
            perm_frame, perm_inner = self._make_sheet_groupbox(t("props.perm_matrix_hdr"))
            matrix_frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
            matrix_frame.add_css_class("aero7-perm-matrix")

            mgrid = Gtk.Grid(column_spacing=10, row_spacing=6)
            mgrid.set_column_homogeneous(False)

            col_headers = (
                (t("props.col_role"), 0.0),
                (t("props.col_read"), 0.5),
                (t("props.col_write"), 0.5),
                (t("props.col_exec"), 0.5),
            )
            for c_idx, (h_txt, xal) in enumerate(col_headers):
                hl = Gtk.Label(label=h_txt, xalign=xal)
                hl.add_css_class("aero7-perm-col-hdr")
                if c_idx == 0:
                    hl.set_hexpand(True)
                else:
                    hl.set_size_request(56, -1)
                mgrid.attach(hl, c_idx, 0, 1, 1)

            editable = bool(meta and meta.can_chmod and entry.path)
            cur_imode = meta.imode if meta else 0

            role_keys = {
                "owner": "props.role_owner",
                "group": "props.role_group",
                "others": "props.role_others",
            }
            for r_idx, (role, (r_bit, w_bit, x_bit)) in enumerate(ROLE_BITS, start=1):
                rl = Gtk.Label(label=t(role_keys[role]), xalign=0.0)
                rl.add_css_class("aero7-details-val")
                rl.set_hexpand(True)
                mgrid.attach(rl, 0, r_idx, 1, 1)

                row_chks: list[Gtk.CheckButton] = []
                for c_idx, bit in enumerate((r_bit, w_bit, x_bit), start=1):
                    chk = Gtk.CheckButton()
                    chk.set_halign(Gtk.Align.CENTER)
                    chk.set_valign(Gtk.Align.CENTER)
                    chk.set_active(bool(cur_imode & bit))
                    chk.set_sensitive(editable)
                    chk.connect("toggled", self._on_matrix_toggled)
                    mgrid.attach(chk, c_idx, r_idx, 1, 1)
                    row_chks.append(chk)

                self._perm_checks[role] = (row_chks[0], row_chks[1], row_chks[2])

            matrix_frame.append(mgrid)
            perm_inner.append(matrix_frame)

            # Classic Linux/Win7 quick executable toggle for regular files
            if not entry.is_dir:
                chk_exec = Gtk.CheckButton(label=t("props.allow_exec"))
                chk_exec.set_active(bool(cur_imode & stat.S_IXUSR))
                chk_exec.set_sensitive(editable)
                chk_exec.connect("toggled", self._on_exec_quick_toggled)
                self._chk_exec_program = chk_exec
                perm_inner.append(chk_exec)

            page.append(perm_frame)

            if not editable:
                note = Gtk.Label(label=t("props.readonly_note"), xalign=0.0)
                note.add_css_class("aero7-perm-note")
                note.set_wrap(True)
                note.set_max_width_chars(46)
                page.append(note)

            return page

        def _build_details_tab(self) -> Gtk.Widget:
            """Build classic Windows 7 'Details' tab two-column scrollable property table."""
            t = self._t
            page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            page.add_css_class("aero7-props-page")

            table_frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
            table_frame.add_css_class("cp-win7-sunken-list")
            table_frame.set_vexpand(True)

            # Column header strip: Property | Value
            hdr_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            hdr_bar.add_css_class("aero7-props-details-header")

            lbl_prop = Gtk.Label(label=t("props.col_property"), xalign=0.0)
            lbl_prop.add_css_class("aero7-props-details-col")
            lbl_prop.set_size_request(132, -1)
            hdr_bar.append(lbl_prop)

            lbl_val = Gtk.Label(label=t("props.col_value"), xalign=0.0)
            lbl_val.add_css_class("aero7-props-details-col")
            lbl_val.set_hexpand(True)
            hdr_bar.append(lbl_val)
            table_frame.append(hdr_bar)

            scroll = Gtk.ScrolledWindow()
            scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
            scroll.set_min_content_height(265)
            scroll.set_vexpand(True)

            rows_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
            self._details_rows_box = rows_box
            scroll.set_child(rows_box)
            table_frame.append(scroll)

            self._populate_details_rows()
            page.append(table_frame)
            return page

        def _populate_details_rows(self) -> None:
            if self._details_rows_box is None:
                return
            child = self._details_rows_box.get_first_child()
            while child is not None:
                nxt = child.get_next_sibling()
                self._details_rows_box.remove(child)
                child = nxt

            rows = read_detail_rows(self.entry.path, self._meta, self.i18n)
            if not rows:
                empty_lbl = Gtk.Label(label=self._t("props.details_empty"), xalign=0.0)
                empty_lbl.add_css_class("aero7-props-details-key")
                empty_lbl.set_margin_start(10)
                empty_lbl.set_margin_top(10)
                self._details_rows_box.append(empty_lbl)
                return

            for idx, (prop_key, prop_val) in enumerate(rows):
                row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                row.add_css_class("aero7-props-details-row")
                if idx % 2 == 1:
                    row.add_css_class("alt")

                kl = Gtk.Label(label=prop_key, xalign=0.0)
                kl.add_css_class("aero7-props-details-key")
                kl.set_size_request(132, -1)
                kl.set_valign(Gtk.Align.START)
                kl.set_ellipsize(Pango.EllipsizeMode.END)
                row.append(kl)

                vl = Gtk.Label(label=prop_val, xalign=0.0)
                vl.add_css_class("aero7-props-details-val")
                vl.set_hexpand(True)
                vl.set_selectable(True)
                vl.set_wrap(True)
                vl.set_max_width_chars(32)
                row.append(vl)

                self._details_rows_box.append(row)

        def _collect_pending_imode(self) -> int:
            if not self._meta:
                return 0
            matrix: dict[str, tuple[bool, bool, bool]] = {}
            for role, (cr, cw, cx) in self._perm_checks.items():
                matrix[role] = (cr.get_active(), cw.get_active(), cx.get_active())
            return build_mode_from_matrix(self._disk_imode, matrix)

        def _pending_name(self) -> str:
            if self._name_entry is None:
                return self._orig_name
            return self._name_entry.get_text().strip()

        def _is_dirty(self) -> bool:
            if self._is_multi:
                return bool(
                    self._multi_ro_dirty
                    or self._multi_hidden_dirty
                    or self._sec_dirty
                )
            name_dirty = self._can_rename and (self._pending_name() != self._orig_name)
            perm_dirty = bool(
                self._meta
                and self._meta.can_chmod
                and self.entry.path
                and self._collect_pending_imode() != self._disk_imode
            )
            return name_dirty or perm_dirty or self._sec_dirty

        def _refresh_dirty_and_preview(self) -> None:
            if self._meta is not None:
                pending = self._collect_pending_imode()
                sym, oct_str = format_mode_preview(self._meta.raw_mode, pending)
                if hasattr(self, "lbl_perm_badge"):
                    self.lbl_perm_badge.set_text(f"{sym}  ({oct_str})")
                if self._chk_readonly is not None:
                    self._chk_readonly.set_active(is_readonly_mode(pending))
                self._sync_security_from_imode(pending)
            self._set_sheet_dirty(self._is_dirty())

        def _on_name_changed(self, _entry: Gtk.Entry) -> None:
            if self._syncing_state:
                return
            self._syncing_state = True
            try:
                if self._chk_hidden is not None:
                    self._chk_hidden.set_active(is_hidden_name(self._pending_name()))
                self._set_sheet_dirty(self._is_dirty())
            finally:
                self._syncing_state = False

        def _on_hidden_toggled(self, chk: Gtk.CheckButton) -> None:
            if self._syncing_state or self._name_entry is None or not self._can_rename:
                return
            self._syncing_state = True
            try:
                cur = self._pending_name() or self._orig_name
                updated = toggle_hidden_name(cur, chk.get_active())
                self._name_entry.set_text(updated)
                self._set_sheet_dirty(self._is_dirty())
            finally:
                self._syncing_state = False

        def _on_readonly_toggled(self, chk: Gtk.CheckButton) -> None:
            if self._syncing_state or not self._meta:
                return
            self._syncing_state = True
            try:
                pending = self._collect_pending_imode()
                updated = apply_readonly_to_mode(pending, chk.get_active())
                for role, (_r_bit, w_bit, _x_bit) in ROLE_BITS:
                    if role in self._perm_checks:
                        self._perm_checks[role][1].set_active(bool(updated & w_bit))
                self._refresh_dirty_and_preview()
            finally:
                self._syncing_state = False

        def _on_matrix_toggled(self, _chk: Gtk.CheckButton) -> None:
            if self._syncing_state:
                return
            self._syncing_state = True
            try:
                if self._chk_exec_program is not None and "owner" in self._perm_checks:
                    owner_exec = self._perm_checks["owner"][2].get_active()
                    self._chk_exec_program.set_active(owner_exec)
                self._refresh_dirty_and_preview()
            finally:
                self._syncing_state = False

        def _on_exec_quick_toggled(self, chk: Gtk.CheckButton) -> None:
            if self._syncing_state:
                return
            self._syncing_state = True
            try:
                want_exec = chk.get_active()
                if want_exec:
                    if "owner" in self._perm_checks:
                        self._perm_checks["owner"][2].set_active(True)
                else:
                    for role in ("owner", "group", "others"):
                        if role in self._perm_checks:
                            self._perm_checks[role][2].set_active(False)
                self._refresh_dirty_and_preview()
            finally:
                self._syncing_state = False

        def on_apply_changes(self) -> bool:
            """
            Apply pending rename and/or permission changes.
            Invoked both by `Aero7PropertySheetDialog` (Track E1) and fallback footer.
            """
            if self._is_multi:
                if self._multi_summary and (
                    self._multi_ro_dirty or self._multi_hidden_dirty or self._sec_dirty
                ):
                    want_ro = (
                        self._chk_readonly.get_active()
                        if (self._multi_ro_dirty and self._chk_readonly is not None)
                        else None
                    )
                    want_hidden = (
                        self._chk_hidden.get_active()
                        if (self._multi_hidden_dirty and self._chk_hidden is not None)
                        else None
                    )
                    sec_payload = self._sec_principals if self._sec_dirty else None
                    updated_paths, errors = apply_batch_attributes(
                        self._multi_summary.paths,
                        readonly=want_ro,
                        hidden=want_hidden,
                        security_principals=sec_payload,
                    )
                    if errors:
                        err_summary = "\n".join(f"{p}: {msg}" for p, msg in errors[:5])
                        show_aero7_info_dialog(
                            self,
                            title=self._t("props.chmod_error_title"),
                            message=self._t("props.sec_perm_denied_msg", error=err_summary),
                            icon_name="dialog-error",
                            ok_label=self._t("dlg.ok"),
                        )
                        if not updated_paths:
                            return False
                    if want_ro is not None:
                        self._multi_ro_initial = want_ro
                        self._multi_ro_dirty = False
                    if want_hidden is not None:
                        self._multi_hidden_initial = want_hidden
                        self._multi_hidden_dirty = False
                    if sec_payload is not None:
                        self._sec_initial_principals = [replace(p) for p in self._sec_principals]
                        self._sec_dirty = False
                    self._set_sheet_dirty(False)
                    if updated_paths and self._on_changed is not None:
                        try:
                            self._on_changed()
                        except Exception:
                            pass
                else:
                    self._set_sheet_dirty(False)
                return True

            changed_any = False

            # 1. Apply filename rename (including Hidden dot toggle)
            if self._can_rename and self.entry.path:
                new_name = self._pending_name()
                if new_name != self._orig_name:
                    if not new_name or "/" in new_name or "\\" in new_name or "\x00" in new_name or new_name in (".", ".."):
                        show_aero7_info_dialog(
                            self,
                            title=self._t("dlg.rename_error_title"),
                            message=self._t("props.invalid_name"),
                            icon_name="dialog-error",
                            ok_label=self._t("dlg.ok"),
                        )
                        return False
                    old_path = Path(self.entry.path)
                    new_path = old_path.parent / new_name
                    if new_path.exists() or new_path.is_symlink():
                        show_aero7_info_dialog(
                            self,
                            title=self._t("dlg.rename_error_title"),
                            message=self._t("props.name_exists", name=new_name),
                            icon_name="dialog-error",
                            ok_label=self._t("dlg.ok"),
                        )
                        return False
                    try:
                        os.rename(old_path, new_path)
                    except OSError as exc:
                        show_aero7_info_dialog(
                            self,
                            title=self._t("dlg.rename_error_title"),
                            message=self._t("dlg.rename_error_msg", name=self._orig_name, error=str(exc)),
                            icon_name="dialog-error",
                            ok_label=self._t("dlg.ok"),
                        )
                        return False

                    self._orig_name = new_name
                    self.entry.path = str(new_path)
                    self.entry.name = new_name
                    self.entry.display_name = new_name
                    self.entry.is_hidden = is_hidden_name(new_name)
                    try:
                        self.entry.uri = new_path.as_uri()
                    except Exception:
                        pass
                    self.set_dialog_title(self._t("dlg.props_title", name=new_name))
                    if hasattr(self, "lbl_perm_name"):
                        self.lbl_perm_name.set_text(new_name)
                    changed_any = True

            # 2. Apply POSIX permission & Security ACL updates
            if self._meta and self._meta.can_chmod and self.entry.path:
                pending = self._collect_pending_imode()
                has_mode_change = pending != self._disk_imode
                has_sec_change = self._sec_dirty
                if has_mode_change or has_sec_change:
                    try:
                        if has_sec_change and self._sec_principals:
                            new_imode, applied_acls = apply_security_principals(
                                self.entry.path,
                                self._disk_imode,
                                self._sec_principals,
                            )
                            self._disk_imode = new_imode
                            if applied_acls or new_imode != pending:
                                changed_any = True
                        if pending != self._disk_imode:
                            os.chmod(self.entry.path, pending)
                            self._disk_imode = pending
                            changed_any = True
                        elif has_mode_change:
                            changed_any = True
                    except PermissionError as exc:
                        show_aero7_info_dialog(
                            self,
                            title=self._t("props.chmod_error_title"),
                            message=self._t("props.sec_perm_denied_msg", error=str(exc)),
                            icon_name="dialog-error",
                            ok_label=self._t("dlg.ok"),
                        )
                        return False
                    except OSError as exc:
                        show_aero7_info_dialog(
                            self,
                            title=self._t("props.chmod_error_title"),
                            message=self._t("props.chmod_error_msg", error=str(exc)),
                            icon_name="dialog-error",
                            ok_label=self._t("dlg.ok"),
                        )
                        return False

            if changed_any:
                self._meta = read_posix_meta(self.entry.path)
                if self._meta is not None:
                    self._disk_imode = self._meta.imode
                    if hasattr(self, "lbl_perm_badge"):
                        self.lbl_perm_badge.set_text(f"{self._meta.symbolic}  ({self._meta.octal})")
                self._sec_principals = read_security_principals(
                    self.entry.path,
                    self._meta,
                    i18n=self.i18n,
                )
                self._sec_initial_principals = [replace(p) for p in self._sec_principals]
                self._sec_dirty = False
                self._refresh_security_table()
                self._populate_details_rows()
                self._set_sheet_dirty(False)
                if self._on_changed is not None:
                    try:
                        self._on_changed()
                    except Exception:
                        pass
            else:
                self._set_sheet_dirty(False)

            return True

        def _on_apply(self) -> None:
            self.on_apply_changes()

        def _on_ok(self) -> None:
            if self.on_apply_changes():
                self.close()

        def _start_multi_stats_worker(self) -> None:
            entries_snap = list(self._multi_entries)

            def _push_ui(total_bytes: int, disk_bytes: int, files: int, folders: int) -> None:
                if self._cancel_event.is_set():
                    return

                def _apply_labels() -> bool:
                    if not self._alive or self._cancel_event.is_set():
                        return False
                    self.lbl_size_val.set_text(
                        self._t("props.size_bytes", human=format_size(total_bytes), exact=f"{total_bytes:,}")
                    )
                    self.lbl_size_on_disk_val.set_text(
                        self._t("props.size_bytes", human=format_size(disk_bytes), exact=f"{disk_bytes:,}")
                    )
                    if self.lbl_contains_val is not None:
                        self.lbl_contains_val.set_text(
                            self._t("props.contains_val", files=files, folders=folders)
                        )
                    if self.lbl_multi_summary_hdr is not None:
                        self.lbl_multi_summary_hdr.set_text(
                            self._t("props.multi_summary", files=files, folders=folders)
                        )
                    return False

                GLib.idle_add(_apply_labels)

            def _run() -> None:
                aggregate_entries_summary(
                    entries_snap,
                    self.i18n,
                    recursive=True,
                    cancel_event=self._cancel_event,
                    on_progress=_push_ui,
                )

            threading.Thread(target=_run, name="aero7-multi-stats", daemon=True).start()

        def _start_dir_stats_worker(self, dir_path: str) -> None:
            def _push_ui(total_bytes: int, disk_bytes: int, files: int, folders: int) -> None:
                if self._cancel_event.is_set():
                    return

                def _apply_labels() -> bool:
                    if not self._alive or self._cancel_event.is_set():
                        return False
                    self.lbl_size_val.set_text(
                        self._t("props.size_bytes", human=format_size(total_bytes), exact=f"{total_bytes:,}")
                    )
                    self.lbl_size_on_disk_val.set_text(
                        self._t("props.size_bytes", human=format_size(disk_bytes), exact=f"{disk_bytes:,}")
                    )
                    if self.lbl_contains_val is not None:
                        self.lbl_contains_val.set_text(
                            self._t("props.contains_val", files=files, folders=folders)
                        )
                    return False

                GLib.idle_add(_apply_labels)

            def _run() -> None:
                compute_dir_stats_with_disk(
                    dir_path,
                    cancel_event=self._cancel_event,
                    on_progress=_push_ui,
                    progress_interval=0.09,
                )

            threading.Thread(target=_run, name="aero7-dir-stats", daemon=True).start()

        def _on_close_request(self, *_args: Any) -> bool:
            self._alive = False
            self._cancel_event.set()
            return False

        def _on_destroy(self, *_args: Any) -> None:
            self._alive = False
            self._cancel_event.set()
