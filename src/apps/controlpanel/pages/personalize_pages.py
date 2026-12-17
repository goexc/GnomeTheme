#!/usr/bin/env python3
"""
Aero7 Control Panel - Personalization Sub-Pages:
  - Personalization 7-Theme Hub (`rebuild_personalization_page` / `rebuild_personalize_page`)
  - Desktop Background & Slideshow (`rebuild_desktop_background_page` / `rebuild_wallpaper_page`)
  - Window Color and Appearance (`rebuild_window_color_page`)

Permanent Design Lock (ADR-0001): Personalization strictly has NO Screen Saver tile or dialog.
"""

from __future__ import annotations

import copy
import datetime
import os
import re
import threading
import time
from pathlib import Path
from typing import Any, Callable

import cairo
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gio", "2.0")
gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Pango", "1.0")

from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk, Pango  # noqa: E402

from common.aero7_file_dialog import select_folder_dialog  # noqa: E402
from common.aero7_window import (  # noqa: E402
    Win32MenuPopover,
    make_color_icon,
    show_aero7_confirm_dialog,
    show_aero7_prompt_dialog,
)
from .. import ensure_controlpanel_css  # noqa: E402
from ..backend.personalize_backend import (  # noqa: E402
    BUILTIN_AERO_THEMES,
    PICTURE_POSITIONS,
    SLIDESHOW_INTERVALS_SEC,
    SOLID_BG_COLORS,
    WIN7_GLASS_SWATCHES,
    _apply_aero_theme_settings,
    _clamp_float,
    _clear_box,
    _collect_live_theme_fingerprint,
    _default_backgrounds_dir,
    _describe_desktop_background_summary,
    _find_matching_win7_swatch_hex,
    _find_win7_swatch_name,
    _hex_to_hsl,
    _hex_to_rgb,
    _hsl_to_hex,
    _load_cached_thumb_pixbuf,
    _load_gsettings,
    _make_bg_position_preview,
    _make_bottom_tile_bg_icon,
    _make_bottom_tile_color_icon,
    _make_bottom_tile_sound_icon,
    _make_hsv_gradient_bar,
    _make_win7_disclosure_orb,
    _make_win7_info_badge,
    _make_win7_swatch_gem,
    _make_win7_theme_card_preview,
    _pixbuf_to_surface,
    _read_transparency_enabled,
    _safe_is_dir,
    _safe_is_file,
    _schema_has_key,
    _uri_to_local_path,
    _write_transparency_enabled,
    apply_sound_scheme,
    delete_custom_theme,
    detect_active_theme,
    discover_wallpapers,
    get_active_sound_scheme_summary,
    get_current_gnome_wallpaper_uri,
    load_active_theme_state,
    load_custom_themes,
    load_slideshow_config,
    mirror_colorization_to_dwm_config_toml,
    pick_next_wallpaper,
    probe_slideshow_timer_status_async,
    resolve_theme_wallpapers,
    restore_gnome_background,
    save_active_theme_state,
    save_current_custom_theme,
    save_slideshow_config,
    set_gnome_solid_background,
    set_gnome_wallpaper,
    snapshot_gnome_background,
    sync_slideshow_systemd_async,
)
from ..dialogs.deskicons_dialog import open_desktop_icons_dialog  # noqa: E402
from ..dialogs.mouse_dialog import open_mouse_pointers_dialog  # noqa: E402
from ..dialogs.sound_dialog import open_sound_properties_from_personalize  # noqa: E402


def rebuild_personalization_page(
    win: Any,
    make_glass_swatch_tile_fn: Callable[[str], Gtk.DrawingArea] | None = None,
) -> None:
    """
    Build the 1:1 Windows 7 Ultimate Personalization Hub (M9.1):
      - Left Sidebar: Control Panel Home, Change desktop icons (M9.7 dialog),
        Change mouse pointers (M9.8 Track C dialog), Change your account picture
        (M9.7 wizard page), and bottom See also (Display / Taskbar & Start Menu / Ease of Access).
      - Center Scrollable White Bordered Theme Gallery:
          * My Themes (live Unsaved Theme detection + Save theme + saved custom themes with right-click/delete)
          * Aero Themes (7) (Windows 7 / Architecture / Characters / Landscapes / Nature / Scenes / China)
            with Cairo Win7 stacked wallpaper collage + bottom-left translucent Aero Glass color square.
      - Bottom 3 Entry Tiles ONLY (NO Screen Saver):
          * Desktop Background (M9.2)
          * Window Color (M9.3)
          * Sounds (M9.4 Track C bridge)
    """
    _ = make_glass_swatch_tile_fn
    ensure_controlpanel_css()
    container = win._page_containers["personalization"]
    _clear_box(container)
    win._pers_widgets = {}
    t = win.i18n.t
    gs = win.gsettings
    has_gs = gs is not None

    def _open_change_picture() -> None:
        win._change_picture_return_page = "personalization"
        win.navigate("change_picture", record_history=True)

    shell, pane = win._make_subpage_shell(
        "personalization",
        primary_links=[
            (t("pers.sidebar.desktop_icons"), lambda: open_desktop_icons_dialog(win), False),
            (t("pers.sidebar.mouse_pointers"), lambda: open_mouse_pointers_dialog(win), False),
            (t("pers.sidebar.account_picture"), _open_change_picture, False),
        ],
        see_also_links=[
            (t("app.display"), lambda: win.navigate("display")),
            (t("pers.sidebar.taskbar_start"), lambda: win._dispatch_action(("app", "aero7-prefs"))),
            (t("pers.sidebar.ease_access"), lambda: win._dispatch_action(("gcc", "universal-access"))),
        ],
        scrollable=False,
    )
    pane.add_css_class("cp-b2-pers-pane")
    pane.set_spacing(6)
    container.append(shell)

    title = Gtk.Label(label=t("pers.hub_title"), xalign=0.0)
    title.add_css_class("cp-page-title")
    pane.append(title)

    sub = Gtk.Label(label=t("pers.hub_subtitle"), xalign=0.0)
    sub.add_css_class("cp-page-subtitle")
    sub.set_wrap(True)
    pane.append(sub)

    if not has_gs:
        warn = Gtk.Label(label=t("notice.gsettings_missing"), xalign=0.0)
        warn.add_css_class("cp-notice-bar")
        warn.set_wrap(True)
        pane.append(warn)

    # Center White Bordered Scrollable Theme Gallery (1:1 Win7)
    gallery_frame = Gtk.ScrolledWindow()
    gallery_frame.add_css_class("cp-pers-gallery-frame")
    gallery_frame.add_css_class("cp-b2-gallery-frame")
    gallery_frame.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    gallery_frame.set_hexpand(True)
    gallery_frame.set_vexpand(True)
    gallery_frame.set_min_content_height(248)
    pane.append(gallery_frame)

    gallery_inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    gallery_inner.add_css_class("cp-pers-gallery-inner")
    gallery_inner.add_css_class("cp-b2-gallery-inner")
    gallery_frame.set_child(gallery_inner)

    my_themes_section = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    gallery_inner.append(my_themes_section)

    aero_section = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    gallery_inner.append(aero_section)

    # Bottom 3-Entry Bar: Authentic Win7 Vertical Icon-on-Top + Centered Blue Title + Gray Subtitle
    # (Desktop Background | Window Color | Sounds — STRICTLY NO Screen Saver)
    bottom_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
    bottom_bar.add_css_class("cp-pers-bottom-bar")
    bottom_bar.add_css_class("cp-b2-bottom-bar")
    bottom_bar.set_homogeneous(True)
    bottom_bar.set_margin_top(4)
    pane.append(bottom_bar)

    color_icon_state: dict[str, Any] = {"tint": "#74B8FC", "transparency": True, "opacity": 0.34}
    bottom_refs: dict[str, Any] = {}

    def _make_bottom_entry(
        icon_slot: Gtk.Box,
        title_text: str,
        on_click: Callable[[], Any],
    ) -> Gtk.Label:
        btn = Gtk.Button()
        btn.add_css_class("cp-win7-bottom-tile")
        btn.add_css_class("cp-b2-bottom-tile")
        btn.set_cursor_from_name("pointer")
        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        col.set_halign(Gtk.Align.CENTER)
        col.set_valign(Gtk.Align.CENTER)

        icon_slot.set_halign(Gtk.Align.CENTER)
        icon_slot.set_valign(Gtk.Align.CENTER)
        icon_slot.set_size_request(56, 48)
        icon_slot.set_margin_bottom(2)
        col.append(icon_slot)

        tl = Gtk.Label(label=title_text)
        tl.add_css_class("cp-win7-bottom-tile-title")
        tl.set_halign(Gtk.Align.CENTER)
        tl.set_justify(Gtk.Justification.CENTER)
        col.append(tl)

        sl = Gtk.Label(label="")
        sl.add_css_class("cp-win7-bottom-tile-sub")
        sl.set_halign(Gtk.Align.CENTER)
        sl.set_justify(Gtk.Justification.CENTER)
        sl.set_ellipsize(Pango.EllipsizeMode.END)
        sl.set_max_width_chars(24)
        col.append(sl)

        btn.set_child(col)
        btn.connect("clicked", lambda _b: on_click())
        bottom_bar.append(btn)
        return sl

    bg_icon_slot = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
    bg_sub_lbl = _make_bottom_entry(
        bg_icon_slot,
        t("pers.bottom.bg_title"),
        lambda: win.navigate("desktop_background", record_history=True),
    )

    color_icon_slot = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
    color_gem_da = _make_bottom_tile_color_icon(color_icon_state)
    color_icon_slot.append(color_gem_da)
    color_sub_lbl = _make_bottom_entry(
        color_icon_slot,
        t("pers.bottom.color_title"),
        lambda: win.navigate("window_color", record_history=True),
    )

    def _on_sound_dialog_applied() -> None:
        if getattr(win, "current_page", "") == "personalization":
            try:
                _rebuild_theme_gallery()
            except Exception:
                pass

    snd_icon_slot = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
    snd_ic = _make_bottom_tile_sound_icon()
    snd_icon_slot.append(snd_ic)
    snd_sub_lbl = _make_bottom_entry(
        snd_icon_slot,
        t("pers.bottom.sound_title"),
        lambda: open_sound_properties_from_personalize(win, on_applied=_on_sound_dialog_applied),
    )

    bottom_refs["bg_icon_slot"] = bg_icon_slot
    bottom_refs["bg_sub"] = bg_sub_lbl
    bottom_refs["color_da"] = color_gem_da
    bottom_refs["color_sub"] = color_sub_lbl
    bottom_refs["snd_sub"] = snd_sub_lbl

    aero_card_buttons: dict[str, Gtk.Button] = {}
    apply_gen = [0]

    def _refresh_bottom_summaries(live: dict[str, Any] | None = None) -> None:
        if live is None:
            live = _collect_live_theme_fingerprint(win.gsettings)
        # 1. Desktop Background summary + mini monitor icon
        bg_sub_lbl.set_text(_describe_desktop_background_summary(live, t))
        _clear_box(bg_icon_slot)
        is_solid = live.get("picture_options") == "none"
        wp_p = None if is_solid else _uri_to_local_path(live.get("picture_uri", ""))
        bg_icon_slot.append(
            _make_bottom_tile_bg_icon(
                wp_p,
                solid_color=live.get("primary_color") if is_solid else None,
                tint_hex=live.get("tint", "#74B8FC"),
            )
        )

        # 2. Window Color summary + live gem icon
        tint_hex = live.get("tint", "#74B8FC")
        trans = bool(live.get("transparency", True))
        op = 0.34
        if win.gsettings is not None and _schema_has_key(win.gsettings, "glass-opacity"):
            try:
                op = float(win.gsettings.get_double("glass-opacity"))
            except Exception:
                pass
        color_icon_state["tint"] = tint_hex
        color_icon_state["transparency"] = trans
        color_icon_state["opacity"] = op
        color_gem_da.queue_draw()
        cname = _find_win7_swatch_name(tint_hex, t)
        if not trans:
            cname = t("pers.bottom.color_opaque_fmt", name=cname)
        color_sub_lbl.set_text(cname)

        # 3. Sounds summary
        snd_sub_lbl.set_text(get_active_sound_scheme_summary(t))

    def _on_save_theme_clicked(*_args: Any) -> None:
        def _do_save(entered_name: str) -> None:
            ok, _path, err = save_current_custom_theme(entered_name, win.gsettings)
            if ok:
                win._show_notice(t("pers.theme_saved", name=entered_name))
                _rebuild_theme_gallery()
            else:
                win._show_notice(t("pers.theme_save_failed", err=err))

        show_aero7_prompt_dialog(
            win,
            title=t("pers.save_title"),
            default_text=t("pers.save_default"),
            on_ok=_do_save,
            prompt_label=t("pers.save_prompt"),
            ok_label=t("pers.btn_ok"),
            cancel_label=t("pers.btn_cancel"),
            select_stem=False,
        )

    def _apply_builtin_theme(theme_def: dict[str, Any]) -> None:
        apply_gen[0] += 1
        cur_gen = apply_gen[0]
        _apply_aero_theme_settings(win, theme_def)
        apply_sound_scheme(str(theme_def.get("sound_scheme") or "Aero7-Sounds"))
        save_active_theme_state({"kind": "builtin", "id": theme_def["id"]})
        th_name = t(theme_def["name_key"])
        win._show_notice(t("pers.theme_applied", name=th_name))

        def _wp_worker() -> None:
            wps = resolve_theme_wallpapers(theme_def, ensure_fallback=True)
            is_slide = bool(theme_def.get("slideshow", False)) and len(wps) >= 2
            first_wp = wps[0] if wps else None
            interval_min = int(theme_def.get("interval_minutes", 30))

            def _commit_on_main() -> bool:
                if apply_gen[0] != cur_gen:
                    return False
                if first_wp is not None:
                    set_gnome_wallpaper(first_wp, "zoom")
                slide_cfg = load_slideshow_config()
                slide_cfg["enabled"] = is_slide
                slide_cfg["picture_options"] = "zoom"
                slide_cfg["interval_minutes"] = interval_min
                slide_cfg["interval_seconds"] = interval_min * 60
                slide_cfg["shuffle"] = False
                slide_cfg["theme_id"] = str(theme_def["id"])
                if wps:
                    slide_cfg["folders"] = [str(wps[0].parent)]
                    slide_cfg["selected_wallpapers"] = [str(p) for p in wps] if is_slide else []
                    slide_cfg["last_wallpaper"] = str(first_wp)
                    slide_cfg["current_index"] = 0
                save_slideshow_config(slide_cfg)
                sync_slideshow_systemd_async(slide_cfg)
                _rebuild_theme_gallery()
                return False

            GLib.idle_add(_commit_on_main)

        threading.Thread(target=_wp_worker, daemon=True).start()

    def _apply_custom_theme(data: dict[str, Any]) -> None:
        _apply_aero_theme_settings(win, data)
        if data.get("sound_scheme"):
            apply_sound_scheme(str(data["sound_scheme"]))
        pic_opt = str(data.get("picture_options") or "zoom")
        saved_slide = data.get("slideshow") if isinstance(data.get("slideshow"), dict) else None
        if pic_opt == "none":
            set_gnome_solid_background(str(data.get("primary_color") or "#3A6EA5"))
            scfg = load_slideshow_config()
            scfg["enabled"] = False
            scfg["theme_id"] = ""
            save_slideshow_config(scfg)
            sync_slideshow_systemd_async(scfg)
        else:
            wp_uri = str(data.get("wallpaper_uri") or "")
            if wp_uri:
                local_p = _uri_to_local_path(wp_uri)
                if local_p is not None and _safe_is_file(local_p):
                    set_gnome_wallpaper(local_p, pic_opt)
            scfg = load_slideshow_config()
            if saved_slide is not None:
                scfg["enabled"] = bool(saved_slide.get("enabled", False))
                if saved_slide.get("folders"):
                    scfg["folders"] = list(saved_slide["folders"])
                scfg["selected_wallpapers"] = list(saved_slide.get("selected_wallpapers") or [])
                scfg["interval_seconds"] = int(saved_slide.get("interval_seconds", 1800))
                scfg["interval_minutes"] = int(saved_slide.get("interval_minutes", 30))
                scfg["shuffle"] = bool(saved_slide.get("shuffle", False))
                scfg["picture_options"] = pic_opt
                scfg["theme_id"] = str(saved_slide.get("theme_id") or "")
            else:
                scfg["enabled"] = False
                scfg["theme_id"] = ""
            save_slideshow_config(scfg)
            sync_slideshow_systemd_async(scfg)

        save_active_theme_state({"kind": "custom", "id": data["id"]})
        win._show_notice(t("pers.theme_applied", name=data["name"]))
        _rebuild_theme_gallery()

    def _confirm_delete_custom(data: dict[str, Any]) -> None:
        def _confirmed() -> None:
            if delete_custom_theme(data["path"]):
                win._show_notice(t("pers.theme_deleted", name=data["name"]))
                _rebuild_theme_gallery()

        show_aero7_confirm_dialog(
            win,
            title=t("pers.theme_delete_title"),
            message=t("pers.theme_delete_msg", name=data["name"]),
            on_confirm=_confirmed,
            confirm_label=t("pers.btn_delete"),
            cancel_label=t("pers.btn_cancel"),
            icon_name="dialog-warning",
            default_cancel=True,
        )

    def _rebuild_theme_gallery() -> None:
        custom_list = load_custom_themes()
        active_kind, active_id, live = detect_active_theme(win.gsettings, custom_list)

        # ---- Group 1: My Themes (Unsaved Theme + Saved Custom Themes) ----
        _clear_box(my_themes_section)
        my_count = len(custom_list) + (1 if active_kind == "unsaved" else 0)

        my_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        my_hdr.add_css_class("cp-pers-group-header")
        my_lbl = Gtk.Label(label=t("pers.grp.my_themes", n=my_count), xalign=0.0)
        my_lbl.add_css_class("cp-b2-group-title")
        my_hdr.append(my_lbl)
        my_rule = Gtk.Box()
        my_rule.add_css_class("cp-b2-group-rule")
        my_rule.set_hexpand(True)
        my_rule.set_valign(Gtk.Align.CENTER)
        my_hdr.append(my_rule)

        save_link = Gtk.Button(label=t("pers.link_save_theme"))
        save_link.add_css_class("cp-win7-link")
        save_link.set_cursor_from_name("pointer")
        save_link.connect("clicked", _on_save_theme_clicked)
        my_hdr.append(save_link)
        my_themes_section.append(my_hdr)

        if my_count > 0:
            my_flow = Gtk.FlowBox()
            my_flow.set_selection_mode(Gtk.SelectionMode.NONE)
            my_flow.set_homogeneous(True)
            my_flow.set_halign(Gtk.Align.START)
            my_flow.set_min_children_per_line(1)
            my_flow.set_max_children_per_line(7)
            my_flow.set_column_spacing(2)
            my_flow.set_row_spacing(6)
            my_themes_section.append(my_flow)

            # Live "Unsaved Theme" tile when current state diverges from saved/built-in themes
            if active_kind == "unsaved":
                u_btn = Gtk.Button()
                u_btn.add_css_class("cp-win7-theme-tile")
                u_btn.add_css_class("cp-b2-theme-tile")
                u_btn.add_css_class("selected")
                u_btn.set_hexpand(False)
                u_btn.set_cursor_from_name("pointer")
                u_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
                u_col.set_halign(Gtk.Align.CENTER)

                live_is_solid = live.get("picture_options") == "none"
                live_slide = live.get("slideshow") or {}
                live_wps: list[Path] = []
                if not live_is_solid:
                    if live_slide.get("enabled") and live_slide.get("selected_wallpapers"):
                        live_wps = [
                            Path(p) for p in live_slide["selected_wallpapers"][:3] if _safe_is_file(Path(p))
                        ]
                    if not live_wps:
                        cur_wp = _uri_to_local_path(live.get("picture_uri", ""))
                        if cur_wp is not None and _safe_is_file(cur_wp):
                            live_wps = [cur_wp]

                u_op = 0.34
                if win.gsettings is not None and _schema_has_key(win.gsettings, "glass-opacity"):
                    try:
                        u_op = float(win.gsettings.get_double("glass-opacity"))
                    except Exception:
                        pass

                u_col.append(
                    _make_win7_theme_card_preview(
                        live.get("tint", "#74B8FC"),
                        u_op,
                        wallpaper_paths=live_wps,
                        stacked=bool(live_slide.get("enabled") and not live_is_solid),
                        transparent=bool(live.get("transparency", True)),
                        solid_color=live.get("primary_color") if live_is_solid else None,
                    )
                )
                ulbl = Gtk.Label(label=t("pers.unsaved_theme"))
                ulbl.add_css_class("cp-b2-theme-title")
                ulbl.set_ellipsize(Pango.EllipsizeMode.END)
                ulbl.set_max_width_chars(14)
                u_col.append(ulbl)
                u_btn.set_child(u_col)
                u_btn.connect("clicked", _on_save_theme_clicked)
                my_flow.append(u_btn)

            # Saved custom theme tiles (with right-click Apply/Delete menu + corner delete button)
            for cth in custom_list:
                card_ov = Gtk.Overlay()
                apply_btn = Gtk.Button()
                apply_btn.add_css_class("cp-win7-theme-tile")
                apply_btn.add_css_class("cp-b2-theme-tile")
                apply_btn.set_hexpand(False)
                if active_kind == "custom" and active_id == cth["id"]:
                    apply_btn.add_css_class("selected")
                apply_btn.set_cursor_from_name("pointer")

                col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
                col.set_halign(Gtk.Align.CENTER)
                c_solid = cth.get("primary_color") if cth.get("picture_options") == "none" else None
                c_slide = cth.get("slideshow") if isinstance(cth.get("slideshow"), dict) else {}
                c_wps: list[Path] = []
                if not c_solid:
                    if c_slide.get("enabled") and c_slide.get("selected_wallpapers"):
                        c_wps = [Path(p) for p in c_slide["selected_wallpapers"][:3] if _safe_is_file(Path(p))]
                    if not c_wps:
                        wp_local = _uri_to_local_path(cth.get("wallpaper_uri", ""))
                        if wp_local is not None and _safe_is_file(wp_local):
                            c_wps = [wp_local]

                col.append(
                    _make_win7_theme_card_preview(
                        cth["glass_tint_color"],
                        float(cth["glass_opacity"]),
                        wallpaper_paths=c_wps,
                        stacked=bool(c_slide.get("enabled") and not c_solid),
                        transparent=bool(cth.get("enable_glass_transparency", True)),
                        solid_color=c_solid,
                    )
                )
                nlbl = Gtk.Label(label=cth["name"])
                nlbl.add_css_class("cp-b2-theme-title")
                nlbl.set_ellipsize(Pango.EllipsizeMode.END)
                nlbl.set_max_width_chars(14)
                col.append(nlbl)
                apply_btn.set_child(col)
                apply_btn.connect("clicked", lambda _b, d=cth: _apply_custom_theme(d))

                # Right-click Win32 context menu (Apply / Delete)
                rclick = Gtk.GestureClick()
                rclick.set_button(3)

                def _on_rclick(
                    _g: Gtk.GestureClick,
                    _n: int,
                    x: float,
                    y: float,
                    anchor: Gtk.Button = apply_btn,
                    d: dict[str, Any] = cth,
                ) -> None:
                    pop = Win32MenuPopover(anchor, min_width=156)
                    pop.add_item(
                        t("pers.menu_apply"),
                        lambda: _apply_custom_theme(d),
                        bold=True,
                    )
                    pop.add_separator()
                    pop.add_item(
                        t("pers.menu_delete"),
                        lambda: _confirm_delete_custom(d),
                    )
                    def _cleanup_pop(p: Win32MenuPopover) -> None:
                        def _do_unparent() -> bool:
                            try:
                                if p.get_parent() is not None:
                                    p.unparent()
                            except Exception:
                                pass
                            return False

                        GLib.idle_add(_do_unparent)

                    pop.connect("closed", _cleanup_pop)
                    pop.popup_at(x, y)

                rclick.connect("pressed", _on_rclick)
                apply_btn.add_controller(rclick)
                card_ov.set_child(apply_btn)

                # Subtle corner delete button for quick deletion
                del_btn = Gtk.Button(label="×")
                del_btn.add_css_class("cp-theme-del-badge")
                del_btn.set_tooltip_text(t("pers.menu_delete"))
                del_btn.set_halign(Gtk.Align.END)
                del_btn.set_valign(Gtk.Align.START)
                del_btn.set_margin_top(2)
                del_btn.set_margin_end(2)
                del_btn.set_cursor_from_name("pointer")
                del_btn.connect("clicked", lambda _b, d=cth: _confirm_delete_custom(d))
                card_ov.add_overlay(del_btn)
                my_flow.append(card_ov)

        # ---- Group 2: Aero Themes (7) — Single Horizontal Row at Standard Width ----
        if not aero_card_buttons:
            _clear_box(aero_section)
            ae_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            ae_hdr.add_css_class("cp-pers-group-header")
            ae_lbl = Gtk.Label(label=t("pers.grp.aero_themes", n=len(BUILTIN_AERO_THEMES)), xalign=0.0)
            ae_lbl.add_css_class("cp-b2-group-title")
            ae_hdr.append(ae_lbl)
            ae_rule = Gtk.Box()
            ae_rule.add_css_class("cp-b2-group-rule")
            ae_rule.set_hexpand(True)
            ae_rule.set_valign(Gtk.Align.CENTER)
            ae_hdr.append(ae_rule)
            aero_section.append(ae_hdr)

            theme_flow = Gtk.FlowBox()
            theme_flow.set_selection_mode(Gtk.SelectionMode.NONE)
            theme_flow.set_homogeneous(True)
            theme_flow.set_halign(Gtk.Align.START)
            theme_flow.set_min_children_per_line(1)
            theme_flow.set_max_children_per_line(7)
            theme_flow.set_column_spacing(2)
            theme_flow.set_row_spacing(6)
            aero_section.append(theme_flow)

            for th in BUILTIN_AERO_THEMES:
                btn = Gtk.Button()
                btn.add_css_class("cp-win7-theme-tile")
                btn.add_css_class("cp-b2-theme-tile")
                btn.set_hexpand(False)
                btn.set_cursor_from_name("pointer")
                btn.set_tooltip_text(f"{t(th['name_key'])} · {th['glass_tint_color']} · {t(th['sound_label_key'])}")

                col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
                col.set_halign(Gtk.Align.CENTER)
                wp_preview_list = resolve_theme_wallpapers(th, ensure_fallback=False)
                col.append(
                    _make_win7_theme_card_preview(
                        th["glass_tint_color"],
                        float(th["glass_opacity"]),
                        palette=th["palette"],
                        wallpaper_paths=wp_preview_list[:3],
                        stacked=bool(th.get("slideshow", False)),
                        transparent=True,
                    )
                )
                name_lbl = Gtk.Label(label=t(th["name_key"]))
                name_lbl.add_css_class("cp-b2-theme-title")
                name_lbl.set_ellipsize(Pango.EllipsizeMode.END)
                name_lbl.set_max_width_chars(14)
                col.append(name_lbl)
                btn.set_child(col)
                btn.connect("clicked", lambda _b, td=th: _apply_builtin_theme(td))
                theme_flow.append(btn)
                aero_card_buttons[th["id"]] = btn

        for tid, btn in aero_card_buttons.items():
            if active_kind == "builtin" and active_id == tid:
                btn.add_css_class("selected")
            else:
                btn.remove_css_class("selected")

        _refresh_bottom_summaries(live)

    win._pers_widgets["refresh_hub_live"] = _rebuild_theme_gallery
    _rebuild_theme_gallery()


def rebuild_desktop_background_page(win: Any) -> None:
    """
    Build the 1:1 Windows 7 Desktop Background sub-page:
      - Breadcrumb: Control Panel > Appearance and Personalization > Personalization > Desktop Background
      - Full-width white pane (no left sidebar)
      - Picture Location dropdown (Windows Desktop Backgrounds / 7 Theme Groups / Pictures Library / Solid Colors / Browse...)
      - Select all / Clear all buttons
      - Grouped wallpaper thumbnail grid with single-click preview + checkbox multi-select (auto-activates slideshow at >= 2)
      - Picture position (Fill/Fit/Stretch/Tile/Center), Change picture every (10s..1d), Shuffle
      - Save changes / Cancel (lossless rollback to pre-entry GNOME background & slideshow snapshot)
    """
    ensure_controlpanel_css()
    container = win._page_containers["desktop_background"]
    _clear_box(container)
    t = win.i18n.t

    # Capture lossless pre-entry rollback snapshot
    bg_snapshot = snapshot_gnome_background()
    slide_snapshot = copy.deepcopy(load_slideshow_config())
    active_theme_snapshot = load_active_theme_state()

    pane = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    pane.add_css_class("cp-b2-bg-pane")
    pane.set_hexpand(True)
    pane.set_vexpand(True)
    container.append(pane)

    title = Gtk.Label(label=t("bg.title"), xalign=0.0)
    title.add_css_class("cp-page-title")
    pane.append(title)

    sub = Gtk.Label(label=t("bg.subtitle"), xalign=0.0)
    sub.add_css_class("cp-page-subtitle")
    sub.set_wrap(True)
    pane.append(sub)

    # Initial live state
    init_is_solid = bg_snapshot.get("picture-options") == "none"
    init_solid_hex = (bg_snapshot.get("primary-color") or "#3A6EA5").strip().upper()
    init_pos = str(bg_snapshot.get("picture-options") or slide_snapshot.get("picture_options") or "zoom")
    valid_pos_ids = [p for p, _ in PICTURE_POSITIONS]
    if init_pos not in valid_pos_ids:
        init_pos = "zoom"

    init_selected: list[str] = []
    if not init_is_solid:
        if slide_snapshot.get("enabled") and slide_snapshot.get("selected_wallpapers"):
            init_selected = [
                str(Path(p)) for p in slide_snapshot["selected_wallpapers"] if _safe_is_file(Path(p))
            ]
        if not init_selected:
            cur_p = _uri_to_local_path(bg_snapshot.get("picture-uri", ""))
            if cur_p is not None and _safe_is_file(cur_p):
                init_selected = [str(cur_p)]

    state: dict[str, Any] = {
        "loc_id": "solid" if init_is_solid else "win_all",
        "selected_paths": list(dict.fromkeys(init_selected)),
        "solid_color": init_solid_hex if re.fullmatch(r"#[0-9A-F]{6}", init_solid_hex) else "#3A6EA5",
        "picture_options": init_pos,
        "interval_seconds": int(slide_snapshot.get("interval_seconds", 1800)),
        "shuffle": bool(slide_snapshot.get("shuffle", False)),
        "custom_folders": [],
        "visible_paths": [],
        "tile_checks": {},  # str(path) -> Gtk.CheckButton
        "tile_overlays": {},  # str(path) -> Gtk.Widget
        "syncing": False,
        "gen": 0,
        "pos_surf_gen": 0,
    }
    pos_preview_surf: list[cairo.ImageSurface | None] = [None]
    pos_solid_hex: list[str] = [state["solid_color"]]

    # Preserve any custom folder from slideshow.json not under default aero7 themes
    pics_dir = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_PICTURES) or str(Path.home() / "Pictures")
    for fld in slide_snapshot.get("folders", []):
        fp = Path(os.path.expanduser(fld))
        if not _safe_is_dir(fp):
            continue
        fstr = str(fp)
        low = fstr.replace("\\", "/").lower()
        if "/backgrounds/aero7-glass/" in low or low.endswith("/backgrounds") or fstr == pics_dir:
            continue
        if fstr not in state["custom_folders"]:
            state["custom_folders"].append(fstr)

    # Top toolbar (1:1 Win7): [Picture location:] [Compact DropDown] [Browse...]  <spacer>  [Select all] [Clear all]
    top_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    top_bar.set_margin_top(2)
    pane.append(top_bar)

    loc_lbl = Gtk.Label(label=t("bg.loc_label"), xalign=0.0)
    loc_lbl.add_css_class("cp-b2-wc-label")
    loc_lbl.set_valign(Gtk.Align.CENTER)
    top_bar.append(loc_lbl)

    loc_holder = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
    loc_holder.set_hexpand(False)
    loc_holder.set_size_request(216, -1)
    top_bar.append(loc_holder)

    btn_browse = Gtk.Button(label=t("bg.btn_browse"))
    btn_browse.add_css_class("aero7-win7-btn")
    btn_browse.add_css_class("cp-b2-compact-btn")
    top_bar.append(btn_browse)

    top_spacer = Gtk.Box()
    top_spacer.set_hexpand(True)
    top_bar.append(top_spacer)

    btn_select_all = Gtk.Button(label=t("bg.btn_select_all"))
    btn_select_all.add_css_class("aero7-win7-btn")
    btn_select_all.add_css_class("cp-b2-compact-btn")
    top_bar.append(btn_select_all)

    btn_clear_all = Gtk.Button(label=t("bg.btn_clear_all"))
    btn_clear_all.add_css_class("aero7-win7-btn")
    btn_clear_all.add_css_class("cp-b2-compact-btn")
    top_bar.append(btn_clear_all)

    # Middle Scrollable Thumbnail Gallery (Win7 crisp recessed white canvas)
    gal_scroll = Gtk.ScrolledWindow()
    gal_scroll.add_css_class("cp-win7-sunken-list")
    gal_scroll.add_css_class("cp-b2-bg-scroll")
    gal_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    gal_scroll.set_hexpand(True)
    gal_scroll.set_vexpand(True)
    gal_scroll.set_min_content_height(240)
    pane.append(gal_scroll)

    gal_inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    gal_inner.add_css_class("cp-b2-bg-inner")
    gal_scroll.set_child(gal_inner)

    # Bottom Controls Row (1:1 Win7: 44px Picture Position combo with live preview | Interval + Shuffle)
    opts_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=18)
    opts_row.set_margin_top(4)
    opts_row.set_halign(Gtk.Align.START)
    opts_row.set_valign(Gtk.Align.START)
    pane.append(opts_row)

    pos_label_map: dict[str, str] = {pid: t(k) for pid, k in PICTURE_POSITIONS}

    pos_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    pos_col.set_valign(Gtk.Align.START)
    pos_lbl = Gtk.Label(label=t("bg.pos_label"), xalign=0.0)
    pos_lbl.add_css_class("cp-b2-wc-label")
    pos_col.append(pos_lbl)

    pos_btn = Gtk.Button()
    pos_btn.add_css_class("cp-b2-pos-combo")
    pos_btn.set_cursor_from_name("pointer")
    pos_btn_inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    pos_btn_inner.set_valign(Gtk.Align.CENTER)
    pos_preview_da = _make_bg_position_preview(
        lambda: state["picture_options"],
        pos_preview_surf,
        pos_solid_hex,
    )
    pos_btn_inner.append(pos_preview_da)
    pos_btn_lbl = Gtk.Label(
        label=pos_label_map.get(state["picture_options"], t("pers.pos.zoom")),
        xalign=0.0,
    )
    pos_btn_lbl.set_hexpand(True)
    pos_btn_lbl.set_valign(Gtk.Align.CENTER)
    pos_btn_inner.append(pos_btn_lbl)
    pos_arrow = Gtk.Label(label="▾")
    pos_arrow.add_css_class("cp-b2-pos-arrow")
    pos_arrow.set_valign(Gtk.Align.CENTER)
    pos_btn_inner.append(pos_arrow)
    pos_btn.set_child(pos_btn_inner)
    pos_col.append(pos_btn)
    opts_row.append(pos_col)

    int_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    int_col.set_valign(Gtk.Align.START)
    int_lbl = Gtk.Label(label=t("bg.interval_label"), xalign=0.0)
    int_lbl.add_css_class("cp-b2-wc-label")
    int_col.append(int_lbl)

    int_ctrl_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
    int_ctrl_row.set_valign(Gtk.Align.CENTER)
    dd_interval = Gtk.DropDown.new_from_strings([t(k) for _, k in SLIDESHOW_INTERVALS_SEC])
    dd_interval.add_css_class("cp-dropdown")
    dd_interval.add_css_class("cp-b2-compact-dd")
    dd_interval.set_size_request(168, -1)
    # Pick closest interval index
    best_int_idx = 8  # 30 minutes
    best_diff = 10**9
    for idx, (sec_val, _) in enumerate(SLIDESHOW_INTERVALS_SEC):
        d = abs(sec_val - state["interval_seconds"])
        if d < best_diff:
            best_diff = d
            best_int_idx = idx
    dd_interval.set_selected(best_int_idx)
    int_ctrl_row.append(dd_interval)

    chk_shuffle = Gtk.CheckButton(label=t("bg.shuffle"))
    chk_shuffle.set_valign(Gtk.Align.CENTER)
    chk_shuffle.set_active(state["shuffle"])
    int_ctrl_row.append(chk_shuffle)

    int_col.append(int_ctrl_row)
    opts_row.append(int_col)

    # Bottom Edge-to-Edge Win7 #F0F0F0 48px Action Strip (Save changes / Cancel)
    act_footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    act_footer.add_css_class("cp-b2-action-footer")
    act_spacer = Gtk.Box()
    act_spacer.set_hexpand(True)
    act_footer.append(act_spacer)
    btn_save = Gtk.Button(label=t("bg.btn_save"))
    btn_save.add_css_class("aero7-win7-btn")
    btn_save.add_css_class("primary")
    btn_save.add_css_class("cp-b2-compact-btn")
    btn_cancel = Gtk.Button(label=t("bg.btn_cancel"))
    btn_cancel.add_css_class("aero7-win7-btn")
    btn_cancel.add_css_class("cp-b2-compact-btn")
    act_footer.append(btn_save)
    act_footer.append(btn_cancel)
    container.append(act_footer)

    def _refresh_pos_preview_image(explicit_path: Path | None = None) -> None:
        pos_solid_hex[0] = state["solid_color"]
        target: Path | None = explicit_path
        if target is None and state["selected_paths"]:
            cand = Path(state["selected_paths"][0])
            if _safe_is_file(cand):
                target = cand
        if target is None:
            cur_p = _uri_to_local_path(get_current_gnome_wallpaper_uri())
            if cur_p is not None and _safe_is_file(cur_p):
                target = cur_p
        if target is None:
            pos_preview_surf[0] = None
            pos_preview_da.queue_draw()
            return
        state["pos_surf_gen"] += 1
        my_gen = state["pos_surf_gen"]

        def _dec() -> None:
            pb = _load_cached_thumb_pixbuf(target, 88, 64)

            def _done() -> bool:
                if state["pos_surf_gen"] != my_gen:
                    return False
                pos_preview_surf[0] = _pixbuf_to_surface(pb) if pb is not None else None
                pos_preview_da.queue_draw()
                return False

            GLib.idle_add(_done)

        threading.Thread(target=_dec, daemon=True).start()

    def _select_picture_position(pos_val: str) -> None:
        state["picture_options"] = pos_val
        pos_btn_lbl.set_text(pos_label_map.get(pos_val, pos_val))
        pos_preview_da.queue_draw()
        bg_gs = _load_gsettings("org.gnome.desktop.background")
        if bg_gs is not None and _schema_has_key(bg_gs, "picture-options"):
            try:
                bg_gs.set_string("picture-options", pos_val)
            except Exception:
                pass

    def _on_pos_combo_clicked(_btn: Gtk.Button) -> None:
        if not pos_btn.get_sensitive():
            return
        pop = Win32MenuPopover(
            pos_btn,
            extra_class="cp-b2-pos-popover",
            min_width=184,
        )
        pop.set_position(Gtk.PositionType.TOP)
        pos_btn.add_css_class("open")

        for pid, lkey in PICTURE_POSITIONS:
            item_btn = Gtk.Button()
            item_btn.add_css_class("cp-b2-pos-item")
            item_btn.set_focus_on_click(False)
            item_btn.set_cursor_from_name("pointer")
            if pid == state["picture_options"]:
                item_btn.add_css_class("selected")
            irow = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            irow.set_valign(Gtk.Align.CENTER)
            irow.append(
                _make_bg_position_preview(
                    lambda mode_id=pid: mode_id,
                    pos_preview_surf,
                    pos_solid_hex,
                )
            )
            ilbl = Gtk.Label(label=t(lkey), xalign=0.0)
            ilbl.set_hexpand(True)
            ilbl.set_valign(Gtk.Align.CENTER)
            irow.append(ilbl)
            item_btn.set_child(irow)

            def _pick(_b: Gtk.Button, chosen: str = pid, p: Win32MenuPopover = pop) -> None:
                p.popdown()
                _select_picture_position(chosen)

            item_btn.connect("clicked", _pick)
            pop.menu_box.append(item_btn)

        def _on_pop_closed(p: Win32MenuPopover) -> None:
            pos_btn.remove_css_class("open")

            def _unparent_idle() -> bool:
                try:
                    if p.get_parent() is not None:
                        p.unparent()
                except Exception:
                    pass
                return False

            GLib.idle_add(_unparent_idle)

        pop.connect("closed", _on_pop_closed)
        pop.popup()

    def _update_controls_state() -> None:
        is_solid = state["loc_id"] == "solid"
        sel_n = len(state["selected_paths"])
        multi = (not is_solid) and sel_n >= 2
        btn_select_all.set_sensitive(not is_solid and bool(state["visible_paths"]))
        btn_clear_all.set_sensitive(not is_solid and sel_n > 0)
        pos_btn.set_sensitive(not is_solid)
        dd_interval.set_sensitive(multi)
        chk_shuffle.set_sensitive(multi)

        # Sync tile selection halos (checkboxes stay hidden on unselected tiles via CSS)
        prev = state["syncing"]
        state["syncing"] = True
        try:
            sel_set = set(state["selected_paths"])
            for pstr, ov in state["tile_overlays"].items():
                if pstr in sel_set:
                    ov.add_css_class("selected")
                else:
                    ov.remove_css_class("selected")
        finally:
            state["syncing"] = prev

    def _build_location_items() -> list[tuple[str, str]]:
        items: list[tuple[str, str]] = [("win_all", t("bg.loc_win_bg"))]
        for th in BUILTIN_AERO_THEMES:
            items.append((f"theme:{th['id']}", t(th["name_key"])))
        items.append(("pictures", t("bg.loc_pictures")))
        items.append(("solid", t("bg.loc_solid")))
        for cf in state["custom_folders"]:
            items.append((f"folder:{cf}", Path(cf).name or cf))
        return items

    def _collect_groups_for_location(loc_id: str) -> list[tuple[str, list[Path]]]:
        groups: list[tuple[str, list[Path]]] = []
        if loc_id == "win_all":
            seen: set[str] = set()
            for th in BUILTIN_AERO_THEMES:
                wps = resolve_theme_wallpapers(th, ensure_fallback=True)
                uniq = [p for p in wps if str(p) not in seen]
                for p in uniq:
                    seen.add(str(p))
                if uniq:
                    groups.append((t(th["name_key"]), uniq))
            extra = discover_wallpapers([str(_default_backgrounds_dir())], limit=80)
            extra_uniq = [
                p
                for p in extra
                if str(p) not in seen
                and not p.name.lower().startswith("aero7-logon")
                and not (groups and p.name.lower().startswith("aero7-desktop"))
            ]
            if extra_uniq:
                groups.append((t("bg.group_other"), extra_uniq))
        elif loc_id.startswith("theme:"):
            tid = loc_id.split(":", 1)[1]
            for th in BUILTIN_AERO_THEMES:
                if th["id"] == tid:
                    wps = resolve_theme_wallpapers(th, ensure_fallback=True)
                    if wps:
                        groups.append((t(th["name_key"]), wps))
                    break
        elif loc_id == "pictures":
            wps = discover_wallpapers([pics_dir], limit=160)
            if wps:
                groups.append((t("bg.loc_pictures"), wps))
        elif loc_id.startswith("folder:"):
            fdir = loc_id.split(":", 1)[1]
            wps = discover_wallpapers([fdir], limit=160)
            if wps:
                groups.append((Path(fdir).name or fdir, wps))
        return groups

    def _render_gallery() -> None:
        state["gen"] += 1
        cur_gen = state["gen"]
        _clear_box(gal_inner)
        state["visible_paths"] = []
        state["tile_checks"] = {}
        state["tile_overlays"] = {}

        if state["loc_id"] == "solid":
            sflow = Gtk.FlowBox()
            sflow.set_selection_mode(Gtk.SelectionMode.NONE)
            sflow.set_homogeneous(True)
            sflow.set_halign(Gtk.Align.START)
            sflow.set_min_children_per_line(1)
            sflow.set_max_children_per_line(10)
            sflow.set_column_spacing(6)
            sflow.set_row_spacing(6)
            gal_inner.append(sflow)

            solid_btns: list[tuple[str, Gtk.Button]] = []

            def _pick_solid(hx: str) -> None:
                state["solid_color"] = hx.upper()
                pos_solid_hex[0] = state["solid_color"]
                pos_preview_da.queue_draw()
                set_gnome_solid_background(hx)
                for c_hx, b in solid_btns:
                    if c_hx.upper() == hx.upper():
                        b.add_css_class("selected")
                    else:
                        b.remove_css_class("selected")
                _update_controls_state()

            for hx, cname in SOLID_BG_COLORS:
                btn = Gtk.Button()
                btn.add_css_class("cp-solid-swatch-btn")
                btn.set_tooltip_text(f"{cname} ({hx})")
                btn.set_cursor_from_name("pointer")
                if hx.upper() == state["solid_color"].upper():
                    btn.add_css_class("selected")

                da = Gtk.DrawingArea()
                da.set_content_width(64)
                da.set_content_height(46)

                def _draw_solid(
                    _a: Gtk.DrawingArea,
                    cr: cairo.Context,
                    w: int,
                    h: int,
                    c_hex: str = hx,
                ) -> None:
                    r, g, b = _hex_to_rgb(c_hex)
                    cr.set_source_rgb(r, g, b)
                    cr.rectangle(1, 1, w - 2, h - 2)
                    cr.fill()
                    cr.set_source_rgba(0.15, 0.20, 0.26, 0.55)
                    cr.set_line_width(1.0)
                    cr.rectangle(0.5, 0.5, w - 1, h - 1)
                    cr.stroke()

                da.set_draw_func(_draw_solid)
                btn.set_child(da)
                btn.connect("clicked", lambda _b, c=hx: _pick_solid(c))
                sflow.append(btn)
                solid_btns.append((hx, btn))

            _update_controls_state()
            return

        # Image location: load groups asynchronously so fallback generation / scanning stays smooth
        loading_lbl = Gtk.Label(label=t("fnt.loading") if False else "...", xalign=0.0)
        loading_lbl.add_css_class("cp-page-subtitle")
        gal_inner.append(loading_lbl)
        loc_snap = state["loc_id"]

        def _worker() -> None:
            groups = _collect_groups_for_location(loc_snap)
            decoded_groups: list[tuple[str, list[tuple[Path, GdkPixbuf.Pixbuf | None]]]] = []
            for gname, paths in groups:
                items = [(p, _load_cached_thumb_pixbuf(p, 124, 76)) for p in paths]
                decoded_groups.append((gname, items))

            def _populate() -> bool:
                if state["gen"] != cur_gen or gal_inner.get_root() is None or getattr(win, "_destroyed", False):
                    return False
                _clear_box(gal_inner)
                if not decoded_groups:
                    empty = Gtk.Label(label=t("bg.empty_location"), xalign=0.0)
                    empty.add_css_class("cp-page-subtitle")
                    gal_inner.append(empty)
                    _update_controls_state()
                    return False

                sel_set = set(state["selected_paths"])
                all_visible_strs = {str(p) for _, gitems in decoded_groups for p, _ in gitems}
                if (
                    state["loc_id"] in ("win_all", "theme:windows7")
                    and not (sel_set & all_visible_strs)
                    and decoded_groups
                    and decoded_groups[0][1]
                ):
                    # Active wallpaper alias (e.g. root aero7-desktop.png vs themes/windows7/img0.jpg)
                    if any(
                        Path(ps).name.lower().startswith("aero7-desktop")
                        for ps in state["selected_paths"]
                    ) or not state["selected_paths"]:
                        first_win7_str = str(decoded_groups[0][1][0][0])
                        state["selected_paths"] = [first_win7_str]
                        sel_set = {first_win7_str}
                for gname, items in decoded_groups:
                    gpaths = [p for p, _ in items]
                    state["visible_paths"].extend(gpaths)

                    # Authentic Win7 collapsible group header: ◢/▷ + #003399 blue title + inline rule (no checkbox)
                    ghdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
                    gbtn = Gtk.Button()
                    gbtn.add_css_class("cp-b2-bg-group-btn")
                    gbtn.set_focus_on_click(False)
                    gbtn.set_cursor_from_name("pointer")
                    gbtn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
                    gbtn_row.set_valign(Gtk.Align.CENTER)
                    gtri = Gtk.Label(label="◢")
                    gtri.add_css_class("cp-b2-bg-tri")
                    gbtn_row.append(gtri)
                    glbl = Gtk.Label(label=f"{gname} ({len(gpaths)})", xalign=0.0)
                    glbl.add_css_class("cp-b2-group-title")
                    gbtn_row.append(glbl)
                    gbtn.set_child(gbtn_row)
                    ghdr.append(gbtn)

                    grule = Gtk.Box()
                    grule.add_css_class("cp-b2-group-rule")
                    grule.set_hexpand(True)
                    grule.set_valign(Gtk.Align.CENTER)
                    ghdr.append(grule)
                    gal_inner.append(ghdr)

                    gflow = Gtk.FlowBox()
                    gflow.set_selection_mode(Gtk.SelectionMode.NONE)
                    gflow.set_homogeneous(True)
                    gflow.set_halign(Gtk.Align.START)
                    gflow.set_min_children_per_line(1)
                    gflow.set_max_children_per_line(7)
                    gflow.set_column_spacing(8)
                    gflow.set_row_spacing(8)
                    gal_inner.append(gflow)

                    def _toggle_group(
                        _b: Gtk.Button,
                        flow_w: Gtk.FlowBox = gflow,
                        tri_w: Gtk.Label = gtri,
                    ) -> None:
                        now_open = not flow_w.get_visible()
                        flow_w.set_visible(now_open)
                        tri_w.set_text("◢" if now_open else "▷")

                    gbtn.connect("clicked", _toggle_group)

                    for wp, pb in items:
                        pstr = str(wp)
                        ov = Gtk.Overlay()
                        ov.add_css_class("cp-b2-bg-tile-wrap")
                        ov.set_hexpand(False)
                        if pstr in sel_set:
                            ov.add_css_class("selected")

                        tbtn = Gtk.Button()
                        tbtn.add_css_class("cp-b2-bg-tile-btn")
                        tbtn.set_tooltip_text(wp.name)
                        tbtn.set_cursor_from_name("pointer")
                        if pb is not None:
                            pic = Gtk.Picture.new_for_paintable(Gdk.Texture.new_for_pixbuf(pb))
                            pic.set_size_request(124, 76)
                            pic.set_can_shrink(True)
                            tbtn.set_child(pic)
                        else:
                            tbtn.set_child(make_color_icon("image-x-generic", 48, "cp-cat-icon"))

                        def _on_tile_single_click(_b: Gtk.Button, target_p: Path = wp) -> None:
                            ps = str(target_p)
                            state["syncing"] = True
                            try:
                                state["selected_paths"] = [ps]
                                for k_ps, cb in state["tile_checks"].items():
                                    cb.set_active(k_ps == ps)
                            finally:
                                state["syncing"] = False
                            set_gnome_wallpaper(target_p, state["picture_options"])
                            _refresh_pos_preview_image(target_p)
                            _update_controls_state()

                        tbtn.connect("clicked", _on_tile_single_click)
                        ov.set_child(tbtn)

                        tchk = Gtk.CheckButton()
                        tchk.add_css_class("cp-b2-bg-tile-check")
                        tchk.set_halign(Gtk.Align.START)
                        tchk.set_valign(Gtk.Align.START)
                        tchk.set_margin_top(2)
                        tchk.set_margin_start(2)
                        tchk.set_active(pstr in sel_set)

                        def _on_tile_check_toggled(cb: Gtk.CheckButton, target_p: Path = wp) -> None:
                            if state["syncing"]:
                                return
                            ps = str(target_p)
                            if cb.get_active():
                                if ps not in state["selected_paths"]:
                                    state["selected_paths"].append(ps)
                                set_gnome_wallpaper(target_p, state["picture_options"])
                                _refresh_pos_preview_image(target_p)
                            else:
                                if ps in state["selected_paths"]:
                                    state["selected_paths"].remove(ps)
                                if state["selected_paths"]:
                                    first_left = Path(state["selected_paths"][0])
                                    if _safe_is_file(first_left):
                                        set_gnome_wallpaper(first_left, state["picture_options"])
                                        _refresh_pos_preview_image(first_left)
                            _update_controls_state()

                        tchk.connect("toggled", _on_tile_check_toggled)
                        ov.add_overlay(tchk)

                        state["tile_checks"][pstr] = tchk
                        state["tile_overlays"][pstr] = ov
                        gflow.append(ov)

                _update_controls_state()
                return False

            GLib.idle_add(_populate)

        threading.Thread(target=_worker, daemon=True).start()

    def _rebuild_location_dropdown() -> None:
        _clear_box(loc_holder)
        items = _build_location_items()
        dd = Gtk.DropDown.new_from_strings([lbl for _, lbl in items])
        dd.add_css_class("cp-dropdown")
        dd.add_css_class("cp-b2-compact-dd")
        dd.set_hexpand(True)
        cur_idx = 0
        for idx, (lid, _) in enumerate(items):
            if lid == state["loc_id"]:
                cur_idx = idx
                break
        dd.set_selected(cur_idx)

        def _on_loc_sel(dropdown: Gtk.DropDown, _pspec: Any, loc_list: list[tuple[str, str]] = items) -> None:
            idx = dropdown.get_selected()
            if 0 <= idx < len(loc_list):
                new_id = loc_list[idx][0]
                if new_id != state["loc_id"]:
                    state["loc_id"] = new_id
                    if new_id == "solid":
                        set_gnome_solid_background(state["solid_color"])
                    _render_gallery()

        dd.connect("notify::selected", _on_loc_sel)
        loc_holder.append(dd)

    def _on_browse_folder(_btn: Gtk.Button) -> None:
        init_dir = pics_dir if (pics_dir and _safe_is_dir(Path(pics_dir))) else str(Path.home())

        def _done(chosen_path: str | None) -> None:
            if not chosen_path:
                return
            chosen_dir = str(Path(chosen_path))
            if chosen_dir not in state["custom_folders"]:
                state["custom_folders"].append(chosen_dir)
            state["loc_id"] = f"folder:{chosen_dir}"
            _rebuild_location_dropdown()
            _render_gallery()

        select_folder_dialog(
            win,
            title=t("pers.slide_folder_dlg"),
            initial_dir=init_dir,
            callback=_done,
            i18n=win.i18n,
        )

    def _on_select_all(_btn: Gtk.Button) -> None:
        if state["loc_id"] == "solid" or not state["visible_paths"]:
            return
        state["syncing"] = True
        try:
            state["selected_paths"] = list(dict.fromkeys(str(p) for p in state["visible_paths"]))
            for cb in state["tile_checks"].values():
                cb.set_active(True)
        finally:
            state["syncing"] = False
        set_gnome_wallpaper(state["visible_paths"][0], state["picture_options"])
        _refresh_pos_preview_image(state["visible_paths"][0])
        _update_controls_state()

    def _on_clear_all(_btn: Gtk.Button) -> None:
        if state["loc_id"] == "solid":
            return
        state["syncing"] = True
        try:
            state["selected_paths"] = []
            for cb in state["tile_checks"].values():
                cb.set_active(False)
        finally:
            state["syncing"] = False
        _update_controls_state()

    def _on_int_changed(dd: Gtk.DropDown, _pspec: Any) -> None:
        idx = dd.get_selected()
        if 0 <= idx < len(SLIDESHOW_INTERVALS_SEC):
            state["interval_seconds"] = SLIDESHOW_INTERVALS_SEC[idx][0]

    def _on_shuf_toggled(cb: Gtk.CheckButton) -> None:
        state["shuffle"] = bool(cb.get_active())

    def _on_save_clicked(_btn: Gtk.Button) -> None:
        new_cfg = load_slideshow_config()
        if state["loc_id"] == "solid":
            set_gnome_solid_background(state["solid_color"])
            new_cfg["enabled"] = False
            new_cfg["selected_wallpapers"] = []
            new_cfg["theme_id"] = ""
        else:
            sel = [p for p in state["selected_paths"] if _safe_is_file(Path(p))]
            is_slide = len(sel) >= 2
            if sel:
                set_gnome_wallpaper(Path(sel[0]), state["picture_options"])
                new_cfg["last_wallpaper"] = sel[0]
                folders = list(dict.fromkeys(str(Path(p).parent) for p in sel))
                new_cfg["folders"] = folders
            new_cfg["enabled"] = is_slide
            new_cfg["selected_wallpapers"] = sel if is_slide else []
            new_cfg["picture_options"] = state["picture_options"]
            new_cfg["interval_seconds"] = int(state["interval_seconds"])
            new_cfg["interval_minutes"] = max(1, (int(state["interval_seconds"]) + 59) // 60)
            new_cfg["shuffle"] = bool(state["shuffle"])
            new_cfg["current_index"] = 0
            # Keep theme_id only if exact theme selection matches
            matched_tid = ""
            if state["loc_id"].startswith("theme:"):
                matched_tid = state["loc_id"].split(":", 1)[1]
            new_cfg["theme_id"] = matched_tid

        save_slideshow_config(new_cfg)
        sync_slideshow_systemd_async(new_cfg)
        win._show_notice(t("bg.saved_notice"))
        win.navigate("personalization", record_history=True)

    def _on_cancel_clicked(_btn: Gtk.Button) -> None:
        restore_gnome_background(bg_snapshot)
        save_slideshow_config(slide_snapshot)
        sync_slideshow_systemd_async(slide_snapshot)
        if active_theme_snapshot:
            save_active_theme_state(active_theme_snapshot)
        win._show_notice(t("bg.reverted_notice"))
        win.navigate("personalization", record_history=True)

    btn_browse.connect("clicked", _on_browse_folder)
    btn_select_all.connect("clicked", _on_select_all)
    btn_clear_all.connect("clicked", _on_clear_all)
    pos_btn.connect("clicked", _on_pos_combo_clicked)
    dd_interval.connect("notify::selected", _on_int_changed)
    chk_shuffle.connect("toggled", _on_shuf_toggled)
    btn_save.connect("clicked", _on_save_clicked)
    btn_cancel.connect("clicked", _on_cancel_clicked)

    _rebuild_location_dropdown()
    _refresh_pos_preview_image()
    _render_gallery()


def rebuild_window_color_page(win: Any) -> None:
    """
    Build the 1:1 Windows 7 Window Color and Appearance sub-page:
      - Breadcrumb: Control Panel > Appearance and Personalization > Personalization > Window Color and Appearance
      - 16 Standard Win7 Aero Glass Color Swatches (8 x 2 matrix with glass sheen + blue selection box)
      - Enable transparency checkbox (enable-glass-transparency with graceful opacity fallback)
      - Color intensity slider (live shell & window glass opacity)
      - Collapsible Show/Hide color mixer (Hue / Saturation / Brightness real-time sliders synced bidirectionally)
      - Save changes / Cancel (lossless rollback to full pre-entry GSettings snapshot)
    """
    ensure_controlpanel_css()
    container = win._page_containers["window_color"]
    _clear_box(container)
    t = win.i18n.t
    gs = win.gsettings
    has_gs = gs is not None

    # Capture complete pre-entry GSettings snapshot for lossless Cancel rollback
    gs_snapshot: dict[str, Any] = {}
    if gs is not None:
        for key, kind in (
            ("glass-tint-color", "s"),
            ("glass-opacity", "d"),
            ("window-glass-opacity", "d"),
            ("blur-radius", "i"),
            ("window-blur-radius", "i"),
            ("streak-intensity", "d"),
            ("enable-glass-transparency", "b"),
        ):
            if _schema_has_key(gs, key):
                try:
                    if kind == "s":
                        gs_snapshot[key] = ("s", gs.get_string(key))
                    elif kind == "d":
                        gs_snapshot[key] = ("d", gs.get_double(key))
                    elif kind == "i":
                        gs_snapshot[key] = ("i", gs.get_int(key))
                    elif kind == "b":
                        gs_snapshot[key] = ("b", gs.get_boolean(key))
                except Exception:
                    pass

    sw = Gtk.ScrolledWindow()
    sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    sw.set_hexpand(True)
    sw.set_vexpand(True)
    container.append(sw)

    pane = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
    pane.add_css_class("cp-b2-wc-pane")
    pane.set_hexpand(True)
    pane.set_vexpand(True)
    sw.set_child(pane)

    col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    col.add_css_class("cp-b2-wc-column")
    col.set_halign(Gtk.Align.START)
    col.set_margin_start(14)
    pane.append(col)

    title = Gtk.Label(label=t("wc.title"), xalign=0.0)
    title.add_css_class("cp-page-title")
    col.append(title)

    if not has_gs:
        warn = Gtk.Label(label=t("notice.gsettings_missing"), xalign=0.0)
        warn.add_css_class("cp-notice-bar")
        warn.set_wrap(True)
        col.append(warn)

    # Read initial values (crisp Win7 frosted defaults: blur=10, window_blur=6)
    init_hex = "#74B8FC"
    init_gop = 0.34
    init_blur = (10, 6)
    if gs is not None:
        try:
            if _schema_has_key(gs, "glass-tint-color"):
                init_hex = (gs.get_string("glass-tint-color") or init_hex).strip().upper()
            if _schema_has_key(gs, "glass-opacity"):
                init_gop = float(gs.get_double("glass-opacity"))
            init_blur = (
                int(gs.get_int("blur-radius")) if _schema_has_key(gs, "blur-radius") else 10,
                int(gs.get_int("window-blur-radius")) if _schema_has_key(gs, "window-blur-radius") else 6,
            )
        except Exception:
            pass
    init_trans = _read_transparency_enabled(gs)
    init_intensity = _clamp_float((init_gop - 0.12) / (0.85 - 0.12), 0.0, 1.0, 0.30)
    ih, isat, ilum = _hex_to_hsl(init_hex)

    wc_state: dict[str, Any] = {
        "hex": init_hex,
        "h": ih,
        "s": isat,
        "l": ilum,
        "v": ilum,
        "transparency": init_trans,
        "intensity": init_intensity,
        "saved_blur": (max(6, init_blur[0]), max(4, init_blur[1])),
        "syncing": False,
    }

    def _format_current_color_label(hex_val: str) -> str:
        norm = (hex_val or "#74B8FC").strip().upper()
        for sw_key, sw_hex in WIN7_GLASS_SWATCHES:
            if sw_hex.upper() == norm:
                return t("wc.current_fmt", name=t(f"wswatch.{sw_key}"), hex=norm)
        custom_str = t("pers.bottom.color_custom", hex=norm)
        clean_custom = custom_str.replace(f" ({norm})", "").replace(f"({norm})", "").strip()
        return t("wc.current_fmt", name=clean_custom, hex=norm)

    # 1. 16 Standard Win7 Aero Glass Color Swatches (8 x 2 Grid directly under title, 1:1 Win7)
    swatch_grid = Gtk.Grid()
    swatch_grid.add_css_class("cp-wc-swatch-grid")
    swatch_grid.set_row_spacing(6)
    swatch_grid.set_column_spacing(6)
    swatch_grid.set_halign(Gtk.Align.START)
    swatch_grid.set_margin_top(2)
    col.append(swatch_grid)

    swatch_btns: list[tuple[str, Gtk.Button]] = []

    # 2. Clean Current Color Readout directly below the 16 swatches (1:1 Win7)
    cur_lbl = Gtk.Label(
        label=_format_current_color_label(init_hex),
        xalign=0.0,
    )
    cur_lbl.add_css_class("cp-b2-wc-label")
    cur_lbl.set_margin_top(2)
    col.append(cur_lbl)

    def _update_ui_for_color(hex_val: str, update_sliders: bool) -> None:
        norm = hex_val.strip().upper()
        wc_state["hex"] = norm
        cur_lbl.set_text(_format_current_color_label(norm))
        matched_hex = _find_matching_win7_swatch_hex(norm)
        for sw_hex, btn in swatch_btns:
            if sw_hex.upper() == matched_hex:
                btn.add_css_class("selected")
            else:
                btn.remove_css_class("selected")
        if update_sliders:
            nh, ns, nl = _hex_to_hsl(norm)
            if ns < 0.5:
                nh = wc_state["h"]
            wc_state["h"], wc_state["s"], wc_state["l"], wc_state["v"] = nh, ns, nl, nl
            prev = wc_state["syncing"]
            wc_state["syncing"] = True
            try:
                sc_h.set_value(nh)
                sc_s.set_value(ns)
                sc_v.set_value(nl)
                lbl_h.set_text(f"{int(round(nh))}°")
                lbl_s.set_text(f"{int(round(ns))}%")
                lbl_v.set_text(f"{int(round(nl))}%")
            finally:
                wc_state["syncing"] = prev
        bar_s.queue_draw()
        bar_v.queue_draw()

    def _broadcast_colorization_live() -> None:
        params = mirror_colorization_to_dwm_config_toml(
            wc_state["hex"],
            wc_state["intensity"] * 100.0,
            wc_state["transparency"],
        )
        if gs is None:
            return
        prev = win._syncing
        win._syncing = True
        try:
            if _schema_has_key(gs, "glass-tint-color"):
                gs.set_string("glass-tint-color", params["hex"])
            if _schema_has_key(gs, "enable-glass-transparency"):
                gs.set_boolean("enable-glass-transparency", bool(params["transparent"]))
            if _schema_has_key(gs, "glass-opacity"):
                gs.set_double("glass-opacity", _clamp_float(params["glass_opacity"], 0.12, 0.85, 0.34))
            if _schema_has_key(gs, "window-glass-opacity"):
                gs.set_double("window-glass-opacity", _clamp_float(params["window_glass_opacity"], 0.10, 0.75, 0.26))
            if _schema_has_key(gs, "streak-intensity"):
                gs.set_double("streak-intensity", _clamp_float(params["streak_intensity"], 0.0, 1.0, 0.28))
        except Exception:
            pass
        finally:
            win._syncing = prev

    def _write_tint_live(hex_val: str) -> None:
        wc_state["hex"] = hex_val.strip().upper()
        _broadcast_colorization_live()

    def _on_swatch_clicked(_btn: Gtk.Button, sw_hex: str) -> None:
        _update_ui_for_color(sw_hex, update_sliders=True)
        _write_tint_live(sw_hex)

    init_matched_hex = _find_matching_win7_swatch_hex(init_hex)
    for idx, (sw_key, sw_hex) in enumerate(WIN7_GLASS_SWATCHES):
        btn = Gtk.Button()
        btn.add_css_class("cp-b2-swatch-btn")
        btn.set_tooltip_text(f"{t(f'wswatch.{sw_key}')} ({sw_hex})")
        btn.set_cursor_from_name("pointer")
        btn.set_sensitive(has_gs)
        if sw_hex.upper() == init_matched_hex:
            btn.add_css_class("selected")
        btn.set_child(_make_win7_swatch_gem(sw_hex, width=52, height=52))
        btn.connect("clicked", _on_swatch_clicked, sw_hex)
        swatch_grid.attach(btn, idx % 8, idx // 8, 1, 1)
        swatch_btns.append((sw_hex, btn))

    # 3. Enable Transparency checkbox + Win7 performance info tip row
    chk_trans = Gtk.CheckButton(label=t("wc.enable_transparency"))
    chk_trans.set_active(init_trans)
    chk_trans.set_sensitive(has_gs)
    chk_trans.set_margin_top(2)
    col.append(chk_trans)

    tip_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    tip_row.set_margin_top(0)
    tip_row.set_margin_bottom(2)
    tip_row.append(_make_win7_info_badge(16))
    tip_lbl = Gtk.Label(label=t("wc.transparency_tip"), xalign=0.0)
    tip_lbl.add_css_class("cp-b2-wc-tip")
    tip_lbl.set_wrap(True)
    tip_lbl.set_valign(Gtk.Align.CENTER)
    tip_row.append(tip_lbl)
    col.append(tip_row)

    # 4. Color Intensity Slider (Win7 thin grey recessed trough, ZERO blue fill, shield thumb)
    int_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
    int_row.set_margin_top(4)
    int_lbl = Gtk.Label(label=t("wc.intensity"), xalign=0.0)
    int_lbl.add_css_class("cp-b2-wc-label")
    int_lbl.set_size_request(96, -1)
    int_lbl.set_valign(Gtk.Align.CENTER)
    int_row.append(int_lbl)

    sc_intensity = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0.0, 1.0, 0.01)
    sc_intensity.add_css_class("aero7-win7-scale")
    sc_intensity.add_css_class("cp-b2-win7-scale")
    sc_intensity.set_draw_value(False)
    sc_intensity.set_hexpand(False)
    sc_intensity.set_size_request(248, -1)
    sc_intensity.set_sensitive(has_gs)
    sc_intensity.set_value(init_intensity)
    int_row.append(sc_intensity)

    lbl_intensity = Gtk.Label(label=f"{int(round(init_intensity * 100))}%", xalign=1.0)
    lbl_intensity.add_css_class("cp-b2-wc-val")
    lbl_intensity.set_valign(Gtk.Align.CENTER)
    int_row.append(lbl_intensity)
    col.append(int_row)

    # 5. Collapsible Win7 Color Mixer (18px 3D Circular ⌄/⌃ Disclosure Orb + 3 HSV Spectrum Bars)
    mixer_expanded: list[bool] = [False]
    mixer_hovered: list[bool] = [False]
    mixer_btn = Gtk.Button()
    mixer_btn.add_css_class("cp-b2-mixer-toggle")
    mixer_btn.set_halign(Gtk.Align.START)
    mixer_btn.set_margin_top(4)
    mixer_btn.set_cursor_from_name("pointer")
    mixer_btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=7)
    mixer_orb = _make_win7_disclosure_orb(mixer_expanded, mixer_hovered)
    mixer_text_lbl = Gtk.Label(label=t("wc.show_mixer"), xalign=0.0)
    mixer_text_lbl.set_valign(Gtk.Align.CENTER)
    mixer_btn_row.append(mixer_orb)
    mixer_btn_row.append(mixer_text_lbl)
    mixer_btn.set_child(mixer_btn_row)

    mixer_mot = Gtk.EventControllerMotion()

    def _on_mixer_enter(*_args: Any) -> None:
        mixer_hovered[0] = True
        mixer_orb.queue_draw()

    def _on_mixer_leave(*_args: Any) -> None:
        mixer_hovered[0] = False
        mixer_orb.queue_draw()

    mixer_mot.connect("enter", _on_mixer_enter)
    mixer_mot.connect("leave", _on_mixer_leave)
    mixer_btn.add_controller(mixer_mot)
    col.append(mixer_btn)

    mixer_rev = Gtk.Revealer()
    mixer_rev.set_transition_type(Gtk.RevealerTransitionType.SLIDE_DOWN)
    mixer_rev.set_transition_duration(130)
    mixer_rev.set_reveal_child(False)
    col.append(mixer_rev)

    mixer_pane = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    mixer_pane.add_css_class("cp-b2-mixer-pane")
    mixer_rev.set_child(mixer_pane)

    def _make_hsv_row(
        label_text: str,
        mode: str,
        lo: float,
        hi: float,
        init_val: float,
        suffix: str,
    ) -> tuple[Gtk.Scale, Gtk.Label, Gtk.DrawingArea]:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        kl = Gtk.Label(label=label_text, xalign=0.0)
        kl.add_css_class("cp-b2-wc-label")
        kl.set_size_request(96, -1)
        kl.set_valign(Gtk.Align.CENTER)
        row.append(kl)

        track_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        track_col.set_hexpand(False)
        track_col.set_size_request(248, -1)
        bar = _make_hsv_gradient_bar(mode, wc_state)
        bar.set_content_height(10)
        track_col.append(bar)
        sc = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, lo, hi, 1.0)
        sc.add_css_class("aero7-win7-scale")
        sc.add_css_class("cp-b2-win7-scale")
        sc.set_draw_value(False)
        sc.set_digits(0)
        sc.set_hexpand(True)
        sc.set_sensitive(has_gs)
        sc.set_value(init_val)
        track_col.append(sc)
        row.append(track_col)

        vl = Gtk.Label(label=f"{int(round(init_val))}{suffix}", xalign=1.0)
        vl.add_css_class("cp-b2-wc-val")
        vl.set_valign(Gtk.Align.CENTER)
        row.append(vl)
        mixer_pane.append(row)
        return sc, vl, bar

    sc_h, lbl_h, bar_h = _make_hsv_row(t("wc.hue"), "h", 0.0, 360.0, ih, "°")
    sc_s, lbl_s, bar_s = _make_hsv_row(t("wc.saturation"), "s", 0.0, 100.0, isat, "%")
    sc_v, lbl_v, bar_v = _make_hsv_row(t("wc.brightness"), "l", 0.0, 100.0, ilum, "%")
    _ = bar_h

    def _on_toggle_mixer(_btn: Gtk.Button) -> None:
        shown = not mixer_rev.get_reveal_child()
        mixer_expanded[0] = shown
        mixer_rev.set_reveal_child(shown)
        mixer_orb.queue_draw()
        mixer_text_lbl.set_text(t("wc.hide_mixer") if shown else t("wc.show_mixer"))

    mixer_btn.connect("clicked", _on_toggle_mixer)

    def _on_hsv_changed(_sc: Gtk.Scale) -> None:
        if wc_state["syncing"]:
            return
        nh = sc_h.get_value()
        ns = sc_s.get_value()
        nl = sc_v.get_value()
        wc_state["h"], wc_state["s"], wc_state["l"], wc_state["v"] = nh, ns, nl, nl
        lbl_h.set_text(f"{int(round(nh))}°")
        lbl_s.set_text(f"{int(round(ns))}%")
        lbl_v.set_text(f"{int(round(nl))}%")
        new_hex = _hsl_to_hex(nh, ns, nl)
        _update_ui_for_color(new_hex, update_sliders=False)
        _write_tint_live(new_hex)

    sc_h.connect("value-changed", _on_hsv_changed)
    sc_s.connect("value-changed", _on_hsv_changed)
    sc_v.connect("value-changed", _on_hsv_changed)

    def _on_transparency_toggled(cb: Gtk.CheckButton) -> None:
        if wc_state["syncing"]:
            return
        enabled = bool(cb.get_active())
        wc_state["transparency"] = enabled
        if gs is not None:
            prev = win._syncing
            win._syncing = True
            try:
                _write_transparency_enabled(
                    gs,
                    enabled,
                    fallback_intensity=wc_state["intensity"],
                    fallback_blur=wc_state["saved_blur"],
                )
            finally:
                win._syncing = prev
        _broadcast_colorization_live()

    def _on_intensity_changed(sc: Gtk.Scale) -> None:
        val = _clamp_float(sc.get_value(), 0.0, 1.0, 0.30)
        lbl_intensity.set_text(f"{int(round(val * 100))}%")
        if wc_state["syncing"]:
            return
        wc_state["intensity"] = val
        # On legacy schema without enable-glass-transparency, keep opaque mode undisturbed until re-enabled
        if gs is not None and not wc_state["transparency"] and not _schema_has_key(gs, "enable-glass-transparency"):
            return
        _broadcast_colorization_live()

    chk_trans.connect("toggled", _on_transparency_toggled)
    sc_intensity.connect("value-changed", _on_intensity_changed)

    def _sync_from_external_gs() -> None:
        if gs is None or wc_state["syncing"]:
            return
        wc_state["syncing"] = True
        try:
            cur_hex = (
                gs.get_string("glass-tint-color") if _schema_has_key(gs, "glass-tint-color") else "#74B8FC"
            ) or "#74B8FC"
            cur_gop = gs.get_double("glass-opacity") if _schema_has_key(gs, "glass-opacity") else 0.34
            cur_tr = _read_transparency_enabled(gs)
            cur_int = _clamp_float((cur_gop - 0.12) / (0.85 - 0.12), 0.0, 1.0, 0.30)
            wc_state["transparency"] = cur_tr
            wc_state["intensity"] = cur_int
            chk_trans.set_active(cur_tr)
            sc_intensity.set_value(cur_int)
            lbl_intensity.set_text(f"{int(round(cur_int * 100))}%")
            _update_ui_for_color(cur_hex, update_sliders=True)
        except Exception:
            pass
        finally:
            wc_state["syncing"] = False

    win._wc_sync_fn = _sync_from_external_gs

    # Bottom Edge-to-Edge Win7 #F0F0F0 Action Strip (Save changes / Cancel)
    act_footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    act_footer.add_css_class("cp-b2-action-footer")
    act_spacer = Gtk.Box()
    act_spacer.set_hexpand(True)
    act_footer.append(act_spacer)

    def _on_save_wc(_btn: Gtk.Button) -> None:
        _broadcast_colorization_live()
        win._wc_sync_fn = None
        win._show_notice(t("wc.saved_notice"))
        win.navigate("personalization", record_history=True)

    def _on_cancel_wc(_btn: Gtk.Button) -> None:
        win._wc_sync_fn = None
        if gs is not None and gs_snapshot:
            prev = win._syncing
            win._syncing = True
            try:
                for k, (kind, val) in gs_snapshot.items():
                    if not _schema_has_key(gs, k):
                        continue
                    try:
                        if kind == "s":
                            gs.set_string(k, str(val))
                        elif kind == "d":
                            gs.set_double(k, float(val))
                        elif kind == "i":
                            gs.set_int(k, int(val))
                        elif kind == "b":
                            gs.set_boolean(k, bool(val))
                    except Exception:
                        pass
            finally:
                win._syncing = prev
        mirror_colorization_to_dwm_config_toml(init_hex, init_intensity * 100.0, init_trans)
        win._show_notice(t("wc.reverted_notice"))
        win.navigate("personalization", record_history=True)

    btn_save = Gtk.Button(label=t("wc.btn_save"))
    btn_save.add_css_class("aero7-win7-btn")
    btn_save.add_css_class("primary")
    btn_save.add_css_class("cp-b2-compact-btn")
    btn_save.connect("clicked", _on_save_wc)
    act_footer.append(btn_save)

    btn_cancel = Gtk.Button(label=t("wc.btn_cancel"))
    btn_cancel.add_css_class("aero7-win7-btn")
    btn_cancel.add_css_class("cp-b2-compact-btn")
    btn_cancel.connect("clicked", _on_cancel_wc)
    act_footer.append(btn_cancel)
    container.append(act_footer)

rebuild_personalize_page = rebuild_personalization_page
rebuild_wallpaper_page = rebuild_desktop_background_page
