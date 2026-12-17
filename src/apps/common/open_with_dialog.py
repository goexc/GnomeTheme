#!/usr/bin/env python3
"""
Aero7 Glass - Authentic Windows 7 Native GTK4 "Open with" Dialog

Provides a reusable Windows 7 classic "Open with" dialog built on Aero7DialogWindow
with zero inline Python CSS and self-contained 5-language (en, zh-CN, zh-TW, ja, ko)
GSettings-synced localization via BaseI18n:
  - Lists MIME-associated applications via `Gio.AppInfo.get_all_for_type(mime)`
    under "Recommended Programs" and remaining installed desktop apps under
    a collapsible "Other Programs" section.
  - Supports "Always use the selected program to open this kind of file" via
    `app_info.set_as_default_for_type(mime)`.
  - Launches the chosen application on the target file via `Gio.AppInfo.launch()`.
  - Exports `Aero7OpenWithDialog` and `show_open_with_dialog`.
"""

from __future__ import annotations

import mimetypes
import os
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable

_HAS_GTK = False


def _import_aero7_window() -> Any:
    """Resolve sibling aero7_window whether imported as common.* or flat module."""
    pkg = __package__
    if pkg and f"{pkg}.aero7_window" in sys.modules:
        return sys.modules[f"{pkg}.aero7_window"]
    if "common.aero7_window" in sys.modules:
        return sys.modules["common.aero7_window"]
    if "aero7_window" in sys.modules:
        return sys.modules["aero7_window"]
    if pkg and pkg in sys.modules:
        from . import aero7_window as _mod

        return _mod
    try:
        from common import aero7_window as _mod

        return _mod
    except ImportError:
        common_dir = str(Path(__file__).resolve().parent)
        if common_dir not in sys.path:
            sys.path.insert(0, common_dir)
        import aero7_window as _mod

        return _mod


try:
    import gi

    gi.require_version("Gtk", "4.0")
    gi.require_version("Gdk", "4.0")
    gi.require_version("Gio", "2.0")

    from gi.repository import Gio, Gtk, Pango  # noqa: E402

    _a7w = _import_aero7_window()
    Aero7DialogWindow = _a7w.Aero7DialogWindow
    BaseI18n = _a7w.BaseI18n
    load_aero7_gsettings = _a7w.load_aero7_gsettings
    make_color_icon = _a7w.make_color_icon
    normalize_lang = _a7w.normalize_lang
    show_aero7_info_dialog = _a7w.show_aero7_info_dialog
    _HAS_GTK = True
except Exception:
    _HAS_GTK = False
    Gio = None  # type: ignore[assignment]
    Gtk = None  # type: ignore[assignment]
    Pango = None  # type: ignore[assignment]
    Aero7DialogWindow = object  # type: ignore[assignment,misc]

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

        def refresh(self) -> str:
            return self.lang

        def t(self, key: str, **kwargs: Any) -> str:
            table = self._strings.get(self.lang) or self._strings.get("en", {})
            raw = table.get(key) or self._strings.get("en", {}).get(key) or key
            if kwargs:
                try:
                    return raw.format(**kwargs)
                except Exception:
                    return raw
            return raw


# ---------------------------------------------------------------------------
# 5-Language Localization (en, zh-CN, zh-TW, ja, ko — 100% Key Parity)
# ---------------------------------------------------------------------------

OPEN_WITH_STRINGS: dict[str, dict[str, str]] = {
    "en": {
        "openwith.title": "Open with",
        "openwith.heading": "Choose the program you want to use to open this file:",
        "openwith.file_label": "File: {name}",
        "openwith.recommended": "Recommended Programs",
        "openwith.other": "Other Programs",
        "openwith.always_use": "Always use the selected program to open this kind of file",
        "openwith.browse": "Browse...",
        "openwith.browse_title": "Open with...",
        "openwith.filter_programs": "Programs (*)",
        "openwith.filter_all": "All Files (*.*)",
        "openwith.no_apps": "No installed applications found.",
        "openwith.launch_error_title": "Cannot Open File",
        "openwith.launch_error_msg": "Could not launch \"{app}\" for \"{name}\":\n{error}",
        "btn.ok": "OK",
        "btn.cancel": "Cancel",
    },
    "zh-CN": {
        "openwith.title": "打开方式",
        "openwith.heading": "选择要用于打开此文件的程序：",
        "openwith.file_label": "文件：{name}",
        "openwith.recommended": "推荐的程序",
        "openwith.other": "其他程序",
        "openwith.always_use": "始终使用选择的程序打开这种文件",
        "openwith.browse": "浏览(B)...",
        "openwith.browse_title": "打开方式...",
        "openwith.filter_programs": "程序 (*)",
        "openwith.filter_all": "所有文件 (*.*)",
        "openwith.no_apps": "未找到已安装的应用程序。",
        "openwith.launch_error_title": "无法打开文件",
        "openwith.launch_error_msg": "无法使用“{app}”打开“{name}”：\n{error}",
        "btn.ok": "确定",
        "btn.cancel": "取消",
    },
    "zh-TW": {
        "openwith.title": "開啟檔案",
        "openwith.heading": "選擇您要用來開啟這個檔案的程式：",
        "openwith.file_label": "檔案：{name}",
        "openwith.recommended": "建議的程式",
        "openwith.other": "其他程式",
        "openwith.always_use": "永遠用選取的程式來開啟這種檔案",
        "openwith.browse": "瀏覽(B)...",
        "openwith.browse_title": "開啟檔案...",
        "openwith.filter_programs": "程式 (*)",
        "openwith.filter_all": "所有檔案 (*.*)",
        "openwith.no_apps": "找不到已安裝的應用程式。",
        "openwith.launch_error_title": "無法開啟檔案",
        "openwith.launch_error_msg": "無法使用「{app}」開啟「{name}」：\n{error}",
        "btn.ok": "確定",
        "btn.cancel": "取消",
    },
    "ja": {
        "openwith.title": "ファイルを開くプログラムの選択",
        "openwith.heading": "このファイルを開くために使用するプログラムを選択してください:",
        "openwith.file_label": "ファイル: {name}",
        "openwith.recommended": "推奨されたプログラム",
        "openwith.other": "他のプログラム",
        "openwith.always_use": "この種類のファイルを開くときは、選択したプログラムをいつも使う",
        "openwith.browse": "参照(B)...",
        "openwith.browse_title": "プログラムから開く...",
        "openwith.filter_programs": "プログラム (*)",
        "openwith.filter_all": "すべてのファイル (*.*)",
        "openwith.no_apps": "インストールされているアプリケーションが見つかりません。",
        "openwith.launch_error_title": "ファイルを開けません",
        "openwith.launch_error_msg": "\"{name}\" を \"{app}\" で起動できませんでした:\n{error}",
        "btn.ok": "OK",
        "btn.cancel": "キャンセル",
    },
    "ko": {
        "openwith.title": "연결 프로그램",
        "openwith.heading": "이 파일을 여는 데 사용할 프로그램을 선택하십시오:",
        "openwith.file_label": "파일: {name}",
        "openwith.recommended": "권장된 프로그램",
        "openwith.other": "다른 프로그램",
        "openwith.always_use": "이 종류의 파일을 열 때 항상 선택된 프로그램 사용",
        "openwith.browse": "찾아보기(B)...",
        "openwith.browse_title": "연결 프로그램...",
        "openwith.filter_programs": "프로그램 (*)",
        "openwith.filter_all": "모든 파일 (*.*)",
        "openwith.no_apps": "설치된 응용 프로그램을 찾을 수 없습니다.",
        "openwith.launch_error_title": "파일을 열 수 없음",
        "openwith.launch_error_msg": "\"{app}\" 프로그램으로 \"{name}\" 파일을 실행할 수 없습니다:\n{error}",
        "btn.ok": "확인",
        "btn.cancel": "취소",
    },
}


def resolve_open_with_i18n(
    i18n: Any | None = None,
    settings: Any | None = None,
) -> BaseI18n:
    """Create a 5-language BaseI18n bound to OPEN_WITH_STRINGS respecting caller lang/settings."""
    gs = settings if settings is not None else getattr(i18n, "settings", None)
    if gs is None:
        gs = load_aero7_gsettings()
    local_i18n = BaseI18n(OPEN_WITH_STRINGS, gs)
    caller_lang = getattr(i18n, "lang", None)
    if isinstance(caller_lang, str) and caller_lang:
        local_i18n.lang = normalize_lang(caller_lang)
    return local_i18n


# ---------------------------------------------------------------------------
# Pure MIME Detection, Gio.AppInfo Partitioning & Launching Helpers
# ---------------------------------------------------------------------------

def _target_display_name(file_path_or_uri: str | Path) -> str:
    raw = str(file_path_or_uri or "").strip()
    if not raw:
        return ""
    if "://" in raw and Gio is not None:
        try:
            gfile = Gio.File.new_for_uri(raw)
            local = gfile.get_path()
            if local:
                return Path(local).name or local
            base = gfile.get_basename()
            if base:
                return str(base)
        except Exception:
            pass
    return Path(raw).name or raw


def guess_file_mime_type(
    file_path_or_uri: str | Path,
    content_type: str | None = None,
) -> str:
    """Resolve the best MIME type for a file path or URI using Gio + stdlib mimetypes."""
    if content_type and content_type.strip() and content_type.strip() != "application/octet-stream":
        return content_type.strip()

    raw = str(file_path_or_uri or "").strip()
    local_path = raw
    if "://" in raw and Gio is not None:
        try:
            gp = Gio.File.new_for_uri(raw).get_path()
            if gp:
                local_path = gp
        except Exception:
            pass

    if Gio is not None and local_path:
        try:
            guessed, _uncertain = Gio.content_type_guess(local_path, None)
            if guessed:
                mime = Gio.content_type_get_mime_type(guessed) if hasattr(Gio, "content_type_get_mime_type") else None
                if mime:
                    return str(mime)
                if "/" in str(guessed):
                    return str(guessed)
        except Exception:
            pass

    if local_path:
        guessed_std, _enc = mimetypes.guess_type(local_path)
        if guessed_std:
            return guessed_std
    return "application/octet-stream"


def _app_info_key(app_info: Any) -> str:
    try:
        aid = app_info.get_id()
        if aid:
            return str(aid)
    except Exception:
        pass
    try:
        name = app_info.get_display_name() or app_info.get_name() or ""
        return str(name).lower()
    except Exception:
        return str(id(app_info))


def _app_info_label(app_info: Any) -> str:
    for attr in ("get_display_name", "get_name"):
        fn = getattr(app_info, attr, None)
        if callable(fn):
            try:
                val = fn()
                if val:
                    return str(val)
            except Exception:
                pass
    return "Application"


def _app_info_description(app_info: Any) -> str:
    fn = getattr(app_info, "get_description", None)
    if callable(fn):
        try:
            val = fn()
            if val:
                return str(val)
        except Exception:
            pass
    return ""


def collect_apps_for_mime(mime_type: str) -> tuple[list[Any], list[Any]]:
    """
    Partition installed Gio.AppInfo entries into `(recommended, other)` lists.
    Recommended apps come from `Gio.AppInfo.get_all_for_type(mime_type)` (with the
    current default app placed first); other apps come from `Gio.AppInfo.get_all()`.
    """
    if Gio is None or not hasattr(Gio, "AppInfo"):
        return [], []

    recommended: list[Any] = []
    seen: set[str] = set()

    if mime_type:
        try:
            default_app = Gio.AppInfo.get_default_for_type(mime_type, False)
            if default_app is not None:
                key = _app_info_key(default_app)
                seen.add(key)
                recommended.append(default_app)
        except Exception:
            pass

        try:
            for app in Gio.AppInfo.get_all_for_type(mime_type) or []:
                key = _app_info_key(app)
                if key in seen:
                    continue
                seen.add(key)
                recommended.append(app)
        except Exception:
            pass

    other: list[Any] = []
    try:
        all_apps = Gio.AppInfo.get_all() or []
    except Exception:
        all_apps = []

    for app in all_apps:
        key = _app_info_key(app)
        if key in seen:
            continue
        try:
            if hasattr(app, "should_show") and not app.should_show():
                continue
        except Exception:
            pass
        seen.add(key)
        other.append(app)

    other.sort(key=lambda a: _app_info_label(a).lower())
    return recommended, other


def create_custom_executable_app_info(executable_path: str | Path) -> Any:
    """
    Create a Gio.AppInfo (or lightweight fallback handle) for an arbitrary user-browsed
    executable path picked via Aero7FileDialog (`Browse...`).
    """
    exe = str(Path(executable_path).expanduser())
    name = Path(exe).name or exe
    if Gio is not None and hasattr(Gio, "AppInfo") and hasattr(Gio.AppInfo, "create_from_commandline"):
        try:
            cmdline = f"{shlex.quote(exe)} %f"
            flags = getattr(Gio, "AppInfoCreateFlags", None)
            create_flag = getattr(flags, "NONE", 0) if flags is not None else 0
            return Gio.AppInfo.create_from_commandline(cmdline, name, create_flag)
        except Exception:
            pass

    class _CustomExecAppInfo:
        def __init__(self, path_str: str, label: str) -> None:
            self._path = path_str
            self._label = label

        def get_id(self) -> str:
            return f"custom:{self._path}"

        def get_display_name(self) -> str:
            return self._label

        def get_name(self) -> str:
            return self._label

        def get_description(self) -> str:
            return self._path

        def get_icon(self) -> Any:
            return None

        def set_as_default_for_type(self, _mime: str) -> bool:
            return False

        def launch(self, files: list[Any], _ctx: Any = None) -> bool:
            args = [self._path]
            for f in files or []:
                p = f.get_path() if hasattr(f, "get_path") else str(f)
                if p:
                    args.append(str(p))
            subprocess.Popen(args, start_new_session=True)
            return True

    return _CustomExecAppInfo(exe, name)


def launch_with_app(
    app_info: Any,
    file_path_or_uri: str | Path,
    mime_type: str = "",
    *,
    set_default: bool = False,
) -> tuple[bool, str]:
    """Optionally persist MIME default and launch `app_info` with the target file."""
    if app_info is None:
        return False, "No application selected"

    if set_default and mime_type:
        try:
            app_info.set_as_default_for_type(mime_type)
        except Exception:
            pass

    raw = str(file_path_or_uri or "").strip()
    if not raw:
        return False, "No target file specified"

    try:
        if Gio is not None and hasattr(Gio, "File"):
            gfile = Gio.File.new_for_uri(raw) if "://" in raw else Gio.File.new_for_path(raw)
            app_info.launch([gfile], None)
            return True, ""
        if hasattr(app_info, "launch_uris"):
            uri = raw if "://" in raw else Path(raw).resolve().as_uri()
            app_info.launch_uris([uri], None)
            return True, ""
        return False, "Gio.File unavailable"
    except Exception as exc:
        try:
            uri = raw if "://" in raw else Path(raw).resolve().as_uri()
            if hasattr(app_info, "launch_uris"):
                app_info.launch_uris([uri], None)
                return True, ""
        except Exception:
            pass
        return False, str(exc)


def _make_app_icon_widget(app_info: Any, pixel_size: int = 32) -> Any:
    """Create a Gtk.Image for a Gio.AppInfo with clean fallback."""
    gicon = None
    try:
        gicon = app_info.get_icon()
    except Exception:
        gicon = None

    if gicon is not None:
        try:
            if hasattr(gicon, "get_names"):
                names = gicon.get_names() or []
                for nm in names:
                    if nm:
                        return make_color_icon(str(nm), pixel_size, "aero7-file-icon")
        except Exception:
            pass
        try:
            img = Gtk.Image.new_from_gicon(gicon)
            img.set_pixel_size(pixel_size)
            img.add_css_class("aero7-file-icon")
            return img
        except Exception:
            pass

    return make_color_icon("application-x-executable", pixel_size, "aero7-file-icon")


# ---------------------------------------------------------------------------
# Classic Windows 7 "Open with" Dialog Window
# ---------------------------------------------------------------------------

class Aero7OpenWithDialog(Aero7DialogWindow):
    """
    Classic Windows 7 Ultimate "Open with" modal dialog.

    Uses shared Aero7DialogWindow + `aero7_chrome.css` classes (zero inline CSS):
      - Heading + target file indicator
      - Recessed sunken list (`cp-win7-sunken-list`) containing Recommended Programs
        and an expandable Other Programs list
      - "Always use the selected program to open this kind of file" checkbox
      - Standard Win7 OK / Cancel footer
    """

    def __init__(
        self,
        parent: Any | None,
        file_path_or_uri: str | Path,
        *,
        mime_type: str | None = None,
        i18n: Any | None = None,
        default_always_use: bool = False,
        on_launched: Callable[[Any, bool], None] | None = None,
    ) -> None:
        if not _HAS_GTK:
            raise RuntimeError("GTK4 / PyGObject is required to instantiate Aero7OpenWithDialog")

        self.i18n = resolve_open_with_i18n(i18n)
        self.file_path_or_uri = str(file_path_or_uri)
        self.display_name = _target_display_name(file_path_or_uri)
        self.mime_type = guess_file_mime_type(file_path_or_uri, mime_type)
        self._on_launched = on_launched
        self._selected_app: Any | None = None
        self._row_app_map: dict[Any, Any] = {}
        self._syncing_selection = False

        t = self.i18n.t
        super().__init__(
            parent,
            title=t("openwith.title"),
            icon_name="applications-other",
            width=468,
            height=-1,
            modal=True,
            resizable=False,
            white_client=False,
            close_on_escape=True,
        )

        self.recommended_apps, self.other_apps = collect_apps_for_mime(self.mime_type)
        self._rec_list: Any | None = None
        self._other_list: Any | None = None
        self._chk_always: Any | None = None
        self.btn_ok: Any | None = None
        self.btn_cancel: Any | None = None

        self._build_body(default_always_use=default_always_use)

    def _build_body(self, *, default_always_use: bool = False) -> None:
        t = self.i18n.t
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        body.add_css_class("aero7-dialog-body")
        body.add_css_class("gray-bg")
        body.set_vexpand(True)

        # Header instruction row
        hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        ico = make_color_icon("applications-other", 32, "aero7-file-icon")
        ico.set_valign(Gtk.Align.START)
        hdr.append(ico)

        hdr_text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        hdr_text.set_hexpand(True)
        lbl_head = Gtk.Label(label=t("openwith.heading"), xalign=0.0)
        lbl_head.add_css_class("aero7-dialog-heading")
        lbl_head.set_wrap(True)
        lbl_head.set_max_width_chars(46)
        hdr_text.append(lbl_head)

        lbl_file = Gtk.Label(label=t("openwith.file_label", name=self.display_name), xalign=0.0)
        lbl_file.add_css_class("aero7-dialog-sub")
        lbl_file.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
        lbl_file.set_max_width_chars(48)
        hdr_text.append(lbl_file)
        hdr.append(hdr_text)
        body.append(hdr)

        # Recessed Win7 program picker box
        sunken = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        sunken.add_css_class("cp-win7-sunken-list")
        sunken.set_vexpand(True)

        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_min_content_height(256)
        scroll.set_max_content_height(300)
        scroll.set_vexpand(True)

        list_container = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        list_container.set_margin_top(6)
        list_container.set_margin_bottom(6)
        list_container.set_margin_start(6)
        list_container.set_margin_end(6)

        if not self.recommended_apps and not self.other_apps:
            empty_lbl = Gtk.Label(label=t("openwith.no_apps"), xalign=0.0)
            empty_lbl.add_css_class("aero7-dialog-sub")
            empty_lbl.set_margin_top(8)
            empty_lbl.set_margin_start(6)
            list_container.append(empty_lbl)
        else:
            if self.recommended_apps:
                rec_hdr = Gtk.Label(label=t("openwith.recommended"), xalign=0.0)
                rec_hdr.add_css_class("aero7-propsheet-group-title")
                rec_hdr.set_margin_start(4)
                list_container.append(rec_hdr)

                rec_lb = self._build_app_listbox(self.recommended_apps, is_recommended=True)
                self._rec_list = rec_lb
                list_container.append(rec_lb)

            if self.other_apps:
                other_exp = Gtk.Expander(label=t("openwith.other"))
                other_exp.set_expanded(not bool(self.recommended_apps))
                other_lb = self._build_app_listbox(self.other_apps, is_recommended=False)
                self._other_list = other_lb
                other_exp.set_child(other_lb)
                list_container.append(other_exp)

        scroll.set_child(list_container)
        sunken.append(scroll)
        body.append(sunken)

        # Classic Win7 "Always use the selected program..." checkbox + right-aligned "Browse..." button
        bottom_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        bottom_row.set_hexpand(True)

        chk = Gtk.CheckButton(label=t("openwith.always_use"))
        can_default = bool(self.mime_type and self.mime_type != "application/octet-stream")
        chk.set_sensitive(can_default)
        chk.set_active(bool(default_always_use and can_default))
        chk.set_hexpand(True)
        self._chk_always = chk
        bottom_row.append(chk)

        self.btn_browse = Gtk.Button(label=t("openwith.browse"))
        self.btn_browse.add_css_class("aero7-win7-btn")
        self.btn_browse.connect("clicked", lambda _b: self._on_browse_program())
        bottom_row.append(self.btn_browse)

        body.append(bottom_row)
        self._list_container = list_container

        self.client_box.append(body)

        btns = self.add_footer_buttons(
            [
                (t("btn.ok"), self._on_ok, True),
                (t("btn.cancel"), self.close, False),
            ]
        )
        self.btn_ok, self.btn_cancel = btns[0], btns[1]

        # Pre-select the top recommended app (or first other app) like Windows 7
        first_row = None
        if self._rec_list is not None:
            first_row = self._rec_list.get_row_at_index(0)
            if first_row is not None:
                self._rec_list.select_row(first_row)
        elif self._other_list is not None:
            first_row = self._other_list.get_row_at_index(0)
            if first_row is not None:
                self._other_list.select_row(first_row)

        if self.btn_ok is not None:
            self.btn_ok.set_sensitive(self._selected_app is not None)
            if self._selected_app is not None:
                self.btn_ok.grab_focus()

    def _build_app_listbox(self, apps: list[Any], *, is_recommended: bool) -> Any:
        lb = Gtk.ListBox()
        lb.set_selection_mode(Gtk.SelectionMode.SINGLE)
        lb.set_activate_on_single_click(False)

        for app in apps:
            row_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            row_box.set_margin_top(4)
            row_box.set_margin_bottom(4)
            row_box.set_margin_start(6)
            row_box.set_margin_end(6)

            ico = _make_app_icon_widget(app, 32)
            ico.set_valign(Gtk.Align.CENTER)
            row_box.append(ico)

            txt_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
            txt_col.set_hexpand(True)
            txt_col.set_valign(Gtk.Align.CENTER)

            name_lbl = Gtk.Label(label=_app_info_label(app), xalign=0.0)
            name_lbl.add_css_class("aero7-dialog-message")
            name_lbl.set_ellipsize(Pango.EllipsizeMode.END)
            txt_col.append(name_lbl)

            desc = _app_info_description(app)
            if desc:
                desc_lbl = Gtk.Label(label=desc, xalign=0.0)
                desc_lbl.add_css_class("aero7-dialog-sub")
                desc_lbl.set_ellipsize(Pango.EllipsizeMode.END)
                desc_lbl.set_max_width_chars(44)
                txt_col.append(desc_lbl)

            row_box.append(txt_col)

            row = Gtk.ListBoxRow()
            row.set_child(row_box)
            self._row_app_map[row] = app
            lb.append(row)

        lb.connect(
            "row-selected",
            lambda _l, row, rec=is_recommended: self._on_row_selected(row, is_recommended=rec),
        )
        lb.connect("row-activated", lambda _l, _row: self._on_ok())
        return lb

    def _on_row_selected(self, row: Any | None, *, is_recommended: bool) -> None:
        if self._syncing_selection or row is None:
            return
        self._syncing_selection = True
        try:
            other_lb = self._other_list if is_recommended else self._rec_list
            if other_lb is not None:
                other_lb.unselect_all()
            self._selected_app = self._row_app_map.get(row)
            if self.btn_ok is not None:
                self.btn_ok.set_sensitive(self._selected_app is not None)
        finally:
            self._syncing_selection = False

    def _on_browse_program(self) -> None:
        """Open shared Win7 Aero7FileDialog (`open_file_dialog`) to select a custom executable."""
        t = self.i18n.t
        open_fn = getattr(_a7w, "open_file_dialog", None)
        if open_fn is None:
            try:
                from . import aero7_file_dialog as _afd

                open_fn = _afd.open_file_dialog
            except Exception:
                try:
                    import aero7_file_dialog as _afd  # type: ignore[no-redef]

                    open_fn = _afd.open_file_dialog
                except Exception:
                    open_fn = None
        if open_fn is None:
            return

        init_dir = "/usr/bin" if os.path.isdir("/usr/bin") else str(Path.home())

        def _picked(chosen_path: str | None) -> None:
            if not chosen_path:
                return
            custom_app = create_custom_executable_app_info(chosen_path)
            self.recommended_apps.insert(0, custom_app)
            if self._rec_list is None:
                rec_hdr = Gtk.Label(label=t("openwith.recommended"), xalign=0.0)
                rec_hdr.add_css_class("aero7-propsheet-group-title")
                rec_hdr.set_margin_start(4)
                self._rec_list = self._build_app_listbox([custom_app], is_recommended=True)
                self._list_container.prepend(self._rec_list)
                self._list_container.prepend(rec_hdr)
                row = self._rec_list.get_row_at_index(0)
            else:
                row_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
                row_box.set_margin_top(4)
                row_box.set_margin_bottom(4)
                row_box.set_margin_start(6)
                row_box.set_margin_end(6)
                ico = _make_app_icon_widget(custom_app, 32)
                ico.set_valign(Gtk.Align.CENTER)
                row_box.append(ico)
                txt_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
                txt_col.set_hexpand(True)
                txt_col.set_valign(Gtk.Align.CENTER)
                name_lbl = Gtk.Label(label=_app_info_label(custom_app), xalign=0.0)
                name_lbl.add_css_class("aero7-dialog-message")
                name_lbl.set_ellipsize(Pango.EllipsizeMode.END)
                txt_col.append(name_lbl)
                desc_lbl = Gtk.Label(label=str(chosen_path), xalign=0.0)
                desc_lbl.add_css_class("aero7-dialog-sub")
                desc_lbl.set_ellipsize(Pango.EllipsizeMode.END)
                desc_lbl.set_max_width_chars(44)
                txt_col.append(desc_lbl)
                row_box.append(txt_col)
                row = Gtk.ListBoxRow()
                row.set_child(row_box)
                self._row_app_map[row] = custom_app
                self._rec_list.prepend(row)
            if row is not None and self._rec_list is not None:
                self._rec_list.select_row(row)
                self._selected_app = custom_app
                if self.btn_ok is not None:
                    self.btn_ok.set_sensitive(True)

        open_fn(
            self,
            title=t("openwith.browse_title"),
            initial_dir=init_dir,
            filters=[
                (t("openwith.filter_programs"), ["*"]),
                (t("openwith.filter_all"), ["*.*"]),
            ],
            callback=_picked,
            i18n=self.i18n,
        )

    def _on_ok(self) -> None:
        app = self._selected_app
        if app is None:
            return
        set_default = bool(
            self._chk_always is not None
            and self._chk_always.get_sensitive()
            and self._chk_always.get_active()
        )
        ok, err = launch_with_app(
            app,
            self.file_path_or_uri,
            self.mime_type,
            set_default=set_default,
        )
        if not ok:
            t = self.i18n.t
            show_aero7_info_dialog(
                self,
                title=t("openwith.launch_error_title"),
                message=t(
                    "openwith.launch_error_msg",
                    app=_app_info_label(app),
                    name=self.display_name,
                    error=err,
                ),
                icon_name="dialog-error",
                ok_label=t("btn.ok"),
            )
            return

        if self._on_launched is not None:
            try:
                self._on_launched(app, set_default)
            except Exception:
                pass
        self.close()


def show_open_with_dialog(
    parent: Any | None,
    file_path_or_uri: str | Path,
    *,
    mime_type: str | None = None,
    i18n: Any | None = None,
    default_always_use: bool = False,
    on_launched: Callable[[Any, bool], None] | None = None,
) -> Aero7OpenWithDialog:
    """Open and present the classic Windows 7 'Open with' dialog for a file."""
    dlg = Aero7OpenWithDialog(
        parent,
        file_path_or_uri,
        mime_type=mime_type,
        i18n=i18n,
        default_always_use=default_always_use,
        on_launched=on_launched,
    )
    dlg.present()
    return dlg
