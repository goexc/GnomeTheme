#!/usr/bin/env python3
"""
Aero7 Control Panel - Classic 4-Tab Sound Properties Modal Property Sheet (`mmsys.cpl`).
"""

from __future__ import annotations

import copy
import threading
from pathlib import Path
from typing import Any, Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gio", "2.0")
gi.require_version("Pango", "1.0")

from gi.repository import Gdk, Gio, GLib, Gtk, Pango  # noqa: E402

from common.aero7_window import (  # noqa: E402
    Aero7DialogWindow,
    Aero7PropertySheetDialog,
    make_color_icon,
    show_aero7_confirm_dialog,
    show_aero7_info_dialog,
    show_aero7_prompt_dialog,
)
from .. import ensure_controlpanel_css  # noqa: E402
from ..backend.hardware_backend import (  # noqa: E402
    NO_SOUNDS_SCHEME_ID,
    SOUND_COMM_ACTIONS,
    SOUND_EVENTS,
    SOUND_EXTS,
    _SOUND_PROPS_TAB_INDEX,
    _apply_audio_mute,
    _apply_audio_volume,
    _apply_default_audio_device,
    _clear_box,
    _list_scheme_sound_files,
    _load_sound_schemes_store,
    _make_default_check_badge,
    _make_play_triangle_icon,
    _make_sound_comm_icon,
    _make_sound_level_meter_widget,
    _make_sound_tree_glyph,
    _make_win7_hw_cairo_icon,
    _read_live_sound_state,
    _resolve_dialog_translator,
    _resolve_draft_event_sound,
    _save_sound_schemes_store,
    _split_audio_device_display,
    apply_sound_scheme,
    delete_custom_sound_scheme,
    discover_sound_schemes,
    play_sound_event_async,
    save_custom_sound_scheme,
    set_sound_communications_action,
    set_sound_event_override,
    set_startup_sound_enabled,
)


class Aero7SoundPropertiesDialog(Aero7PropertySheetDialog):
    """
    1:1 Windows 7 Ultimate Classic "Sound" (mmsys.cpl) 4-Tab Property Sheet Dialog (M13):
      - Inherits shared M12 Aero7PropertySheetDialog (418x472px, single Close button, #F0F0F0 sheet,
        4 white-surface tabs, dirty-state OK / Cancel / Apply(A) with lossless Cancel discard)
      Tab 0: Playback       (3D sunken device list, 32px full-color icon + green checkmark badge, level meter)
      Tab 1: Recording      (symmetric microphone/input device list + Set Default/Properties)
      Tab 2: Sounds         (Sound Scheme(H) + Save As(V)... + Delete(D) inline, Program Events(E) tree,
                             Play Windows Startup sound(P), bottom Sounds(S) + green-triangle Test(T) + Browse(B)...)
      Tab 3: Communications (classic 4 radio options persisted to ~/.config/aero7-glass/sound-prefs.json)
    """

    def __init__(
        self,
        parent_win: Any,
        initial_tab: str | int = "sounds",
        on_applied: Callable[[], None] | None = None,
    ) -> None:
        ensure_controlpanel_css()
        self._parent_win = parent_win
        self._on_applied_cb = on_applied
        self._t = _resolve_dialog_translator(parent_win)
        parent_i18n = getattr(parent_win, "i18n", None) if parent_win is not None else None
        self._lang: str | None = getattr(parent_i18n, "lang", None)
        t = self._t

        icon_name = "audio-x-generic"
        try:
            display = Gdk.Display.get_default()
            if display is not None:
                it = Gtk.IconTheme.get_for_display(display)
                if it.has_icon("aero7-cp-sound"):
                    icon_name = "aero7-cp-sound"
        except Exception:
            pass

        super().__init__(
            parent_win if isinstance(parent_win, Gtk.Window) else None,
            title=t("snd.dlg.title"),
            icon_name=icon_name,
            width=418,
            height=472,
            modal=True,
            resizable=False,
            white_client=False,
            close_on_escape=True,
            show_close_button=True,
            ok_label=t("mouse.dlg.ok"),
            cancel_label=t("mouse.dlg.cancel"),
            apply_label=t("mouse.dlg.apply"),
            show_apply=True,
        )
        self.add_css_class("aero7-sound-props-dialog")

        self._syncing = False
        self._tree_expanded = True

        live = _read_live_sound_state(lang=self._lang)
        self._schemes: list[dict[str, Any]] = live.pop("schemes_catalog")
        self._applied: dict[str, Any] = copy.deepcopy(live)
        self._draft: dict[str, Any] = copy.deepcopy(live)

        # Device tab UI refs
        self._sel_dev_id: dict[bool, str] = {
            False: self._pick_initial_dev_id(False),
            True: self._pick_initial_dev_id(True),
        }
        self._dev_widgets: dict[bool, dict[str, dict[str, Any]]] = {False: {}, True: {}}
        self._dev_buttons: dict[bool, dict[str, Gtk.Button | None]] = {False: {}, True: {}}

        # Sounds tab UI refs
        self._selected_event_id: str = SOUND_EVENTS[0][0]
        self._scheme_dd: Gtk.DropDown | None = None
        self._btn_del_scheme: Gtk.Button | None = None
        self._tree_root_da: Gtk.DrawingArea | None = None
        self._event_tree_rows: dict[str, tuple[Gtk.ListBoxRow, Gtk.DrawingArea]] = {}
        self._sound_file_dd: Gtk.DropDown | None = None
        self._sound_file_choices: list[tuple[str, Path | None]] = []
        self._btn_test_sound: Gtk.Button | None = None

        # Bind shared Aero7PropertySheetDialog notebook & footer buttons
        self._notebook = self.notebook
        self._btn_apply = self.btn_apply
        for btn in (self.btn_ok, self.btn_cancel, self.btn_apply):
            btn.add_css_class("sp-btn")

        self.add_tab(t("snd.dlg.tab_playback"), self._build_devices_tab(is_input=False))
        self.add_tab(t("snd.dlg.tab_recording"), self._build_devices_tab(is_input=True))
        self.add_tab(t("snd.dlg.tab_sounds"), self._build_sounds_tab())
        self.add_tab(t("snd.dlg.tab_communications"), self._build_communications_tab())

        self.select_tab(initial_tab)
        self.connect("destroy", self._on_dialog_destroy)

    def _pick_initial_dev_id(self, is_input: bool) -> str:
        devs = self._draft["sources" if is_input else "sinks"]
        for d in devs:
            if d.get("default"):
                return str(d["id"])
        return str(devs[0]["id"]) if devs else ""

    def select_tab(self, tab_key: str | int) -> None:
        raw = (str(tab_key) if tab_key is not None else "sounds").strip().lower()
        if raw in ("0", "1", "2", "3"):
            idx = int(raw)
        else:
            idx = _SOUND_PROPS_TAB_INDEX.get(raw, 2)
        self.notebook.set_current_page(idx)

    def set_on_applied(self, cb: Callable[[], None] | None) -> None:
        if cb is not None:
            self._on_applied_cb = cb

    def _mark_dirty(self) -> None:
        if self._syncing:
            return
        self.set_dirty(True)

    # ------------------------------------------------------------------
    # Tabs 0 & 1: Playback (播放) & Recording (录制)
    # ------------------------------------------------------------------

    def _find_draft_dev(self, is_input: bool, dev_id: str) -> dict[str, Any] | None:
        devs = self._draft["sources" if is_input else "sinks"]
        for d in devs:
            if str(d["id"]) == str(dev_id):
                return d
        return None

    def _refresh_device_tab_ui(self, is_input: bool) -> None:
        t = self._t
        devs = self._draft["sources" if is_input else "sinks"]
        wmap = self._dev_widgets[is_input]
        sel_id = self._sel_dev_id[is_input]
        sel_dev = self._find_draft_dev(is_input, sel_id)

        for d in devs:
            did = str(d["id"])
            entry = wmap.get(did)
            if not entry:
                continue
            status_txt = t("snd.dlg.dev_default") if d.get("default") else t("snd.dlg.dev_ready")
            if d.get("muted"):
                status_txt = f"{status_txt} {t('snd.dlg.dev_muted_tag')}"
            entry["status_lbl"].set_text(status_txt)
            entry["badge_da"].queue_draw()
            entry["meter_da"].queue_draw()

        btns = self._dev_buttons[is_input]
        has_sel = sel_dev is not None and bool(self._draft.get("available"))
        b_cfg = btns.get("configure")
        if b_cfg is not None:
            b_cfg.set_sensitive(has_sel)
        b_def = btns.get("set_default")
        if b_def is not None:
            b_def.set_sensitive(has_sel and not bool(sel_dev and sel_dev.get("default")))
        b_prop = btns.get("properties")
        if b_prop is not None:
            b_prop.set_sensitive(has_sel)

    def _open_device_properties_dialog(self, is_input: bool, dev_id: str) -> None:
        dev = self._find_draft_dev(is_input, dev_id)
        if dev is None:
            return
        t = self._t
        friendly, hw_sub, icon_nm = _split_audio_device_display(
            dev["name"], is_input, self._draft.get("backend", ""), t
        )

        sub_dlg = Aero7DialogWindow(
            self,
            title=t("snd.dlg.dev_props_title", name=friendly),
            icon_name=icon_nm,
            width=408,
            height=336,
            modal=True,
            resizable=False,
            white_client=False,
            close_on_escape=True,
            show_close_button=True,
        )
        sub_dlg.add_css_class("aero7-sound-props-dialog")

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        body.set_margin_start(12)
        body.set_margin_end(12)
        body.set_margin_top(10)
        body.set_margin_bottom(8)
        body.set_vexpand(True)

        # General GroupBox
        g1_wrap = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        g1_lbl = Gtk.Label(label=t("snd.dlg.dev_props_general"), xalign=0.0)
        g1_lbl.add_css_class("cp-win7-group-title")
        g1_wrap.append(g1_lbl)
        g1 = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        g1.add_css_class("cp-win7-groupbox")
        g1.append(_make_win7_hw_cairo_icon("sound_mic" if is_input else "sound_devices", 36))
        info_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        info_col.set_hexpand(True)
        n_lbl = Gtk.Label(label=friendly, xalign=0.0)
        n_lbl.add_css_class("cp-field-val-strong")
        info_col.append(n_lbl)
        h_lbl = Gtk.Label(label=hw_sub, xalign=0.0)
        h_lbl.add_css_class("sp-dev-sub")
        h_lbl.set_wrap(True)
        info_col.append(h_lbl)
        st_str = t("snd.dlg.dev_default") if dev.get("default") else t("snd.dlg.dev_ready")
        eng_str = self._draft.get("backend") or "PipeWire"
        meta_lbl = Gtk.Label(
            label=f"{t('snd.dlg.dev_props_status')} {st_str}   •   {t('snd.dlg.dev_props_engine')} {eng_str}",
            xalign=0.0,
        )
        meta_lbl.add_css_class("hw-win7-meta-text")
        info_col.append(meta_lbl)
        g1.append(info_col)
        g1_wrap.append(g1)
        body.append(g1_wrap)

        # Levels GroupBox
        g2_wrap = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        g2_lbl = Gtk.Label(label=t("snd.dlg.dev_props_levels"), xalign=0.0)
        g2_lbl.add_css_class("cp-win7-group-title")
        g2_wrap.append(g2_lbl)
        g2 = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        g2.add_css_class("cp-win7-groupbox")

        local_vol = [max(0, min(100, int(dev.get("volume", 65))))]
        local_muted = [bool(dev.get("muted", False))]

        vol_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        vl = Gtk.Label(label=t("snd.volume_label"), xalign=0.0)
        vl.add_css_class("sp-field-lbl")
        vol_row.append(vl)

        sc = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0.0, 100.0, 1.0)
        sc.add_css_class("aero7-win7-scale")
        sc.set_draw_value(False)
        sc.set_digits(0)
        sc.set_hexpand(True)
        for mk in (0, 25, 50, 75, 100):
            sc.add_mark(float(mk), Gtk.PositionType.BOTTOM, None)
        sc.set_value(float(local_vol[0]))
        vol_row.append(sc)

        pct_lbl = Gtk.Label(label=f"{local_vol[0]}%", xalign=1.0)
        pct_lbl.set_width_chars(4)
        vol_row.append(pct_lbl)

        mute_btn = Gtk.ToggleButton()
        mute_btn.add_css_class("aero7-win7-btn")
        mute_btn.add_css_class("cp-mute-btn")
        mute_btn.set_active(local_muted[0])

        def _sync_mute_visual(is_m: bool) -> None:
            ic = (
                "microphone-sensitivity-muted-symbolic"
                if (is_input and is_m)
                else (
                    "audio-input-microphone-symbolic"
                    if is_input
                    else ("audio-volume-muted-symbolic" if is_m else "audio-volume-high-symbolic")
                )
            )
            bx = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
            bx.append(Gtk.Image.new_from_icon_name(ic))
            bx.append(Gtk.Label(label=t("snd.muted") if is_m else t("snd.unmuted")))
            mute_btn.set_child(bx)
            if is_m:
                mute_btn.add_css_class("is-muted")
            else:
                mute_btn.remove_css_class("is-muted")

        _sync_mute_visual(local_muted[0])
        vol_row.append(mute_btn)
        g2.append(vol_row)

        def _on_sc(scale: Gtk.Scale) -> None:
            v = int(round(scale.get_value()))
            local_vol[0] = v
            pct_lbl.set_text(f"{v}%")

        sc.connect("value-changed", _on_sc)

        def _on_mt(btn: Gtk.ToggleButton) -> None:
            local_muted[0] = btn.get_active()
            _sync_mute_visual(local_muted[0])

        mute_btn.connect("toggled", _on_mt)

        if not is_input:
            test_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            test_row.set_halign(Gtk.Align.END)
            t_btn = Gtk.Button(label=t("snd.dlg.dev_props_test"))
            t_btn.add_css_class("aero7-win7-btn")
            t_btn.add_css_class("sp-btn")
            t_btn.connect(
                "clicked",
                lambda _b: play_sound_event_async(
                    "Aero7-Sounds"
                    if self._draft["scheme_id"] == NO_SOUNDS_SCHEME_ID
                    else self._draft["scheme_id"],
                    "audio-volume-change",
                ),
            )
            test_row.append(t_btn)
            g2.append(test_row)

        g2_wrap.append(g2)
        body.append(g2_wrap)
        sub_dlg.client_box.append(body)

        def _commit_sub() -> None:
            if dev.get("volume") != local_vol[0] or dev.get("muted") != local_muted[0]:
                dev["volume"] = local_vol[0]
                dev["muted"] = local_muted[0]
                self._refresh_device_tab_ui(is_input)
                self._mark_dirty()
            sub_dlg.close()

        fbtns = sub_dlg.add_footer_buttons(
            [
                (t("mouse.dlg.ok"), _commit_sub, True),
                (t("mouse.dlg.cancel"), sub_dlg.close, False),
            ],
            footer_class="sp-footer",
            button_class="aero7-win7-btn",
        )
        for fb in fbtns:
            fb.add_css_class("sp-btn")
        sub_dlg.present()

    def _build_devices_tab(self, *, is_input: bool) -> Gtk.Box:
        t = self._t
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=9)
        page.add_css_class("sp-tab-body")

        desc = Gtk.Label(
            label=t("snd.dlg.recording_desc" if is_input else "snd.dlg.playback_desc"),
            xalign=0.0,
        )
        desc.add_css_class("sp-desc")
        desc.set_wrap(True)
        page.append(desc)

        scroll = Gtk.ScrolledWindow()
        scroll.add_css_class("cp-win7-sunken-list")
        scroll.add_css_class("sp-sunken-scroll")
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_vexpand(True)
        scroll.set_min_content_height(246)
        page.append(scroll)

        listbox = Gtk.ListBox()
        listbox.add_css_class("sp-device-list")
        listbox.set_selection_mode(Gtk.SelectionMode.SINGLE)
        scroll.set_child(listbox)

        devs = self._draft["sources" if is_input else "sinks"]
        backend = self._draft.get("backend", "")
        selected_row_to_focus: Gtk.ListBoxRow | None = None

        if not devs:
            empty_row = Gtk.ListBoxRow()
            empty_row.set_selectable(False)
            elbl = Gtk.Label(
                label=t("snd.no_devices") if self._draft.get("available") else t("snd.backend_unavailable"),
                xalign=0.0,
            )
            elbl.add_css_class("sp-dev-sub")
            elbl.set_wrap(True)
            elbl.set_margin_top(12)
            elbl.set_margin_bottom(12)
            elbl.set_margin_start(8)
            elbl.set_margin_end(8)
            empty_row.set_child(elbl)
            listbox.append(empty_row)
        else:
            for d in devs:
                did = str(d["id"])
                friendly, hw_sub, icon_nm = _split_audio_device_display(d["name"], is_input, backend, t)

                lrow = Gtk.ListBoxRow()
                lrow._dev_id = did  # type: ignore[attr-defined]

                hbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
                hbox.set_hexpand(True)

                # 32px full-color Win7 speaker/mic icon + bottom-right green checkmark badge overlay
                ov = Gtk.Overlay()
                ov.set_size_request(38, 38)
                ov.set_valign(Gtk.Align.CENTER)
                base_ico = _make_win7_hw_cairo_icon("sound_mic" if is_input else "sound_devices", 32)
                base_ico.set_halign(Gtk.Align.CENTER)
                base_ico.set_valign(Gtk.Align.CENTER)
                ov.set_child(base_ico)
                badge_da = _make_default_check_badge(
                    lambda dev_ref=d: bool(dev_ref.get("default", False))
                )
                ov.add_overlay(badge_da)
                hbox.append(ov)

                # 3-line classic Win7 device info block
                info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
                info.set_hexpand(True)
                info.set_valign(Gtk.Align.CENTER)

                l1 = Gtk.Label(label=friendly, xalign=0.0)
                l1.add_css_class("sp-dev-title")
                l1.set_ellipsize(Pango.EllipsizeMode.END)
                info.append(l1)

                l2 = Gtk.Label(label=hw_sub, xalign=0.0)
                l2.add_css_class("sp-dev-sub")
                l2.set_ellipsize(Pango.EllipsizeMode.END)
                info.append(l2)

                l3 = Gtk.Label(label="", xalign=0.0)
                l3.add_css_class("sp-dev-sub")
                info.append(l3)
                hbox.append(info)

                # Vertical segmented green volume level bar
                meter_da = _make_sound_level_meter_widget(
                    lambda dev_ref=d: (int(dev_ref.get("volume", 65)), bool(dev_ref.get("muted", False)))
                )
                hbox.append(meter_da)

                lrow.set_child(hbox)
                listbox.append(lrow)

                self._dev_widgets[is_input][did] = {
                    "row": lrow,
                    "status_lbl": l3,
                    "badge_da": badge_da,
                    "meter_da": meter_da,
                }
                if did == self._sel_dev_id[is_input]:
                    selected_row_to_focus = lrow

            if selected_row_to_focus is not None:
                listbox.select_row(selected_row_to_focus)

        # Bottom action buttons matching Win7 mmsys.cpl
        btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        btn_cfg: Gtk.Button | None = None
        if not is_input:
            btn_cfg = Gtk.Button(label=t("snd.dlg.btn_configure"))
            btn_cfg.add_css_class("aero7-win7-btn")
            btn_cfg.add_css_class("sp-btn")

            def _on_cfg(_b: Gtk.Button) -> None:
                sel = self._find_draft_dev(False, self._sel_dev_id[False])
                sid = (
                    "Aero7-Sounds"
                    if self._draft["scheme_id"] == NO_SOUNDS_SCHEME_ID
                    else self._draft["scheme_id"]
                )
                play_sound_event_async(sid, "audio-volume-change")
                if sel is not None and self._parent_win is not None:
                    show_notice = getattr(self._parent_win, "_show_notice", None)
                    if callable(show_notice):
                        show_notice(t("snd.dlg.notice_configure_tested", name=sel["name"]))

            btn_cfg.connect("clicked", _on_cfg)
            btn_row.append(btn_cfg)

        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        btn_row.append(spacer)

        btn_set_def = Gtk.Button(label=t("snd.dlg.btn_set_default"))
        btn_set_def.add_css_class("aero7-win7-btn")
        btn_set_def.add_css_class("sp-btn-wide")

        def _on_set_def(_b: Gtk.Button) -> None:
            sid_sel = self._sel_dev_id[is_input]
            if not sid_sel:
                return
            changed = False
            for d in self._draft["sources" if is_input else "sinks"]:
                want = str(d["id"]) == sid_sel
                if bool(d.get("default")) != want:
                    d["default"] = want
                    changed = True
            if changed:
                self._refresh_device_tab_ui(is_input)
                self._mark_dirty()

        btn_set_def.connect("clicked", _on_set_def)
        btn_row.append(btn_set_def)

        btn_props = Gtk.Button(label=t("snd.dlg.btn_properties"))
        btn_props.add_css_class("aero7-win7-btn")
        btn_props.add_css_class("sp-btn")
        btn_props.connect(
            "clicked",
            lambda _b: self._open_device_properties_dialog(is_input, self._sel_dev_id[is_input]),
        )
        btn_row.append(btn_props)
        page.append(btn_row)

        self._dev_buttons[is_input] = {
            "configure": btn_cfg,
            "set_default": btn_set_def,
            "properties": btn_props,
        }

        def _on_row_sel(_lb: Gtk.ListBox, row: Gtk.ListBoxRow | None) -> None:
            if row is not None and hasattr(row, "_dev_id"):
                self._sel_dev_id[is_input] = str(row._dev_id)
                self._refresh_device_tab_ui(is_input)

        def _on_row_act(_lb: Gtk.ListBox, row: Gtk.ListBoxRow) -> None:
            if hasattr(row, "_dev_id"):
                self._sel_dev_id[is_input] = str(row._dev_id)
                self._open_device_properties_dialog(is_input, self._sel_dev_id[is_input])

        listbox.connect("row-selected", _on_row_sel)
        listbox.connect("row-activated", _on_row_act)

        self._refresh_device_tab_ui(is_input)
        return page

    # ------------------------------------------------------------------
    # Tab 2: Sounds (声音 — Default Entry from Personalization)
    # ------------------------------------------------------------------

    def _scheme_meta_by_id(self, sid: str) -> dict[str, Any] | None:
        for sc in self._schemes:
            if sc["id"] == sid:
                return sc
        return None

    def _format_scheme_name(self, sc: dict[str, Any]) -> str:
        t = self._t
        lbl = str(sc["label"])
        ov = self._draft["overrides_by_scheme"].get(sc["id"]) or {}
        if sc["kind"] == "custom":
            return lbl
        if sc["kind"] == "builtin" and sc["id"] != NO_SOUNDS_SCHEME_ID and ov:
            return f"{lbl} ({t('snd.scheme_tag_modified')})"
        return lbl

    def _rebuild_scheme_dropdown(self) -> None:
        if self._scheme_dd is None:
            return
        prev = self._syncing
        self._syncing = True
        try:
            labels = [self._format_scheme_name(sc) for sc in self._schemes]
            self._scheme_dd.set_model(Gtk.StringList.new(labels))
            ids = [sc["id"] for sc in self._schemes]
            sid = self._draft["scheme_id"]
            self._scheme_dd.set_selected(ids.index(sid) if sid in ids else 0)
        finally:
            self._syncing = prev
        if self._btn_del_scheme is not None:
            meta = self._scheme_meta_by_id(self._draft["scheme_id"])
            self._btn_del_scheme.set_sensitive(bool(meta and not meta.get("builtin", True)))

    def _refresh_sound_file_bar(self) -> None:
        t = self._t
        if self._sound_file_dd is None:
            return
        sid = self._draft["scheme_id"]
        ev_id = self._selected_event_id
        resolved_p, _kind = _resolve_draft_event_sound(
            sid, ev_id, self._draft["overrides_by_scheme"]
        )

        # Build choices: [(None), scheme sound files..., optional custom file]
        choices: list[tuple[str, Path | None]] = [(t("snd.sound_none"), None)]
        scheme_files = _list_scheme_sound_files(sid)
        seen_paths: set[str] = set()
        for fp in scheme_files:
            key = str(fp.resolve()) if fp.exists() else str(fp)
            if key not in seen_paths:
                seen_paths.add(key)
                choices.append((fp.name, fp))

        sel_idx = 0
        if resolved_p is not None:
            r_key = str(resolved_p.resolve()) if resolved_p.exists() else str(resolved_p)
            matched = -1
            for i, (_lbl, cp) in enumerate(choices):
                if cp is not None:
                    c_key = str(cp.resolve()) if cp.exists() else str(cp)
                    if c_key == r_key or cp.name.lower() == resolved_p.name.lower():
                        matched = i
                        break
            if matched >= 0:
                sel_idx = matched
            else:
                choices.append((resolved_p.name, resolved_p))
                sel_idx = len(choices) - 1

        self._sound_file_choices = choices
        prev = self._syncing
        self._syncing = True
        try:
            self._sound_file_dd.set_model(Gtk.StringList.new([lbl for lbl, _p in choices]))
            self._sound_file_dd.set_selected(sel_idx)
        finally:
            self._syncing = prev

        if self._btn_test_sound is not None:
            self._btn_test_sound.set_sensitive(resolved_p is not None)

    def _refresh_event_tree_glyphs(self) -> None:
        for _ev_id, (_lrow, da) in self._event_tree_rows.items():
            da.queue_draw()
        self._refresh_sound_file_bar()

    def _audition_draft_event(self, ev_id: str) -> None:
        sid = self._draft["scheme_id"]
        resolved_p, _kind = _resolve_draft_event_sound(
            sid, ev_id, self._draft["overrides_by_scheme"]
        )
        if resolved_p is None:
            return
        play_sound_event_async(sid, ev_id, file_path=resolved_p)

    def _build_sounds_tab(self) -> Gtk.Box:
        t = self._t
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        page.add_css_class("sp-tab-body")

        intro = Gtk.Label(label=t("snd.dlg.sounds_intro"), xalign=0.0)
        intro.add_css_class("sp-desc")
        intro.set_wrap(True)
        page.append(intro)

        sch_lbl = Gtk.Label(label=t("snd.dlg.scheme_accel"), xalign=0.0)
        sch_lbl.add_css_class("sp-field-lbl")
        sch_lbl.set_margin_top(2)
        page.append(sch_lbl)

        # 1:1 win7_ref_b3_sound_schemes.png: Sound Scheme(H) dropdown + Save As(V)... + Delete(D) on ONE row
        sch_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        sch_dd = Gtk.DropDown.new_from_strings([self._format_scheme_name(sc) for sc in self._schemes])
        sch_dd.add_css_class("sp-dropdown")
        sch_dd.set_hexpand(True)
        self._scheme_dd = sch_dd
        sch_row.append(sch_dd)

        btn_save_as = Gtk.Button(label=t("snd.dlg.btn_save_as_accel"))
        btn_save_as.add_css_class("aero7-win7-btn")
        btn_save_as.add_css_class("sp-btn")
        sch_row.append(btn_save_as)

        btn_del = Gtk.Button(label=t("snd.dlg.btn_delete_accel"))
        btn_del.add_css_class("aero7-win7-btn")
        btn_del.add_css_class("sp-btn")
        self._btn_del_scheme = btn_del
        sch_row.append(btn_del)
        page.append(sch_row)

        # Win7 helper instruction paragraph between Scheme row and Program Events(E) tree
        hint = Gtk.Label(label=t("snd.dlg.sounds_change_hint"), xalign=0.0)
        hint.add_css_class("sp-desc")
        hint.set_wrap(True)
        hint.set_margin_top(1)
        page.append(hint)

        # Program Events(E): collapsible Windows treeview inside 3D sunken scroll box
        ev_lbl = Gtk.Label(label=t("snd.dlg.events_accel"), xalign=0.0)
        ev_lbl.add_css_class("sp-field-lbl")
        ev_lbl.set_margin_top(1)
        page.append(ev_lbl)

        tree_scroll = Gtk.ScrolledWindow()
        tree_scroll.add_css_class("cp-win7-sunken-list")
        tree_scroll.add_css_class("sp-sunken-scroll")
        tree_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        tree_scroll.set_vexpand(True)
        tree_scroll.set_min_content_height(114)
        page.append(tree_scroll)

        tree_lb = Gtk.ListBox()
        tree_lb.add_css_class("sp-tree-list")
        tree_lb.set_selection_mode(Gtk.SelectionMode.SINGLE)
        tree_scroll.set_child(tree_lb)

        # Collapsible root branch: [-] Windows
        root_row = Gtk.ListBoxRow()
        root_row._is_tree_root = True  # type: ignore[attr-defined]
        root_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        root_da = _make_sound_tree_glyph("root", get_expanded=lambda: self._tree_expanded)
        self._tree_root_da = root_da
        root_box.append(root_da)
        root_lbl = Gtk.Label(label=t("snd.dlg.tree_root_windows"), xalign=0.0)
        root_lbl.set_hexpand(True)
        root_box.append(root_lbl)
        root_row.set_child(root_box)
        tree_lb.append(root_row)

        def _toggle_tree_branch() -> None:
            self._tree_expanded = not self._tree_expanded
            if self._tree_root_da is not None:
                self._tree_root_da.queue_draw()
            for _eid, (erow, _eda) in self._event_tree_rows.items():
                erow.set_visible(self._tree_expanded)

        root_click = Gtk.GestureClick()
        root_click.connect("pressed", lambda _g, _n, _x, _y: _toggle_tree_branch())
        root_da.add_controller(root_click)

        # 19 Program Event child nodes
        total_events = len(SOUND_EVENTS)
        first_event_row: Gtk.ListBoxRow | None = None
        for idx_ev, (ev_id, ev_key) in enumerate(SOUND_EVENTS):
            lrow = Gtk.ListBoxRow()
            lrow._event_id = ev_id  # type: ignore[attr-defined]
            ebox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
            glyph = _make_sound_tree_glyph(
                "event",
                get_has_sound=lambda eid=ev_id: (
                    _resolve_draft_event_sound(
                        self._draft["scheme_id"],
                        eid,
                        self._draft["overrides_by_scheme"],
                    )[0]
                    is not None
                ),
                is_last=(idx_ev == total_events - 1),
            )
            ebox.append(glyph)
            elbl = Gtk.Label(label=t(ev_key), xalign=0.0)
            elbl.set_hexpand(True)
            elbl.set_ellipsize(Pango.EllipsizeMode.END)
            ebox.append(elbl)
            lrow.set_child(ebox)
            tree_lb.append(lrow)
            self._event_tree_rows[ev_id] = (lrow, glyph)
            if idx_ev == 0:
                first_event_row = lrow

        if first_event_row is not None:
            tree_lb.select_row(first_event_row)

        # 1:1 win7_ref_b3_sound_schemes.png: Play Windows Startup sound(P) sits BELOW the events tree
        startup_chk = Gtk.CheckButton(label=t("snd.dlg.play_startup_accel"))
        startup_chk.set_active(bool(self._draft["play_startup_sound"]))
        startup_chk.set_margin_top(2)
        page.append(startup_chk)

        def _on_startup_toggled(chk: Gtk.CheckButton) -> None:
            if self._syncing:
                return
            self._draft["play_startup_sound"] = chk.get_active()
            self._mark_dirty()

        startup_chk.connect("toggled", _on_startup_toggled)

        # Bottom Sounds(S): selector + green play-triangle Test(T) + Browse(B)...
        snd_lbl = Gtk.Label(label=t("snd.dlg.sounds_file_accel"), xalign=0.0)
        snd_lbl.add_css_class("sp-field-lbl")
        page.append(snd_lbl)

        bot_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        snd_dd = Gtk.DropDown.new_from_strings([t("snd.sound_none")])
        snd_dd.add_css_class("sp-dropdown")
        snd_dd.set_hexpand(True)
        self._sound_file_dd = snd_dd
        bot_row.append(snd_dd)

        btn_test = Gtk.Button()
        btn_test.add_css_class("aero7-win7-btn")
        btn_test.add_css_class("sp-btn")
        tbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        tbox.set_halign(Gtk.Align.CENTER)
        tbox.append(_make_play_triangle_icon())
        tbox.append(Gtk.Label(label=t("snd.dlg.btn_test_t")))
        btn_test.set_child(tbox)
        self._btn_test_sound = btn_test
        bot_row.append(btn_test)

        btn_browse = Gtk.Button(label=t("snd.dlg.btn_browse_b"))
        btn_browse.add_css_class("aero7-win7-btn")
        btn_browse.add_css_class("sp-btn")
        bot_row.append(btn_browse)
        page.append(bot_row)

        # Handlers
        def _on_scheme_dd(drop: Gtk.DropDown, _pspec: Any) -> None:
            if self._syncing:
                return
            idx = drop.get_selected()
            if 0 <= idx < len(self._schemes):
                sc = self._schemes[idx]
                self._draft["scheme_id"] = sc["id"]
                if self._btn_del_scheme is not None:
                    self._btn_del_scheme.set_sensitive(not sc.get("builtin", True))
                self._refresh_event_tree_glyphs()
                self._mark_dirty()

        sch_dd.connect("notify::selected", _on_scheme_dd)

        def _on_tree_sel(_lb: Gtk.ListBox, row: Gtk.ListBoxRow | None) -> None:
            if row is not None and hasattr(row, "_event_id"):
                self._selected_event_id = str(row._event_id)
                self._refresh_sound_file_bar()

        def _on_tree_act(_lb: Gtk.ListBox, row: Gtk.ListBoxRow) -> None:
            if getattr(row, "_is_tree_root", False):
                _toggle_tree_branch()
                return
            if hasattr(row, "_event_id"):
                self._selected_event_id = str(row._event_id)
                self._refresh_sound_file_bar()
                self._audition_draft_event(self._selected_event_id)

        tree_lb.connect("row-selected", _on_tree_sel)
        tree_lb.connect("row-activated", _on_tree_act)

        def _on_sound_file_dd(drop: Gtk.DropDown, _pspec: Any) -> None:
            if self._syncing:
                return
            idx = drop.get_selected()
            if not (0 <= idx < len(self._sound_file_choices)):
                return
            _lbl, chosen_path = self._sound_file_choices[idx]
            ev_id = self._selected_event_id
            sid = self._draft["scheme_id"]
            if chosen_path is None:
                if sid != NO_SOUNDS_SCHEME_ID:
                    self._draft["overrides_by_scheme"].setdefault(sid, {})[ev_id] = NO_SOUNDS_SCHEME_ID
            else:
                if sid == NO_SOUNDS_SCHEME_ID:
                    sid = "Aero7-Sounds"
                    self._draft["scheme_id"] = sid
                ov_dict = self._draft["overrides_by_scheme"].setdefault(sid, {})
                nat_path, _nk = _resolve_draft_event_sound(sid, ev_id, {})
                if nat_path is not None and nat_path.name.lower() == chosen_path.name.lower():
                    ov_dict.pop(ev_id, None)
                else:
                    ov_dict[ev_id] = str(chosen_path)
            self._rebuild_scheme_dropdown()
            self._refresh_event_tree_glyphs()
            self._mark_dirty()

        snd_dd.connect("notify::selected", _on_sound_file_dd)
        btn_test.connect("clicked", lambda _b: self._audition_draft_event(self._selected_event_id))

        def _on_browse(_b: Gtk.Button) -> None:
            ev_id = self._selected_event_id
            fd = Gtk.FileDialog()
            fd.set_title(t("snd.browse_dlg_title"))
            fd.set_modal(True)
            try:
                filters = Gio.ListStore.new(Gtk.FileFilter)
                f_aud = Gtk.FileFilter()
                f_aud.set_name(t("snd.browse_filter_audio"))
                for pat in ("*.wav", "*.oga", "*.ogg", "*.flac", "*.WAV", "*.OGA", "*.OGG", "*.FLAC"):
                    f_aud.add_pattern(pat)
                filters.append(f_aud)
                f_all = Gtk.FileFilter()
                f_all.set_name(t("snd.browse_filter_all"))
                f_all.add_pattern("*")
                filters.append(f_all)
                fd.set_filters(filters)
                fd.set_default_filter(f_aud)
                init_dir = Path.home() / ".local" / "share" / "sounds" / "Aero7-Sounds" / "stereo"
                if init_dir.is_dir():
                    fd.set_initial_folder(Gio.File.new_for_path(str(init_dir)))
            except Exception:
                pass

            def _done(dialog: Gtk.FileDialog, res: Gio.AsyncResult) -> None:
                try:
                    gf = dialog.open_finish(res)
                except Exception:
                    return
                if gf is None or not gf.get_path():
                    return
                chosen = Path(gf.get_path())
                if not chosen.is_file():
                    return
                sid = self._draft["scheme_id"]
                if sid == NO_SOUNDS_SCHEME_ID:
                    sid = "Aero7-Sounds"
                    self._draft["scheme_id"] = sid
                self._draft["overrides_by_scheme"].setdefault(sid, {})[ev_id] = str(chosen)
                self._rebuild_scheme_dropdown()
                self._refresh_event_tree_glyphs()
                self._mark_dirty()

            fd.open(self, None, _done)

        btn_browse.connect("clicked", _on_browse)

        def _on_save_as(_b: Gtk.Button) -> None:
            cur_meta = self._scheme_meta_by_id(self._draft["scheme_id"])
            default_nm = (
                cur_meta["label"]
                if (cur_meta and not cur_meta.get("builtin", True))
                else t("snd.save_as_default_name")
            )

            def _do_save(new_name: str) -> None:
                cur_sid = self._draft["scheme_id"]
                ov = dict(self._draft["overrides_by_scheme"].get(cur_sid) or {})
                created = save_custom_sound_scheme(new_name, cur_sid, ov, apply_now=False)
                if created is not None:
                    self._schemes = discover_sound_schemes(lang=self._lang)
                    cid = created["id"]
                    self._draft["scheme_id"] = cid
                    self._draft["overrides_by_scheme"][cid] = dict(created.get("events") or {})
                    self._rebuild_scheme_dropdown()
                    self._refresh_event_tree_glyphs()
                    self._mark_dirty()

            show_aero7_prompt_dialog(
                self,
                title=t("snd.save_as_title"),
                default_text=default_nm,
                on_ok=_do_save,
                prompt_label=t("snd.save_as_prompt"),
                icon_name="audio-x-generic",
                ok_label=t("mouse.dlg.ok"),
                cancel_label=t("mouse.dlg.cancel"),
                select_stem=False,
            )

        btn_save_as.connect("clicked", _on_save_as)

        def _on_delete(_b: Gtk.Button) -> None:
            sid = self._draft["scheme_id"]
            sc = self._scheme_meta_by_id(sid)
            if not sc or sc.get("builtin", True):
                return

            def _do_del() -> None:
                if delete_custom_sound_scheme(sid):
                    self._schemes = discover_sound_schemes(lang=self._lang)
                    self._draft["overrides_by_scheme"].pop(sid, None)
                    self._draft["scheme_id"] = "Aero7-Sounds"
                    self._rebuild_scheme_dropdown()
                    self._refresh_event_tree_glyphs()
                    self._mark_dirty()

            show_aero7_confirm_dialog(
                self,
                title=t("snd.delete_title"),
                message=t("snd.delete_msg", name=sc["label"]),
                on_confirm=_do_del,
                confirm_label=t("snd.btn_delete_plain"),
                cancel_label=t("mouse.dlg.cancel"),
                icon_name="dialog-warning",
                default_cancel=True,
            )

        btn_del.connect("clicked", _on_delete)

        self._rebuild_scheme_dropdown()
        self._refresh_event_tree_glyphs()
        return page

    # ------------------------------------------------------------------
    # Tab 3: Communications (通信)
    # ------------------------------------------------------------------

    def _build_communications_tab(self) -> Gtk.Box:
        t = self._t
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        page.add_css_class("sp-tab-body")

        top_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        top_row.append(_make_sound_comm_icon())
        intro = Gtk.Label(label=t("snd.dlg.comm_intro"), xalign=0.0)
        intro.add_css_class("sp-desc")
        intro.set_wrap(True)
        intro.set_hexpand(True)
        intro.set_valign(Gtk.Align.CENTER)
        top_row.append(intro)
        page.append(top_row)

        prompt_lbl = Gtk.Label(label=t("snd.dlg.comm_prompt"), xalign=0.0)
        prompt_lbl.add_css_class("sp-field-lbl")
        prompt_lbl.set_margin_top(4)
        page.append(prompt_lbl)

        radio_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        radio_box.set_margin_start(14)

        options = [
            ("mute", "snd.dlg.comm_mute"),
            ("reduce_80", "snd.dlg.comm_reduce_80"),
            ("reduce_50", "snd.dlg.comm_reduce_50"),
            ("none", "snd.dlg.comm_none"),
        ]
        cur_act = str(self._draft.get("communications_action") or "reduce_80")
        leader: Gtk.CheckButton | None = None
        for act_id, lbl_key in options:
            rb = Gtk.CheckButton(label=t(lbl_key))
            rb.add_css_class("hw-win7-radio")
            rb.add_css_class("sp-comm-radio")
            if leader is None:
                leader = rb
            else:
                rb.set_group(leader)
            rb.set_active(act_id == cur_act)

            def _on_comm_toggled(btn: Gtk.CheckButton, aid: str = act_id) -> None:
                if self._syncing or not btn.get_active():
                    return
                self._draft["communications_action"] = aid
                self._mark_dirty()

            rb.connect("toggled", _on_comm_toggled)
            radio_box.append(rb)

        page.append(radio_box)
        return page

    # ------------------------------------------------------------------
    # OK / Cancel (Lossless Discard) / Apply (Live Commit + on_applied)
    # ------------------------------------------------------------------

    def _apply_current_draft(self) -> None:
        backend = str(self._draft.get("backend") or "")
        avail = bool(self._draft.get("available"))
        pending_audio_ops: list[tuple[str, bool, Any]] = []

        # 1. Collect Playback & Recording device default / volume / mute diffs
        if avail:
            applied_sinks = {str(d["id"]): d for d in self._applied.get("sinks", [])}
            applied_sources = {str(d["id"]): d for d in self._applied.get("sources", [])}

            for is_input, draft_list, app_map in (
                (False, self._draft.get("sinks", []), applied_sinks),
                (True, self._draft.get("sources", []), applied_sources),
            ):
                for d in draft_list:
                    did = str(d["id"])
                    prev = app_map.get(did, {})
                    if d.get("default") and not prev.get("default"):
                        pending_audio_ops.append(("default", is_input, did))
                for d in draft_list:
                    did = str(d["id"])
                    prev = app_map.get(did, {})
                    if int(d.get("volume", 65)) != int(prev.get("volume", 65)):
                        pending_audio_ops.append(("volume", is_input, (did, int(d["volume"]))))
                    if bool(d.get("muted", False)) != bool(prev.get("muted", False)):
                        pending_audio_ops.append(("mute", is_input, (did, bool(d["muted"]))))

        # 2. Persist scheme overrides & active sound scheme
        store = _load_sound_schemes_store()
        custom_map: dict[str, Any] = store.setdefault("custom_schemes", {})
        ov_map: dict[str, Any] = store.setdefault("scheme_overrides", {})
        for sid, ev_dict in (self._draft.get("overrides_by_scheme") or {}).items():
            if sid == NO_SOUNDS_SCHEME_ID:
                continue
            clean_ev = {
                str(k): str(v)
                for k, v in (ev_dict or {}).items()
                if k and v and (v == NO_SOUNDS_SCHEME_ID or Path(str(v)).is_file())
            }
            if sid in custom_map and isinstance(custom_map[sid], dict):
                custom_map[sid]["events"] = clean_ev
            else:
                if clean_ev:
                    ov_map[sid] = clean_ev
                else:
                    ov_map.pop(sid, None)
        _save_sound_schemes_store(store)

        target_sid = str(self._draft.get("scheme_id") or "Aero7-Sounds")
        apply_sound_scheme(target_sid)

        # 3. Startup sound autostart entry & Communications attenuation pref
        set_startup_sound_enabled(bool(self._draft.get("play_startup_sound", True)), scheme_id=target_sid)
        set_sound_communications_action(str(self._draft.get("communications_action") or "reduce_80"))

        self._applied = copy.deepcopy(self._draft)
        self.set_dirty(False)

        on_applied_cb = self._on_applied_cb
        pw = self._parent_win
        applied_notice = self._t("snd.dlg.notice_applied")

        def _finish_ui_refresh() -> bool:
            if callable(on_applied_cb):
                try:
                    on_applied_cb()
                except Exception:
                    pass
            if pw is not None and not getattr(pw, "_destroyed", False):
                try:
                    if getattr(pw, "current_page", "") == "sound" and "sound" in getattr(pw, "_page_containers", {}):
                        from ..pages.hardware_pages import rebuild_sound_page

                        rebuild_sound_page(
                            pw,
                            from_personalization=bool(getattr(pw, "_sound_from_personalization", False)),
                        )
                    if callable(getattr(pw, "_show_notice", None)):
                        pw._show_notice(applied_notice)
                except Exception:
                    pass
            return False

        if pending_audio_ops:
            def _audio_worker(ops: list[tuple[str, bool, Any]] = pending_audio_ops) -> None:
                try:
                    for kind, is_in, payload in ops:
                        if kind == "default":
                            _apply_default_audio_device(backend, is_in, str(payload))
                        elif kind == "volume":
                            dev_id, vol = payload
                            _apply_audio_volume(backend, is_in, vol, device_id=dev_id)
                        elif kind == "mute":
                            dev_id, muted = payload
                            _apply_audio_mute(backend, is_in, muted, device_id=dev_id)
                finally:
                    GLib.idle_add(_finish_ui_refresh)

            threading.Thread(target=_audio_worker, daemon=True).start()
        else:
            _finish_ui_refresh()

    def on_apply_changes(self) -> bool:
        self._apply_current_draft()
        return True

    def _handle_cancel(self) -> None:
        self._draft = copy.deepcopy(self._applied)
        self.set_dirty(False)
        super()._handle_cancel()

    def _on_apply(self) -> None:
        self._handle_apply()

    def _on_ok(self) -> None:
        self._handle_ok()

    def _on_cancel(self) -> None:
        self._handle_cancel()

    def _on_dialog_destroy(self, *_args: Any) -> None:
        if self._parent_win is not None and getattr(self._parent_win, "_sound_props_dlg", None) is self:
            self._parent_win._sound_props_dlg = None


def open_sound_properties_dialog(
    parent_win: Any,
    initial_tab: str | int = "sounds",
    on_applied: Callable[[], None] | None = None,
) -> None:
    """
    Frozen cross-track contract (M13 -> Personalization bottom bar & Sound sub-page).
    Open the 1:1 Windows 7 Classic 4-tab "Sound" (mmsys.cpl) modal dialog (Aero7PropertySheetDialog).
    Supported initial_tab values: "playback" | "recording" | "sounds" | "communications" (or 0..3).
    """
    if parent_win is not None:
        existing = getattr(parent_win, "_sound_props_dlg", None)
        if existing is not None:
            try:
                if existing.get_visible():
                    existing.set_on_applied(on_applied)
                    existing.select_tab(initial_tab)
                    existing.present()
                    return
            except Exception:
                parent_win._sound_props_dlg = None

    dlg = Aero7SoundPropertiesDialog(parent_win, initial_tab=initial_tab, on_applied=on_applied)
    if parent_win is not None:
        parent_win._sound_props_dlg = dlg
    dlg.present()

def open_sound_properties_from_personalize(
    win: Any,
    on_applied: Callable[[], None] | None = None,
) -> None:
    """Open 4-tab Win7 Sound Properties on the 'Sounds' tab from Personalization."""
    try:
        open_sound_properties_dialog(win, initial_tab="sounds", on_applied=on_applied)
    except Exception:
        win.navigate("personalization_sound", record_history=True)
