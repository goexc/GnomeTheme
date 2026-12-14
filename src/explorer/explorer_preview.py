#!/usr/bin/env python3
"""
Aero7 Explorer - Bottom Details Pane, Status Bar & 16KB-Capped Live Preview Pane

Extracted from aero7_explorer.py to isolate metadata inspection, async directory
item counting, status bar summaries, and image/video/text live previews.
"""

from __future__ import annotations

import os
import shutil
import stat
import sys
from pathlib import Path
from typing import Any, Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gio", "2.0")

from gi.repository import Gdk, GLib, Gtk, Pango  # noqa: E402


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


_bootstrap_common_path()

import fs_backend as fs  # noqa: E402
from aero7_window import make_color_icon  # noqa: E402
from thumbnailer import classify_media_kind  # noqa: E402

PREVIEW_TEXT_BYTE_CAP = 16384
PREVIEW_TEXT_CHAR_CAP = 4000


def build_details_and_status_panes(win: Any) -> None:
    """Build Win7 bottom ice-blue Details Pane (with top drag resize grip) and Status Bar."""
    win.details_pane = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
    win.details_pane.add_css_class("aero7-details-pane")
    win.details_pane.set_vexpand(False)
    win.details_pane.set_vexpand_set(True)
    win.details_pane.set_valign(Gtk.Align.END)
    win.details_pane.set_size_request(-1, win._details_height)
    win.client_frame.append(win.details_pane)

    win.details_grip = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
    win.details_grip.add_css_class("aero7-details-grip")
    win.details_grip.set_size_request(-1, 4)
    win.details_grip.set_hexpand(True)
    win.details_grip.set_cursor_from_name("ns-resize")
    grip_drag = Gtk.GestureDrag()
    grip_drag.set_button(1)
    grip_drag.connect("drag-begin", lambda g, x, y: on_details_grip_begin(win, g, x, y))
    grip_drag.connect("drag-update", lambda g, ox, oy: on_details_grip_update(win, g, ox, oy))
    win.details_grip.add_controller(grip_drag)
    grip_dbl = Gtk.GestureClick()
    grip_dbl.set_button(1)
    grip_dbl.connect("pressed", lambda g, n, x, y: on_details_grip_click(win, g, n, x, y))
    win.details_grip.add_controller(grip_dbl)
    win.details_pane.append(win.details_grip)

    win.details_inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
    win.details_inner.add_css_class("aero7-details-inner")
    win.details_inner.set_hexpand(True)
    win.details_inner.set_vexpand(True)
    win.details_inner.set_valign(Gtk.Align.CENTER)
    win.details_pane.append(win.details_inner)

    win.details_icon_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
    win.details_icon_box.set_valign(Gtk.Align.CENTER)
    win.details_inner.append(win.details_icon_box)

    win.details_meta_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=24)
    win.details_meta_box.set_hexpand(True)
    win.details_meta_box.set_valign(Gtk.Align.CENTER)
    win.details_inner.append(win.details_meta_box)

    win.status_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
    win.status_bar.add_css_class("aero7-status-bar")
    win.status_bar.set_valign(Gtk.Align.END)
    win.status_bar.set_visible(win.show_status_bar)
    win.client_frame.append(win.status_bar)

    win.status_left_lbl = Gtk.Label(label="", xalign=0.0)
    win.status_left_lbl.add_css_class("aero7-status-text")
    win.status_left_lbl.set_ellipsize(Pango.EllipsizeMode.END)
    win.status_bar.append(win.status_left_lbl)

    win.status_sep_mid = Gtk.Separator(orientation=Gtk.Orientation.VERTICAL)
    win.status_sep_mid.add_css_class("aero7-status-sep")
    win.status_bar.append(win.status_sep_mid)

    win.status_mid_lbl = Gtk.Label(label="", xalign=0.0)
    win.status_mid_lbl.add_css_class("aero7-status-text")
    win.status_mid_lbl.set_hexpand(True)
    win.status_mid_lbl.set_ellipsize(Pango.EllipsizeMode.END)
    win.status_bar.append(win.status_mid_lbl)

    win.status_right_lbl = Gtk.Label(label="", xalign=1.0)
    win.status_right_lbl.add_css_class("aero7-status-text")
    win.status_right_lbl.add_css_class("aero7-status-right")
    win.status_right_lbl.set_ellipsize(Pango.EllipsizeMode.END)
    win.status_bar.append(win.status_right_lbl)


def on_details_grip_begin(win: Any, _gesture: Any, _x: float, _y: float) -> None:
    cur_h = win.details_pane.get_height()
    win._details_drag_start_h = max(66, cur_h if cur_h > 0 else win._details_height)


def on_details_grip_update(win: Any, _gesture: Any, _offset_x: float, offset_y: float) -> None:
    new_h = max(66, min(260, int(round(win._details_drag_start_h - offset_y))))
    if new_h != win._details_height:
        win._details_height = new_h
        win.details_pane.set_size_request(-1, new_h)


def on_details_grip_click(win: Any, _gesture: Any, n_press: int, _x: float, _y: float) -> None:
    if n_press == 2:
        win._details_height = 66
        win.details_pane.set_size_request(-1, 66)


def count_dir_items_async(
    win: Any,
    path_str: str,
    seq_attr: str,
    on_result: Callable[[int | None], None],
) -> None:
    if win._destroyed:
        return
    seq = getattr(win, seq_attr, 0) + 1
    setattr(win, seq_attr, seq)

    def _deliver(cnt: int | None) -> bool:
        if win._destroyed or getattr(win, seq_attr, 0) != seq:
            return False
        on_result(cnt)
        return False

    def _worker() -> None:
        if win._destroyed or getattr(win, seq_attr, 0) != seq:
            return
        try:
            cnt: int | None = sum(1 for _ in Path(path_str).iterdir())
        except OSError:
            cnt = None
        GLib.idle_add(_deliver, cnt)

    try:
        win._dir_count_executor.submit(_worker)
    except RuntimeError:
        pass


def update_status_bar(win: Any) -> None:
    t = win.i18n.t

    # Right segment: free space on current local volume (when applicable)
    right_text = ""
    cur_p = win._current_local_path()
    if cur_p:
        try:
            du = shutil.disk_usage(cur_p)
            right_text = f"{t('details.space_lbl')} {fs.format_size(du.free)}"
        except OSError:
            pass

    if win.current_uri == fs.COMPUTER_URI:
        hard, rem = fs.list_computer_drives(t("place.root"))
        total_d = len(hard) + len(rem)
        left_text = t("details.one_item") if total_d == 1 else t("details.items", n=total_d)
        mid_text = ""
        if win.selected_drive is not None:
            drv = win.selected_drive
            mid_text = f"{drv.name}  ·  {t('computer.free_of', free=fs.format_size(drv.free_bytes), total=fs.format_size(drv.total_bytes))}"
            right_text = f"{t('details.space_lbl')} {fs.format_size(drv.free_bytes)}"
        win.status_left_lbl.set_text(left_text)
        win.status_sep_mid.set_visible(bool(mid_text))
        win.status_mid_lbl.set_text(mid_text)
        win.status_right_lbl.set_text(right_text)
        return

    shown = len(win.filtered_entries)
    total = len(win.entries)
    if win.search_query and shown != total:
        left_text = t("status.filtered", shown=shown, total=total)
    else:
        left_text = t("details.one_item") if shown == 1 else t("details.items", n=shown)

    mid_text = ""
    if win.selected_entries:
        sel = fs.summarize_selection(win.selected_entries)
        cnt_txt = t("details.selected_one") if sel.total_count == 1 else t("details.selected", n=sel.total_count)
        if sel.files_only:
            mid_text = t("status.sel_with_size", count_text=cnt_txt, size=fs.format_size(sel.total_file_bytes))
        elif sel.has_files and sel.has_folders:
            sz_txt = t("details.size_plus_folders", size=fs.format_size(sel.total_file_bytes), folders=sel.folder_count)
            mid_text = t("status.sel_with_size", count_text=cnt_txt, size=sz_txt)
        elif sel.total_count > 1 and sel.folders_only:
            mid_text = t("status.sel_with_size", count_text=cnt_txt, size=t("details.sel_folders", n=sel.folder_count))
        else:
            mid_text = cnt_txt
    else:
        folder_sum = fs.summarize_selection(win.filtered_entries)
        if folder_sum.has_files:
            mid_text = t("status.folder_files_size", size=fs.format_size(folder_sum.total_file_bytes))

    win.status_left_lbl.set_text(left_text)
    win.status_sep_mid.set_visible(bool(mid_text))
    win.status_mid_lbl.set_text(mid_text)
    win.status_right_lbl.set_text(right_text)


def update_details_pane(win: Any) -> None:
    if win._destroyed:
        return
    win._details_count_seq += 1
    win.status_bar.set_visible(win.show_status_bar)
    if win.show_status_bar:
        update_status_bar(win)
    details_gen = win.thumbnailer.begin_generation("details")
    win.details_pane.set_visible(win.show_details_pane)
    if not win.show_details_pane:
        return
    while child := win.details_icon_box.get_first_child():
        win.details_icon_box.remove(child)
    while child := win.details_meta_box.get_first_child():
        win.details_meta_box.remove(child)

    t = win.i18n.t

    def add_primary_col(primary: str, subtitle: str | None = None, *, max_chars: int = 30) -> None:
        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        col.add_css_class("aero7-details-primary-col")
        col.set_valign(Gtk.Align.CENTER)
        p_lbl = Gtk.Label(label=primary, xalign=0.0)
        p_lbl.add_css_class("aero7-details-primary")
        p_lbl.set_ellipsize(Pango.EllipsizeMode.END)
        p_lbl.set_max_width_chars(max_chars)
        col.append(p_lbl)
        if subtitle:
            s_lbl = Gtk.Label(label=subtitle, xalign=0.0)
            s_lbl.add_css_class("aero7-details-sub")
            s_lbl.set_ellipsize(Pango.EllipsizeMode.END)
            s_lbl.set_max_width_chars(max_chars)
            col.append(s_lbl)
        win.details_meta_box.append(col)

    def add_kv_col(
        pairs: list[tuple[str, str]],
        *,
        max_chars: int = 30,
        ellip: Pango.EllipsizeMode = Pango.EllipsizeMode.END,
    ) -> list[Gtk.Label]:
        val_labels: list[Gtk.Label] = []
        if not pairs:
            return val_labels
        grid = Gtk.Grid()
        grid.set_column_spacing(6)
        grid.set_row_spacing(2)
        grid.set_valign(Gtk.Align.CENTER)
        for row_idx, (k, v) in enumerate(pairs):
            kl = Gtk.Label(label=k, xalign=1.0)
            kl.add_css_class("aero7-details-key")
            kl.set_halign(Gtk.Align.END)
            kl.set_valign(Gtk.Align.CENTER)
            vl = Gtk.Label(label=v, xalign=0.0)
            vl.add_css_class("aero7-details-val")
            vl.set_halign(Gtk.Align.START)
            vl.set_valign(Gtk.Align.CENTER)
            vl.set_ellipsize(ellip)
            if max_chars > 0:
                vl.set_max_width_chars(max_chars)
            grid.attach(kl, 0, row_idx, 1, 1)
            grid.attach(vl, 1, row_idx, 1, 1)
            val_labels.append(vl)
        win.details_meta_box.append(grid)
        return val_labels

    # Case 1: Drive selected in Computer View
    if win.current_uri == fs.COMPUTER_URI:
        drv = win.selected_drive
        if drv is not None:
            win.details_icon_box.append(make_color_icon(drv.icon_name, 44, "aero7-details-icon"))
            add_primary_col(drv.name, t("type.removable" if drv.is_removable else "type.drive"))
            add_kv_col([
                (t("details.space_lbl"), fs.format_size(drv.free_bytes)),
                (t("details.size_lbl"), fs.format_size(drv.total_bytes)),
            ])
            if drv.mount_path:
                add_kv_col(
                    [(t("details.loc_lbl"), drv.mount_path)],
                    max_chars=28,
                    ellip=Pango.EllipsizeMode.MIDDLE,
                )
        else:
            win.details_icon_box.append(make_color_icon("computer", 44, "aero7-details-icon"))
            info = win._computer_summary
            hostname = info.get("hostname") or t("nav.computer")
            add_primary_col(hostname, None, max_chars=28)
            col1: list[tuple[str, str]] = []
            if info.get("workgroup"):
                col1.append((t("details.workgroup_lbl"), info["workgroup"]))
            if info.get("processor"):
                col1.append((t("details.processor_lbl"), info["processor"]))
            add_kv_col(col1, max_chars=30)
            if info.get("memory"):
                add_kv_col([(t("details.memory_lbl"), info["memory"])], max_chars=20)
        return

    # Case 2: Single file/folder selected (66px details pane @ Win7 125% with 44px preview icon + two-row metadata)
    if len(win.selected_entries) == 1:
        e = win.selected_entries[0]
        win.details_icon_box.append(win._make_entry_visual(e, 44, scope="details", generation=details_gen))
        add_primary_col(win._entry_label(e), t(e.type_key))

        meta_col1: list[tuple[str, str]] = [(t("details.mod_lbl"), fs.format_mtime(e.mtime) or "—")]
        dir_count_idx: int | None = None
        if not e.is_dir:
            meta_col1.append((t("details.size_lbl"), fs.format_size(e.size)))
        elif e.path:
            dir_count_idx = len(meta_col1)
            meta_col1.append((t("props.contains_lbl"), "…"))
        col1_labels = add_kv_col(meta_col1, max_chars=24)
        if dir_count_idx is not None and e.path and dir_count_idx < len(col1_labels):
            cnt_lbl = col1_labels[dir_count_idx]

            def _on_dir_cnt(sub_n: int | None, _lbl: Gtk.Label = cnt_lbl) -> None:
                if _lbl.get_root() is None:
                    return
                if sub_n is None:
                    _lbl.set_text("—")
                else:
                    _lbl.set_text(t("details.one_item") if sub_n == 1 else t("details.items", n=sub_n))

            count_dir_items_async(win, e.path, "_details_count_seq", _on_dir_cnt)

        meta_col2: list[tuple[str, str]] = []
        if e.trash_orig_path:
            loc_str = str(Path(e.trash_orig_path).parent)
        elif e.path:
            loc_str = str(Path(e.path).parent)
        else:
            loc_str = win._display_name_for_uri(win.current_uri)
        if loc_str:
            meta_col2.append((t("details.loc_lbl"), loc_str))
        if e.path:
            try:
                perm_str = stat.filemode(os.lstat(e.path).st_mode)[1:]
                meta_col2.append((t("details.perms_lbl"), perm_str))
            except OSError:
                pass
        add_kv_col(meta_col2, max_chars=28, ellip=Pango.EllipsizeMode.MIDDLE)
        return

    # Case 3: Multi-selection with total file size & file/folder breakdown
    if len(win.selected_entries) > 1:
        sel = fs.summarize_selection(win.selected_entries)
        win.details_icon_box.append(make_color_icon(win.selected_entries[0].icon_name, 44, "aero7-details-icon"))
        if sel.has_files and sel.has_folders:
            breakdown = t("details.sel_mix", files=sel.file_count, folders=sel.folder_count)
        elif sel.files_only:
            breakdown = t("details.sel_files", n=sel.file_count)
        else:
            breakdown = t("details.sel_folders", n=sel.folder_count)
        add_primary_col(t("details.selected", n=sel.total_count), breakdown)

        if sel.files_only:
            add_kv_col([(t("details.total_size_lbl"), fs.format_size(sel.total_file_bytes))], max_chars=26)
        elif sel.has_files and sel.has_folders:
            add_kv_col(
                [(
                    t("details.total_size_lbl"),
                    t("details.size_plus_folders", size=fs.format_size(sel.total_file_bytes), folders=sel.folder_count),
                )],
                max_chars=28,
            )
        else:
            add_kv_col([(t("details.type_lbl"), t("type.folder"))], max_chars=24)

        cur_p = win._current_local_path()
        if cur_p:
            add_kv_col([(t("details.loc_lbl"), cur_p)], max_chars=28, ellip=Pango.EllipsizeMode.MIDDLE)
        return

    # Case 4: Folder summary (nothing selected)
    win.details_icon_box.append(make_color_icon(win._icon_for_uri(win.current_uri), 44, "aero7-details-icon"))
    n = len(win.filtered_entries)
    total = len(win.entries)
    if win.search_query and n != total:
        cnt_text = t("status.filtered", shown=n, total=total)
    else:
        cnt_text = t("details.one_item") if n == 1 else t("details.items", n=n)
    add_primary_col(cnt_text, win._display_name_for_uri(win.current_uri))

    meta_col1 = []
    cur_p = win._current_local_path()
    if cur_p:
        try:
            du = shutil.disk_usage(cur_p)
            meta_col1.append((t("details.space_lbl"), fs.format_size(du.free)))
        except OSError:
            pass
    folder_sum = fs.summarize_selection(win.filtered_entries)
    if folder_sum.has_files:
        meta_col1.append((t("details.total_size_lbl"), fs.format_size(folder_sum.total_file_bytes)))
    add_kv_col(meta_col1, max_chars=24)

    meta_col2 = []
    if folder_sum.has_files and folder_sum.has_folders:
        meta_col2.append((
            t("props.contains_lbl"),
            t("details.sel_mix", files=folder_sum.file_count, folders=folder_sum.folder_count),
        ))
    if cur_p:
        meta_col2.append((t("details.loc_lbl"), cur_p))
    add_kv_col(meta_col2, max_chars=28, ellip=Pango.EllipsizeMode.MIDDLE)


def on_preview_toggled(win: Any, btn: Gtk.ToggleButton) -> None:
    win.show_preview_pane = btn.get_active()
    win._sync_preview_icon()
    win.preview_box.set_visible(win.show_preview_pane)
    if win.show_preview_pane:
        w = win.get_width() or 780
        win.content_paned.set_position(max(280, w - 380))
    update_preview_pane(win)


def read_capped_text_preview(path_str: str) -> str | None:
    """Read at most 16 KiB from a text/script file and decode cleanly for live preview."""
    try:
        with open(path_str, "rb") as pf:
            raw = pf.read(PREVIEW_TEXT_BYTE_CAP)
        return raw.decode("utf-8", errors="replace")[:PREVIEW_TEXT_CHAR_CAP]
    except OSError:
        return None


def update_preview_pane(win: Any) -> None:
    if win._destroyed:
        return
    win._preview_count_seq += 1
    prev_gen = win.thumbnailer.begin_generation("preview")
    if not win.show_preview_pane:
        return
    while child := win.preview_box.get_first_child():
        win.preview_box.remove(child)

    t = win.i18n.t
    if len(win.selected_entries) != 1:
        lbl = Gtk.Label(label=t("preview.empty"))
        lbl.add_css_class("aero7-empty-label")
        lbl.set_wrap(True)
        win.preview_box.append(lbl)
        return

    e = win.selected_entries[0]
    title = Gtk.Label(label=win._entry_label(e), xalign=0.0)
    title.add_css_class("aero7-preview-title")
    title.set_ellipsize(Pango.EllipsizeMode.END)
    win.preview_box.append(title)

    if e.is_dir:
        win.preview_box.append(make_color_icon(e.icon_name, 80, "aero7-file-icon"))
        info = Gtk.Label(
            label=t("preview.loading") if e.path else t("preview.folder", name=e.display_name, n=0),
            xalign=0.0,
        )
        info.add_css_class("aero7-file-sublabel")
        win.preview_box.append(info)
        if e.path:
            folder_name = e.display_name

            def _on_prev_cnt(sub_n: int | None, _lbl: Gtk.Label = info, _name: str = folder_name) -> None:
                if _lbl.get_root() is None:
                    return
                _lbl.set_text(t("preview.folder", name=_name, n=(sub_n or 0)))

            count_dir_items_async(win, e.path, "_preview_count_seq", _on_prev_cnt)
        return

    media_kind = classify_media_kind(e.path, e.content_type) if e.path else None
    if e.path and media_kind in ("image", "video"):
        is_vid = media_kind == "video"
        cached_tex = win.thumbnailer.lookup_memory(e.path, e.mtime, 240)
        if cached_tex is not None:
            win.preview_box.append(
                win._make_thumb_frame(cached_tex, 240, is_video=is_vid, expand_v=True)
            )
            return

        stack = Gtk.Stack()
        stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        stack.set_transition_duration(140)
        stack.set_vexpand(True)
        stack.set_hexpand(True)

        ph_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        ph_box.set_valign(Gtk.Align.START)
        ph_box.append(make_color_icon(e.icon_name, 96, "aero7-file-icon"))
        ph_lbl = Gtk.Label(label=t("preview.loading"), xalign=0.0)
        ph_lbl.add_css_class("aero7-file-sublabel")
        ph_lbl.set_wrap(True)
        ph_box.append(ph_lbl)
        stack.add_named(ph_box, "placeholder")
        stack.set_visible_child_name("placeholder")
        win.preview_box.append(stack)

        fallback_msg = (
            t("preview.video_no_tool")
            if (is_vid and not win.thumbnailer.has_video_support)
            else t("preview.unsupported")
        )

        def _on_prev_ready(tex: Gdk.Texture | None) -> None:
            try:
                if stack.get_root() is None:
                    return
                if tex is not None:
                    if stack.get_child_by_name("thumb") is None:
                        frame = win._make_thumb_frame(tex, 240, is_video=is_vid, expand_v=True)
                        stack.add_named(frame, "thumb")
                    stack.set_visible_child_name("thumb")
                else:
                    ph_lbl.set_text(fallback_msg)
            except Exception:
                pass

        scheduled = win.thumbnailer.request_async(
            e.path,
            e.mtime,
            240,
            _on_prev_ready,
            file_size=e.size,
            content_type=e.content_type,
            scope="preview",
            generation=prev_gen,
        )
        if not scheduled:
            ph_lbl.set_text(fallback_msg)
        return

    if e.path and (Path(e.path).suffix.lower() in fs.TEXT_EXTS or Path(e.path).suffix.lower() in fs.SCRIPT_EXTS):
        snippet = read_capped_text_preview(e.path)
        if snippet is not None:
            scroll = Gtk.ScrolledWindow()
            scroll.set_vexpand(True)
            tv = Gtk.TextView()
            tv.add_css_class("aero7-preview-text")
            tv.set_editable(False)
            tv.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
            tv.get_buffer().set_text(snippet)
            scroll.set_child(tv)
            win.preview_box.append(scroll)
            return

    win.preview_box.append(make_color_icon(e.icon_name, 96, "aero7-file-icon"))
    uns = Gtk.Label(label=t("preview.unsupported"), xalign=0.0)
    uns.add_css_class("aero7-file-sublabel")
    uns.set_wrap(True)
    win.preview_box.append(uns)
