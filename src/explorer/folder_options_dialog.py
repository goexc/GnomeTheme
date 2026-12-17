#!/usr/bin/env python3
"""
Aero7 Explorer - Authentic Windows 7 Dual-Tab 'Folder Options' Property Sheet
('General' / 'View')

Provides:
  - Pure-Python frozen contract state model `FolderOptionsState` and
    `default_folder_options()` (zero GTK / third-party dependencies).
  - Pure-Python helpers `clone_folder_options()`, `diff_folder_options()`, and
    `ADVANCED_SETTINGS_SPEC` for headless regression testing.
  - `Aero7FolderOptionsDialog(parent, state, i18n, on_apply)`:
      * Inherits `Aero7PropertySheetDialog` when exported by `aero7_window.py`
        (Track E1), seamlessly degrading to `Aero7DialogWindow` otherwise.
      * Tab 1 ('General'): Win32 GroupBoxes with 32px icons for Browse folders,
        Click items as follows (single/double click), and Navigation pane options,
        plus 'Restore Defaults'.
      * Tab 2 ('View'): Top 'Folder views' action box ('Apply to Folders' /
        'Reset Folders'), classic sunken scrollable 'Advanced settings' tree with
        checkboxes & Hidden files radio sub-branch, and 'Restore Defaults'.
      * Bottom right-aligned OK / Cancel / Apply(A) with dirty-state tracking.
"""

from __future__ import annotations

import dataclasses
import inspect
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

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
_FOPT_CSS_LOADED = False

try:
    import gi

    gi.require_version("Gtk", "4.0")
    gi.require_version("Gdk", "4.0")
    gi.require_version("Gio", "2.0")
    from gi.repository import Gdk, Gtk  # noqa: E402

    _bootstrap_common_path()
    import aero7_window as _a7w  # noqa: E402

    Aero7DialogWindow = _a7w.Aero7DialogWindow
    make_color_icon = _a7w.make_color_icon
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


@dataclass
class FolderOptionsState:
    show_hidden: bool = False
    hide_extensions: bool = False
    show_menu_bar: bool = False
    show_status_bar: bool = False
    show_nav_pane: bool = True
    show_details_pane: bool = True
    show_preview_pane: bool = False
    single_click_open: bool = False
    show_file_icon_on_thumb: bool = True
    open_in_new_window: bool = False
    search_filenames_only: bool = True
    search_include_subfolders: bool = True
    search_partial_matches: bool = True
    search_use_natural_language: bool = False
    search_include_system_dirs: bool = False
    search_include_compressed: bool = False


def default_folder_options() -> FolderOptionsState:
    """Return a fresh FolderOptionsState matching authentic Windows 7 defaults."""
    return FolderOptionsState(
        show_hidden=False,
        hide_extensions=False,
        show_menu_bar=False,
        show_status_bar=False,
        show_nav_pane=True,
        show_details_pane=True,
        show_preview_pane=False,
        single_click_open=False,
        show_file_icon_on_thumb=True,
        open_in_new_window=False,
        search_filenames_only=True,
        search_include_subfolders=True,
        search_partial_matches=True,
        search_use_natural_language=False,
        search_include_system_dirs=False,
        search_include_compressed=False,
    )


def clone_folder_options(state: FolderOptionsState) -> FolderOptionsState:
    """Return a shallow independent copy of a FolderOptionsState."""
    return dataclasses.replace(state)


def diff_folder_options(
    before: FolderOptionsState,
    after: FolderOptionsState,
) -> dict[str, tuple[bool, bool]]:
    """Return a mapping of field_name -> (old_val, new_val) for every changed option."""
    changes: dict[str, tuple[bool, bool]] = {}
    for f in dataclasses.fields(FolderOptionsState):
        old_v = bool(getattr(before, f.name))
        new_v = bool(getattr(after, f.name))
        if old_v != new_v:
            changes[f.name] = (old_v, new_v)
    return changes


# Declarative specification of the Win7 'View -> Advanced settings' tree rows.
# Each entry is (kind, field_name_or_none, label_key, indent_level):
#   kind in ('branch', 'check', 'radio_false', 'radio_true')
ADVANCED_SETTINGS_SPEC: tuple[tuple[str, str | None, str, int], ...] = (
    ("branch", None, "fopt.adv_files_folders", 0),
    ("check", "show_menu_bar", "fopt.always_menu", 1),
    ("check", "show_file_icon_on_thumb", "fopt.thumb_icon", 1),
    ("check", "hide_extensions", "fopt.hide_ext", 1),
    ("branch", None, "dlg.folder_opts_hidden_hdr", 1),
    ("radio_false", "show_hidden", "fopt.dont_show_hidden", 2),
    ("radio_true", "show_hidden", "dlg.folder_opts_show_hidden", 2),
    ("check", "show_status_bar", "fopt.show_status", 1),
    ("check", "show_nav_pane", "cmd.show_nav", 1),
    ("check", "show_details_pane", "cmd.show_details", 1),
    ("check", "show_preview_pane", "cmd.show_preview", 1),
)

# 5-language fallback translations for all M12 Folder Options keys.
# Ensures full 5-language rendering even before Track E2 merges keys into i18n.py.
_FALLBACK_STRINGS: dict[str, dict[str, str]] = {
    "en": {
        "dlg.ok": "OK",
        "dlg.cancel": "Cancel",
        "dlg.apply": "Apply(A)",
        "dlg.folder_opts_title": "Folder Options",
        "dlg.folder_opts_hidden_hdr": "Hidden files and folders",
        "dlg.folder_opts_show_hidden": "Show hidden files, folders, and drives",
        "cmd.show_nav": "Navigation pane",
        "cmd.show_preview": "Preview pane",
        "cmd.show_details": "Details pane",
        "fopt.tab_general": "General",
        "fopt.tab_view": "View",
        "fopt.tab_search": "Search",
        "fopt.search_what_group": "What to search",
        "fopt.search_filenames_only": "Search file names only in non-indexed locations",
        "fopt.search_always_contents": "Always search file names and contents (might take several minutes)",
        "fopt.search_how_group": "How to search",
        "fopt.search_subfolders": "Include subfolders when typing in the Search Box",
        "fopt.search_partial": "Find partial matches",
        "fopt.search_natural": "Use natural language search",
        "fopt.search_nonindexed_group": "When searching non-indexed locations",
        "fopt.search_system_dirs": "Include system directories",
        "fopt.search_compressed": "Include compressed files (ZIP, TAR...)",
        "fopt.browse_group": "Browse folders",
        "fopt.browse_same_window": "Open each folder in the same window",
        "fopt.browse_new_window": "Open each folder in its own window",
        "fopt.click_group": "Click items as follows",
        "fopt.single_click": "Single-click to open an item (point to select)",
        "fopt.double_click": "Double-click to open an item (single-click to select)",
        "fopt.nav_group": "Navigation pane",
        "fopt.folder_views_group": "Folder views",
        "fopt.folder_views_desc": "You can apply the view (such as Details or Icons) that you are using for this folder to all folders of this type.",
        "fopt.apply_to_folders": "Apply to Folders",
        "fopt.reset_folders": "Reset Folders",
        "fopt.adv_group": "Advanced settings:",
        "fopt.adv_files_folders": "Files and Folders",
        "fopt.dont_show_hidden": "Don't show hidden files, folders, or drives",
        "fopt.hide_ext": "Hide extensions for known file types",
        "fopt.always_menu": "Always show menus",
        "fopt.show_status": "Show status bar",
        "fopt.thumb_icon": "Display file icon on thumbnails",
        "fopt.restore_defaults": "Restore Defaults",
    },
    "zh-CN": {
        "dlg.ok": "确定",
        "dlg.cancel": "取消",
        "dlg.apply": "应用(A)",
        "dlg.folder_opts_title": "文件夹选项",
        "dlg.folder_opts_hidden_hdr": "隐藏文件和文件夹",
        "dlg.folder_opts_show_hidden": "显示隐藏的文件、文件夹和驱动器",
        "cmd.show_nav": "导航窗格",
        "cmd.show_preview": "预览窗格",
        "cmd.show_details": "详细信息窗格",
        "fopt.tab_general": "常规",
        "fopt.tab_view": "查看",
        "fopt.tab_search": "搜索",
        "fopt.search_what_group": "搜索内容",
        "fopt.search_filenames_only": "在非索引位置中仅搜索文件名",
        "fopt.search_always_contents": "始终搜索文件名和内容(这可能需要几分钟)",
        "fopt.search_how_group": "搜索方式",
        "fopt.search_subfolders": "在搜索框中键入内容时包含子文件夹",
        "fopt.search_partial": "查找部分匹配项",
        "fopt.search_natural": "使用自然语言搜索",
        "fopt.search_nonindexed_group": "搜索非索引位置时",
        "fopt.search_system_dirs": "包括系统目录",
        "fopt.search_compressed": "包括压缩文件 (ZIP、TAR...)",
        "fopt.browse_group": "浏览文件夹",
        "fopt.browse_same_window": "在同一窗口中打开每个文件夹(M)",
        "fopt.browse_new_window": "在不同的窗口中打开每个文件夹(W)",
        "fopt.click_group": "打开项目的方式",
        "fopt.single_click": "通过单击打开项目(指向时选定)(S)",
        "fopt.double_click": "通过双击打开项目(单击时选定)(D)",
        "fopt.nav_group": "导航窗格",
        "fopt.folder_views_group": "文件夹视图",
        "fopt.folder_views_desc": "您可以把用于此文件夹的视图(如“详细信息”或“图标”)应用到此类型的所有文件夹。",
        "fopt.apply_to_folders": "应用到文件夹(L)",
        "fopt.reset_folders": "重置文件夹(R)",
        "fopt.adv_group": "高级设置:",
        "fopt.adv_files_folders": "文件和文件夹",
        "fopt.dont_show_hidden": "不显示隐藏的文件、文件夹或驱动器",
        "fopt.hide_ext": "隐藏已知文件类型的扩展名",
        "fopt.always_menu": "始终显示菜单",
        "fopt.show_status": "显示状态栏",
        "fopt.thumb_icon": "在缩略图上显示文件图标",
        "fopt.restore_defaults": "还原默认值(D)",
    },
    "zh-TW": {
        "dlg.ok": "確定",
        "dlg.cancel": "取消",
        "dlg.apply": "套用(A)",
        "dlg.folder_opts_title": "資料夾選項",
        "dlg.folder_opts_hidden_hdr": "隱藏檔案和資料夾",
        "dlg.folder_opts_show_hidden": "顯示隱藏的檔案、資料夾及磁碟機",
        "cmd.show_nav": "瀏覽窗格",
        "cmd.show_preview": "預覽窗格",
        "cmd.show_details": "詳細資料窗格",
        "fopt.tab_general": "一般",
        "fopt.tab_view": "檢視",
        "fopt.tab_search": "搜尋",
        "fopt.search_what_group": "搜尋內容",
        "fopt.search_filenames_only": "在非索引位置中僅搜尋檔案名稱",
        "fopt.search_always_contents": "永遠搜尋檔案名稱和內容 (可能需要幾分鐘)",
        "fopt.search_how_group": "搜尋方式",
        "fopt.search_subfolders": "在搜尋方塊中輸入時包含子資料夾",
        "fopt.search_partial": "尋找部分相符項目",
        "fopt.search_natural": "使用自然語言搜尋",
        "fopt.search_nonindexed_group": "搜尋非索引位置時",
        "fopt.search_system_dirs": "包含系統目錄",
        "fopt.search_compressed": "包含壓縮檔案 (ZIP、TAR...)",
        "fopt.browse_group": "瀏覽資料夾",
        "fopt.browse_same_window": "在同一個視窗開啟每一個資料夾(M)",
        "fopt.browse_new_window": "在個別的視窗開啟每一個資料夾(W)",
        "fopt.click_group": "開啟項目的方式",
        "fopt.single_click": "按一下開啟項目 (指向時選取)(S)",
        "fopt.double_click": "按兩下開啟項目 (按一下選取)(D)",
        "fopt.nav_group": "瀏覽窗格",
        "fopt.folder_views_group": "資料夾檢視",
        "fopt.folder_views_desc": "您可以將用於此資料夾的檢視 (例如 [詳細資料] 或 [圖示]) 套用至這類的所有資料夾。",
        "fopt.apply_to_folders": "套用到資料夾(L)",
        "fopt.reset_folders": "重設資料夾(R)",
        "fopt.adv_group": "進階設定:",
        "fopt.adv_files_folders": "檔案和資料夾",
        "fopt.dont_show_hidden": "不顯示隱藏的檔案、資料夾或磁碟機",
        "fopt.hide_ext": "隱藏已知檔案類型的副檔名",
        "fopt.always_menu": "永遠顯示功能表",
        "fopt.show_status": "顯示狀態列",
        "fopt.thumb_icon": "在縮圖上顯示檔案圖示",
        "fopt.restore_defaults": "還原預設值(D)",
    },
    "ja": {
        "dlg.ok": "OK",
        "dlg.cancel": "キャンセル",
        "dlg.apply": "適用(A)",
        "dlg.folder_opts_title": "フォルダー オプション",
        "dlg.folder_opts_hidden_hdr": "ファイルとフォルダーの表示",
        "dlg.folder_opts_show_hidden": "隠しファイル、隠しフォルダー、および隠しドライブを表示する",
        "cmd.show_nav": "ナビゲーション ウィンドウ",
        "cmd.show_preview": "プレビュー ウィンドウ",
        "cmd.show_details": "詳細ウィンドウ",
        "fopt.tab_general": "全般",
        "fopt.tab_view": "表示",
        "fopt.tab_search": "検索",
        "fopt.search_what_group": "検索対象",
        "fopt.search_filenames_only": "インデックスのない場所ではファイル名のみを検索する",
        "fopt.search_always_contents": "ファイル名と内容を常に検索する (数分かかる場合があります)",
        "fopt.search_how_group": "検索方法",
        "fopt.search_subfolders": "検索ボックスに入力するときにサブフォルダーを含める",
        "fopt.search_partial": "部分一致を検索する",
        "fopt.search_natural": "自然言語検索を使用する",
        "fopt.search_nonindexed_group": "インデックスのない場所を検索するとき",
        "fopt.search_system_dirs": "システム ディレクトリを含める",
        "fopt.search_compressed": "圧縮ファイル (ZIP、TAR...) を含める",
        "fopt.browse_group": "フォルダーの参照",
        "fopt.browse_same_window": "同じウィンドウで開く(M)",
        "fopt.browse_new_window": "フォルダーを開くたびに新しいウィンドウを作る(W)",
        "fopt.click_group": "クリック方法",
        "fopt.single_click": "ポイントして選択し、シングルクリックで開く(S)",
        "fopt.double_click": "シングルクリックで選択し、ダブルクリックで開く(D)",
        "fopt.nav_group": "ナビゲーション ウィンドウ",
        "fopt.folder_views_group": "フォルダーの表示",
        "fopt.folder_views_desc": "このフォルダーに適用されている表示 (詳細やアイコンなど) を、この種類のすべてのフォルダーに適用できます。",
        "fopt.apply_to_folders": "フォルダーに適用(L)",
        "fopt.reset_folders": "フォルダーをリセット(R)",
        "fopt.adv_group": "詳細設定:",
        "fopt.adv_files_folders": "ファイルとフォルダー",
        "fopt.dont_show_hidden": "隠しファイル、隠しフォルダー、または隠しドライブを表示しない",
        "fopt.hide_ext": "登録されている拡張子は表示しない",
        "fopt.always_menu": "常にメニューを表示する",
        "fopt.show_status": "ステータス バーを表示する",
        "fopt.thumb_icon": "縮小版にファイル アイコンを表示する",
        "fopt.restore_defaults": "既定値に戻す(D)",
    },
    "ko": {
        "dlg.ok": "확인",
        "dlg.cancel": "취소",
        "dlg.apply": "적용(A)",
        "dlg.folder_opts_title": "폴더 옵션",
        "dlg.folder_opts_hidden_hdr": "숨김 파일 및 폴더",
        "dlg.folder_opts_show_hidden": "숨김 파일, 폴더 및 드라이브 표시",
        "cmd.show_nav": "탐색 창",
        "cmd.show_preview": "미리 보기 창",
        "cmd.show_details": "세부 정보 창",
        "fopt.tab_general": "일반",
        "fopt.tab_view": "보기",
        "fopt.tab_search": "검색",
        "fopt.search_what_group": "검색 대상",
        "fopt.search_filenames_only": "인덱싱되지 않은 위치에서 파일 이름만 검색",
        "fopt.search_always_contents": "항상 파일 이름 및 내용 검색(몇 분 정도 걸릴 수 있음)",
        "fopt.search_how_group": "검색 방법",
        "fopt.search_subfolders": "검색 상자에 입력할 때 하위 폴더 포함",
        "fopt.search_partial": "부분 일치 찾기",
        "fopt.search_natural": "자연어 검색 사용",
        "fopt.search_nonindexed_group": "인덱싱되지 않은 위치를 검색할 때",
        "fopt.search_system_dirs": "시스템 디렉터리 포함",
        "fopt.search_compressed": "압축 파일(ZIP, TAR...) 포함",
        "fopt.browse_group": "폴더 찾아보기",
        "fopt.browse_same_window": "같은 창에서 모든 폴더 열기(M)",
        "fopt.browse_new_window": "각각의 폴더를 별도의 창에서 열기(W)",
        "fopt.click_group": "항목 클릭 방법",
        "fopt.single_click": "한 번 클릭해서 열기 (가리켜서 선택)(S)",
        "fopt.double_click": "두 번 클릭해서 열기 (한 번 클릭해서 선택)(D)",
        "fopt.nav_group": "탐색 창",
        "fopt.folder_views_group": "폴더 보기",
        "fopt.folder_views_desc": "이 폴더에 사용 중인 보기(예: 자세히 또는 아이콘)를 이 유형의 모든 폴더에 적용할 수 있습니다.",
        "fopt.apply_to_folders": "모든 폴더에 적용(L)",
        "fopt.reset_folders": "폴더 초기화(R)",
        "fopt.adv_group": "고급 설정:",
        "fopt.adv_files_folders": "파일 및 폴더",
        "fopt.dont_show_hidden": "숨김 파일, 폴더 또는 드라이브 표시 안 함",
        "fopt.hide_ext": "알려진 파일 형식의 파일 확장명 숨기기",
        "fopt.always_menu": "항상 메뉴 표시",
        "fopt.show_status": "상태 표시줄 표시",
        "fopt.thumb_icon": "미리 보기에 파일 아이콘 표시",
        "fopt.restore_defaults": "기본값 복원(D)",
    },
}

# Folder Options styles now live in explorer.css (loaded at canonical APP_CSS_PRIORITY = 812)
_FOPT_EXTRA_CSS = ""


def _ensure_fopt_css() -> None:
    global _FOPT_CSS_LOADED
    if _FOPT_CSS_LOADED or not _HAS_GTK:
        return
    css_path = Path(__file__).resolve().parent / "explorer.css"
    ensure_fn = getattr(_a7w, "ensure_aero7_css", None)
    if callable(ensure_fn):
        ensure_fn(css_path if css_path.is_file() else None)
    load_fn = getattr(_a7w, "load_app_css", None)
    if callable(load_fn) and css_path.is_file():
        load_fn(css_path)
    _FOPT_CSS_LOADED = True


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
    """Resolve key through i18n.t() first, falling back cleanly to 5-language defaults."""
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


if _HAS_GTK:

    class Aero7FolderOptionsDialog(_BasePropertySheetDialog):
        """
        Authentic Windows 7 Dual-Tab 'Folder Options' Property Sheet ('General' / 'View').
        """

        def __init__(
            self,
            parent: Gtk.Window | None,
            state: FolderOptionsState,
            i18n: Any,
            on_apply: Callable[[FolderOptionsState], None],
            *,
            on_apply_to_folders: Callable[[], None] | None = None,
            on_reset_folders: Callable[[], None] | None = None,
        ) -> None:
            _ensure_fopt_css()
            self.i18n = i18n
            self._on_apply_cb = on_apply
            self._on_apply_to_folders_cb = on_apply_to_folders
            self._on_reset_folders_cb = on_reset_folders
            self._applied_state = clone_folder_options(state)
            self._staged_state = clone_folder_options(state)
            self._syncing_controls = False

            init_kwargs: dict[str, Any] = {
                "title": self._t("dlg.folder_opts_title"),
                "icon_name": "folder",
                "width": 444,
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

            self._btn_apply: Gtk.Button | None = None
            self._field_checks: dict[str, list[Gtk.CheckButton]] = {}
            self._rb_single_click: Gtk.CheckButton | None = None
            self._rb_double_click: Gtk.CheckButton | None = None
            self._rb_hide_hidden: Gtk.CheckButton | None = None
            self._rb_show_hidden: Gtk.CheckButton | None = None
            self._rb_same_window: Gtk.CheckButton | None = None
            self._rb_new_window: Gtk.CheckButton | None = None
            self._rb_search_names_only: Gtk.CheckButton | None = None
            self._rb_search_contents: Gtk.CheckButton | None = None

            self._setup_sheet_chrome()
            self._add_sheet_tab(self._t("fopt.tab_general"), self._build_general_tab())
            self._add_sheet_tab(self._t("fopt.tab_view"), self._build_view_tab())
            self._add_sheet_tab(self._t("fopt.tab_search"), self._build_search_tab())
            self._sync_controls_from_state()
            self._sync_footer_labels()

            self.present()

        def _t(self, key: str, **kwargs: Any) -> str:
            return _tr(self.i18n, key, **kwargs)

        def _setup_sheet_chrome(self) -> None:
            if _HAS_PROPSHEET_BASE and hasattr(self, "notebook") and hasattr(self, "add_tab"):
                self._btn_apply = getattr(self, "btn_apply", None)
                return

            self.client_box.add_css_class("aero7-win7-propsheet")
            wrap = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
            wrap.add_css_class("aero7-fopt-sheet-wrap")
            wrap.set_vexpand(True)

            self.notebook = Gtk.Notebook()
            self.notebook.add_css_class("aero7-tabs")
            self.notebook.add_css_class("aero7-propsheet-tabs")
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
            inner.add_css_class("aero7-fopt-group-inner")
            frame.set_child(inner)
            return frame, inner

        def _set_sheet_dirty(self, dirty: bool) -> None:
            if _HAS_PROPSHEET_BASE and hasattr(super(), "set_dirty"):
                super().set_dirty(dirty)
            if self._btn_apply is not None:
                self._btn_apply.set_sensitive(bool(dirty))

        def _register_field_check(self, field_name: str, chk: Gtk.CheckButton) -> None:
            self._field_checks.setdefault(field_name, []).append(chk)
            chk.connect("toggled", lambda btn, fn=field_name: self._on_bool_field_toggled(fn, btn.get_active()))

        def _build_icon_group(self, title: str, icon_name: str) -> tuple[Gtk.Widget, Gtk.Box]:
            frame, inner = self._make_sheet_groupbox(title)
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            ico = make_color_icon(icon_name, 32, "aero7-app-icon")
            ico.set_valign(Gtk.Align.START)
            ico.set_margin_top(2)
            row.append(ico)

            col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
            col.set_hexpand(True)
            row.append(col)
            inner.append(row)
            return frame, col

        def _build_general_tab(self) -> Gtk.Widget:
            t = self._t
            page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
            page.add_css_class("aero7-fopt-page")

            # 1. Browse folders GroupBox
            grp_browse, col_browse = self._build_icon_group(t("fopt.browse_group"), "folder")
            rb_same = Gtk.CheckButton(label=t("fopt.browse_same_window"))
            rb_new = Gtk.CheckButton(label=t("fopt.browse_new_window"))
            rb_new.set_group(rb_same)
            rb_same.connect("toggled", self._on_browse_mode_toggled)
            rb_new.connect("toggled", self._on_browse_mode_toggled)
            self._rb_same_window = rb_same
            self._rb_new_window = rb_new
            col_browse.append(rb_same)
            col_browse.append(rb_new)
            page.append(grp_browse)

            # 2. Click items as follows GroupBox
            grp_click, col_click = self._build_icon_group(t("fopt.click_group"), "input-mouse")
            rb_single = Gtk.CheckButton(label=t("fopt.single_click"))
            rb_double = Gtk.CheckButton(label=t("fopt.double_click"))
            rb_double.set_group(rb_single)
            rb_single.connect("toggled", self._on_click_mode_toggled)
            rb_double.connect("toggled", self._on_click_mode_toggled)
            self._rb_single_click = rb_single
            self._rb_double_click = rb_double
            col_click.append(rb_single)
            col_click.append(rb_double)
            page.append(grp_click)

            # 3. Navigation pane GroupBox
            grp_nav, col_nav = self._build_icon_group(t("fopt.nav_group"), "folder-visiting")
            for field_name, lbl_key in (
                ("show_nav_pane", "cmd.show_nav"),
                ("show_details_pane", "cmd.show_details"),
                ("show_preview_pane", "cmd.show_preview"),
            ):
                chk = Gtk.CheckButton(label=t(lbl_key))
                self._register_field_check(field_name, chk)
                col_nav.append(chk)
            page.append(grp_nav)

            # Bottom-right Restore Defaults button (matching Win7 General tab)
            spacer = Gtk.Box()
            spacer.set_vexpand(True)
            page.append(spacer)

            restore_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
            restore_row.set_halign(Gtk.Align.END)
            btn_restore = Gtk.Button(label=t("fopt.restore_defaults"))
            btn_restore.add_css_class("aero7-win7-btn")
            btn_restore.connect("clicked", lambda _b: self._on_restore_defaults())
            restore_row.append(btn_restore)
            page.append(restore_row)

            return page

        def _build_view_tab(self) -> Gtk.Widget:
            t = self._t
            page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=9)
            page.add_css_class("aero7-fopt-page")

            # 1. Top 'Folder views' GroupBox
            grp_views, col_views = self._build_icon_group(t("fopt.folder_views_group"), "folder-open")
            desc = Gtk.Label(label=t("fopt.folder_views_desc"), xalign=0.0)
            desc.add_css_class("aero7-fopt-desc")
            desc.set_wrap(True)
            desc.set_max_width_chars(42)
            col_views.append(desc)

            vbtn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            vbtn_row.set_margin_top(4)
            btn_apply_all = Gtk.Button(label=t("fopt.apply_to_folders"))
            btn_apply_all.add_css_class("aero7-win7-btn")
            btn_apply_all.connect("clicked", lambda _b: self._on_apply_to_folders_clicked())
            vbtn_row.append(btn_apply_all)

            btn_reset_folders = Gtk.Button(label=t("fopt.reset_folders"))
            btn_reset_folders.add_css_class("aero7-win7-btn")
            btn_reset_folders.connect("clicked", lambda _b: self._on_reset_folders_clicked())
            vbtn_row.append(btn_reset_folders)
            col_views.append(vbtn_row)
            page.append(grp_views)

            # 2. Classic Win7 'Advanced settings:' sunken scrollable checkbox tree
            adv_lbl = Gtk.Label(label=t("fopt.adv_group"), xalign=0.0)
            adv_lbl.add_css_class("aero7-fopt-adv-hdr")
            page.append(adv_lbl)

            tree_frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
            tree_frame.add_css_class("cp-win7-sunken-list")
            tree_frame.set_vexpand(True)

            scroll = Gtk.ScrolledWindow()
            scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
            scroll.set_min_content_height(206)
            scroll.set_vexpand(True)

            tree_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            tree_box.add_css_class("aero7-fopt-tree-box")

            hidden_radio_group: Gtk.CheckButton | None = None

            for kind, field_name, lbl_key, indent in ADVANCED_SETTINGS_SPEC:
                row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
                row.add_css_class("aero7-fopt-tree-row")
                row.set_margin_start(indent * 18)

                if kind == "branch":
                    ico = make_color_icon("folder", 16, "aero7-file-icon")
                    ico.set_valign(Gtk.Align.CENTER)
                    row.append(ico)
                    blbl = Gtk.Label(label=t(lbl_key), xalign=0.0)
                    blbl.add_css_class("aero7-fopt-branch-lbl")
                    row.append(blbl)
                elif kind == "check" and field_name is not None:
                    chk = Gtk.CheckButton(label=t(lbl_key))
                    self._register_field_check(field_name, chk)
                    row.append(chk)
                elif kind in ("radio_false", "radio_true") and field_name == "show_hidden":
                    rb = Gtk.CheckButton(label=t(lbl_key))
                    if hidden_radio_group is None:
                        hidden_radio_group = rb
                    else:
                        rb.set_group(hidden_radio_group)
                    if kind == "radio_false":
                        self._rb_hide_hidden = rb
                    else:
                        self._rb_show_hidden = rb
                    rb.connect("toggled", self._on_hidden_radio_toggled)
                    row.append(rb)

                tree_box.append(row)

            scroll.set_child(tree_box)
            tree_frame.append(scroll)
            page.append(tree_frame)

            # 3. Bottom-right 'Restore Defaults' button
            restore_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
            restore_row.set_halign(Gtk.Align.END)
            btn_restore = Gtk.Button(label=t("fopt.restore_defaults"))
            btn_restore.add_css_class("aero7-win7-btn")
            btn_restore.connect("clicked", lambda _b: self._on_restore_defaults())
            restore_row.append(btn_restore)
            page.append(restore_row)

            return page

        def _build_search_tab(self) -> Gtk.Widget:
            t = self._t
            page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
            page.add_css_class("aero7-fopt-page")

            # 1. What to search GroupBox
            grp_what, col_what = self._build_icon_group(t("fopt.search_what_group"), "system-search")
            rb_names = Gtk.CheckButton(label=t("fopt.search_filenames_only"))
            rb_both = Gtk.CheckButton(label=t("fopt.search_always_contents"))
            rb_both.set_group(rb_names)
            rb_names.connect("toggled", self._on_search_scope_toggled)
            rb_both.connect("toggled", self._on_search_scope_toggled)
            self._rb_search_names_only = rb_names
            self._rb_search_contents = rb_both
            col_what.append(rb_names)
            col_what.append(rb_both)
            page.append(grp_what)

            # 2. How to search GroupBox
            grp_how, col_how = self._build_icon_group(t("fopt.search_how_group"), "edit-find")
            for field_name, lbl_key in (
                ("search_include_subfolders", "fopt.search_subfolders"),
                ("search_partial_matches", "fopt.search_partial"),
                ("search_use_natural_language", "fopt.search_natural"),
            ):
                chk = Gtk.CheckButton(label=t(lbl_key))
                self._register_field_check(field_name, chk)
                col_how.append(chk)
            page.append(grp_how)

            # 3. When searching non-indexed locations GroupBox
            grp_non, col_non = self._build_icon_group(t("fopt.search_nonindexed_group"), "folder-saved-search")
            for field_name, lbl_key in (
                ("search_include_system_dirs", "fopt.search_system_dirs"),
                ("search_include_compressed", "fopt.search_compressed"),
            ):
                chk = Gtk.CheckButton(label=t(lbl_key))
                self._register_field_check(field_name, chk)
                col_non.append(chk)
            page.append(grp_non)

            spacer = Gtk.Box()
            spacer.set_vexpand(True)
            page.append(spacer)

            restore_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
            restore_row.set_halign(Gtk.Align.END)
            btn_restore = Gtk.Button(label=t("fopt.restore_defaults"))
            btn_restore.add_css_class("aero7-win7-btn")
            btn_restore.connect("clicked", lambda _b: self._on_restore_defaults())
            restore_row.append(btn_restore)
            page.append(restore_row)
            return page

        def _on_apply_to_folders_clicked(self) -> None:
            self.on_apply_changes()
            if self._on_apply_to_folders_cb is not None:
                self._on_apply_to_folders_cb()

        def _on_reset_folders_clicked(self) -> None:
            if self._on_reset_folders_cb is not None:
                self._on_reset_folders_cb()
            self._on_restore_defaults()

        def _sync_controls_from_state(self) -> None:
            self._syncing_controls = True
            try:
                st = self._staged_state
                for field_name, widgets in self._field_checks.items():
                    val = bool(getattr(st, field_name))
                    for w in widgets:
                        w.set_active(val)
                if self._rb_single_click is not None and self._rb_double_click is not None:
                    self._rb_single_click.set_active(bool(st.single_click_open))
                    self._rb_double_click.set_active(not bool(st.single_click_open))
                if self._rb_show_hidden is not None and self._rb_hide_hidden is not None:
                    self._rb_show_hidden.set_active(bool(st.show_hidden))
                    self._rb_hide_hidden.set_active(not bool(st.show_hidden))
                if self._rb_same_window is not None and self._rb_new_window is not None:
                    self._rb_new_window.set_active(bool(st.open_in_new_window))
                    self._rb_same_window.set_active(not bool(st.open_in_new_window))
                if self._rb_search_names_only is not None and self._rb_search_contents is not None:
                    self._rb_search_names_only.set_active(bool(st.search_filenames_only))
                    self._rb_search_contents.set_active(not bool(st.search_filenames_only))
            finally:
                self._syncing_controls = False
            self._update_dirty()

        def _on_search_scope_toggled(self, _btn: Gtk.CheckButton) -> None:
            if self._syncing_controls or self._rb_search_names_only is None:
                return
            self._staged_state.search_filenames_only = bool(self._rb_search_names_only.get_active())
            self._update_dirty()

        def _update_dirty(self) -> None:
            dirty = bool(diff_folder_options(self._applied_state, self._staged_state))
            self._set_sheet_dirty(dirty)

        def _on_bool_field_toggled(self, field_name: str, active: bool) -> None:
            if self._syncing_controls:
                return
            self._syncing_controls = True
            try:
                setattr(self._staged_state, field_name, bool(active))
                for w in self._field_checks.get(field_name, ()):
                    if w.get_active() != bool(active):
                        w.set_active(bool(active))
            finally:
                self._syncing_controls = False
            self._update_dirty()

        def _on_browse_mode_toggled(self, _btn: Gtk.CheckButton) -> None:
            if self._syncing_controls or self._rb_new_window is None:
                return
            self._staged_state.open_in_new_window = bool(self._rb_new_window.get_active())
            self._update_dirty()

        def _on_click_mode_toggled(self, _btn: Gtk.CheckButton) -> None:
            if self._syncing_controls or self._rb_single_click is None:
                return
            self._staged_state.single_click_open = bool(self._rb_single_click.get_active())
            self._update_dirty()

        def _on_hidden_radio_toggled(self, _btn: Gtk.CheckButton) -> None:
            if self._syncing_controls or self._rb_show_hidden is None:
                return
            self._staged_state.show_hidden = bool(self._rb_show_hidden.get_active())
            self._update_dirty()

        def _on_restore_defaults(self) -> None:
            self._staged_state = default_folder_options()
            self._sync_controls_from_state()

        def on_apply_changes(self) -> bool:
            """Apply staged FolderOptionsState via the caller's on_apply callback."""
            snapshot = clone_folder_options(self._staged_state)
            if self._on_apply_cb is not None:
                self._on_apply_cb(snapshot)
            self._applied_state = clone_folder_options(snapshot)
            self._set_sheet_dirty(False)
            return True

        def _on_apply(self) -> None:
            self.on_apply_changes()

        def _on_ok(self) -> None:
            if diff_folder_options(self._applied_state, self._staged_state):
                if not self.on_apply_changes():
                    return
            self.close()
