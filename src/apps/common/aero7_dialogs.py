#!/usr/bin/env python3
"""
Aero7 Glass - Authentic Windows 7 Native GTK4 Dialog Primitives

Provides reusable Windows 7 Ultimate comctl32 / winver dialog classes built on
Aero7DialogWindow with zero inline Python CSS and full 5-language (en, zh-CN,
zh-TW, ja, ko) GSettings-synced localization:
  - Aero7TaskDialog: Win7 comctl32 TaskDialog supporting main instruction
    (#003399 12pt heading), body content, semantic icons (info/warning/error/
    shield/question), green-arrow Command Link buttons (.aero7-command-link),
    expandable details section ("▾ See details" / "▴ Hide details"),
    verification checkbox ("Do not show this again"), optional radio choices,
    embedded progress bar (normal/paused/error/marquee), footer icon + text,
    and standard button strip (OK / Cancel / Yes / No / Retry / Close).
  - Aero7AboutWindowsDialog & show_about_windows_dialog(): Classic ~520x412
    Win7 About Windows (winver) modal featuring a Cairo-rendered 86px Aurora /
    Crystal Aero7 brand banner, etched divider, OS / Kernel / Desktop / Aero7
    Glass Suite details, clean-room GPLv3 notice & user license block, and
    right-aligned OK button (Enter / Esc closes).
"""

from __future__ import annotations

import getpass
import json
import math
import os
import platform
import socket
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Callable, Sequence

try:
    import cairo
except Exception:  # pragma: no cover - headless environments without pycairo
    cairo = None  # type: ignore[assignment]

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gio", "2.0")

from gi.repository import Gdk, Gio, GLib, Gtk, Pango  # noqa: E402

try:
    gi.require_version("PangoCairo", "1.0")
    from gi.repository import PangoCairo  # noqa: E402
except Exception:  # pragma: no cover - headless test stubs without PangoCairo
    PangoCairo = None  # type: ignore[assignment]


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


_a7w = _import_aero7_window()
Aero7DialogWindow = _a7w.Aero7DialogWindow
BaseI18n = _a7w.BaseI18n
load_aero7_gsettings = _a7w.load_aero7_gsettings
make_color_icon = _a7w.make_color_icon
normalize_lang = _a7w.normalize_lang
snap_logical_dimension = _a7w.snap_logical_dimension


# ---------------------------------------------------------------------------
# Standard TaskDialog Response IDs & Icon Aliases
# ---------------------------------------------------------------------------

RESPONSE_OK = "ok"
RESPONSE_CANCEL = "cancel"
RESPONSE_YES = "yes"
RESPONSE_NO = "no"
RESPONSE_RETRY = "retry"
RESPONSE_CLOSE = "close"

TASKDIALOG_ICON_MAP: dict[str, tuple[str, str | None]] = {
    "info": ("dialog-information", None),
    "information": ("dialog-information", None),
    "warning": ("dialog-warning", None),
    "error": ("dialog-error", None),
    "shield": ("security-high", "dialog-password"),
    "uac": ("security-high", "dialog-password"),
    "question": ("dialog-question", "dialog-information"),
}

PROGRESS_STATES: tuple[str, ...] = ("normal", "paused", "error", "marquee")

WINVER_BANNER_HEIGHT = 86
WINVER_DEFAULT_WIDTH = 520
WINVER_DEFAULT_HEIGHT = 410


def find_common_ui_asset(*rel_parts: str, extra_dirs: Sequence[Path] | None = None) -> Path | None:
    """
    Locate an optional local BYOA Win7 UI PNG asset (ADR-0005) under installed
    `apps/common/assets/` (or sibling app `assets/` / dev `local-assets/ui/`).
    Returns None cleanly when absent (e.g. clean-room CI `--no-byoa` builds).
    """
    here = Path(__file__).resolve()
    rel = Path(*rel_parts)
    candidates: list[Path] = []
    if extra_dirs:
        for d in extra_dirs:
            candidates.append(Path(d) / rel)
    candidates.extend(
        [
            here.parent / "assets" / rel,
            Path.home() / ".local" / "share" / "aero7-apps" / "common" / "assets" / rel,
        ]
    )
    if len(rel_parts) >= 2 and rel_parts[0] == "branding":
        candidates.append(here.parent.parent / "shutdown" / "assets" / rel_parts[-1])
        candidates.append(here.parent.parent / "shutdown" / "assets" / rel)
        candidates.append(Path.home() / ".local" / "share" / "aero7-apps" / "shutdown" / "assets" / rel_parts[-1])
    if len(rel_parts) >= 2 and rel_parts[0] == "controlpanel":
        candidates.append(here.parent.parent / "controlpanel" / "assets" / rel_parts[-1])
        candidates.append(Path.home() / ".local" / "share" / "aero7-apps" / "controlpanel" / "assets" / rel_parts[-1])
    # Dev checkout fallback (src/apps/common -> repo/local-assets/ui)
    for up in (2, 3):
        if len(here.parents) > up:
            candidates.append(here.parents[up] / "local-assets" / "ui" / rel)
    for cand in candidates:
        try:
            if cand.is_file():
                return cand
        except OSError:
            continue
    return None


def _make_taskdialog_icon_widget(
    icon_spec: str | None,
    pixel_size: int = 36,
    css_class: str = "aero7-app-icon",
) -> Gtk.Widget | None:
    """
    Build a TaskDialog icon widget, preferring local BYOA Win7 original sprites
    (`controlpanel/uac-shield.png` for shield/uac, `controlpanel/info-badge.png` for info)
    and falling back seamlessly to `make_color_icon()`.
    """
    resolved_icon, icon_fallback = resolve_taskdialog_icon(icon_spec)
    if not resolved_icon:
        return None

    low = (icon_spec or "").strip().lower()
    asset_path: Path | None = None
    if low in ("shield", "uac") or resolved_icon == "security-high":
        asset_path = find_common_ui_asset("controlpanel", "uac-shield.png")
    elif low in ("info", "information") or resolved_icon == "dialog-information":
        asset_path = find_common_ui_asset("controlpanel", "info-badge.png")

    if asset_path is not None:
        try:
            if hasattr(Gtk, "Picture") and hasattr(Gtk.Picture, "new_for_filename"):
                pic = Gtk.Picture.new_for_filename(str(asset_path))
                pic.set_size_request(pixel_size, pixel_size)
                if hasattr(pic, "set_can_shrink"):
                    pic.set_can_shrink(True)
                if hasattr(pic, "set_content_fit") and hasattr(Gtk, "ContentFit"):
                    pic.set_content_fit(Gtk.ContentFit.CONTAIN)
                pic.add_css_class(css_class)
                return pic
            img = Gtk.Image.new_from_file(str(asset_path))
            img.set_pixel_size(pixel_size)
            img.add_css_class(css_class)
            return img
        except Exception:
            pass

    return make_color_icon(resolved_icon, pixel_size, css_class, fallback=icon_fallback)


def _load_winver_banner_surface() -> Any | None:
    """Load local BYOA Win7 `winver-banner.png` / `shutdown-banner.png` as a Cairo surface."""
    if cairo is None or not hasattr(cairo, "ImageSurface"):
        return None
    for rel in (
        ("branding", "winver-banner.png"),
        ("branding", "winver-banner-150.png"),
        ("branding", "shutdown-banner.png"),
    ):
        path = find_common_ui_asset(*rel)
        if path is None:
            continue
        try:
            surf = cairo.ImageSurface.create_from_png(str(path))
            if surf.get_width() > 0 and surf.get_height() > 0:
                return surf
        except Exception:
            continue
    return None


# ---------------------------------------------------------------------------
# 5-Language Localization (en, zh-CN, zh-TW, ja, ko — 100% Key Parity)
# ---------------------------------------------------------------------------

DIALOG_STRINGS: dict[str, dict[str, str]] = {
    "en": {
        "btn.ok": "OK",
        "btn.cancel": "Cancel",
        "btn.yes": "Yes",
        "btn.no": "No",
        "btn.retry": "Retry",
        "btn.close": "Close",
        "td.see_details": "▾ See details",
        "td.hide_details": "▴ Hide details",
        "td.dont_show_again": "Do not show this again",
        "winver.title": "About Windows",
        "winver.banner.brand": "Aero7",
        "winver.banner.suite": "Glass",
        "winver.banner.edition": "Ultimate Edition",
        "winver.product": "Aero7 Glass Suite for GNOME",
        "winver.version_line": "Version {suite_version} (Build {kernel})",
        "winver.os_line": "Operating System: {os_name}",
        "winver.desktop_line": "Desktop Environment: {desktop}",
        "winver.notice": (
            "Aero7 Glass Suite is clean-room open-source desktop software licensed under "
            "the GNU General Public License v3 (GPLv3). All default stylesheets, shaders, "
            "artwork, and native GTK4 components are independently authored."
        ),
        "winver.licensed_to": "This product is licensed under the GNU GPLv3 terms to:",
    },
    "zh-CN": {
        "btn.ok": "确定",
        "btn.cancel": "取消",
        "btn.yes": "是(Y)",
        "btn.no": "否(N)",
        "btn.retry": "重试(R)",
        "btn.close": "关闭",
        "td.see_details": "▾ 查看详细信息",
        "td.hide_details": "▴ 隐藏详细信息",
        "td.dont_show_again": "不再显示此消息",
        "winver.title": "关于 Windows",
        "winver.banner.brand": "Aero7",
        "winver.banner.suite": "Glass",
        "winver.banner.edition": "旗舰版",
        "winver.product": "Aero7 Glass Suite for GNOME",
        "winver.version_line": "版本 {suite_version}（内部版本 {kernel}）",
        "winver.os_line": "操作系统：{os_name}",
        "winver.desktop_line": "桌面环境：{desktop}",
        "winver.notice": (
            "Aero7 Glass Suite 是遵循 GNU 通用公共许可证第 3 版（GPLv3）发布的洁净室"
            "开源桌面套件。所有默认样式表、着色器、矢量图标及原生 GTK4 组件均独立原创实现。"
        ),
        "winver.licensed_to": "根据 GNU GPLv3 条款，本产品授权给以下用户使用：",
    },
    "zh-TW": {
        "btn.ok": "確定",
        "btn.cancel": "取消",
        "btn.yes": "是(Y)",
        "btn.no": "否(N)",
        "btn.retry": "重試(R)",
        "btn.close": "關閉",
        "td.see_details": "▾ 顯示詳細資料",
        "td.hide_details": "▴ 隱藏詳細資料",
        "td.dont_show_again": "不要再顯示此訊息",
        "winver.title": "關於 Windows",
        "winver.banner.brand": "Aero7",
        "winver.banner.suite": "Glass",
        "winver.banner.edition": "旗艦版",
        "winver.product": "Aero7 Glass Suite for GNOME",
        "winver.version_line": "版本 {suite_version}（組建 {kernel}）",
        "winver.os_line": "作業系統：{os_name}",
        "winver.desktop_line": "桌面環境：{desktop}",
        "winver.notice": (
            "Aero7 Glass Suite 是依據 GNU 通用公共授權條款第 3 版（GPLv3）釋出的潔淨室"
            "開源桌面套件。所有預設樣式表、著色器、圖像素材與原生 GTK4 元件皆為獨立原創。"
        ),
        "winver.licensed_to": "依據 GNU GPLv3 條款，本產品授權給以下使用者：",
    },
    "ja": {
        "btn.ok": "OK",
        "btn.cancel": "キャンセル",
        "btn.yes": "はい(Y)",
        "btn.no": "いいえ(N)",
        "btn.retry": "再試行(R)",
        "btn.close": "閉じる",
        "td.see_details": "▾ 詳細の表示",
        "td.hide_details": "▴ 詳細の非表示",
        "td.dont_show_again": "次回からこのメッセージを表示しない",
        "winver.title": "Windows のバージョン情報",
        "winver.banner.brand": "Aero7",
        "winver.banner.suite": "Glass",
        "winver.banner.edition": "Ultimate",
        "winver.product": "Aero7 Glass Suite for GNOME",
        "winver.version_line": "バージョン {suite_version} (ビルド {kernel})",
        "winver.os_line": "オペレーティング システム: {os_name}",
        "winver.desktop_line": "デスクトップ環境: {desktop}",
        "winver.notice": (
            "Aero7 Glass Suite は GNU 一般公衆利用許諾書バージョン 3 (GPLv3) に基づいて配布される"
            "クリーンルーム設計のオープンソース デスクトップ スイートです。既定のスタイルシート、"
            "シェーダー、アートワーク、ネイティブ GTK4 コンポーネントはすべて独自に実装されています。"
        ),
        "winver.licensed_to": "この製品は GNU GPLv3 条項に基づき次のユーザーに許諾されています:",
    },
    "ko": {
        "btn.ok": "확인",
        "btn.cancel": "취소",
        "btn.yes": "예(Y)",
        "btn.no": "아니요(N)",
        "btn.retry": "다시 시도(R)",
        "btn.close": "닫기",
        "td.see_details": "▾ 자세히 보기",
        "td.hide_details": "▴ 자세히 숨기기",
        "td.dont_show_again": "다시 표시 안 함",
        "winver.title": "Windows 정보",
        "winver.banner.brand": "Aero7",
        "winver.banner.suite": "Glass",
        "winver.banner.edition": "Ultimate",
        "winver.product": "Aero7 Glass Suite for GNOME",
        "winver.version_line": "버전 {suite_version} (빌드 {kernel})",
        "winver.os_line": "운영 체제: {os_name}",
        "winver.desktop_line": "데스크톱 환경: {desktop}",
        "winver.notice": (
            "Aero7 Glass Suite는 GNU 일반 공중 사용 허가서 v3(GPLv3)에 따라 배포되는 "
            "클린룸 오픈 소스 데스크톱 제품군입니다. 모든 기본 스타일시트, 셰이더, 아트워크 및 "
            "네이티브 GTK4 구성 요소는 독자적으로 작성되었습니다."
        ),
        "winver.licensed_to": "이 제품은 GNU GPLv3 약관에 따라 다음 사용자에게 라이선스가 부여되었습니다:",
    },
}


def resolve_dialog_i18n(
    i18n: Any | None = None,
    settings: Gio.Settings | None = None,
) -> BaseI18n:
    """Create a 5-language BaseI18n bound to DIALOG_STRINGS respecting caller lang/settings."""
    gs = settings if settings is not None else getattr(i18n, "settings", None)
    if gs is None:
        gs = load_aero7_gsettings()
    local_i18n = BaseI18n(DIALOG_STRINGS, gs)
    caller_lang = getattr(i18n, "lang", None)
    if isinstance(caller_lang, str) and caller_lang:
        local_i18n.lang = normalize_lang(caller_lang)
    return local_i18n


def resolve_taskdialog_icon(icon: str | None) -> tuple[str | None, str | None]:
    """Map semantic TaskDialog icon names (info/warning/error/shield/question) to theme icons."""
    if not icon:
        return (None, None)
    key = icon.strip().lower()
    if key in TASKDIALOG_ICON_MAP:
        return TASKDIALOG_ICON_MAP[key]
    return (icon.strip(), None)


# ---------------------------------------------------------------------------
# System Version Introspection (Pure Python, Instant File Reads, No Subprocess)
# ---------------------------------------------------------------------------

def _read_os_pretty_name() -> str:
    os_release = Path("/etc/os-release")
    if os_release.is_file():
        try:
            for raw in os_release.read_text(encoding="utf-8", errors="replace").splitlines():
                line = raw.strip()
                if line.startswith("PRETTY_NAME="):
                    val = line.split("=", 1)[1].strip().strip('"').strip("'")
                    if val:
                        return val
        except Exception:
            pass
    sys_name = platform.system() or "Linux"
    rel = platform.release()
    return f"{sys_name} {rel}".strip()


def _read_gnome_desktop_version() -> str:
    gnome_xml = Path("/usr/share/gnome/gnome-version.xml")
    ver_parts: list[str] = []
    if gnome_xml.is_file():
        try:
            root = ET.parse(gnome_xml).getroot()
            for tag in ("platform", "minor", "micro"):
                node = root.find(tag)
                if node is not None and node.text and node.text.strip():
                    ver_parts.append(node.text.strip())
        except Exception:
            pass
    raw_session = (os.environ.get("XDG_SESSION_TYPE") or "").strip().lower()
    if raw_session in ("wayland", "x11"):
        session = "Wayland" if raw_session == "wayland" else "X11"
    elif (os.environ.get("WAYLAND_DISPLAY") or "").strip():
        session = "Wayland"
    elif (os.environ.get("DISPLAY") or "").strip():
        session = "X11"
    else:
        session = raw_session.capitalize() if raw_session else ""
    desktop_env = (os.environ.get("XDG_CURRENT_DESKTOP") or "GNOME").strip()
    if ver_parts:
        base = f"GNOME {'.'.join(ver_parts)}"
    else:
        base = desktop_env or "GNOME"
    if session:
        return f"{base} ({session})"
    return base


def _read_aero7_suite_version() -> str:
    repo_meta = Path(__file__).resolve().parents[2] / "extension" / "metadata.json"
    candidates = (
        Path.home() / ".local/share/gnome-shell/extensions/aero7-glass@aero7-theme/metadata.json",
        Path("/usr/share/gnome-shell/extensions/aero7-glass@aero7-theme/metadata.json"),
        repo_meta,
    )
    for meta_path in candidates:
        if not meta_path.is_file():
            continue
        try:
            data = json.loads(meta_path.read_text(encoding="utf-8", errors="replace"))
            vname = str(data.get("version-name") or "").strip()
            ver = data.get("version")
            if vname:
                return vname
            if ver is not None:
                return f"v{ver}"
        except Exception:
            pass
    return "1.0 (Aero7 Glass)"


def collect_system_version_info() -> dict[str, str]:
    """Collect OS, Kernel, Desktop, Aero7 Glass Suite version, user and host cleanly."""
    os_name = _read_os_pretty_name()
    kernel_rel = platform.release() or "6.x"
    arch = platform.machine() or ""
    kernel_str = f"{kernel_rel} ({arch})" if arch else kernel_rel
    desktop = _read_gnome_desktop_version()
    suite_version = _read_aero7_suite_version()
    try:
        user = getpass.getuser() or os.environ.get("USER") or "user"
    except Exception:
        user = os.environ.get("USER") or "user"
    try:
        host = socket.gethostname() or platform.node() or "localhost"
    except Exception:
        host = platform.node() or "localhost"
    return {
        "os_name": os_name,
        "kernel": kernel_str,
        "desktop": desktop,
        "suite_version": suite_version,
        "user": user,
        "host": host,
    }


# ---------------------------------------------------------------------------
# Clean-Room Cairo Artwork: Green Command-Link Arrow & Win7 Aurora/Crystal Banner
# ---------------------------------------------------------------------------

def _draw_command_link_arrow(
    _area: Gtk.DrawingArea,
    cr: Any,
    width: int,
    height: int,
) -> None:
    """Draw a crisp Windows 7 emerald-green Command Link right-arrow glyph."""
    if cairo is None or cr is None:
        return
    if hasattr(cr, "set_antialias") and hasattr(cairo, "ANTIALIAS_BEST"):
        cr.set_antialias(cairo.ANTIALIAS_BEST)

    w = max(12.0, float(width))
    h = max(12.0, float(height))
    cx = w * 0.5
    cy = h * 0.5
    r = min(w, h) * 0.44

    # Soft translucent emerald aura circle behind arrow
    aura = cairo.RadialGradient(cx, cy, r * 0.15, cx, cy, r * 1.05)
    aura.add_color_stop_rgba(0.0, 0.28, 0.80, 0.36, 0.24)
    aura.add_color_stop_rgba(1.0, 0.10, 0.52, 0.20, 0.0)
    cr.set_source(aura)
    cr.arc(cx, cy, r * 1.05, 0.0, math.tau)
    cr.fill()

    # Classic bold Win7 green right-pointing arrow silhouette
    x_left = cx - r * 0.82
    x_mid = cx + r * 0.04
    x_tip = cx + r * 0.88
    shaft_half = r * 0.28
    head_half = r * 0.72

    cr.new_path()
    cr.move_to(x_left, cy - shaft_half)
    cr.line_to(x_mid, cy - shaft_half)
    cr.line_to(x_mid, cy - head_half)
    cr.line_to(x_tip, cy)
    cr.line_to(x_mid, cy + head_half)
    cr.line_to(x_mid, cy + shaft_half)
    cr.line_to(x_left, cy + shaft_half)
    cr.close_path()

    grad = cairo.LinearGradient(0.0, cy - head_half, 0.0, cy + head_half)
    grad.add_color_stop_rgba(0.0, 0.46, 0.89, 0.44, 1.0)
    grad.add_color_stop_rgba(0.48, 0.16, 0.67, 0.24, 1.0)
    grad.add_color_stop_rgba(0.52, 0.08, 0.52, 0.16, 1.0)
    grad.add_color_stop_rgba(1.0, 0.18, 0.71, 0.27, 1.0)
    cr.set_source(grad)
    cr.fill_preserve()

    cr.set_source_rgba(0.05, 0.38, 0.11, 0.88)
    cr.set_line_width(0.85)
    cr.stroke()


def _draw_wave_pane(
    cr: Any,
    x0: float,
    y0: float,
    w: float,
    h: float,
    wave: float,
    tilt: float,
    colors: tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]],
) -> None:
    """Draw one glowing curved crystal glass pane of the clean-room 4-pane Aero7 emblem."""
    c_hi, c_mid, c_deep = colors
    cr.save()
    cr.new_path()
    cr.move_to(x0, y0)
    cr.curve_to(x0 + w * 0.34, y0 - wave, x0 + w * 0.68, y0 + wave * 0.85, x0 + w, y0 + tilt)
    cr.line_to(x0 + w - 2.1, y0 + h + tilt)
    cr.curve_to(
        x0 + w * 0.68 - 2.1,
        y0 + h + wave * 0.85,
        x0 + w * 0.34 - 2.1,
        y0 + h - wave,
        x0 - 2.1,
        y0 + h,
    )
    cr.close_path()

    grad = cairo.RadialGradient(
        x0 + w * 0.30,
        y0 + h * 0.25,
        1.0,
        x0 + w * 0.50,
        y0 + h * 0.55,
        max(w, h) * 1.05,
    )
    grad.add_color_stop_rgba(0.0, c_hi[0], c_hi[1], c_hi[2], 0.98)
    grad.add_color_stop_rgba(0.55, c_mid[0], c_mid[1], c_mid[2], 0.97)
    grad.add_color_stop_rgba(1.0, c_deep[0], c_deep[1], c_deep[2], 0.98)
    cr.set_source(grad)
    cr.fill_preserve()

    cr.save()
    cr.clip_preserve()
    gloss = cairo.LinearGradient(x0, y0 - 2.0, x0, y0 + h * 0.68)
    gloss.add_color_stop_rgba(0.0, 1.0, 1.0, 1.0, 0.58)
    gloss.add_color_stop_rgba(0.55, 1.0, 1.0, 1.0, 0.16)
    gloss.add_color_stop_rgba(1.0, 1.0, 1.0, 1.0, 0.0)
    cr.set_source(gloss)
    cr.rectangle(x0 - 4.0, y0 - 4.0, w + 8.0, h * 0.62)
    cr.fill()
    cr.restore()

    cr.set_source_rgba(1.0, 1.0, 1.0, 0.42)
    cr.set_line_width(0.75)
    cr.stroke_preserve()
    cr.set_source_rgba(c_deep[0] * 0.62, c_deep[1] * 0.62, c_deep[2] * 0.62, 0.48)
    cr.set_line_width(0.55)
    cr.stroke()
    cr.restore()


def _draw_aero7_crystal_emblem(cr: Any, ox: float, oy: float) -> None:
    """Draw a 100% clean-room 44x38 glowing 4-pane crystal glass window emblem."""
    cr.save()
    cr.translate(ox, oy)

    halo = cairo.RadialGradient(22.0, 19.0, 3.0, 22.0, 19.0, 28.0)
    halo.add_color_stop_rgba(0.0, 0.58, 0.85, 1.00, 0.30)
    halo.add_color_stop_rgba(1.0, 0.58, 0.85, 1.00, 0.0)
    cr.set_source(halo)
    cr.arc(22.0, 19.0, 28.0, 0.0, math.tau)
    cr.fill()

    shadow = cairo.RadialGradient(21.0, 37.0, 1.0, 21.0, 37.0, 19.0)
    shadow.add_color_stop_rgba(0.0, 0.08, 0.18, 0.32, 0.18)
    shadow.add_color_stop_rgba(1.0, 0.08, 0.18, 0.32, 0.0)
    cr.save()
    cr.translate(21.0, 37.0)
    cr.scale(1.0, 0.22)
    cr.set_source(shadow)
    cr.arc(0.0, 0.0, 19.0, 0.0, math.tau)
    cr.fill()
    cr.restore()

    pw = 17.2
    ph = 14.6
    gx = 2.6
    gy = 2.6

    _draw_wave_pane(
        cr,
        4.2,
        2.6,
        pw,
        ph,
        wave=2.5,
        tilt=1.2,
        colors=((1.00, 0.60, 0.36), (0.94, 0.30, 0.13), (0.76, 0.15, 0.06)),
    )
    _draw_wave_pane(
        cr,
        4.2 + pw + gx,
        4.0,
        pw,
        ph,
        wave=-2.3,
        tilt=-1.2,
        colors=((0.74, 0.94, 0.28), (0.46, 0.74, 0.07), (0.28, 0.54, 0.04)),
    )
    _draw_wave_pane(
        cr,
        2.1,
        2.6 + ph + gy,
        pw,
        ph,
        wave=2.5,
        tilt=1.2,
        colors=((0.42, 0.87, 1.00), (0.04, 0.62, 0.92), (0.02, 0.40, 0.72)),
    )
    _draw_wave_pane(
        cr,
        2.1 + pw + gx,
        4.0 + ph + gy,
        pw,
        ph,
        wave=-2.3,
        tilt=-1.2,
        colors=((1.00, 0.92, 0.40), (0.99, 0.73, 0.04), (0.85, 0.52, 0.00)),
    )
    cr.restore()


def _draw_winver_aurora_banner(
    cr: Any,
    width: int,
    height: int,
    brand_text: str,
    suite_text: str,
    edition_text: str,
) -> None:
    """Render an 86px clean-room Windows 7 Aurora/Crystal Aero7 brand banner via Cairo."""
    if cairo is None or cr is None:
        return
    if hasattr(cr, "set_antialias") and hasattr(cairo, "ANTIALIAS_BEST"):
        cr.set_antialias(cairo.ANTIALIAS_BEST)

    w = max(240.0, float(width))
    h = max(64.0, float(height))

    # 1. Luminous crystal sky-white vertical backdrop
    bg = cairo.LinearGradient(0.0, 0.0, 0.0, h)
    bg.add_color_stop_rgba(0.0, 0.99, 1.00, 1.00, 1.0)
    bg.add_color_stop_rgba(0.54, 0.93, 0.97, 1.00, 1.0)
    bg.add_color_stop_rgba(1.0, 0.97, 0.99, 1.00, 1.0)
    cr.set_source(bg)
    cr.rectangle(0.0, 0.0, w, h)
    cr.fill()

    # 2. Soft diagonal Win7 Aurora crystal ribbons across the banner
    cr.save()
    aurora1 = cairo.LinearGradient(w * 0.06, 0.0, w * 0.92, h)
    aurora1.add_color_stop_rgba(0.0, 0.25, 0.74, 0.96, 0.0)
    aurora1.add_color_stop_rgba(0.32, 0.30, 0.78, 0.98, 0.14)
    aurora1.add_color_stop_rgba(0.65, 0.18, 0.60, 0.92, 0.16)
    aurora1.add_color_stop_rgba(1.0, 0.16, 0.54, 0.88, 0.0)
    cr.new_path()
    cr.move_to(0.0, h * 0.72)
    cr.curve_to(w * 0.28, h * 0.16, w * 0.64, h * 0.96, w, h * 0.24)
    cr.line_to(w, h * 0.66)
    cr.curve_to(w * 0.62, h * 1.15, w * 0.30, h * 0.44, 0.0, h * 0.96)
    cr.close_path()
    cr.set_source(aurora1)
    cr.fill()

    aurora2 = cairo.LinearGradient(w * 0.18, h, w * 0.86, 0.0)
    aurora2.add_color_stop_rgba(0.0, 0.48, 0.90, 0.76, 0.0)
    aurora2.add_color_stop_rgba(0.45, 0.46, 0.88, 0.98, 0.13)
    aurora2.add_color_stop_rgba(1.0, 0.82, 0.95, 1.00, 0.0)
    cr.new_path()
    cr.move_to(w * 0.08, h)
    cr.curve_to(w * 0.38, h * 0.46, w * 0.72, h * 0.28, w, h * 0.04)
    cr.line_to(w, h * 0.32)
    cr.curve_to(w * 0.74, h * 0.56, w * 0.42, h * 0.76, w * 0.22, h)
    cr.close_path()
    cr.set_source(aurora2)
    cr.fill()

    # Subtle specular horizontal glass sheen across upper half
    sheen = cairo.LinearGradient(0.0, 0.0, 0.0, h * 0.52)
    sheen.add_color_stop_rgba(0.0, 1.0, 1.0, 1.0, 0.64)
    sheen.add_color_stop_rgba(1.0, 1.0, 1.0, 1.0, 0.0)
    cr.set_source(sheen)
    cr.rectangle(0.0, 0.0, w, h * 0.52)
    cr.fill()
    cr.restore()

    # 3. Centered 4-pane crystal emblem + crisp Segoe-style wordmark
    emblem_w = 46.0
    gap = 12.0
    if PangoCairo is not None and hasattr(Pango, "FontDescription"):
        try:
            title_layout = PangoCairo.create_layout(cr)
            title_desc = Pango.FontDescription.from_string("Segoe UI, Sans 22")
            title_layout.set_font_description(title_desc)
            esc_brand = GLib.markup_escape_text(brand_text)
            esc_suite = GLib.markup_escape_text(suite_text)
            title_layout.set_markup(
                f'<span foreground="#133863" weight="normal">{esc_brand}</span> '
                f'<span foreground="#0c59a8" weight="semibold">{esc_suite}</span>'
            )
            tw, th = title_layout.get_pixel_size()

            ed_layout = PangoCairo.create_layout(cr)
            ed_desc = Pango.FontDescription.from_string("Segoe UI, Sans 10.5")
            ed_layout.set_font_description(ed_desc)
            ed_layout.set_text(edition_text, -1)
            ew, eh = ed_layout.get_pixel_size()

            text_block_w = max(float(tw), float(ew))
            total_w = emblem_w + gap + text_block_w
            start_x = max(18.0, (w - total_w) * 0.5)
            emblem_y = max(12.0, (h - 38.0) * 0.5)
            _draw_aero7_crystal_emblem(cr, start_x, emblem_y)

            text_x = start_x + emblem_w + gap
            text_h = float(th) + float(eh) + 1.0
            text_y = max(10.0, (h - text_h) * 0.5 - 1.0)

            cr.save()
            cr.move_to(text_x, text_y)
            PangoCairo.show_layout(cr, title_layout)
            cr.set_source_rgba(0.24, 0.42, 0.62, 0.94)
            cr.move_to(text_x + 1.0, text_y + float(th) - 2.0)
            PangoCairo.show_layout(cr, ed_layout)
            cr.restore()
            return
        except Exception:
            pass

    # Pure Cairo toy-text fallback (never crashes even without PangoCairo)
    start_x = max(24.0, (w - 250.0) * 0.5)
    emblem_y = max(12.0, (h - 38.0) * 0.5)
    _draw_aero7_crystal_emblem(cr, start_x, emblem_y)
    text_x = start_x + emblem_w + gap
    cr.save()
    cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
    cr.set_font_size(24.0)
    cr.set_source_rgba(0.08, 0.24, 0.44, 1.0)
    cr.move_to(text_x, h * 0.54)
    cr.show_text(f"{brand_text} {suite_text}")
    cr.set_font_size(11.5)
    cr.set_source_rgba(0.24, 0.42, 0.62, 0.94)
    cr.move_to(text_x + 1.0, h * 0.77)
    cr.show_text(edition_text)
    cr.restore()


# ---------------------------------------------------------------------------
# Aero7TaskDialog: Full Windows 7 comctl32 TaskDialog Primitive
# ---------------------------------------------------------------------------

class Aero7TaskDialog(Aero7DialogWindow):
    """
    Authentic Windows 7 comctl32 TaskDialog built on Aero7DialogWindow:
      - White upper content area with optional semantic icon (info/warning/error/shield/question),
        #003399 12pt main instruction heading, wrapped content body, optional embedded progress bar
        (normal/paused/error/marquee), optional radio button group, and green-arrow Command Links
        (.aero7-command-link).
      - Gray #F0F0F0 action footer with optional left-aligned "▾ See details" / "▴ Hide details"
        expando toggle, optional verification checkbox ("Do not show this again"), and right-aligned
        standard Win7 pushbuttons (OK / Cancel / Yes / No / Retry / Close).
      - Optional etched bottom footer strip with 16px icon + explanatory footer text.
    """

    RESPONSE_OK = RESPONSE_OK
    RESPONSE_CANCEL = RESPONSE_CANCEL
    RESPONSE_YES = RESPONSE_YES
    RESPONSE_NO = RESPONSE_NO
    RESPONSE_RETRY = RESPONSE_RETRY
    RESPONSE_CLOSE = RESPONSE_CLOSE

    def __init__(
        self,
        parent: Gtk.Window | None,
        title: str,
        main_instruction: str = "",
        content: str = "",
        *,
        icon: str | None = "info",
        title_icon: str | None = None,
        buttons: Sequence[str | tuple[str, str]] | None = None,
        default_response: str | None = None,
        command_links: Sequence[tuple[str, str, str]] | None = None,
        expanded_info: str = "",
        expanded_by_default: bool = False,
        expand_label: str | None = None,
        collapse_label: str | None = None,
        verify_text: str = "",
        verify_checked: bool = False,
        radio_items: Sequence[tuple[str, str] | str] | None = None,
        default_radio: str | None = None,
        show_progress: bool = False,
        progress_state: str = "normal",
        progress_fraction: float = 0.0,
        footer_text: str = "",
        footer_icon: str | None = None,
        on_response: Callable[[str], Any] | None = None,
        i18n: Any | None = None,
        width: int = 460,
        modal: bool = True,
        resizable: bool = False,
        close_on_escape: bool = True,
    ) -> None:
        resolved_icon, icon_fallback = resolve_taskdialog_icon(icon)
        resolved_title_icon, _ = resolve_taskdialog_icon(title_icon)
        win_icon = resolved_title_icon or resolved_icon or "dialog-information"

        super().__init__(
            parent,
            title=title,
            icon_name=win_icon,
            width=width,
            height=-1,
            modal=modal,
            resizable=resizable,
            white_client=True,
            close_on_escape=close_on_escape,
        )
        self.add_css_class("aero7-taskdialog")

        self.i18n = resolve_dialog_i18n(i18n, getattr(self, "_glass_gsettings", None))
        self._on_response = on_response
        self._response: str | None = None
        self._responded = False
        self._command_links: list[tuple[str, Gtk.Button]] = []
        self._radio_buttons: list[tuple[str, Gtk.CheckButton]] = []
        self._action_buttons: dict[str, Gtk.Button] = {}
        self._progress_state: str = "normal"
        self._marquee_source_id: int = 0
        self._expanded: bool = bool(expanded_by_default)
        self._expand_label_text: str = expand_label or self.i18n.t("td.see_details")
        self._collapse_label_text: str = collapse_label or self.i18n.t("td.hide_details")

        # 1. White upper content body
        self.body_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        self.body_box.add_css_class("aero7-dialog-body")
        self.body_box.add_css_class("aero7-taskdialog-body")
        self.body_box.set_hexpand(True)
        self.body_box.set_vexpand(True)

        self.main_icon: Gtk.Widget | None = None
        if resolved_icon:
            self.main_icon = _make_taskdialog_icon_widget(
                icon,
                pixel_size=36,
                css_class="aero7-app-icon",
            )
            if self.main_icon is not None:
                self.main_icon.set_valign(Gtk.Align.START)
                self.body_box.append(self.main_icon)

        self.content_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.content_col.add_css_class("aero7-taskdialog-content-col")
        self.content_col.set_hexpand(True)
        self.content_col.set_valign(Gtk.Align.START)

        # Main instruction (#003399 12pt heading)
        self.instruction_label = Gtk.Label(label=main_instruction, xalign=0.0)
        self.instruction_label.add_css_class("aero7-dialog-heading")
        self.instruction_label.add_css_class("aero7-taskdialog-heading")
        self.instruction_label.set_wrap(True)
        self.instruction_label.set_max_width_chars(46)
        self.instruction_label.set_visible(bool(main_instruction))
        self.content_col.append(self.instruction_label)

        # Body content text
        self.content_label = Gtk.Label(label=content, xalign=0.0)
        self.content_label.add_css_class("aero7-dialog-message")
        self.content_label.add_css_class("aero7-taskdialog-content")
        self.content_label.set_wrap(True)
        self.content_label.set_max_width_chars(52)
        self.content_label.set_visible(bool(content))
        self.content_col.append(self.content_label)

        # Embedded progress bar (normal / paused / error / marquee)
        self.progress_bar = Gtk.ProgressBar()
        self.progress_bar.add_css_class("aero7-taskdialog-progress")
        self.progress_bar.set_hexpand(True)
        self.progress_bar.set_visible(bool(show_progress))
        self.content_col.append(self.progress_bar)
        if show_progress:
            self.set_progress(progress_fraction, state=progress_state)

        # Optional radio choices container
        self.radio_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.radio_box.add_css_class("aero7-taskdialog-radios")
        self.radio_box.set_visible(False)
        self.content_col.append(self.radio_box)
        if radio_items:
            for idx, item in enumerate(radio_items):
                if isinstance(item, tuple):
                    rid, rlabel = str(item[0]), str(item[1])
                else:
                    rid = rlabel = str(item)
                is_active = (rid == default_radio) if default_radio is not None else (idx == 0)
                self.add_radio_choice(rid, rlabel, active=is_active)

        # Command Links container
        self.command_links_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.command_links_box.add_css_class("aero7-taskdialog-links")
        self.command_links_box.set_visible(False)
        self.content_col.append(self.command_links_box)
        if command_links:
            for link in command_links:
                l_title = str(link[0])
                l_note = str(link[1]) if len(link) > 1 else ""
                l_resp = str(link[2]) if len(link) > 2 else l_title
                self.add_command_link(l_title, l_note, l_resp)

        # Expandable details section (collapsible panel inside body)
        self.details_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.details_box.add_css_class("aero7-taskdialog-details")
        self.details_box.add_css_class("aero7-win7-info-strip")
        self.details_label = Gtk.Label(label=expanded_info, xalign=0.0)
        self.details_label.add_css_class("aero7-dialog-sub")
        self.details_label.add_css_class("aero7-taskdialog-details-text")
        self.details_label.set_wrap(True)
        self.details_label.set_max_width_chars(54)
        self.details_label.set_selectable(True)
        self.details_box.append(self.details_label)
        self._has_expanded_info = bool(expanded_info)
        self.details_box.set_visible(self._has_expanded_info and self._expanded)
        self.content_col.append(self.details_box)

        self.body_box.append(self.content_col)
        self.client_box.append(self.body_box)

        # 2. Classic #F0F0F0 TaskDialog action strip (left: expando + verify; right: buttons)
        self.action_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        self.action_bar.add_css_class("aero7-dialog-footer")
        self.action_bar.add_css_class("aero7-taskdialog-footer")
        self.action_bar.set_hexpand(True)

        self.footer_left_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.footer_left_col.set_valign(Gtk.Align.CENTER)
        self.footer_left_col.set_halign(Gtk.Align.START)

        self.expand_button = Gtk.Button(
            label=self._collapse_label_text if self._expanded else self._expand_label_text
        )
        self.expand_button.add_css_class("cp-win7-link")
        self.expand_button.add_css_class("aero7-taskdialog-expando-btn")
        self.expand_button.set_halign(Gtk.Align.START)
        self.expand_button.set_visible(self._has_expanded_info)
        self.expand_button.connect("clicked", lambda _b: self.toggle_expanded())
        self.footer_left_col.append(self.expand_button)

        self.verify_check = Gtk.CheckButton(label=verify_text)
        self.verify_check.add_css_class("aero7-taskdialog-verify")
        self.verify_check.set_halign(Gtk.Align.START)
        self.verify_check.set_active(bool(verify_checked))
        self.verify_check.set_visible(bool(verify_text))
        self.footer_left_col.append(self.verify_check)

        self.action_bar.append(self.footer_left_col)

        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        self.action_bar.append(spacer)

        self.button_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.button_box.add_css_class("aero7-taskdialog-buttons")
        self.button_box.set_valign(Gtk.Align.CENTER)
        self.action_bar.append(self.button_box)

        self.client_box.append(self.action_bar)

        # Populate standard buttons
        if buttons is None:
            resolved_buttons: list[str | tuple[str, str]] = (
                [RESPONSE_CANCEL] if self._command_links else [RESPONSE_OK]
            )
        else:
            resolved_buttons = list(buttons)

        default_key = default_response.lower() if isinstance(default_response, str) else None
        for idx, spec in enumerate(resolved_buttons):
            if isinstance(spec, tuple):
                resp_id, btn_label = str(spec[0]), str(spec[1])
            else:
                resp_id = str(spec).strip().lower()
                btn_label = self._standard_button_label(resp_id)
            is_def = (resp_id.lower() == default_key) if default_key is not None else (idx == 0)
            self.add_button(resp_id, btn_label, is_default=is_def)

        # 3. Optional bottom footer strip (footer icon + footer text)
        self.footer_strip = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.footer_strip.add_css_class("aero7-dialog-footer")
        self.footer_strip.add_css_class("aero7-taskdialog-footer-strip")
        self.footer_strip.set_hexpand(True)

        self.footer_icon_widget: Gtk.Image | None = None
        self.footer_label = Gtk.Label(label="", xalign=0.0)
        self.footer_label.add_css_class("aero7-dialog-sub")
        self.footer_label.add_css_class("aero7-taskdialog-footer-text")
        self.footer_label.set_wrap(True)
        self.footer_label.set_hexpand(True)
        self.footer_label.set_max_width_chars(56)
        self.footer_strip.append(self.footer_label)
        self.footer_strip.set_visible(False)
        self.client_box.append(self.footer_strip)

        if footer_text:
            self.set_footer(footer_text, icon=footer_icon)

        self.connect("close-request", self._on_taskdialog_close_request)
        self.connect("destroy", self._on_taskdialog_destroy)

    def _standard_button_label(self, response_id: str) -> str:
        key = f"btn.{response_id.strip().lower()}"
        translated = self.i18n.t(key)
        return response_id if translated == key else translated

    def _emit_response(self, response_id: str) -> None:
        if self._responded:
            return
        self._responded = True
        self._response = response_id
        self._stop_marquee_timer()
        self.close()
        if self._on_response is not None:
            self._on_response(response_id)

    def _on_taskdialog_close_request(self, *_args: Any) -> bool:
        """Ensure closing via titlebar × or Alt+F4 cleanly dispatches RESPONSE_CANCEL."""
        if not self._responded:
            self._responded = True
            self._response = RESPONSE_CANCEL
            self._stop_marquee_timer()
            if self._on_response is not None:
                self._on_response(RESPONSE_CANCEL)
        return False

    def _on_escape_key(
        self,
        _ctrl: Gtk.EventControllerKey,
        keyval: int,
        _keycode: int,
        _state: Gdk.ModifierType,
    ) -> bool:
        if keyval == getattr(Gdk, "KEY_Escape", 0xFF1B):
            self._emit_response(RESPONSE_CANCEL)
            return True
        return False

    def _stop_marquee_timer(self) -> None:
        if self._marquee_source_id:
            try:
                GLib.source_remove(self._marquee_source_id)
            except Exception:
                pass
            self._marquee_source_id = 0

    def _on_marquee_tick(self) -> bool:
        if self._responded or self._progress_state != "marquee":
            self._marquee_source_id = 0
            return False
        try:
            self.progress_bar.pulse()
        except Exception:
            self._marquee_source_id = 0
            return False
        return True

    def _on_taskdialog_destroy(self, *_args: Any) -> None:
        self._stop_marquee_timer()

    def add_command_link(
        self,
        title: str,
        note: str = "",
        response_id: str = "",
        *,
        icon_name: str | None = None,
        default: bool = False,
        callback: Callable[[], Any] | None = None,
    ) -> Gtk.Button:
        """Append a Windows 7 green-arrow Command Link button (.aero7-command-link)."""
        rid = response_id or title
        btn = Gtk.Button()
        btn.add_css_class("aero7-command-link")
        btn.add_css_class("aero7-cmdlink-btn")
        if default:
            btn.add_css_class("default")
        btn.set_hexpand(True)

        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        row.set_hexpand(True)

        if icon_name:
            resolved, fb = resolve_taskdialog_icon(icon_name)
            glyph: Gtk.Widget = make_color_icon(
                resolved or icon_name,
                20,
                "aero7-command-link-icon",
                fallback=fb,
            )
        else:
            arrow = Gtk.DrawingArea()
            arrow.add_css_class("aero7-command-link-arrow")
            arrow.set_content_width(20)
            arrow.set_content_height(20)
            arrow.set_draw_func(_draw_command_link_arrow)
            glyph = arrow
        glyph.set_valign(Gtk.Align.START)
        row.append(glyph)

        text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        text_box.set_hexpand(True)

        title_lbl = Gtk.Label(label=title, xalign=0.0)
        title_lbl.add_css_class("aero7-command-link-title")
        title_lbl.add_css_class("aero7-cmdlink-title")
        title_lbl.set_wrap(True)
        title_lbl.set_max_width_chars(44)
        text_box.append(title_lbl)

        if note:
            note_lbl = Gtk.Label(label=note, xalign=0.0)
            note_lbl.add_css_class("aero7-command-link-note")
            note_lbl.add_css_class("aero7-cmdlink-desc")
            note_lbl.add_css_class("aero7-dialog-sub")
            note_lbl.set_wrap(True)
            note_lbl.set_max_width_chars(48)
            text_box.append(note_lbl)

        row.append(text_box)
        btn.set_child(row)

        def _on_clicked(_b: Gtk.Button) -> None:
            if callback is not None:
                callback()
            self._emit_response(rid)

        btn.connect("clicked", _on_clicked)
        self.command_links_box.append(btn)
        self.command_links_box.set_visible(True)
        self._command_links.append((rid, btn))
        if default:
            self.set_default_widget(btn)
        return btn

    def add_button(
        self,
        response_id: str,
        label: str | None = None,
        *,
        is_default: bool = False,
    ) -> Gtk.Button:
        """Append a standard Win7 pushbutton to the right-aligned footer button row."""
        rid = str(response_id).strip()
        text = label if label is not None else self._standard_button_label(rid)
        mnemonic_text = text
        if "_" not in text and "&" not in text and "(" not in text:
            std_en_mnemonics = {
                "yes": "_Yes",
                "no": "_No",
                "retry": "_Retry",
                "close": "_Close",
            }
            cand = std_en_mnemonics.get(rid.lower())
            if cand and text.lower() == rid.lower():
                mnemonic_text = cand
        create_btn = getattr(_a7w, "_create_win7_pushbutton", None)
        if callable(create_btn):
            btn = create_btn(button_class="aero7-win7-btn")
        else:
            ns_cls = getattr(_a7w, "Aero7NineSliceButton", None)
            if ns_cls is not None:
                btn = ns_cls(button_class="aero7-win7-btn")
            else:
                btn = Gtk.Button()
                btn.add_css_class("aero7-win7-btn")
        uistate = getattr(self, "uistate_mnemonics", None)
        if uistate is not None and hasattr(uistate, "register_button"):
            uistate.register_button(btn, mnemonic_text)
        else:
            btn.set_label(text)
        if not (hasattr(btn, "has_css_class") and btn.has_css_class("aero7-win7-btn")):
            btn.add_css_class("aero7-win7-btn")
        if is_default:
            btn.add_css_class("primary")
            btn.add_css_class("default")
        btn.connect("clicked", lambda _b, r=rid: self._emit_response(r))
        self.button_box.append(btn)
        self._action_buttons[rid] = btn
        if is_default:
            self.set_default_widget(btn)
        return btn

    def add_radio_choice(
        self,
        radio_id: str,
        label: str,
        *,
        active: bool = False,
    ) -> Gtk.CheckButton:
        """Append an exclusive Win7 radio choice to the TaskDialog content area."""
        btn = Gtk.CheckButton(label=label)
        btn.add_css_class("aero7-taskdialog-radio")
        btn.set_halign(Gtk.Align.START)
        if self._radio_buttons:
            btn.set_group(self._radio_buttons[0][1])
        if active:
            btn.set_active(True)
        self.radio_box.append(btn)
        self.radio_box.set_visible(True)
        self._radio_buttons.append((radio_id, btn))
        return btn

    def get_selected_radio(self) -> str | None:
        """Return the radio_id of the currently selected radio option, or None."""
        for rid, btn in self._radio_buttons:
            try:
                if btn.get_active():
                    return rid
            except Exception:
                pass
        return None

    def set_selected_radio(self, radio_id: str) -> bool:
        """Select a radio choice by ID. Returns True if found."""
        for rid, btn in self._radio_buttons:
            if rid == radio_id:
                btn.set_active(True)
                return True
        return False

    def set_expanded_info(self, text: str) -> None:
        """Update expandable details text and toggle expando button visibility."""
        self.details_label.set_text(text)
        self._has_expanded_info = bool(text)
        self.expand_button.set_visible(self._has_expanded_info)
        self.details_box.set_visible(self._has_expanded_info and self._expanded)

    def set_expanded(self, expanded: bool) -> None:
        """Expand or collapse the TaskDialog details section."""
        self._expanded = bool(expanded)
        self.details_box.set_visible(self._has_expanded_info and self._expanded)
        self.expand_button.set_label(
            self._collapse_label_text if self._expanded else self._expand_label_text
        )
        # Allow non-resizable dialog height to grow/shrink smoothly on toggle
        if not self.get_resizable():
            try:
                self.set_size_request(-1, -1)
            except Exception:
                pass

    def get_expanded(self) -> bool:
        """Return whether the expandable details section is currently open."""
        return self._expanded

    def toggle_expanded(self) -> bool:
        """Toggle the expandable details section and return the new state."""
        self.set_expanded(not self._expanded)
        return self._expanded

    def get_verified(self) -> bool:
        """Return whether the verification checkbox ('Do not show this again') is checked."""
        try:
            return bool(self.verify_check.get_active())
        except Exception:
            return False

    def set_verified(self, checked: bool) -> None:
        """Programmatically check/uncheck the verification checkbox."""
        self.verify_check.set_active(bool(checked))

    def set_progress(
        self,
        fraction: float | None = None,
        *,
        state: str | None = None,
        text: str | None = None,
    ) -> None:
        """Update embedded progress bar fraction and semantic state (normal/paused/error/marquee)."""
        self.progress_bar.set_visible(True)
        if state is not None:
            norm = state.strip().lower()
            if norm not in PROGRESS_STATES:
                norm = "normal"
            self._progress_state = norm
            for cls in ("paused", "error"):
                self.progress_bar.remove_css_class(cls)
            if norm == "paused":
                self.progress_bar.add_css_class("paused")
            elif norm == "error":
                self.progress_bar.add_css_class("error")

            if norm == "marquee":
                if not self._marquee_source_id:
                    self._marquee_source_id = int(GLib.timeout_add(70, self._on_marquee_tick))
            else:
                self._stop_marquee_timer()

        if fraction is not None and self._progress_state != "marquee":
            clamped = max(0.0, min(1.0, float(fraction)))
            self.progress_bar.set_fraction(clamped)

        if text is not None:
            self.progress_bar.set_show_text(bool(text))
            self.progress_bar.set_text(text)

    def get_progress_state(self) -> str:
        """Return the current progress bar state ('normal', 'paused', 'error', or 'marquee')."""
        return self._progress_state

    def set_footer(self, text: str, *, icon: str | None = None) -> None:
        """Configure or clear the bottom TaskDialog footer strip (icon + text)."""
        if self.footer_icon_widget is not None:
            try:
                self.footer_strip.remove(self.footer_icon_widget)
            except Exception:
                pass
            self.footer_icon_widget = None

        if icon:
            ico = _make_taskdialog_icon_widget(
                icon,
                pixel_size=16,
                css_class="aero7-taskdialog-footer-icon",
            )
            if ico is not None:
                ico.set_valign(Gtk.Align.CENTER)
                self.footer_strip.prepend(ico)
                self.footer_icon_widget = ico

        self.footer_label.set_text(text)
        self.footer_strip.set_visible(bool(text))

    def get_response(self) -> str | None:
        """Return the chosen response ID (or None if still open)."""
        return self._response


# ---------------------------------------------------------------------------
# Aero7AboutWindowsDialog (winver) & Helper
# ---------------------------------------------------------------------------

class Aero7AboutWindowsDialog(Aero7DialogWindow):
    """
    Classic Windows 7 About Windows (winver) modal dialog (~520x412):
      - 86px Cairo-rendered Win7 Aurora/Crystal Aero7 brand banner
      - Horizontal etched divider
      - OS / Kernel / Desktop / Aero7 Glass Suite version details
      - Clean-room GPLv3 notice and current user license block
      - Right-aligned OK button (Enter / Esc closes)
    """

    def __init__(
        self,
        parent: Gtk.Window | None = None,
        *,
        i18n: Any | None = None,
        modal: bool = True,
        settings: Gio.Settings | None = None,
        application: Gtk.Application | None = None,
        version_info: dict[str, str] | None = None,
    ) -> None:
        self.i18n = resolve_dialog_i18n(i18n, settings)
        width = snap_logical_dimension(WINVER_DEFAULT_WIDTH, 4)
        height = snap_logical_dimension(WINVER_DEFAULT_HEIGHT, 4)

        super().__init__(
            parent,
            title=self.i18n.t("winver.title"),
            icon_name="computer",
            width=width,
            height=height,
            modal=modal,
            resizable=False,
            white_client=True,
            close_on_escape=True,
            show_close_button=True,
        )
        if application is not None:
            try:
                self.set_application(application)
            except Exception:
                pass
        self.add_css_class("aero7-winver-dialog")

        self.version_info = dict(version_info) if version_info is not None else collect_system_version_info()
        self._banner_surface = _load_winver_banner_surface()

        # 1. 86px Win7 brand banner (original BYOA basebrd.dll PNG if present, else Cairo fallback)
        self.banner_area = Gtk.DrawingArea()
        self.banner_area.add_css_class("aero7-winver-banner")
        self.banner_area.set_hexpand(True)
        self.banner_area.set_content_height(WINVER_BANNER_HEIGHT)
        self.banner_area.set_size_request(-1, WINVER_BANNER_HEIGHT)
        self.banner_area.set_draw_func(self._on_draw_banner)
        self.client_box.append(self.banner_area)

        # 2. Horizontal etched divider
        self.banner_divider = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
        self.banner_divider.add_css_class("aero7-winver-divider")
        self.client_box.append(self.banner_divider)

        # 3. White body with system details, GPLv3 clean-room notice & user license block
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        body.add_css_class("aero7-dialog-body")
        body.add_css_class("aero7-winver-body")
        body.set_hexpand(True)
        body.set_vexpand(True)

        info = self.version_info
        product_lbl = Gtk.Label(label=self.i18n.t("winver.product"), xalign=0.0)
        product_lbl.add_css_class("aero7-dialog-heading")
        product_lbl.add_css_class("aero7-winver-product")
        product_lbl.set_wrap(True)
        body.append(product_lbl)

        details_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        details_box.add_css_class("aero7-winver-details")

        for line_text in (
            self.i18n.t(
                "winver.version_line",
                suite_version=info["suite_version"],
                kernel=info["kernel"],
            ),
            self.i18n.t("winver.os_line", os_name=info["os_name"]),
            self.i18n.t("winver.desktop_line", desktop=info["desktop"]),
        ):
            lbl = Gtk.Label(label=line_text, xalign=0.0)
            lbl.add_css_class("aero7-dialog-message")
            lbl.set_wrap(True)
            lbl.set_max_width_chars(62)
            details_box.append(lbl)
        body.append(details_box)

        notice_lbl = Gtk.Label(label=self.i18n.t("winver.notice"), xalign=0.0)
        notice_lbl.add_css_class("aero7-dialog-sub")
        notice_lbl.add_css_class("aero7-winver-notice")
        notice_lbl.set_wrap(True)
        notice_lbl.set_max_width_chars(64)
        body.append(notice_lbl)

        license_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        license_box.add_css_class("aero7-winver-license")
        license_hdr = Gtk.Label(label=self.i18n.t("winver.licensed_to"), xalign=0.0)
        license_hdr.add_css_class("aero7-dialog-message")
        license_hdr.set_wrap(True)
        license_box.append(license_hdr)

        for indent_val in (info["user"], info["host"]):
            ulbl = Gtk.Label(label=indent_val, xalign=0.0)
            ulbl.add_css_class("aero7-dialog-message")
            ulbl.add_css_class("aero7-winver-license-entry")
            license_box.append(ulbl)
        body.append(license_box)

        self.client_box.append(body)

        # 4. Right-aligned OK footer (Enter / Esc closes)
        btns = self.add_footer_buttons(
            [(self.i18n.t("btn.ok"), self.close, True)],
            footer_class="aero7-winver-footer",
        )
        self.btn_ok = btns[0]
        self.btn_ok.add_css_class("default")

        enter_ctrl = Gtk.EventControllerKey()
        enter_ctrl.connect("key-pressed", self._on_winver_key)
        self.add_controller(enter_ctrl)

    def _on_draw_banner(
        self,
        _area: Gtk.DrawingArea,
        cr: Any,
        width: int,
        height: int,
    ) -> None:
        surf = getattr(self, "_banner_surface", None)
        if surf is not None and width > 0 and height > 0:
            try:
                sw = float(surf.get_width())
                sh = float(surf.get_height())
                if sw > 0 and sh > 0:
                    cr.save()
                    cr.set_source_rgb(1.0, 1.0, 1.0)
                    cr.paint()
                    pad_x = 18.0
                    pad_y = 6.0
                    avail_w = max(1.0, float(width) - pad_x * 2.0)
                    avail_h = max(1.0, float(height) - pad_y * 2.0)
                    scale = min(avail_w / sw, avail_h / sh, 1.0)
                    dx = (float(width) - sw * scale) * 0.5
                    dy = (float(height) - sh * scale) * 0.5
                    cr.translate(dx, dy)
                    cr.scale(scale, scale)
                    cr.set_source_surface(surf, 0.0, 0.0)
                    if cairo is not None and hasattr(cairo, "FILTER_BEST"):
                        cr.get_source().set_filter(cairo.FILTER_BEST)
                    cr.paint()
                    cr.restore()
                    return
            except Exception:
                pass
        _draw_winver_aurora_banner(
            cr,
            width,
            height,
            self.i18n.t("winver.banner.brand"),
            self.i18n.t("winver.banner.suite"),
            self.i18n.t("winver.banner.edition"),
        )

    def _on_winver_key(
        self,
        _ctrl: Gtk.EventControllerKey,
        keyval: int,
        _keycode: int,
        _state: Gdk.ModifierType,
    ) -> bool:
        if keyval in (
            getattr(Gdk, "KEY_Return", 0xFF0D),
            getattr(Gdk, "KEY_KP_Enter", 0xFF8D),
            getattr(Gdk, "KEY_Escape", 0xFF1B),
        ):
            self.close()
            return True
        return False


def show_about_windows_dialog(
    parent: Gtk.Window | None = None,
    i18n: Any | None = None,
    *,
    modal: bool = True,
    settings: Gio.Settings | None = None,
    application: Gtk.Application | None = None,
) -> Aero7AboutWindowsDialog:
    """Present the classic Windows 7 About Windows (winver) modal dialog."""
    dlg = Aero7AboutWindowsDialog(
        parent,
        i18n=i18n,
        modal=modal,
        settings=settings,
        application=application,
    )
    dlg.present()
    if getattr(dlg, "btn_ok", None) is not None:
        dlg.btn_ok.grab_focus()
    return dlg


# Complete reverse re-export if aero7_dialogs was imported before aero7_window finished
if not hasattr(_a7w, "Aero7TaskDialog"):
    _a7w.Aero7TaskDialog = Aero7TaskDialog
if not hasattr(_a7w, "Aero7AboutWindowsDialog"):
    _a7w.Aero7AboutWindowsDialog = Aero7AboutWindowsDialog
if not hasattr(_a7w, "show_about_windows_dialog"):
    _a7w.show_about_windows_dialog = show_about_windows_dialog
