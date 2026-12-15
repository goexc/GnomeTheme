#!/usr/bin/env python3
"""
Aero7 Control Panel - Classic 4-Tab Region and Language Modal Property Sheet (`intl.cpl`).
"""

from __future__ import annotations

import datetime
import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any, Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gio", "2.0")

from gi.repository import GLib, Gtk  # noqa: E402

from common.aero7_window import (  # noqa: E402
    Aero7PropertySheetDialog,
    show_aero7_info_dialog,
)
from .. import ensure_controlpanel_css  # noqa: E402
from ..backend.personalize_backend import _schema_has_key  # noqa: E402
from ..backend.system_backend import (  # noqa: E402
    LANG_CODES,
    _REGION_LOCATIONS,
    _REGION_LONG_DATE_PATTERNS,
    _REGION_LONG_TIME_PATTERNS,
    _REGION_SHORT_DATE_PATTERNS,
    _REGION_SHORT_TIME_PATTERNS,
    collect_region_info,
    format_region_preview,
    make_uac_shield_icon,
)


REGION_PREFS_PATH = Path.home() / ".config" / "aero7-glass" / "region-prefs.json"
_FIRST_DAY_NAMES: tuple[str, str] = ("sunday", "monday")


def _clamp_idx(val: Any, length: int, default: int = 0) -> int:
    try:
        iv = int(val)
    except Exception:
        iv = default
    return max(0, min(length - 1, iv))


def load_region_prefs(path: Path | None = None) -> dict[str, Any]:
    """Load persisted `intl.cpl` region format and location preferences from JSON."""
    target = path if path is not None else REGION_PREFS_PATH
    try:
        if not target.is_file():
            return {}
        raw = json.loads(target.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return {}
    except Exception:
        return {}

    out: dict[str, Any] = {}
    loc_codes = [code for code, _lbl in _REGION_LOCATIONS]

    sd = raw.get("short_date")
    if isinstance(sd, str) and sd in _REGION_SHORT_DATE_PATTERNS:
        out["short_date"] = sd
        out["sd_idx"] = _REGION_SHORT_DATE_PATTERNS.index(sd)
    elif "sd_idx" in raw:
        idx = _clamp_idx(raw["sd_idx"], len(_REGION_SHORT_DATE_PATTERNS))
        out["sd_idx"] = idx
        out["short_date"] = _REGION_SHORT_DATE_PATTERNS[idx]

    ld = raw.get("long_date")
    if isinstance(ld, str) and ld in _REGION_LONG_DATE_PATTERNS:
        out["long_date"] = ld
        out["ld_idx"] = _REGION_LONG_DATE_PATTERNS.index(ld)
    elif "ld_idx" in raw:
        idx = _clamp_idx(raw["ld_idx"], len(_REGION_LONG_DATE_PATTERNS))
        out["ld_idx"] = idx
        out["long_date"] = _REGION_LONG_DATE_PATTERNS[idx]

    st = raw.get("short_time")
    if isinstance(st, str) and st in _REGION_SHORT_TIME_PATTERNS:
        out["short_time"] = st
        out["st_idx"] = _REGION_SHORT_TIME_PATTERNS.index(st)
    elif "st_idx" in raw:
        idx = _clamp_idx(raw["st_idx"], len(_REGION_SHORT_TIME_PATTERNS))
        out["st_idx"] = idx
        out["short_time"] = _REGION_SHORT_TIME_PATTERNS[idx]

    lt = raw.get("long_time")
    if isinstance(lt, str) and lt in _REGION_LONG_TIME_PATTERNS:
        out["long_time"] = lt
        out["lt_idx"] = _REGION_LONG_TIME_PATTERNS.index(lt)
    elif "lt_idx" in raw:
        idx = _clamp_idx(raw["lt_idx"], len(_REGION_LONG_TIME_PATTERNS))
        out["lt_idx"] = idx
        out["long_time"] = _REGION_LONG_TIME_PATTERNS[idx]

    fday = raw.get("first_day_of_week")
    if isinstance(fday, str) and fday.strip().lower() in _FIRST_DAY_NAMES:
        norm_fd = fday.strip().lower()
        out["first_day_of_week"] = norm_fd
        out["fday_idx"] = _FIRST_DAY_NAMES.index(norm_fd)
    elif "fday_idx" in raw:
        idx = _clamp_idx(raw["fday_idx"], len(_FIRST_DAY_NAMES))
        out["fday_idx"] = idx
        out["first_day_of_week"] = _FIRST_DAY_NAMES[idx]

    loc = raw.get("location")
    if isinstance(loc, str) and loc.strip().upper() in loc_codes:
        norm_loc = loc.strip().upper()
        out["location"] = norm_loc
        out["loc_idx"] = loc_codes.index(norm_loc)
    elif "loc_idx" in raw:
        idx = _clamp_idx(raw["loc_idx"], len(loc_codes))
        out["loc_idx"] = idx
        out["location"] = loc_codes[idx]

    return out


def save_region_prefs(prefs: dict[str, Any], path: Path | None = None) -> bool:
    """Atomically persist `intl.cpl` region format and location preferences to JSON."""
    target = path if path is not None else REGION_PREFS_PATH
    loc_codes = [code for code, _lbl in _REGION_LOCATIONS]

    sd_idx = _clamp_idx(prefs.get("sd_idx", 0), len(_REGION_SHORT_DATE_PATTERNS))
    ld_idx = _clamp_idx(prefs.get("ld_idx", 0), len(_REGION_LONG_DATE_PATTERNS))
    st_idx = _clamp_idx(prefs.get("st_idx", 0), len(_REGION_SHORT_TIME_PATTERNS))
    lt_idx = _clamp_idx(prefs.get("lt_idx", 0), len(_REGION_LONG_TIME_PATTERNS))
    fday_idx = _clamp_idx(prefs.get("fday_idx", 0), len(_FIRST_DAY_NAMES))
    loc_idx = _clamp_idx(prefs.get("loc_idx", 0), len(loc_codes))

    payload = {
        "short_date": str(prefs.get("short_date") or _REGION_SHORT_DATE_PATTERNS[sd_idx]),
        "long_date": str(prefs.get("long_date") or _REGION_LONG_DATE_PATTERNS[ld_idx]),
        "short_time": str(prefs.get("short_time") or _REGION_SHORT_TIME_PATTERNS[st_idx]),
        "long_time": str(prefs.get("long_time") or _REGION_LONG_TIME_PATTERNS[lt_idx]),
        "first_day_of_week": str(prefs.get("first_day_of_week") or _FIRST_DAY_NAMES[fday_idx]),
        "location": str(prefs.get("location") or loc_codes[loc_idx]),
        "sd_idx": sd_idx,
        "ld_idx": ld_idx,
        "st_idx": st_idx,
        "lt_idx": lt_idx,
        "fday_idx": fday_idx,
        "loc_idx": loc_idx,
    }
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(prefix=".region-prefs-", suffix=".json", dir=str(target.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
                json.dump(payload, fh, ensure_ascii=False, indent=2)
                fh.write("\n")
            os.replace(tmp_name, target)
        except Exception:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise
        return True
    except Exception:
        return False


class Aero7RegionPropertiesDialog(Aero7PropertySheetDialog):
    """
    1:1 Windows 7 Ultimate Region and Language (intl.cpl) 4-tab modal Property Sheet:
      - Inherits M12 Aero7PropertySheetDialog (single crimson X close pill, #F0F0F0 sheet,
        white-surface flush tabs, #003399 GroupBoxes, right-aligned OK / Cancel / Apply(A))
      - Tabs: Formats / Location / Keyboards and Languages / Administrative
      - Live dirty-state tracking: Cancel discards staged edits; Apply / OK commits live
        5-language Aero7 GSettings (`theme-language` / `plugin-language`) and format prefs.
    """

    def __init__(
        self,
        parent_win: Any,
        initial_tab: int = 0,
    ) -> None:
        self._parent_win = parent_win
        t = parent_win.i18n.t
        super().__init__(
            parent_win,
            title=t("app.region"),
            icon_name="aero7-cp-clock",
            width=418,
            height=518,
            modal=True,
            resizable=False,
            white_client=False,
            ok_label=t("reg.dialog_ok"),
            cancel_label=t("reg.dialog_cancel"),
            apply_label=t("reg.dialog_apply"),
            show_apply=True,
        )
        self.add_css_class("cp-region-props-dialog")
        self._syncing_dlg = True
        self._dlg_clock_timer_id: int = 0
        self._sample_labels: dict[str, Gtk.Label] = {}

        # Read current GSettings & saved preferences
        cur_theme_lang = "auto"
        cur_plugin_lang = "auto"
        if parent_win.gsettings is not None:
            try:
                cur_theme_lang = parent_win.gsettings.get_string("theme-language") or "auto"
            except Exception:
                pass
            try:
                cur_plugin_lang = parent_win.gsettings.get_string("plugin-language") or "auto"
            except Exception:
                pass

        self._staged_theme_lang: str = cur_theme_lang if cur_theme_lang in LANG_CODES else "auto"
        self._staged_plugin_lang: str = cur_plugin_lang if cur_plugin_lang in LANG_CODES else "auto"

        prefs = dict(load_region_prefs())
        if isinstance(parent_win._region_prefs, dict):
            prefs.update(parent_win._region_prefs)
        eff_lang = parent_win.i18n.lang
        default_sd = 2 if eff_lang == "en" else (1 if eff_lang == "ko" else 0)
        default_ld = 2 if eff_lang == "en" else 0
        default_st = 1 if eff_lang in ("en", "ko") else 0
        default_lt = 1 if eff_lang in ("en", "ko") else 0
        default_loc = {"zh-CN": 0, "en": 1, "zh-TW": 2, "ja": 3, "ko": 4}.get(eff_lang, 0)

        self._staged_sd_idx: int = int(prefs.get("sd_idx", default_sd))
        self._staged_ld_idx: int = int(prefs.get("ld_idx", default_ld))
        self._staged_st_idx: int = int(prefs.get("st_idx", default_st))
        self._staged_lt_idx: int = int(prefs.get("lt_idx", default_lt))
        self._staged_fday_idx: int = int(prefs.get("fday_idx", 0))
        self._staged_loc_idx: int = int(prefs.get("loc_idx", default_loc))

        lang_labels = [
            t("reg.lang_auto"),
            "English (United States)",
            "中文(简体，中国)",
            "中文(繁體，台灣)",
            "日本語 (日本)",
            "한국어 (대한민국)",
        ]
        rinfo = collect_region_info()
        sys_locale = os.environ.get("LC_ALL") or os.environ.get("LANG") or "en_US.UTF-8"

        def _make_inline_rule(text: str) -> Gtk.Box:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            row.set_margin_top(4)
            row.set_margin_bottom(2)
            lbl = Gtk.Label(label=text, xalign=0.0)
            lbl.add_css_class("cp-section-title")
            lbl.set_valign(Gtk.Align.CENTER)
            row.append(lbl)
            rule = Gtk.Box()
            rule.add_css_class("cp-section-rule")
            rule.set_hexpand(True)
            rule.set_valign(Gtk.Align.CENTER)
            row.append(rule)
            return row

        def _make_dlg_link(label: str, cb: Callable[[], Any]) -> Gtk.Button:
            btn = Gtk.Button()
            btn.add_css_class("cp-win7-link")
            btn.set_halign(Gtk.Align.START)
            btn.set_focus_on_click(False)
            btn.set_cursor_from_name("pointer")
            lbl = Gtk.Label(label=label, xalign=0.0)
            lbl.set_wrap(True)
            btn.set_child(lbl)
            btn.connect("clicked", lambda _b: cb())
            return btn

        # ---- Tab 0: Formats ----
        tab_fmt = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        fmt_lbl = Gtk.Label(label=t("reg.format_label"), xalign=0.0)
        fmt_lbl.add_css_class("cp-field-val")
        tab_fmt.append(fmt_lbl)

        self._dd_fmt_lang = Gtk.DropDown.new_from_strings(lang_labels)
        self._dd_fmt_lang.add_css_class("cp-dropdown")
        self._dd_fmt_lang.set_hexpand(True)
        self._dd_fmt_lang.set_selected(LANG_CODES.index(self._staged_theme_lang))
        tab_fmt.append(self._dd_fmt_lang)

        sort_link = _make_dlg_link(
            t("reg.sort_method_link"),
            lambda: show_aero7_info_dialog(
                self,
                title=t("app.region"),
                heading=t("reg.sort_method_link"),
                message=t("reg.additional_info", locale=sys_locale, lang=self._effective_preview_lang()),
                icon_name="aero7-cp-clock",
                ok_label=t("reg.dialog_ok"),
                width=390,
            ),
        )
        tab_fmt.append(sort_link)

        tab_fmt.append(_make_inline_rule(t("reg.sec_dt_formats")))

        def _add_combo_row(
            parent_box: Gtk.Box,
            label_text: str,
            items: tuple[str, ...] | list[str],
            selected_idx: int,
            on_change: Callable[[int], None],
        ) -> Gtk.DropDown:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            kl = Gtk.Label(label=label_text, xalign=0.0)
            kl.add_css_class("cp-field-val")
            kl.set_size_request(108, -1)
            row.append(kl)
            dd = Gtk.DropDown.new_from_strings(list(items))
            dd.add_css_class("cp-dropdown")
            dd.set_hexpand(True)
            dd.set_selected(max(0, min(len(items) - 1, selected_idx)))

            def _changed(drop: Gtk.DropDown, _pspec: Any) -> None:
                if self._syncing_dlg:
                    return
                on_change(int(drop.get_selected()))
                self._refresh_examples()
                self.set_dirty(True)

            dd.connect("notify::selected", _changed)
            row.append(dd)
            parent_box.append(row)
            return dd

        self._dd_sd = _add_combo_row(
            tab_fmt,
            t("reg.short_date"),
            _REGION_SHORT_DATE_PATTERNS,
            self._staged_sd_idx,
            lambda idx: setattr(self, "_staged_sd_idx", idx),
        )
        self._dd_ld = _add_combo_row(
            tab_fmt,
            t("reg.long_date"),
            _REGION_LONG_DATE_PATTERNS,
            self._staged_ld_idx,
            lambda idx: setattr(self, "_staged_ld_idx", idx),
        )
        self._dd_st = _add_combo_row(
            tab_fmt,
            t("reg.short_time"),
            _REGION_SHORT_TIME_PATTERNS,
            self._staged_st_idx,
            lambda idx: setattr(self, "_staged_st_idx", idx),
        )
        self._dd_lt = _add_combo_row(
            tab_fmt,
            t("reg.long_time"),
            _REGION_LONG_TIME_PATTERNS,
            self._staged_lt_idx,
            lambda idx: setattr(self, "_staged_lt_idx", idx),
        )
        self._dd_fday = _add_combo_row(
            tab_fmt,
            t("reg.first_day"),
            (t("reg.first_day_sun"), t("reg.first_day_mon")),
            self._staged_fday_idx,
            lambda idx: setattr(self, "_staged_fday_idx", idx),
        )

        sym_link = _make_dlg_link(
            t("reg.meaning_symbols_link"),
            lambda: show_aero7_info_dialog(
                self,
                title=t("reg.meaning_symbols_link"),
                heading=t("reg.sec_dt_formats"),
                message=t("reg.symbols_help_body"),
                icon_name="dialog-information",
                ok_label=t("reg.dialog_ok"),
                width=410,
            ),
        )
        tab_fmt.append(sym_link)

        # Classic Win32 Examples GroupBox
        ex_outer, ex_inner = self.make_groupbox(t("reg.sec_examples"))
        ex_inner.set_spacing(3)
        for key_id, lbl_key in (
            ("short_date", "reg.short_date"),
            ("long_date", "reg.long_date"),
            ("short_time", "reg.short_time"),
            ("long_time", "reg.long_time"),
        ):
            r = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            kl = Gtk.Label(label=t(lbl_key).replace("(S)", "").replace("(L)", "").replace("(H)", "").replace("(O)", ""), xalign=0.0)
            kl.add_css_class("cp-field-val")
            kl.set_size_request(96, -1)
            r.append(kl)
            vl = Gtk.Label(label="", xalign=0.0)
            vl.add_css_class("cp-field-val")
            vl.set_selectable(True)
            vl.set_hexpand(True)
            r.append(vl)
            ex_inner.append(r)
            self._sample_labels[key_id] = vl
        tab_fmt.append(ex_outer)

        add_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        add_row.set_halign(Gtk.Align.END)
        btn_add_set = Gtk.Button(label=t("reg.btn_additional"))
        btn_add_set.add_css_class("aero7-win7-btn")
        btn_add_set.connect(
            "clicked",
            lambda _b: show_aero7_info_dialog(
                self,
                title=t("reg.btn_additional").rstrip("."),
                heading=t("reg.sec_dt_formats"),
                message=t("reg.additional_info", locale=sys_locale, lang=self._effective_preview_lang()),
                icon_name="aero7-cp-clock",
                ok_label=t("reg.dialog_ok"),
                width=410,
            ),
        )
        add_row.append(btn_add_set)
        tab_fmt.append(add_row)

        fmt_spacer = Gtk.Box()
        fmt_spacer.set_vexpand(True)
        tab_fmt.append(fmt_spacer)

        tab_fmt.append(
            _make_dlg_link(
                t("reg.online_help_link"),
                lambda: parent_win._show_page_help("region"),
            )
        )
        self.add_tab(t("reg.tab_formats"), tab_fmt)

        # ---- Tab 1: Location ----
        tab_loc = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        loc_hint = Gtk.Label(label=t("reg.location_hint"), xalign=0.0)
        loc_hint.add_css_class("cp-page-subtitle")
        loc_hint.set_wrap(True)
        tab_loc.append(loc_hint)

        loc_lbl = Gtk.Label(label=t("reg.location_label"), xalign=0.0)
        loc_lbl.add_css_class("cp-field-val")
        tab_loc.append(loc_lbl)

        loc_dd = Gtk.DropDown.new_from_strings([lbl for (_code, lbl) in _REGION_LOCATIONS])
        loc_dd.add_css_class("cp-dropdown")
        loc_dd.set_hexpand(True)
        loc_dd.set_selected(max(0, min(len(_REGION_LOCATIONS) - 1, self._staged_loc_idx)))

        def _on_loc_changed(drop: Gtk.DropDown, _pspec: Any) -> None:
            if self._syncing_dlg:
                return
            self._staged_loc_idx = int(drop.get_selected())
            self.set_dirty(True)

        loc_dd.connect("notify::selected", _on_loc_changed)
        tab_loc.append(loc_dd)

        tz_outer, tz_inner = self.make_groupbox(t("reg.sec_location"))
        tz_inner.append(parent_win._make_kv_row(t("reg.timezone"), rinfo["timezone"], strong=True, key_width=132))
        tz_inner.append(
            parent_win._make_kv_row(
                t("reg.ntp"),
                t("reg.ntp_on") if rinfo["ntp_synced"] else t("reg.ntp_off"),
                key_width=132,
            )
        )
        tz_inner.append(parent_win._make_kv_row(t("reg.sys_locale"), sys_locale, key_width=132))
        tab_loc.append(tz_outer)

        loc_btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        loc_btn_row.set_halign(Gtk.Align.END)
        btn_dt = Gtk.Button(label=t("reg.btn_datetime"))
        btn_dt.add_css_class("aero7-win7-btn")
        btn_dt.connect("clicked", lambda _b: parent_win._dispatch_action(("timedate_dialog", "datetime")))
        loc_btn_row.append(btn_dt)
        tab_loc.append(loc_btn_row)
        self.add_tab(t("reg.tab_location"), tab_loc)

        # ---- Tab 2: Keyboards and Languages ----
        tab_kb = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        kb_outer, kb_inner = self.make_groupbox(t("reg.sec_keyboards"))
        kb_hint = Gtk.Label(label=t("reg.keyboards_hint"), xalign=0.0)
        kb_hint.add_css_class("cp-page-subtitle")
        kb_hint.set_wrap(True)
        kb_inner.append(kb_hint)
        kb_btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        kb_btn_row.set_halign(Gtk.Align.START)
        btn_kb = Gtk.Button(label=t("reg.btn_keyboards"))
        btn_kb.add_css_class("aero7-win7-btn")
        btn_kb.connect("clicked", lambda _b: parent_win._dispatch_action(("keyboard_dialog", "speed")))
        kb_btn_row.append(btn_kb)
        kb_inner.append(kb_btn_row)
        tab_kb.append(kb_outer)

        dl_outer, dl_inner = self.make_groupbox(t("reg.sec_display_lang"))
        dl_lbl = Gtk.Label(label=t("reg.choose_display_lang"), xalign=0.0)
        dl_lbl.add_css_class("cp-field-val")
        dl_inner.append(dl_lbl)

        self._dd_disp_lang = Gtk.DropDown.new_from_strings(lang_labels)
        self._dd_disp_lang.add_css_class("cp-dropdown")
        self._dd_disp_lang.set_hexpand(True)
        self._dd_disp_lang.set_sensitive(parent_win.gsettings is not None)
        self._dd_disp_lang.set_selected(LANG_CODES.index(self._staged_theme_lang))
        dl_inner.append(self._dd_disp_lang)

        pl_lbl = Gtk.Label(label=t("reg.plugin_lang"), xalign=0.0)
        pl_lbl.add_css_class("cp-field-val")
        pl_lbl.set_margin_top(4)
        dl_inner.append(pl_lbl)

        self._dd_plugin_lang = Gtk.DropDown.new_from_strings(lang_labels)
        self._dd_plugin_lang.add_css_class("cp-dropdown")
        self._dd_plugin_lang.set_hexpand(True)
        self._dd_plugin_lang.set_sensitive(parent_win.gsettings is not None)
        self._dd_plugin_lang.set_selected(LANG_CODES.index(self._staged_plugin_lang))
        dl_inner.append(self._dd_plugin_lang)

        dl_hint = Gtk.Label(label=t("reg.lang_hint"), xalign=0.0)
        dl_hint.add_css_class("cp-page-subtitle")
        dl_hint.set_wrap(True)
        dl_inner.append(dl_hint)
        tab_kb.append(dl_outer)
        self.add_tab(t("reg.tab_keyboards"), tab_kb)

        # ---- Tab 3: Administrative ----
        tab_adm = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        w_outer, w_inner = self.make_groupbox(t("reg.sec_welcome"))
        w_hint = Gtk.Label(label=t("reg.welcome_hint"), xalign=0.0)
        w_hint.add_css_class("cp-page-subtitle")
        w_hint.set_wrap(True)
        w_inner.append(w_hint)
        w_inner.append(parent_win._make_kv_row(t("reg.theme_lang"), parent_win.i18n.lang, strong=True, key_width=132))
        w_inner.append(parent_win._make_kv_row(t("reg.sys_locale"), sys_locale, key_width=132))
        w_btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        w_btn_row.set_halign(Gtk.Align.START)
        btn_copy = Gtk.Button()
        btn_copy.add_css_class("aero7-win7-btn")
        copy_in = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        copy_in.append(make_uac_shield_icon(14))
        copy_in.append(Gtk.Label(label=t("reg.btn_copy_settings")))
        btn_copy.set_child(copy_in)
        btn_copy.connect("clicked", lambda _b: parent_win._dispatch_action(("gcc", "region")))
        w_btn_row.append(btn_copy)
        w_inner.append(w_btn_row)
        tab_adm.append(w_outer)

        nu_outer, nu_inner = self.make_groupbox(t("reg.sec_non_unicode"))
        nu_inner.append(
            parent_win._make_kv_row(
                t("reg.encoding_label"),
                sys.getdefaultencoding().upper(),
                key_width=132,
            )
        )
        nu_inner.append(parent_win._make_kv_row(t("reg.sys_locale"), sys_locale, key_width=132))
        nu_btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        nu_btn_row.set_halign(Gtk.Align.START)
        btn_loc_chg = Gtk.Button()
        btn_loc_chg.add_css_class("aero7-win7-btn")
        chg_in = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        chg_in.append(make_uac_shield_icon(14))
        chg_in.append(Gtk.Label(label=t("reg.btn_change_locale")))
        btn_loc_chg.set_child(chg_in)
        btn_loc_chg.connect("clicked", lambda _b: parent_win._dispatch_action(("gcc", "region")))
        nu_btn_row.append(btn_loc_chg)
        nu_inner.append(nu_btn_row)
        tab_adm.append(nu_outer)
        self.add_tab(t("reg.tab_admin"), tab_adm)

        # Wire synchronized Format <-> Display Language & Plugin Language dropdowns
        def _on_theme_lang_selected(drop: Gtk.DropDown, _pspec: Any) -> None:
            if self._syncing_dlg:
                return
            sel = int(drop.get_selected())
            if 0 <= sel < len(LANG_CODES):
                self._staged_theme_lang = LANG_CODES[sel]
                self._syncing_dlg = True
                try:
                    if drop is not self._dd_fmt_lang:
                        self._dd_fmt_lang.set_selected(sel)
                    if drop is not self._dd_disp_lang:
                        self._dd_disp_lang.set_selected(sel)
                finally:
                    self._syncing_dlg = False
                self._refresh_examples()
                self.set_dirty(True)

        def _on_plugin_lang_selected(drop: Gtk.DropDown, _pspec: Any) -> None:
            if self._syncing_dlg:
                return
            sel = int(drop.get_selected())
            if 0 <= sel < len(LANG_CODES):
                self._staged_plugin_lang = LANG_CODES[sel]
                self.set_dirty(True)

        self._dd_fmt_lang.connect("notify::selected", _on_theme_lang_selected)
        self._dd_disp_lang.connect("notify::selected", _on_theme_lang_selected)
        self._dd_plugin_lang.connect("notify::selected", _on_plugin_lang_selected)

        self.notebook.set_current_page(max(0, min(3, int(initial_tab))))
        self._syncing_dlg = False
        self._refresh_examples()
        self._dlg_clock_timer_id = GLib.timeout_add_seconds(1, self._tick_examples)
        self.connect("destroy", self._on_dlg_destroy)

    def _effective_preview_lang(self) -> str:
        if self._staged_theme_lang == "auto":
            return self._parent_win.i18n.lang
        return self._staged_theme_lang

    def _refresh_examples(self) -> None:
        now = datetime.datetime.now()
        sd_pat = _REGION_SHORT_DATE_PATTERNS[max(0, min(len(_REGION_SHORT_DATE_PATTERNS) - 1, self._staged_sd_idx))]
        ld_pat = _REGION_LONG_DATE_PATTERNS[max(0, min(len(_REGION_LONG_DATE_PATTERNS) - 1, self._staged_ld_idx))]
        st_pat = _REGION_SHORT_TIME_PATTERNS[max(0, min(len(_REGION_SHORT_TIME_PATTERNS) - 1, self._staged_st_idx))]
        lt_pat = _REGION_LONG_TIME_PATTERNS[max(0, min(len(_REGION_LONG_TIME_PATTERNS) - 1, self._staged_lt_idx))]
        samples = format_region_preview(
            self._effective_preview_lang(),
            now,
            short_date_pat=sd_pat,
            long_date_pat=ld_pat,
            short_time_pat=st_pat,
            long_time_pat=lt_pat,
        )
        for key_id, lbl in self._sample_labels.items():
            if key_id in samples:
                lbl.set_text(samples[key_id])

    def _tick_examples(self) -> bool:
        self._refresh_examples()
        return True

    def on_apply_changes(self) -> bool:
        sd_idx = _clamp_idx(self._staged_sd_idx, len(_REGION_SHORT_DATE_PATTERNS))
        ld_idx = _clamp_idx(self._staged_ld_idx, len(_REGION_LONG_DATE_PATTERNS))
        st_idx = _clamp_idx(self._staged_st_idx, len(_REGION_SHORT_TIME_PATTERNS))
        lt_idx = _clamp_idx(self._staged_lt_idx, len(_REGION_LONG_TIME_PATTERNS))
        fday_idx = _clamp_idx(self._staged_fday_idx, len(_FIRST_DAY_NAMES))
        loc_idx = _clamp_idx(self._staged_loc_idx, len(_REGION_LOCATIONS))
        new_prefs = {
            "short_date": _REGION_SHORT_DATE_PATTERNS[sd_idx],
            "long_date": _REGION_LONG_DATE_PATTERNS[ld_idx],
            "short_time": _REGION_SHORT_TIME_PATTERNS[st_idx],
            "long_time": _REGION_LONG_TIME_PATTERNS[lt_idx],
            "first_day_of_week": _FIRST_DAY_NAMES[fday_idx],
            "location": _REGION_LOCATIONS[loc_idx][0],
            "sd_idx": sd_idx,
            "ld_idx": ld_idx,
            "st_idx": st_idx,
            "lt_idx": lt_idx,
            "fday_idx": fday_idx,
            "loc_idx": loc_idx,
        }
        self._parent_win._region_prefs = new_prefs
        save_region_prefs(new_prefs)
        gs = self._parent_win.gsettings
        if gs is not None:
            try:
                if _schema_has_key(gs, "theme-language") and gs.get_string("theme-language") != self._staged_theme_lang:
                    gs.set_string("theme-language", self._staged_theme_lang)
            except Exception:
                pass
            try:
                if _schema_has_key(gs, "plugin-language") and gs.get_string("plugin-language") != self._staged_plugin_lang:
                    gs.set_string("plugin-language", self._staged_plugin_lang)
            except Exception:
                pass
        self._parent_win._show_notice(self._parent_win.i18n.t("reg.notice_applied"))
        return True

    def _on_dlg_destroy(self, *_args: Any) -> None:
        if self._dlg_clock_timer_id:
            try:
                GLib.source_remove(self._dlg_clock_timer_id)
            except Exception:
                pass
            self._dlg_clock_timer_id = 0
        if getattr(self._parent_win, "_region_props_dlg", None) is self:
            self._parent_win._region_props_dlg = None


def open_region_properties_dialog(
    parent_win: Any,
    initial_tab: int = 0,
) -> Aero7RegionPropertiesDialog:
    """Open (or focus) the 4-tab Windows 7 Region and Language (intl.cpl) modal property sheet."""
    ensure_controlpanel_css()
    existing = getattr(parent_win, "_region_props_dlg", None)
    if existing is not None:
        try:
            existing.notebook.set_current_page(max(0, min(3, int(initial_tab))))
            existing.present()
            return existing
        except Exception:
            parent_win._region_props_dlg = None
    dlg = Aero7RegionPropertiesDialog(parent_win, initial_tab=initial_tab)
    parent_win._region_props_dlg = dlg
    dlg.present()
    return dlg
