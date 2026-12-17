#!/usr/bin/env python3
"""
Aero7 Control Panel - Hardware & Default Programs Sub-Pages:
  - Sound (`rebuild_sound_page`)
  - Display (`rebuild_display_page`)
  - Mouse & Pointers (`rebuild_mouse_page`)
  - Default Programs (`rebuild_default_programs_page` / `rebuild_defaults_page`)
"""

from __future__ import annotations

import re
import shutil
import subprocess
import threading
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

import cairo
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gio", "2.0")
gi.require_version("Pango", "1.0")

from gi.repository import Gio, GLib, Gtk, Pango  # noqa: E402

from common.aero7_window import (  # noqa: E402
    Aero7DialogWindow,
    BaseI18n,
    make_color_icon,
    show_aero7_info_dialog,
)
from .. import ensure_controlpanel_css  # noqa: E402
from ..backend.hardware_backend import (  # noqa: E402
    ACCEL_PROFILES,
    AERO7_COMPANIONS,
    AERO7_SYSTEM_CURSOR_SCHEME_I18N,
    CURATED_TEXT_SCALE_PRESETS,
    CURSOR_PREVIEW_ROLES,
    CURSOR_SIZES,
    CUSTOM_CURSOR_THEME_ID,
    DEFAULT_APP_CATEGORIES,
    DEFAULT_RECOMMENDED_TEXT_SCALE,
    FALLBACK_MIME_ASSOCIATIONS,
    NO_SOUNDS_SCHEME_ID,
    TEXT_SCALE_PRESETS,
    _apply_audio_mute,
    _apply_audio_volume,
    _clear_box,
    _draw_fallback_cursor_vector,
    _load_mouse_prefs,
    _make_display_scale_preview_widget,
    _make_win7_action_entry,
    _make_win7_hw_cairo_icon,
    _resolve_cursor_surface,
    _save_mouse_prefs,
    _schedule_debounced,
    _schema_has_key,
    apply_decoupled_text_scale,
    apply_gio_mime_default,
    apply_sound_scheme,
    apply_unified_display_scale,
    collect_audio_state,
    collect_display_info,
    discover_cursor_themes,
    discover_sound_schemes,
    enforce_integer_100_screen_scale,
    filter_mime_associations,
    find_desktop_file,
    get_active_sound_scheme_summary,
    is_startup_sound_enabled,
    load_gsettings_schema,
    load_mime_extension_associations,
    make_kelvin_swatch,
    make_monitor_topology_widget,
    make_mouse_diagram_widget,
    play_sound_event_async,
    query_default_app_for_mime,
    query_gio_mime,
    resolve_curated_text_scale_meta,
    resolve_decoupled_text_scale,
    resolve_unified_display_scale,
    set_mutter_fractional_scaling_enabled,
    set_startup_sound_enabled,
    snap_to_curated_text_scale,
)
from ..dialogs.devmgmt_dialog import open_device_manager_dialog  # noqa: E402
from ..dialogs.mouse_dialog import open_mouse_properties_dialog  # noqa: E402
from ..dialogs.sound_dialog import open_sound_properties_dialog  # noqa: E402


# ---------------------------------------------------------------------------
# Self-Contained 5-Language Display Mode & Orientation Labels (Zero cp_i18n Edits)
# ---------------------------------------------------------------------------

_DISPLAY_MODE_STRINGS: dict[str, dict[str, str]] = {
    "en": {
        "res.sec_title": "Screen Resolution, Refresh Rate & Orientation",
        "res.display_lbl": "Display:",
        "res.resolution_lbl": "Resolution:",
        "res.refresh_lbl": "Refresh rate:",
        "res.orientation_lbl": "Orientation:",
        "res.recommended": "(Recommended)",
        "res.scale_lock_note": "Physical scale stays locked at 100% (1.0x integer) per ADR-0003.",
        "res.btn_apply": "Apply Resolution",
        "res.unavailable": "gdctl is unavailable; open GNOME Display Settings to change resolution.",
        "res.orient.normal": "Landscape",
        "res.orient.90": "Portrait",
        "res.orient.180": "Landscape (flipped)",
        "res.orient.270": "Portrait (flipped)",
        "res.notice_applied": "Applied {mode} ({orient}) at 100% integer scale on {conn}.",
        "res.notice_failed": "Could not apply display mode: {err}",
    },
    "zh-CN": {
        "res.sec_title": "屏幕分辨率、刷新率与方向",
        "res.display_lbl": "显示器:",
        "res.resolution_lbl": "分辨率:",
        "res.refresh_lbl": "刷新率:",
        "res.orientation_lbl": "方向:",
        "res.recommended": "(推荐)",
        "res.scale_lock_note": "依据 ADR-0003，物理显示缩放将始终锁定为 100% (1.0× 整数缩放)。",
        "res.btn_apply": "应用分辨率",
        "res.unavailable": "未检测到 gdctl；请打开 GNOME 显示设置调整分辨率。",
        "res.orient.normal": "横向",
        "res.orient.90": "纵向",
        "res.orient.180": "横向(翻转)",
        "res.orient.270": "纵向(翻转)",
        "res.notice_applied": "已在 {conn} 应用 {mode} ({orient})，保持 100% 整数缩放。",
        "res.notice_failed": "无法应用显示模式：{err}",
    },
    "zh-TW": {
        "res.sec_title": "螢幕解析度、更新頻率與方向",
        "res.display_lbl": "顯示器:",
        "res.resolution_lbl": "解析度:",
        "res.refresh_lbl": "更新頻率:",
        "res.orientation_lbl": "方向:",
        "res.recommended": "(建議)",
        "res.scale_lock_note": "依據 ADR-0003，實體顯示縮放將維持鎖定在 100% (1.0× 整數縮放)。",
        "res.btn_apply": "套用解析度",
        "res.unavailable": "找不到 gdctl；請開啟 GNOME 顯示設定調整解析度。",
        "res.orient.normal": "橫向",
        "res.orient.90": "直向",
        "res.orient.180": "橫向(翻轉)",
        "res.orient.270": "直向(翻轉)",
        "res.notice_applied": "已在 {conn} 套用 {mode} ({orient})，維持 100% 整數縮放。",
        "res.notice_failed": "無法套用顯示模式：{err}",
    },
    "ja": {
        "res.sec_title": "画面の解像度、リフレッシュ レート、向き",
        "res.display_lbl": "ディスプレイ:",
        "res.resolution_lbl": "解像度:",
        "res.refresh_lbl": "リフレッシュ レート:",
        "res.orientation_lbl": "向き:",
        "res.recommended": "(推奨)",
        "res.scale_lock_note": "ADR-0003 に従い、物理スケールは 100% (1.0× 整数) にロックされます。",
        "res.btn_apply": "解像度を適用",
        "res.unavailable": "gdctl が利用できません。GNOME ディスプレイ設定を使用してください。",
        "res.orient.normal": "横",
        "res.orient.90": "縦",
        "res.orient.180": "横 (反対向き)",
        "res.orient.270": "縦 (反対向き)",
        "res.notice_applied": "{conn} に {mode} ({orient}) を 100% 整数スケールで適用しました。",
        "res.notice_failed": "ディスプレイ モードを適用できませんでした: {err}",
    },
    "ko": {
        "res.sec_title": "화면 해상도, 주사율 및 방향",
        "res.display_lbl": "디스플레이:",
        "res.resolution_lbl": "해상도:",
        "res.refresh_lbl": "주사율:",
        "res.orientation_lbl": "방향:",
        "res.recommended": "(권장)",
        "res.scale_lock_note": "ADR-0003에 따라 물리적 배율은 100% (1.0× 정수)로 고정됩니다.",
        "res.btn_apply": "해상도 적용",
        "res.unavailable": "gdctl을 사용할 수 없습니다. GNOME 디스플레이 설정에서 변경하십시오.",
        "res.orient.normal": "가로",
        "res.orient.90": "세로",
        "res.orient.180": "가로(대칭 이동)",
        "res.orient.270": "세로(대칭 이동)",
        "res.notice_applied": "{conn}에 {mode} ({orient}) 모드를 100% 정수 배율로 적용했습니다.",
        "res.notice_failed": "디스플레이 모드를 적용할 수 없습니다: {err}",
    },
}

_GDCTL_ORIENTATIONS: tuple[tuple[str, str], ...] = (
    ("normal", "res.orient.normal"),
    ("90", "res.orient.90"),
    ("180", "res.orient.180"),
    ("270", "res.orient.270"),
)

_GDCTL_TRANSFORM_INT_TO_STR: dict[int, str] = {
    0: "normal",
    1: "90",
    2: "180",
    3: "270",
}

_GDCTL_MODE_RE = re.compile(r"(\d+)x(\d+)@([0-9]+(?:\.[0-9]+)?)")


def parse_gdctl_show_output(stdout: str) -> dict[str, Any]:
    """
    Parse Mutter 48/49 `gdctl show` / `gdctl show --modes` tree output.
    Returns `{"monitors": {connector: {...}}, "logical_monitors": [...]}`.
    """
    monitors: dict[str, dict[str, Any]] = {}
    logical_monitors: list[dict[str, Any]] = []

    section = ""
    cur_mon: dict[str, Any] | None = None
    in_current_mode = False
    cur_lm: dict[str, Any] | None = None
    in_lm_mons = False

    for raw_line in (stdout or "").splitlines():
        cleaned = re.sub(r"^[\s│├└─|`+-]+", "", raw_line).strip()
        if not cleaned:
            continue
        if cleaned.startswith("Monitors:") and section != "logical":
            section = "monitors"
            cur_mon = None
            in_current_mode = False
            continue
        if cleaned.startswith("Logical monitors:"):
            section = "logical"
            cur_mon = None
            in_current_mode = False
            cur_lm = None
            in_lm_mons = False
            continue

        if section == "monitors":
            m_mon = re.match(r"Monitor\s+([A-Za-z][A-Za-z0-9._-]+)(?:\s*\((.*?)\))?", cleaned)
            if m_mon:
                conn = m_mon.group(1)
                title = (m_mon.group(2) or conn).strip()
                cur_mon = {
                    "connector": conn,
                    "title": title,
                    "current_mode": "",
                    "preferred_mode": "",
                    "modes": [],
                    "transform": "normal",
                    "primary": False,
                    "x": 0,
                    "y": 0,
                }
                monitors[conn] = cur_mon
                in_current_mode = False
                continue
            if cur_mon is None:
                continue
            if cleaned.startswith("Current mode"):
                in_current_mode = True
                continue
            if cleaned.startswith(("Preferences", "Modes", "Vendor:", "Product:", "Serial:")):
                in_current_mode = False
                continue
            m_mode = _GDCTL_MODE_RE.search(cleaned)
            if m_mode:
                w = int(m_mode.group(1))
                h = int(m_mode.group(2))
                hz_str = m_mode.group(3)
                mode_id = f"{w}x{h}@{hz_str}"
                low = cleaned.lower()
                is_cur = in_current_mode or "current" in low
                is_pref = "preferred" in low
                if is_cur:
                    cur_mon["current_mode"] = mode_id
                if is_pref:
                    cur_mon["preferred_mode"] = mode_id
                existing = next((x for x in cur_mon["modes"] if x["id"] == mode_id), None)
                if existing is None:
                    cur_mon["modes"].append(
                        {
                            "id": mode_id,
                            "width": w,
                            "height": h,
                            "refresh_hz": float(hz_str),
                            "is_current": is_cur,
                            "is_preferred": is_pref,
                        }
                    )
                else:
                    if is_cur:
                        existing["is_current"] = True
                    if is_pref:
                        existing["is_preferred"] = True
                if in_current_mode:
                    in_current_mode = False
                continue

        elif section == "logical":
            if re.match(r"Logical monitor #\d+", cleaned):
                cur_lm = {
                    "x": 0,
                    "y": 0,
                    "scale": 1.0,
                    "transform": "normal",
                    "primary": False,
                    "connectors": [],
                }
                logical_monitors.append(cur_lm)
                in_lm_mons = False
                continue
            if cur_lm is None:
                continue
            m_pos = re.search(r"Position:\s*\((-?\d+),\s*(-?\d+)\)", cleaned)
            if m_pos:
                cur_lm["x"] = int(m_pos.group(1))
                cur_lm["y"] = int(m_pos.group(2))
                continue
            m_sc = re.search(r"Scale:\s*([0-9.]+)", cleaned)
            if m_sc:
                cur_lm["scale"] = float(m_sc.group(1))
                continue
            m_tr = re.search(r"Transform:\s*([A-Za-z0-9_-]+)", cleaned)
            if m_tr:
                cur_lm["transform"] = m_tr.group(1).strip().lower()
                continue
            if "Primary: yes" in cleaned:
                cur_lm["primary"] = True
                continue
            if re.match(r"Monitors:\s*\(\d+\)", cleaned):
                in_lm_mons = True
                continue
            if in_lm_mons:
                m_conn = re.match(r"([A-Za-z][A-Za-z0-9._-]+)\s*(?:\(|$)", cleaned)
                if m_conn:
                    conn = m_conn.group(1)
                    cur_lm["connectors"].append(conn)
                    if conn in monitors:
                        monitors[conn]["transform"] = cur_lm["transform"]
                        monitors[conn]["primary"] = cur_lm["primary"]
                        monitors[conn]["x"] = cur_lm["x"]
                        monitors[conn]["y"] = cur_lm["y"]

    return {"monitors": monitors, "logical_monitors": logical_monitors}


def _probe_mutter_all_modes() -> dict[str, list[dict[str, Any]]]:
    """Optional D-Bus fallback to collect every mode per connector from Mutter DisplayConfig."""
    modes_by_conn: dict[str, list[dict[str, Any]]] = {}
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        res = bus.call_sync(
            "org.gnome.Mutter.DisplayConfig",
            "/org/gnome/Mutter/DisplayConfig",
            "org.gnome.Mutter.DisplayConfig",
            "GetCurrentState",
            None,
            None,
            Gio.DBusCallFlags.NONE,
            400,
            None,
        )
        if res is None:
            return modes_by_conn
        unpacked = res.unpack()
        if not isinstance(unpacked, tuple) or len(unpacked) < 2:
            return modes_by_conn
        for mon in unpacked[1]:
            spec, modes = mon[0], mon[1]
            conn = str(spec[0])
            out: list[dict[str, Any]] = []
            for mode in modes:
                m_id = str(mode[0])
                w = int(mode[1])
                h = int(mode[2])
                hz = float(mode[3])
                m_props = mode[6] if len(mode) > 6 and isinstance(mode[6], dict) else {}
                out.append(
                    {
                        "id": m_id,
                        "width": w,
                        "height": h,
                        "refresh_hz": hz,
                        "is_current": bool(m_props.get("is-current")),
                        "is_preferred": bool(m_props.get("is-preferred")),
                    }
                )
            if out:
                modes_by_conn[conn] = out
    except Exception:
        pass
    return modes_by_conn


def collect_gdctl_display_modes(
    monitors_fallback: Sequence[Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Query `gdctl show --modes` (with `gdctl show` & Mutter D-Bus enrichment)."""
    has_gdctl = bool(shutil.which("gdctl"))
    parsed: dict[str, Any] = {"monitors": {}, "logical_monitors": []}
    if has_gdctl:
        for cmd in (["gdctl", "show", "--modes"], ["gdctl", "show"]):
            try:
                proc = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    timeout=3,
                    check=False,
                )
                if proc.returncode == 0 and proc.stdout:
                    parsed = parse_gdctl_show_output(proc.stdout)
                    break
            except Exception:
                continue

    dbus_modes = _probe_mutter_all_modes()
    for conn, dmodes in dbus_modes.items():
        if conn not in parsed["monitors"]:
            parsed["monitors"][conn] = {
                "connector": conn,
                "title": conn,
                "current_mode": "",
                "preferred_mode": "",
                "modes": [],
                "transform": "normal",
                "primary": False,
                "x": 0,
                "y": 0,
            }
        mon_rec = parsed["monitors"][conn]
        if len(dmodes) > len(mon_rec["modes"]):
            mon_rec["modes"] = dmodes
        for dm in dmodes:
            if dm.get("is_current") and not mon_rec["current_mode"]:
                mon_rec["current_mode"] = dm["id"]
            if dm.get("is_preferred") and not mon_rec["preferred_mode"]:
                mon_rec["preferred_mode"] = dm["id"]

    # Ensure every monitor from collect_display_info() is represented
    for fb in monitors_fallback or ():
        conn = str(fb.get("connector") or "").strip()
        if not conn:
            continue
        if conn not in parsed["monitors"]:
            w = int(fb.get("phys_w") or fb.get("log_w") or 0)
            h = int(fb.get("phys_h") or fb.get("log_h") or 0)
            hz = float(fb.get("refresh_hz") or 60.0)
            mid = f"{w}x{h}@{hz:.3f}" if (w > 0 and h > 0) else ""
            tr = _GDCTL_TRANSFORM_INT_TO_STR.get(int(fb.get("transform", 0) or 0), "normal")
            parsed["monitors"][conn] = {
                "connector": conn,
                "title": str(fb.get("title") or conn),
                "current_mode": mid,
                "preferred_mode": mid,
                "modes": (
                    [{"id": mid, "width": w, "height": h, "refresh_hz": hz, "is_current": True, "is_preferred": True}]
                    if mid
                    else []
                ),
                "transform": tr,
                "primary": bool(fb.get("primary")),
                "x": int(fb.get("x", 0)),
                "y": int(fb.get("y", 0)),
            }

    parsed["has_gdctl"] = has_gdctl
    return parsed


def build_gdctl_mode_argv(
    gdctl_state: Mapping[str, Any],
    target_connector: str,
    mode_id: str,
    transform: str = "normal",
    *,
    persistent: bool = True,
) -> list[str] | None:
    """
    Build a `gdctl set -P ... --scale 1` command for changing resolution/refresh/orientation
    while strictly preserving ADR-0003 100% integer physical scale lock across all monitors.
    """
    conn_target = (target_connector or "").strip()
    mode_clean = (mode_id or "").strip()
    if not conn_target or not mode_clean:
        return None

    tr_clean = (transform or "normal").strip().lower()
    if tr_clean not in ("normal", "90", "180", "270", "flipped", "flipped-90", "flipped-180", "flipped-270"):
        tr_clean = "normal"

    argv: list[str] = ["gdctl", "set"]
    if persistent:
        argv.append("-P")

    lms = list(gdctl_state.get("logical_monitors") or [])
    mons_map = gdctl_state.get("monitors") or {}
    found_target = False

    if lms:
        for lm in lms:
            conns = [str(c).strip() for c in (lm.get("connectors") or []) if str(c).strip()]
            if not conns:
                continue
            has_target = conn_target in conns
            if has_target:
                found_target = True
            argv.append("-L")
            for c in conns:
                argv.extend(["-M", c])
                if c == conn_target:
                    argv.extend(["--mode", mode_clean])
                else:
                    cur_m = str((mons_map.get(c) or {}).get("current_mode") or "").strip()
                    if cur_m:
                        argv.extend(["--mode", cur_m])
            # ADR-0003 strict invariant: ALWAYS lock Wayland physical scale to 1 (100% integer)
            argv.extend(["--scale", "1"])
            if lm.get("primary"):
                argv.append("--primary")
            use_tr = tr_clean if has_target else str(lm.get("transform") or "normal").strip().lower()
            if use_tr and use_tr != "normal":
                argv.extend(["--transform", use_tr])
            if len(lms) > 1:
                argv.extend(["--x", str(int(lm.get("x", 0))), "--y", str(int(lm.get("y", 0)))])

    if not found_target:
        argv = ["gdctl", "set"]
        if persistent:
            argv.append("-P")
        argv.extend(["-L", "-M", conn_target, "--mode", mode_clean, "--scale", "1", "--primary"])
        if tr_clean != "normal":
            argv.extend(["--transform", tr_clean])

    return argv


def rebuild_sound_page(win: Any, *, from_personalization: bool = False) -> None:
    ensure_controlpanel_css()
    container = win._page_containers["sound"]
    _clear_box(container)
    t = win.i18n.t
    lang = getattr(win.i18n, "lang", None)
    win._sound_from_personalization = bool(from_personalization)

    audio = collect_audio_state()
    schemes = discover_sound_schemes(lang=lang)
    active_scheme_id, active_scheme_label = get_active_sound_scheme_summary()

    def _refresh_self() -> None:
        if getattr(win, "current_page", "") in ("sound", "personalization_sound"):
            rebuild_sound_page(win, from_personalization=from_personalization)

    if from_personalization:
        primary_links = [
            (t("snd.back_personalization"), lambda: win.navigate("personalization"), False),
            (t("app.sound"), lambda: None, True),
            (t("snd.hub.change_sounds"), lambda: open_sound_properties_dialog(win, "sounds", on_applied=_refresh_self), False),
            (t("snd.hub.manage_devices"), lambda: open_sound_properties_dialog(win, "playback", on_applied=_refresh_self), False),
            (t("mouse.open_pointers_link"), lambda: open_mouse_properties_dialog(win, "pointers"), False),
            (t("snd.btn_gnome"), lambda: win._dispatch_action(("gcc", "sound")), False),
        ]
        see_also_links = [
            (t("app.display"), lambda: win.navigate("display")),
            (t("app.mouse"), lambda: win.navigate("mouse")),
            (t("app.power"), lambda: win.navigate("power")),
            (t("app.default_programs"), lambda: win.navigate("default_programs")),
        ]
    else:
        primary_links = [
            (t("app.sound"), lambda: None, True),
            (t("snd.hub.manage_devices"), lambda: open_sound_properties_dialog(win, "playback", on_applied=_refresh_self), False),
            (t("snd.hub.change_sounds"), lambda: open_sound_properties_dialog(win, "sounds", on_applied=_refresh_self), False),
            (t("app.devmgmt"), lambda: open_device_manager_dialog(win), False),
            (t("app.display"), lambda: win.navigate("display"), False),
            (t("app.mouse"), lambda: win.navigate("mouse"), False),
            (t("snd.btn_gnome"), lambda: win._dispatch_action(("gcc", "sound")), False),
        ]
        see_also_links = [
            (t("app.personalization"), lambda: win.navigate("personalization")),
            (t("app.power"), lambda: win.navigate("power")),
            (t("app.default_programs"), lambda: win.navigate("default_programs")),
        ]

    shell, pane = win._make_subpage_shell(
        "sound",
        primary_links=primary_links,
        see_also_links=see_also_links,
    )
    container.append(shell)

    # Top Win7 blue heading (zero modern pills / zero rounded white cards)
    hdr_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
    title = Gtk.Label(label=t("snd.title"), xalign=0.0)
    title.add_css_class("cp-page-title")
    title.set_hexpand(True)
    hdr_row.append(title)
    if from_personalization:
        back_pers_btn = Gtk.Button(label=t("snd.back_personalization"))
        back_pers_btn.add_css_class("cp-win7-link")
        back_pers_btn.set_valign(Gtk.Align.CENTER)
        back_pers_btn.set_cursor_from_name("pointer")
        back_pers_btn.connect("clicked", lambda _b: win.navigate("personalization"))
        hdr_row.append(back_pers_btn)
    pane.append(hdr_row)

    sub = Gtk.Label(label=t("snd.subtitle"), xalign=0.0)
    sub.add_css_class("cp-page-subtitle")
    sub.set_wrap(True)
    pane.append(sub)

    if not audio["available"]:
        warn = Gtk.Label(label=t("snd.backend_unavailable"), xalign=0.0)
        warn.add_css_class("cp-notice-bar")
        warn.set_wrap(True)
        pane.append(warn)

    # Classic Win7 Control Panel flat action hub -> direct 1-click launch to 4-tab mmsys.cpl dialog
    hub_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
    hub_box.set_margin_top(6)
    hub_box.append(
        _make_win7_action_entry(
            "aero7-cp-sound",
            t("snd.hub.change_sounds"),
            t("snd.hub.change_sounds_desc"),
            lambda: open_sound_properties_dialog(win, 2, on_applied=_refresh_self),
            icon_size=36,
            fallback="audio-x-generic",
            icon_widget=_make_win7_hw_cairo_icon("sound_schemes", 36),
        )
    )
    hub_box.append(
        _make_win7_action_entry(
            "aero7-cp-sound",
            t("snd.hub.manage_devices"),
            t("snd.hub.manage_devices_desc"),
            lambda: open_sound_properties_dialog(win, 0, on_applied=_refresh_self),
            icon_size=36,
            fallback="audio-x-generic",
            icon_widget=_make_win7_hw_cairo_icon("sound_devices", 36),
        )
    )
    hub_box.append(
        _make_win7_action_entry(
            "aero7-cp-sound",
            t("snd.hub.adjust_volume"),
            t("snd.hub.adjust_volume_desc"),
            lambda: open_sound_properties_dialog(win, 0, on_applied=_refresh_self),
            icon_size=36,
            fallback="audio-x-generic",
            icon_widget=_make_win7_hw_cairo_icon("sound_volume", 36),
        )
    )
    pane.append(hub_box)

    # Direct secondary Win7 tab shortcuts (Recording=1 / Communications=3)
    sub_links = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
    sub_links.set_margin_start(49)
    for lbl_k, tab_idx in (
        ("snd.hub.recording_link", 1),
        ("snd.hub.comm_link", 3),
    ):
        lb = Gtk.Button(label=t(lbl_k))
        lb.add_css_class("cp-win7-link")
        lb.set_cursor_from_name("pointer")
        lb.connect("clicked", lambda _b, ti=tab_idx: open_sound_properties_dialog(win, ti, on_applied=_refresh_self))
        sub_links.append(lb)
    pane.append(sub_links)

    # Clean flat Win7 section: Live Audio Summary & Quick Sound Scheme Switch (zero cards / zero pills)
    pane.append(win._make_section_header(t("snd.hub.quick_summary")))

    summary_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    summary_box.add_css_class("hw-win7-flat-block")

    backend = audio["backend"]
    def_sink = next((d for d in audio["sinks"] if d.get("default")), None)
    def_sink_name = def_sink["name"] if def_sink else (audio["sinks"][0]["name"] if audio["sinks"] else t("snd.no_devices"))
    def_src = next((d for d in audio["sources"] if d.get("default")), None)
    def_src_name = def_src["name"] if def_src else (audio["sources"][0]["name"] if audio["sources"] else t("snd.no_devices"))

    summary_box.append(win._make_kv_row(t("snd.sec_output"), def_sink_name, strong=True))

    # Flat Output Volume Row with authentic Win7 shield scale
    out_vol = int(audio["output_vol"])
    out_muted = bool(audio["output_muted"])
    vol_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
    vlbl = Gtk.Label(label=t("snd.volume_label"), xalign=0.0)
    vlbl.add_css_class("cp-field-key")
    vol_row.append(vlbl)

    sc = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0.0, 100.0, 1.0)
    sc.add_css_class("aero7-win7-scale")
    sc.set_draw_value(False)
    sc.set_digits(0)
    sc.set_hexpand(True)
    sc.set_value(min(100, max(0, out_vol)))
    sc.set_sensitive(audio["available"])
    vol_row.append(sc)

    pct_lbl = Gtk.Label(label=f"{out_vol}%", xalign=1.0)
    pct_lbl.add_css_class("cp-slider-val")
    vol_row.append(pct_lbl)

    mute_btn = Gtk.ToggleButton()
    mute_btn.add_css_class("aero7-win7-btn")
    mute_btn.add_css_class("cp-mute-btn")
    mute_btn.set_active(out_muted)
    mute_btn.set_sensitive(audio["available"])

    def _sync_mute_btn(is_m: bool) -> None:
        bx = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        bx.append(Gtk.Image.new_from_icon_name("audio-volume-muted-symbolic" if is_m else "audio-volume-high-symbolic"))
        bx.append(Gtk.Label(label=t("snd.muted") if is_m else t("snd.unmuted")))
        mute_btn.set_child(bx)
        if is_m:
            mute_btn.add_css_class("is-muted")
        else:
            mute_btn.remove_css_class("is-muted")

    _sync_mute_btn(out_muted)
    vol_row.append(mute_btn)

    test_btn = Gtk.Button(label=t("snd.test_tone"))
    test_btn.add_css_class("aero7-win7-btn")
    test_btn.set_sensitive(audio["available"])
    test_btn.connect(
        "clicked",
        lambda _b: play_sound_event_async(
            "Aero7-Sounds" if get_active_sound_scheme_summary()[0] == NO_SOUNDS_SCHEME_ID else get_active_sound_scheme_summary()[0],
            "audio-volume-change",
            on_error=lambda code: win._show_notice(
                t("snd.notice_player_missing") if code == "player_missing" else t("snd.notice_event_missing", ev="audio-volume-change")
            ),
        ),
    )
    vol_row.append(test_btn)
    summary_box.append(vol_row)

    def _on_vol_changed(scale: Gtk.Scale) -> None:
        val = int(round(scale.get_value()))
        pct_lbl.set_text(f"{val}%")
        if win._syncing or not audio["available"]:
            return
        _schedule_debounced(
            win,
            "snd_out_vol",
            45,
            lambda v=val: threading.Thread(target=_apply_audio_volume, args=(backend, False, v), daemon=True).start(),
        )

    sc.connect("value-changed", _on_vol_changed)

    def _on_mute_toggled(btn: Gtk.ToggleButton) -> None:
        is_m = btn.get_active()
        _sync_mute_btn(is_m)
        if win._syncing or not audio["available"]:
            return
        threading.Thread(target=_apply_audio_mute, args=(backend, False, is_m), daemon=True).start()

    mute_btn.connect("toggled", _on_mute_toggled)

    summary_box.append(win._make_kv_row(t("snd.sec_input"), f"{def_src_name} ({audio['input_vol']}%)"))

    # Quick Sound Scheme Switcher Row (flat on white)
    scheme_ids = [s["id"] for s in schemes]
    if active_scheme_id not in scheme_ids:
        schemes.append({"id": active_scheme_id, "label": active_scheme_label or active_scheme_id, "kind": "system", "builtin": True, "count": 0})
        scheme_ids.append(active_scheme_id)

    sch_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
    sch_row.set_margin_top(4)
    sch_k = Gtk.Label(label=t("snd.scheme_label"), xalign=0.0)
    sch_k.add_css_class("cp-field-key")
    sch_row.append(sch_k)

    sch_dd = Gtk.DropDown.new_from_strings([str(s["label"]) for s in schemes])
    sch_dd.add_css_class("cp-dropdown")
    sch_dd.set_hexpand(True)
    sch_dd.set_selected(scheme_ids.index(active_scheme_id) if active_scheme_id in scheme_ids else 0)
    sch_row.append(sch_dd)

    cust_link = Gtk.Button(label=t("snd.hub.customize_events_link"))
    cust_link.add_css_class("cp-win7-link")
    cust_link.set_valign(Gtk.Align.CENTER)
    cust_link.set_cursor_from_name("pointer")
    cust_link.connect("clicked", lambda _b: open_sound_properties_dialog(win, "sounds", on_applied=_refresh_self))
    sch_row.append(cust_link)
    summary_box.append(sch_row)

    def _on_quick_scheme(drop: Gtk.DropDown, _pspec: Any) -> None:
        if win._syncing:
            return
        idx = drop.get_selected()
        if 0 <= idx < len(schemes):
            chosen = schemes[idx]
            apply_sound_scheme(chosen["id"])
            win._show_notice(t("snd.notice_scheme_set", name=chosen["label"]))

    sch_dd.connect("notify::selected", _on_quick_scheme)

    # Flat Startup sound checkbox + plain text engine note (no pills)
    st_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
    st_row.set_margin_start(160)
    startup_chk = Gtk.CheckButton(label=t("snd.play_startup_sound"))
    startup_chk.set_active(is_startup_sound_enabled())

    def _on_startup_chk(chk: Gtk.CheckButton) -> None:
        if win._syncing:
            return
        en = chk.get_active()
        cur_sid, _ = get_active_sound_scheme_summary()
        set_startup_sound_enabled(en, scheme_id=cur_sid)
        win._show_notice(t("snd.notice_startup_on") if en else t("snd.notice_startup_off"))

    startup_chk.connect("toggled", _on_startup_chk)
    st_row.append(startup_chk)
    summary_box.append(st_row)

    if audio["available"]:
        eng_lbl = Gtk.Label(
            label=t("snd.backend_fmt", backend=audio["backend"]),
            xalign=0.0,
        )
        eng_lbl.add_css_class("hw-win7-meta-text")
        eng_lbl.set_margin_start(160)
        summary_box.append(eng_lbl)

    pane.append(summary_box)


def rebuild_display_page(win: Any) -> None:
    ensure_controlpanel_css()
    container = win._page_containers["display"]
    _clear_box(container)
    t = win.i18n.t

    dinfo = collect_display_info()
    monitors: list[dict[str, Any]] = dinfo["monitors"]
    iface_gs = load_gsettings_schema("org.gnome.desktop.interface")
    color_gs = load_gsettings_schema("org.gnome.settings-daemon.plugins.color")

    shell, pane = win._make_subpage_shell(
        "display",
        primary_links=[
            (t("disp.sidebar_resolution"), lambda: win._dispatch_action(("gcc", "display")), False),
            (t("disp.sidebar_settings"), lambda: win._dispatch_action(("gcc", "display")), False),
            (t("app.display"), lambda: None, True),
            (t("app.sound"), lambda: win.navigate("sound"), False),
            (t("app.mouse"), lambda: win.navigate("mouse"), False),
        ],
        see_also_links=[
            (t("app.personalization"), lambda: win.navigate("personalization")),
            (t("app.power"), lambda: win.navigate("power")),
            (t("app.system"), lambda: win.navigate("system")),
        ],
    )
    container.append(shell)

    # 1:1 Win7 Display Top Heading ("Make it easier to read what's on your screen") — pure white, zero cards/pills
    title = Gtk.Label(label=t("disp.win7_heading"), xalign=0.0)
    title.add_css_class("cp-page-title")
    pane.append(title)

    intro = Gtk.Label(label=t("disp.win7_intro"), xalign=0.0)
    intro.add_css_class("cp-field-val")
    intro.set_wrap(True)
    pane.append(intro)

    has_iface = _schema_has_key(iface_gs, "text-scaling-factor")
    can_scale = has_iface
    applied_scale = resolve_decoupled_text_scale(iface_gs)

    applied_ref: list[float] = [applied_scale]
    pending_ref: list[float] = [applied_scale]

    # Classic Win7 2-column scaling selector (5 curated crisp integer-pixel text presets on left + Preview graphic on right)
    # ADR-0003 L10-L12: Screen physical scale is locked to 100% integer (built-in Win7 125% UI geometry);
    # text size is strictly decoupled and restricted to verified integer-DPI / integer-pixel presets only.
    main_cols = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=28)
    main_cols.set_margin_top(12)
    main_cols.set_margin_bottom(8)

    radio_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    radio_col.set_margin_start(8)
    radio_col.set_size_request(264, -1)
    radio_col.set_valign(Gtk.Align.START)

    scale_radios: dict[float, Gtk.CheckButton] = {}
    scale_label_classes = {
        1.00: "hw-disp-scale-100",
        1.166667: "hw-disp-scale-117",
        1.25: "hw-disp-scale-125",
        1.333333: "hw-disp-scale-133",
        1.50: "hw-disp-scale-150",
    }
    group_leader: Gtk.CheckButton | None = None

    preview_da = _make_display_scale_preview_widget(lambda: pending_ref[0])

    apply_btn = Gtk.Button(label=t("disp.btn_apply"))
    apply_btn.add_css_class("aero7-win7-btn")
    apply_btn.set_size_request(78, 24)
    apply_btn.set_sensitive(False)

    desc_lbl = Gtk.Label(label="", xalign=0.0)
    desc_lbl.add_css_class("hw-win7-meta-text")
    desc_lbl.set_wrap(True)
    desc_lbl.set_margin_top(4)

    def _update_preset_desc(val: float) -> None:
        _fac, dpi, px_h, _tk, dk = resolve_curated_text_scale_meta(val)
        desc_lbl.set_text(t("disp.text_size_note", px=px_h, dpi=dpi, desc=t(dk)))

    _update_preset_desc(applied_scale)

    def _sync_scale_ui(val: float) -> None:
        snapped = snap_to_curated_text_scale(val)
        pending_ref[0] = snapped
        prev = win._syncing
        win._syncing = True
        try:
            for pf, rad in scale_radios.items():
                if abs(snapped - pf) < 0.01:
                    rad.set_active(True)
            _update_preset_desc(snapped)
            preview_da.queue_draw()
            apply_btn.set_sensitive(can_scale and abs(snapped - applied_ref[0]) >= 0.005)
        finally:
            win._syncing = prev

    for preset_val, _dpi, _px_h, title_key, _desc_key in CURATED_TEXT_SCALE_PRESETS:
        rad = Gtk.CheckButton()
        rad.add_css_class("hw-win7-radio")
        rad_lbl = Gtk.Label(label=t(title_key), xalign=0.0)
        rad_lbl.add_css_class(scale_label_classes.get(preset_val, "hw-disp-scale-100"))
        rad.set_child(rad_lbl)
        if group_leader is None:
            group_leader = rad
        else:
            rad.set_group(group_leader)
        rad.set_active(abs(applied_scale - preset_val) < 0.01)
        rad.set_sensitive(can_scale)

        def _on_preset_toggled(btn: Gtk.CheckButton, pv: float = preset_val) -> None:
            if win._syncing or not btn.get_active():
                return
            _sync_scale_ui(pv)

        rad.connect("toggled", _on_preset_toggled)
        scale_radios[preset_val] = rad
        radio_col.append(rad)

    radio_col.append(desc_lbl)
    main_cols.append(radio_col)

    # Right column: "Preview" heading with inline extending thin rule + light-blue Aero mini desktop
    prev_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    prev_col.set_hexpand(True)
    prev_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    prev_lbl = Gtk.Label(label=t("disp.preview_label"), xalign=0.0)
    prev_lbl.add_css_class("hw-disp-preview-hdr")
    prev_hdr.append(prev_lbl)
    prev_rule = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
    prev_rule.add_css_class("hw-win7-preview-rule")
    prev_rule.set_hexpand(True)
    prev_rule.set_valign(Gtk.Align.CENTER)
    prev_hdr.append(prev_rule)
    prev_col.append(prev_hdr)
    prev_col.append(preview_da)
    main_cols.append(prev_col)
    pane.append(main_cols)

    # Thin horizontal separator line + Screen 100% Integer Lock status + Win7 "Apply" / "Restore 2K Default" actions
    rule_sep = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
    rule_sep.add_css_class("hw-win7-hrule")
    pane.append(rule_sep)

    has_non_1x = any(abs(float(m.get("scale") or 1.0) - 1.0) > 0.02 for m in monitors)
    screen_locked_clean = (not dinfo["fractional"]) and (not has_non_1x)

    apply_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
    dpi_lbl = Gtk.Label(
        label=t("disp.session_fmt", session=dinfo["session"], count=len(monitors))
        + "   •   "
        + (t("disp.screen_lock_ok") if screen_locked_clean else t("disp.screen_lock_warn")),
        xalign=0.0,
    )
    dpi_lbl.add_css_class("hw-win7-meta-text")
    dpi_lbl.set_hexpand(True)
    dpi_lbl.set_wrap(True)
    dpi_lbl.set_valign(Gtk.Align.CENTER)
    apply_row.append(dpi_lbl)

    def _schedule_display_refresh(timer_key: str, delay_ms: int) -> None:
        def _refresh() -> None:
            if getattr(win, "_destroyed", False) or container.get_root() is None:
                return
            if getattr(win, "current_page", "") == "display":
                rebuild_display_page(win)

        _schedule_debounced(win, timer_key, delay_ms, _refresh)

    if not screen_locked_clean:
        btn_lock_100 = Gtk.Button(label=t("disp.btn_lock_100"))
        btn_lock_100.add_css_class("aero7-win7-btn")

        def _on_lock_100(_b: Gtk.Button) -> None:
            latest_dinfo = collect_display_info()
            enforce_integer_100_screen_scale(latest_dinfo, win.gsettings)
            win._show_notice(t("disp.notice_locked_100"))
            _schedule_display_refresh("display_lock100_refresh", 350)

        btn_lock_100.connect("clicked", _on_lock_100)
        apply_row.append(btn_lock_100)

    def _commit_text_scale(*_args: Any) -> None:
        val = pending_ref[0]
        applied_val = apply_decoupled_text_scale(val, iface_gs)
        applied_ref[0] = applied_val
        apply_btn.set_sensitive(False)
        _fac, _dpi, px_h, _tk, _dk = resolve_curated_text_scale_meta(applied_val)
        win._show_notice(t("disp.notice_scale_applied", pct=int(round(applied_val * 100)), px=px_h))

    btn_reset_sc = Gtk.Button(label=t("disp.scale_reset_2k"))
    btn_reset_sc.add_css_class("aero7-win7-btn")
    btn_reset_sc.set_sensitive(can_scale)
    btn_reset_sc.connect(
        "clicked",
        lambda _b: (_sync_scale_ui(DEFAULT_RECOMMENDED_TEXT_SCALE), _commit_text_scale()),
    )
    apply_row.append(btn_reset_sc)

    apply_btn.connect("clicked", _commit_text_scale)
    apply_row.append(apply_btn)
    pane.append(apply_row)

    # Section 2: Connected Displays & Monitor Topology (flat on white, zero rounded cards/badges)
    pane.append(win._make_section_header(t("disp.sec_monitors")))
    pane.append(make_monitor_topology_widget(monitors))

    if not monitors:
        empty = Gtk.Label(label=t("disp.no_monitors"), xalign=0.0)
        empty.add_css_class("cp-page-subtitle")
        pane.append(empty)
    else:
        for mon in monitors:
            mblock = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            mblock.add_css_class("cp-win7-section")
            prim_tag = f"  [{t('disp.primary_badge')}]" if mon["primary"] else ""
            if abs(mon["scale"] - 1.0) > 0.01:
                res_str = t(
                    "disp.logical_fmt",
                    phys_w=mon["phys_w"],
                    phys_h=mon["phys_h"],
                    log_w=mon["log_w"],
                    log_h=mon["log_h"],
                )
            else:
                res_str = f"{mon['phys_w']} × {mon['phys_h']}"
            ref_str = f"{mon['refresh_hz']:.2f} Hz" if mon["refresh_hz"] > 0 else t("disp.unknown")
            spec_str = (
                f"{res_str}   •   {int(round(mon['scale'] * 100))}%   •   {ref_str}   •   ({mon['x']}, {mon['y']})"
            )
            if mon["diag_in"] > 0:
                spec_str += f"   •   {mon['diag_in']}\" ({mon['w_mm']} × {mon['h_mm']} mm)"
            mblock.append(
                win._make_kv_row(
                    f"{mon['index']}. {mon['title']} ({mon['connector']}){prim_tag}",
                    spec_str,
                    strong=bool(mon["primary"]),
                )
            )
            pane.append(mblock)

    # Section 2b: Native Resolution / Refresh Rate / Orientation Selector (`gdctl set -P --scale 1`, ADR-0003)
    mt = BaseI18n(_DISPLAY_MODE_STRINGS, getattr(win, "gsettings", None)).t
    pane.append(win._make_section_header(mt("res.sec_title")))

    gdctl_state = collect_gdctl_display_modes(monitors)
    mode_block = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=7)
    mode_block.add_css_class("hw-win7-flat-block")

    has_gdctl = bool(gdctl_state.get("has_gdctl"))
    avail_conns = [
        c for c, rec in (gdctl_state.get("monitors") or {}).items()
        if rec.get("modes")
    ]

    if not has_gdctl:
        gd_warn = Gtk.Label(label=mt("res.unavailable"), xalign=0.0)
        gd_warn.add_css_class("cp-notice-bar")
        gd_warn.set_wrap(True)
        mode_block.append(gd_warn)

    if avail_conns:
        mon_map: dict[str, dict[str, Any]] = gdctl_state["monitors"]
        conn_labels = [
            f"{mon_map[c].get('title') or c} ({c})" for c in avail_conns
        ]
        # Default to primary monitor if present
        init_conn_idx = next(
            (i for i, c in enumerate(avail_conns) if mon_map[c].get("primary")),
            0,
        )

        res_grid = Gtk.Grid()
        res_grid.set_column_spacing(12)
        res_grid.set_row_spacing(6)
        mode_block.append(res_grid)

        def _grid_lbl(text: str, row: int) -> None:
            lb = Gtk.Label(label=text, xalign=0.0)
            lb.add_css_class("cp-field-key")
            lb.set_size_request(116, -1)
            res_grid.attach(lb, 0, row, 1, 1)

        _grid_lbl(mt("res.display_lbl"), 0)
        dd_disp = Gtk.DropDown.new_from_strings(conn_labels)
        dd_disp.add_css_class("cp-dropdown")
        dd_disp.set_hexpand(True)
        dd_disp.set_selected(init_conn_idx)
        dd_disp.set_sensitive(len(avail_conns) > 1)
        res_grid.attach(dd_disp, 1, 0, 1, 1)

        _grid_lbl(mt("res.resolution_lbl"), 1)
        dd_res = Gtk.DropDown.new_from_strings([])
        dd_res.add_css_class("cp-dropdown")
        dd_res.set_hexpand(True)
        dd_res.set_sensitive(has_gdctl)
        res_grid.attach(dd_res, 1, 1, 1, 1)

        _grid_lbl(mt("res.refresh_lbl"), 2)
        dd_hz = Gtk.DropDown.new_from_strings([])
        dd_hz.add_css_class("cp-dropdown")
        dd_hz.set_hexpand(True)
        dd_hz.set_sensitive(has_gdctl)
        res_grid.attach(dd_hz, 1, 2, 1, 1)

        _grid_lbl(mt("res.orientation_lbl"), 3)
        orient_codes = [code for code, _k in _GDCTL_ORIENTATIONS]
        orient_labels = [mt(k) for _code, k in _GDCTL_ORIENTATIONS]
        dd_orient = Gtk.DropDown.new_from_strings(orient_labels)
        dd_orient.add_css_class("cp-dropdown")
        dd_orient.set_hexpand(True)
        dd_orient.set_sensitive(has_gdctl)
        res_grid.attach(dd_orient, 1, 3, 1, 1)

        res_act_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        res_act_row.set_margin_top(4)
        lock_note = Gtk.Label(label=mt("res.scale_lock_note"), xalign=0.0)
        lock_note.add_css_class("hw-win7-meta-text")
        lock_note.set_hexpand(True)
        lock_note.set_wrap(True)
        lock_note.set_valign(Gtk.Align.CENTER)
        res_act_row.append(lock_note)

        btn_apply_res = Gtk.Button(label=mt("res.btn_apply"))
        btn_apply_res.add_css_class("aero7-win7-btn")
        btn_apply_res.set_sensitive(False)
        res_act_row.append(btn_apply_res)
        mode_block.append(res_act_row)

        mode_ui_state: dict[str, Any] = {
            "syncing": False,
            "conn": avail_conns[init_conn_idx],
            "res_list": [],       # list of (w, h)
            "hz_modes": [],       # list of mode dicts for active (w, h)
            "applied_mode_id": "",
            "applied_orient": "normal",
        }

        def _update_apply_sensitivity() -> None:
            if not has_gdctl:
                btn_apply_res.set_sensitive(False)
                return
            hz_idx = int(dd_hz.get_selected())
            or_idx = int(dd_orient.get_selected())
            hz_modes = mode_ui_state["hz_modes"]
            sel_mode_id = hz_modes[hz_idx]["id"] if 0 <= hz_idx < len(hz_modes) else ""
            sel_orient = orient_codes[or_idx] if 0 <= or_idx < len(orient_codes) else "normal"
            dirty = bool(sel_mode_id) and (
                sel_mode_id != mode_ui_state["applied_mode_id"]
                or sel_orient != mode_ui_state["applied_orient"]
            )
            btn_apply_res.set_sensitive(dirty)

        def _populate_hz_for_res(res_wh: tuple[int, int], prefer_mode_id: str = "") -> None:
            conn = mode_ui_state["conn"]
            modes = mon_map[conn]["modes"]
            matching = [m for m in modes if (m["width"], m["height"]) == res_wh]
            matching.sort(key=lambda m: float(m["refresh_hz"]), reverse=True)
            mode_ui_state["hz_modes"] = matching
            labels = [f"{float(m['refresh_hz']):.2f} Hz" for m in matching]
            sel_i = 0
            if prefer_mode_id:
                sel_i = next((i for i, m in enumerate(matching) if m["id"] == prefer_mode_id), 0)
            dd_hz.set_model(Gtk.StringList.new(labels))
            if matching:
                dd_hz.set_selected(sel_i)

        def _populate_for_connector(conn: str) -> None:
            mode_ui_state["syncing"] = True
            try:
                mode_ui_state["conn"] = conn
                rec = mon_map[conn]
                modes = rec["modes"]
                cur_id = rec.get("current_mode") or (modes[0]["id"] if modes else "")
                pref_id = rec.get("preferred_mode") or ""
                cur_orient = str(rec.get("transform") or "normal").lower()
                if cur_orient not in orient_codes:
                    cur_orient = "normal"
                mode_ui_state["applied_mode_id"] = cur_id
                mode_ui_state["applied_orient"] = cur_orient

                pref_wh = next(
                    ((m["width"], m["height"]) for m in modes if m["id"] == pref_id),
                    None,
                )
                cur_wh = next(
                    ((m["width"], m["height"]) for m in modes if m["id"] == cur_id),
                    None,
                )
                unique_wh: list[tuple[int, int]] = []
                seen_wh: set[tuple[int, int]] = set()
                for m in sorted(modes, key=lambda x: (x["width"] * x["height"], x["width"]), reverse=True):
                    wh = (int(m["width"]), int(m["height"]))
                    if wh not in seen_wh:
                        seen_wh.add(wh)
                        unique_wh.append(wh)

                mode_ui_state["res_list"] = unique_wh
                res_labels = [
                    f"{w} × {h} {mt('res.recommended')}" if (w, h) == pref_wh else f"{w} × {h}"
                    for w, h in unique_wh
                ]
                dd_res.set_model(Gtk.StringList.new(res_labels))
                res_idx = unique_wh.index(cur_wh) if cur_wh in unique_wh else 0
                if unique_wh:
                    dd_res.set_selected(res_idx)
                    _populate_hz_for_res(unique_wh[res_idx], prefer_mode_id=cur_id)
                dd_orient.set_selected(orient_codes.index(cur_orient))
            finally:
                mode_ui_state["syncing"] = False
            _update_apply_sensitivity()

        def _on_disp_changed(dd: Gtk.DropDown, _pspec: Any) -> None:
            if mode_ui_state["syncing"]:
                return
            idx = int(dd.get_selected())
            if 0 <= idx < len(avail_conns):
                _populate_for_connector(avail_conns[idx])

        def _on_res_changed(dd: Gtk.DropDown, _pspec: Any) -> None:
            if mode_ui_state["syncing"]:
                return
            idx = int(dd.get_selected())
            rlist = mode_ui_state["res_list"]
            if 0 <= idx < len(rlist):
                mode_ui_state["syncing"] = True
                try:
                    _populate_hz_for_res(rlist[idx])
                finally:
                    mode_ui_state["syncing"] = False
                _update_apply_sensitivity()

        def _on_hz_or_orient_changed(_dd: Gtk.DropDown, _pspec: Any) -> None:
            if mode_ui_state["syncing"]:
                return
            _update_apply_sensitivity()

        def _on_apply_resolution(_btn: Gtk.Button) -> None:
            hz_idx = int(dd_hz.get_selected())
            or_idx = int(dd_orient.get_selected())
            hz_modes = mode_ui_state["hz_modes"]
            if not (0 <= hz_idx < len(hz_modes)):
                return
            sel_mode = hz_modes[hz_idx]["id"]
            sel_orient = orient_codes[or_idx] if 0 <= or_idx < len(orient_codes) else "normal"
            sel_orient_lbl = orient_labels[or_idx] if 0 <= or_idx < len(orient_labels) else sel_orient
            conn = mode_ui_state["conn"]
            argv = build_gdctl_mode_argv(gdctl_state, conn, sel_mode, sel_orient, persistent=True)
            if not argv:
                return
            btn_apply_res.set_sensitive(False)

            def _worker() -> None:
                try:
                    proc = subprocess.run(argv, capture_output=True, text=True, timeout=6, check=False)
                    ok = proc.returncode == 0
                    err = (proc.stderr or proc.stdout or f"exit {proc.returncode}").strip()
                except Exception as exc:
                    ok = False
                    err = str(exc)

                def _done() -> bool:
                    if getattr(win, "_destroyed", False):
                        return False
                    if ok:
                        mode_ui_state["applied_mode_id"] = sel_mode
                        mode_ui_state["applied_orient"] = sel_orient
                        win._show_notice(
                            mt("res.notice_applied", mode=sel_mode, orient=sel_orient_lbl, conn=conn)
                        )
                        _schedule_display_refresh("display_mode_refresh", 450)
                    else:
                        btn_apply_res.set_sensitive(True)
                        win._show_notice(mt("res.notice_failed", err=err.splitlines()[0] if err else "error"))
                    return False

                GLib.idle_add(_done)

            threading.Thread(target=_worker, daemon=True).start()

        _populate_for_connector(avail_conns[init_conn_idx])
        dd_disp.connect("notify::selected", _on_disp_changed)
        dd_res.connect("notify::selected", _on_res_changed)
        dd_hz.connect("notify::selected", _on_hz_or_orient_changed)
        dd_orient.connect("notify::selected", _on_hz_or_orient_changed)
        btn_apply_res.connect("clicked", _on_apply_resolution)

    pane.append(mode_block)

    # Section 3: Night Light (flat Win7 checkboxes + shield slider — zero cards or modern switches)
    pane.append(win._make_section_header(t("disp.sec_nightlight")))

    has_nl = _schema_has_key(color_gs, "night-light-enabled")
    if not has_nl:
        nl_warn = Gtk.Label(label=t("disp.nl_unavailable"), xalign=0.0)
        nl_warn.add_css_class("cp-notice-bar")
        nl_warn.set_wrap(True)
        pane.append(nl_warn)

    nl_enabled = False
    nl_temp = 3700
    nl_auto = True
    if has_nl and color_gs is not None:
        try:
            nl_enabled = bool(color_gs.get_boolean("night-light-enabled"))
        except Exception:
            pass
        if _schema_has_key(color_gs, "night-light-temperature"):
            try:
                nl_temp = int(color_gs.get_uint("night-light-temperature"))
            except Exception:
                nl_temp = 3700
        if _schema_has_key(color_gs, "night-light-schedule-automatic"):
            try:
                nl_auto = bool(color_gs.get_boolean("night-light-schedule-automatic"))
            except Exception:
                nl_auto = True
    nl_temp = max(1700, min(6500, nl_temp))

    nl_block = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    nl_block.add_css_class("hw-win7-flat-block")

    nl_chk = Gtk.CheckButton(label=t("disp.nl_enable"))
    nl_chk.set_active(nl_enabled)
    nl_chk.set_sensitive(has_nl)

    def _on_nl_chk(chk: Gtk.CheckButton) -> None:
        if win._syncing or color_gs is None:
            return
        try:
            color_gs.set_boolean("night-light-enabled", chk.get_active())
        except Exception:
            pass

    nl_chk.connect("toggled", _on_nl_chk)
    nl_block.append(nl_chk)

    temp_ref = [nl_temp]
    k_swatch = make_kelvin_swatch(lambda: temp_ref[0])

    temp_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    temp_row.set_margin_start(22)
    tlbl = Gtk.Label(label=t("disp.nl_temp"), xalign=0.0)
    tlbl.add_css_class("cp-field-key")
    temp_row.append(tlbl)

    warm_l = Gtk.Label(label=t("disp.nl_warm"))
    warm_l.add_css_class("hw-win7-meta-text")
    temp_row.append(warm_l)

    temp_sc = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 1700.0, 6500.0, 100.0)
    temp_sc.add_css_class("aero7-win7-scale")
    temp_sc.set_draw_value(False)
    temp_sc.set_digits(0)
    temp_sc.set_hexpand(True)
    temp_sc.set_value(nl_temp)
    temp_sc.set_sensitive(has_nl and _schema_has_key(color_gs, "night-light-temperature"))
    temp_row.append(temp_sc)

    neut_l = Gtk.Label(label=t("disp.nl_neutral"))
    neut_l.add_css_class("hw-win7-meta-text")
    temp_row.append(neut_l)
    temp_row.append(k_swatch)

    temp_val = Gtk.Label(label=t("disp.nl_temp_fmt", k=nl_temp), xalign=1.0)
    temp_val.add_css_class("cp-slider-val")
    temp_row.append(temp_val)
    nl_block.append(temp_row)

    def _on_temp_changed(sc: Gtk.Scale) -> None:
        kv = int(round(sc.get_value() / 100.0) * 100)
        temp_ref[0] = kv
        temp_val.set_text(t("disp.nl_temp_fmt", k=kv))
        k_swatch.queue_draw()
        if win._syncing or color_gs is None:
            return
        try:
            color_gs.set_uint("night-light-temperature", kv)
        except Exception:
            pass

    temp_sc.connect("value-changed", _on_temp_changed)

    if _schema_has_key(color_gs, "night-light-schedule-automatic"):
        auto_chk = Gtk.CheckButton(label=t("disp.nl_auto"))
        auto_chk.set_margin_start(22)
        auto_chk.set_active(nl_auto)
        auto_chk.set_sensitive(has_nl)

        def _on_auto_chk(chk: Gtk.CheckButton) -> None:
            if win._syncing or color_gs is None:
                return
            try:
                color_gs.set_boolean("night-light-schedule-automatic", chk.get_active())
            except Exception:
                pass

        auto_chk.connect("toggled", _on_auto_chk)
        nl_block.append(auto_chk)

    pane.append(nl_block)

    # Bottom flat Win7 links/actions
    act_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
    act_row.set_margin_top(6)
    btn_gcc = Gtk.Button(label=t("disp.btn_gnome"))
    btn_gcc.add_css_class("aero7-win7-btn")
    btn_gcc.connect("clicked", lambda _b: win._dispatch_action(("gcc", "display")))
    act_row.append(btn_gcc)

    btn_pers = Gtk.Button(label=t("disp.btn_personalization"))
    btn_pers.add_css_class("aero7-win7-btn")
    btn_pers.connect("clicked", lambda _b: win.navigate("personalization"))
    act_row.append(btn_pers)
    pane.append(act_row)


def rebuild_mouse_page(win: Any) -> None:
    ensure_controlpanel_css()
    container = win._page_containers["mouse"]
    _clear_box(container)
    t = win.i18n.t

    mouse_gs = load_gsettings_schema("org.gnome.desktop.peripherals.mouse")
    iface_gs = load_gsettings_schema("org.gnome.desktop.interface")
    cursor_themes = discover_cursor_themes()

    shell, pane = win._make_subpage_shell(
        "mouse",
        primary_links=[
            (t("app.mouse"), lambda: None, True),
            (t("mouse.open_classic_dialog"), lambda: open_mouse_properties_dialog(win, "buttons"), False),
            (t("mouse.open_pointers_link"), lambda: open_mouse_properties_dialog(win, "pointers"), False),
            (t("app.sound"), lambda: win.navigate("sound"), False),
            (t("app.display"), lambda: win.navigate("display"), False),
            (t("mouse.btn_gnome"), lambda: win._dispatch_action(("gcc", "mouse")), False),
        ],
        see_also_links=[
            (t("app.personalization"), lambda: win.navigate("personalization")),
            (t("app.system"), lambda: win.navigate("system")),
            (t("cat.ease"), lambda: win._dispatch_action(("gcc", "universal-access"))),
        ],
    )
    container.append(shell)

    title = Gtk.Label(label=t("mouse.title"), xalign=0.0)
    title.add_css_class("cp-page-title")
    pane.append(title)

    sub = Gtk.Label(label=t("mouse.subtitle"), xalign=0.0)
    sub.add_css_class("cp-page-subtitle")
    sub.set_wrap(True)
    pane.append(sub)

    has_mgs = mouse_gs is not None
    if not has_mgs:
        warn = Gtk.Label(label=t("mouse.schema_missing"), xalign=0.0)
        warn.add_css_class("cp-notice-bar")
        warn.set_wrap(True)
        pane.append(warn)

    # Clean Win7 Control Panel flat action hub -> direct launch into 4-tab Mouse Properties dialog
    hub_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    hub_box.set_margin_top(6)
    hub_box.append(
        _make_win7_action_entry(
            "aero7-cp-mouse",
            t("mouse.hub.props_title"),
            t("mouse.hub.props_desc"),
            lambda: open_mouse_properties_dialog(win, "buttons"),
            icon_size=40,
            fallback="input-mouse",
        )
    )
    hub_box.append(
        _make_win7_action_entry(
            "preferences-desktop-peripherals",
            t("mouse.hub.pointers_title"),
            t("mouse.hub.pointers_desc"),
            lambda: open_mouse_properties_dialog(win, "pointers"),
            icon_size=40,
            fallback="input-mouse",
        )
    )
    hub_box.append(
        _make_win7_action_entry(
            "input-mouse",
            t("mouse.hub.wheel_title"),
            t("mouse.hub.wheel_desc"),
            lambda: open_mouse_properties_dialog(win, "pointer_options"),
            icon_size=40,
            fallback="preferences-desktop-peripherals",
        )
    )
    pane.append(hub_box)

    # Read current mouse values
    cur_speed = 0.0
    cur_nat_scroll = False
    cur_left_handed = False
    cur_accel = "default"
    if mouse_gs is not None:
        if _schema_has_key(mouse_gs, "speed"):
            try:
                cur_speed = max(-1.0, min(1.0, float(mouse_gs.get_double("speed"))))
            except Exception:
                pass
        if _schema_has_key(mouse_gs, "natural-scroll"):
            try:
                cur_nat_scroll = bool(mouse_gs.get_boolean("natural-scroll"))
            except Exception:
                pass
        if _schema_has_key(mouse_gs, "left-handed"):
            try:
                cur_left_handed = bool(mouse_gs.get_boolean("left-handed"))
            except Exception:
                pass
        if _schema_has_key(mouse_gs, "accel-profile"):
            try:
                cur_accel = mouse_gs.get_string("accel-profile") or "default"
            except Exception:
                pass

    # Flat Win7 Quick Mouse & Cursor Summary (zero cards, zero pills, zero modern switches)
    pane.append(win._make_section_header(t("mouse.hub.quick_sec")))

    quick_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    quick_box.add_css_class("hw-win7-flat-block")

    # Pointer speed row with Win7 shield scale
    sp_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    sp_lbl = Gtk.Label(label=t("mouse.speed_label"), xalign=0.0)
    sp_lbl.add_css_class("cp-field-key")
    sp_row.append(sp_lbl)

    slow_l = Gtk.Label(label=t("mouse.slow"))
    slow_l.add_css_class("hw-win7-meta-text")
    sp_row.append(slow_l)

    sp_sc = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, -1.0, 1.0, 0.05)
    sp_sc.add_css_class("aero7-win7-scale")
    sp_sc.set_draw_value(False)
    sp_sc.set_digits(2)
    sp_sc.set_hexpand(True)
    for mk in (-1.0, -0.5, 0.0, 0.5, 1.0):
        sp_sc.add_mark(mk, Gtk.PositionType.BOTTOM, None)
    sp_sc.set_value(cur_speed)
    sp_sc.set_sensitive(has_mgs and _schema_has_key(mouse_gs, "speed"))
    sp_row.append(sp_sc)

    fast_l = Gtk.Label(label=t("mouse.fast"))
    fast_l.add_css_class("hw-win7-meta-text")
    sp_row.append(fast_l)

    sp_val = Gtk.Label(label=f"{cur_speed:+.2f}", xalign=1.0)
    sp_val.add_css_class("cp-slider-val")
    sp_row.append(sp_val)

    sp_reset = Gtk.Button(label=t("mouse.speed_reset"))
    sp_reset.add_css_class("aero7-win7-btn")
    sp_reset.set_sensitive(has_mgs and _schema_has_key(mouse_gs, "speed"))
    sp_reset.connect("clicked", lambda _b: sp_sc.set_value(0.0))
    sp_row.append(sp_reset)
    quick_box.append(sp_row)

    def _on_speed(sc: Gtk.Scale) -> None:
        v = round(sc.get_value(), 2)
        sp_val.set_text(f"{v:+.2f}")
        if win._syncing or mouse_gs is None:
            return
        try:
            mouse_gs.set_double("speed", v)
        except Exception:
            pass

    sp_sc.connect("value-changed", _on_speed)

    if _schema_has_key(mouse_gs, "accel-profile"):
        ac_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        ac_lbl = Gtk.Label(label=t("mouse.accel_label"), xalign=0.0)
        ac_lbl.add_css_class("cp-field-key")
        ac_row.append(ac_lbl)

        ac_ids = [aid for aid, _k in ACCEL_PROFILES]
        ac_dd = Gtk.DropDown.new_from_strings([t(k) for _aid, k in ACCEL_PROFILES])
        ac_dd.add_css_class("cp-dropdown")
        ac_dd.set_hexpand(True)
        ac_dd.set_selected(ac_ids.index(cur_accel) if cur_accel in ac_ids else 0)

        def _on_accel(drop: Gtk.DropDown, _pspec: Any) -> None:
            if win._syncing or mouse_gs is None:
                return
            idx = drop.get_selected()
            if 0 <= idx < len(ac_ids):
                try:
                    mouse_gs.set_string("accel-profile", ac_ids[idx])
                except Exception:
                    pass

        ac_dd.connect("notify::selected", _on_accel)
        ac_row.append(ac_dd)
        quick_box.append(ac_row)

    # Flat checkboxes for Left-Handed & Natural Scroll + clickable Win7 mouse diagram
    btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
    btn_row.set_margin_top(2)
    lh_ref = [cur_left_handed]

    chk_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    chk_col.set_hexpand(True)
    chk_col.set_valign(Gtk.Align.CENTER)

    lh_chk = Gtk.CheckButton(label=t("mouse.left_handed"))
    lh_chk.set_active(cur_left_handed)
    lh_chk.set_sensitive(has_mgs and _schema_has_key(mouse_gs, "left-handed"))
    chk_col.append(lh_chk)

    lh_state_lbl = Gtk.Label(
        label=t("mouse.primary_right") if cur_left_handed else t("mouse.primary_left"),
        xalign=0.0,
    )
    lh_state_lbl.add_css_class("hw-win7-meta-text")
    lh_state_lbl.set_margin_start(22)
    chk_col.append(lh_state_lbl)

    ns_chk = Gtk.CheckButton(label=t("mouse.natural_scroll"))
    ns_chk.set_active(cur_nat_scroll)
    ns_chk.set_sensitive(has_mgs and _schema_has_key(mouse_gs, "natural-scroll"))

    def _on_ns(chk: Gtk.CheckButton) -> None:
        if win._syncing or mouse_gs is None:
            return
        try:
            mouse_gs.set_boolean("natural-scroll", chk.get_active())
        except Exception:
            pass

    ns_chk.connect("toggled", _on_ns)
    chk_col.append(ns_chk)
    btn_row.append(chk_col)

    mouse_da = make_mouse_diagram_widget(
        lambda: lh_ref[0],
        on_toggle=lambda: lh_chk.set_active(not lh_chk.get_active()),
    )
    btn_row.append(mouse_da)
    quick_box.append(btn_row)

    def _on_lh(chk: Gtk.CheckButton) -> None:
        active = chk.get_active()
        lh_ref[0] = active
        lh_state_lbl.set_text(t("mouse.primary_right") if active else t("mouse.primary_left"))
        mouse_da.queue_draw()
        if win._syncing or mouse_gs is None:
            return
        try:
            mouse_gs.set_boolean("left-handed", active)
        except Exception:
            pass

    lh_chk.connect("toggled", _on_lh)
    pane.append(quick_box)

    # Cursor Scheme & Size + Sunken Live Preview Strip (zero cards / zero pills)
    pane.append(win._make_section_header(t("mouse.sec_cursors")))

    has_cur_gs = _schema_has_key(iface_gs, "cursor-theme") and _schema_has_key(iface_gs, "cursor-size")
    cur_theme = "Aero7-Cursors"
    cur_size = 32
    if has_cur_gs and iface_gs is not None:
        try:
            cur_theme = iface_gs.get_string("cursor-theme") or "Adwaita"
        except Exception:
            cur_theme = "Adwaita"
        try:
            cur_size = int(iface_gs.get_int("cursor-size"))
        except Exception:
            cur_size = 32

    theme_ids = [th["id"] for th in cursor_themes]
    if cur_theme and cur_theme not in theme_ids:
        cursor_themes.append({"id": cur_theme, "label": cur_theme, "path": Path("/nonexistent"), "inherits": []})
        theme_ids.append(cur_theme)
    if not cursor_themes:
        cursor_themes.append({"id": "Adwaita", "label": "Adwaita", "path": Path("/nonexistent"), "inherits": []})
        theme_ids.append("Adwaita")
    themes_by_id = {th["id"]: th for th in cursor_themes}

    state_theme = [cur_theme]
    state_size = [cur_size]

    cur_block = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    cur_block.add_css_class("hw-win7-flat-block")

    th_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
    th_lbl = Gtk.Label(label=t("mouse.theme_label"), xalign=0.0)
    th_lbl.add_css_class("cp-field-key")
    th_row.append(th_lbl)

    th_labels = [
        t(AERO7_SYSTEM_CURSOR_SCHEME_I18N[th["id"]])
        if th["id"] in AERO7_SYSTEM_CURSOR_SCHEME_I18N
        else (f"{th['label']} ({th['id']})" if th["label"].lower() != th["id"].lower() else th["id"])
        for th in cursor_themes
    ]
    th_dd = Gtk.DropDown.new_from_strings(th_labels)
    th_dd.add_css_class("cp-dropdown")
    th_dd.set_hexpand(True)
    th_dd.set_sensitive(has_cur_gs)
    th_dd.set_selected(theme_ids.index(cur_theme) if cur_theme in theme_ids else 0)
    th_row.append(th_dd)

    use_a7_cur: Gtk.Button | None = None
    if "Aero7-Cursors" in theme_ids and has_cur_gs:
        use_a7_cur = Gtk.Button(label=t("mouse.use_aero7"))
        use_a7_cur.add_css_class("aero7-win7-btn")
        use_a7_cur.set_sensitive(cur_theme != "Aero7-Cursors")
        use_a7_cur.connect("clicked", lambda _b: th_dd.set_selected(theme_ids.index("Aero7-Cursors")))
        th_row.append(use_a7_cur)
    cur_block.append(th_row)

    # Classic Win7 radio buttons for Cursor Size (24 / 32 / 48 px) with generous horizontal breathing room
    sz_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
    sz_row.set_margin_top(2)
    sz_row.set_margin_bottom(2)
    sz_lbl = Gtk.Label(label=t("mouse.size_label"), xalign=0.0)
    sz_lbl.add_css_class("cp-field-key")
    sz_lbl.set_valign(Gtk.Align.CENTER)
    sz_row.append(sz_lbl)

    sz_radios_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=22)
    sz_radios_box.set_valign(Gtk.Align.CENTER)
    size_keys = {24: "mouse.size_24", 32: "mouse.size_32", 48: "mouse.size_48"}
    sz_leader: Gtk.CheckButton | None = None
    size_radios: dict[int, Gtk.CheckButton] = {}
    for sz in CURSOR_SIZES:
        rb = Gtk.CheckButton(label=t(size_keys[sz]))
        rb.add_css_class("hw-win7-radio")
        if sz_leader is None:
            sz_leader = rb
        else:
            rb.set_group(sz_leader)
        rb.set_active(cur_size == sz)
        rb.set_sensitive(has_cur_gs)
        sz_radios_box.append(rb)
        size_radios[sz] = rb
    sz_row.append(sz_radios_box)
    cur_block.append(sz_row)

    # Recessed Win7 white cursor preview strip
    prev_hint = Gtk.Label(label=t("mouse.preview_hint", px=cur_size), xalign=0.0)
    prev_hint.add_css_class("hw-win7-meta-text")
    prev_hint.set_wrap(True)
    cur_block.append(prev_hint)

    strip_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    strip_box.add_css_class("hw-win7-cursor-strip")
    strip_box.set_homogeneous(True)
    cur_block.append(strip_box)

    preview_areas: list[tuple[str, tuple[str, ...], Gtk.DrawingArea]] = []
    cached_surfaces: dict[str, cairo.ImageSurface | None] = {}

    def _reload_cursor_surfaces() -> None:
        tid = state_theme[0]
        sz = state_size[0]
        cached_surfaces.clear()
        for role, _lkey, aliases, _css_cur in CURSOR_PREVIEW_ROLES:
            cached_surfaces[role] = _resolve_cursor_surface(themes_by_id, tid, aliases, sz)
        prev_hint.set_text(t("mouse.preview_hint", px=sz))
        for _r, _al, da in preview_areas:
            da.queue_draw()

    for role, lkey, aliases, css_cur in CURSOR_PREVIEW_ROLES:
        cell = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        cell.add_css_class("hw-win7-cursor-cell")
        cell.set_cursor_from_name(css_cur)

        da = Gtk.DrawingArea()
        da.set_content_width(52)
        da.set_content_height(48)
        da.set_halign(Gtk.Align.CENTER)
        da.set_valign(Gtk.Align.CENTER)

        def _draw_cur(
            _a: Gtk.DrawingArea,
            cr: cairo.Context,
            w: int,
            h: int,
            r_id: str = role,
        ) -> None:
            target_px = float(max(16, min(44, state_size[0])))
            surf = cached_surfaces.get(r_id)
            if surf is not None:
                sw = float(max(1, surf.get_width()))
                sh = float(max(1, surf.get_height()))
                scale = target_px / max(sw, sh)
                dw = sw * scale
                dh = sh * scale
                cr.save()
                cr.translate((w - dw) / 2.0, (h - dh) / 2.0)
                cr.scale(scale, scale)
                cr.set_source_surface(surf, 0, 0)
                cr.paint()
                cr.restore()
            else:
                _draw_fallback_cursor_vector(cr, r_id, w / 2.0, h / 2.0, target_px)

        da.set_draw_func(_draw_cur)
        cell.append(da)

        rlbl = Gtk.Label(label=t(lkey))
        rlbl.add_css_class("cp-cursor-label")
        rlbl.set_ellipsize(Pango.EllipsizeMode.END)
        cell.append(rlbl)
        strip_box.append(cell)
        preview_areas.append((role, aliases, da))

    _reload_cursor_surfaces()

    def _apply_cursor_settings(new_theme: str, new_size: int) -> None:
        state_theme[0] = new_theme
        state_size[0] = new_size
        if use_a7_cur is not None:
            use_a7_cur.set_sensitive(new_theme != "Aero7-Cursors")
        if has_cur_gs and iface_gs is not None:
            try:
                iface_gs.set_string("cursor-theme", new_theme)
                iface_gs.set_int("cursor-size", new_size)
            except Exception:
                pass
        if new_theme != CUSTOM_CURSOR_THEME_ID:
            mp = _load_mouse_prefs()
            mp["active_cursor_scheme"] = new_theme
            mp["active_cursor_overrides"] = {}
            _save_mouse_prefs(mp)
        _reload_cursor_surfaces()
        win._show_notice(t("mouse.notice_theme_set", name=new_theme, px=new_size))

    def _on_theme_dd(drop: Gtk.DropDown, _pspec: Any) -> None:
        if win._syncing:
            return
        idx = drop.get_selected()
        if 0 <= idx < len(theme_ids):
            _apply_cursor_settings(theme_ids[idx], state_size[0])

    th_dd.connect("notify::selected", _on_theme_dd)

    for sz, rb in size_radios.items():
        def _on_sz_rad(btn: Gtk.CheckButton, s: int = sz) -> None:
            if win._syncing or not btn.get_active():
                return
            _apply_cursor_settings(state_theme[0], s)

        rb.connect("toggled", _on_sz_rad)

    pane.append(cur_block)

    act_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    act_row.set_margin_top(6)
    act_row.set_halign(Gtk.Align.END)
    btn_ptr_dlg = Gtk.Button(label=t("mouse.open_classic_dialog"))
    btn_ptr_dlg.add_css_class("aero7-win7-btn")
    btn_ptr_dlg.connect("clicked", lambda _b: open_mouse_properties_dialog(win, "buttons"))
    act_row.append(btn_ptr_dlg)

    btn_gcc = Gtk.Button(label=t("mouse.btn_gnome"))
    btn_gcc.add_css_class("aero7-win7-btn")
    btn_gcc.connect("clicked", lambda _b: win._dispatch_action(("gcc", "mouse")))
    act_row.append(btn_gcc)
    pane.append(act_row)


_FILE_ASSOC_ITEM_CLS: Any | None = None


def _get_file_assoc_item_cls() -> Any:
    """Lazily define `GObject.Object` item class for Gtk.ColumnView (safe under headless stubs)."""
    global _FILE_ASSOC_ITEM_CLS
    if _FILE_ASSOC_ITEM_CLS is not None:
        return _FILE_ASSOC_ITEM_CLS
    from gi.repository import GObject as _GObject

    base_cls = getattr(_GObject, "Object", object)

    class _FileAssocItem(base_cls):  # type: ignore[valid-type,misc]
        __gtype_name__ = "Aero7ControlPanelFileAssocItem"

        def __init__(
            self,
            ext: str,
            mime: str,
            description: str,
            default_id: str = "",
            default_name: str = "",
            default_icon: str = "application-x-executable",
        ) -> None:
            if base_cls is not object:
                super().__init__()
            self.ext = ext
            self.mime = mime
            self.description = description
            self.default_id = default_id
            self.default_name = default_name
            self.default_icon = default_icon

    _FILE_ASSOC_ITEM_CLS = _FileAssocItem
    return _FILE_ASSOC_ITEM_CLS


class Aero7FileAssociationsDialog(Aero7DialogWindow):
    """
    Authentic Windows 7 'Set Associations' native modal dialog (`Default Programs`):
      - Enumerates per-extension MIME associations from `/usr/share/mime/globs2`
        (with built-in fallback table for non-Linux hosts)
      - Live search filter box across extension, MIME type, description, and default app
      - Displays current `Gio.AppInfo.get_default_for_type(mime)` icon & display name
      - Working `Change program...` button invoking `common.open_with_dialog.Aero7OpenWithDialog`
        and applying via `gio mime <mime> <desktop_id>` + `Gio.AppInfo.set_as_default_for_type`
    """

    def __init__(
        self,
        parent: Any,
        *,
        on_changed: Callable[[], Any] | None = None,
        globs2_path: Path | str | None = None,
    ) -> None:
        ensure_controlpanel_css()
        self._cp_win = parent
        self.i18n = parent.i18n
        self._on_changed = on_changed
        self._globs2_path = globs2_path
        self._all_entries: list[dict[str, str]] = []
        self._filter_text: str = ""
        self._selected_entry: dict[str, str] | None = None
        self._closed: bool = False
        self._store: Any | None = None
        self._filter: Any | None = None
        self._selection: Any | None = None
        self._listbox: Any | None = None
        self._lb_row_map: dict[Any, dict[str, str]] = {}
        t = self.i18n.t

        super().__init__(
            parent,
            title=t("defp.assoc_dlg.title"),
            icon_name="preferences-desktop-default-applications",
            width=716,
            height=524,
            modal=True,
            resizable=True,
            white_client=True,
            close_on_escape=True,
        )
        self.add_css_class("cp-file-assoc-dialog")

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        body.add_css_class("aero7-dialog-body")
        body.set_vexpand(True)

        # Heading & subtitle
        hlbl = Gtk.Label(label=t("defp.assoc_dlg.heading"), xalign=0.0)
        hlbl.add_css_class("cp-page-title")
        body.append(hlbl)

        slbl = Gtk.Label(label=t("defp.assoc_dlg.subtitle"), xalign=0.0)
        slbl.add_css_class("cp-page-subtitle")
        slbl.set_wrap(True)
        body.append(slbl)

        # Search filter + Change program... command bar
        bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.search_entry = Gtk.Entry()
        self.search_entry.set_placeholder_text(t("defp.assoc_dlg.search_placeholder"))
        self.search_entry.set_hexpand(True)
        self.search_entry.connect("changed", self._on_search_changed)
        bar.append(self.search_entry)

        self._lbl_count = Gtk.Label(label=t("defp.assoc_dlg.loading"), xalign=1.0)
        self._lbl_count.add_css_class("hw-win7-meta-text")
        bar.append(self._lbl_count)

        self.btn_change = Gtk.Button(label=t("defp.assoc_dlg.btn_change"))
        self.btn_change.add_css_class("aero7-win7-btn")
        self.btn_change.set_sensitive(False)
        self.btn_change.connect("clicked", lambda _b: self._on_change_program())
        bar.append(self.btn_change)
        body.append(bar)

        # Sunken Win7 3-column table (ColumnView when available, ListBox fallback)
        sunken = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        sunken.add_css_class("cp-win7-sunken-list")
        sunken.set_hexpand(True)
        sunken.set_vexpand(True)

        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        sw.set_hexpand(True)
        sw.set_vexpand(True)
        sunken.append(sw)
        body.append(sunken)

        if hasattr(Gtk, "ColumnView") and hasattr(Gtk, "SignalListItemFactory") and hasattr(Gtk, "CustomFilter"):
            self._build_column_view(sw)
        else:
            self._build_listbox_fallback(sw)

        self.client_box.append(body)
        self.add_footer_buttons(
            [
                (t("defp.assoc_dlg.btn_close"), self.close, True),
            ]
        )
        self.connect("close-request", self._on_close_req)
        self.connect("destroy", self._on_close_req)

        threading.Thread(target=self._load_worker, name="aero7-cp-globs2", daemon=True).start()

    def _on_close_req(self, *_args: Any) -> bool:
        self._closed = True
        return False

    def _build_column_view(self, sw: Gtk.ScrolledWindow) -> None:
        t = self.i18n.t
        item_cls = _get_file_assoc_item_cls()
        self._store = Gio.ListStore.new(item_cls)
        self._filter = Gtk.CustomFilter.new(self._match_item)
        filter_model = Gtk.FilterListModel(model=self._store, filter=self._filter)
        self._selection = Gtk.SingleSelection(model=filter_model)
        self._selection.set_autoselect(False)
        self._selection.set_can_unselect(True)
        self._selection.connect("notify::selected-item", self._on_col_selected)

        cv = Gtk.ColumnView(model=self._selection)
        cv.add_css_class("cp-pkg-view")
        cv.set_show_column_separators(True)
        cv.connect("activate", lambda _cv, _pos: self._on_change_program())

        def _make_txt_col(title: str, attr: str, *, fixed_w: int = 0, expand: bool = False) -> Any:
            fac = Gtk.SignalListItemFactory()

            def _setup(_f: Any, li: Any) -> None:
                lb = Gtk.Label(xalign=0.0)
                lb.set_ellipsize(Pango.EllipsizeMode.END)
                lb.set_margin_start(4)
                lb.set_margin_end(4)
                li.set_child(lb)

            def _bind(_f: Any, li: Any, a: str = attr) -> None:
                it = li.get_item()
                lb = li.get_child()
                if it is not None and lb is not None:
                    lb.set_text(str(getattr(it, a, "")))

            fac.connect("setup", _setup)
            fac.connect("bind", _bind)
            col = Gtk.ColumnViewColumn(title=title, factory=fac)
            if fixed_w > 0:
                col.set_fixed_width(fixed_w)
            if expand:
                col.set_expand(True)
            col.set_resizable(True)
            return col

        cv.append_column(_make_txt_col(t("defp.assoc_dlg.col_name"), "ext", fixed_w=108))
        cv.append_column(_make_txt_col(t("defp.assoc_dlg.col_desc"), "description", expand=True))
        cv.append_column(_make_txt_col(t("defp.assoc_dlg.col_mime"), "mime", fixed_w=176))

        # Current Default column (16px app icon + app name)
        f_def = Gtk.SignalListItemFactory()

        def _setup_def(_f: Any, li: Any) -> None:
            box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            box.set_valign(Gtk.Align.CENTER)
            box.set_margin_start(4)
            box.set_margin_end(4)
            ic = Gtk.Image()
            ic.set_pixel_size(16)
            ic.add_css_class("cp-cat-icon")
            lbl = Gtk.Label(xalign=0.0)
            lbl.set_ellipsize(Pango.EllipsizeMode.END)
            lbl.set_hexpand(True)
            box.append(ic)
            box.append(lbl)
            li.set_child(box)

        def _bind_def(_f: Any, li: Any) -> None:
            it = li.get_item()
            box = li.get_child()
            if it is None or box is None:
                return
            ic = box.get_first_child()
            lbl = ic.get_next_sibling()
            if ic is not None:
                ic.set_from_icon_name(it.default_icon or "application-x-executable")
            if lbl is not None:
                lbl.set_text(it.default_name or t("defp.assoc_dlg.unknown_app"))

        f_def.connect("setup", _setup_def)
        f_def.connect("bind", _bind_def)
        c_def = Gtk.ColumnViewColumn(title=t("defp.assoc_dlg.col_default"), factory=f_def)
        c_def.set_fixed_width(186)
        c_def.set_resizable(True)
        cv.append_column(c_def)
        sw.set_child(cv)

    def _build_listbox_fallback(self, sw: Gtk.ScrolledWindow) -> None:
        lb = Gtk.ListBox()
        lb.set_selection_mode(Gtk.SelectionMode.SINGLE)
        lb.connect("row-selected", self._on_lb_selected)
        lb.connect("row-activated", lambda _l, _r: self._on_change_program())
        self._listbox = lb
        sw.set_child(lb)

    def _match_item(self, item: Any, *_args: Any) -> bool:
        q = self._filter_text.strip().lower()
        if not q:
            return True
        q_nodot = q.lstrip(".")
        return (
            q in item.ext.lower()
            or (bool(q_nodot) and q_nodot in item.ext.lstrip(".").lower())
            or q in item.mime.lower()
            or q in item.description.lower()
            or q in item.default_name.lower()
            or q in item.default_id.lower()
        )

    def _on_col_selected(self, sel: Any, _pspec: Any) -> None:
        it = sel.get_selected_item()
        if it is None:
            self._selected_entry = None
            self.btn_change.set_sensitive(False)
            return
        self._selected_entry = {
            "ext": it.ext,
            "mime": it.mime,
            "description": it.description,
            "default_id": it.default_id,
            "default_name": it.default_name,
            "default_icon": it.default_icon,
        }
        self.btn_change.set_sensitive(True)

    def _on_lb_selected(self, _lb: Any, row: Any) -> None:
        ent = self._lb_row_map.get(row) if row is not None else None
        self._selected_entry = ent
        self.btn_change.set_sensitive(ent is not None)

    def _on_search_changed(self, entry: Gtk.Entry) -> None:
        self._filter_text = entry.get_text().strip()
        if self._filter is not None:
            self._filter.changed(Gtk.FilterChange.DIFFERENT)
            self._update_count()
        elif self._listbox is not None:
            self._render_listbox_rows()

    def _update_count(self) -> None:
        total = len(self._all_entries)
        shown = self._selection.get_n_items() if self._selection is not None else total
        self._lbl_count.set_text(
            self.i18n.t("defp.assoc_dlg.count_fmt", shown=shown, total=total)
        )

    def _render_listbox_rows(self) -> None:
        if self._listbox is None:
            return
        while True:
            ch = self._listbox.get_first_child()
            if ch is None:
                break
            self._listbox.remove(ch)
        self._lb_row_map.clear()
        filtered = filter_mime_associations(self._all_entries, self._filter_text)
        t = self.i18n.t
        for ent in filtered[:250]:
            rbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            rbox.set_margin_top(2)
            rbox.set_margin_bottom(2)
            rbox.set_margin_start(6)
            rbox.set_margin_end(6)
            e_lbl = Gtk.Label(label=ent["ext"], xalign=0.0)
            e_lbl.set_size_request(96, -1)
            m_lbl = Gtk.Label(label=f"{ent['description']} ({ent['mime']})", xalign=0.0)
            m_lbl.set_hexpand(True)
            d_lbl = Gtk.Label(label=ent.get("default_name") or t("defp.assoc_dlg.unknown_app"), xalign=0.0)
            d_lbl.set_size_request(160, -1)
            rbox.append(e_lbl)
            rbox.append(m_lbl)
            rbox.append(d_lbl)
            row = Gtk.ListBoxRow()
            row.set_child(rbox)
            self._lb_row_map[row] = ent
            self._listbox.append(row)
        self._lbl_count.set_text(
            t("defp.assoc_dlg.count_fmt", shown=len(filtered), total=len(self._all_entries))
        )

    def _load_worker(self) -> None:
        entries = load_mime_extension_associations(self._globs2_path)
        mime_cache: dict[str, dict[str, str]] = {}
        enriched: list[dict[str, str]] = []
        for ent in entries:
            if self._closed:
                return
            mt = ent["mime"]
            if mt not in mime_cache:
                mime_cache[mt] = query_default_app_for_mime(mt)
            app_meta = mime_cache[mt]
            enriched.append(
                {
                    "ext": ent["ext"],
                    "mime": mt,
                    "description": ent["description"],
                    "default_id": app_meta["id"],
                    "default_name": app_meta["name"],
                    "default_icon": app_meta["icon"],
                }
            )

        def _populate() -> bool:
            if self._closed:
                return False
            self._all_entries = enriched
            if self._store is not None:
                item_cls = _get_file_assoc_item_cls()
                items = [
                    item_cls(
                        ext=e["ext"],
                        mime=e["mime"],
                        description=e["description"],
                        default_id=e["default_id"],
                        default_name=e["default_name"],
                        default_icon=e["default_icon"],
                    )
                    for e in enriched
                ]
                self._store.splice(0, self._store.get_n_items(), items)
                self._update_count()
            else:
                self._render_listbox_rows()
            return False

        GLib.idle_add(_populate)

    def _refresh_mime_in_model(self, target_mime: str, app_meta: dict[str, str]) -> None:
        for ent in self._all_entries:
            if ent["mime"] == target_mime:
                ent["default_id"] = app_meta["id"]
                ent["default_name"] = app_meta["name"]
                ent["default_icon"] = app_meta["icon"]

        if self._store is not None:
            item_cls = _get_file_assoc_item_cls()
            n = self._store.get_n_items()
            for idx in range(n):
                it = self._store.get_item(idx)
                if it is not None and it.mime == target_mime:
                    replacement = item_cls(
                        ext=it.ext,
                        mime=it.mime,
                        description=it.description,
                        default_id=app_meta["id"],
                        default_name=app_meta["name"],
                        default_icon=app_meta["icon"],
                    )
                    self._store.splice(idx, 1, [replacement])
        elif self._listbox is not None:
            self._render_listbox_rows()

    def _on_change_program(self) -> None:
        sel = self._selected_entry
        if not sel:
            return
        ext = sel["ext"]
        mime = sel["mime"]

        from common.open_with_dialog import Aero7OpenWithDialog, _app_info_label

        outer_dlg = self

        class _Aero7AssociateOnlyDialog(Aero7OpenWithDialog):
            """Subclass of shared Aero7OpenWithDialog that assigns default MIME handler without launching."""

            def _on_ok(self) -> None:
                app = self._selected_app
                if app is None:
                    return
                desktop_id = ""
                try:
                    desktop_id = str(app.get_id() or "")
                except Exception:
                    desktop_id = ""
                app_label = _app_info_label(app)

                def _apply_worker() -> None:
                    ok = False
                    if desktop_id and desktop_id.endswith(".desktop"):
                        ok, _cnt = apply_gio_mime_default((mime,), desktop_id)
                    try:
                        if hasattr(app, "set_as_default_for_type"):
                            if app.set_as_default_for_type(mime):
                                ok = True
                    except Exception:
                        pass
                    fresh_meta = query_default_app_for_mime(mime)
                    if not fresh_meta["name"]:
                        fresh_meta["id"] = desktop_id
                        fresh_meta["name"] = app_label

                    def _done() -> bool:
                        if outer_dlg._closed:
                            return False
                        if ok:
                            outer_dlg._refresh_mime_in_model(mime, fresh_meta)
                            if outer_dlg._on_changed is not None:
                                try:
                                    outer_dlg._on_changed()
                                except Exception:
                                    pass
                        else:
                            t = outer_dlg.i18n.t
                            show_aero7_info_dialog(
                                outer_dlg,
                                title=t("defp.assoc_dlg.title"),
                                message=t("defp.assoc_dlg.apply_failed", ext=ext, mime=mime),
                                icon_name="dialog-error",
                                ok_label=t("reg.dialog_ok"),
                            )
                        return False

                    GLib.idle_add(_done)

                threading.Thread(target=_apply_worker, name="aero7-cp-mime-set", daemon=True).start()
                self.close()

        picker = _Aero7AssociateOnlyDialog(
            self,
            f"*{ext}",
            mime_type=mime,
            i18n=self.i18n,
            default_always_use=True,
        )
        if picker._chk_always is not None:
            picker._chk_always.set_active(True)
            picker._chk_always.set_sensitive(False)
        picker.present()


def open_file_associations_dialog(
    win: Any,
    *,
    on_changed: Callable[[], Any] | None = None,
) -> Aero7FileAssociationsDialog:
    """Open and present the native Windows 7 Per-Extension File Associations dialog."""
    dlg = Aero7FileAssociationsDialog(win, on_changed=on_changed)
    dlg.present()
    return dlg


def rebuild_default_programs_page(win: Any) -> None:
    ensure_controlpanel_css()
    container = win._page_containers["default_programs"]
    _clear_box(container)
    t = win.i18n.t

    shell, pane = win._make_subpage_shell(
        "default_programs",
        primary_links=[
            (t("app.default_programs"), lambda: None, True),
            (t("app.programs"), lambda: win.navigate("programs"), False),
            (t("nav.refresh"), lambda: rebuild_default_programs_page(win), False),
            (t("defp.btn_gnome"), lambda: win._dispatch_action(("gcc", "default-apps")), False),
        ],
        see_also_links=[
            (t("app.sound"), lambda: win.navigate("sound")),
            (t("app.display"), lambda: win.navigate("display")),
            (t("app.mouse"), lambda: win.navigate("mouse")),
        ],
    )
    container.append(shell)

    installed_map: dict[str, bool] = {
        did: (find_desktop_file(did) is not None)
        for did, _name_key, _cat_id in AERO7_COMPANIONS
    }
    has_pot = installed_map.get("org.potplayer.Linux.desktop", False)

    def _restore_aero7() -> None:
        cat_by_id = {c["id"]: c for c in DEFAULT_APP_CATEGORIES}
        targets = [
            ("org.aero7.Explorer.desktop", cat_by_id["file_manager"]["apply_mimes"]),
            ("org.aero7.Notepad.desktop", cat_by_id["text_editor"]["apply_mimes"]),
            ("org.aero7.PhotoViewer.desktop", cat_by_id["photo_viewer"]["apply_mimes"]),
        ]

        def _worker() -> None:
            cats_done = 0
            for did, mimes in targets:
                if find_desktop_file(did) is not None:
                    ok, _ = apply_gio_mime_default(mimes, did)
                    if ok:
                        cats_done += 1

            def _done() -> bool:
                if getattr(win, "_destroyed", False) or container.get_root() is None:
                    return False
                if win.current_page == "default_programs":
                    rebuild_default_programs_page(win)
                if cats_done > 0:
                    win._show_notice(t("defp.notice_aero7_restored", n=cats_done))
                else:
                    win._show_notice(t("defp.notice_aero7_none"))
                return False

            GLib.idle_add(_done)

        threading.Thread(target=_worker, daemon=True).start()

    def _set_potplayer() -> None:
        if not has_pot:
            win._show_notice(t("defp.notice_potplayer_missing"))
            return
        cat_by_id = {c["id"]: c for c in DEFAULT_APP_CATEGORIES}
        all_media = (
            cat_by_id["video_player"]["apply_mimes"] + cat_by_id["audio_player"]["apply_mimes"]
        )

        def _worker() -> None:
            ok, _ = apply_gio_mime_default(all_media, "org.potplayer.Linux.desktop")

            def _done() -> bool:
                if getattr(win, "_destroyed", False) or container.get_root() is None:
                    return False
                if win.current_page == "default_programs":
                    rebuild_default_programs_page(win)
                if ok:
                    win._show_notice(t("defp.notice_potplayer_set"))
                else:
                    win._show_notice(t("defp.notice_failed", category=t("defp.cat.video")))
                return False

            GLib.idle_add(_done)

        threading.Thread(target=_worker, daemon=True).start()

    # 1:1 Win7 Default Programs Top Blue Heading (win7_ref_b3_defaults.png) — pure white, zero cards
    title = Gtk.Label(label=t("defp.win7_heading"), xalign=0.0)
    title.add_css_class("cp-page-title")
    pane.append(title)

    first_dd_ref: list[Gtk.DropDown | None] = [None]

    def _focus_assoc_table() -> None:
        if first_dd_ref[0] is not None:
            first_dd_ref[0].grab_focus()

    # 4 Classic Win7 32px Full-Color Icon Action Entries directly on pure white canvas (win7_ref_b3_defaults.png)
    entries_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    entries_box.set_margin_top(6)
    entries_box.append(
        _make_win7_action_entry(
            "preferences-desktop-default-applications",
            t("defp.entry_set_default"),
            t("defp.entry_set_default_desc"),
            _focus_assoc_table,
            icon_size=32,
            fallback="preferences-system",
        )
    )
    entries_box.append(
        _make_win7_action_entry(
            "application-x-executable",
            t("defp.entry_assoc"),
            t("defp.entry_assoc_desc"),
            lambda: open_file_associations_dialog(
                win,
                on_changed=lambda: rebuild_default_programs_page(win)
                if win.current_page == "default_programs"
                else None,
            ),
            icon_size=32,
            fallback="text-x-generic",
        )
    )
    entries_box.append(
        _make_win7_action_entry(
            "aero7-cp-programs",
            t("defp.entry_aero7"),
            t("defp.entry_aero7_desc"),
            _restore_aero7,
            icon_size=32,
            fallback="system-file-manager",
        )
    )
    entries_box.append(
        _make_win7_action_entry(
            "preferences-desktop-default-applications",
            t("defp.entry_access"),
            t("defp.entry_access_desc"),
            _set_potplayer if has_pot else (lambda: win._dispatch_action(("gcc", "default-apps"))),
            icon_size=32,
            fallback="preferences-system",
            icon_widget=_make_win7_hw_cairo_icon("default_access", 32),
        )
    )
    pane.append(entries_box)

    # Compact Win7 Sunken File & Protocol Association Table (zero rounded cards / zero pill badges)
    pane.append(win._make_section_header(t("defp.sec_apps")))

    assoc_frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
    assoc_frame.add_css_class("hw-win7-assoc-frame")
    pane.append(assoc_frame)

    hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    hdr.add_css_class("hw-win7-assoc-hdr")
    h_cat = Gtk.Label(label=t("defp.col_category"), xalign=0.0)
    h_cat.add_css_class("hw-win7-assoc-hdr-lbl")
    h_cat.set_hexpand(True)
    hdr.append(h_cat)
    h_sep = Gtk.Separator(orientation=Gtk.Orientation.VERTICAL)
    h_sep.add_css_class("hw-win7-assoc-hdr-sep")
    hdr.append(h_sep)
    h_cur = Gtk.Label(label=t("defp.col_current"), xalign=0.0)
    h_cur.add_css_class("hw-win7-assoc-hdr-lbl")
    h_cur.set_size_request(192, -1)
    hdr.append(h_cur)
    assoc_frame.append(hdr)

    assoc_rows_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
    assoc_frame.append(assoc_rows_box)

    loading_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    loading_row.add_css_class("hw-win7-assoc-row")
    loading_lbl = Gtk.Label(label="…", xalign=0.0)
    loading_lbl.add_css_class("hw-win7-meta-text")
    loading_row.append(loading_lbl)
    assoc_rows_box.append(loading_row)

    defp_gen = getattr(win, "_defp_page_gen", 0) + 1
    win._defp_page_gen = defp_gen

    def _populate_assoc_table(
        probed: list[tuple[dict[str, Any], str, list[dict[str, str]]]],
    ) -> bool:
        if (
            getattr(win, "_destroyed", False)
            or getattr(win, "_defp_page_gen", 0) != defp_gen
            or assoc_rows_box.get_root() is None
        ):
            return False
        _clear_box(assoc_rows_box)

        for spec, default_id, candidates in probed:
            cat_title = t(spec["title_key"])

            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            row.add_css_class("hw-win7-assoc-row")

            ico = make_color_icon(spec["icon"], 20, "cp-cat-icon", fallback=spec["fallback"])
            ico.set_valign(Gtk.Align.CENTER)
            row.append(ico)

            info_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
            info_col.set_hexpand(True)
            info_col.set_valign(Gtk.Align.CENTER)

            clbl = Gtk.Label(
                label=f"{cat_title}  ({t('defp.mime_count_fmt', n=len(spec['apply_mimes']))})",
                xalign=0.0,
            )
            clbl.add_css_class("cp-field-val-strong")
            info_col.append(clbl)

            dlbl = Gtk.Label(label=t(spec["desc_key"]), xalign=0.0)
            dlbl.add_css_class("hw-win7-meta-text")
            dlbl.set_ellipsize(Pango.EllipsizeMode.END)
            info_col.append(dlbl)
            row.append(info_col)

            cur_meta = next((c for c in candidates if c["id"] == default_id), None)
            if candidates:
                labels = [
                    f"{c['name']} [{c['tag']}]" if c["tag"] else c["name"]
                    for c in candidates
                ]
                dd = Gtk.DropDown.new_from_strings(labels)
                dd.add_css_class("cp-dropdown")
                dd.set_valign(Gtk.Align.CENTER)
                dd.set_size_request(192, -1)
                sel_idx = candidates.index(cur_meta) if cur_meta is not None else 0
                dd.set_selected(sel_idx)
                if first_dd_ref[0] is None:
                    first_dd_ref[0] = dd

                def _on_app_selected(
                    drop: Gtk.DropDown,
                    _pspec: Any,
                    cands: list[dict[str, str]] = candidates,
                    mimes: tuple[str, ...] = spec["apply_mimes"],
                    ctitle: str = cat_title,
                ) -> None:
                    if win._syncing:
                        return
                    idx = drop.get_selected()
                    if 0 <= idx < len(cands):
                        chosen = cands[idx]

                        def _apply_worker() -> None:
                            ok, count = apply_gio_mime_default(mimes, chosen["id"])

                            def _done() -> bool:
                                if getattr(win, "_destroyed", False) or container.get_root() is None:
                                    return False
                                if ok:
                                    win._show_notice(
                                        t(
                                            "defp.notice_applied",
                                            category=ctitle,
                                            app=chosen["name"],
                                            n=count,
                                        )
                                    )
                                else:
                                    win._show_notice(t("defp.notice_failed", category=ctitle))
                                return False

                            GLib.idle_add(_done)

                        threading.Thread(target=_apply_worker, daemon=True).start()

                dd.connect("notify::selected", _on_app_selected)
                row.append(dd)
            else:
                no_lbl = Gtk.Label(label=t("defp.no_candidates"), xalign=0.0)
                no_lbl.add_css_class("hw-win7-meta-text")
                no_lbl.set_size_request(192, -1)
                no_lbl.set_valign(Gtk.Align.CENTER)
                row.append(no_lbl)

            assoc_rows_box.append(row)
        return False

    def _probe_mime_worker() -> None:
        if getattr(win, "_destroyed", False):
            return
        probed: list[tuple[dict[str, Any], str, list[dict[str, str]]]] = []
        for spec in DEFAULT_APP_CATEGORIES:
            if getattr(win, "_destroyed", False) or getattr(win, "_defp_page_gen", 0) != defp_gen:
                return
            default_id, candidates = query_gio_mime(spec["probe_mime"], spec["preferred"])
            probed.append((spec, default_id, candidates))
        GLib.idle_add(_populate_assoc_table, probed)

    threading.Thread(target=_probe_mime_worker, name="aero7-cp-defp-mime", daemon=True).start()

    # Compact flat Aero7 Suite & PotPlayer companion status line + standard Win7 action buttons
    comp_parts = [
        f"{t(name_key)}: {t('defp.status_installed') if installed_map.get(did) else t('defp.status_not_installed')}"
        for did, name_key, _cat_id in AERO7_COMPANIONS
    ]
    comp_line = Gtk.Label(label="   •   ".join(comp_parts), xalign=0.0)
    comp_line.add_css_class("hw-win7-meta-text")
    comp_line.set_wrap(True)
    comp_line.set_margin_top(6)
    pane.append(comp_line)

    act_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    act_row.set_margin_top(6)

    btn_restore_a7 = Gtk.Button(label=t("defp.btn_restore_aero7"))
    btn_restore_a7.add_css_class("aero7-win7-btn")
    btn_restore_a7.connect("clicked", lambda _b: _restore_aero7())
    act_row.append(btn_restore_a7)

    btn_pot = Gtk.Button(label=t("defp.btn_set_potplayer"))
    btn_pot.add_css_class("aero7-win7-btn")
    btn_pot.set_sensitive(has_pot)
    btn_pot.connect("clicked", lambda _b: _set_potplayer())
    act_row.append(btn_pot)

    btn_gcc = Gtk.Button(label=t("defp.btn_gnome"))
    btn_gcc.add_css_class("aero7-win7-btn")
    btn_gcc.connect("clicked", lambda _b: win._dispatch_action(("gcc", "default-apps")))
    act_row.append(btn_gcc)
    pane.append(act_row)

rebuild_defaults_page = rebuild_default_programs_page
