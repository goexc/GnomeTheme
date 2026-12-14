#!/usr/bin/env python3
"""
Aero7 Control Panel - Hardware & Default Programs Sub-Pages:
  - Sound (`rebuild_sound_page`)
  - Display (`rebuild_display_page`)
  - Mouse & Pointers (`rebuild_mouse_page`)
  - Default Programs (`rebuild_default_programs_page` / `rebuild_defaults_page`)
"""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

import cairo
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gio", "2.0")
gi.require_version("Pango", "1.0")

from gi.repository import GLib, Gtk, Pango  # noqa: E402

from common.aero7_window import make_color_icon  # noqa: E402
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
    find_desktop_file,
    get_active_sound_scheme_summary,
    is_startup_sound_enabled,
    load_gsettings_schema,
    make_kelvin_swatch,
    make_monitor_topology_widget,
    make_mouse_diagram_widget,
    play_sound_event_async,
    query_gio_mime,
    resolve_curated_text_scale_meta,
    resolve_decoupled_text_scale,
    resolve_unified_display_scale,
    set_mutter_fractional_scaling_enabled,
    set_startup_sound_enabled,
    snap_to_curated_text_scale,
)
from ..dialogs.mouse_dialog import open_mouse_properties_dialog  # noqa: E402
from ..dialogs.sound_dialog import open_sound_properties_dialog  # noqa: E402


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
            _focus_assoc_table,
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
