#!/usr/bin/env python3
"""
Aero7 Explorer - Win32 Menus, Context Menus, Breadcrumb Dropdowns & View Slider

Extracted from aero7_explorer.py to keep the main window shell modular and lean.
Handles:
  - Win32MenuPopover factory & popover lifecycle
  - Breadcrumb root & subfolder dropdown menus
  - Back/Forward history dropdown & Address Bar quick-locations dropdown
  - Organize, Include-in-Library, Share-with, and 8-step Vertical View Slider popovers
  - Classic Win7 Menu Bar dropdowns (File / Edit / View / Tools / Help)
  - Details column chooser menu & item/background right-click context menus
  - Shared Layout / View / Sort / Group / "New ▸" (builtin + XDG Templates) submenus
"""

from __future__ import annotations

import importlib
import os
import sys
from pathlib import Path
from typing import Any, Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gio", "2.0")

from gi.repository import Gio, Gtk, Pango  # noqa: E402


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


_bootstrap_common_path()

import archive_helper as arch  # noqa: E402
import fs_backend as fs  # noqa: E402
from aero7_window import (  # noqa: E402
    Aero7DialogWindow,
    Win32MenuPopover,
    make_color_icon,
    show_aero7_info_dialog,
    show_aero7_prompt_dialog,
)

try:
    import aero7_window as _a7w_menus  # noqa: E402

    Win32MenuBarController = getattr(_a7w_menus, "Win32MenuBarController", None)
    Win32SplitButton = getattr(_a7w_menus, "Win32SplitButton", None)
    _select_folder_dialog = getattr(_a7w_menus, "select_folder_dialog", None)
except Exception:
    Win32MenuBarController = None  # type: ignore[assignment,misc]
    Win32SplitButton = None  # type: ignore[assignment,misc]
    _select_folder_dialog = None  # type: ignore[assignment]

_open_with = importlib.import_module("open_with_dialog")


# 5-language localization table for M22 Explorer power-menu items (100% key parity)
_M22_STRINGS: dict[str, dict[str, str]] = {
    "en": {
        "cmd.open_with": "Open with",
        "cmd.choose_default_program": "Choose default program...",
        "cmd.send_to": "Send to",
        "cmd.send_to_desktop": "Desktop (create shortcut)",
        "cmd.send_to_zip": "Compressed (zipped) folder",
        "cmd.create_shortcut": "Create shortcut",
        "cmd.eject": "Eject",
        "cmd.eject_error_title": "Cannot Eject Device",
        "cmd.eject_error_msg": "Could not eject \"{name}\":\n{error}",
        "cmd.shortcut_error_title": "Cannot Create Shortcut",
        "cmd.shortcut_error_msg": "Could not create shortcut for \"{name}\":\n{error}",
        "cmd.undo_action": "Undo {action}",
        "cmd.redo_action": "Redo {action}",
        "undo.rename": "Rename",
        "undo.move": "Move",
        "undo.copy": "Copy",
        "undo.new_folder": "New Folder",
        "undo.trash": "Delete",
        "undo.error_title": "Undo / Redo Error",
        "search.scanning": "Searching... ({n} found)",
        "search.add_filter": "Add a search filter",
        "search.filter_date": "Date modified:",
        "search.filter_size": "Size:",
        "search.filter_kind": "Kind:",
        "search.filter_ext": "File extension:",
        "search.filter_content": "Content:",
        "search.date_today": "Today",
        "search.date_week": "This week",
        "search.date_month": "This month",
        "search.date_year": "This year",
        "tip.stop": "Stop (Esc)",
    },
    "zh-CN": {
        "cmd.open_with": "打开方式",
        "cmd.choose_default_program": "选择默认程序...",
        "cmd.send_to": "发送到",
        "cmd.send_to_desktop": "桌面快捷方式",
        "cmd.send_to_zip": "压缩(zipped)文件夹",
        "cmd.create_shortcut": "创建快捷方式",
        "cmd.eject": "弹出",
        "cmd.eject_error_title": "无法弹出设备",
        "cmd.eject_error_msg": "无法弹出“{name}”：\n{error}",
        "cmd.shortcut_error_title": "无法创建快捷方式",
        "cmd.shortcut_error_msg": "无法为“{name}”创建快捷方式：\n{error}",
        "cmd.undo_action": "撤销 {action}",
        "cmd.redo_action": "重做 {action}",
        "undo.rename": "重命名",
        "undo.move": "移动",
        "undo.copy": "复制",
        "undo.new_folder": "新建文件夹",
        "undo.trash": "删除",
        "undo.error_title": "撤销 / 重做失败",
        "search.scanning": "正在搜索... (已找到 {n} 项)",
        "search.add_filter": "添加搜索筛选器",
        "search.filter_date": "修改日期:",
        "search.filter_size": "大小:",
        "search.filter_kind": "类型:",
        "search.filter_ext": "扩展名:",
        "search.filter_content": "内容:",
        "search.date_today": "今天",
        "search.date_week": "本周",
        "search.date_month": "本月",
        "search.date_year": "今年",
        "tip.stop": "停止 (Esc)",
    },
    "zh-TW": {
        "cmd.open_with": "開啟檔案",
        "cmd.choose_default_program": "選擇預設程式...",
        "cmd.send_to": "傳送到",
        "cmd.send_to_desktop": "桌面 (建立捷徑)",
        "cmd.send_to_zip": "壓縮的 (zipped) 資料夾",
        "cmd.create_shortcut": "建立捷徑",
        "cmd.eject": "退出",
        "cmd.eject_error_title": "無法退出裝置",
        "cmd.eject_error_msg": "無法退出「{name}」：\n{error}",
        "cmd.shortcut_error_title": "無法建立捷徑",
        "cmd.shortcut_error_msg": "無法為「{name}」建立捷徑：\n{error}",
        "cmd.undo_action": "復原 {action}",
        "cmd.redo_action": "重做 {action}",
        "undo.rename": "重新命名",
        "undo.move": "移動",
        "undo.copy": "複製",
        "undo.new_folder": "新增資料夾",
        "undo.trash": "刪除",
        "undo.error_title": "復原 / 重做失敗",
        "search.scanning": "正在搜尋... (已找到 {n} 個項目)",
        "search.add_filter": "新增搜尋篩選",
        "search.filter_date": "修改日期:",
        "search.filter_size": "大小:",
        "search.filter_kind": "種類:",
        "search.filter_ext": "副檔名:",
        "search.filter_content": "內容:",
        "search.date_today": "今天",
        "search.date_week": "本週",
        "search.date_month": "本月",
        "search.date_year": "今年",
        "tip.stop": "停止 (Esc)",
    },
    "ja": {
        "cmd.open_with": "プログラムから開く",
        "cmd.choose_default_program": "既定のプログラムの選択...",
        "cmd.send_to": "送る",
        "cmd.send_to_desktop": "デスクトップ (ショートカットを作成)",
        "cmd.send_to_zip": "圧縮 (zip 形式) フォルダー",
        "cmd.create_shortcut": "ショートカットの作成",
        "cmd.eject": "取り出し",
        "cmd.eject_error_title": "デバイスを取り出せません",
        "cmd.eject_error_msg": "「{name}」を取り出せませんでした:\n{error}",
        "cmd.shortcut_error_title": "ショートカットを作成できません",
        "cmd.shortcut_error_msg": "「{name}」のショートカットを作成できませんでした:\n{error}",
        "cmd.undo_action": "元に戻す ({action})",
        "cmd.redo_action": "やり直し ({action})",
        "undo.rename": "名前の変更",
        "undo.move": "移動",
        "undo.copy": "コピー",
        "undo.new_folder": "新しいフォルダー",
        "undo.trash": "削除",
        "undo.error_title": "元に戻す / やり直しエラー",
        "search.scanning": "検索中... ({n} 件一致)",
        "search.add_filter": "検索フィルターの追加",
        "search.filter_date": "更新日時:",
        "search.filter_size": "サイズ:",
        "search.filter_kind": "種類:",
        "search.filter_ext": "拡張子:",
        "search.filter_content": "内容:",
        "search.date_today": "今日",
        "search.date_week": "今週",
        "search.date_month": "今月",
        "search.date_year": "今年",
        "tip.stop": "中止 (Esc)",
    },
    "ko": {
        "cmd.open_with": "연결 프로그램",
        "cmd.choose_default_program": "기본 프로그램 선택...",
        "cmd.send_to": "보내기",
        "cmd.send_to_desktop": "바탕 화면에 바로 가기 만들기",
        "cmd.send_to_zip": "압축(ZIP) 폴더",
        "cmd.create_shortcut": "바로 가기 만들기",
        "cmd.eject": "꺼내기",
        "cmd.eject_error_title": "장치를 꺼낼 수 없음",
        "cmd.eject_error_msg": "\"{name}\" 장치를 꺼낼 수 없습니다:\n{error}",
        "cmd.shortcut_error_title": "바로 가기를 만들 수 없음",
        "cmd.shortcut_error_msg": "\"{name}\"의 바로 가기를 만들 수 없습니다:\n{error}",
        "cmd.undo_action": "실행 취소 ({action})",
        "cmd.redo_action": "다시 실행 ({action})",
        "undo.rename": "이름 바꾸기",
        "undo.move": "이동",
        "undo.copy": "복사",
        "undo.new_folder": "새 폴더",
        "undo.trash": "삭제",
        "undo.error_title": "실행 취소 / 다시 실행 오류",
        "search.scanning": "검색 중... ({n}개 찾음)",
        "search.add_filter": "검색 필터 추가",
        "search.filter_date": "수정한 날짜:",
        "search.filter_size": "크기:",
        "search.filter_kind": "종류:",
        "search.filter_ext": "확장명:",
        "search.filter_content": "내용:",
        "search.date_today": "오늘",
        "search.date_week": "이번 주",
        "search.date_month": "이번 달",
        "search.date_year": "올해",
        "tip.stop": "중지 (Esc)",
    },
}


def _tr(i18n: Any, key: str, **kwargs: Any) -> str:
    if i18n is not None and hasattr(i18n, "t"):
        try:
            res = i18n.t(key, **kwargs)
            if res != key:
                return str(res)
        except Exception:
            pass
    lang = str(getattr(i18n, "lang", "en") or "en")
    tbl = _M22_STRINGS.get(lang) or _M22_STRINGS["en"]
    raw = tbl.get(key) or _M22_STRINGS["en"].get(key) or key
    if kwargs:
        try:
            return raw.format(**kwargs)
        except Exception:
            return raw
    return raw


def _undo_menu_label(win: Any) -> str:
    t = win.i18n.t
    stack = getattr(win, "undo_stack", None)
    rec = stack.peek_undo() if stack is not None else None
    if rec is None:
        return t("cmd.undo")
    act = _tr(win.i18n, f"undo.{rec.kind}")
    return _tr(win.i18n, "cmd.undo_action", action=act)


def _redo_menu_label(win: Any) -> str:
    t = win.i18n.t
    stack = getattr(win, "undo_stack", None)
    rec = stack.peek_redo() if stack is not None else None
    if rec is None:
        return t("cmd.redo")
    act = _tr(win.i18n, f"undo.{rec.kind}")
    return _tr(win.i18n, "cmd.redo_action", action=act)


def _close_active_popover(win: Any) -> None:
    pop = getattr(win, "_active_popover", None)
    if pop is not None:
        try:
            pop.popdown()
            pop.unparent()
        except Exception:
            pass
        win._active_popover = None


def new_win32_menu(
    win: Any,
    parent: Gtk.Widget,
    *,
    extra_class: str = "",
    min_width: int = 180,
) -> Win32MenuPopover:
    _close_active_popover(win)
    pop = Win32MenuPopover(parent, extra_class=extra_class, min_width=min_width)
    win._active_popover = pop
    return pop


def make_popover(win: Any, parent: Gtk.Widget, extra_class: str | None = None) -> Gtk.Popover:
    _close_active_popover(win)
    pop = Gtk.Popover()
    pop.add_css_class("aero7-popover")
    if extra_class:
        pop.add_css_class(extra_class)
    pop.set_has_arrow(False)
    pop.set_halign(Gtk.Align.START)
    pop.set_parent(parent)
    win._active_popover = pop
    return pop


def _add_slider_mode_row(
    box: Gtk.Box,
    label: str,
    callback: Callable[[], None],
    pop: Gtk.Popover,
    *,
    icon_name: str | None = None,
    active: bool = False,
) -> Gtk.Button:
    """Compact Win7 radio row used alongside the 8-step vertical view-mode slider."""
    btn = Gtk.Button()
    btn.add_css_class("aero7-menu-row")
    if active:
        btn.add_css_class("active-mode")
    btn.set_focus_on_click(False)

    row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
    gutter = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
    gutter.add_css_class("aero7-menu-gutter")
    gutter.set_size_request(26, 22)
    gutter.set_hexpand(False)
    gutter.set_halign(Gtk.Align.START)
    gutter.set_valign(Gtk.Align.CENTER)

    if active:
        badge = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        badge.add_css_class("aero7-menu-check-badge")
        badge.set_size_request(20, 20)
        badge.set_hexpand(False)
        badge.set_halign(Gtk.Align.CENTER)
        badge.set_valign(Gtk.Align.CENTER)
        if icon_name:
            ico = make_color_icon(icon_name, 16, "aero7-nav-icon")
            ico.set_hexpand(True)
            ico.set_vexpand(True)
            ico.set_halign(Gtk.Align.CENTER)
            ico.set_valign(Gtk.Align.CENTER)
            badge.append(ico)
        else:
            glyph = Gtk.Label(label="●")
            glyph.add_css_class("aero7-menu-radio-glyph")
            glyph.set_hexpand(True)
            glyph.set_vexpand(True)
            glyph.set_xalign(0.5)
            glyph.set_halign(Gtk.Align.CENTER)
            glyph.set_valign(Gtk.Align.CENTER)
            badge.append(glyph)
        badge.set_margin_start(3)
        gutter.append(badge)
    elif icon_name:
        ico = make_color_icon(icon_name, 18, "aero7-nav-icon")
        ico.set_margin_start(4)
        ico.set_halign(Gtk.Align.CENTER)
        ico.set_valign(Gtk.Align.CENTER)
        gutter.append(ico)

    row.append(gutter)

    lbl = Gtk.Label(label=label, xalign=0.0)
    lbl.add_css_class("aero7-menu-label")
    lbl.set_hexpand(True)
    row.append(lbl)

    btn.set_child(row)
    btn.connect("clicked", lambda _b: (pop.popdown(), callback()))
    box.append(btn)
    return btn


# ------------------------------------------------------------------
# Classic Win7 Menu Bar & Dynamic Command Bar Builders
# ------------------------------------------------------------------

def format_menubar_mnemonic_text(label: str, accel_char: str) -> str:
    """Format a Win7 menubar underline string (`_File` for Latin, `文件(_F)` for CJK)."""
    text = str(label or "")
    ch = str(accel_char or "").strip()
    if not text or not ch or "_" in text:
        return text
    idx = text.lower().find(ch.lower())
    if idx >= 0:
        return f"{text[:idx]}_{text[idx:]}"
    return f"{text}(_{ch.upper()})"


def rebuild_menu_bar(win: Any) -> None:
    prev_ctrl = getattr(win, "_menubar_ctrl", None)
    if prev_ctrl is not None:
        try:
            prev_ctrl.destroy()
        except Exception:
            pass
        win._menubar_ctrl = None

    while child := win.menu_bar.get_first_child():
        win.menu_bar.remove(child)
    t = win.i18n.t
    menus = [
        ("file", "F", t("menu.file"), lambda b: _build_menubar_file_popover(win, b)),
        ("edit", "E", t("menu.edit"), lambda b: _build_menubar_edit_popover(win, b)),
        ("view", "V", t("menu.view"), lambda b: _build_menubar_view_popover(win, b)),
        ("tools", "T", t("menu.tools"), lambda b: _build_menubar_tools_popover(win, b)),
        ("help", "H", t("menu.help"), lambda b: _build_menubar_help_popover(win, b)),
    ]
    ctrl = None
    if Win32MenuBarController is not None:
        try:
            ctrl = Win32MenuBarController(menubar=win.menu_bar, window=win, wire_clicks=True)
        except TypeError:
            ctrl = Win32MenuBarController(menubar=win.menu_bar, wire_clicks=True)
    win._menubar_ctrl = ctrl
    uim = getattr(win, "uistate_mnemonics", None)
    reg_fn = getattr(uim, "register_button", None) if uim is not None else None
    for _mid, accel, label, factory in menus:
        btn = Gtk.Button(label=label)
        btn.add_css_class("aero7-menubar-btn")
        btn.set_focus_on_click(False)
        underline_text = format_menubar_mnemonic_text(label, accel)
        if callable(reg_fn):
            try:
                reg_fn(btn, underline_text)
            except Exception:
                pass
        win.menu_bar.append(btn)
        if ctrl is not None:
            ctrl.register(btn, factory)
        else:
            btn.connect("clicked", lambda b, f=factory: f(b).popup_at())


def make_cmd_btn(label: str, callback: Callable[[Gtk.Button], None], *, dropdown: bool = False) -> Gtk.Button:
    btn = Gtk.Button()
    btn.add_css_class("aero7-cmd-btn")
    btn.set_focus_on_click(False)
    if dropdown:
        inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        inner.append(Gtk.Label(label=label))
        arrow = make_color_icon("aero7-addr-dropdown", 12, "aero7-bar-icon")
        arrow.set_valign(Gtk.Align.CENTER)
        inner.append(arrow)
        btn.set_child(inner)
    else:
        btn.set_label(label)
    btn.connect("clicked", callback)
    return btn


def build_command_bar_right(win: Any) -> None:
    while child := win.cmd_right_box.get_first_child():
        win.cmd_right_box.remove(child)

    view_group = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
    view_group.add_css_class("aero7-split-btn")

    win.btn_views = Gtk.Button()
    win.btn_views.add_css_class("aero7-split-main")
    win._sync_view_mode_icon()
    win.btn_views.connect("clicked", lambda _b: win._cycle_view_mode())
    view_group.append(win.btn_views)

    win.btn_views_drop = Gtk.Button()
    win.btn_views_drop.add_css_class("aero7-split-drop")
    win.btn_views_drop.set_child(make_color_icon("aero7-addr-dropdown", 12, "aero7-bar-icon"))
    win.btn_views_drop.connect("clicked", lambda b: show_view_slider_popover(win, b))
    view_group.append(win.btn_views_drop)
    win.cmd_right_box.append(view_group)

    win.btn_preview = Gtk.ToggleButton()
    win.btn_preview.add_css_class("aero7-cmd-icon-btn")
    win.btn_preview.set_active(win.show_preview_pane)
    win._sync_preview_icon()
    win.btn_preview.connect("toggled", win._on_preview_toggled)
    win.cmd_right_box.append(win.btn_preview)

    win.btn_help = Gtk.Button()
    win.btn_help.add_css_class("aero7-cmd-icon-btn")
    win.btn_help.add_css_class("aero7-help-btn")
    win.btn_help.set_child(make_color_icon("aero7-help-orb", 18, "aero7-bar-icon"))
    win.btn_help.connect("clicked", lambda _b: win._show_about_dialog())
    win.cmd_right_box.append(win.btn_help)


def _is_archive_entry(entry: fs.FileEntry) -> bool:
    if entry.is_dir:
        return False
    low = (entry.name or "").lower()
    if low.endswith((".zip", ".tar", ".tar.gz", ".tgz", ".tar.bz2", ".tbz2", ".tar.xz", ".txz", ".tar.zst", ".7z", ".rar")):
        return True
    try:
        return bool(arch.is_supported_archive(entry.name))
    except Exception:
        return False


def _is_image_entry(entry: fs.FileEntry) -> bool:
    if entry.is_dir:
        return False
    ext = Path(entry.name).suffix.lower()
    return ext in fs.IMAGE_EXTS or (entry.content_type or "").startswith("image/")


def _is_media_entry(entry: fs.FileEntry) -> bool:
    if entry.is_dir:
        return False
    ext = Path(entry.name).suffix.lower()
    return ext in (fs.AUDIO_EXTS | fs.VIDEO_EXTS) or (entry.content_type or "").startswith(("audio/", "video/"))


def compute_command_bar_actions(
    current_uri: str,
    selected_entries: list[fs.FileEntry],
    *,
    folder_kind: str = "generic",
    is_local: bool = False,
) -> list[str]:
    """
    Pure-Python Win7 FolderBand command resolver returning ordered command IDs:
      - `organize` always leads
      - `open_split` (`Win32SplitButton`) when any item is selected
      - `extract_all` when an archive (`.zip`/`.tar.*`/`.7z`/`.rar`) is selected
      - `preview` + `set_background` when an image is selected
      - `new_library` inside `aero7://libraries`
      - `new_folder` hidden when files are actively selected
    """
    actions: list[str] = ["organize"]
    if current_uri == fs.TRASH_URI:
        actions.extend(["empty_trash", "restore"])
        return actions
    if current_uri == fs.COMPUTER_URI:
        actions.extend(["system_props", "uninstall_prog", "map_drive", "control_panel"])
        return actions
    if current_uri == fs.NETWORK_URI:
        actions.extend(["map_drive", "control_panel"])
        return actions
    if current_uri == fs.LIBRARIES_URI:
        if selected_entries:
            actions.append("open_split")
        actions.append("new_library")
        if selected_entries:
            actions.append("properties")
        return actions

    sel_has_archive = any(_is_archive_entry(e) for e in selected_entries)
    sel_has_image = any(_is_image_entry(e) for e in selected_entries)
    sel_has_media = any(_is_media_entry(e) for e in selected_entries)
    sel_has_files = any(not e.is_dir for e in selected_entries)

    if selected_entries:
        actions.append("open_split")
    if sel_has_archive:
        actions.append("extract_all")
    if sel_has_image:
        actions.append("preview")
        actions.append("set_background")
    if folder_kind == "pictures" or sel_has_image:
        actions.append("slideshow")
    if folder_kind in ("music", "videos") or sel_has_media:
        actions.append("play_all")

    if is_local:
        if not selected_entries:
            actions.append("include_lib")
        actions.append("share_with")
        if not sel_has_files:
            actions.append("new_folder")
        actions.append("open_terminal")
    elif fs.is_library_uri(current_uri):
        if not sel_has_files:
            actions.append("new_folder")

    if selected_entries:
        actions.append("properties")
    return actions


def _populate_open_split_menu(win: Any, pop: Win32MenuPopover) -> None:
    """Populate the Command Bar Open Win32SplitButton dropdown using `Gio.AppInfo.get_all_for_type()`."""
    t = win.i18n.t
    if not win.selected_entries:
        return
    primary = win.selected_entries[0]
    if primary.is_dir:
        pop.add_item(t("cmd.open"), win._open_selected, icon_name="folder-open", bold=True)
        pop.add_item(
            t("cmd.open_new_win"),
            lambda u=primary.uri: win._open_in_new_window(u),
            icon_name="window-new",
        )
        return

    target = primary.path or primary.uri
    mime = _open_with.guess_file_mime_type(target, primary.content_type or None)
    apps: list[Any] = []
    seen_ids: set[str] = set()
    try:
        app_info_cls = getattr(Gio, "AppInfo", None)
        if app_info_cls is not None and hasattr(app_info_cls, "get_all_for_type") and mime:
            for app in (app_info_cls.get_all_for_type(mime) or []):
                aid = str(app.get_id() or app.get_name() or "")
                if aid and aid in seen_ids:
                    continue
                if aid:
                    seen_ids.add(aid)
                apps.append(app)
    except Exception:
        pass
    if not apps:
        try:
            recommended, _other = _open_with.collect_apps_for_mime(mime)
            apps = list(recommended)
        except Exception:
            apps = []

    shown = 0
    for app in apps[:8]:
        app_lbl = _open_with._app_info_label(app)
        icon_name = "application-x-executable"
        try:
            gicon = app.get_icon()
            if gicon is not None and hasattr(gicon, "get_names"):
                names = gicon.get_names() or []
                if names:
                    icon_name = str(names[0])
        except Exception:
            pass
        pop.add_item(
            app_lbl,
            lambda a=app, tgt=target, m=mime: _open_with.launch_with_app(a, tgt, m, set_default=False),
            icon_name=icon_name,
            bold=(shown == 0),
        )
        shown += 1

    if shown > 0:
        pop.add_separator()
    pop.add_item(
        _tr(win.i18n, "cmd.choose_default_program"),
        lambda e=primary: win._show_open_with_dialog(e),
        icon_name="applications-other",
    )


def rebuild_command_bar_left(win: Any) -> None:
    while child := win.cmd_left_box.get_first_child():
        win.cmd_left_box.remove(child)

    t = win.i18n.t
    cur_path = win._current_local_path()
    folder_kind = fs.classify_folder_kind(cur_path, win.xdg, win.entries) if cur_path else "generic"
    if fs.is_library_uri(win.current_uri):
        lid = fs.library_id_from_uri(win.current_uri) or ""
        if lid in ("pictures", "music", "videos", "documents"):
            folder_kind = lid

    actions = compute_command_bar_actions(
        win.current_uri,
        win.selected_entries,
        folder_kind=folder_kind,
        is_local=bool(cur_path),
    )

    for idx, act in enumerate(actions):
        if act == "organize":
            win.cmd_left_box.append(make_cmd_btn(t("cmd.organize"), lambda b: show_organize_popover(win, b), dropdown=True))
            sep = Gtk.Box()
            sep.add_css_class("aero7-cmd-sep")
            win.cmd_left_box.append(sep)
        elif act == "empty_trash":
            win.cmd_left_box.append(make_cmd_btn(t("cmd.empty_trash"), lambda _b: win._confirm_empty_trash()))
        elif act == "restore":
            restore_lbl = t("cmd.restore_sel") if win.selected_entries else t("cmd.restore_all")
            win.cmd_left_box.append(make_cmd_btn(restore_lbl, lambda _b: win._restore_trash_action()))
        elif act == "system_props":
            win.cmd_left_box.append(make_cmd_btn(t("cmd.system_props"), lambda _b: fs.open_control_panel("system")))
        elif act == "uninstall_prog":
            win.cmd_left_box.append(make_cmd_btn(t("cmd.uninstall_prog"), lambda _b: fs.open_control_panel("programs")))
        elif act == "map_drive":
            win.cmd_left_box.append(make_cmd_btn(t("cmd.map_drive"), lambda _b: win._prompt_map_network_drive()))
        elif act == "control_panel":
            target_cp = "network" if win.current_uri == fs.NETWORK_URI else None
            win.cmd_left_box.append(
                make_cmd_btn(t("cmd.control_panel"), lambda _b, cp=target_cp: fs.open_control_panel(cp) if cp else fs.open_control_panel())
            )
        elif act == "open_split":
            if Win32SplitButton is not None:
                split = Win32SplitButton(
                    t("cmd.open"),
                    on_clicked=win._open_selected,
                    menu_builder=lambda pop: _populate_open_split_menu(win, pop),
                    button_style="flat",
                    extra_class="aero7-cmd-split-btn",
                    menu_min_width=210,
                )
                split.main_button.add_css_class("aero7-cmd-btn")
                split.drop_button.add_css_class("aero7-cmd-btn")
                win.cmd_left_box.append(split)
            else:
                win.cmd_left_box.append(make_cmd_btn(t("cmd.open"), lambda _b: win._open_selected()))
        elif act == "extract_all":
            win.cmd_left_box.append(make_cmd_btn(t("cmd.extract_all"), lambda _b: win._extract_selected_archive()))
        elif act == "preview":
            win.cmd_left_box.append(make_cmd_btn(t("cmd.preview"), lambda _b: win._preview_selected_image()))
        elif act == "set_background":
            win.cmd_left_box.append(make_cmd_btn(t("cmd.set_background"), lambda _b: win._set_selected_as_wallpaper()))
        elif act == "slideshow":
            win.cmd_left_box.append(make_cmd_btn(t("cmd.slideshow"), lambda _b: win._run_slideshow()))
        elif act == "play_all":
            win.cmd_left_box.append(make_cmd_btn(t("cmd.play_all"), lambda _b: win._run_play_all()))
        elif act == "include_lib":
            win.cmd_left_box.append(
                make_cmd_btn(t("cmd.include_lib"), lambda b: show_include_library_popover(win, b), dropdown=True)
            )
        elif act == "share_with":
            win.cmd_left_box.append(
                make_cmd_btn(t("cmd.share_with"), lambda b: show_share_popover(win, b), dropdown=True)
            )
        elif act == "new_folder":
            win.cmd_left_box.append(make_cmd_btn(t("cmd.new_folder"), lambda _b: win._create_new_builtin("folder")))
        elif act == "new_library":
            win.cmd_left_box.append(make_cmd_btn(t("cmd.new_library"), lambda _b: win._prompt_new_library()))
        elif act == "open_terminal" and cur_path:
            win.cmd_left_box.append(
                make_cmd_btn(t("cmd.open_terminal"), lambda _b, p=cur_path: fs.open_terminal_in(p))
            )
        elif act == "properties":
            win.cmd_left_box.append(
                make_cmd_btn(
                    t("cmd.properties"),
                    lambda _b: win._show_properties_dialog(win.selected_entries),
                )
            )


# ------------------------------------------------------------------
# Breadcrumb, History & Address Bar Dropdowns
# ------------------------------------------------------------------

def show_root_crumb_dropdown(win: Any, anchor: Gtk.Widget) -> None:
    t = win.i18n.t
    xdg = win.xdg
    trash_icon = "user-trash-full" if fs.is_trash_full() else "user-trash"
    roots = [
        (t("place.desktop"), "user-desktop", xdg["desktop"].as_uri()),
        (t("place.home"), "user-home", xdg["home"].as_uri()),
        (t("nav.libraries"), "aero7-libraries", fs.LIBRARIES_URI),
        (t("place.documents"), "aero7-lib-documents", fs.library_uri_for_id("documents")),
        (t("place.pictures"), "aero7-lib-pictures", fs.library_uri_for_id("pictures")),
        (t("place.music"), "aero7-lib-music", fs.library_uri_for_id("music")),
        (t("place.videos"), "aero7-lib-videos", fs.library_uri_for_id("videos")),
        (t("nav.computer"), "computer", fs.COMPUTER_URI),
        (t("nav.network"), "network-workgroup", fs.NETWORK_URI),
        (t("cmd.control_panel"), "preferences-system", fs.CONTROL_PANEL_URI),
        (t("nav.trash"), trash_icon, fs.TRASH_URI),
    ]
    pop = new_win32_menu(win, anchor, min_width=190)
    for name, icon, target_uri in roots:
        is_cur = win.current_uri.rstrip("/") == target_uri.rstrip("/")
        pop.add_item(
            name,
            lambda u=target_uri: win.navigate(u),
            icon_name=icon,
            bold=is_cur,
        )
    anchor.add_css_class("menu-open")
    if isinstance(anchor, Gtk.Button):
        anchor.set_label("▾")

    def _on_closed(_p: Gtk.Popover) -> None:
        anchor.remove_css_class("menu-open")
        if isinstance(anchor, Gtk.Button):
            anchor.set_label("▸")

    pop.connect("closed", _on_closed)
    pop.popup_at()


def show_crumb_dropdown(
    win: Any,
    anchor: Gtk.Widget,
    local_path: str | None,
    uri: str,
    *,
    active_uri: str | None = None,
) -> None:
    items: list[tuple[str, str, str]] = []
    if uri == fs.COMPUTER_URI:
        hard, rem = fs.list_computer_drives(win.i18n.t("place.root"))
        for d in hard + rem:
            items.append((d.name, d.icon_name, d.uri))
    elif uri == fs.LIBRARIES_URI:
        for lib_entry in fs.list_libraries(win.xdg):
            items.append((lib_entry.display_name, lib_entry.icon_name, lib_entry.uri))
    elif local_path:
        for name, sub_uri in fs.list_subdirectories(local_path, limit=24, show_hidden=win.show_hidden):
            items.append((name, "folder", sub_uri))
    if not items:
        return

    pop = new_win32_menu(win, anchor, min_width=190)
    for name, icon, target_uri in items:
        is_active = bool(active_uri and target_uri.rstrip("/") == active_uri.rstrip("/"))
        pop.add_item(
            name,
            lambda u=target_uri: win.navigate(u),
            icon_name=icon,
            bold=is_active,
        )
    anchor.add_css_class("menu-open")
    if isinstance(anchor, Gtk.Button):
        anchor.set_label("▾")

    def _on_crumb_closed(_p: Gtk.Popover) -> None:
        anchor.remove_css_class("menu-open")
        if isinstance(anchor, Gtk.Button):
            anchor.set_label("▸")

    pop.connect("closed", _on_crumb_closed)
    pop.popup_at()


def show_history_popover(win: Any, _anchor: Gtk.Widget) -> None:
    """Authentic Windows 7 Back/Forward right-chevron 'Recent Pages' dropdown menu."""
    if not win.history:
        return
    pop = make_popover(win, win.nav_bar, extra_class="aero7-history-popover")
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)

    for idx in range(len(win.history) - 1, -1, -1):
        uri = win.history[idx]
        is_cur = idx == win.history_idx
        btn = Gtk.Button()
        btn.add_css_class("aero7-history-row")
        if is_cur:
            btn.add_css_class("current-page")
        btn.set_focus_on_click(False)

        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        chk = Gtk.Label(label="✓" if is_cur else "", xalign=0.5)
        chk.add_css_class("aero7-history-check")
        chk.set_size_request(22, 20)
        chk.set_hexpand(False)
        row.append(chk)

        lbl = Gtk.Label(label=win._display_name_for_uri(uri), xalign=0.0)
        lbl.add_css_class("aero7-history-label")
        lbl.set_hexpand(True)
        row.append(lbl)

        btn.set_child(row)
        btn.connect("clicked", lambda _b, i=idx, p=pop: (p.popdown(), win._jump_history(i)))
        box.append(btn)

    pop.set_child(box)
    win.nav_bar.set_history_open(True)
    pop.connect("closed", lambda _p: win.nav_bar.set_history_open(False))
    pop.popup()


def show_address_dropdown(win: Any, anchor: Gtk.Widget) -> None:
    """Authentic Windows 7 Address Bar right-side Previous & Quick Locations dropdown."""
    pop = new_win32_menu(win, anchor, min_width=204)

    seen_uris: set[str] = set()
    for idx in range(len(win.history) - 1, -1, -1):
        uri = win.history[idx]
        if uri in seen_uris:
            continue
        seen_uris.add(uri)
        pop.add_item(
            win._display_name_for_uri(uri),
            lambda i=idx: win._jump_history(i),
            icon_name=win._icon_for_uri(uri),
            bold=(idx == win.history_idx),
        )

    quick_uris = [
        fs.COMPUTER_URI,
        win.xdg["home"].as_uri(),
        win.xdg["desktop"].as_uri(),
        win.xdg["downloads"].as_uri(),
        fs.TRASH_URI,
    ]
    extras = [u for u in quick_uris if u not in seen_uris]
    if extras:
        if seen_uris:
            pop.add_separator()
        for uri in extras:
            pop.add_item(
                win._display_name_for_uri(uri),
                lambda u=uri: win.navigate(u),
                icon_name=win._icon_for_uri(uri),
                bold=(uri == win.current_uri),
            )

    anchor.add_css_class("menu-open")
    pop.connect("closed", lambda _p: anchor.remove_css_class("menu-open"))
    pop.popup_at()


def show_columns_menu(win: Any, anchor: Gtk.Widget, x: float, y: float) -> None:
    t = win.i18n.t
    pop = new_win32_menu(win, anchor, min_width=190)
    pop.add_item(t("col.name"), None, checked=True, sensitive=False)
    if win.current_uri == fs.TRASH_URI:
        col_items = (
            ("orig_loc", "col.orig_loc"),
            ("del_date", "col.del_date"),
            ("size", "col.size"),
            ("type", "col.item_type"),
        )
        col_order = ["name", "orig_loc", "del_date", "size", "type"]
    else:
        col_items = (
            ("mtime", "col.modified"),
            ("type", "col.type"),
            ("size", "col.size"),
            ("perms", "col.perms"),
        )
        col_order = ["name", "mtime", "type", "size", "perms"]
    for col_key, i18n_key in col_items:
        shown = col_key in win.visible_cols

        def _toggle_col(k: str = col_key, order: list[str] = col_order) -> None:
            if k in win.visible_cols:
                win.visible_cols = [c for c in win.visible_cols if c != k]
            else:
                cur = set(win.visible_cols) | {k}
                win.visible_cols = [c for c in order if c in cur]
            if win.view_mode == "details" and win.current_uri != fs.COMPUTER_URI:
                win._render_file_view()
            if win.current_uri != fs.TRASH_URI and hasattr(win, "_schedule_save_prefs"):
                win._schedule_save_prefs()

        pop.add_item(t(i18n_key), _toggle_col, checked=shown)
    pop.add_separator()
    pop.add_item(t("cmd.size_col_fit"), win._reset_column_widths)
    pop.popup_at(x, y)


# ------------------------------------------------------------------
# Shared Cascading Submenus (Layout / View / Sort / Group / New ▸)
# ------------------------------------------------------------------

def populate_layout_submenu(win: Any, sub: Any) -> None:
    t = win.i18n.t
    sub.add_item(t("cmd.show_menu_bar"), win._toggle_menu_bar, checked=win.show_menu_bar)
    sub.add_item(t("cmd.show_details"), win._toggle_details_pane, checked=win.show_details_pane)
    sub.add_item(
        t("cmd.show_preview"),
        lambda: win.btn_preview.set_active(not win.show_preview_pane),
        checked=win.show_preview_pane,
    )
    sub.add_item(t("cmd.show_nav"), win._toggle_nav_pane, checked=win.show_nav_pane)


def populate_view_submenu(win: Any, sub: Any) -> None:
    t = win.i18n.t
    for mode_id, _px, i18n_key in win.VIEW_MODES:
        sub.add_item(
            t(i18n_key),
            lambda m=mode_id: win._set_view_mode(m),
            icon_name=win.VIEW_MODE_ICONS.get(mode_id),
            checked=(win.view_mode == mode_id),
            radio=True,
        )


def populate_sort_submenu(win: Any, sub: Any) -> None:
    t = win.i18n.t
    if win.current_uri == fs.TRASH_URI:
        sort_fields = (
            ("name", "sort.name"),
            ("orig_loc", "col.orig_loc"),
            ("del_date", "col.del_date"),
            ("size", "sort.size"),
            ("type", "col.item_type"),
        )
    else:
        sort_fields = (
            ("name", "sort.name"),
            ("mtime", "sort.modified"),
            ("type", "sort.type"),
            ("size", "sort.size"),
        )
    for skey, lbl_key in sort_fields:
        sub.add_item(
            t(lbl_key),
            lambda k=skey: win._set_sort_field(k),
            checked=(win.sort_by == skey),
            radio=True,
        )
    sub.add_separator()
    sub.add_item(t("sort.ascending"), lambda: win._set_sort_order(True), checked=win.sort_asc, radio=True)
    sub.add_item(t("sort.descending"), lambda: win._set_sort_order(False), checked=not win.sort_asc, radio=True)


def populate_group_submenu(win: Any, sub: Any) -> None:
    t = win.i18n.t
    cur_raw = getattr(win, "group_by", "none") or "none"
    cur_norm = "date" if cur_raw == "mtime" else cur_raw
    for gkey, lbl_key in (
        ("none", "group.none"),
        ("name", "sort.name"),
        ("date", "sort.modified"),
        ("type", "sort.type"),
        ("size", "sort.size"),
    ):
        sub.add_item(
            t(lbl_key),
            lambda k=gkey: win._set_group_by(k),
            checked=(cur_norm == gkey),
            radio=True,
        )


def show_group_by_popover(win: Any, anchor: Gtk.Widget) -> None:
    """Open standalone Win7 Group by menu with active radio marker (used from CommandBar View menu)."""
    pop = new_win32_menu(win, anchor, min_width=176)
    populate_group_submenu(win, pop)
    anchor.add_css_class("menu-open")
    pop.connect("closed", lambda _p: anchor.remove_css_class("menu-open"))
    pop.popup_at()


def populate_new_submenu(win: Any, sub: Any) -> None:
    t = win.i18n.t
    sub.add_item(t("new.folder"), lambda: win._create_new_builtin("folder"), icon_name="folder", shortcut="Ctrl+Shift+N")
    sub.add_item(t("new.desktop_shortcut"), lambda: win._create_new_builtin("desktop"), icon_name="application-x-executable")
    sub.add_separator()
    sub.add_item(t("new.text_doc"), lambda: win._create_new_builtin("txt"), icon_name="text-x-generic")
    sub.add_item(t("new.markdown_doc"), lambda: win._create_new_builtin("md"), icon_name="org.gnome.TextEditor")
    sub.add_item(t("new.shell_script"), lambda: win._create_new_builtin("sh"), icon_name="text-x-script")
    user_templates = fs.list_xdg_templates(limit=24)
    if user_templates:
        sub.add_separator()
        for tmpl in user_templates:
            sub.add_item(
                tmpl.name,
                lambda tp=tmpl.path: win._create_new_from_template(tp),
                icon_name=tmpl.icon_name,
            )


def populate_open_with_submenu(win: Any, sub: Any, entry: fs.FileEntry) -> None:
    target = entry.path or entry.uri
    mime = _open_with.guess_file_mime_type(target, entry.content_type or None)
    recommended, _other = _open_with.collect_apps_for_mime(mime)
    shown = 0
    for app in recommended[:8]:
        app_lbl = _open_with._app_info_label(app)
        icon_name = "application-x-executable"
        try:
            gicon = app.get_icon()
            if gicon is not None and hasattr(gicon, "get_names"):
                names = gicon.get_names() or []
                if names:
                    icon_name = str(names[0])
        except Exception:
            pass
        sub.add_item(
            app_lbl,
            lambda a=app, tgt=target, m=mime: _open_with.launch_with_app(a, tgt, m, set_default=False),
            icon_name=icon_name,
        )
        shown += 1
    if shown > 0:
        sub.add_separator()
    sub.add_item(
        _tr(win.i18n, "cmd.choose_default_program"),
        lambda e=entry: win._show_open_with_dialog(e),
        icon_name="applications-other",
    )


def populate_send_to_submenu(win: Any, sub: Any) -> None:
    sub.add_item(
        _tr(win.i18n, "cmd.send_to_desktop"),
        win._send_selected_to_desktop_shortcut,
        icon_name="user-desktop",
    )
    sub.add_item(
        _tr(win.i18n, "cmd.send_to_zip"),
        win._compress_selected_to_zip,
        icon_name="application-x-archive",
    )


# ------------------------------------------------------------------
# Command Bar & Menu Bar Popovers
# ------------------------------------------------------------------

def show_include_library_popover(win: Any, anchor: Gtk.Widget) -> None:
    t = win.i18n.t
    cur_p = win._current_local_path()
    if not cur_p:
        return
    cur_name = Path(cur_p).name or cur_p
    pop = new_win32_menu(win, anchor, min_width=196)
    libs = fs.load_libraries(win.xdg)
    for lib in libs:
        lib_label = win._library_display_name(lib) if hasattr(win, "_library_display_name") else lib.name

        def _include(lid: str = lib.lib_id, ln: str = lib_label) -> None:
            fs.add_library_location(lid, cur_p, xdg=win.xdg)
            if hasattr(win, "_rebuild_nav_tree"):
                win._rebuild_nav_tree()
            show_aero7_info_dialog(
                win,
                title=t("cmd.include_lib"),
                message=t("cmd.include_lib_added", name=cur_name, lib=ln),
                icon_name="aero7-libraries",
                ok_label=t("dlg.ok"),
            )

        pop.add_item(lib_label, _include, icon_name=lib.icon_name)
    anchor.add_css_class("menu-open")
    pop.connect("closed", lambda _p: anchor.remove_css_class("menu-open"))
    pop.popup_at()


def show_library_locations_dialog(win: Any, lib: fs.LibraryDef) -> None:
    """Win7-style Manage Library Locations dialog (Add / Remove backing folders in libraries.json)."""
    t = win.i18n.t
    lib_label = win._library_display_name(lib) if hasattr(win, "_library_display_name") else lib.name
    dlg = Aero7DialogWindow(
        win,
        title=t("lib.manage_title", name=lib_label),
        icon_name=lib.icon_name or "aero7-libraries",
        width=460,
        height=320,
        modal=True,
        resizable=False,
        white_client=False,
    )

    body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    body.set_margin_start(14)
    body.set_margin_end(14)
    body.set_margin_top(12)
    body.set_margin_bottom(10)
    body.set_vexpand(True)

    desc = Gtk.Label(label=t("lib.manage_desc"), xalign=0.0)
    desc.add_css_class("aero7-dialog-message")
    body.append(desc)

    mid = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    mid.set_vexpand(True)

    scroll = Gtk.ScrolledWindow()
    scroll.set_hexpand(True)
    scroll.set_vexpand(True)
    scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)

    lb = Gtk.ListBox()
    lb.add_css_class("aero7-details-list")
    lb.set_selection_mode(Gtk.SelectionMode.SINGLE)
    scroll.set_child(lb)
    mid.append(scroll)

    btn_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    btn_col.set_valign(Gtk.Align.START)

    btn_add = Gtk.Button(label=t("lib.btn_add"))
    btn_add.add_css_class("aero7-win7-btn")
    btn_add.set_size_request(92, -1)
    btn_col.append(btn_add)

    btn_remove = Gtk.Button(label=t("lib.btn_remove"))
    btn_remove.add_css_class("aero7-win7-btn")
    btn_remove.set_size_request(92, -1)
    btn_col.append(btn_remove)

    mid.append(btn_col)
    body.append(mid)
    dlg.client_box.append(body)

    locations_ref: list[str] = list(lib.locations)

    def _populate_rows() -> None:
        while ch := lb.get_first_child():
            lb.remove(ch)
        for loc in locations_ref:
            rbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            rbox.set_margin_start(6)
            rbox.set_margin_end(6)
            rbox.set_margin_top(4)
            rbox.set_margin_bottom(4)
            rbox.append(make_color_icon("folder", 16, "aero7-nav-icon"))
            lbl = Gtk.Label(label=loc, xalign=0.0)
            lbl.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
            lbl.set_hexpand(True)
            rbox.append(lbl)
            row = Gtk.ListBoxRow()
            row.set_child(rbox)
            lb.append(row)
        btn_remove.set_sensitive(bool(locations_ref))

    def _on_add(_b: Gtk.Button) -> None:
        if _select_folder_dialog is not None:
            def _picked(folder_path: Any) -> None:
                if not folder_path:
                    return
                p_str = str(folder_path)
                if fs.add_library_location(lib.lib_id, p_str, xdg=win.xdg):
                    refreshed = fs.get_library(lib.lib_id, xdg=win.xdg)
                    if refreshed is not None:
                        locations_ref[:] = list(refreshed.locations)
                    _populate_rows()

            _select_folder_dialog(
                dlg,
                title=t("lib.btn_add"),
                initial_dir=str(win.xdg.get("home", Path.home())),
                on_select=_picked,
                i18n=win.i18n,
            )
        else:
            def _typed(raw_path: str) -> None:
                p = Path(raw_path).expanduser()
                if p.is_dir() and fs.add_library_location(lib.lib_id, str(p), xdg=win.xdg):
                    refreshed = fs.get_library(lib.lib_id, xdg=win.xdg)
                    if refreshed is not None:
                        locations_ref[:] = list(refreshed.locations)
                    _populate_rows()

            show_aero7_prompt_dialog(
                dlg,
                title=t("lib.btn_add"),
                default_text=str(win.xdg.get("home", Path.home())),
                on_ok=_typed,
                prompt_label=t("details.loc_lbl"),
                icon_name="folder",
                ok_label=t("dlg.ok"),
                cancel_label=t("dlg.cancel"),
            )

    def _on_remove(_b: Gtk.Button) -> None:
        row = lb.get_selected_row()
        if row is None:
            return
        idx = row.get_index()
        if 0 <= idx < len(locations_ref):
            loc_to_rm = locations_ref[idx]
            if fs.remove_library_location(lib.lib_id, loc_to_rm, xdg=win.xdg):
                refreshed = fs.get_library(lib.lib_id, xdg=win.xdg)
                locations_ref[:] = list(refreshed.locations) if refreshed is not None else []
                _populate_rows()

    btn_add.connect("clicked", _on_add)
    btn_remove.connect("clicked", _on_remove)
    _populate_rows()

    footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    footer.add_css_class("aero7-dialog-footer")
    footer.set_halign(Gtk.Align.END)
    btn_ok = Gtk.Button(label=t("dlg.ok"))
    btn_ok.add_css_class("aero7-win7-btn")
    btn_ok.add_css_class("primary")
    btn_ok.set_size_request(78, -1)

    def _on_ok(_b: Gtk.Button) -> None:
        dlg.close()
        if hasattr(win, "_setup_file_monitor"):
            win._setup_file_monitor()
        win.reload()

    btn_ok.connect("clicked", _on_ok)
    footer.append(btn_ok)
    dlg.client_box.append(footer)
    dlg.present()


def show_share_popover(win: Any, anchor: Gtk.Widget) -> None:
    t = win.i18n.t
    target_path = (
        win.selected_entries[0].path
        if len(win.selected_entries) == 1 and win.selected_entries[0].path
        else win._current_local_path()
    )
    if not target_path:
        return

    def _copy_and_notify() -> None:
        win._copy_text_to_clipboard(target_path)
        show_aero7_info_dialog(
            win,
            title=t("cmd.share_with"),
            message=t("cmd.share_copied", path=target_path),
            icon_name="network-workgroup",
            ok_label=t("dlg.ok"),
        )

    pop = new_win32_menu(win, anchor, min_width=196)
    pop.add_item(t("cmd.share_nobody"), lambda: None, icon_name="changes-prevent")
    pop.add_separator()
    pop.add_item(t("cmd.share_read"), _copy_and_notify, icon_name="network-workgroup")
    pop.add_item(t("cmd.share_readwrite"), _copy_and_notify, icon_name="folder-publicshare")
    pop.add_separator()
    pop.add_item(t("cmd.copy_path"), win._copy_selected_paths, icon_name="aero7-cmd-copy")
    anchor.add_css_class("menu-open")
    pop.connect("closed", lambda _p: anchor.remove_css_class("menu-open"))
    pop.popup_at()


def _build_menubar_file_popover(win: Any, anchor: Gtk.Widget) -> Win32MenuPopover:
    t = win.i18n.t
    cur_p = win._current_local_path()
    has_sel = bool(win.selected_entries)
    can_rename = len(win.selected_entries) == 1 and win.current_uri != fs.TRASH_URI
    can_props = bool(win.selected_entries)
    pop = Win32MenuPopover(anchor, min_width=206)
    pop.set_position(Gtk.PositionType.BOTTOM)
    pop.add_item(t("cmd.open"), lambda: (win._dismiss_temp_menu_bar(), win._open_selected()), sensitive=has_sel, bold=has_sel)
    pop.add_item(t("cmd.open_new_win"), lambda: (win._dismiss_temp_menu_bar(), win._open_in_new_window()), icon_name="folder", shortcut="Ctrl+N")
    if cur_p:
        pop.add_item(
            t("cmd.open_terminal"),
            lambda p=cur_p: (win._dismiss_temp_menu_bar(), fs.open_terminal_in(p)),
            icon_name="utilities-terminal",
        )
        pop.add_separator()
        pop.add_submenu(t("cmd.new"), lambda sub: populate_new_submenu(win, sub))
    pop.add_separator()
    pop.add_item(
        t("cmd.delete"),
        lambda: (win._dismiss_temp_menu_bar(), win._delete_selected(False)),
        icon_name="aero7-cmd-delete-x",
        shortcut="Del",
        sensitive=has_sel,
    )
    pop.add_item(
        t("cmd.rename"),
        lambda: (win._dismiss_temp_menu_bar(), win._prompt_rename()),
        shortcut="F2",
        sensitive=can_rename,
    )
    pop.add_item(
        t("cmd.properties"),
        lambda: (win._dismiss_temp_menu_bar(), win._show_properties_dialog(win.selected_entries)) if win.selected_entries else None,
        shortcut="Alt+Enter",
        sensitive=can_props,
    )
    pop.add_separator()
    pop.add_item(t("cmd.close"), win.close, shortcut="Ctrl+W")
    return pop


def show_menubar_file(win: Any, anchor: Gtk.Widget) -> None:
    pop = _build_menubar_file_popover(win, anchor)
    anchor.add_css_class("menu-open")
    pop.connect("closed", lambda _p: anchor.remove_css_class("menu-open"))
    pop.popup_at()


def _build_menubar_edit_popover(win: Any, anchor: Gtk.Widget) -> Win32MenuPopover:
    t = win.i18n.t
    has_sel = bool(win.selected_entries)
    can_edit = has_sel and win.current_uri != fs.TRASH_URI
    can_paste = bool(win._has_pasteable_clipboard() and win._current_local_path())
    can_select = win.current_uri != fs.COMPUTER_URI
    stack = getattr(win, "undo_stack", None)
    can_undo = bool(stack is not None and stack.can_undo)
    can_redo = bool(stack is not None and stack.can_redo)
    pop = Win32MenuPopover(anchor, min_width=206)
    pop.set_position(Gtk.PositionType.BOTTOM)
    pop.add_item(
        _undo_menu_label(win),
        lambda: (win._dismiss_temp_menu_bar(), win._undo_action()),
        shortcut="Ctrl+Z",
        sensitive=can_undo,
    )
    pop.add_item(
        _redo_menu_label(win),
        lambda: (win._dismiss_temp_menu_bar(), win._redo_action()),
        shortcut="Ctrl+Y",
        sensitive=can_redo,
    )
    pop.add_separator()
    pop.add_item(t("cmd.cut"), lambda: (win._dismiss_temp_menu_bar(), win._copy_selected(True)), icon_name="aero7-cmd-cut", shortcut="Ctrl+X", sensitive=can_edit)
    pop.add_item(t("cmd.copy"), lambda: (win._dismiss_temp_menu_bar(), win._copy_selected(False)), icon_name="aero7-cmd-copy", shortcut="Ctrl+C", sensitive=can_edit)
    pop.add_item(t("cmd.paste"), lambda: (win._dismiss_temp_menu_bar(), win._paste_here()), icon_name="aero7-cmd-paste", shortcut="Ctrl+V", sensitive=can_paste)
    pop.add_item(t("cmd.copy_path"), lambda: (win._dismiss_temp_menu_bar(), win._copy_selected_paths()), sensitive=bool(has_sel or win._current_local_path()))
    pop.add_separator()
    pop.add_item(t("cmd.select_all"), lambda: (win._dismiss_temp_menu_bar(), win._select_all()), shortcut="Ctrl+A", sensitive=can_select)
    pop.add_item(t("cmd.invert_selection"), lambda: (win._dismiss_temp_menu_bar(), win._invert_selection()), sensitive=can_select)
    return pop


def show_menubar_edit(win: Any, anchor: Gtk.Widget) -> None:
    pop = _build_menubar_edit_popover(win, anchor)
    anchor.add_css_class("menu-open")
    pop.connect("closed", lambda _p: anchor.remove_css_class("menu-open"))
    pop.popup_at()


def _build_menubar_view_popover(win: Any, anchor: Gtk.Widget) -> Win32MenuPopover:
    t = win.i18n.t
    pop = Win32MenuPopover(anchor, min_width=212)
    pop.set_position(Gtk.PositionType.BOTTOM)
    pop.add_item(t("cmd.show_status_bar"), lambda: (win._dismiss_temp_menu_bar(), win._toggle_status_bar()), checked=win.show_status_bar)
    pop.add_submenu(t("cmd.layout"), lambda sub: populate_layout_submenu(win, sub), icon_name="aero7-cmd-layout")
    pop.add_separator()
    for mode_id, _px, i18n_key in win.VIEW_MODES:
        pop.add_item(
            t(i18n_key),
            lambda m=mode_id: (win._dismiss_temp_menu_bar(), win._set_view_mode(m)),
            icon_name=win.VIEW_MODE_ICONS.get(mode_id),
            checked=(win.view_mode == mode_id),
            radio=True,
        )
    pop.add_separator()
    pop.add_submenu(t("sort.by"), lambda sub: populate_sort_submenu(win, sub))
    pop.add_submenu(t("cmd.group_by"), lambda sub: populate_group_submenu(win, sub))
    pop.add_item(t("cmd.show_hidden"), lambda: (win._dismiss_temp_menu_bar(), win._toggle_hidden()), shortcut="Ctrl+H", checked=win.show_hidden)
    pop.add_separator()
    pop.add_item(t("cmd.menu_go_up"), lambda: (win._dismiss_temp_menu_bar(), win.go_up()), shortcut="Alt+Up")
    pop.add_item(t("tip.refresh"), lambda: (win._dismiss_temp_menu_bar(), win.reload()), icon_name="aero7-addr-refresh", shortcut="F5")
    return pop


def show_menubar_view(win: Any, anchor: Gtk.Widget) -> None:
    pop = _build_menubar_view_popover(win, anchor)
    anchor.add_css_class("menu-open")
    pop.connect("closed", lambda _p: anchor.remove_css_class("menu-open"))
    pop.popup_at()


def _build_menubar_tools_popover(win: Any, anchor: Gtk.Widget) -> Win32MenuPopover:
    t = win.i18n.t
    cur_p = win._current_local_path()
    pop = Win32MenuPopover(anchor, min_width=216)
    pop.set_position(Gtk.PositionType.BOTTOM)
    pop.add_item(t("cmd.map_drive"), lambda: (win._dismiss_temp_menu_bar(), win._prompt_map_network_drive()), icon_name="network-workgroup")
    pop.add_item(t("cmd.control_panel"), lambda: (win._dismiss_temp_menu_bar(), fs.open_control_panel()), icon_name="preferences-system")
    if cur_p:
        pop.add_item(t("cmd.open_terminal"), lambda p=cur_p: (win._dismiss_temp_menu_bar(), fs.open_terminal_in(p)), icon_name="utilities-terminal")
    pop.add_separator()
    pop.add_item(t("cmd.folder_options"), lambda: (win._dismiss_temp_menu_bar(), win._show_folder_options_dialog()), icon_name="folder")
    return pop


def show_menubar_tools(win: Any, anchor: Gtk.Widget) -> None:
    pop = _build_menubar_tools_popover(win, anchor)
    anchor.add_css_class("menu-open")
    pop.connect("closed", lambda _p: anchor.remove_css_class("menu-open"))
    pop.popup_at()


def _build_menubar_help_popover(win: Any, anchor: Gtk.Widget) -> Win32MenuPopover:
    t = win.i18n.t
    pop = Win32MenuPopover(anchor, min_width=196)
    pop.set_position(Gtk.PositionType.BOTTOM)
    pop.add_item(t("tip.help"), lambda: (win._dismiss_temp_menu_bar(), win._show_about_dialog()), icon_name="aero7-help-orb")
    return pop


def show_menubar_help(win: Any, anchor: Gtk.Widget) -> None:
    pop = _build_menubar_help_popover(win, anchor)
    anchor.add_css_class("menu-open")
    pop.connect("closed", lambda _p: anchor.remove_css_class("menu-open"))
    pop.popup_at()


def show_search_filter_popover(win: Any, anchor: Gtk.Widget) -> Gtk.Popover:
    """
    Authentic Windows 7 Explorer focus-triggered 'Add a search filter' popover
    inserting `datemodified:`, `size:`, `kind:`, `ext:`, or `content:` tokens.
    """
    prev = getattr(win, "_search_filter_popover", None)
    if prev is not None:
        try:
            prev.popdown()
            prev.unparent()
        except Exception:
            pass
        win._search_filter_popover = None

    pop = Gtk.Popover()
    pop.add_css_class("aero7-popover")
    pop.add_css_class("aero7-search-filter-popover")
    pop.set_has_arrow(False)
    pop.set_autohide(False)
    pop.set_position(Gtk.PositionType.BOTTOM)
    pop.set_halign(Gtk.Align.START)
    pop.set_parent(anchor)

    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    box.add_css_class("aero7-search-filter-box")

    hdr = Gtk.Label(label=_tr(win.i18n, "search.add_filter"), xalign=0.0)
    hdr.add_css_class("aero7-search-filter-hdr")
    box.append(hdr)

    def _insert_token(token: str) -> None:
        cur = win.search_entry.get_text().strip()
        new_text = f"{cur} {token}" if cur else token
        win.search_entry.set_text(new_text)
        win.search_entry.grab_focus()
        win.search_entry.set_position(-1)
        try:
            pop.popdown()
        except Exception:
            pass

    chips = [
        (_tr(win.i18n, "search.filter_date") + " " + _tr(win.i18n, "search.date_today"), "datemodified:today"),
        (_tr(win.i18n, "search.filter_date") + " " + _tr(win.i18n, "search.date_week"), "datemodified:thisweek"),
        (_tr(win.i18n, "search.filter_date") + " " + _tr(win.i18n, "search.date_month"), "datemodified:thismonth"),
        (_tr(win.i18n, "search.filter_size") + " >1MB", "size:>1mb"),
        (_tr(win.i18n, "search.filter_kind") + " picture", "kind:picture"),
        (_tr(win.i18n, "search.filter_ext") + " .pdf", "ext:pdf"),
        (_tr(win.i18n, "search.filter_content"), "content:"),
    ]
    for lbl, tok in chips:
        btn = Gtk.Button(label=lbl)
        btn.add_css_class("aero7-search-filter-item")
        btn.set_halign(Gtk.Align.FILL)
        btn.set_focus_on_click(False)
        btn.connect("clicked", lambda _b, tk=tok: _insert_token(tk))
        box.append(btn)

    pop.set_child(box)
    win._search_filter_popover = pop

    def _on_closed(_p: Gtk.Popover) -> None:
        if getattr(win, "_search_filter_popover", None) is pop:
            win._search_filter_popover = None
        try:
            if pop.get_parent() is not None:
                pop.unparent()
        except Exception:
            pass

    pop.connect("closed", _on_closed)
    pop.popup()
    return pop


def show_organize_popover(win: Any, anchor: Gtk.Widget) -> None:
    """Authentic 1:1 Windows 7 Ultimate 'Organize' dropdown menu + cascading 'Layout' submenu."""
    t = win.i18n.t
    pop = new_win32_menu(win, anchor, extra_class="aero7-organize-popover", min_width=196)

    has_sel = bool(win.selected_entries)
    can_edit = has_sel and win.current_uri != fs.TRASH_URI
    can_paste = bool(win._has_pasteable_clipboard() and win._current_local_path())
    can_rename = len(win.selected_entries) == 1 and win.current_uri != fs.TRASH_URI
    can_props = bool(win.selected_entries)
    can_select_all = win.current_uri != fs.COMPUTER_URI
    stack = getattr(win, "undo_stack", None)
    can_undo = bool(stack is not None and stack.can_undo)
    can_redo = bool(stack is not None and stack.can_redo)

    # 1. Edit block: Cut, Copy, Paste, Undo, Redo
    pop.add_item(t("cmd.cut"), lambda: win._copy_selected(cut=True), icon_name="aero7-cmd-cut", shortcut="Ctrl+X", sensitive=can_edit)
    pop.add_item(t("cmd.copy"), lambda: win._copy_selected(cut=False), icon_name="aero7-cmd-copy", shortcut="Ctrl+C", sensitive=can_edit)
    pop.add_item(t("cmd.paste"), win._paste_here, icon_name="aero7-cmd-paste", shortcut="Ctrl+V", sensitive=can_paste)
    pop.add_item(_undo_menu_label(win), win._undo_action, shortcut="Ctrl+Z", sensitive=can_undo)
    pop.add_item(_redo_menu_label(win), win._redo_action, shortcut="Ctrl+Y", sensitive=can_redo)
    pop.add_separator()

    # 2. Selection block
    pop.add_item(t("cmd.select_all"), win._select_all, shortcut="Ctrl+A", sensitive=can_select_all)
    pop.add_separator()

    # 3. Layout & Group by submenus + Folder & Search Options
    pop.add_submenu(t("cmd.layout"), lambda sub: populate_layout_submenu(win, sub), icon_name="aero7-cmd-layout")
    pop.add_submenu(t("cmd.group_by"), lambda sub: populate_group_submenu(win, sub))
    pop.add_item(t("cmd.folder_options"), win._show_folder_options_dialog)
    pop.add_separator()

    # 4. File item actions: Delete (Win7 red X), Rename, Properties
    pop.add_item(t("cmd.delete"), lambda: win._delete_selected(False), icon_name="aero7-cmd-delete-x", shortcut="Del", sensitive=has_sel)
    pop.add_item(t("cmd.rename"), win._prompt_rename, shortcut="F2", sensitive=can_rename)
    pop.add_item(
        t("cmd.properties"),
        lambda: win._show_properties_dialog(win.selected_entries) if win.selected_entries else None,
        shortcut="Alt+Enter",
        sensitive=can_props,
    )
    pop.add_separator()

    # 5. Close window
    pop.add_item(t("cmd.close"), win.close)

    anchor.add_css_class("menu-open")
    pop.connect("closed", lambda _p: anchor.remove_css_class("menu-open"))
    pop.popup_at()


def show_view_slider_popover(win: Any, anchor: Gtk.Widget) -> None:
    """Authentic Windows 7 Explorer 8-Step View-Mode Vertical Tick Slider Popover."""
    t = win.i18n.t
    view_modes = win.VIEW_MODES
    pop = make_popover(win, anchor, extra_class="aero7-view-popover")
    outer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)

    cur_idx = next((i for i, m in enumerate(view_modes) if m[0] == win.view_mode), 1)
    scale = Gtk.Scale.new_with_range(Gtk.Orientation.VERTICAL, 0, len(view_modes) - 1, 1)
    scale.set_draw_value(False)
    scale.set_size_request(26, 208)
    scale.set_value(cur_idx)
    for i in range(len(view_modes)):
        scale.add_mark(i, Gtk.PositionType.RIGHT, None)

    updating = [False]
    mode_btns: list[tuple[str, Gtk.Button]] = []

    def _sync_mode_buttons(active_mode: str) -> None:
        for mid, b in mode_btns:
            if mid == active_mode:
                b.add_css_class("active-mode")
            else:
                b.remove_css_class("active-mode")

    def _on_scale_changed(sc: Gtk.Scale) -> None:
        if updating[0]:
            return
        idx = max(0, min(len(view_modes) - 1, int(round(sc.get_value()))))
        target_mode = view_modes[idx][0]
        if target_mode != win.view_mode:
            win._set_view_mode(target_mode)
            _sync_mode_buttons(target_mode)

    scale.connect("value-changed", _on_scale_changed)
    outer.append(scale)

    col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
    for idx, (mode_id, _px, i18n_key) in enumerate(view_modes):
        active = mode_id == win.view_mode

        def _pick(m=mode_id, i=idx) -> None:
            updating[0] = True
            scale.set_value(i)
            updating[0] = False
            win._set_view_mode(m)

        b = _add_slider_mode_row(
            col,
            t(i18n_key),
            _pick,
            pop,
            icon_name=win.VIEW_MODE_ICONS.get(mode_id),
            active=active,
        )
        mode_btns.append((mode_id, b))
    outer.append(col)

    # CommandBar View popover footer: separator + Win7 Group by quick radio menu
    wrap = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    wrap.append(outer)
    wrap.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))

    grp_btn = Gtk.Button()
    grp_btn.add_css_class("aero7-view-mode-row")
    grp_btn.set_focus_on_click(False)
    grp_inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    grp_lbl = Gtk.Label(label=t("cmd.group_by"), xalign=0.0)
    grp_lbl.set_hexpand(True)
    grp_inner.append(grp_lbl)
    cur_gb = getattr(win, "group_by", "none") or "none"
    if cur_gb != "none":
        gb_dot = Gtk.Label(label="●")
        gb_dot.add_css_class("aero7-section-arrow")
        grp_inner.append(gb_dot)
    grp_inner.append(Gtk.Label(label="▸"))
    grp_btn.set_child(grp_inner)

    def _open_group_from_view(_b: Gtk.Button) -> None:
        pop.popdown()
        show_group_by_popover(win, anchor)

    grp_btn.connect("clicked", _open_group_from_view)
    wrap.append(grp_btn)

    pop.set_child(wrap)
    anchor.add_css_class("menu-open")
    pop.connect("closed", lambda _p: anchor.remove_css_class("menu-open"))
    pop.popup()


def show_drive_context_menu(
    win: Any,
    anchor: Gtk.Widget,
    x: float,
    y: float,
    drv: fs.DriveEntry,
) -> None:
    """Classic Windows 7 Computer-view drive tile right-click context menu."""
    t = win.i18n.t
    pop = new_win32_menu(win, anchor, min_width=204)
    pop.add_item(t("cmd.open"), lambda u=drv.uri: win.navigate(u), bold=True)
    pop.add_item(
        t("cmd.open_new_win"),
        lambda u=drv.uri: win._open_in_new_window(u),
        icon_name="folder",
    )
    if drv.is_removable:
        pop.add_separator()
        pop.add_item(
            _tr(win.i18n, "cmd.eject"),
            lambda d=drv: win._eject_drive(d),
            icon_name="media-eject",
        )
    pop.add_separator()
    pop.add_item(
        t("cmd.properties"),
        lambda d=drv: win._show_drive_properties(d),
        shortcut="Alt+Enter",
    )
    pop.popup_at(x, y)


def show_context_menu(win: Any, anchor: Gtk.Widget, x: float, y: float, on_item: bool) -> None:
    t = win.i18n.t
    pop = new_win32_menu(win, anchor, min_width=206)

    if win.current_uri == fs.COMPUTER_URI and not on_item:
        pop.add_item(t("tip.refresh"), win.reload, icon_name="aero7-addr-refresh", shortcut="F5")
        pop.add_separator()
        pop.add_item(t("cmd.map_drive"), win._prompt_map_network_drive, icon_name="network-workgroup")
        pop.add_item(t("cmd.control_panel"), lambda: fs.open_control_panel(), icon_name="preferences-system")
        pop.add_separator()
        pop.add_item(t("cmd.system_props"), lambda: fs.open_control_panel("system"), icon_name="computer")
        pop.popup_at(x, y)
        return

    if on_item and win.selected_entries:
        if win.current_uri == fs.TRASH_URI:
            pop.add_item(t("cmd.restore_sel"), win._restore_trash_action, bold=True)
            pop.add_item(t("cmd.delete_perm"), lambda: win._delete_selected(True), icon_name="aero7-cmd-delete-x")
        else:
            pop.add_item(t("cmd.open"), win._open_selected, bold=True)
            if len(win.selected_entries) == 1:
                only = win.selected_entries[0]
                if only.is_dir and only.path:
                    pop.add_item(
                        t("cmd.open_new_win"),
                        lambda u=only.uri: win._open_in_new_window(u),
                        icon_name="folder",
                    )
                    pop.add_item(
                        t("cmd.open_terminal"),
                        lambda p=only.path: fs.open_terminal_in(p),
                        icon_name="utilities-terminal",
                    )
                elif not only.is_dir:
                    pop.add_submenu(
                        _tr(win.i18n, "cmd.open_with"),
                        lambda sub, e=only: populate_open_with_submenu(win, sub, e),
                        icon_name="applications-other",
                    )

            local_sel = [e for e in win.selected_entries if e.path]
            if local_sel:
                pop.add_separator()
                pop.add_submenu(
                    _tr(win.i18n, "cmd.send_to"),
                    lambda sub: populate_send_to_submenu(win, sub),
                )

            pop.add_separator()
            pop.add_item(t("cmd.cut"), lambda: win._copy_selected(True), icon_name="aero7-cmd-cut", shortcut="Ctrl+X")
            pop.add_item(t("cmd.copy"), lambda: win._copy_selected(False), icon_name="aero7-cmd-copy", shortcut="Ctrl+C")
            pop.add_item(t("cmd.copy_path"), win._copy_selected_paths)
            pop.add_separator()
            if local_sel:
                pop.add_item(
                    _tr(win.i18n, "cmd.create_shortcut"),
                    win._create_shortcut_for_selected,
                    icon_name="insert-link",
                )
            pop.add_item(t("cmd.delete"), lambda: win._delete_selected(False), icon_name="aero7-cmd-delete-x", shortcut="Del")
            if len(win.selected_entries) == 1:
                pop.add_item(t("cmd.rename"), win._prompt_rename, icon_name="aero7-cmd-rename", shortcut="F2")
            if local_sel:
                pop.add_separator()
                pop.add_item(t("cmd.compress_zip"), win._compress_selected_to_zip, icon_name="application-x-archive")
                if (
                    len(win.selected_entries) == 1
                    and not win.selected_entries[0].is_dir
                    and win.selected_entries[0].path
                    and arch.is_supported_archive(win.selected_entries[0].path)
                ):
                    arc_path = win.selected_entries[0].path
                    sub_name = arch.archive_extract_folder_name(Path(arc_path))
                    pop.add_item(
                        t("cmd.extract_all"),
                        lambda p=arc_path: win._show_extract_wizard(p),
                        icon_name="application-x-archive",
                    )
                    pop.add_item(
                        t("cmd.extract_here"),
                        lambda p=arc_path: win._extract_archive(p, to_subfolder=False),
                        icon_name="application-x-archive",
                    )
                    pop.add_item(
                        t("cmd.extract_subfolder", name=sub_name),
                        lambda p=arc_path: win._extract_archive(p, to_subfolder=True),
                        icon_name="folder",
                    )
            if win.selected_entries:
                pop.add_separator()
                pop.add_item(
                    t("cmd.properties"),
                    lambda: win._show_properties_dialog(win.selected_entries),
                    shortcut="Alt+Enter",
                )
    else:
        # Authentic Win7 background right-click: View (8 modes) / Sort by / Group by / Refresh / Paste / Undo / New / Terminal
        pop.add_submenu(t("cmd.view_menu"), lambda sub: populate_view_submenu(win, sub))
        pop.add_submenu(t("sort.by"), lambda sub: populate_sort_submenu(win, sub))
        pop.add_submenu(t("cmd.group_by"), lambda sub: populate_group_submenu(win, sub))
        pop.add_item(t("tip.refresh"), win.reload, icon_name="aero7-addr-refresh", shortcut="F5")
        cur_p = win._current_local_path()
        stack = getattr(win, "undo_stack", None)
        can_undo = bool(stack is not None and stack.can_undo)
        can_redo = bool(stack is not None and stack.can_redo)
        if cur_p:
            pop.add_separator()
            pop.add_item(
                t("cmd.paste"),
                win._paste_here,
                icon_name="aero7-cmd-paste",
                shortcut="Ctrl+V",
                sensitive=win._has_pasteable_clipboard(),
            )
            if can_undo:
                pop.add_item(_undo_menu_label(win), win._undo_action, shortcut="Ctrl+Z")
            if can_redo:
                pop.add_item(_redo_menu_label(win), win._redo_action, shortcut="Ctrl+Y")
            pop.add_separator()
            pop.add_submenu(t("cmd.new"), lambda sub: populate_new_submenu(win, sub))
            pop.add_separator()
            pop.add_item(
                t("cmd.open_terminal"),
                lambda p=cur_p: fs.open_terminal_in(p),
                icon_name="utilities-terminal",
            )
            pop.add_item(
                t("cmd.properties"),
                lambda p=cur_p: win._show_current_folder_properties(p),
            )

    pop.popup_at(x, y)


def prompt_map_network_drive(win: Any) -> None:
    t = win.i18n.t

    def _on_uri(raw: str) -> None:
        uri = raw.strip()
        if not uri:
            return

        def _done(ok: bool, info: str) -> None:
            if ok:
                win.navigate(info)
            else:
                show_aero7_info_dialog(
                    win,
                    title=t("cmd.map_drive_title"),
                    message=t("cmd.map_drive_error", error=info),
                    icon_name="dialog-error",
                    ok_label=t("dlg.ok"),
                )

        fs.mount_network_location(uri, on_done=_done)

    show_aero7_prompt_dialog(
        win,
        title=t("cmd.map_drive_title"),
        default_text="smb://",
        on_ok=_on_uri,
        prompt_label=t("cmd.map_drive_prompt"),
        icon_name="network-workgroup",
        ok_label=t("dlg.ok"),
        cancel_label=t("dlg.cancel"),
    )


def show_about_dialog(win: Any) -> None:
    t = win.i18n.t
    dlg = Aero7DialogWindow(
        win,
        title=t("dlg.about_title"),
        icon_name="system-file-manager",
        width=430,
        modal=True,
        resizable=False,
        white_client=True,
    )

    row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
    row.add_css_class("aero7-dialog-about-banner")
    row.set_vexpand(True)

    ico = make_color_icon("system-file-manager", 48, "aero7-file-icon")
    ico.set_valign(Gtk.Align.START)
    row.append(ico)

    lbl = Gtk.Label(label=t("dlg.about_body"), xalign=0.0)
    lbl.add_css_class("aero7-dialog-message")
    lbl.set_wrap(True)
    lbl.set_max_width_chars(44)
    lbl.set_hexpand(True)
    row.append(lbl)
    dlg.client_box.append(row)

    btns = dlg.add_footer_buttons([(t("dlg.ok"), dlg.close, True)])
    dlg.present()
    btns[0].grab_focus()
