#!/usr/bin/env python3
"""
Aero7 Control Panel - Native Windows 7 Font Viewer (`fontview.exe`).

Implements:
  - `Aero7FontViewerWindow(Aero7AppWindow)`:
      * Classic Windows 7 Font Viewer command bar (`Print` + `Install`)
      * Pure-white header displaying Font Name, Version, Type, and File Path
      * Scrollable cascading PangoCairo specimen preview across `12, 18, 24, 36, 48, 60, 72 pt`
        rendering both Latin pangram (`The quick brown fox...`) and CJK specimen lines
      * Uninstalled `.ttf`/`.otf`/`.ttc` live preview via process-local Fontconfig registration
      * `Install` copies font into `~/.local/share/fonts/` and runs async `fc-cache -f`
      * `Print` renders the specimen sheet via `Gtk.PrintOperation`
  - Standalone CLI entrypoint: `python3 fontview_dialog.py <font_path>`
  - Pure stdlib helpers (`inspect_font_file`, `install_font_file`, `is_font_installed`,
    `SUPPORTED_FONT_EXTS`, `FONTVIEW_PT_SIZES`) testable headlessly without PyGObject.

Strictly adheres to ADR-0003: zero inline Python CSS (reuses shared priority-810/812
stylesheets at pure 9pt typography) and zero third-party pip packages.
"""

from __future__ import annotations

import ctypes
import math
import os
import shutil
import struct
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any, Callable

_DIALOGS_DIR = Path(__file__).resolve().parent
_APPS_DIR = str(_DIALOGS_DIR.parent.parent)
if _APPS_DIR not in sys.path:
    sys.path.insert(0, _APPS_DIR)

try:
    import cairo
    import gi

    gi.require_version("Gtk", "4.0")
    gi.require_version("Gdk", "4.0")
    gi.require_version("Gio", "2.0")
    gi.require_version("Pango", "1.0")
    gi.require_version("PangoCairo", "1.0")

    from gi.repository import Gdk, Gio, GLib, Gtk, Pango, PangoCairo  # noqa: E402

    _HAS_GTK = True
except Exception:  # pragma: no cover - headless unit test fallback without PyGObject
    cairo = None  # type: ignore[assignment]
    gi = None  # type: ignore[assignment]
    Gdk = Gio = GLib = Gtk = Pango = PangoCairo = None  # type: ignore[assignment]
    _HAS_GTK = False

if _HAS_GTK:
    from common.aero7_window import (  # noqa: E402
        Aero7AppWindow,
        BaseI18n,
        load_aero7_gsettings,
        snap_logical_dimension,
    )
    from controlpanel import ensure_controlpanel_css  # noqa: E402
else:  # pragma: no cover - headless pure-Python fallback

    class Aero7AppWindow:  # type: ignore[no-redef]
        pass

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

    def load_aero7_gsettings() -> Any:  # type: ignore[misc]
        return None

    def snap_logical_dimension(value: int, quantum: int = 4) -> int:  # type: ignore[misc]
        iv = int(value)
        if iv <= 0 or quantum <= 1:
            return iv
        rem = iv % quantum
        return iv if rem == 0 else (iv + (quantum - rem))

    def ensure_controlpanel_css() -> None:  # type: ignore[misc]
        return None


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

APP_ID = "org.aero7.FontViewer"
WINDOW_WIDTH = 768
WINDOW_HEIGHT = 604

SUPPORTED_FONT_EXTS: frozenset[str] = frozenset({".ttf", ".otf", ".ttc"})
FONTVIEW_PT_SIZES: tuple[int, ...] = (12, 18, 24, 36, 48, 60, 72)

USER_FONTS_DIR = Path.home() / ".local" / "share" / "fonts"
SYSTEM_FONT_DIRS: tuple[Path, ...] = (
    Path("/usr/share/fonts"),
    Path("/usr/local/share/fonts"),
)

LATIN_PANGRAM = "The quick brown fox jumps over the lazy dog. 1234567890"
CJK_SPECIMEN = "天地玄黄，宇宙洪荒。永和九年，岁在癸丑。あいうえお 가나다라"
ALPHABET_LOWER = "abcdefghijklmnopqrstuvwxyz"
ALPHABET_UPPER = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
ALPHABET_DIGITS = "1234567890.:,;'\"(!?)+-*/="


# ---------------------------------------------------------------------------
# Self-Contained 5-Language Localization (Zero Edits to cp_i18n.py)
# ---------------------------------------------------------------------------

FONTVIEW_STRINGS: dict[str, dict[str, str]] = {
    "en": {
        "win.title": "{name} ({fmt})",
        "win.title_default": "Windows Font Viewer",
        "btn.print": "Print",
        "btn.install": "Install",
        "btn.installed": "Installed",
        "btn.installing": "Installing...",
        "hdr.font_name": "Font name:",
        "hdr.version": "Version:",
        "hdr.type": "Type:",
        "hdr.file": "File:",
        "hdr.unknown": "Unknown",
        "fmt.ttf": "TrueType",
        "fmt.otf": "OpenType",
        "fmt.ttc": "TrueType Collection",
        "fmt.generic": "Font",
        "notice.installed": "Installed '{name}' to ~/.local/share/fonts/ and refreshed font cache.",
        "notice.already_installed": "This font is already installed on your system.",
        "notice.install_err": "Could not install font: {err}",
        "notice.print_err": "Printing unavailable: {err}",
        "notice.no_file": "Previewing installed font family '{name}' (no source file path).",
        "specimen.pangram": "The quick brown fox jumps over the lazy dog. 1234567890",
        "specimen.cjk": "天地玄黄，宇宙洪荒。永和九年，岁在癸丑。あいうえお 가나다라",
    },
    "zh-CN": {
        "win.title": "{name} ({fmt})",
        "win.title_default": "Windows 字体查看器",
        "btn.print": "打印(P)",
        "btn.install": "安装(I)",
        "btn.installed": "已安装",
        "btn.installing": "正在安装...",
        "hdr.font_name": "字体名称:",
        "hdr.version": "版本:",
        "hdr.type": "类型:",
        "hdr.file": "文件:",
        "hdr.unknown": "未知",
        "fmt.ttf": "TrueType",
        "fmt.otf": "OpenType",
        "fmt.ttc": "TrueType 集合",
        "fmt.generic": "字体",
        "notice.installed": "已将“{name}”安装到 ~/.local/share/fonts/ 并刷新字体缓存。",
        "notice.already_installed": "此字体已安装在您的系统中。",
        "notice.install_err": "无法安装字体：{err}",
        "notice.print_err": "无法打印：{err}",
        "notice.no_file": "正在预览系统已安装字体族“{name}”（无独立源文件路径）。",
        "specimen.pangram": "The quick brown fox jumps over the lazy dog. 1234567890",
        "specimen.cjk": "天地玄黄，宇宙洪荒。永和九年，岁在癸丑。敏捷的棕色狐狸跳过懒狗。",
    },
    "zh-TW": {
        "win.title": "{name} ({fmt})",
        "win.title_default": "Windows 字型檢視器",
        "btn.print": "列印(P)",
        "btn.install": "安裝(I)",
        "btn.installed": "已安裝",
        "btn.installing": "正在安裝...",
        "hdr.font_name": "字型名稱:",
        "hdr.version": "版本:",
        "hdr.type": "類型:",
        "hdr.file": "檔案:",
        "hdr.unknown": "未知",
        "fmt.ttf": "TrueType",
        "fmt.otf": "OpenType",
        "fmt.ttc": "TrueType 集合",
        "fmt.generic": "字型",
        "notice.installed": "已將「{name}」安裝至 ~/.local/share/fonts/ 並重新整理字型快取。",
        "notice.already_installed": "此字型已安裝於您的系統中。",
        "notice.install_err": "無法安裝字型：{err}",
        "notice.print_err": "無法列印：{err}",
        "notice.no_file": "正在預覽系統已安裝字型家族「{name}」（無獨立原始檔案路徑）。",
        "specimen.pangram": "The quick brown fox jumps over the lazy dog. 1234567890",
        "specimen.cjk": "天地玄黃，宇宙洪荒。永和九年，歲在癸丑。敏捷的棕色狐狸跳過懶狗。",
    },
    "ja": {
        "win.title": "{name} ({fmt})",
        "win.title_default": "Windows フォント ビューアー",
        "btn.print": "印刷(P)",
        "btn.install": "インストール(I)",
        "btn.installed": "インストール済み",
        "btn.installing": "インストール中...",
        "hdr.font_name": "フォント名:",
        "hdr.version": "バージョン:",
        "hdr.type": "種類:",
        "hdr.file": "ファイル:",
        "hdr.unknown": "不明",
        "fmt.ttf": "TrueType",
        "fmt.otf": "OpenType",
        "fmt.ttc": "TrueType コレクション",
        "fmt.generic": "フォント",
        "notice.installed": "'{name}' を ~/.local/share/fonts/ にインストールし、フォントキャッシュを更新しました。",
        "notice.already_installed": "このフォントは既にシステムにインストールされています。",
        "notice.install_err": "フォントをインストールできませんでした: {err}",
        "notice.print_err": "印刷できません: {err}",
        "notice.no_file": "インストール済みフォントファミリー '{name}' をプレビュー中。",
        "specimen.pangram": "The quick brown fox jumps over the lazy dog. 1234567890",
        "specimen.cjk": "いろはにほへと ちりぬるを。天地玄黄、宇宙洪荒。あいうえお漢字。",
    },
    "ko": {
        "win.title": "{name} ({fmt})",
        "win.title_default": "Windows 글꼴 뷰어",
        "btn.print": "인쇄(P)",
        "btn.install": "설치(I)",
        "btn.installed": "설치됨",
        "btn.installing": "설치 중...",
        "hdr.font_name": "글꼴 이름:",
        "hdr.version": "버전:",
        "hdr.type": "유형:",
        "hdr.file": "파일:",
        "hdr.unknown": "알 수 없음",
        "fmt.ttf": "TrueType",
        "fmt.otf": "OpenType",
        "fmt.ttc": "TrueType 모음",
        "fmt.generic": "글꼴",
        "notice.installed": "'{name}' 글꼴을 ~/.local/share/fonts/에 설치하고 글꼴 캐시를 새로 고쳤습니다.",
        "notice.already_installed": "이 글꼴은 이미 시스템에 설치되어 있습니다.",
        "notice.install_err": "글꼴을 설치할 수 없습니다: {err}",
        "notice.print_err": "인쇄할 수 없습니다: {err}",
        "notice.no_file": "설치된 글꼴 패밀리 '{name}'을(를) 미리 보고 있습니다.",
        "specimen.pangram": "The quick brown fox jumps over the lazy dog. 1234567890",
        "specimen.cjk": "다람쥐 헌 쳇바퀴에 타고파. 天地玄黃 宇宙洪荒. 가나다라마바사.",
    },
}


# ---------------------------------------------------------------------------
# Pure Stdlib Font Inspection & Installation Helpers (Headless Testable)
# ---------------------------------------------------------------------------

def _parse_sfnt_name_table(font_path: Path) -> dict[str, str]:
    """
    Pure-Python SFNT (TTF/OTF/TTC) `name` table reader extracting family (1),
    subfamily (2), full name (4), and version (5) with zero third-party deps.
    """
    result: dict[str, str] = {}
    try:
        data = font_path.read_bytes()
        if len(data) < 16:
            return result
        offset = 0
        if data[:4] == b"ttcf" and len(data) >= 16:
            num_fonts = struct.unpack(">I", data[8:12])[0]
            if num_fonts < 1:
                return result
            offset = struct.unpack(">I", data[12:16])[0]
        if offset + 12 > len(data):
            return result
        _sfnt_ver, num_tables = struct.unpack(">IH", data[offset : offset + 6])
        name_offset = 0
        name_length = 0
        tbl_pos = offset + 12
        for _ in range(min(num_tables, 128)):
            if tbl_pos + 16 > len(data):
                break
            tag = data[tbl_pos : tbl_pos + 4]
            if tag == b"name":
                name_offset, name_length = struct.unpack(">II", data[tbl_pos + 8 : tbl_pos + 16])
                break
            tbl_pos += 16
        if not name_offset or name_offset + 6 > len(data):
            return result

        _fmt, count, str_off = struct.unpack(">HHH", data[name_offset : name_offset + 6])
        storage_base = name_offset + str_off
        rec_pos = name_offset + 6
        best_rank: dict[int, int] = {}
        wanted = {1: "family", 2: "style", 4: "fullname", 5: "version"}

        for _ in range(min(count, 512)):
            if rec_pos + 12 > len(data):
                break
            plat_id, enc_id, lang_id, name_id, length, off = struct.unpack(
                ">HHHHHH", data[rec_pos : rec_pos + 12]
            )
            rec_pos += 12
            if name_id not in wanted or length <= 0:
                continue
            start = storage_base + off
            end = start + length
            if end > len(data) or end > name_offset + name_length:
                continue
            raw = data[start:end]
            decoded = ""
            rank = 0
            if plat_id == 3 and enc_id in (1, 10):
                try:
                    decoded = raw.decode("utf-16-be", errors="ignore").strip("\x00 ").strip()
                    rank = 3 if lang_id == 0x0409 else 2
                except Exception:
                    continue
            elif plat_id == 0:
                try:
                    decoded = raw.decode("utf-16-be", errors="ignore").strip("\x00 ").strip()
                    rank = 2
                except Exception:
                    continue
            elif plat_id == 1 and enc_id == 0:
                try:
                    decoded = raw.decode("latin-1", errors="ignore").strip("\x00 ").strip()
                    rank = 1
                except Exception:
                    continue
            if decoded and rank > best_rank.get(name_id, -1):
                best_rank[name_id] = rank
                result[wanted[name_id]] = decoded
    except Exception:
        return result
    return result


def inspect_font_file(
    font_path: Path | str | None,
    fallback_family: str = "",
) -> dict[str, str]:
    """Inspect a font file via `fc-query` (with pure-Python SFNT fallback)."""
    p = Path(font_path).expanduser() if font_path else None
    ext = p.suffix.lower() if p is not None else ""
    fmt_key = {
        ".ttf": "fmt.ttf",
        ".otf": "fmt.otf",
        ".ttc": "fmt.ttc",
    }.get(ext, "fmt.generic")

    meta: dict[str, str] = {
        "family": fallback_family.strip() or (p.stem if p is not None else "Sans"),
        "fullname": fallback_family.strip() or (p.stem if p is not None else "Sans"),
        "style": "Regular",
        "version": "",
        "format_key": fmt_key,
        "format_raw": "",
        "path": str(p) if p is not None else "",
    }

    if p is None or not p.is_file():
        return meta

    # 1. Try Fontconfig `fc-query` on Linux
    if shutil.which("fc-query"):
        try:
            proc = subprocess.run(
                [
                    "fc-query",
                    "--format=%{family}\t%{fullname}\t%{style}\t%{fontversion}\t%{fontformat}\n",
                    str(p),
                ],
                capture_output=True,
                text=True,
                timeout=4,
                check=False,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                first_line = proc.stdout.splitlines()[0]
                parts = first_line.split("\t")
                fam = parts[0].split(",")[0].strip() if len(parts) > 0 and parts[0].strip() else ""
                full = parts[1].split(",")[0].strip() if len(parts) > 1 and parts[1].strip() else ""
                sty = parts[2].split(",")[0].strip() if len(parts) > 2 and parts[2].strip() else ""
                fver_raw = parts[3].strip() if len(parts) > 3 else ""
                ffmt = parts[4].strip() if len(parts) > 4 else ""
                if fam:
                    meta["family"] = fam
                if full:
                    meta["fullname"] = full
                elif fam:
                    meta["fullname"] = fam
                if sty:
                    meta["style"] = sty
                if fver_raw.isdigit():
                    fv = int(fver_raw)
                    if fv > 0:
                        major = fv >> 16
                        minor = int(round(((fv & 0xFFFF) / 65536.0) * 1000))
                        meta["version"] = f"Version {major}.{minor:03d}"
                if ffmt:
                    meta["format_raw"] = ffmt
        except Exception:
            pass

    # 2. Enrich / fallback via pure-Python SFNT `name` table reader
    sfnt = _parse_sfnt_name_table(p)
    if sfnt.get("family") and (not meta["family"] or meta["family"] == p.stem):
        meta["family"] = sfnt["family"]
    if sfnt.get("fullname") and (not meta["fullname"] or meta["fullname"] == p.stem):
        meta["fullname"] = sfnt["fullname"]
    if sfnt.get("style") and meta["style"] == "Regular":
        meta["style"] = sfnt["style"]
    if sfnt.get("version"):
        meta["version"] = sfnt["version"]

    return meta


def is_font_installed(
    font_path: Path | str | None,
    user_fonts_dir: Path | None = None,
) -> bool:
    """Return True if the font file already resides in system or user font directories."""
    if not font_path:
        return True
    p = Path(font_path).expanduser()
    try:
        resolved = p.resolve()
    except Exception:
        resolved = p
    u_dir = (user_fonts_dir if user_fonts_dir is not None else USER_FONTS_DIR).expanduser()
    for d in (u_dir, *SYSTEM_FONT_DIRS):
        try:
            d_res = d.resolve()
            if resolved == d_res or d_res in resolved.parents:
                return True
        except Exception:
            continue
    try:
        if (u_dir / p.name).is_file():
            return True
    except Exception:
        pass
    return False


def install_font_file(
    src_path: Path | str,
    dest_dir: Path | None = None,
) -> tuple[bool, Path | None, str]:
    """
    Copy a `.ttf`, `.otf`, or `.ttc` font file into `~/.local/share/fonts/` (or `dest_dir`).
    Returns `(ok, dest_path, error_message)`.
    """
    src = Path(src_path).expanduser()
    if not src.is_file():
        return False, None, f"File not found: {src}"
    if src.suffix.lower() not in SUPPORTED_FONT_EXTS:
        return False, None, f"Unsupported font extension: {src.suffix or '(none)'}"

    target_dir = (dest_dir if dest_dir is not None else USER_FONTS_DIR).expanduser()
    try:
        target_dir.mkdir(parents=True, exist_ok=True)
        dst = target_dir / src.name
        if src.resolve() != dst.resolve():
            shutil.copy2(src, dst)
        return True, dst, ""
    except Exception as exc:
        return False, None, str(exc)


def run_fc_cache_async(on_done: Callable[[bool, str], None] | None = None) -> None:
    """Run `fc-cache -f` on a background thread and report completion on the GLib main loop."""

    def _worker() -> None:
        ok = True
        err = ""
        if shutil.which("fc-cache"):
            try:
                proc = subprocess.run(
                    ["fc-cache", "-f"],
                    capture_output=True,
                    text=True,
                    timeout=20,
                    check=False,
                )
                if proc.returncode != 0:
                    ok = False
                    err = (proc.stderr or proc.stdout or f"exit {proc.returncode}").strip()
            except Exception as exc:
                ok = False
                err = str(exc)
        if callable(on_done):
            if _HAS_GTK and GLib is not None:
                GLib.idle_add(lambda: (on_done(ok, err), False)[1])
            else:
                on_done(ok, err)

    threading.Thread(target=_worker, daemon=True).start()


def _register_app_font_for_preview(font_path: Path | None) -> bool:
    """Temporarily register an uninstalled font file with Fontconfig for PangoCairo preview."""
    if font_path is None or not font_path.is_file():
        return False
    if sys.platform == "win32":
        return False
    try:
        libfc = ctypes.CDLL("libfontconfig.so.1")
        add_file = libfc.FcConfigAppFontAddFile
        add_file.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
        add_file.restype = ctypes.c_int
        return bool(add_file(None, os.fsencode(str(font_path.resolve()))))
    except Exception:
        return False


def _render_specimen_to_cairo(
    cr: Any,
    width: float,
    meta: dict[str, str],
    pangram: str,
    cjk_specimen: str,
    header_labels: dict[str, str],
    *,
    include_header: bool = False,
) -> float:
    """
    Draw the cascading 12/18/24/36/48/60/72pt font specimen onto a Cairo context.
    Returns total content height consumed (used for both screen canvas & printing).
    """
    family = meta.get("family") or "Sans"
    y = 14.0
    left_margin = 16.0
    text_area_w = max(120.0, width - left_margin * 2.0)

    def _draw_text_line(
        text: str,
        fam: str,
        pt: float,
        x: float,
        yy: float,
        max_w: float,
        rgb: tuple[float, float, float],
        *,
        weight: Any = None,
        single_line: bool = True,
    ) -> float:
        layout = PangoCairo.create_layout(cr)
        desc = Pango.FontDescription.new()
        desc.set_family(fam)
        desc.set_size(int(pt * Pango.SCALE))
        if weight is not None:
            desc.set_weight(weight)
        layout.set_font_description(desc)
        layout.set_width(int(max(60.0, max_w) * Pango.SCALE))
        if single_line:
            layout.set_single_paragraph_mode(True)
            layout.set_ellipsize(Pango.EllipsizeMode.END)
        layout.set_text(text, -1)
        _, logical = layout.get_pixel_extents()
        cr.set_source_rgb(*rgb)
        cr.move_to(x, yy)
        PangoCairo.show_layout(cr, layout)
        return float(max(int(pt * 1.28), logical.height))

    if include_header:
        h = _draw_text_line(
            f"{header_labels['font_name']} {meta.get('fullname') or family}",
            "Sans",
            10.5,
            left_margin,
            y,
            text_area_w,
            (0.06, 0.14, 0.28),
            weight=Pango.Weight.SEMIBOLD,
        )
        y += h + 3.0
        if meta.get("version"):
            h = _draw_text_line(
                f"{header_labels['version']} {meta['version']}",
                "Sans",
                9.0,
                left_margin,
                y,
                text_area_w,
                (0.24, 0.30, 0.38),
            )
            y += h + 3.0
        if meta.get("path"):
            h = _draw_text_line(
                f"{header_labels['file']} {meta['path']}",
                "Sans",
                8.5,
                left_margin,
                y,
                text_area_w,
                (0.32, 0.40, 0.50),
            )
            y += h + 8.0
        cr.set_source_rgb(0.75, 0.80, 0.86)
        cr.set_line_width(1.0)
        cr.move_to(left_margin, math.floor(y) + 0.5)
        cr.line_to(width - left_margin, math.floor(y) + 0.5)
        cr.stroke()
        y += 10.0

    # Alphabet & digits specimen block (classic fontview.exe header lines)
    for line_txt in (ALPHABET_LOWER, ALPHABET_UPPER, ALPHABET_DIGITS):
        lh = _draw_text_line(line_txt, family, 14.0, left_margin, y, text_area_w, (0.06, 0.09, 0.14))
        y += lh + 2.0

    y += 6.0
    cr.set_source_rgb(0.82, 0.87, 0.92)
    cr.set_line_width(1.0)
    cr.move_to(left_margin, math.floor(y) + 0.5)
    cr.line_to(width - left_margin, math.floor(y) + 0.5)
    cr.stroke()
    y += 10.0

    # Cascading 12 / 18 / 24 / 36 / 48 / 60 / 72 pt specimen rows (Latin + CJK)
    col_x = left_margin + 38.0
    col_w = max(100.0, width - col_x - left_margin)
    for pt in FONTVIEW_PT_SIZES:
        _draw_text_line(
            str(pt),
            "Monospace",
            8.5,
            left_margin,
            y + max(2.0, pt * 0.22),
            34.0,
            (0.36, 0.45, 0.56),
        )
        h_lat = _draw_text_line(pangram, family, float(pt), col_x, y, col_w, (0.05, 0.08, 0.12))
        y += h_lat + 2.0
        h_cjk = _draw_text_line(cjk_specimen, family, float(pt), col_x, y, col_w, (0.12, 0.18, 0.26))
        y += h_cjk + 8.0

        cr.set_source_rgba(0.82, 0.87, 0.92, 0.55)
        cr.set_line_width(1.0)
        cr.move_to(left_margin, math.floor(y - 3.0) + 0.5)
        cr.line_to(width - left_margin, math.floor(y - 3.0) + 0.5)
        cr.stroke()

    return y + 16.0


# ---------------------------------------------------------------------------
# Classic Windows 7 Font Viewer Window (`fontview.exe`)
# ---------------------------------------------------------------------------

class Aero7FontViewerWindow(Aero7AppWindow):
    """
    1:1 Windows 7 Ultimate Font Viewer (`fontview.exe`) inheriting shared `Aero7AppWindow`:
      - Top ice-blue command bar (`Print` + `Install`)
      - Pure-white metadata header (Font name, Version, Type, File path)
      - Scrollable 12/18/24/36/48/60/72 pt cascading Latin + CJK PangoCairo specimen sheet
    """

    def __init__(
        self,
        app: Any = None,
        font_path: Path | str | None = None,
        font_family: str | None = None,
        settings: Any | None = None,
        on_installed: Callable[[], None] | None = None,
    ) -> None:
        ensure_controlpanel_css()
        self._font_path: Path | None = Path(font_path).expanduser() if font_path else None
        self._on_installed = on_installed
        self._destroyed = False

        if self._font_path is not None and self._font_path.is_file():
            _register_app_font_for_preview(self._font_path)

        self._meta = inspect_font_file(self._font_path, fallback_family=font_family or "")
        resolved_gs = settings if settings is not None else (load_aero7_gsettings() if _HAS_GTK else None)
        self.i18n = BaseI18n(FONTVIEW_STRINGS, resolved_gs)
        t = self.i18n.t

        fmt_label = self._meta.get("format_raw") or t(self._meta.get("format_key", "fmt.generic"))
        title_str = t("win.title", name=self._meta["fullname"], fmt=fmt_label)

        super().__init__(
            app,
            title=title_str,
            icon_name="aero7-cp-fonts",
            width=snap_logical_dimension(WINDOW_WIDTH, 4),
            height=snap_logical_dimension(WINDOW_HEIGHT, 4),
            show_min=True,
            show_max=True,
            white_client=True,
        )
        self.add_css_class("aero7-fontview-window")
        self.set_size_request(520, 420)

        self._build_ui(fmt_label)
        self._install_shortcuts()
        self.connect("destroy", self._on_win_destroy)

    def _build_ui(self, fmt_label: str) -> None:
        t = self.i18n.t
        root = self.client_box

        # 1. Classic Win7 Font Viewer Top Command Bar (Print | Install)
        cmdbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        cmdbar.add_css_class("cp-win7-cmdbar")
        cmdbar.set_hexpand(True)

        self._btn_print = Gtk.Button(label=t("btn.print"))
        self._btn_print.add_css_class("aero7-win7-btn")
        self._btn_print.add_css_class("cp-b2-compact-btn")
        self._btn_print.connect("clicked", self._on_print_clicked)
        cmdbar.append(self._btn_print)

        already_inst = is_font_installed(self._font_path)
        can_install = (
            self._font_path is not None
            and self._font_path.is_file()
            and self._font_path.suffix.lower() in SUPPORTED_FONT_EXTS
            and not already_inst
        )
        self._btn_install = Gtk.Button(label=t("btn.installed") if already_inst else t("btn.install"))
        self._btn_install.add_css_class("aero7-win7-btn")
        self._btn_install.add_css_class("cp-b2-compact-btn")
        self._btn_install.set_sensitive(can_install)
        if already_inst:
            self._btn_install.set_tooltip_text(t("notice.already_installed"))
        self._btn_install.connect("clicked", self._on_install_clicked)
        cmdbar.append(self._btn_install)

        root.append(cmdbar)

        # Optional transient status notice bar
        self._notice_lbl = Gtk.Label(label="", xalign=0.0)
        self._notice_lbl.add_css_class("cp-notice-bar")
        self._notice_lbl.set_wrap(True)
        self._notice_lbl.set_visible(False)
        root.append(self._notice_lbl)

        if self._font_path is None or not self._font_path.is_file():
            self._show_notice(t("notice.no_file", name=self._meta["family"]))

        # 2. Pure-White Metadata Header Block (Font name, Version, Type, File)
        hdr = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        hdr.set_margin_top(10)
        hdr.set_margin_bottom(8)
        hdr.set_margin_start(16)
        hdr.set_margin_end(16)

        def _meta_row(key_str: str, val_str: str, strong: bool = False) -> None:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            kl = Gtk.Label(label=key_str, xalign=0.0)
            kl.add_css_class("cp-field-key")
            kl.set_size_request(92, -1)
            row.append(kl)
            vl = Gtk.Label(label=val_str or t("hdr.unknown"), xalign=0.0)
            vl.add_css_class("cp-field-val-strong" if strong else "cp-field-val")
            vl.set_selectable(True)
            vl.set_hexpand(True)
            vl.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
            row.append(vl)
            hdr.append(row)

        _meta_row(t("hdr.font_name"), self._meta["fullname"], strong=True)
        _meta_row(t("hdr.version"), self._meta.get("version") or t("hdr.unknown"))
        _meta_row(t("hdr.type"), fmt_label)
        if self._meta.get("path"):
            _meta_row(t("hdr.file"), self._meta["path"])
        root.append(hdr)

        sep = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
        sep.add_css_class("hw-win7-hrule")
        root.append(sep)

        # 3. Scrollable Cascading 12/18/24/36/48/60/72pt Specimen Canvas
        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        sw.set_hexpand(True)
        sw.set_vexpand(True)

        self._specimen_da = Gtk.DrawingArea()
        self._specimen_da.add_css_class("cp-font-canvas")
        self._specimen_da.set_hexpand(True)
        self._specimen_da.set_content_width(720)
        self._specimen_da.set_content_height(1060)
        self._specimen_da.set_draw_func(self._draw_specimen)
        sw.set_child(self._specimen_da)
        root.append(sw)

    def _show_notice(self, message: str) -> None:
        self._notice_lbl.set_text(message)
        self._notice_lbl.set_visible(bool(message))

    def _header_labels_dict(self) -> dict[str, str]:
        t = self.i18n.t
        return {
            "font_name": t("hdr.font_name"),
            "version": t("hdr.version"),
            "file": t("hdr.file"),
        }

    def _draw_specimen(self, area: Any, cr: Any, w: int, h: int) -> None:
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.rectangle(0, 0, w, h)
        cr.fill()
        total_h = _render_specimen_to_cairo(
            cr,
            float(w),
            self._meta,
            self.i18n.t("specimen.pangram"),
            self.i18n.t("specimen.cjk"),
            self._header_labels_dict(),
            include_header=False,
        )
        req_h = max(620, int(math.ceil(total_h)))
        if abs(req_h - area.get_content_height()) > 24:
            GLib.idle_add(lambda hh=req_h: (area.set_content_height(hh), False)[1])

    def _on_install_clicked(self, *_args: Any) -> None:
        t = self.i18n.t
        if self._font_path is None:
            return
        self._btn_install.set_sensitive(False)
        self._btn_install.set_label(t("btn.installing"))

        ok, dst, err = install_font_file(self._font_path)
        if not ok or dst is None:
            self._btn_install.set_label(t("btn.install"))
            self._btn_install.set_sensitive(True)
            self._show_notice(t("notice.install_err", err=err))
            return

        def _after_cache(cache_ok: bool, cache_err: str) -> None:
            if self._destroyed:
                return
            self._btn_install.set_label(t("btn.installed"))
            self._btn_install.set_sensitive(False)
            if cache_ok:
                self._show_notice(t("notice.installed", name=self._meta["fullname"]))
            else:
                self._show_notice(t("notice.install_err", err=cache_err))
            if callable(self._on_installed):
                try:
                    self._on_installed()
                except Exception:
                    pass

        run_fc_cache_async(_after_cache)

    def _on_print_clicked(self, *_args: Any) -> None:
        t = self.i18n.t
        try:
            op = Gtk.PrintOperation()
            op.set_n_pages(1)
            op.set_job_name(self._meta["fullname"])

            def _on_draw_page(_op: Any, ctx: Any, _page_nr: int) -> None:
                cr = ctx.get_cairo_context()
                pw = float(ctx.get_width())
                _render_specimen_to_cairo(
                    cr,
                    pw,
                    self._meta,
                    t("specimen.pangram"),
                    t("specimen.cjk"),
                    self._header_labels_dict(),
                    include_header=True,
                )

            op.connect("draw-page", _on_draw_page)
            op.run(Gtk.PrintOperationAction.PRINT_DIALOG, self)
        except Exception as exc:
            self._show_notice(t("notice.print_err", err=str(exc)))

    def _install_shortcuts(self) -> None:
        ctrl = Gtk.EventControllerKey()

        def _on_key(_c: Any, keyval: int, _kc: int, state: Any) -> bool:
            if keyval == Gdk.KEY_Escape:
                self.close()
                return True
            if bool(state & Gdk.ModifierType.CONTROL_MASK) and keyval in (Gdk.KEY_p, Gdk.KEY_P):
                self._on_print_clicked()
                return True
            return False

        ctrl.connect("key-pressed", _on_key)
        self.add_controller(ctrl)

    def _on_win_destroy(self, *_args: Any) -> None:
        self._destroyed = True


def open_font_viewer_window(
    parent_win: Any = None,
    font_path: Path | str | None = None,
    font_family: str | None = None,
    on_installed: Callable[[], None] | None = None,
) -> Aero7FontViewerWindow:
    """Open a Windows 7 Font Viewer window for the given font file path or family name."""
    ensure_controlpanel_css()
    app = parent_win.get_application() if (parent_win is not None and hasattr(parent_win, "get_application")) else None
    gs = getattr(parent_win, "gsettings", None) if parent_win is not None else None
    viewer = Aero7FontViewerWindow(
        app=app,
        font_path=font_path,
        font_family=font_family,
        settings=gs,
        on_installed=on_installed,
    )
    if parent_win is not None and hasattr(parent_win, "_font_viewer_wins"):
        parent_win._font_viewer_wins.append(viewer)

        def _drop_ref(*_a: Any) -> None:
            try:
                parent_win._font_viewer_wins.remove(viewer)
            except Exception:
                pass

        viewer.connect("destroy", _drop_ref)
    viewer.present()
    return viewer


# ---------------------------------------------------------------------------
# Standalone CLI Execution (`python3 fontview_dialog.py <font_path>`)
# ---------------------------------------------------------------------------

if _HAS_GTK:

    class _Aero7FontViewerApp(Gtk.Application):
        def __init__(self) -> None:
            super().__init__(
                application_id=APP_ID,
                flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE,
            )

        def do_activate(self) -> None:
            win = Aero7FontViewerWindow(self)
            win.present()

        def do_command_line(self, command_line: Any) -> int:
            argv = command_line.get_arguments()[1:]
            font_path: str | None = None
            font_family: str | None = None
            i = 0
            while i < len(argv):
                arg = argv[i].strip()
                if arg.startswith("--family="):
                    font_family = arg.split("=", 1)[1].strip()
                elif arg == "--family" and i + 1 < len(argv):
                    i += 1
                    font_family = argv[i].strip()
                elif not arg.startswith("-") and font_path is None:
                    font_path = arg
                i += 1
            win = Aero7FontViewerWindow(self, font_path=font_path, font_family=font_family)
            win.present()
            return 0


def main(argv: list[str] | None = None) -> int:
    if not _HAS_GTK:
        sys.stderr.write("Aero7 Font Viewer requires PyGObject GTK 4.0 and PangoCairo.\n")
        return 1
    app = _Aero7FontViewerApp()
    return int(app.run(sys.argv if argv is None else argv))


if __name__ == "__main__":
    raise SystemExit(main())
