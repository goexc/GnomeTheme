#!/usr/bin/env python3
"""
Aero7 Control Panel - Core Sub-Pages:
  - System (`rebuild_system_page`)
  - Programs and Features (`rebuild_programs_page` + async RPM/Flatpak table)
  - Network and Sharing Center (`rebuild_network_page`)
  - Power Options (`rebuild_power_page`)
  - Region and Language (`rebuild_region_page` + live analog clock)
"""

from __future__ import annotations

import datetime
import os
import shutil
import subprocess
import sys
import threading
from typing import Any, Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gio", "2.0")
gi.require_version("Pango", "1.0")

from gi.repository import Gio, GLib, Gtk, Pango  # noqa: E402

from common.aero7_controls import Win32ComboBox  # noqa: E402
from common.aero7_window import (  # noqa: E402
    Aero7DialogWindow,
    Win32MenuPopover,
    make_color_icon,
    show_aero7_confirm_dialog,
    show_aero7_info_dialog,
)
from ..backend.personalize_backend import _schema_has_key  # noqa: E402
from ..dialogs.devmgmt_dialog import open_device_manager_dialog  # noqa: E402
from ..dialogs.diskmgmt_dialog import open_disk_management_dialog  # noqa: E402
from ..dialogs.firewall_dialog import (  # noqa: E402
    make_firewall_shield_icon,
    open_firewall_apps_dialog,
    open_firewall_toggle_dialog,
    query_firewalld_status,
)
from ..dialogs.network_dialog import open_adapter_status_dialog  # noqa: E402
from ..dialogs.sysdm_dialog import open_system_properties_dialog  # noqa: E402
from ..backend.system_backend import (  # noqa: E402
    IDLE_DELAY_OPTIONS,
    LANG_CODES,
    POWER_BUTTON_ACTIONS,
    SLEEP_TIMEOUT_OPTIONS,
    PackageItem,
    build_repair_command,
    build_uninstall_command,
    clear_box,
    collect_backlight_info,
    collect_network_info,
    collect_packages_raw,
    collect_power_profiles,
    collect_region_info,
    collect_system_info,
    format_bytes,
    format_region_preview,
    load_gnome_power_gsettings,
    make_analog_clock_widget,
    make_net_connector,
    make_sys_aurora_background,
    make_sys_edition_orb,
    make_sys_genuine_badge,
    read_power_sleep_and_button_settings,
    set_backlight_percent_async,
    write_power_button_action,
    write_power_sleep_setting,
)


def rebuild_system_page(win: Any) -> None:
    container = win._page_containers["system"]
    clear_box(container)
    t = win.i18n.t
    info = collect_system_info()

    def _open_device_manager() -> None:
        try:
            open_device_manager_dialog(win)
        except Exception:
            open_system_properties_dialog(win, initial_tab=1)

    shell, pane = win._make_subpage_shell(
        "system",
        primary_links=[
            (t("sys.sidebar_devmgr"), _open_device_manager, False, "uac"),
            (t("sys.sidebar_remote"), lambda: open_system_properties_dialog(win, initial_tab=4), False, "uac"),
            (t("sys.sidebar_protect"), lambda: open_system_properties_dialog(win, initial_tab=3), False, "uac"),
            (t("sys.sidebar_advanced"), lambda: open_system_properties_dialog(win, initial_tab=2), False, "uac"),
        ],
        see_also_links=[
            (t("app.firewall"), lambda: win.navigate("firewall")),
            (t("app.diskmgmt"), lambda: open_disk_management_dialog(win)),
            (t("app.personalization"), lambda: win.navigate("personalization")),
            (t("app.power"), lambda: win.navigate("power")),
            (t("app.region"), lambda: win.navigate("region")),
            (t("app.users"), lambda: win.navigate("users")),
        ],
        sidebar_style="system",
    )
    pane.set_spacing(5)
    container.append(shell)

    # Page Heading (Win7 Royal Blue, zero modern banner card)
    heading = Gtk.Label(label=t("sys.page_heading"), xalign=0.0)
    heading.add_css_class("cp-page-title")
    heading.set_margin_bottom(4)
    pane.append(heading)

    # Section 1: Windows Edition + Right-Side 96px Glossy Clean-Room Aero7 Orb
    pane.append(win._make_section_header(t("sys.sec_edition_win7")))
    ed_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=18)
    ed_row.set_margin_start(18)
    ed_row.set_margin_end(8)
    ed_row.set_margin_top(2)
    ed_row.set_margin_bottom(4)

    ed_text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
    ed_text.set_hexpand(True)
    ed_text.set_valign(Gtk.Align.START)

    ed_title = Gtk.Label(label=t("sys.banner_title"), xalign=0.0)
    ed_title.add_css_class("cp-field-val-strong")
    ed_title.set_selectable(True)
    ed_text.append(ed_title)

    ed_os = Gtk.Label(label=f"{info['os_pretty']}  ({info['desktop']})", xalign=0.0)
    ed_os.add_css_class("cp-field-val")
    ed_os.set_wrap(True)
    ed_os.set_selectable(True)
    ed_text.append(ed_os)

    ed_kern = Gtk.Label(
        label=f"Linux {info['kernel']}  ·  {info['session']}  ·  {t('sys.banner_sub')}",
        xalign=0.0,
    )
    ed_kern.add_css_class("cp-field-val")
    ed_kern.set_wrap(True)
    ed_kern.set_selectable(True)
    ed_text.append(ed_kern)

    ed_row.append(ed_text)
    ed_row.append(make_sys_edition_orb())
    pane.append(ed_row)

    # Section 2: System (Aligned Fixed-Width Label Column + Compact WEI Score)
    pane.append(win._make_section_header(t("sys.sec_system")))
    sys_block = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
    sys_block.set_margin_start(18)
    sys_block.set_margin_bottom(4)

    wei_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
    wei_row.set_margin_top(2)
    wei_row.set_margin_bottom(2)
    wei_k = Gtk.Label(label=t("sys.rating"), xalign=0.0)
    wei_k.add_css_class("cp-field-key")
    wei_k.set_size_request(164, -1)
    wei_k.set_valign(Gtk.Align.CENTER)
    wei_row.append(wei_k)

    wei_val_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    wei_val_box.set_valign(Gtk.Align.CENTER)
    wei_score = Gtk.Label(label="7.9")
    wei_score.add_css_class("cp-wei-badge")
    wei_val_box.append(wei_score)

    wei_link = win._make_win7_link(
        t("sys.wei_label"),
        lambda: win._dispatch_action(("app", "taskmgr")),
    )
    wei_link.set_valign(Gtk.Align.CENTER)
    wei_val_box.append(wei_link)
    wei_row.append(wei_val_box)
    sys_block.append(wei_row)

    cpu_str = f"{info['cpu_model']} ({t('sys.cores', n=info['cpu_cores'])})"
    sys_block.append(win._make_kv_row(t("sys.cpu"), cpu_str, key_width=164))

    if info["mem_total_gb"] > 0:
        total_s = f"{info['mem_total_gb']:.2f} GB"
        if info["mem_avail_gb"] > 0:
            ram_s = t("sys.ram_usable", total=total_s, avail=f"{info['mem_avail_gb']:.2f} GB")
        else:
            ram_s = total_s
    else:
        ram_s = "—"
    sys_block.append(win._make_kv_row(t("sys.ram"), ram_s, key_width=164))
    sys_block.append(
        win._make_kv_row(
            t("sys.type"),
            t("sys.type_fmt", bits=info["bits"], arch=info["arch"]),
            key_width=164,
        )
    )
    sys_block.append(
        win._make_kv_row(
            t("sys.desktop"),
            f"{info['desktop']} ({info['session']})",
            key_width=164,
        )
    )
    pane.append(sys_block)

    # Section 3: Computer Name, Domain, and Workgroup Settings
    pane.append(win._make_section_header(t("sys.sec_computer_win7")))
    comp_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
    comp_row.set_margin_start(18)
    comp_row.set_margin_end(8)
    comp_row.set_margin_bottom(4)

    comp_kv = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
    comp_kv.set_hexpand(True)
    comp_kv.append(win._make_kv_row(t("sys.hostname"), info["hostname"], key_width=164))
    comp_kv.append(win._make_kv_row(t("sys.fullname"), info["hostname"], key_width=164))
    comp_kv.append(win._make_kv_row(t("sys.user"), info["username"], key_width=164))
    comp_kv.append(
        win._make_kv_row(
            t("sys.uptime"),
            t("sys.uptime_fmt", d=info["up_days"], h=info["up_hours"], m=info["up_mins"]),
            key_width=164,
        )
    )
    comp_row.append(comp_kv)

    comp_actions = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    comp_actions.set_valign(Gtk.Align.START)
    comp_actions.set_halign(Gtk.Align.END)

    def _on_change_settings() -> None:
        open_system_properties_dialog(win, initial_tab=0)

    chg_btn = win._make_win7_link(
        t("sys.change_settings"),
        _on_change_settings,
        uac=True,
        wrap=False,
    )
    chg_btn.set_halign(Gtk.Align.END)
    comp_actions.append(chg_btn)
    tm_btn = win._make_win7_link(
        t("sys.btn_taskmgr"),
        lambda: win._dispatch_action(("app", "taskmgr")),
        icon_name="utilities-system-monitor",
        wrap=False,
    )
    tm_btn.set_halign(Gtk.Align.END)
    comp_actions.append(tm_btn)
    comp_row.append(comp_actions)
    pane.append(comp_row)

    # Section 4: Windows Activation + Bottom-Right 96x34px Clean-Room Genuine Seal
    pane.append(win._make_section_header(t("sys.sec_activation")))
    act_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
    act_row.set_margin_start(18)
    act_row.set_margin_end(8)
    act_row.set_margin_top(2)

    act_left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
    act_left.set_hexpand(True)
    act_left.set_valign(Gtk.Align.START)

    act_status = Gtk.Label(label=t("sys.activated"), xalign=0.0)
    act_status.add_css_class("cp-field-val")
    act_status.set_selectable(True)
    act_left.append(act_status)

    act_left.append(
        win._make_kv_row(
            t("sys.product_id"),
            f"AERO7-{info['arch'].upper()}-{info['bits']}BIT-CLEANROOM",
            key_width=164,
        )
    )
    act_left.append(
        win._make_kv_row(
            t("sys.kernel"),
            f"Linux {info['kernel']}",
            key_width=164,
        )
    )
    act_row.append(act_left)

    seal_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    seal_col.set_halign(Gtk.Align.END)
    seal_col.set_valign(Gtk.Align.END)
    seal_col.append(make_sys_genuine_badge())
    learn_link = win._make_win7_link(
        t("sys.learn_more"),
        lambda: win._dispatch_action(("app", "aero7-prefs")),
        wrap=False,
    )
    learn_link.set_halign(Gtk.Align.END)
    seal_col.append(learn_link)
    act_row.append(seal_col)
    pane.append(act_row)


def rebuild_programs_page(win: Any) -> None:
    container = win._page_containers["programs"]
    clear_box(container)
    win._prog_widgets = {}
    t = win.i18n.t

    root = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
    root.set_hexpand(True)
    root.set_vexpand(True)

    sb = win._make_sidebar(
        "programs",
        primary_links=[
            (t("prog.sidebar_updates"), lambda: reload_programs_clicked(win), False),
            (t("prog.sidebar_features"), lambda: win._dispatch_action(("gcc", "applications")), False, "uac"),
            (t("app.default_programs"), lambda: win.navigate("default_programs"), False),
            (t("app.gadgets"), lambda: win._dispatch_action(("app", "gadgets")), False),
        ],
        see_also_links=[
            (t("app.system"), lambda: win.navigate("system")),
            (t("app.personalization"), lambda: win.navigate("personalization")),
        ],
    )
    root.append(sb)

    pane = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
    pane.set_hexpand(True)
    pane.set_vexpand(True)
    root.append(pane)
    container.append(root)

    # Pure-white Win7 header ("Uninstall or change a program")
    hdr_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
    hdr_box.set_margin_start(20)
    hdr_box.set_margin_end(20)
    hdr_box.set_margin_top(14)
    hdr_box.set_margin_bottom(10)

    title = Gtk.Label(label=t("prog.heading_win7"), xalign=0.0)
    title.add_css_class("cp-page-title")
    hdr_box.append(title)

    sub = Gtk.Label(label=t("prog.subtitle_win7"), xalign=0.0)
    sub.add_css_class("cp-page-subtitle")
    sub.set_wrap(True)
    hdr_box.append(sub)
    pane.append(hdr_box)

    # Authentic Full-Width 36px Ice-Blue Win7 Command Bar:
    #   Left: Organize v (always visible) + [Uninstall | Change | Repair] (shown only when selected)
    #   Right: View switcher v + 18px Win7 blue circular '?' help button
    toolbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
    toolbar.add_css_class("cp-sub-toolbar")
    toolbar.add_css_class("cp-win7-cmdbar")
    toolbar.add_css_class("cp-prog-cmdbar")
    pane.append(toolbar)

    btn_org = Gtk.Button(label=f"{t('prog.cmd_organize')} ▾")
    btn_org.add_css_class("cp-win7-cmd-btn")
    btn_org.set_focus_on_click(False)
    btn_org.set_cursor_from_name("pointer")
    btn_org.connect("clicked", lambda b: show_prog_organize_popover(win, b))
    toolbar.append(btn_org)

    sel_actions_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
    sel_actions_box.set_visible(False)

    cmd_sep = Gtk.Box()
    cmd_sep.add_css_class("cp-win7-cmd-sep")
    cmd_sep.set_valign(Gtk.Align.CENTER)
    sel_actions_box.append(cmd_sep)

    for action_id, label_key in (
        ("uninstall", "prog.cmd_uninstall"),
        ("change", "prog.cmd_change"),
        ("repair", "prog.cmd_repair"),
    ):
        cbtn = Gtk.Button(label=t(label_key))
        cbtn.add_css_class("cp-win7-cmd-btn")
        cbtn.set_focus_on_click(False)
        cbtn.set_cursor_from_name("pointer")
        cbtn.set_sensitive(False)
        cbtn.connect("clicked", lambda _b, aid=action_id: on_prog_cmd_action(win, aid))
        sel_actions_box.append(cbtn)
        win._prog_widgets[f"btn_{action_id}"] = cbtn

    toolbar.append(sel_actions_box)
    win._prog_widgets["sel_actions_box"] = sel_actions_box

    spacer = Gtk.Box()
    spacer.set_hexpand(True)
    toolbar.append(spacer)

    # Right-side Win7 Command Bar View Switcher + Blue Circular '?' Help Button
    btn_view = Gtk.Button()
    btn_view.add_css_class("cp-win7-cmd-btn")
    btn_view.add_css_class("cp-prog-view-btn")
    btn_view.set_focus_on_click(False)
    btn_view.set_cursor_from_name("pointer")
    btn_view.set_tooltip_text(t("prog.view_tooltip"))
    view_inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=3)
    view_inner.set_valign(Gtk.Align.CENTER)
    view_inner.append(
        make_color_icon("aero7-view-details", 16, "aero7-bar-icon", fallback="view-list-symbolic")
    )
    view_inner.append(
        make_color_icon("aero7-addr-dropdown", 10, "aero7-bar-icon", fallback="pan-down-symbolic")
    )
    btn_view.set_child(view_inner)
    btn_view.connect("clicked", lambda b: show_prog_view_popover(win, b))
    toolbar.append(btn_view)

    help_btn = win._make_help_button("programs")
    help_btn.set_valign(Gtk.Align.CENTER)
    help_btn.set_margin_start(4)
    help_btn.set_margin_end(2)
    toolbar.append(help_btn)

    # Sunken White Sortable Gtk.ColumnView (5 authentic Win7 columns)
    frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
    frame.add_css_class("cp-pkg-frame")
    frame.add_css_class("cp-win7-sunken-list")
    frame.set_hexpand(True)
    frame.set_vexpand(True)
    pane.append(frame)

    sw = Gtk.ScrolledWindow()
    sw.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
    sw.set_hexpand(True)
    sw.set_vexpand(True)
    frame.append(sw)

    if win._pkg_store is None:
        win._pkg_store = Gio.ListStore.new(PackageItem)
    win._pkg_filter = Gtk.CustomFilter.new(lambda item, *_a: pkg_match_func(win, item))
    filter_model = Gtk.FilterListModel(model=win._pkg_store, filter=win._pkg_filter)

    col_view = Gtk.ColumnView()
    col_view.add_css_class("cp-pkg-view")
    if win._prog_view_density == "compact":
        col_view.add_css_class("density-compact")
    elif win._prog_view_density == "relaxed":
        col_view.add_css_class("density-relaxed")
    col_view.set_show_column_separators(True)
    col_view.set_show_row_separators(False)
    win._prog_widgets["col_view"] = col_view

    # Column 1: Name (16px icon + crisp label, zero modern colored pills)
    f_name = Gtk.SignalListItemFactory()

    def _setup_name(_f: Gtk.SignalListItemFactory, li: Gtk.ListItem) -> None:
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        box.set_valign(Gtk.Align.CENTER)
        ic = make_color_icon("system-software-install", 16, "cp-cat-icon")
        box.append(ic)
        lbl = Gtk.Label(xalign=0.0)
        lbl.set_ellipsize(Pango.EllipsizeMode.END)
        lbl.set_hexpand(True)
        box.append(lbl)
        li.set_child(box)

    def _bind_name(_f: Gtk.SignalListItemFactory, li: Gtk.ListItem) -> None:
        item = li.get_item()
        box = li.get_child()
        if item is None or box is None:
            return
        ic = box.get_first_child()
        lbl = ic.get_next_sibling()
        if lbl is not None:
            lbl.set_text(item.name)

    f_name.connect("setup", _setup_name)
    f_name.connect("bind", _bind_name)
    c_name = Gtk.ColumnViewColumn(title=t("prog.col_name"), factory=f_name)
    c_name.set_fixed_width(280)
    c_name.set_resizable(True)
    c_name.set_sorter(Gtk.CustomSorter.new(cmp_pkg_name))
    col_view.append_column(c_name)

    def _make_text_col(
        title_txt: str,
        attr: str,
        cmp_fn: Callable[..., int],
        fixed_w: int = 0,
        expand: bool = False,
        xalign: float = 0.0,
    ) -> Gtk.ColumnViewColumn:
        fac = Gtk.SignalListItemFactory()

        def _setup(_f: Gtk.SignalListItemFactory, li: Gtk.ListItem) -> None:
            lbl = Gtk.Label(xalign=xalign)
            lbl.set_ellipsize(Pango.EllipsizeMode.END)
            lbl.set_margin_start(4)
            lbl.set_margin_end(4)
            li.set_child(lbl)

        def _bind(_f: Gtk.SignalListItemFactory, li: Gtk.ListItem, a: str = attr) -> None:
            item = li.get_item()
            lbl = li.get_child()
            if item is not None and lbl is not None:
                lbl.set_text(str(getattr(item, a, "")))

        fac.connect("setup", _setup)
        fac.connect("bind", _bind)
        col = Gtk.ColumnViewColumn(title=title_txt, factory=fac)
        if fixed_w > 0:
            col.set_fixed_width(fixed_w)
        if expand:
            col.set_expand(True)
        col.set_resizable(True)
        col.set_sorter(Gtk.CustomSorter.new(cmp_fn))
        return col

    col_view.append_column(_make_text_col(t("prog.col_publisher"), "publisher", cmp_pkg_pub, fixed_w=190))
    col_view.append_column(_make_text_col(t("prog.col_date"), "install_date", cmp_pkg_date, fixed_w=104))
    col_view.append_column(_make_text_col(t("prog.col_size"), "size_str", cmp_pkg_size, fixed_w=88, xalign=1.0))
    col_view.append_column(_make_text_col(t("prog.col_version"), "version", cmp_pkg_ver, expand=True))

    sort_model = Gtk.SortListModel(model=filter_model, sorter=col_view.get_sorter())
    win._pkg_selection = Gtk.SingleSelection(model=sort_model)
    win._pkg_selection.set_autoselect(False)
    win._pkg_selection.set_can_unselect(True)
    win._pkg_selection.set_selected(Gtk.INVALID_LIST_POSITION)
    win._pkg_selection.connect("notify::selected-item", lambda s, p: on_pkg_selected(win, s, p))
    col_view.set_model(win._pkg_selection)
    col_view.sort_by_column(c_name, Gtk.SortType.ASCENDING)
    sw.set_child(col_view)

    # Bottom 66px Flush Ice-Blue Win7 Details Pane @ Win7 125% (1:1 aligned with M12 Explorer)
    details_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
    details_bar.add_css_class("cp-pkg-details-bar")
    details_bar.set_size_request(-1, 66)
    details_bar.set_valign(Gtk.Align.END)
    details_bar.set_vexpand(False)
    details_bar.set_visible(win._prog_show_details_pane)

    d_icon = make_color_icon(
        "aero7-cp-programs",
        40,
        "cp-cat-icon",
        fallback="system-software-install",
    )
    d_icon.set_valign(Gtk.Align.CENTER)
    details_bar.append(d_icon)

    d_text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
    d_text.set_hexpand(True)
    d_text.set_valign(Gtk.Align.CENTER)

    d_row1 = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
    d_top = Gtk.Label(label=t("prog.details_all_title"), xalign=0.0)
    d_top.add_css_class("cp-details-primary")
    d_top.set_ellipsize(Pango.EllipsizeMode.END)
    d_row1.append(d_top)

    d_meta1 = Gtk.Label(label="", xalign=0.0)
    d_meta1.add_css_class("cp-details-meta")
    d_meta1.set_ellipsize(Pango.EllipsizeMode.END)
    d_meta1.set_hexpand(True)
    d_row1.append(d_meta1)
    d_text.append(d_row1)

    d_sub = Gtk.Label(label=t("prog.loading") if not win._pkg_loaded else "", xalign=0.0)
    d_sub.add_css_class("cp-details-sub")
    d_sub.set_ellipsize(Pango.EllipsizeMode.END)
    d_text.append(d_sub)

    details_bar.append(d_text)
    pane.append(details_bar)
    win._prog_widgets["details_bar"] = details_bar
    win._prog_widgets["detail_top"] = d_top
    win._prog_widgets["detail_meta1"] = d_meta1
    win._prog_widgets["detail_sub"] = d_sub

    if win._pkg_loaded:
        update_prog_details_summary(win)


def show_prog_organize_popover(win: Any, btn: Gtk.Button) -> None:
    t = win.i18n.t
    pop = win._make_win32_menu(btn, min_width=196)
    for src_id, label in (
        ("ALL", t("prog.source_all")),
        ("RPM", "RPM"),
        ("Flatpak", "Flatpak"),
    ):
        is_cur = win._pkg_source_filter == src_id
        pop.add_item(
            label,
            lambda s=src_id: set_prog_source_filter(win, s),
            checked=is_cur,
            radio=True,
            bold=is_cur,
        )
    pop.add_separator()

    def _build_layout_sub(sub: Win32MenuPopover) -> None:
        sub.add_item(
            t("prog.cmd_details_pane"),
            lambda: toggle_prog_details_pane(win),
            checked=win._prog_show_details_pane,
        )

    pop.add_submenu(t("prog.cmd_layout"), _build_layout_sub, icon_name="aero7-cmd-layout")
    pop.add_separator()
    pop.add_item(
        t("nav.refresh"),
        lambda: reload_programs_clicked(win),
        icon_name="aero7-addr-refresh",
        shortcut="F5",
    )
    if win._pkg_filter_text:
        pop.add_item(
            t("prog.cmd_clear_filter"),
            lambda: win.search_entry.set_text(""),
            icon_name="aero7-search-clear",
        )
    pop.popup()


def show_prog_view_popover(win: Any, btn: Gtk.Button) -> None:
    t = win.i18n.t
    pop = win._make_win32_menu(btn, min_width=176)
    for mode_id, lbl_key in (
        ("details", "prog.view_details"),
        ("compact", "prog.view_compact"),
        ("relaxed", "prog.view_relaxed"),
    ):
        is_cur = win._prog_view_density == mode_id
        pop.add_item(
            t(lbl_key),
            lambda m=mode_id: set_prog_view_density(win, m),
            checked=is_cur,
            radio=True,
            bold=is_cur,
        )
    pop.add_separator()
    pop.add_item(
        t("prog.cmd_details_pane"),
        lambda: toggle_prog_details_pane(win),
        checked=win._prog_show_details_pane,
    )
    pop.popup()


def set_prog_view_density(win: Any, density: str) -> None:
    win._prog_view_density = density
    cv = win._prog_widgets.get("col_view")
    if cv is not None:
        cv.remove_css_class("density-compact")
        cv.remove_css_class("density-relaxed")
        if density == "compact":
            cv.add_css_class("density-compact")
        elif density == "relaxed":
            cv.add_css_class("density-relaxed")


def toggle_prog_details_pane(win: Any) -> None:
    win._prog_show_details_pane = not win._prog_show_details_pane
    bar = win._prog_widgets.get("details_bar")
    if bar is not None:
        bar.set_visible(win._prog_show_details_pane)


def set_prog_source_filter(win: Any, src_id: str) -> None:
    win._pkg_source_filter = src_id
    apply_program_filter(win)


class Aero7PackageActionDialog(Aero7DialogWindow):
    """
    Windows 7-style live progress & log modal for asynchronous RPM / Flatpak
    uninstall and repair operations invoked from Programs and Features.
    """

    def __init__(
        self,
        parent: Any,
        *,
        action_id: str,
        pkg: PackageItem,
        cmd: list[str],
        on_success: Callable[[], Any] | None = None,
    ) -> None:
        t = parent.i18n.t
        self._t = t
        self._action_id = action_id
        self._pkg = pkg
        self._cmd = list(cmd)
        self._on_success = on_success
        self._proc: subprocess.Popen[str] | None = None
        self._running = True
        self._cancelled = False
        self._pulse_source_id: int = 0

        title_key = "prog.op_uninstall_title" if action_id == "uninstall" else "prog.op_repair_title"
        head_key = "prog.op_uninstall_running" if action_id == "uninstall" else "prog.op_repair_running"

        super().__init__(
            parent,
            title=t(title_key, name=pkg.name),
            icon_name="system-software-install",
            width=486,
            height=336,
            modal=True,
            resizable=True,
            white_client=False,
            close_on_escape=False,
        )
        self.add_css_class("cp-pkg-action-dialog")

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        body.add_css_class("aero7-dialog-body")
        body.add_css_class("gray-bg")
        body.set_vexpand(True)

        hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        ico = make_color_icon("system-software-install", 32, "aero7-app-icon")
        ico.set_valign(Gtk.Align.START)
        hdr.append(ico)

        htxt = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        htxt.set_hexpand(True)
        self._lbl_heading = Gtk.Label(label=t(head_key, name=pkg.name), xalign=0.0)
        self._lbl_heading.add_css_class("aero7-dialog-heading")
        self._lbl_heading.set_wrap(True)
        htxt.append(self._lbl_heading)

        self._lbl_status = Gtk.Label(label=" ".join(self._cmd), xalign=0.0)
        self._lbl_status.add_css_class("aero7-dialog-sub")
        self._lbl_status.set_ellipsize(Pango.EllipsizeMode.END)
        self._lbl_status.set_selectable(True)
        htxt.append(self._lbl_status)
        hdr.append(htxt)
        body.append(hdr)

        self._progress = Gtk.ProgressBar()
        self._progress.add_css_class("aero7-progress-bar")
        self._progress.set_hexpand(True)
        body.append(self._progress)

        log_frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        log_frame.add_css_class("cp-win7-sunken-list")
        log_frame.set_vexpand(True)
        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        sw.set_min_content_height(136)
        sw.set_vexpand(True)
        self._log_view = Gtk.TextView()
        self._log_view.set_editable(False)
        self._log_view.set_cursor_visible(False)
        self._log_view.set_monospace(True)
        self._log_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self._log_view.set_margin_top(4)
        self._log_view.set_margin_bottom(4)
        self._log_view.set_margin_start(6)
        self._log_view.set_margin_end(6)
        self._log_buf = self._log_view.get_buffer()
        sw.set_child(self._log_view)
        log_frame.append(sw)
        body.append(log_frame)
        self.client_box.append(body)

        btns = self.add_footer_buttons(
            [
                (t("reg.dialog_cancel"), self._on_action_btn, False),
            ]
        )
        self._btn_action = btns[0]
        self.connect("close-request", self._on_close_request)

        self._pulse_source_id = GLib.timeout_add(90, self._tick_pulse)
        threading.Thread(target=self._run_worker, name="aero7-cp-pkg-op", daemon=True).start()

    def _tick_pulse(self) -> bool:
        if not self._running:
            self._pulse_source_id = 0
            return False
        self._progress.pulse()
        return True

    def _append_log(self, line: str) -> bool:
        end_iter = self._log_buf.get_end_iter()
        self._log_buf.insert(end_iter, line)
        end_mark = self._log_buf.get_insert()
        self._log_buf.place_cursor(self._log_buf.get_end_iter())
        self._log_view.scroll_mark_onscreen(end_mark)
        return False

    def _on_action_btn(self) -> None:
        if self._running:
            self._cancelled = True
            proc = self._proc
            if proc is not None and proc.poll() is None:
                try:
                    proc.terminate()
                except Exception:
                    pass
            self._lbl_status.set_text(self._t("prog.op_cancelling"))
            return
        self.close()

    def _on_close_request(self, *_args: Any) -> bool:
        if self._running:
            self._on_action_btn()
            return True
        if self._pulse_source_id:
            try:
                GLib.source_remove(self._pulse_source_id)
            except Exception:
                pass
            self._pulse_source_id = 0
        return False

    def _run_worker(self) -> None:
        rc = -1
        err_text = ""
        try:
            proc = subprocess.Popen(
                self._cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
            )
            self._proc = proc
            if proc.stdout is not None:
                for line in proc.stdout:
                    GLib.idle_add(self._append_log, line)
            rc = proc.wait()
        except Exception as exc:
            err_text = str(exc)
            GLib.idle_add(self._append_log, f"{err_text}\n")
        GLib.idle_add(self._on_finished, rc, err_text)

    def _on_finished(self, rc: int, err_text: str) -> bool:
        self._running = False
        if self._pulse_source_id:
            try:
                GLib.source_remove(self._pulse_source_id)
            except Exception:
                pass
            self._pulse_source_id = 0
        t = self._t
        self._btn_action.set_label(t("prog.op_close"))
        self._btn_action.add_css_class("default")
        if self._cancelled:
            self._progress.set_fraction(0.0)
            self._lbl_heading.set_text(t("prog.op_cancelled", name=self._pkg.name))
            self._lbl_status.set_text(t("prog.op_exit_code", code=rc))
        elif rc == 0:
            self._progress.set_fraction(1.0)
            ok_key = "prog.op_uninstall_done" if self._action_id == "uninstall" else "prog.op_repair_done"
            self._lbl_heading.set_text(t(ok_key, name=self._pkg.name))
            self._lbl_status.set_text(t("prog.op_success_sub"))
            if self._on_success is not None:
                try:
                    self._on_success()
                except Exception:
                    pass
        else:
            self._progress.set_fraction(1.0)
            fail_key = "prog.op_uninstall_fail" if self._action_id == "uninstall" else "prog.op_repair_fail"
            self._lbl_heading.set_text(t(fail_key, name=self._pkg.name))
            self._lbl_status.set_text(err_text or t("prog.op_exit_code", code=rc))
        return False


def on_prog_cmd_action(win: Any, action_id: str) -> None:
    if win._pkg_selection is None:
        return
    item = win._pkg_selection.get_selected_item()
    if item is None:
        return
    t = win.i18n.t
    if action_id in ("uninstall", "repair"):
        try:
            cmd = build_uninstall_command(item) if action_id == "uninstall" else build_repair_command(item)
        except ValueError as exc:
            show_aero7_info_dialog(
                win,
                title=t("prog.title"),
                message=str(exc),
                icon_name="dialog-error",
                ok_label=t("reg.dialog_ok"),
            )
            return

        is_uninst = action_id == "uninstall"
        heading = t(
            "prog.confirm_uninstall_heading" if is_uninst else "prog.confirm_repair_heading",
            name=item.name,
        )
        msg = t(
            "prog.confirm_uninstall_msg" if is_uninst else "prog.confirm_repair_msg",
            name=item.name,
            pkg_id=item.pkg_id,
            cmd=" ".join(cmd),
        )

        def _launch_op() -> None:
            dlg = Aero7PackageActionDialog(
                win,
                action_id=action_id,
                pkg=item,
                cmd=cmd,
                on_success=lambda: reload_programs_clicked(win),
            )
            dlg.present()

        show_aero7_confirm_dialog(
            win,
            title=t("prog.title"),
            heading=heading,
            message=msg,
            on_confirm=_launch_op,
            icon_name="dialog-warning" if is_uninst else "dialog-question",
            title_icon="system-software-install",
            confirm_label=t("prog.cmd_uninstall" if is_uninst else "prog.cmd_repair"),
            cancel_label=t("reg.dialog_cancel"),
            default_cancel=is_uninst,
            width=452,
        )
    elif action_id == "change":
        win._show_notice(
            t(
                "prog.notice_change",
                name=item.name,
                ver=item.version,
                pub=item.publisher,
                summary=item.summary or item.source,
            )
        )


def update_prog_details_summary(win: Any) -> None:
    d_top = win._prog_widgets.get("detail_top")
    d_meta1 = win._prog_widgets.get("detail_meta1")
    d_sub = win._prog_widgets.get("detail_sub")
    if d_top is None or d_meta1 is None or d_sub is None or win._pkg_store is None:
        return
    if win._pkg_loading:
        d_top.set_text(win.i18n.t("prog.details_all_title"))
        d_meta1.set_text("")
        d_sub.set_text(win.i18n.t("prog.loading"))
        return
    total_n = win._pkg_store.get_n_items()
    shown_n = win._pkg_selection.get_n_items() if win._pkg_selection is not None else total_n
    if shown_n == total_n:
        total_bytes = sum(int(r.get("size_bytes") or 0) for r in win._pkg_raw_cache)
        count_text = win.i18n.t("prog.count_win7", total=total_n)
    else:
        total_bytes = 0
        if win._pkg_selection is not None:
            for idx in range(shown_n):
                it = win._pkg_selection.get_item(idx)
                if it is not None:
                    total_bytes += int(getattr(it, "size_bytes", 0) or 0)
        count_text = win.i18n.t("prog.count_filtered", shown=shown_n, total=total_n)
    d_top.set_text(win.i18n.t("prog.details_all_title"))
    d_meta1.set_text(win.i18n.t("prog.details_total_size", size=format_bytes(total_bytes)))
    d_sub.set_text(count_text)


def _cmp_ord(a_val: Any, b_val: Any) -> Gtk.Ordering:
    if a_val < b_val:
        return Gtk.Ordering.SMALLER
    if a_val > b_val:
        return Gtk.Ordering.LARGER
    return Gtk.Ordering.EQUAL


def cmp_pkg_name(a: PackageItem, b: PackageItem, *_args: Any) -> Gtk.Ordering:
    return _cmp_ord(a.name.lower(), b.name.lower())


def cmp_pkg_pub(a: PackageItem, b: PackageItem, *_args: Any) -> Gtk.Ordering:
    return _cmp_ord(a.publisher.lower(), b.publisher.lower())


def cmp_pkg_ver(a: PackageItem, b: PackageItem, *_args: Any) -> Gtk.Ordering:
    return _cmp_ord(a.version.lower(), b.version.lower())


def cmp_pkg_date(a: PackageItem, b: PackageItem, *_args: Any) -> Gtk.Ordering:
    return _cmp_ord(a.install_ts, b.install_ts)


def cmp_pkg_size(a: PackageItem, b: PackageItem, *_args: Any) -> Gtk.Ordering:
    return _cmp_ord(a.size_bytes, b.size_bytes)


def cmp_pkg_summary(a: PackageItem, b: PackageItem, *_args: Any) -> Gtk.Ordering:
    return _cmp_ord(a.summary.lower(), b.summary.lower())


def pkg_match_func(win: Any, item: PackageItem, *_args: Any) -> bool:
    if win._pkg_source_filter != "ALL" and item.source != win._pkg_source_filter:
        return False
    q = win._pkg_filter_text.lower()
    if not q:
        return True
    return (
        q in item.name.lower()
        or q in item.publisher.lower()
        or q in item.summary.lower()
        or q in item.version.lower()
    )


def on_prog_inline_filter_changed(win: Any, entry: Gtk.Entry) -> None:
    if win._syncing:
        return
    q = entry.get_text().strip()
    win._pkg_filter_text = q
    if win.current_page == "programs" and win.search_entry.get_text().strip() != q:
        win._syncing = True
        win.search_entry.set_text(q)
        win._syncing = False
        win._update_search_chrome()
    apply_program_filter(win)


def on_prog_source_changed(win: Any, dd: Gtk.DropDown, _pspec: Any) -> None:
    idx = dd.get_selected()
    win._pkg_source_filter = ("ALL", "RPM", "Flatpak")[idx] if idx < 3 else "ALL"
    apply_program_filter(win)


def apply_program_filter(win: Any) -> None:
    if win._pkg_filter is not None:
        win._pkg_filter.changed(Gtk.FilterChange.DIFFERENT)
    update_program_count_label(win)
    if win._pkg_selection is None or win._pkg_selection.get_selected_item() is None:
        update_prog_details_summary(win)


def update_program_count_label(win: Any) -> None:
    lbl = win._prog_widgets.get("count_lbl")
    if lbl is None:
        if win._pkg_selection is None or win._pkg_selection.get_selected_item() is None:
            update_prog_details_summary(win)
        return
    if win._pkg_store is None:
        return
    total = win._pkg_store.get_n_items()
    if win._pkg_loading:
        lbl.set_text(win.i18n.t("prog.loading"))
        return
    shown = win._pkg_selection.get_n_items() if win._pkg_selection is not None else total
    if shown == total:
        lbl.set_text(win.i18n.t("prog.count", total=total))
    else:
        lbl.set_text(win.i18n.t("prog.count_filtered", shown=shown, total=total))


def on_pkg_selected(win: Any, sel: Gtk.SingleSelection, _pspec: Any) -> None:
    d_top = win._prog_widgets.get("detail_top")
    d_meta1 = win._prog_widgets.get("detail_meta1")
    d_sub = win._prog_widgets.get("detail_sub")
    sel_box = win._prog_widgets.get("sel_actions_box")
    item = sel.get_selected_item()
    has_sel = item is not None
    if sel_box is not None:
        sel_box.set_visible(has_sel)
    for k in ("btn_uninstall", "btn_change", "btn_repair"):
        btn = win._prog_widgets.get(k)
        if btn is not None:
            btn.set_sensitive(has_sel)
    if d_top is None or d_sub is None:
        return
    if item is None:
        update_prog_details_summary(win)
        return
    t = win.i18n.t
    d_top.set_text(item.name)
    if d_meta1 is not None:
        d_meta1.set_text(
            f"{t('prog.details_publisher', pub=item.publisher)}    "
            f"{t('prog.details_version', ver=item.version)}    "
            f"{t('prog.details_size', size=item.size_str)}"
        )
    sub_parts = [t("prog.details_date", date=item.install_date)]
    if item.summary:
        sub_parts.append(item.summary)
    d_sub.set_text("  ·  ".join(sub_parts))


def reload_programs_clicked(win: Any) -> None:
    win._pkg_loaded = False
    load_packages_async(win)


def load_packages_async(win: Any) -> None:
    if win._pkg_loading:
        return
    win._pkg_loading = True
    update_program_count_label(win)

    def _worker() -> None:
        raw = collect_packages_raw()
        GLib.idle_add(on_packages_loaded, win, raw)

    threading.Thread(target=_worker, daemon=True).start()


def on_packages_loaded(win: Any, raw: list[dict[str, Any]]) -> bool:
    win._pkg_loading = False
    if getattr(win, "_destroyed", False):
        return False
    win._pkg_loaded = True
    win._pkg_raw_cache = raw
    if win._pkg_store is not None:
        items = [
            PackageItem(
                name=r["name"],
                version=r["version"],
                size_bytes=r["size_bytes"],
                size_str=r["size_str"],
                install_ts=r["install_ts"],
                install_date=r["install_date"],
                summary=r["summary"],
                source=r["source"],
                publisher=r.get("publisher", r["source"]),
                pkg_id=r.get("pkg_id", r["name"]),
            )
            for r in raw
        ]
        win._pkg_store.splice(0, win._pkg_store.get_n_items(), items)
    if win._pkg_selection is not None:
        win._pkg_selection.set_selected(Gtk.INVALID_LIST_POSITION)
    update_program_count_label(win)
    if win._pkg_selection is None or win._pkg_selection.get_selected_item() is None:
        update_prog_details_summary(win)
    return False


def rebuild_network_page(win: Any) -> None:
    container = win._page_containers["network"]
    clear_box(container)
    t = win.i18n.t
    info = collect_network_info()

    adapters = [a for a in info["adapters"] if not a["is_loopback"]]
    if not adapters:
        adapters = info["adapters"]

    def _show_adapter_status(ad_info: dict[str, Any]) -> None:
        open_adapter_status_dialog(
            win,
            ad_info,
            on_changed=lambda: rebuild_network_page(win),
        )

    def _open_primary_adapter_or_gcc() -> None:
        if adapters:
            _show_adapter_status(adapters[0])
        else:
            win._dispatch_action(("gcc", "network"))

    shell, pane = win._make_subpage_shell(
        "network",
        primary_links=[
            (t("net.change_adapter"), _open_primary_adapter_or_gcc, False),
            (t("net.sidebar_sharing"), lambda: win._dispatch_action(("gcc", "privacy")), False),
            (t("sidebar.refresh"), lambda: rebuild_network_page(win), False),
        ],
        see_also_links=[
            (t("app.firewall"), lambda: win.navigate("firewall")),
            (t("app.system"), lambda: win.navigate("system")),
            (t("app.privacy"), lambda: win._dispatch_action(("gcc", "privacy"))),
            (t("app.region"), lambda: win.navigate("region")),
        ],
    )
    pane.set_spacing(4)
    container.append(shell)

    title = Gtk.Label(label=t("net.page_heading"), xalign=0.0)
    title.add_css_class("cp-page-title")
    pane.append(title)

    # Top 1:1 Win7 Compact Horizontal 3-Node Topology (~82px tall, zero card chrome)
    topo_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
    topo_row.add_css_class("cp-win7-net-topology")
    topo_row.set_hexpand(True)

    diag = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
    diag.set_hexpand(True)
    diag.set_margin_start(10)

    def _make_node(icon: str, node_title: str, node_sub: str = "") -> Gtk.Box:
        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        col.set_halign(Gtk.Align.CENTER)
        col.set_valign(Gtk.Align.START)
        col.set_size_request(86, -1)
        ic = make_color_icon(icon, 36, "cp-cat-icon", fallback="preferences-system")
        ic.set_halign(Gtk.Align.CENTER)
        col.append(ic)
        tl = Gtk.Label(label=node_title)
        tl.add_css_class("cp-net-node-title")
        tl.set_halign(Gtk.Align.CENTER)
        tl.set_ellipsize(Pango.EllipsizeMode.END)
        col.append(tl)
        if node_sub:
            sl = Gtk.Label(label=node_sub)
            sl.add_css_class("cp-net-node-sub")
            sl.set_halign(Gtk.Align.CENTER)
            sl.set_ellipsize(Pango.EllipsizeMode.END)
            col.append(sl)
        return col

    diag.append(_make_node("computer", info["hostname"], f"({t('net.this_pc')})"))
    diag.append(make_net_connector(info["has_network"], height=36))
    diag.append(_make_node("network-workgroup", t("net.network"), info["primary_iface"] or t("net.no_net")))
    diag.append(make_net_connector(info["has_internet"], height=36))
    diag.append(
        _make_node(
            "web-browser",
            t("net.internet"),
            "" if info["has_internet"] else t("net.disconnected"),
        )
    )
    topo_row.append(diag)

    map_link = win._make_win7_link(t("net.full_map"), lambda: rebuild_network_page(win), wrap=False)
    map_link.set_valign(Gtk.Align.START)
    map_link.set_margin_start(10)
    map_link.set_margin_top(2)
    topo_row.append(map_link)
    pane.append(topo_row)

    # Middle Section: View your active networks (Compact 2-column rows matching Win7 density)
    conn_link = win._make_win7_link(
        t("net.connect_disconnect"),
        lambda: win._dispatch_action(("gcc", "network")),
        wrap=False,
    )
    pane.append(win._make_section_header(t("net.sec_active_win7"), right_widget=conn_link))

    if not adapters:
        empty = Gtk.Label(label=t("net.no_adapters"), xalign=0.0)
        empty.add_css_class("cp-empty-state")
        empty.set_margin_start(14)
        pane.append(empty)
    else:
        for idx, ad in enumerate(adapters):
            if idx > 0:
                div = Gtk.Box()
                div.add_css_class("cp-win7-divider")
                div.set_margin_start(14)
                div.set_margin_top(2)
                div.set_margin_bottom(2)
                pane.append(div)

            ipv4_s = ", ".join(ad["ipv4"]) if ad["ipv4"] else t("net.none")
            tip_txt = (
                f"{t('net.ipv4')} {ipv4_s}  |  {t('net.mac')} {ad['mac']}  |  "
                + t(
                    "net.traffic_fmt",
                    rx=format_bytes(ad["rx_bytes"]),
                    tx=format_bytes(ad["tx_bytes"]),
                )
            )

            net_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=20)
            net_row.add_css_class("cp-net-active-row")
            net_row.set_margin_start(14)
            net_row.set_margin_top(2)
            net_row.set_margin_bottom(2)
            net_row.set_tooltip_text(tip_txt)

            # Left column: 32px Network Icon + Name + Network Profile link
            left_col = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            left_col.set_size_request(176, -1)
            left_col.set_valign(Gtk.Align.CENTER)
            left_col.append(make_color_icon("network-workgroup", 32, "cp-cat-icon"))

            left_txt = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
            left_txt.set_valign(Gtk.Align.CENTER)
            nt_lbl = Gtk.Label(label=t("net.network") if idx == 0 else ad["name"], xalign=0.0)
            nt_lbl.add_css_class("cp-field-val-strong")
            left_txt.append(nt_lbl)
            sub_txt = t("net.work_network") if ad["is_up"] else f"{t('net.disconnected')} ({ad['operstate']})"
            sub_btn = win._make_win7_link(
                sub_txt,
                lambda a=ad: _show_adapter_status(a),
                wrap=False,
            )
            left_txt.append(sub_btn)
            left_col.append(left_txt)
            net_row.append(left_col)

            # Right column: Compact 2-line Win7 Access type / Connections (+ inline IPv4 readout)
            right_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
            right_col.set_hexpand(True)
            right_col.set_valign(Gtk.Align.CENTER)

            acc_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            ak = Gtk.Label(label=t("net.access_type"), xalign=0.0)
            ak.add_css_class("cp-field-key")
            ak.add_css_class("cp-net-kv-key")
            ak.set_size_request(74, -1)
            acc_row.append(ak)
            access_str = t("net.access_internet") if (ad["is_up"] and info["has_internet"]) else t("net.access_local")
            av = Gtk.Label(label=access_str, xalign=0.0)
            av.add_css_class("cp-field-val")
            acc_row.append(av)
            if ad["ipv4"]:
                ip_hint = Gtk.Label(label=f"  ({ad['ipv4'][0]})", xalign=0.0)
                ip_hint.add_css_class("cp-net-node-sub")
                ip_hint.set_ellipsize(Pango.EllipsizeMode.END)
                acc_row.append(ip_hint)
            right_col.append(acc_row)

            conn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            ck = Gtk.Label(label=t("net.connections"), xalign=0.0)
            ck.add_css_class("cp-field-key")
            ck.add_css_class("cp-net-kv-key")
            ck.set_size_request(74, -1)
            ck.set_valign(Gtk.Align.CENTER)
            conn_row.append(ck)
            conn_val = win._make_win7_link(
                ad["name"],
                lambda a=ad: _show_adapter_status(a),
                icon_name="network-wired",
                wrap=False,
            )
            conn_val.set_valign(Gtk.Align.CENTER)
            conn_row.append(conn_val)
            right_col.append(conn_row)

            net_row.append(right_col)
            pane.append(net_row)

    # Bottom Section: Change your networking settings (4 classic 32px-icon Win7 task rows, zero clipping)
    pane.append(win._make_section_header(t("net.sec_change")))

    def _run_net_troubleshoot() -> None:
        fresh = collect_network_info()
        up_ads = [a for a in fresh["adapters"] if not a["is_loopback"] and a["is_up"]]
        if up_ads:
            first = up_ads[0]
            ip_s = first["ipv4"][0] if first["ipv4"] else first["operstate"]
            win._show_notice(t("net.diag_ok", iface=first["name"], ip=ip_s))
        else:
            win._show_notice(t("net.diag_offline"))

    change_tasks: list[tuple[str, str, str, str, Callable[[], Any]]] = [
        ("aero7-cp-network", "network-wired", t("net.task_setup"), t("net.task_setup_desc"), lambda: win._dispatch_action(("gcc", "network"))),
        ("network-workgroup", "network-workgroup", t("net.task_connect"), t("net.task_connect_desc"), lambda: win._dispatch_action(("gcc", "network"))),
        ("aero7-cp-privacy", "preferences-system", t("net.task_sharing"), t("net.task_sharing_desc"), lambda: win._dispatch_action(("gcc", "privacy"))),
        ("dialog-information", "dialog-information", t("net.task_troubleshoot"), t("net.task_troubleshoot_desc"), _run_net_troubleshoot),
    ]
    for icon_name, fallback, task_title, task_desc, cb in change_tasks:
        trow = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        trow.set_margin_start(14)
        trow.set_margin_top(2)
        trow.set_margin_bottom(2)
        ic = make_color_icon(icon_name, 32, "cp-cat-icon", fallback=fallback)
        ic.set_valign(Gtk.Align.START)
        trow.append(ic)

        tcol = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        tcol.set_hexpand(True)
        tlink = win._make_win7_link(task_title, cb)
        tcol.append(tlink)
        tdesc = Gtk.Label(label=task_desc, xalign=0.0)
        tdesc.add_css_class("cp-page-subtitle")
        tdesc.set_wrap(True)
        tcol.append(tdesc)
        trow.append(tcol)
        pane.append(trow)


def rebuild_power_page(win: Any) -> None:
    container = win._page_containers["power"]
    clear_box(container)
    t = win.i18n.t
    pinfo = collect_power_profiles()
    bl_info = collect_backlight_info()

    if pinfo["active"] == "performance":
        win._power_show_additional = True

    idle_dd_ref: list[Gtk.DropDown] = []
    power_btn_combo_ref: list[Win32ComboBox] = []
    sleep_ac_combo_ref: list[Win32ComboBox] = []
    plan_settings_box_ref: list[Gtk.Box] = []

    def _toggle_plan_settings(force_open: bool = False, focus_target: str = "idle") -> None:
        if force_open:
            win._power_show_plan_settings = True
        else:
            win._power_show_plan_settings = not win._power_show_plan_settings
        if plan_settings_box_ref:
            plan_settings_box_ref[0].set_visible(win._power_show_plan_settings)
        if win._power_show_plan_settings:
            if focus_target == "buttons" and power_btn_combo_ref:
                power_btn_combo_ref[0].button.grab_focus()
            elif focus_target == "sleep" and sleep_ac_combo_ref:
                sleep_ac_combo_ref[0].button.grab_focus()
            elif idle_dd_ref:
                idle_dd_ref[0].grab_focus()

    shell, pane = win._make_subpage_shell(
        "power",
        primary_links=[
            (t("pwr.sidebar_buttons"), lambda: _toggle_plan_settings(force_open=True, focus_target="buttons"), False),
            (t("pwr.sidebar_display"), lambda: _toggle_plan_settings(force_open=True, focus_target="idle"), False),
            (t("pwr.sidebar_sleep"), lambda: _toggle_plan_settings(force_open=True, focus_target="sleep"), False),
            (t("pwr.btn_gnome"), lambda: win._dispatch_action(("gcc", "power")), False),
        ],
        see_also_links=[
            (t("app.personalization"), lambda: win.navigate("personalization")),
            (t("app.users"), lambda: win.navigate("users")),
            (t("app.system"), lambda: win.navigate("system")),
        ],
    )
    pane.set_spacing(6)
    container.append(shell)

    title = Gtk.Label(label=t("pwr.page_heading"), xalign=0.0)
    title.add_css_class("cp-page-title")
    pane.append(title)

    intro = Gtk.Label(label=t("pwr.intro"), xalign=0.0)
    intro.add_css_class("cp-page-subtitle")
    intro.set_wrap(True)
    intro.set_max_width_chars(76)
    pane.append(intro)

    # Win7 Classic Plan Column (aligned preferred plans + collapsible additional plans)
    plan_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    plan_col.set_size_request(448, -1)
    plan_col.set_halign(Gtk.Align.START)
    pane.append(plan_col)

    # Preferred Plans Section (Pure white, inline rule, zero cards)
    plan_col.append(win._make_section_header(t("pwr.sec_plans")))

    group_leader: Gtk.CheckButton | None = None
    plan_radios: list[Gtk.CheckButton] = []

    def _sync_radio_bold() -> None:
        for r in plan_radios:
            if r.get_active():
                r.add_css_class("active-plan-radio")
            else:
                r.remove_css_class("active-plan-radio")

    def _make_plan_row(pid: str, ptitle: str, pdesc: str) -> Gtk.Box:
        nonlocal group_leader
        supported = (not pinfo["available"]) or (pid in pinfo["profiles"])
        is_active = pinfo["active"] == pid

        row_wrap = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        row_wrap.set_margin_start(10)
        row_wrap.set_margin_top(4)
        row_wrap.set_margin_bottom(6)

        top_line = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        radio = Gtk.CheckButton(label=ptitle)
        radio.add_css_class("cp-radio")
        if is_active:
            radio.add_css_class("active-plan-radio")
        if group_leader is None:
            group_leader = radio
        else:
            radio.set_group(group_leader)
        radio.set_active(is_active)
        radio.set_sensitive(pinfo["available"] and supported)
        if not pinfo["available"]:
            radio.set_tooltip_text(t("notice.power_unavailable"))
        radio.set_hexpand(True)
        plan_radios.append(radio)

        def _on_toggled(btn: Gtk.CheckButton, profile_id: str = pid) -> None:
            _sync_radio_bold()
            if win._syncing or not btn.get_active():
                return
            if not pinfo["available"]:
                win._show_notice(t("notice.power_unavailable"))
                return
            apply_power_profile_async(win, profile_id)

        radio.connect("toggled", _on_toggled)
        top_line.append(radio)

        chg_link = win._make_win7_link(
            t("pwr.change_plan"),
            lambda: _toggle_plan_settings(force_open=False),
            wrap=False,
        )
        chg_link.set_valign(Gtk.Align.CENTER)
        top_line.append(chg_link)
        row_wrap.append(top_line)

        desc = Gtk.Label(label=pdesc, xalign=0.0)
        desc.add_css_class("cp-page-subtitle")
        desc.set_wrap(True)
        desc.set_margin_start(22)
        row_wrap.append(desc)
        return row_wrap

    plan_col.append(_make_plan_row("balanced", t("pwr.balanced"), t("pwr.balanced_desc")))
    plan_col.append(_make_plan_row("power-saver", t("pwr.saver"), t("pwr.saver_desc")))

    # Collapsible "Show additional plans" Section (1:1 Win7 inline rule + circular v/^ button)
    add_btn = Gtk.Button(label="⌃" if win._power_show_additional else "⌄")
    add_btn.add_css_class("cp-win7-expand-btn")
    add_btn.set_focus_on_click(False)
    add_btn.set_cursor_from_name("pointer")
    add_btn.set_valign(Gtk.Align.CENTER)

    add_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    add_hdr.add_css_class("cp-section-header")
    add_hdr.set_hexpand(True)

    add_lbl = Gtk.Label(
        label=t("pwr.hide_additional") if win._power_show_additional else t("pwr.show_additional"),
        xalign=0.0,
    )
    add_lbl.add_css_class("cp-section-title")
    add_lbl.set_valign(Gtk.Align.CENTER)
    add_hdr.append(add_lbl)

    add_rule = Gtk.Box()
    add_rule.add_css_class("cp-section-rule")
    add_rule.set_hexpand(True)
    add_rule.set_valign(Gtk.Align.CENTER)
    add_hdr.append(add_rule)
    add_hdr.append(add_btn)
    plan_col.append(add_hdr)

    add_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    add_box.append(_make_plan_row("performance", t("pwr.performance"), t("pwr.performance_desc")))
    add_box.set_visible(win._power_show_additional)
    plan_col.append(add_box)

    def _toggle_additional(_b: Gtk.Button) -> None:
        win._power_show_additional = not win._power_show_additional
        add_box.set_visible(win._power_show_additional)
        add_btn.set_label("⌃" if win._power_show_additional else "⌄")
        add_lbl.set_text(
            t("pwr.hide_additional") if win._power_show_additional else t("pwr.show_additional")
        )

    add_btn.connect("clicked", _toggle_additional)

    # Collapsible "Change plan settings" Display & Brightness Drawer (collapsed by default for 1:1 Win7 parity)
    plan_settings_wrap = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    plan_settings_wrap.set_margin_top(10)
    plan_settings_wrap.set_visible(win._power_show_plan_settings)
    plan_settings_box_ref.append(plan_settings_wrap)

    hide_link = win._make_win7_link(
        t("pwr.hide_plan_settings"),
        lambda: _toggle_plan_settings(force_open=False),
        wrap=False,
    )
    plan_settings_wrap.append(
        win._make_section_header(t("pwr.plan_settings_hdr"), right_widget=hide_link)
    )

    disp_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    disp_box.set_margin_start(12)
    disp_box.set_margin_top(2)

    idle_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
    dlbl = Gtk.Label(label=t("pwr.idle_label"), xalign=0.0)
    dlbl.add_css_class("cp-field-key")
    dlbl.set_size_request(198, -1)
    idle_row.append(dlbl)

    labels = [t(k) for (_sec, k) in IDLE_DELAY_OPTIONS]
    dd = Gtk.DropDown.new_from_strings(labels)
    dd.add_css_class("cp-dropdown")
    idle_dd_ref.append(dd)

    cur_idle = 300
    if win.session_gsettings is not None:
        try:
            cur_idle = int(win.session_gsettings.get_uint("idle-delay"))
        except Exception:
            pass
    else:
        dd.set_sensitive(False)

    sel_idx = 2
    for i, (sec, _k) in enumerate(IDLE_DELAY_OPTIONS):
        if sec == cur_idle:
            sel_idx = i
            break
    dd.set_selected(sel_idx)

    def _on_idle_changed(drop: Gtk.DropDown, _pspec: Any) -> None:
        if win._syncing or win.session_gsettings is None:
            return
        idx = drop.get_selected()
        if 0 <= idx < len(IDLE_DELAY_OPTIONS):
            sec = IDLE_DELAY_OPTIONS[idx][0]
            try:
                win.session_gsettings.set_uint("idle-delay", sec)
            except Exception:
                pass

    dd.connect("notify::selected", _on_idle_changed)
    idle_row.append(dd)
    disp_box.append(idle_row)

    # Native Win32ComboBox Sleep Timeouts (AC / Battery) & Power Button Action (gsd-power GSettings)
    power_gs = getattr(win, "power_gsettings", None)
    if power_gs is None:
        power_gs = load_gnome_power_gsettings()
        win.power_gsettings = power_gs
    gsd_power = read_power_sleep_and_button_settings(power_gs)

    sleep_items = [(oid, t(lbl_key)) for oid, _sec, lbl_key in SLEEP_TIMEOUT_OPTIONS]

    def _make_sleep_combo_row(label_key: str, target_kind: str, selected_id: str) -> Win32ComboBox:
        srow = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        slbl = Gtk.Label(label=t(label_key), xalign=0.0)
        slbl.add_css_class("cp-field-key")
        slbl.set_size_request(198, -1)
        srow.append(slbl)

        def _on_sleep_changed(opt_id: str, _lbl: str, tgt: str = target_kind) -> None:
            if win._syncing:
                return
            try:
                sec = int(opt_id)
            except (TypeError, ValueError):
                return
            write_power_sleep_setting(power_gs, tgt, sec)

        combo = Win32ComboBox(
            sleep_items,
            selected_id=selected_id,
            on_changed=_on_sleep_changed,
            min_width=158,
            extra_class="cp-win32-power-combo",
        )
        combo.set_sensitive(bool(gsd_power["available"]))
        srow.append(combo)
        disp_box.append(srow)
        return combo

    sleep_ac_combo = _make_sleep_combo_row("pwr.sleep_ac_label", "ac", gsd_power["ac_option_id"])
    sleep_ac_combo_ref.append(sleep_ac_combo)
    _make_sleep_combo_row("pwr.sleep_bat_label", "battery", gsd_power["battery_option_id"])

    pbtn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
    pbtn_lbl = Gtk.Label(label=t("pwr.power_btn_label"), xalign=0.0)
    pbtn_lbl.add_css_class("cp-field-key")
    pbtn_lbl.set_size_request(198, -1)
    pbtn_row.append(pbtn_lbl)

    pbtn_items = [(aid, t(lbl_key)) for aid, lbl_key in POWER_BUTTON_ACTIONS]

    def _on_power_btn_changed(act_id: str, _lbl: str) -> None:
        if win._syncing:
            return
        write_power_button_action(power_gs, act_id)

    pbtn_combo = Win32ComboBox(
        pbtn_items,
        selected_id=gsd_power["power_button_action"],
        on_changed=_on_power_btn_changed,
        min_width=158,
        extra_class="cp-win32-power-combo",
    )
    pbtn_combo.set_sensitive(bool(gsd_power["available"]))
    power_btn_combo_ref.append(pbtn_combo)
    pbtn_row.append(pbtn_combo)
    disp_box.append(pbtn_row)

    # Compact Win7 Screen Brightness Bar (uses frozen .aero7-win7-scale)
    br_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
    br_lbl = Gtk.Label(label=t("pwr.brightness_label"), xalign=0.0)
    br_lbl.add_css_class("cp-field-key")
    br_lbl.set_size_request(198, -1)
    br_row.append(br_lbl)

    br_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 5.0, 100.0, 5.0)
    br_scale.add_css_class("aero7-win7-scale")
    br_scale.set_draw_value(False)
    br_scale.set_size_request(156, -1)
    br_scale.set_value(float(bl_info["pct"]))
    br_scale.set_sensitive(bool(bl_info["available"] and bl_info["writable"]))
    br_row.append(br_scale)

    br_val_lbl = Gtk.Label(
        label=f"{bl_info['pct']}%" if bl_info["available"] else t("pwr.brightness_na"),
        xalign=0.0,
    )
    br_val_lbl.add_css_class("cp-page-subtitle")
    br_row.append(br_val_lbl)

    def _on_brightness_changed(sc: Gtk.Scale) -> None:
        val = int(round(sc.get_value()))
        br_val_lbl.set_text(f"{val}%")
        if bl_info["available"] and bl_info["writable"]:
            set_backlight_percent_async(bl_info, val)

    br_scale.connect("value-changed", _on_brightness_changed)
    disp_box.append(br_row)

    adv_link = win._make_win7_link(
        t("pwr.btn_gnome"),
        lambda: win._dispatch_action(("gcc", "power")),
    )
    adv_link.set_margin_top(2)
    disp_box.append(adv_link)

    plan_settings_wrap.append(disp_box)
    plan_col.append(plan_settings_wrap)


def apply_power_profile_async(win: Any, profile_id: str) -> None:
    exe = shutil.which("powerprofilesctl")
    if not exe:
        return

    def _run() -> None:
        try:
            subprocess.run([exe, "set", profile_id], timeout=4, check=False)
        except Exception:
            pass

    threading.Thread(target=_run, daemon=True).start()


def format_region_samples(win: Any, now: datetime.datetime) -> dict[str, str]:
    lang = win.i18n.lang
    if lang in ("zh-CN", "zh-TW"):
        wk = ("星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日")[now.weekday()]
        return {
            "short_date_pat": "yyyy/M/d",
            "long_date_pat": "yyyy'年'M'月'd'日'",
            "short_time_pat": "H:mm",
            "long_time_pat": "H:mm:ss",
            "short_date": f"{now.year}/{now.month}/{now.day}",
            "long_date": f"{now.year}年{now.month}月{now.day}日 {wk}",
            "short_time": f"{now.hour}:{now.minute:02d}",
            "long_time": f"{now.hour}:{now.minute:02d}:{now.second:02d}",
            "first_day": win.i18n.t("reg.first_day_sun"),
        }
    if lang == "ja":
        wk = ("月", "火", "水", "木", "金", "土", "日")[now.weekday()]
        return {
            "short_date_pat": "yyyy/MM/dd",
            "long_date_pat": "yyyy'年'M'月'd'日'",
            "short_time_pat": "H:mm",
            "long_time_pat": "H:mm:ss",
            "short_date": now.strftime("%Y/%m/%d"),
            "long_date": f"{now.year}年{now.month}月{now.day}日 ({wk})",
            "short_time": f"{now.hour}:{now.minute:02d}",
            "long_time": f"{now.hour}:{now.minute:02d}:{now.second:02d}",
            "first_day": win.i18n.t("reg.first_day_sun"),
        }
    if lang == "ko":
        wk = ("월요일", "화요일", "수요일", "목요일", "금요일", "토요일", "일요일")[now.weekday()]
        return {
            "short_date_pat": "yyyy-MM-dd",
            "long_date_pat": "yyyy'년' M'월' d'일' dddd",
            "short_time_pat": "HH:mm",
            "long_time_pat": "HH:mm:ss",
            "short_date": now.strftime("%Y-%m-%d"),
            "long_date": f"{now.year}년 {now.month}월 {now.day}일 {wk}",
            "short_time": now.strftime("%H:%M"),
            "long_time": now.strftime("%H:%M:%S"),
            "first_day": win.i18n.t("reg.first_day_sun"),
        }
    return {
        "short_date_pat": "M/d/yyyy",
        "long_date_pat": "dddd, MMMM d, yyyy",
        "short_time_pat": "HH:mm",
        "long_time_pat": "HH:mm:ss",
        "short_date": f"{now.month}/{now.day}/{now.year}",
        "long_date": now.strftime("%A, %B %d, %Y"),
        "short_time": now.strftime("%H:%M"),
        "long_time": now.strftime("%H:%M:%S"),
        "first_day": win.i18n.t("reg.first_day_sun"),
    }


def rebuild_region_page(win: Any) -> None:
    container = win._page_containers["region"]
    clear_box(container)
    win._reg_widgets = {}
    win._clock_preview_labels = {}
    t = win.i18n.t
    rinfo = collect_region_info()
    has_gs = win.gsettings is not None

    nb_ref: list[Gtk.Notebook] = []

    def _select_tab(idx: int) -> None:
        win._region_active_tab = idx
        if nb_ref:
            nb_ref[0].set_current_page(idx)

    shell, pane = win._make_subpage_shell(
        "region",
        primary_links=[
            (t("app.region"), lambda: win.open_region_properties_dialog(0), True),
            (t("reg.sidebar_formats"), lambda: win.open_region_properties_dialog(0), False),
            (t("reg.sidebar_lang"), lambda: win.open_region_properties_dialog(2), False),
            (t("reg.btn_datetime"), lambda: win._dispatch_action(("gcc", "datetime")), False),
        ],
        see_also_links=[
            (t("app.personalization"), lambda: win.navigate("personalization")),
            (t("app.system"), lambda: win.navigate("system")),
            (t("reg.btn_region"), lambda: win._dispatch_action(("gcc", "region"))),
        ],
    )
    pane.set_spacing(8)
    container.append(shell)

    hdr_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
    hdr_row.set_margin_end(26)
    title = Gtk.Label(label=t("app.region"), xalign=0.0)
    title.add_css_class("cp-page-title")
    title.set_hexpand(True)
    hdr_row.append(title)

    btn_classic = Gtk.Button(label=t("reg.open_classic_dialog"))
    btn_classic.add_css_class("aero7-win7-btn")
    btn_classic.add_css_class("primary")
    btn_classic.connect("clicked", lambda _b: win.open_region_properties_dialog(win._region_active_tab))
    hdr_row.append(btn_classic)
    pane.append(hdr_row)

    lang_labels = [
        t("reg.lang_auto"),
        "English",
        "简体中文",
        "繁體中文（台灣）",
        "日本語",
        "한국어",
    ]

    def _make_lang_dropdown(gs_key: str) -> Gtk.DropDown:
        dd = Gtk.DropDown.new_from_strings(lang_labels)
        dd.add_css_class("cp-dropdown")
        dd.set_sensitive(has_gs)
        cur_code = "auto"
        if win.gsettings is not None:
            try:
                cur_code = win.gsettings.get_string(gs_key) or "auto"
            except Exception:
                pass
        idx = LANG_CODES.index(cur_code) if cur_code in LANG_CODES else 0
        dd.set_selected(idx)

        def _on_lang_dd(drop: Gtk.DropDown, _pspec: Any, key: str = gs_key) -> None:
            if win._syncing or win.gsettings is None:
                return
            sel = drop.get_selected()
            if 0 <= sel < len(LANG_CODES):
                new_code = LANG_CODES[sel]
                try:
                    if win.gsettings.get_string(key) != new_code:
                        win.gsettings.set_string(key, new_code)
                except Exception:
                    pass

        dd.connect("notify::selected", _on_lang_dd)
        return dd

    # Compact Classic Win32 4-Tab Property Sheet (Formats / Location / Keyboards & Languages / Administrative)
    sheet_wrap = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    sheet_wrap.set_size_request(464, -1)
    sheet_wrap.set_halign(Gtk.Align.START)
    pane.append(sheet_wrap)

    nb = Gtk.Notebook()
    nb.add_css_class("aero7-tabs")
    nb.set_hexpand(True)
    nb_ref.append(nb)

    # ---- Tab 0: Formats ----
    tab_fmt = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    tab_fmt.add_css_class("cp-win7-tab-sheet")

    fmt_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
    fmt_lbl = Gtk.Label(label=t("reg.format_label"), xalign=0.0)
    fmt_lbl.add_css_class("cp-field-key")
    fmt_lbl.set_size_request(120, -1)
    fmt_row.append(fmt_lbl)
    dd_fmt = _make_lang_dropdown("theme-language")
    dd_fmt.set_hexpand(True)
    fmt_row.append(dd_fmt)
    tab_fmt.append(fmt_row)

    now = datetime.datetime.now()
    samples = format_region_samples(win, now)

    tab_fmt.append(win._make_section_header(t("reg.sec_dt_formats")))
    pat_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
    pat_box.set_margin_start(8)
    pat_box.append(win._make_kv_row(t("reg.short_date"), samples["short_date_pat"], key_width=120))
    pat_box.append(win._make_kv_row(t("reg.long_date"), samples["long_date_pat"], key_width=120))
    pat_box.append(win._make_kv_row(t("reg.short_time"), samples["short_time_pat"], key_width=120))
    pat_box.append(win._make_kv_row(t("reg.long_time"), samples["long_time_pat"], key_width=120))
    pat_box.append(win._make_kv_row(t("reg.first_day"), samples["first_day"], key_width=120))
    tab_fmt.append(pat_box)

    ex_outer, ex_body = win._make_groupbox(t("reg.sec_examples"))
    ex_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
    ex_left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
    ex_left.set_hexpand(True)

    for key_id, lbl_key in (
        ("short_date", "reg.short_date"),
        ("long_date", "reg.long_date"),
        ("short_time", "reg.short_time"),
        ("long_time", "reg.long_time"),
    ):
        r = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        kl = Gtk.Label(label=t(lbl_key), xalign=0.0)
        kl.add_css_class("cp-field-key")
        kl.set_size_request(104, -1)
        r.append(kl)
        vl = Gtk.Label(label=samples[key_id], xalign=0.0)
        vl.add_css_class("cp-field-val")
        vl.set_selectable(True)
        r.append(vl)
        ex_left.append(r)
        win._clock_preview_labels[key_id] = vl

    win._clock_date_lbl = win._clock_preview_labels["long_date"]
    win._clock_time_lbl = win._clock_preview_labels["long_time"]
    ex_row.append(ex_left)

    win._clock_da = make_analog_clock_widget(size=72)
    ex_row.append(win._clock_da)
    ex_body.append(ex_row)
    tab_fmt.append(ex_outer)

    fmt_act = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    fmt_act.set_halign(Gtk.Align.END)
    btn_add = Gtk.Button(label=t("reg.btn_additional"))
    btn_add.add_css_class("aero7-win7-btn")
    btn_add.connect("clicked", lambda _b: win.open_region_properties_dialog(0))
    fmt_act.append(btn_add)
    tab_fmt.append(fmt_act)

    nb.append_page(tab_fmt, Gtk.Label(label=t("reg.tab_formats")))

    # ---- Tab 1: Location ----
    tab_loc = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    tab_loc.add_css_class("cp-win7-tab-sheet")

    loc_hint = Gtk.Label(label=t("reg.location_hint"), xalign=0.0)
    loc_hint.add_css_class("cp-page-subtitle")
    loc_hint.set_wrap(True)
    tab_loc.append(loc_hint)

    loc_outer, loc_body = win._make_groupbox(t("reg.sec_location"))
    loc_body.append(win._make_kv_row(t("reg.timezone"), rinfo["timezone"], strong=True, key_width=156))
    loc_body.append(
        win._make_kv_row(
            t("reg.ntp"),
            t("reg.ntp_on") if rinfo["ntp_synced"] else t("reg.ntp_off"),
            key_width=156,
        )
    )
    sys_locale = os.environ.get("LC_ALL") or os.environ.get("LANG") or "en_US.UTF-8"
    loc_body.append(win._make_kv_row(t("reg.sys_locale"), sys_locale, key_width=156))
    tab_loc.append(loc_outer)

    loc_act = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    loc_act.set_halign(Gtk.Align.END)
    btn_loc_dt = Gtk.Button(label=t("reg.btn_datetime"))
    btn_loc_dt.add_css_class("aero7-win7-btn")
    btn_loc_dt.connect("clicked", lambda _b: win._dispatch_action(("gcc", "datetime")))
    loc_act.append(btn_loc_dt)
    tab_loc.append(loc_act)

    nb.append_page(tab_loc, Gtk.Label(label=t("reg.tab_location")))

    # ---- Tab 2: Keyboards and Languages ----
    tab_kb = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    tab_kb.add_css_class("cp-win7-tab-sheet")

    kb_outer, kb_body = win._make_groupbox(t("reg.sec_keyboards"))
    kb_hint = Gtk.Label(label=t("reg.keyboards_hint"), xalign=0.0)
    kb_hint.add_css_class("cp-page-subtitle")
    kb_hint.set_wrap(True)
    kb_body.append(kb_hint)
    kb_btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
    kb_btn_row.set_halign(Gtk.Align.START)
    btn_kb = Gtk.Button(label=t("reg.btn_keyboards"))
    btn_kb.add_css_class("aero7-win7-btn")
    btn_kb.connect("clicked", lambda _b: win._dispatch_action(("gcc", "keyboard")))
    kb_btn_row.append(btn_kb)
    kb_body.append(kb_btn_row)
    tab_kb.append(kb_outer)

    dl_outer, dl_body = win._make_groupbox(t("reg.sec_display_lang"))
    for gs_key, label_key in (
        ("theme-language", "reg.theme_lang"),
        ("plugin-language", "reg.plugin_lang"),
    ):
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        kl = Gtk.Label(label=t(label_key), xalign=0.0)
        kl.add_css_class("cp-field-key")
        kl.set_size_request(156, -1)
        row.append(kl)
        dd = _make_lang_dropdown(gs_key)
        dd.set_hexpand(True)
        row.append(dd)
        dl_body.append(row)
        win._reg_widgets[gs_key] = dd

    dl_hint = Gtk.Label(label=t("reg.lang_hint"), xalign=0.0)
    dl_hint.add_css_class("cp-page-subtitle")
    dl_hint.set_wrap(True)
    dl_body.append(dl_hint)
    tab_kb.append(dl_outer)

    nb.append_page(tab_kb, Gtk.Label(label=t("reg.tab_keyboards")))

    # ---- Tab 3: Administrative ----
    tab_adm = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    tab_adm.add_css_class("cp-win7-tab-sheet")

    w_outer, w_body = win._make_groupbox(t("reg.sec_welcome"))
    w_hint = Gtk.Label(label=t("reg.welcome_hint"), xalign=0.0)
    w_hint.add_css_class("cp-page-subtitle")
    w_hint.set_wrap(True)
    w_body.append(w_hint)
    w_body.append(win._make_kv_row(t("reg.theme_lang"), win.i18n.lang, strong=True, key_width=156))
    w_body.append(win._make_kv_row(t("reg.sys_locale"), sys_locale, key_width=156))
    tab_adm.append(w_outer)

    nu_outer, nu_body = win._make_groupbox(t("reg.sec_non_unicode"))
    nu_body.append(
        win._make_kv_row(
            t("reg.encoding_label"),
            sys.getdefaultencoding().upper(),
            key_width=156,
        )
    )
    nu_btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
    nu_btn_row.set_halign(Gtk.Align.START)
    btn_rg = Gtk.Button(label=t("reg.btn_region"))
    btn_rg.add_css_class("aero7-win7-btn")
    btn_rg.connect("clicked", lambda _b: win._dispatch_action(("gcc", "region")))
    nu_btn_row.append(btn_rg)
    nu_body.append(nu_btn_row)
    tab_adm.append(nu_outer)

    nb.append_page(tab_adm, Gtk.Label(label=t("reg.tab_admin")))

    nb.set_current_page(max(0, min(3, win._region_active_tab)))

    def _on_switch_page(_nb: Gtk.Notebook, _page: Gtk.Widget, page_num: int) -> None:
        win._region_active_tab = int(page_num)

    nb.connect("switch-page", _on_switch_page)
    sheet_wrap.append(nb)

    # Compact bottom dialog action links matching classic Win7 Region & Language
    foot_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    foot_row.set_halign(Gtk.Align.END)
    btn_dt = Gtk.Button(label=t("reg.btn_datetime"))
    btn_dt.add_css_class("aero7-win7-btn")
    btn_dt.connect("clicked", lambda _b: win._dispatch_action(("gcc", "datetime")))
    foot_row.append(btn_dt)

    btn_rg2 = Gtk.Button(label=t("reg.btn_region"))
    btn_rg2.add_css_class("aero7-win7-btn")
    btn_rg2.connect("clicked", lambda _b: win._dispatch_action(("gcc", "region")))
    foot_row.append(btn_rg2)
    sheet_wrap.append(foot_row)

    tick_clock(win)


def tick_clock(win: Any) -> bool:
    now = datetime.datetime.now()
    if win._clock_preview_labels:
        samples = format_region_samples(win, now)
        for k, lbl in win._clock_preview_labels.items():
            if k in samples:
                lbl.set_text(samples[k])
    else:
        if win._clock_time_lbl is not None:
            win._clock_time_lbl.set_text(now.strftime("%H:%M:%S"))
        if win._clock_date_lbl is not None:
            win._clock_date_lbl.set_text(now.strftime("%Y-%m-%d  (%A)"))
    if win._clock_da is not None:
        win._clock_da.queue_draw()
    return True


def ensure_clock_timer(win: Any, active: bool) -> None:
    if active:
        if not win._clock_timer_id:
            win._clock_timer_id = GLib.timeout_add_seconds(1, tick_clock, win)
    else:
        if win._clock_timer_id:
            GLib.source_remove(win._clock_timer_id)
            win._clock_timer_id = 0


def rebuild_firewall_page(win: Any) -> None:
    """Authentic Windows 7 Windows Firewall Control Panel page backed by live `firewalld`."""
    container = win._page_containers["firewall"]
    clear_box(container)
    t = win.i18n.t
    fw = query_firewalld_status()
    is_on = bool(fw.get("active"))
    state = str(fw.get("state") or "unavailable")
    default_zone = str(fw.get("default_zone") or "public")

    def _on_fw_changed() -> None:
        if getattr(win, "current_page", "") == "firewall":
            rebuild_firewall_page(win)

    shell, pane = win._make_subpage_shell(
        "firewall",
        primary_links=[
            (
                t("fw.sidebar.allow_apps"),
                lambda: open_firewall_apps_dialog(win, status=fw, on_changed=_on_fw_changed),
                False,
                "uac",
            ),
            (
                t("fw.sidebar.toggle"),
                lambda: open_firewall_toggle_dialog(win, status=fw, on_changed=_on_fw_changed),
                False,
                "uac",
            ),
            (t("fw.sidebar.refresh"), lambda: rebuild_firewall_page(win), False),
        ],
        see_also_links=[
            (t("app.system"), lambda: win.navigate("system")),
            (t("app.network"), lambda: win.navigate("network")),
            (t("app.devmgmt"), lambda: open_device_manager_dialog(win)),
        ],
    )
    pane.set_spacing(6)
    container.append(shell)

    heading = Gtk.Label(label=t("fw.heading"), xalign=0.0)
    heading.add_css_class("cp-page-title")
    heading.set_wrap(True)
    pane.append(heading)

    sub = Gtk.Label(label=t("fw.subtitle"), xalign=0.0)
    sub.add_css_class("cp-page-subtitle")
    sub.set_wrap(True)
    pane.append(sub)

    if fw.get("read_only") or state == "unavailable":
        notice = Gtk.Label(label=t("fw.readonly_notice"), xalign=0.0)
        notice.add_css_class("cp-notice-bar")
        notice.set_wrap(True)
        pane.append(notice)

    def _build_shield_card(
        title_text: str,
        connected: bool,
        zone_name: str,
        ifaces: list[str],
    ) -> Gtk.Box:
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        card.add_css_class("cp-fw-card")

        hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        hdr.add_css_class("cp-fw-card-header-on" if is_on else "cp-fw-card-header-off")
        hdr.append(make_firewall_shield_icon(is_on, size=24))
        tl = Gtk.Label(label=title_text, xalign=0.0)
        tl.set_hexpand(True)
        hdr.append(tl)
        conn_lbl = Gtk.Label(label=t("fw.connected") if connected else t("fw.not_connected"))
        hdr.append(conn_lbl)
        card.append(hdr)

        body = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        body.add_css_class("cp-fw-card-body")
        body.append(make_firewall_shield_icon(is_on, size=36))

        kv_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        kv_col.set_hexpand(True)

        if state == "running":
            st_str = t("fw.state_on")
        elif state == "not running":
            st_str = t("fw.state_off")
        else:
            st_str = t("fw.state_unavailable")

        st_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        sk = Gtk.Label(label=t("fw.state_label"), xalign=0.0)
        sk.add_css_class("cp-field-key")
        sk.set_size_request(180, -1)
        sv = Gtk.Label(label=st_str, xalign=0.0)
        sv.add_css_class("cp-fw-status-on" if is_on else "cp-fw-status-off")
        st_row.append(sk)
        st_row.append(sv)
        kv_col.append(st_row)

        kv_col.append(
            win._make_kv_row(
                t("fw.incoming_label"),
                t("fw.incoming_block") if is_on else t("fw.incoming_open"),
                key_width=180,
            )
        )
        kv_col.append(
            win._make_kv_row(
                t("fw.zone_label"),
                t("fw.zone_active_fmt", zone=zone_name or default_zone or t("fw.none")),
                key_width=180,
            )
        )
        kv_col.append(
            win._make_kv_row(
                t("fw.ifaces_label"),
                ", ".join(ifaces) if ifaces else t("fw.none"),
                key_width=180,
            )
        )
        body.append(kv_col)
        card.append(body)
        return card

    priv_ifaces = list(fw.get("private_interfaces") or [])
    pub_ifaces = list(fw.get("public_interfaces") or [])
    priv_zone = next(
        (z for z in (fw.get("active_zones") or {}) if z in ("home", "work", "internal", "trusted", "FedoraWorkstation")),
        "home",
    )
    pub_zone = next(
        (z for z in (fw.get("active_zones") or {}) if z not in ("home", "work", "internal", "trusted", "FedoraWorkstation")),
        default_zone or "public",
    )

    pane.append(_build_shield_card(t("fw.card.private"), bool(fw.get("private_connected")), priv_zone, priv_ifaces))
    pane.append(_build_shield_card(t("fw.card.public"), bool(fw.get("public_connected")), pub_zone, pub_ifaces))

    # Active Allowed Services & Ports Summary
    pane.append(win._make_section_header(t("fw.sec_allowed")))
    summary_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    summary_box.set_margin_start(14)
    summary_box.set_margin_top(4)

    services = list(fw.get("services") or [])
    ports = list(fw.get("ports") or [])

    summary_box.append(
        win._make_kv_row(
            t("fw.services_count", n=len(services)),
            ", ".join(services) if services else t("fw.none"),
            key_width=190,
        )
    )
    summary_box.append(
        win._make_kv_row(
            t("fw.ports_count", n=len(ports)),
            ", ".join(ports) if ports else t("fw.none"),
            key_width=190,
        )
    )

    act_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
    act_row.set_margin_top(4)
    act_row.append(
        win._make_win7_link(
            t("fw.sidebar.allow_apps"),
            lambda: open_firewall_apps_dialog(win, status=fw, on_changed=_on_fw_changed),
            uac=True,
            wrap=False,
        )
    )
    act_row.append(
        win._make_win7_link(
            t("fw.sidebar.toggle"),
            lambda: open_firewall_toggle_dialog(win, status=fw, on_changed=_on_fw_changed),
            uac=True,
            wrap=False,
        )
    )
    summary_box.append(act_row)
    pane.append(summary_box)
