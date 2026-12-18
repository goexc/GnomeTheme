#!/usr/bin/env python3
"""
Pure-Python core helpers for Aero7 Command Prompt (`aero7-cmd` / `org.aero7.CommandPrompt`):
  - Exact Windows 7 Ultimate `cmd.exe` 16-color palette & ANSI mapping
  - Dynamic `/etc/os-release` Win7-style startup version banner (5 languages)
  - Preferences schema, validation, and atomic JSON persistence (`~/.config/aero7-cmd/prefs.json`)
  - CLI argument parser (`--cwd`, `-c`, `-e`, `--title`, `--no-banner`, `--standalone`)
  - 5-language (en, zh-CN, zh-TW, ja, ko) i18n dictionary
"""

from __future__ import annotations

import json
import os
import shlex
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Sequence

APP_ID = "org.aero7.CommandPrompt"
APP_ICON = "utilities-terminal"
DEFAULT_PREFS_PATH = Path.home() / ".config/aero7-cmd/prefs.json"

# Exact Windows 7 Ultimate SP1 Command Prompt 16-color palette (Win32 console indices 0..15)
WIN7_CMD_SWATCHES: tuple[tuple[str, str], ...] = (
    ("#000000", "Black"),
    ("#000080", "Dark Blue"),
    ("#008000", "Dark Green"),
    ("#008080", "Dark Cyan"),
    ("#800000", "Dark Red"),
    ("#800080", "Dark Magenta"),
    ("#808000", "Dark Yellow"),
    ("#C0C0C0", "Silver Gray"),
    ("#808080", "Dark Gray"),
    ("#0000FF", "Bright Blue"),
    ("#00FF00", "Bright Green"),
    ("#00FFFF", "Bright Cyan"),
    ("#FF0000", "Bright Red"),
    ("#FF00FF", "Bright Magenta"),
    ("#FFFF00", "Bright Yellow"),
    ("#FFFFFF", "Bright White"),
)

# VTE expects standard ANSI SGR order:
#   0:Black, 1:Red, 2:Green, 3:Yellow, 4:Blue, 5:Magenta, 6:Cyan, 7:White, 8..15:Bright
WIN7_VTE_ANSI_PALETTE: tuple[str, ...] = (
    "#000000",
    "#800000",
    "#008000",
    "#808000",
    "#000080",
    "#800080",
    "#008080",
    "#C0C0C0",
    "#808080",
    "#FF0000",
    "#00FF00",
    "#FFFF00",
    "#3B78FF",  # Slightly lifted bright blue so `ls --color` directory names stay crisp on pure black
    "#FF00FF",
    "#00FFFF",
    "#FFFFFF",
)

CMD_FONT_FAMILIES: tuple[str, ...] = (
    "Consolas",
    "NSimSun",
    "Noto Sans Mono CJK SC",
    "DejaVu Sans Mono",
    "Liberation Mono",
    "Monospace",
)

CMD_FONT_SIZES: tuple[int, ...] = (9, 10, 11, 12, 13, 14, 16, 18, 20, 24, 28)

CURSOR_SHAPES: tuple[str, ...] = ("underline", "ibeam", "block")

STRINGS: dict[str, dict[str, str]] = {
    "en": {
        "app.title": "Command Prompt",
        "app.title_admin": "Administrator: Command Prompt",
        "app.title_with_sub": "Command Prompt - {sub}",
        "banner.line": "{os_name} [Version {version}]",
        "menu.edit": "Edit",
        "menu.copy": "Copy",
        "menu.paste": "Paste",
        "menu.select_all": "Select All",
        "menu.find": "Find...",
        "menu.clear": "Clear Screen",
        "menu.new_window": "New Window",
        "menu.defaults": "Defaults",
        "menu.properties": "Properties",
        "find.title": "Find",
        "find.label": "Find what:",
        "find.match_case": "Match case",
        "find.dir_group": "Direction",
        "find.up": "Up",
        "find.down": "Down",
        "find.next": "Find Next",
        "find.cancel": "Cancel",
        "props.title": "Command Prompt Properties",
        "props.defaults_title": "Console Windows Properties",
        "props.tab_options": "Options",
        "props.tab_font": "Font",
        "props.tab_layout": "Layout",
        "props.tab_colors": "Colors",
        "props.cursor_group": "Cursor Size",
        "props.cursor_small": "Small (Underline)",
        "props.cursor_medium": "Medium (I-Beam)",
        "props.cursor_large": "Large (Block)",
        "props.edit_group": "Edit Options",
        "props.quick_edit": "QuickEdit Mode (Right-click Copy/Paste)",
        "props.cursor_blink": "Blinking cursor",
        "props.audible_bell": "Audible bell",
        "props.show_banner": "Show Windows 7 style version header on startup",
        "props.font_size": "Size:",
        "props.font_family": "Font:",
        "props.font_bold": "Bold fonts",
        "props.font_preview": "Selected Font Preview",
        "props.layout_buf_group": "Screen Buffer Size",
        "props.layout_scrollback": "Scrollback lines:",
        "props.layout_win_group": "Window Size",
        "props.layout_cols": "Width (columns):",
        "props.layout_rows": "Height (rows):",
        "props.colors_target_group": "Color Target",
        "props.colors_fg": "Screen Text",
        "props.colors_bg": "Screen Background",
        "props.colors_palette_group": "Windows 7 Command Prompt Palette",
        "props.colors_preview": "Selected Screen Colors",
        "props.colors_reset": "Restore Win7 Defaults",
        "props.preview_sample": "C:\\Users\\user> ls -la\nAlmaLinux bash ready.",
        "err.vte_missing": "GTK4 VTE (Vte-3.91) is required to run Aero7 Command Prompt.",
    },
    "zh-CN": {
        "app.title": "命令提示符",
        "app.title_admin": "管理员: 命令提示符",
        "app.title_with_sub": "命令提示符 - {sub}",
        "banner.line": "{os_name} [版本 {version}]",
        "menu.edit": "编辑",
        "menu.copy": "复制",
        "menu.paste": "粘贴",
        "menu.select_all": "全选",
        "menu.find": "查找...",
        "menu.clear": "清屏",
        "menu.new_window": "新建窗口",
        "menu.defaults": "默认值",
        "menu.properties": "属性",
        "find.title": "查找",
        "find.label": "查找内容:",
        "find.match_case": "区分大小写",
        "find.dir_group": "方向",
        "find.up": "向上",
        "find.down": "向下",
        "find.next": "查找下一个",
        "find.cancel": "取消",
        "props.title": "“命令提示符”属性",
        "props.defaults_title": "控制台窗口属性",
        "props.tab_options": "选项",
        "props.tab_font": "字体",
        "props.tab_layout": "布局",
        "props.tab_colors": "颜色",
        "props.cursor_group": "光标大小",
        "props.cursor_small": "小 (下划线)",
        "props.cursor_medium": "中 (竖线)",
        "props.cursor_large": "大 (方块)",
        "props.edit_group": "编辑选项",
        "props.quick_edit": "快速编辑模式 (右键复制/粘贴)",
        "props.cursor_blink": "光标闪烁",
        "props.audible_bell": "提示音",
        "props.show_banner": "启动首行显示仿 Win7 精简版本头",
        "props.font_size": "大小:",
        "props.font_family": "字体:",
        "props.font_bold": "粗体字体",
        "props.font_preview": "所选字体预览",
        "props.layout_buf_group": "屏幕缓冲区大小",
        "props.layout_scrollback": "回滚缓冲行数:",
        "props.layout_win_group": "窗口大小",
        "props.layout_cols": "宽度 (列):",
        "props.layout_rows": "高度 (行):",
        "props.colors_target_group": "颜色项",
        "props.colors_fg": "屏幕文字",
        "props.colors_bg": "屏幕背景",
        "props.colors_palette_group": "Windows 7 命令提示符调色板",
        "props.colors_preview": "所选屏幕颜色预览",
        "props.colors_reset": "恢复 Win7 默认配色",
        "props.preview_sample": "[user@host ~]$ ls -la\nAlmaLinux bash 已就绪。",
        "err.vte_missing": "运行 Aero7 命令提示符需要 GTK4 VTE (Vte-3.91) 组件。",
    },
    "zh-TW": {
        "app.title": "命令提示字元",
        "app.title_admin": "系統管理員: 命令提示字元",
        "app.title_with_sub": "命令提示字元 - {sub}",
        "banner.line": "{os_name} [版本 {version}]",
        "menu.edit": "編輯",
        "menu.copy": "複製",
        "menu.paste": "貼上",
        "menu.select_all": "全選",
        "menu.find": "尋找...",
        "menu.clear": "清除畫面",
        "menu.new_window": "新增視窗",
        "menu.defaults": "預設值",
        "menu.properties": "內容",
        "find.title": "尋找",
        "find.label": "尋找目標:",
        "find.match_case": "大小寫須相符",
        "find.dir_group": "方向",
        "find.up": "向上",
        "find.down": "向下",
        "find.next": "找下一個",
        "find.cancel": "取消",
        "props.title": "「命令提示字元」內容",
        "props.defaults_title": "主控台視窗內容",
        "props.tab_options": "選項",
        "props.tab_font": "字型",
        "props.tab_layout": "版面配置",
        "props.tab_colors": "色彩",
        "props.cursor_group": "游標大小",
        "props.cursor_small": "小 (底線)",
        "props.cursor_medium": "中 (直線)",
        "props.cursor_large": "大 (方塊)",
        "props.edit_group": "編輯選項",
        "props.quick_edit": "快速編輯模式 (右鍵複製/貼上)",
        "props.cursor_blink": "游標閃爍",
        "props.audible_bell": "提示音",
        "props.show_banner": "啟動首行顯示仿 Win7 精簡版本列",
        "props.font_size": "大小:",
        "props.font_family": "字型:",
        "props.font_bold": "粗體字型",
        "props.font_preview": "已選取字型預覽",
        "props.layout_buf_group": "螢幕緩衝區大小",
        "props.layout_scrollback": "捲動緩衝行數:",
        "props.layout_win_group": "視窗大小",
        "props.layout_cols": "寬度 (欄):",
        "props.layout_rows": "高度 (列):",
        "props.colors_target_group": "色彩項目",
        "props.colors_fg": "螢幕文字",
        "props.colors_bg": "螢幕背景",
        "props.colors_palette_group": "Windows 7 命令提示字元色盤",
        "props.colors_preview": "已選取螢幕色彩預覽",
        "props.colors_reset": "還原 Win7 預設色彩",
        "props.preview_sample": "[user@host ~]$ ls -la\nAlmaLinux bash 已就緒。",
        "err.vte_missing": "執行 Aero7 命令提示字元需要 GTK4 VTE (Vte-3.91) 元件。",
    },
    "ja": {
        "app.title": "コマンド プロンプト",
        "app.title_admin": "管理者: コマンド プロンプト",
        "app.title_with_sub": "コマンド プロンプト - {sub}",
        "banner.line": "{os_name} [バージョン {version}]",
        "menu.edit": "編集",
        "menu.copy": "コピー",
        "menu.paste": "貼り付け",
        "menu.select_all": "すべて選択",
        "menu.find": "検索...",
        "menu.clear": "画面を消去",
        "menu.new_window": "新しいウィンドウ",
        "menu.defaults": "既定値",
        "menu.properties": "プロパティ",
        "find.title": "検索",
        "find.label": "検索する文字列:",
        "find.match_case": "大文字と小文字を区別する",
        "find.dir_group": "検索する方向",
        "find.up": "上へ",
        "find.down": "下へ",
        "find.next": "次を検索",
        "find.cancel": "キャンセル",
        "props.title": "コマンド プロンプトのプロパティ",
        "props.defaults_title": "コンソール ウィンドウのプロパティ",
        "props.tab_options": "オプション",
        "props.tab_font": "フォント",
        "props.tab_layout": "レイアウト",
        "props.tab_colors": "画面の色",
        "props.cursor_group": "カーソルのサイズ",
        "props.cursor_small": "小 (下線)",
        "props.cursor_medium": "中 (縦線)",
        "props.cursor_large": "大 (ブロック)",
        "props.edit_group": "編集オプション",
        "props.quick_edit": "簡易編集モード (右クリックでコピー/貼り付け)",
        "props.cursor_blink": "カーソルを点滅する",
        "props.audible_bell": "ビープ音",
        "props.show_banner": "起動時に Win7 風バージョンヘッダーを表示",
        "props.font_size": "サイズ:",
        "props.font_family": "フォント:",
        "props.font_bold": "太字フォント",
        "props.font_preview": "選択したフォントのプレビュー",
        "props.layout_buf_group": "画面バッファーのサイズ",
        "props.layout_scrollback": "スクロールバック行数:",
        "props.layout_win_group": "ウィンドウのサイズ",
        "props.layout_cols": "幅 (列):",
        "props.layout_rows": "高さ (行):",
        "props.colors_target_group": "色の対象",
        "props.colors_fg": "画面の文字",
        "props.colors_bg": "画面の背景",
        "props.colors_palette_group": "Windows 7 コマンド プロンプト カラー",
        "props.colors_preview": "選択した画面の色",
        "props.colors_reset": "Win7 既定値に戻す",
        "props.preview_sample": "[user@host ~]$ ls -la\nAlmaLinux bash 準備完了。",
        "err.vte_missing": "Aero7 コマンド プロンプトの実行には GTK4 VTE (Vte-3.91) が必要です。",
    },
    "ko": {
        "app.title": "명령 프롬프트",
        "app.title_admin": "관리자: 명령 프롬프트",
        "app.title_with_sub": "명령 프롬프트 - {sub}",
        "banner.line": "{os_name} [버전 {version}]",
        "menu.edit": "편집",
        "menu.copy": "복사",
        "menu.paste": "붙여넣기",
        "menu.select_all": "모두 선택",
        "menu.find": "찾기...",
        "menu.clear": "화면 지우기",
        "menu.new_window": "새 창",
        "menu.defaults": "기본값",
        "menu.properties": "속성",
        "find.title": "찾기",
        "find.label": "찾을 내용:",
        "find.match_case": "대/소문자 구분",
        "find.dir_group": "방향",
        "find.up": "위로",
        "find.down": "아래로",
        "find.next": "다음 찾기",
        "find.cancel": "취소",
        "props.title": "명령 프롬프트 속성",
        "props.defaults_title": "콘솔 창 속성",
        "props.tab_options": "옵션",
        "props.tab_font": "글꼴",
        "props.tab_layout": "레이아웃",
        "props.tab_colors": "색",
        "props.cursor_group": "커서 크기",
        "props.cursor_small": "작게 (밑줄)",
        "props.cursor_medium": "보통 (세로선)",
        "props.cursor_large": "크게 (블록)",
        "props.edit_group": "편집 옵션",
        "props.quick_edit": "빠른 편집 모드 (우클릭 복사/붙여넣기)",
        "props.cursor_blink": "커서 깜박임",
        "props.audible_bell": "경고음",
        "props.show_banner": "시작 첫 줄에 Win7 스타일 버전 헤더 표시",
        "props.font_size": "크기:",
        "props.font_family": "글꼴:",
        "props.font_bold": "굵은 글꼴",
        "props.font_preview": "선택한 글꼴 미리 보기",
        "props.layout_buf_group": "화면 버퍼 크기",
        "props.layout_scrollback": "스크롤백 줄 수:",
        "props.layout_win_group": "창 크기",
        "props.layout_cols": "너비 (열):",
        "props.layout_rows": "높이 (행):",
        "props.colors_target_group": "색 대상",
        "props.colors_fg": "화면 텍스트",
        "props.colors_bg": "화면 배경",
        "props.colors_palette_group": "Windows 7 명령 프롬프트 색상표",
        "props.colors_preview": "선택한 화면 색",
        "props.colors_reset": "Win7 기본값 복원",
        "props.preview_sample": "[user@host ~]$ ls -la\nAlmaLinux bash 준비됨.",
        "err.vte_missing": "Aero7 명령 프롬프트를 실행하려면 GTK4 VTE (Vte-3.91)가 필요합니다.",
    },
}


@dataclass
class CmdPrefs:
    font_family: str = "Consolas"
    font_size: int = 12
    font_bold: bool = False
    cursor_shape: str = "underline"  # underline (Small) | ibeam (Medium) | block (Large)
    cursor_blink: bool = True
    quick_edit: bool = True
    audible_bell: bool = False
    show_banner: bool = True
    scrollback_lines: int = 9000
    cols: int = 86
    rows: int = 26
    fg_index: int = 7   # Win7 #C0C0C0 Silver Gray
    bg_index: int = 0   # Win7 #000000 Pure Black

    def normalized(self) -> "CmdPrefs":
        fam = self.font_family.strip() if isinstance(self.font_family, str) else "Consolas"
        if not fam:
            fam = "Consolas"
        shape = self.cursor_shape if self.cursor_shape in CURSOR_SHAPES else "underline"
        fg = max(0, min(15, int(self.fg_index)))
        bg = max(0, min(15, int(self.bg_index)))
        if fg == bg:
            fg = 7 if bg != 7 else 0
        return CmdPrefs(
            font_family=fam,
            font_size=max(8, min(32, int(self.font_size))),
            font_bold=bool(self.font_bold),
            cursor_shape=shape,
            cursor_blink=bool(self.cursor_blink),
            quick_edit=bool(self.quick_edit),
            audible_bell=bool(self.audible_bell),
            show_banner=bool(self.show_banner),
            scrollback_lines=max(200, min(100_000, int(self.scrollback_lines))),
            cols=max(40, min(220, int(self.cols))),
            rows=max(12, min(80, int(self.rows))),
            fg_index=fg,
            bg_index=bg,
        )

    @property
    def fg_hex(self) -> str:
        return WIN7_CMD_SWATCHES[max(0, min(15, self.fg_index))][0]

    @property
    def bg_hex(self) -> str:
        return WIN7_CMD_SWATCHES[max(0, min(15, self.bg_index))][0]

    def pango_font_string(self) -> str:
        weight = "Bold " if self.font_bold else ""
        return f"{self.font_family} {weight}{self.font_size}"


def load_cmd_prefs(path: Path = DEFAULT_PREFS_PATH) -> CmdPrefs:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return CmdPrefs()
        base = asdict(CmdPrefs())
        for k in base:
            if k in raw:
                base[k] = raw[k]
        return CmdPrefs(**base).normalized()
    except Exception:
        return CmdPrefs()


def save_cmd_prefs(prefs: CmdPrefs, path: Path = DEFAULT_PREFS_PATH) -> bool:
    clean = prefs.normalized()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(f".tmp.{os.getpid()}")
        tmp.write_text(json.dumps(asdict(clean), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(tmp, path)
        return True
    except Exception:
        return False


def parse_os_release(text: str | None = None) -> tuple[str, str]:
    """Return `(display_os_name, version_id)` parsed from `/etc/os-release`."""
    if text is None:
        try:
            text = Path("/etc/os-release").read_text(encoding="utf-8")
        except Exception:
            text = ""
    fields: dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        v = v.strip()
        if len(v) >= 2 and v[0] == v[-1] and v[0] in ("'", '"'):
            v = v[1:-1]
        fields[k.strip()] = v

    raw_name = fields.get("NAME") or fields.get("PRETTY_NAME") or "AlmaLinux"
    if "os" not in raw_name.lower():
        os_name = f"{raw_name} OS"
    else:
        os_name = raw_name
    version = fields.get("VERSION_ID") or fields.get("VERSION") or "10"
    return (os_name, version)


def build_win7_cmd_banner(lang: str = "zh-CN", os_release_text: str | None = None) -> str:
    """Build single-line Win7-style startup version header (e.g. `AlmaLinux OS [版本 10.3]`)."""
    table = STRINGS.get(lang) or STRINGS["en"]
    os_name, version = parse_os_release(os_release_text)
    return table["banner.line"].format(os_name=os_name, version=version)


@dataclass
class CmdLaunchOptions:
    cwd: str | None = None
    command_argv: list[str] | None = None
    title: str | None = None
    no_banner: bool = False


def parse_cmd_cli_args(argv: Sequence[str]) -> CmdLaunchOptions:
    """Parse CLI args compatible with Explorer, Run dialog, desktop menu, and terminal flags."""
    opts = CmdLaunchOptions()
    args = list(argv)
    i = 0
    while i < len(args):
        tok = args[i]
        if tok in ("--cwd", "--working-directory", "-d") and i + 1 < len(args):
            opts.cwd = args[i + 1]
            i += 2
        elif tok.startswith("--cwd="):
            opts.cwd = tok.split("=", 1)[1]
            i += 1
        elif tok.startswith("--working-directory="):
            opts.cwd = tok.split("=", 1)[1]
            i += 1
        elif tok == "--title" and i + 1 < len(args):
            opts.title = args[i + 1]
            i += 2
        elif tok.startswith("--title="):
            opts.title = tok.split("=", 1)[1]
            i += 1
        elif tok == "--no-banner":
            opts.no_banner = True
            i += 1
        elif tok in ("--standalone", "--new-window"):
            i += 1
        elif tok == "-c" and i + 1 < len(args):
            shell = os.environ.get("SHELL") or "/bin/bash"
            opts.command_argv = [shell, "-c", args[i + 1]]
            opts.no_banner = True
            break
        elif tok in ("-e", "--") and i + 1 < len(args):
            opts.command_argv = list(args[i + 1 :])
            opts.no_banner = True
            break
        elif not tok.startswith("-") and opts.cwd is None and Path(tok).is_dir():
            opts.cwd = tok
            i += 1
        else:
            i += 1
    return opts


def resolve_interactive_shell_argv(opts: CmdLaunchOptions) -> list[str]:
    """Return argv to spawn inside the VTE PTY (real `/bin/bash` by default)."""
    if opts.command_argv:
        return list(opts.command_argv)
    for cand in ("/bin/bash", "/usr/bin/bash", os.environ.get("SHELL", "")):
        if cand and Path(cand).is_file():
            return [cand]
    return ["/bin/sh"]


def quote_dropped_paths(paths: Sequence[str]) -> str:
    """Shell-quote dropped local paths cleanly for pasting into bash (just like Win7 cmd drag-drop)."""
    quoted = [shlex.quote(p) for p in paths if p]
    return (" ".join(quoted) + " ") if quoted else ""


def compute_cmd_window_size(prefs: CmdPrefs) -> tuple[int, int]:
    """Estimate initial logical window size (including 9px bezel + 36px titlebar + 17px scrollbar)."""
    clean = prefs.normalized()
    # Approximate Consolas/NSimSun cell metrics at 120 DPI
    cell_w = max(7.0, clean.font_size * 0.72)
    cell_h = max(14.0, clean.font_size * 1.48)
    w = int(round(clean.cols * cell_w + 18 + 18))
    h = int(round(clean.rows * cell_h + 36 + 18))
    return (max(520, min(1920, w)), max(320, min(1200, h)))


def detect_is_aero7_dwm_session(env: dict[str, str] | None = None) -> bool:
    """Return True when running inside the standalone `aero7-dwm` compositor session."""
    e = os.environ if env is None else env
    if e.get("AERO7_DWM_PORTAL_SOCK") or e.get("AERO7_DWM_SESSION"):
        return True
    for k in ("XDG_CURRENT_DESKTOP", "XDG_SESSION_DESKTOP", "DESKTOP_SESSION"):
        val = (e.get(k) or "").lower()
        if "aero7-dwm" in val or "aero7_dwm" in val:
            return True
    return False
