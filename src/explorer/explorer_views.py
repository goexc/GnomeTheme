#!/usr/bin/env python3
"""
Aero7 Explorer - Main Content Views, Computer Drives Canvas, Marquee & Drag-and-Drop

Extracted from aero7_explorer.py to isolate canvas rendering and interaction helpers:
  - Computer grouped drives canvas with Win7 capacity bars & click/drop handling
  - Grouping & collapsible Win7 section headers
  - Flow / Icon / Tiles / List / Content / Details view builders & thumbnail frames
  - Cairo rubber-band marquee selection & selection/scroll synchronization
  - GTK4 DragSource (`Gdk.FileList` + `text/uri-list`) and DropTarget helpers
"""

from __future__ import annotations

import importlib
import os
import stat
import sys
import time
from pathlib import Path
from typing import Any, Callable, Sequence

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gio", "2.0")

from gi.repository import Gdk, Gio, GLib, GObject, Gtk, Pango  # noqa: E402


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
from progress_dialog import copy_move_worker, delete_worker  # noqa: E402
from thumbnailer import classify_media_kind, is_video_file  # noqa: E402

_grouping = importlib.import_module("explorer_grouping")


def _make_scrolled_window() -> Any:
    """Wrap Explorer's main scroller with Aero7ScrolledWindow when available, else Gtk.ScrolledWindow."""
    try:
        ctrl_mod = importlib.import_module("aero7_controls")
        scrolled_cls = getattr(ctrl_mod, "Aero7ScrolledWindow", None)
        if scrolled_cls is not None:
            inst = scrolled_cls()
            if (
                hasattr(inst, "set_child")
                and hasattr(inst, "set_policy")
                and hasattr(inst, "add_controller")
            ):
                return inst
    except Exception:
        pass
    return Gtk.ScrolledWindow()


def _find_explorer_ui_asset(*rel_parts: str) -> Path | None:
    """Locate optional local BYOA Win7 UI sprite (msstyles / shellstyle) with safe None fallback."""
    here = Path(__file__).resolve()
    rel = Path(*rel_parts)
    candidates = [
        here.parent / "assets" / rel,
        here.parent.parent / "apps" / "common" / "assets" / rel,
        Path.home() / ".local" / "share" / "aero7-explorer" / "assets" / rel,
        Path.home() / ".local" / "share" / "aero7-apps" / "common" / "assets" / rel,
    ]
    if len(here.parents) > 2:
        candidates.append(here.parents[2] / "local-assets" / "ui" / rel)
    for cand in candidates:
        try:
            if cand.is_file():
                return cand
        except OSError:
            continue
    return None


def _make_treeview_chevron_widget(expanded: bool) -> Gtk.Widget:
    """Render Win7 `msstyles/treeview-chevron-{open,closed}.png` if present, else `▾`/`▸`."""
    fname = "treeview-chevron-open.png" if expanded else "treeview-chevron-closed.png"
    asset = _find_explorer_ui_asset("msstyles", fname)
    if asset is not None:
        try:
            if hasattr(Gtk, "Picture") and hasattr(Gtk.Picture, "new_for_filename"):
                pic = Gtk.Picture.new_for_filename(str(asset))
                pic.set_size_request(11, 11)
                if hasattr(pic, "set_can_shrink"):
                    pic.set_can_shrink(True)
                if hasattr(pic, "set_content_fit") and hasattr(Gtk, "ContentFit"):
                    pic.set_content_fit(Gtk.ContentFit.CONTAIN)
                return pic
            img = Gtk.Image.new_from_file(str(asset))
            img.set_pixel_size(11)
            return img
        except Exception:
            pass
    return Gtk.Label(label="▾" if expanded else "▸")


def collapse_breadcrumb_segments(
    crumbs: list[tuple[str, str, str | None]],
    *,
    max_visible: int = 5,
) -> tuple[list[tuple[str, str, str | None]], list[tuple[str, str, str | None]]]:
    """
    Split breadcrumb segments into `(hidden_overflow, visible_tail)`.
    When `len(crumbs) > max_visible`, keeps the final `max_visible - 1` segments
    visible and puts leading ancestor segments under the Win7 `«` overflow button.
    """
    cap = max(2, int(max_visible))
    if len(crumbs) <= cap:
        return [], list(crumbs)
    keep = cap - 1
    return list(crumbs[:-keep]), list(crumbs[-keep:])


# ------------------------------------------------------------------
# Native GTK4 Drag-and-Drop Helpers (Headless/Mock-Safe)
# ------------------------------------------------------------------

def parse_uri_list_text(raw_text: str) -> list[str]:
    """Extract valid file:// URIs (or existing POSIX paths) from a text/uri-list payload."""
    uris: list[str] = []
    for line in raw_text.splitlines():
        ln = line.strip()
        if not ln or ln.startswith("#"):
            continue
        if ln.startswith("file://"):
            uris.append(ln)
        elif ln.startswith("/"):
            p = Path(ln)
            if p.exists() or p.is_symlink():
                uris.append(p.as_uri())
    return uris


def extract_dropped_uris(value: Any) -> list[str]:
    """Normalize a GTK4 DropTarget payload (`Gdk.FileList`, `Gio.File`, or `text/uri-list`) to URIs."""
    if value is None:
        return []
    if hasattr(value, "get_files"):
        try:
            files = value.get_files()
            out: list[str] = []
            for gf in files or ():
                if gf is not None and hasattr(gf, "get_uri"):
                    uri = gf.get_uri()
                    if uri:
                        out.append(str(uri))
            return out
        except Exception:
            return []
    if hasattr(value, "get_uri"):
        try:
            uri = value.get_uri()
            return [str(uri)] if uri else []
        except Exception:
            return []
    if isinstance(value, bytes):
        return parse_uri_list_text(value.decode("utf-8", errors="replace"))
    if hasattr(value, "get_data"):
        try:
            data = value.get_data()
            if isinstance(data, (bytes, bytearray)):
                return parse_uri_list_text(bytes(data).decode("utf-8", errors="replace"))
        except Exception:
            return []
    if isinstance(value, str):
        return parse_uri_list_text(value)
    if isinstance(value, (list, tuple)):
        out = []
        for item in value:
            out.extend(extract_dropped_uris(item))
        return out
    return []


def determine_drop_is_move(src_paths: list[Path], dest_dir: Path, offered_actions: Any = None) -> bool:
    """
    Resolve Win7 drag-and-drop Move vs Copy semantics:
      - Explicit Copy-only (Ctrl held): Copy (`False`)
      - Explicit Move-only (Shift held): Move (`True`)
      - Default unmodified drag (`COPY | MOVE`): Move on same filesystem, Copy across filesystems
    """
    drag_action_cls = getattr(Gdk, "DragAction", None)
    if drag_action_cls is not None and offered_actions is not None:
        copy_flag = getattr(drag_action_cls, "COPY", 0)
        move_flag = getattr(drag_action_cls, "MOVE", 0)
        try:
            has_copy = bool(offered_actions & copy_flag)
            has_move = bool(offered_actions & move_flag)
            if has_copy and not has_move:
                return False
            if has_move and not has_copy:
                return True
        except Exception:
            pass

    if src_paths:
        try:
            dst_dev = os.stat(dest_dir).st_dev
            src_dev = os.lstat(src_paths[0]).st_dev
            return src_dev == dst_dev
        except OSError:
            return True
    return True


def _build_uri_drag_content(drag_uris: list[str]) -> Any:
    """Build a union Gdk.ContentProvider exporting both Gdk.FileList and text/uri-list."""
    cp_cls = getattr(Gdk, "ContentProvider", None)
    if cp_cls is None or not drag_uris:
        return None
    providers: list[Any] = []

    flist_cls = getattr(Gdk, "FileList", None)
    if flist_cls is not None and hasattr(Gio, "File") and hasattr(Gio.File, "new_for_uri"):
        try:
            gfiles = [Gio.File.new_for_uri(u) for u in drag_uris]
            if hasattr(flist_cls, "new_from_list"):
                flist = flist_cls.new_from_list(gfiles)
            elif hasattr(flist_cls, "new_from_array"):
                flist = flist_cls.new_from_array(gfiles)
            else:
                flist = None
            if flist is not None:
                if hasattr(GObject, "Value"):
                    val = GObject.Value(flist_cls, flist)
                    providers.append(cp_cls.new_for_value(val))
                else:
                    providers.append(cp_cls.new_for_value(flist))
        except Exception:
            pass

    if hasattr(cp_cls, "new_for_bytes") and hasattr(GLib, "Bytes"):
        try:
            uri_bytes = ("\r\n".join(drag_uris) + "\r\n").encode("utf-8")
            providers.append(cp_cls.new_for_bytes("text/uri-list", GLib.Bytes.new(uri_bytes)))
        except Exception:
            pass

    if not providers:
        return None
    if len(providers) == 1:
        return providers[0]
    try:
        return cp_cls.new_union(providers)
    except Exception:
        return providers[0]


def attach_drag_source(win: Any, widget: Gtk.Widget, entry: fs.FileEntry) -> None:
    """Attach a GTK4 DragSource exporting selected item(s) as Gdk.FileList + text/uri-list."""
    if not (hasattr(Gtk, "DragSource") and hasattr(Gdk, "DragAction") and hasattr(Gdk, "ContentProvider")):
        return
    if not entry.uri or not entry.uri.startswith("file://"):
        return
    try:
        src = Gtk.DragSource()
        src.set_actions(Gdk.DragAction.COPY | Gdk.DragAction.MOVE)

        def _on_prepare(_source: Any, x: float, _y: float) -> Any:
            if getattr(win, "_inline_rename_state", None) is not None:
                return None
            if getattr(win, "_drag_active", False):
                return None
            # In Details/Content views, dragging from blank whitespace past the primary text
            # column on an unselected row starts rubber-band marquee selection instead of DnD.
            if not any(e.uri == entry.uri for e in win.selected_entries):
                if win.view_mode == "details" and x > float(win.col_widths.get("name", 210)):
                    return None
                if win.view_mode == "content" and x > 260.0:
                    return None
            if any(e.uri == entry.uri for e in win.selected_entries):
                uris = [e.uri for e in win.selected_entries if e.uri and e.uri.startswith("file://")]
            else:
                uris = [entry.uri]
            if not uris:
                return None
            return _build_uri_drag_content(uris)

        def _on_drag_begin(source: Any, _drag: Any) -> None:
            try:
                display = Gdk.Display.get_default()
                if display is None:
                    return
                theme = Gtk.IconTheme.get_for_display(display)
                if theme is None:
                    return
                paintable = theme.lookup_icon(
                    entry.icon_name or "text-x-generic",
                    None,
                    32,
                    1,
                    Gtk.TextDirection.NONE,
                    Gtk.IconLookupFlags(0),
                )
                if paintable is not None:
                    source.set_icon(paintable, 16, 16)
            except Exception:
                pass

        src.connect("prepare", _on_prepare)
        src.connect("drag-begin", _on_drag_begin)
        widget.add_controller(src)
    except Exception:
        pass


def attach_drop_target(
    win: Any,
    widget: Gtk.Widget,
    dest_uri: str | None,
    *,
    highlight: bool = True,
) -> None:
    """
    Attach a GTK4 DropTarget accepting Gdk.FileList / text/uri-list onto a folder tile,
    navigation tree item, drive tile, or background canvas (`dest_uri=None` -> current folder).
    """
    if not (hasattr(Gtk, "DropTarget") and hasattr(Gdk, "DragAction")):
        return
    if dest_uri is not None and not (dest_uri.startswith("file://") or dest_uri == fs.TRASH_URI):
        return
    try:
        actions = Gdk.DragAction.MOVE | Gdk.DragAction.COPY
        type_none = getattr(GObject, "TYPE_NONE", None)
        if type_none is not None and hasattr(Gtk.DropTarget, "new"):
            dt = Gtk.DropTarget.new(type_none, actions)
        else:
            dt = Gtk.DropTarget()
            if hasattr(dt, "set_actions"):
                dt.set_actions(actions)

        gtypes: list[Any] = []
        if hasattr(Gdk, "FileList"):
            gtypes.append(Gdk.FileList)
        type_str = getattr(GObject, "TYPE_STRING", str)
        gtypes.append(type_str)
        if hasattr(dt, "set_gtypes"):
            dt.set_gtypes(gtypes)

        def _pick_action(target: Any) -> Any:
            drop = target.get_current_drop() if hasattr(target, "get_current_drop") else None
            offered = drop.get_actions() if (drop is not None and hasattr(drop, "get_actions")) else actions
            if offered & Gdk.DragAction.MOVE:
                return Gdk.DragAction.MOVE
            if offered & Gdk.DragAction.COPY:
                return Gdk.DragAction.COPY
            return Gdk.DragAction.COPY

        def _on_enter(target: Any, _x: float, _y: float) -> Any:
            resolved = dest_uri if dest_uri is not None else win.current_uri
            if not (resolved.startswith("file://") or resolved == fs.TRASH_URI):
                return Gdk.DragAction(0)
            if highlight:
                widget.add_css_class("aero7-drop-target")
            return _pick_action(target)

        def _on_leave(_target: Any) -> None:
            if highlight:
                widget.remove_css_class("aero7-drop-target")

        def _on_drop(target: Any, value: Any, _x: float, _y: float) -> bool:
            if highlight:
                widget.remove_css_class("aero7-drop-target")
            resolved = dest_uri if dest_uri is not None else win.current_uri
            uris = extract_dropped_uris(value)
            if not uris:
                return False
            drop = target.get_current_drop() if hasattr(target, "get_current_drop") else None
            offered = drop.get_actions() if (drop is not None and hasattr(drop, "get_actions")) else actions
            return bool(win._execute_drop_uris(uris, resolved, offered_actions=offered))

        dt.connect("enter", _on_enter)
        dt.connect("leave", _on_leave)
        dt.connect("drop", _on_drop)
        widget.add_controller(dt)
    except Exception:
        pass


def execute_drop_uris(
    win: Any,
    uris: list[str],
    dest_uri: str,
    *,
    offered_actions: Any = None,
) -> bool:
    """Handle files dropped onto a folder tile/row, navigation item, drive, or Recycle Bin."""
    if not uris or not dest_uri:
        return False

    if dest_uri == fs.TRASH_URI:
        specs: list[tuple[str, str | None, str, bool]] = []
        for uri in uris:
            if not uri.startswith("file://"):
                continue
            p_str = Gio.File.new_for_uri(uri).get_path()
            if not p_str:
                continue
            p = Path(p_str)
            specs.append((uri, p_str, p.name or p_str, p.is_dir()))
        if not specs:
            return False
        src_label = Path(specs[0][1]).parent.name if specs[0][1] else win._display_name_for_uri(win.current_uri)
        trashed_paths = [p_str for _u, p_str, _nm, _d in specs if p_str]

        def _on_trash_done(_res: Any) -> None:
            if trashed_paths and hasattr(win, "_record_undo_trash_completed"):
                win._record_undo_trash_completed(trashed_paths)
            if not win._destroyed:
                win.reload()

        win._launch_progress_op(
            "trash",
            lambda ctx: delete_worker(specs, False, ctx),
            src_label=src_label,
            dst_label=win.i18n.t("nav.trash"),
            on_complete=_on_trash_done,
        )
        return True

    if not dest_uri.startswith("file://"):
        return False
    dest_path_str = Gio.File.new_for_uri(dest_uri).get_path()
    if not dest_path_str:
        return False
    dest_dir = Path(dest_path_str)
    if not dest_dir.is_dir():
        return False

    raw_items: list[tuple[str, Path]] = []
    for uri in uris:
        if not uri.startswith("file://"):
            continue
        sp = Gio.File.new_for_uri(uri).get_path()
        if sp:
            raw_items.append((uri, Path(sp)))
    if not raw_items:
        return False

    is_move = determine_drop_is_move([p for _u, p in raw_items], dest_dir, offered_actions)
    try:
        dest_resolved = dest_dir.resolve()
    except OSError:
        dest_resolved = dest_dir

    src_items: list[tuple[str, Path]] = []
    for uri, sp in raw_items:
        try:
            sp_resolved = sp.resolve()
        except OSError:
            sp_resolved = sp
        if sp_resolved == dest_resolved:
            continue
        if is_move and sp.parent.resolve() == dest_resolved:
            continue
        if sp.is_dir() and dest_resolved.is_relative_to(sp_resolved):
            continue
        src_items.append((uri, sp))

    if not src_items:
        return False

    src_label = src_items[0][1].parent.name or str(src_items[0][1].parent)
    dst_label = dest_dir.name or str(dest_dir)
    move_pairs = [(str(sp), str(dest_dir / sp.name)) for _u, sp in src_items] if is_move else []

    def _on_drop_done(_res: Any) -> None:
        if is_move and move_pairs and hasattr(win, "_record_undo_move_completed"):
            win._record_undo_move_completed(move_pairs)
        if not win._destroyed:
            win.reload()

    win._launch_progress_op(
        "move" if is_move else "copy",
        lambda ctx: copy_move_worker(src_items, dest_dir, is_move, ctx),
        src_label=src_label,
        dst_label=dst_label,
        on_complete=_on_drop_done,
    )
    return True


def refresh_file_view_preserving_selection(
    win: Any,
    *,
    resort: bool = False,
    update_preview: bool = False,
) -> None:
    """Re-sort (optional) and re-render the current file view while keeping selection intact."""
    if win.current_uri == fs.COMPUTER_URI:
        return
    prev_uris = [e.uri for e in win.selected_entries]
    if resort:
        win._apply_filter_and_sort()
    render_file_view(win)
    if prev_uris:
        restore_selection_uris(win, prev_uris)
    win._update_details_pane()
    if update_preview:
        win._update_preview_pane()


# ------------------------------------------------------------------
# Main Split Pane, Navigation Tree & Breadcrumb Bar Builders
# ------------------------------------------------------------------

def build_main_paned(win: Any) -> None:
    """Build Left Nav Tree | Center File View (+ Marquee & Drop Target) | Right Preview Pane."""
    win.main_paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
    win.main_paned.add_css_class("aero7-main-paned")
    win.main_paned.set_vexpand(True)
    win.main_paned.set_hexpand(True)
    win.main_paned.set_position(200)
    win.main_paned.set_shrink_start_child(False)
    win.main_paned.set_shrink_end_child(False)
    win.client_frame.append(win.main_paned)

    win.nav_scroll = Gtk.ScrolledWindow()
    win.nav_scroll.add_css_class("aero7-nav-scroll")
    win.nav_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    win.nav_scroll.set_size_request(196, -1)
    win.nav_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
    win.nav_box.add_css_class("aero7-nav-pane")
    nav_motion = Gtk.EventControllerMotion()
    nav_motion.connect("enter", lambda *_a: win.nav_box.add_css_class("nav-hovered"))
    nav_motion.connect("leave", lambda *_a: win.nav_box.remove_css_class("nav-hovered"))
    win.nav_scroll.add_controller(nav_motion)
    win.nav_scroll.set_child(win.nav_box)
    win.main_paned.set_start_child(win.nav_scroll)

    win.content_paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
    win.content_paned.add_css_class("aero7-main-paned")
    win.content_paned.set_hexpand(True)
    win.content_paned.set_vexpand(True)
    win.content_paned.set_resize_start_child(True)
    win.content_paned.set_resize_end_child(False)
    win.main_paned.set_end_child(win.content_paned)

    win.content_vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
    win.content_vbox.set_hexpand(True)
    win.content_vbox.set_vexpand(True)
    win.content_paned.set_start_child(win.content_vbox)

    # Win7 clean white Library Header Pane (visible only for aero7://library/<id>)
    win.library_header_pane = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
    win.library_header_pane.add_css_class("aero7-library-header")
    win.library_header_pane.set_hexpand(True)
    win.library_header_pane.set_visible(False)
    win.content_vbox.append(win.library_header_pane)

    win.content_overlay = Gtk.Overlay()
    win.content_overlay.set_hexpand(True)
    win.content_overlay.set_vexpand(True)
    win.content_vbox.append(win.content_overlay)

    win.content_scroll = _make_scrolled_window()
    win.content_scroll.add_css_class("aero7-content-scroll")
    win.content_scroll.set_hexpand(True)
    win.content_scroll.set_vexpand(True)
    win.content_overlay.set_child(win.content_scroll)

    bg_click = Gtk.GestureClick()
    bg_click.set_button(3)
    bg_click.connect("pressed", win._on_background_right_click)
    win.content_scroll.add_controller(bg_click)

    marquee_drag = Gtk.GestureDrag()
    marquee_drag.set_button(1)
    marquee_drag.connect("drag-begin", lambda g, x, y: on_marquee_begin(win, g, x, y))
    marquee_drag.connect("drag-update", lambda g, ox, oy: on_marquee_update(win, g, ox, oy))
    marquee_drag.connect("drag-end", lambda *a: on_marquee_end(win, *a))
    win.content_scroll.add_controller(marquee_drag)

    # Ctrl+MouseWheel view-mode stepping (CAPTURE so ScrolledWindow does not consume it)
    if hasattr(Gtk, "EventControllerScroll") and hasattr(Gtk, "EventControllerScrollFlags"):
        try:
            scroll_ctrl = Gtk.EventControllerScroll.new(Gtk.EventControllerScrollFlags.VERTICAL)
            if hasattr(Gtk, "PropagationPhase"):
                scroll_ctrl.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
            scroll_ctrl.connect("scroll", win._on_content_ctrl_scroll)
            win.content_scroll.add_controller(scroll_ctrl)
        except Exception:
            pass

    attach_drop_target(win, win.content_scroll, None, highlight=False)

    win.marquee_area = Gtk.DrawingArea()
    win.marquee_area.set_can_target(False)
    win.marquee_area.set_draw_func(lambda area, cr, w, h: draw_marquee(win, area, cr, w, h))
    win.content_overlay.add_overlay(win.marquee_area)

    win.preview_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    win.preview_box.add_css_class("aero7-preview-pane")
    win.preview_box.set_size_request(280, -1)
    win.preview_box.set_visible(win.show_preview_pane)
    win.content_paned.set_end_child(win.preview_box)


def rebuild_nav_tree(win: Any) -> None:
    """Build Win7 collapsible Favorites / Libraries / Computer / Network / Trash nav tree with lazy recursive folder expansion."""
    while child := win.nav_box.get_first_child():
        win.nav_box.remove(child)

    t = win.i18n.t
    xdg = win.xdg
    trash_icon = "user-trash-full" if fs.is_trash_full() else "user-trash"
    expanded_paths: set[str] = getattr(win, "_nav_expanded_paths", set())

    def _toggle_folder_expand(path_str: str) -> None:
        if path_str in expanded_paths:
            expanded_paths.discard(path_str)
        else:
            expanded_paths.add(path_str)
        rebuild_nav_tree(win)

    def _append_folder_branch(
        ilabel: str,
        iicon: str,
        ifallback: str,
        iuri: str,
        depth: int,
    ) -> None:
        local_path: str | None = None
        if iuri.startswith("file://"):
            try:
                local_path = Gio.File.new_for_uri(iuri).get_path()
            except Exception:
                local_path = None
        can_expand = bool(local_path and depth < 6 and os.path.isdir(local_path))
        is_exp = bool(can_expand and local_path in expanded_paths)

        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        row.add_css_class("aero7-nav-tree-row")
        if depth > 0:
            row.set_margin_start(depth * 14)

        if can_expand and local_path is not None:
            chev = Gtk.Button()
            chev.add_css_class("aero7-nav-expander")
            if is_exp:
                chev.add_css_class("expanded")
            chev.set_child(_make_treeview_chevron_widget(is_exp))
            chev.set_valign(Gtk.Align.CENTER)
            chev.set_focus_on_click(False)
            chev.connect("clicked", lambda _b, lp=local_path: _toggle_folder_expand(lp))
            row.append(chev)
        else:
            sp = Gtk.Box()
            sp.set_size_request(14, -1)
            row.append(sp)

        btn = Gtk.Button()
        btn.add_css_class("aero7-nav-item")
        btn.add_css_class("child-item")
        btn.set_hexpand(True)
        btn.set_focus_on_click(False)
        if win.current_uri.rstrip("/") == iuri.rstrip("/"):
            btn.add_css_class("active")
        cbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        cbox.set_valign(Gtk.Align.CENTER)
        cico = make_color_icon(iicon, 16, "aero7-nav-icon", fallback=ifallback)
        cico.set_valign(Gtk.Align.CENTER)
        cbox.append(cico)
        clbl = Gtk.Label(label=ilabel, xalign=0.0)
        clbl.set_valign(Gtk.Align.CENTER)
        clbl.set_ellipsize(Pango.EllipsizeMode.END)
        cbox.append(clbl)
        btn.set_child(cbox)
        btn.connect("clicked", lambda _b, u=iuri: win.navigate(u))
        if iuri.startswith("file://"):
            attach_drop_target(win, btn, iuri)
        row.append(btn)
        win.nav_box.append(row)

        if is_exp and local_path is not None:
            subs = fs.list_subdirectories(local_path, limit=48, show_hidden=win.show_hidden)
            for sub_name, sub_uri in subs:
                sub_p = Path(local_path) / sub_name
                sub_icon = fs.special_folder_icon(sub_p, xdg)
                _append_folder_branch(sub_name, sub_icon, "folder", sub_uri, depth + 1)

    def add_group(
        key: str,
        label: str,
        icon: str,
        fallback_icon: str,
        target_uri: str | None,
        items: list[tuple[str, str, str, str]],
        *,
        spaced: bool = False,
        recursive_children: bool = False,
    ) -> None:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        row.add_css_class("aero7-nav-group-row")
        if spaced:
            row.add_css_class("nav-group-spaced")
        if target_uri and win.current_uri == target_uri:
            row.add_css_class("active")

        expanded = win.group_expanded.get(key, True)
        exp_btn = Gtk.Button()
        exp_btn.set_child(_make_treeview_chevron_widget(expanded))
        exp_btn.add_css_class("aero7-nav-expander")
        if expanded:
            exp_btn.add_css_class("expanded")
        exp_btn.set_valign(Gtk.Align.CENTER)
        exp_btn.set_focus_on_click(False)
        exp_btn.connect("clicked", lambda _b, k=key: win._toggle_nav_group(k))
        row.append(exp_btn)

        grp_btn = Gtk.Button()
        grp_btn.add_css_class("aero7-nav-group-btn")
        grp_btn.set_hexpand(True)
        grp_btn.set_valign(Gtk.Align.CENTER)
        grp_btn.set_focus_on_click(False)
        inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        inner.set_valign(Gtk.Align.CENTER)
        gico = make_color_icon(icon, 16, "aero7-nav-icon", fallback=fallback_icon)
        gico.set_valign(Gtk.Align.CENTER)
        inner.append(gico)
        lbl = Gtk.Label(label=label, xalign=0.0)
        lbl.set_valign(Gtk.Align.CENTER)
        lbl.set_ellipsize(Pango.EllipsizeMode.END)
        inner.append(lbl)
        grp_btn.set_child(inner)
        if target_uri:
            grp_btn.connect("clicked", lambda _b, u=target_uri: win.navigate(u))
        else:
            grp_btn.connect("clicked", lambda _b, k=key: win._toggle_nav_group(k))
        row.append(grp_btn)
        win.nav_box.append(row)

        if expanded:
            for ilabel, iicon, ifallback, iuri in items:
                if recursive_children:
                    _append_folder_branch(ilabel, iicon, ifallback, iuri, depth=1)
                else:
                    btn = Gtk.Button()
                    btn.add_css_class("aero7-nav-item")
                    btn.add_css_class("child-item")
                    btn.set_focus_on_click(False)
                    if win.current_uri.rstrip("/") == iuri.rstrip("/"):
                        btn.add_css_class("active")
                    cbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
                    cbox.set_valign(Gtk.Align.CENTER)
                    cico = make_color_icon(iicon, 16, "aero7-nav-icon", fallback=ifallback)
                    cico.set_valign(Gtk.Align.CENTER)
                    cbox.append(cico)
                    clbl = Gtk.Label(label=ilabel, xalign=0.0)
                    clbl.set_valign(Gtk.Align.CENTER)
                    clbl.set_ellipsize(Pango.EllipsizeMode.END)
                    cbox.append(clbl)
                    btn.set_child(cbox)
                    btn.connect("clicked", lambda _b, u=iuri: win.navigate(u))
                    if iuri.startswith("file://"):
                        attach_drop_target(win, btn, iuri)
                    win.nav_box.append(btn)

    add_group(
        "favorites",
        t("nav.favorites"),
        "user-bookmarks",
        "starred",
        None,
        [
            (t("place.desktop"), "user-desktop", "user-desktop", xdg["desktop"].as_uri()),
            (t("place.downloads"), "folder-download", "folder-download", xdg["downloads"].as_uri()),
            (t("place.recent"), "folder-saved-search", "folder-saved-search", fs.RECENT_URI),
        ],
        spaced=False,
        recursive_children=False,
    )
    lib_nav_items: list[tuple[str, str, str, str]] = []
    for lib in fs.load_libraries(xdg):
        lib_label = win._library_display_name(lib) if hasattr(win, "_library_display_name") else lib.name
        lib_nav_items.append((lib_label, lib.icon_name, "folder-documents", lib.uri))
    add_group(
        "libraries",
        t("nav.libraries"),
        "aero7-libraries",
        "folder-documents",
        fs.LIBRARIES_URI,
        lib_nav_items,
        spaced=True,
        recursive_children=False,
    )

    hard, rem = fs.list_computer_drives(t("place.root"))
    comp_items: list[tuple[str, str, str, str]] = [
        (f"{t('place.home')} ({xdg['home'].name})", "user-home", "user-home", xdg["home"].as_uri()),
    ]
    for drv in hard + rem:
        comp_items.append((drv.name, drv.icon_name, "drive-harddisk", drv.uri))
    add_group(
        "computer",
        t("nav.computer"),
        "computer",
        "computer",
        fs.COMPUTER_URI,
        comp_items,
        spaced=True,
        recursive_children=True,
    )

    for label, icon, uri, gap_cls in (
        (t("nav.network"), "network-workgroup", fs.NETWORK_URI, "nav-group-spaced"),
        (t("nav.trash"), trash_icon, fs.TRASH_URI, "nav-group-subspaced"),
    ):
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        row.add_css_class("aero7-nav-group-row")
        row.add_css_class(gap_cls)
        if win.current_uri == uri:
            row.add_css_class("active")
        spacer = Gtk.Box()
        spacer.set_size_request(14, -1)
        row.append(spacer)
        btn = Gtk.Button()
        btn.add_css_class("aero7-nav-group-btn")
        btn.set_hexpand(True)
        btn.set_valign(Gtk.Align.CENTER)
        btn.set_focus_on_click(False)
        inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        inner.set_valign(Gtk.Align.CENTER)
        nico = make_color_icon(icon, 16, "aero7-nav-icon")
        nico.set_valign(Gtk.Align.CENTER)
        inner.append(nico)
        nlbl = Gtk.Label(label=label, xalign=0.0)
        nlbl.set_valign(Gtk.Align.CENTER)
        nlbl.set_ellipsize(Pango.EllipsizeMode.END)
        inner.append(nlbl)
        btn.set_child(inner)
        btn.connect("clicked", lambda _b, u=uri: win.navigate(u))
        if uri == fs.TRASH_URI:
            attach_drop_target(win, btn, fs.TRASH_URI)
        row.append(btn)
        win.nav_box.append(row)


def rebuild_breadcrumbs(win: Any) -> None:
    """Build Win7 Address Bar clickable breadcrumb segments, overflow `«` menu & dropdown chevrons."""
    while child := win.crumb_box.get_first_child():
        win.crumb_box.remove(child)

    t = win.i18n.t
    crumbs: list[tuple[str, str, str | None]] = []

    if win.current_uri == fs.COMPUTER_URI:
        crumbs.append((t("nav.computer"), fs.COMPUTER_URI, None))
    elif win.current_uri == fs.LIBRARIES_URI:
        crumbs.append((t("nav.libraries"), fs.LIBRARIES_URI, None))
    elif fs.is_library_uri(win.current_uri):
        crumbs.append((t("nav.libraries"), fs.LIBRARIES_URI, None))
        crumbs.append((win._display_name_for_uri(win.current_uri), win.current_uri, None))
    elif win.current_uri == fs.TRASH_URI:
        crumbs.append((t("nav.trash"), fs.TRASH_URI, None))
    elif win.current_uri == fs.RECENT_URI:
        crumbs.append((t("nav.favorites"), fs.RECENT_URI, None))
        crumbs.append((t("place.recent"), fs.RECENT_URI, None))
    elif win.current_uri == fs.NETWORK_URI:
        crumbs.append((t("nav.network"), fs.NETWORK_URI, None))
    else:
        p_str = win._current_local_path()
        if p_str:
            rp = Path(p_str)
            home = win.xdg["home"]
            try:
                rel_home = rp.relative_to(home)
                crumbs.append((t("place.home"), home.as_uri(), str(home)))
                acc = home
                for part in rel_home.parts:
                    acc = acc / part
                    crumbs.append((part, acc.as_uri(), str(acc)))
            except ValueError:
                crumbs.append((t("nav.computer"), fs.COMPUTER_URI, None))
                crumbs.append((t("place.root"), "file:///", "/"))
                acc = Path("/")
                for part in rp.parts[1:]:
                    acc = acc / part
                    crumbs.append((part, acc.as_uri(), str(acc)))
        else:
            crumbs.append((win.current_uri, win.current_uri, None))

    # Width-aware Win7 `«` breadcrumb overflow collapse when path has >5 segments
    max_segs = 5
    try:
        addr_w = int(win.addr_box.get_width()) if hasattr(win, "addr_box") else 0
        if 0 < addr_w < 380:
            max_segs = 3
        elif 0 < addr_w < 520:
            max_segs = 4
    except Exception:
        pass
    overflow_crumbs, visible_crumbs = collapse_breadcrumb_segments(crumbs, max_visible=max_segs)

    if overflow_crumbs:
        ov_btn = Gtk.Button(label="«")
        ov_btn.add_css_class("aero7-crumb-chev")
        ov_btn.add_css_class("aero7-crumb-overflow")
        ov_btn.set_focus_on_click(False)

        def _open_overflow(anchor: Gtk.Button, hidden: list[tuple[str, str, str | None]] = overflow_crumbs) -> None:
            pop = win._new_win32_menu(anchor, min_width=190)
            for h_lbl, h_uri, _h_sp in hidden:
                pop.add_item(
                    h_lbl,
                    lambda u=h_uri: win.navigate(u),
                    icon_name=win._icon_for_uri(h_uri),
                )
            anchor.add_css_class("menu-open")
            pop.connect("closed", lambda _p: anchor.remove_css_class("menu-open"))
            pop.popup_at()

        ov_btn.connect("clicked", _open_overflow)
        win.crumb_box.append(ov_btn)
    else:
        root_chev = Gtk.Button(label="▸")
        root_chev.add_css_class("aero7-crumb-chev")
        root_chev.set_focus_on_click(False)
        root_chev.connect("clicked", win._show_root_crumb_dropdown)
        win.crumb_box.append(root_chev)

    for idx, (lbl, uri, sub_path) in enumerate(visible_crumbs):
        is_last = idx == len(visible_crumbs) - 1
        next_uri = visible_crumbs[idx + 1][1] if idx + 1 < len(visible_crumbs) else None
        btn = Gtk.Button(label=lbl)
        btn.add_css_class("aero7-crumb-btn")
        btn.set_focus_on_click(False)
        if is_last:
            btn.add_css_class("current")
        btn.connect("clicked", lambda _b, u=uri: win.navigate(u))
        win.crumb_box.append(btn)

        has_sub_menu = (not is_last) or (sub_path is not None) or (uri in (fs.COMPUTER_URI, fs.LIBRARIES_URI))
        if has_sub_menu:
            chev = Gtk.Button(label="▸")
            chev.add_css_class("aero7-crumb-chev")
            chev.set_focus_on_click(False)
            chev.connect(
                "clicked",
                lambda b, sp=sub_path, u=uri, nu=next_uri: win._show_crumb_dropdown(b, sp, u, active_uri=nu),
            )
            win.crumb_box.append(chev)

    filler = Gtk.Box()
    filler.set_hexpand(True)
    win.crumb_box.append(filler)


# ------------------------------------------------------------------
# Main Content Renderers (Computer Drives / Icon / Tiles / List / Content / Details)
# ------------------------------------------------------------------

def make_collapsible_section_header(
    title_str: str,
    expanded: bool,
    on_toggle: Callable[[], None],
) -> Gtk.Box:
    hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
    hdr.add_css_class("aero7-section-header")
    hdr.add_css_class("expanded" if expanded else "collapsed")

    btn = Gtk.Button()
    btn.add_css_class("aero7-section-toggle")
    btn.add_css_class("expanded" if expanded else "collapsed")
    btn.set_focus_on_click(False)
    inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
    arrow = Gtk.Label(label="◢" if expanded else "▸")
    arrow.add_css_class("aero7-section-arrow")
    inner.append(arrow)
    lbl = Gtk.Label(label=title_str, xalign=0.0)
    lbl.add_css_class("aero7-section-title")
    inner.append(lbl)
    btn.set_child(inner)
    btn.connect("clicked", lambda _b: on_toggle())
    hdr.append(btn)

    rule = Gtk.Box()
    rule.add_css_class("aero7-section-rule")
    rule.set_hexpand(True)
    rule.set_valign(Gtk.Align.CENTER)
    hdr.append(rule)
    return hdr


def render_computer_view(win: Any) -> None:
    cancel_inline_rename(win)
    win._grid_thumb_gen = win.thumbnailer.begin_generation("grid")
    win._entry_by_widget.clear()
    win._widget_by_uri.clear()
    if hasattr(win, "_label_by_uri"):
        win._label_by_uri.clear()
    win._active_flow = None
    win._active_listbox = None
    win._active_group_flows = []
    win._active_group_lists = []
    win._drive_cards = []
    win.content_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)

    t = win.i18n.t
    hard, rem = fs.list_computer_drives(t("place.root"))

    page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
    page.add_css_class("aero7-computer-page")

    def toggle_comp_group(gkey: str) -> None:
        win._computer_group_expanded[gkey] = not win._computer_group_expanded.get(gkey, True)
        render_computer_view(win)

    def add_section(gkey: str, title_str: str, drives: list[fs.DriveEntry]) -> None:
        if not drives:
            return
        expanded = win._computer_group_expanded.get(gkey, True)
        page.append(
            make_collapsible_section_header(
                title_str,
                expanded,
                lambda k=gkey: toggle_comp_group(k),
            )
        )
        if not expanded:
            return

        flow = Gtk.FlowBox()
        flow.set_selection_mode(Gtk.SelectionMode.NONE)
        flow.set_column_spacing(12)
        flow.set_row_spacing(8)
        flow.set_halign(Gtk.Align.START)
        flow.set_margin_start(14)

        for drv in drives:
            card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            card.add_css_class("aero7-drive-tile")
            if win.single_click_open:
                card.add_css_class("single-click-open")
            if win.selected_drive is not None and win.selected_drive.uri == drv.uri:
                card.add_css_class("selected")
            ico = make_color_icon(drv.icon_name, 48, "aero7-file-icon")
            ico.set_valign(Gtk.Align.CENTER)
            card.append(ico)

            info_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            info_col.set_valign(Gtk.Align.CENTER)
            name_lbl = Gtk.Label(label=drv.name, xalign=0.0)
            name_lbl.add_css_class("aero7-file-label")
            name_lbl.set_ellipsize(Pango.EllipsizeMode.END)
            name_lbl.set_max_width_chars(26)
            info_col.append(name_lbl)

            pbar = Gtk.ProgressBar()
            pbar.add_css_class("aero7-drive-bar")
            pbar.set_size_request(150, 15)
            pbar.set_halign(Gtk.Align.START)
            frac = drv.used_fraction
            if frac >= 0.90:
                pbar.add_css_class("critical")
            pbar.set_fraction(frac)
            info_col.append(pbar)

            space_lbl = Gtk.Label(
                label=t("computer.free_of", free=fs.format_size(drv.free_bytes), total=fs.format_size(drv.total_bytes)),
                xalign=0.0,
            )
            space_lbl.add_css_class("aero7-file-sublabel")
            info_col.append(space_lbl)

            card.append(info_col)

            click = Gtk.GestureClick()
            click.set_button(1)
            click.connect("pressed", lambda g, n, x, y, d=drv, c=card: on_drive_tile_click(win, g, n, x, y, d, c))
            card.add_controller(click)

            rclick = Gtk.GestureClick()
            rclick.set_button(3)
            rclick.connect("pressed", lambda g, n, x, y, d=drv, c=card: on_drive_tile_right_click(win, g, n, x, y, d, c))
            card.add_controller(rclick)

            attach_drop_target(win, card, drv.uri)
            win._drive_cards.append((drv, card))
            flow.append(card)
        page.append(flow)

    add_section("hard", t("computer.hard_drives", n=len(hard)), hard)
    add_section("removable", t("computer.removable", n=len(rem)), rem)
    win.content_scroll.set_child(page)


def on_drive_tile_click(
    win: Any,
    _gesture: Any,
    n_press: int,
    _x: float,
    _y: float,
    drv: fs.DriveEntry,
    card: Gtk.Widget,
) -> None:
    win.selected_drive = drv
    for _d, w in win._drive_cards:
        if w is card:
            w.add_css_class("selected")
        else:
            w.remove_css_class("selected")
    win._update_details_pane()
    if (win.single_click_open and n_press == 1) or n_press == 2:
        if win.open_in_new_window:
            win._open_in_new_window(drv.uri)
        else:
            win.navigate(drv.uri)


def on_drive_tile_right_click(
    win: Any,
    gesture: Any,
    _n_press: int,
    x: float,
    y: float,
    drv: fs.DriveEntry,
    card: Gtk.Widget,
) -> None:
    gesture.set_state(Gtk.EventSequenceState.CLAIMED)
    win.selected_drive = drv
    for _d, w in win._drive_cards:
        if w is card:
            w.add_css_class("selected")
        else:
            w.remove_css_class("selected")
    win._update_details_pane()
    win._show_drive_context_menu(card, x, y, drv)


def partition_entries_into_groups(win: Any, entries: list[fs.FileEntry]) -> list[tuple[str, str, list[fs.FileEntry]]]:
    buckets = _grouping.group_entries(
        entries,
        getattr(win, "group_by", "none"),
        translate=win.i18n.t,
    )
    return [(b.key, b.label, b.entries) for b in buckets]


def update_library_header_pane(win: Any) -> None:
    """Render/update Win7 Library Header Pane (`<Name> library` | `Includes: N locations` | `Arrange by:`)."""
    pane = getattr(win, "library_header_pane", None)
    if pane is None:
        return
    if not fs.is_library_uri(win.current_uri):
        pane.set_visible(False)
        return
    lib_id = fs.library_id_from_uri(win.current_uri)
    lib = fs.get_library(lib_id, xdg=win.xdg) if lib_id else None
    if lib is None:
        pane.set_visible(False)
        return

    while ch := pane.get_first_child():
        pane.remove(ch)

    t = win.i18n.t
    lib_name = win._library_display_name(lib) if hasattr(win, "_library_display_name") else lib.name

    left_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
    left_col.set_hexpand(True)
    left_col.set_valign(Gtk.Align.CENTER)

    title_lbl = Gtk.Label(label=t("lib.title_suffix", name=lib_name), xalign=0.0)
    title_lbl.add_css_class("aero7-library-title")
    title_lbl.set_ellipsize(Pango.EllipsizeMode.END)
    left_col.append(title_lbl)

    inc_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
    inc_row.set_valign(Gtk.Align.CENTER)
    inc_lbl = Gtk.Label(label=t("lib.includes_lbl"), xalign=0.0)
    inc_lbl.add_css_class("aero7-library-sub")
    inc_row.append(inc_lbl)

    n_locs = len(lib.locations)
    loc_text = t("lib.one_location") if n_locs == 1 else t("lib.n_locations", n=n_locs)
    loc_btn = Gtk.Button(label=loc_text)
    loc_btn.add_css_class("aero7-library-link-btn")
    loc_btn.set_focus_on_click(False)
    loc_btn.connect("clicked", lambda _b, target_lib=lib: win._show_library_locations_dialog(target_lib))
    inc_row.append(loc_btn)
    left_col.append(inc_row)
    pane.append(left_col)

    # Right-aligned Arrange by: selector (Folder / Date modified / Type / Name)
    arrange_mode = getattr(win, "_library_arrange_by", "folder")
    arrange_labels = {
        "folder": t("lib.arrange_folder"),
        "mtime": t("sort.modified"),
        "type": t("sort.type"),
        "name": t("sort.name"),
    }
    right_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
    right_row.set_halign(Gtk.Align.END)
    right_row.set_valign(Gtk.Align.CENTER)

    arr_lbl = Gtk.Label(label=t("lib.arrange_by_lbl"), xalign=1.0)
    arr_lbl.add_css_class("aero7-library-sub")
    right_row.append(arr_lbl)

    arr_btn = Gtk.Button()
    arr_btn.add_css_class("aero7-library-arrange-btn")
    arr_btn.set_focus_on_click(False)
    arr_inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
    arr_inner.append(Gtk.Label(label=arrange_labels.get(arrange_mode, arrange_labels["folder"])))
    arr_inner.append(Gtk.Label(label="▾"))
    arr_btn.set_child(arr_inner)

    def _open_arrange_menu(anchor: Gtk.Button) -> None:
        pop = win._new_win32_menu(anchor, min_width=164)
        for mode_id in ("folder", "mtime", "type", "name"):
            pop.add_item(
                arrange_labels[mode_id],
                lambda m=mode_id: win._set_library_arrange_by(m),
                radio=(arrange_mode == mode_id),
            )
        anchor.add_css_class("menu-open")
        pop.connect("closed", lambda _p: anchor.remove_css_class("menu-open"))
        pop.popup_at()

    arr_btn.connect("clicked", _open_arrange_menu)
    right_row.append(arr_btn)
    pane.append(right_row)
    pane.set_visible(True)


def render_file_view(win: Any) -> None:
    cancel_slow_rename_timer(win)
    cancel_inline_rename(win)
    update_library_header_pane(win)
    win._grid_thumb_gen = win.thumbnailer.begin_generation("grid")
    win._entry_by_widget.clear()
    win._widget_by_uri.clear()
    if hasattr(win, "_label_by_uri"):
        win._label_by_uri.clear()
    win._active_flow = None
    win._active_listbox = None
    win._active_group_flows = []
    win._active_group_lists = []
    win.selected_entries = []

    if win.view_mode == "list" and win.group_by == "none":
        win.content_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.NEVER)
    else:
        win.content_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)

    if not win.filtered_entries:
        msg_key = "empty.folder"
        if win.search_query:
            msg_key = "empty.search"
        elif win.current_uri == fs.TRASH_URI:
            msg_key = "empty.trash"
        elif win.current_uri == fs.NETWORK_URI:
            msg_key = "empty.network"
        empty = Gtk.Label(label=win.i18n.t(msg_key))
        empty.add_css_class("aero7-empty-label")
        empty.set_valign(Gtk.Align.START)
        empty.set_halign(Gtk.Align.CENTER)
        win.content_scroll.set_child(empty)
        return

    if win.group_by != "none":
        render_grouped_view(win)
        return

    if win.view_mode == "details":
        render_details_view(win)
    elif win.view_mode == "content":
        render_content_view(win)
    elif win.view_mode == "list":
        render_list_view(win)
    else:
        render_flow_view(win)


def render_grouped_view(win: Any) -> None:
    is_details = win.view_mode == "details"
    outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0 if is_details else 10)
    outer.add_css_class("aero7-grouped-page")
    if is_details:
        outer.add_css_class("aero7-grouped-details")

    buckets = _grouping.group_entries(
        win.filtered_entries,
        getattr(win, "group_by", "none"),
        translate=win.i18n.t,
    )
    visible_plan = _grouping.filter_visible_entries(buckets, win._group_collapsed)

    shared_col_cells: dict[str, list[Gtk.Widget]] | None = None
    if is_details:
        hdr_bar, shared_col_cells = _build_details_header_bar(win)
        outer.append(hdr_bar)
        sections_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        sections_box.add_css_class("aero7-grouped-details-body")
        outer.append(sections_box)
    else:
        sections_box = outer

    def toggle_group(gkey: str) -> None:
        _grouping.toggle_group_collapse(win._group_collapsed, gkey)
        if hasattr(win, "_schedule_save_prefs"):
            win._schedule_save_prefs()
        render_file_view(win)

    for bucket, expanded, gentries in visible_plan:
        sections_box.append(
            make_collapsible_section_header(
                bucket.header_text,
                expanded,
                lambda k=bucket.key: toggle_group(k),
            )
        )
        if not expanded:
            continue
        if is_details:
            sections_box.append(
                build_details_widget(
                    win,
                    gentries,
                    grouped=True,
                    show_header=False,
                    shared_col_cells=shared_col_cells,
                )
            )
        elif win.view_mode == "content":
            sections_box.append(build_content_listbox(win, gentries, grouped=True))
        else:
            sections_box.append(build_flow_widget(win, gentries, grouped=True))

    win.content_scroll.set_child(outer)


def make_thumb_frame(
    win: Any,
    tex: Gdk.Texture,
    target_px: int,
    *,
    is_video: bool = False,
    expand_v: bool = False,
    icon_name: str | None = None,
) -> Gtk.Widget:
    pic = Gtk.Picture.new_for_paintable(tex)
    pic.set_can_shrink(True)
    if hasattr(pic, "set_content_fit"):
        pic.set_content_fit(Gtk.ContentFit.CONTAIN)
    if expand_v:
        pic.set_vexpand(True)
        pic.set_size_request(min(target_px, 180), min(target_px, 160))
    else:
        pic.set_size_request(target_px, target_px)

    frame = Gtk.Box()
    frame.add_css_class("aero7-thumb-frame")
    if is_video:
        frame.add_css_class("aero7-video-thumb")
    frame.set_halign(Gtk.Align.CENTER)
    frame.set_valign(Gtk.Align.CENTER)
    if expand_v:
        frame.set_vexpand(True)

    if is_video and target_px >= 48:
        ov = Gtk.Overlay()
        ov.set_child(pic)
        badge = Gtk.Label(label="▶")
        badge.add_css_class("aero7-video-badge")
        badge.set_halign(Gtk.Align.END)
        badge.set_valign(Gtk.Align.END)
        badge.set_can_target(False)
        ov.add_overlay(badge)
        frame.append(ov)
    elif (not is_video) and win.show_file_icon_on_thumb and icon_name and target_px >= 48 and not expand_v:
        ov = Gtk.Overlay()
        ov.set_child(pic)
        badge_ico = make_color_icon(icon_name, 16, "aero7-thumb-type-badge")
        badge_ico.set_halign(Gtk.Align.END)
        badge_ico.set_valign(Gtk.Align.END)
        badge_ico.set_can_target(False)
        ov.add_overlay(badge_ico)
        frame.append(ov)
    else:
        frame.append(pic)
    return frame


def make_entry_visual(
    win: Any,
    entry: fs.FileEntry,
    icon_px: int,
    *,
    scope: str = "grid",
    generation: int | None = None,
) -> Gtk.Widget:
    if (
        icon_px >= 32
        and not entry.is_dir
        and entry.path
        and classify_media_kind(entry.path, entry.content_type) is not None
    ):
        is_vid = is_video_file(entry.path, entry.content_type)
        cached_tex = win.thumbnailer.lookup_memory(entry.path, entry.mtime, icon_px)
        if cached_tex is not None:
            return make_thumb_frame(win, cached_tex, icon_px, is_video=is_vid, icon_name=entry.icon_name)

        stack = Gtk.Stack()
        stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        stack.set_transition_duration(120)
        stack.set_size_request(icon_px, icon_px)
        stack.set_halign(Gtk.Align.CENTER)
        stack.set_valign(Gtk.Align.CENTER)
        placeholder = make_color_icon(entry.icon_name, icon_px, "aero7-file-icon")
        stack.add_named(placeholder, "icon")
        stack.set_visible_child_name("icon")

        def _on_thumb_ready(tex: Gdk.Texture | None) -> None:
            if tex is None:
                return
            try:
                if stack.get_root() is None:
                    return
                if stack.get_child_by_name("thumb") is not None:
                    return
                frame = make_thumb_frame(win, tex, icon_px, is_video=is_vid, icon_name=entry.icon_name)
                stack.add_named(frame, "thumb")
                stack.set_visible_child_name("thumb")
            except Exception:
                pass

        win.thumbnailer.request_async(
            entry.path,
            entry.mtime,
            icon_px,
            _on_thumb_ready,
            file_size=entry.size,
            content_type=entry.content_type,
            scope=scope,
            generation=generation,
        )
        return stack
    return make_color_icon(entry.icon_name, icon_px, "aero7-file-icon")


def build_flow_widget(win: Any, entries: list[fs.FileEntry], *, grouped: bool = False) -> Gtk.FlowBox:
    icon_px = dict((m[0], m[1]) for m in win.VIEW_MODES).get(win.view_mode, 96)
    is_tiles = win.view_mode == "tiles"
    is_small = win.view_mode == "small"
    is_list = win.view_mode == "list"

    flow = Gtk.FlowBox()
    flow.add_css_class("aero7-icon-flow")
    if win.single_click_open:
        flow.add_css_class("single-click-open")
    if is_list:
        flow.add_css_class("aero7-list-flow")
        if not grouped:
            flow.set_orientation(Gtk.Orientation.VERTICAL)
            flow.set_vexpand(True)
            flow.set_halign(Gtk.Align.START)
            flow.set_valign(Gtk.Align.FILL)
        else:
            flow.set_valign(Gtk.Align.START)
    else:
        flow.set_valign(Gtk.Align.START)

    flow.set_selection_mode(Gtk.SelectionMode.MULTIPLE)
    flow.set_activate_on_single_click(win.single_click_open)
    flow.set_homogeneous(True)
    if is_list or is_small:
        flow.set_row_spacing(2)
        flow.set_column_spacing(10)
        flow.set_min_children_per_line(1)
        flow.set_max_children_per_line(40 if is_list else 18)
    elif is_tiles:
        flow.set_row_spacing(6)
        flow.set_column_spacing(10)
        flow.set_min_children_per_line(1)
        flow.set_max_children_per_line(12)
    else:
        flow.set_row_spacing(12 if icon_px >= 96 else 8)
        flow.set_column_spacing(14 if icon_px >= 96 else 10)
        flow.set_min_children_per_line(1)
        flow.set_max_children_per_line(4 if icon_px >= 256 else 16)

    for entry in entries:
        disp = win._entry_label(entry)
        if is_list or is_small:
            item = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            item.set_size_request(192 if is_list else 166, 22)
            item.set_valign(Gtk.Align.CENTER)
            ico = make_color_icon(entry.icon_name, 16, "aero7-file-icon")
            ico.set_valign(Gtk.Align.CENTER)
            item.append(ico)
            lbl = Gtk.Label(label=disp, xalign=0.0)
            lbl.add_css_class("aero7-file-label")
            lbl.set_valign(Gtk.Align.CENTER)
            lbl.set_ellipsize(Pango.EllipsizeMode.END)
            lbl.set_max_width_chars(24 if is_list else 20)
            item.append(lbl)
        elif is_tiles:
            item = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            item.set_size_request(234, 54)
            vis = make_entry_visual(win, entry, icon_px, scope="grid", generation=win._grid_thumb_gen)
            vis.set_valign(Gtk.Align.CENTER)
            item.append(vis)
            col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
            col.set_valign(Gtk.Align.CENTER)
            lbl = Gtk.Label(label=disp, xalign=0.0)
            lbl.add_css_class("aero7-file-label")
            lbl.set_ellipsize(Pango.EllipsizeMode.END)
            lbl.set_max_width_chars(22)
            col.append(lbl)
            tlbl = Gtk.Label(label=win.i18n.t(entry.type_key), xalign=0.0)
            tlbl.add_css_class("aero7-file-sublabel")
            tlbl.set_ellipsize(Pango.EllipsizeMode.END)
            col.append(tlbl)
            if not entry.is_dir:
                slbl = Gtk.Label(label=fs.format_size(entry.size), xalign=0.0)
                slbl.add_css_class("aero7-file-sublabel")
                slbl.set_ellipsize(Pango.EllipsizeMode.END)
                col.append(slbl)
            item.append(col)
        else:
            cell_w = 276 if icon_px >= 256 else (112 if icon_px >= 96 else 86)
            item = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5 if icon_px >= 96 else 4)
            item.set_size_request(cell_w, -1)
            item.set_halign(Gtk.Align.CENTER)
            vis = make_entry_visual(win, entry, icon_px, scope="grid", generation=win._grid_thumb_gen)
            vis.set_halign(Gtk.Align.CENTER)
            item.append(vis)

            lbl = Gtk.Label(label=disp)
            lbl.add_css_class("aero7-file-label")
            lbl.set_justify(Gtk.Justification.CENTER)
            lbl.set_wrap(True)
            lbl.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
            lbl.set_lines(2)
            lbl.set_ellipsize(Pango.EllipsizeMode.END)
            lbl.set_max_width_chars(26 if icon_px >= 256 else (14 if icon_px >= 96 else 12))
            item.append(lbl)

        child = Gtk.FlowBoxChild()
        child.set_child(item)
        win._entry_by_widget[child] = entry
        win._widget_by_uri[entry.uri] = child
        if hasattr(win, "_label_by_uri"):
            win._label_by_uri[entry.uri] = lbl

        rc = Gtk.GestureClick()
        rc.set_button(3)
        rc.connect("pressed", win._on_item_right_click, entry, flow, child)
        child.add_controller(rc)

        _attach_slow_rename_click(win, child, entry)

        attach_drag_source(win, child, entry)
        if entry.is_dir and entry.path and win.current_uri != fs.TRASH_URI:
            attach_drop_target(win, child, entry.uri)

        flow.append(child)

    flow.connect("selected-children-changed", win._on_flow_selection_changed)
    flow.connect("child-activated", win._on_flow_activated)
    if grouped:
        win._active_group_flows.append(flow)
    else:
        win._active_flow = flow
    return flow


def render_flow_view(win: Any) -> None:
    win.content_scroll.set_child(build_flow_widget(win, win.filtered_entries, grouped=False))


def render_list_view(win: Any) -> None:
    win.content_scroll.set_child(build_flow_widget(win, win.filtered_entries, grouped=False))


def build_content_listbox(win: Any, entries: list[fs.FileEntry], *, grouped: bool = False) -> Gtk.ListBox:
    t = win.i18n.t
    lb = Gtk.ListBox()
    lb.add_css_class("aero7-content-list")
    if win.single_click_open:
        lb.add_css_class("single-click-open")
    lb.set_selection_mode(Gtk.SelectionMode.MULTIPLE)
    lb.set_activate_on_single_click(win.single_click_open)

    for entry in entries:
        row_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        row_box.add_css_class("aero7-content-row")
        row_box.set_valign(Gtk.Align.CENTER)

        vis = make_entry_visual(win, entry, 32, scope="grid", generation=win._grid_thumb_gen)
        vis.set_valign(Gtk.Align.CENTER)
        row_box.append(vis)

        left_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        left_col.set_hexpand(True)
        left_col.set_valign(Gtk.Align.CENTER)
        nlbl = Gtk.Label(label=win._entry_label(entry), xalign=0.0)
        nlbl.add_css_class("aero7-file-label")
        nlbl.set_ellipsize(Pango.EllipsizeMode.END)
        left_col.append(nlbl)

        type_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        tk = Gtk.Label(label=t("details.type_lbl"), xalign=0.0)
        tk.add_css_class("aero7-content-key")
        tv = Gtk.Label(label=t(entry.type_key), xalign=0.0)
        tv.add_css_class("aero7-file-sublabel")
        tv.set_ellipsize(Pango.EllipsizeMode.END)
        type_row.append(tk)
        type_row.append(tv)
        left_col.append(type_row)
        row_box.append(left_col)

        right_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        right_col.set_size_request(230, -1)
        right_col.set_valign(Gtk.Align.CENTER)

        mod_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        mk = Gtk.Label(label=t("details.mod_lbl"), xalign=0.0)
        mk.add_css_class("aero7-content-key")
        mv = Gtk.Label(label=fs.format_mtime(entry.mtime) or "—", xalign=0.0)
        mv.add_css_class("aero7-content-val")
        mv.set_ellipsize(Pango.EllipsizeMode.END)
        mod_row.append(mk)
        mod_row.append(mv)
        right_col.append(mod_row)

        if not entry.is_dir:
            sz_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
            sk = Gtk.Label(label=t("details.size_lbl"), xalign=0.0)
            sk.add_css_class("aero7-content-key")
            sv = Gtk.Label(label=fs.format_size(entry.size), xalign=0.0)
            sv.add_css_class("aero7-content-val")
            sz_row.append(sk)
            sz_row.append(sv)
            right_col.append(sz_row)
        row_box.append(right_col)

        row = Gtk.ListBoxRow()
        row.set_child(row_box)
        win._entry_by_widget[row] = entry
        win._widget_by_uri[entry.uri] = row
        if hasattr(win, "_label_by_uri"):
            win._label_by_uri[entry.uri] = nlbl

        rc = Gtk.GestureClick()
        rc.set_button(3)
        rc.connect("pressed", win._on_details_right_click, entry, lb, row)
        row.add_controller(rc)

        _attach_slow_rename_click(win, row, entry)

        attach_drag_source(win, row, entry)
        if entry.is_dir and entry.path and win.current_uri != fs.TRASH_URI:
            attach_drop_target(win, row, entry.uri)

        lb.append(row)

    lb.connect("selected-rows-changed", win._on_details_selection_changed)
    lb.connect("row-activated", win._on_details_activated)
    if grouped:
        win._active_group_lists.append(lb)
    else:
        win._active_listbox = lb
    return lb


def render_content_view(win: Any) -> None:
    win.content_scroll.set_child(build_content_listbox(win, win.filtered_entries, grouped=False))


def _resolve_details_columns(win: Any) -> tuple[list[str], dict[str, tuple[str, bool]]]:
    t = win.i18n.t
    is_trash = win.current_uri == fs.TRASH_URI
    all_col_defs = {
        "name": (t("col.name"), True),
        "orig_loc": (t("col.orig_loc"), False),
        "del_date": (t("col.del_date"), False),
        "mtime": (t("col.modified"), False),
        "type": (t("col.item_type") if is_trash else t("col.type"), False),
        "size": (t("col.size"), False),
        "perms": (t("col.perms"), False),
    }
    active_cols = [c for c in win.visible_cols if c in all_col_defs]
    if "name" not in active_cols:
        active_cols.insert(0, "name")
    return active_cols, all_col_defs


def _build_details_header_bar(
    win: Any,
    col_cells: dict[str, list[Gtk.Widget]] | None = None,
) -> tuple[Gtk.Box, dict[str, list[Gtk.Widget]]]:
    active_cols, all_col_defs = _resolve_details_columns(win)
    cells = col_cells if col_cells is not None else {k: [] for k in active_cols}
    for k in active_cols:
        cells.setdefault(k, [])

    hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
    hdr.add_css_class("aero7-details-header")
    hdr_rc = Gtk.GestureClick()
    hdr_rc.set_button(3)
    hdr_rc.connect("pressed", lambda g, _n, x, y: (g.set_state(Gtk.EventSequenceState.CLAIMED), win._show_columns_menu(hdr, x, y)))
    hdr.add_controller(hdr_rc)

    for key in active_cols:
        label, expand = all_col_defs[key]
        width = win.col_widths.get(key, 140)
        arrow = (" ▲" if win.sort_asc else " ▼") if win.sort_by == key else ""
        btn = Gtk.Button(label=f"{label}{arrow}")
        btn.add_css_class("aero7-col-btn")
        btn.add_css_class(f"col-{key}")
        btn.set_focus_on_click(False)
        if win.sort_by == key:
            btn.add_css_class("sorted")
        hdr_lbl = btn.get_child()
        if hdr_lbl is not None:
            hdr_lbl.set_xalign(0.0 if key != "size" else 1.0)
            hdr_lbl.set_valign(Gtk.Align.CENTER)
        btn.set_size_request(width, -1)
        btn.set_hexpand(expand and len(active_cols) == 1)
        btn.set_halign(Gtk.Align.FILL)
        if key in ("name", "mtime", "type", "size", "orig_loc", "del_date"):
            btn.connect("clicked", lambda _b, k=key: win._toggle_sort(k))
        cells[key].append(btn)
        hdr.append(btn)

        resizer = Gtk.Box()
        resizer.add_css_class("aero7-col-resizer")
        resizer.set_size_request(5, -1)
        resizer.set_cursor_from_name("col-resize")
        drag = Gtk.GestureDrag()
        drag.set_button(1)
        start_w_ref = [width]

        def _on_col_drag_begin(_g: Any, _x: float, _y: float, k: str = key, b: Gtk.Button = btn, ref: list[int] = start_w_ref) -> None:
            cur = b.get_width()
            ref[0] = cur if cur > 0 else win.col_widths.get(k, 140)

        def _on_col_drag_update(_g: Any, ox: float, _oy: float, k: str = key, ref: list[int] = start_w_ref) -> None:
            nw = max(64, min(620, int(round(ref[0] + ox))))
            if nw != win.col_widths.get(k):
                win.col_widths[k] = nw
                for w in cells[k]:
                    w.set_size_request(nw, -1)

        def _on_col_drag_end(*_a: Any) -> None:
            if hasattr(win, "_schedule_save_prefs"):
                win._schedule_save_prefs()

        drag.connect("drag-begin", _on_col_drag_begin)
        drag.connect("drag-update", _on_col_drag_update)
        drag.connect("drag-end", _on_col_drag_end)
        resizer.add_controller(drag)
        hdr.append(resizer)

    hdr_tail = Gtk.Box()
    hdr_tail.set_hexpand(True)
    hdr.append(hdr_tail)
    return hdr, cells


def build_details_widget(
    win: Any,
    entries: list[fs.FileEntry],
    *,
    grouped: bool = False,
    show_header: bool = True,
    shared_col_cells: dict[str, list[Gtk.Widget]] | None = None,
) -> Gtk.Box:
    t = win.i18n.t
    wrapper = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)

    active_cols, _all_col_defs = _resolve_details_columns(win)
    col_cells: dict[str, list[Gtk.Widget]] = (
        shared_col_cells if shared_col_cells is not None else {k: [] for k in active_cols}
    )
    for k in active_cols:
        col_cells.setdefault(k, [])

    if show_header:
        hdr, col_cells = _build_details_header_bar(win, col_cells)
        wrapper.append(hdr)

    lb = Gtk.ListBox()
    lb.add_css_class("aero7-details-list")
    if win.single_click_open:
        lb.add_css_class("single-click-open")
    lb.set_selection_mode(Gtk.SelectionMode.MULTIPLE)
    lb.set_activate_on_single_click(win.single_click_open)

    for entry in entries:
        row_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        row_box.set_valign(Gtk.Align.FILL)
        row_name_lbl: Gtk.Label | None = None

        for key in active_cols:
            width = win.col_widths.get(key, 140)
            is_sorted_col = win.sort_by == key
            if key == "name":
                name_cell = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
                name_cell.add_css_class("aero7-details-name-cell")
                if is_sorted_col:
                    name_cell.add_css_class("sorted-col")
                name_cell.set_size_request(width, -1)
                name_cell.set_valign(Gtk.Align.FILL)
                eico = make_color_icon(entry.icon_name, 16, "aero7-nav-icon")
                eico.set_valign(Gtk.Align.CENTER)
                name_cell.append(eico)
                nlbl = Gtk.Label(label=win._entry_label(entry), xalign=0.0)
                nlbl.add_css_class("aero7-file-label")
                nlbl.set_valign(Gtk.Align.CENTER)
                nlbl.set_ellipsize(Pango.EllipsizeMode.END)
                name_cell.append(nlbl)
                row_name_lbl = nlbl
                col_cells[key].append(name_cell)
                row_box.append(name_cell)
            elif key == "orig_loc":
                olbl = Gtk.Label(label=fs.format_trash_original_location(entry.trash_orig_path), xalign=0.0)
                olbl.add_css_class("aero7-file-sublabel")
                olbl.add_css_class("aero7-details-cell")
                if is_sorted_col:
                    olbl.add_css_class("sorted-col")
                olbl.set_valign(Gtk.Align.FILL)
                olbl.set_size_request(width, -1)
                olbl.set_ellipsize(Pango.EllipsizeMode.END)
                col_cells[key].append(olbl)
                row_box.append(olbl)
            elif key == "del_date":
                dlbl = Gtk.Label(label=fs.format_trash_deletion_date(entry.trash_deletion_date), xalign=0.0)
                dlbl.add_css_class("aero7-file-sublabel")
                dlbl.add_css_class("aero7-details-cell")
                if is_sorted_col:
                    dlbl.add_css_class("sorted-col")
                dlbl.set_valign(Gtk.Align.FILL)
                dlbl.set_size_request(width, -1)
                dlbl.set_ellipsize(Pango.EllipsizeMode.END)
                col_cells[key].append(dlbl)
                row_box.append(dlbl)
            elif key == "mtime":
                mlbl = Gtk.Label(label=fs.format_mtime(entry.mtime), xalign=0.0)
                mlbl.add_css_class("aero7-file-sublabel")
                mlbl.add_css_class("aero7-details-cell")
                if is_sorted_col:
                    mlbl.add_css_class("sorted-col")
                mlbl.set_valign(Gtk.Align.FILL)
                mlbl.set_size_request(width, -1)
                mlbl.set_ellipsize(Pango.EllipsizeMode.END)
                col_cells[key].append(mlbl)
                row_box.append(mlbl)
            elif key == "type":
                tlbl = Gtk.Label(label=t(entry.type_key), xalign=0.0)
                tlbl.add_css_class("aero7-file-sublabel")
                tlbl.add_css_class("aero7-details-cell")
                if is_sorted_col:
                    tlbl.add_css_class("sorted-col")
                tlbl.set_valign(Gtk.Align.FILL)
                tlbl.set_size_request(width, -1)
                tlbl.set_ellipsize(Pango.EllipsizeMode.END)
                col_cells[key].append(tlbl)
                row_box.append(tlbl)
            elif key == "size":
                sz_txt = "" if entry.is_dir else fs.format_size(entry.size)
                slbl = Gtk.Label(label=sz_txt, xalign=1.0)
                slbl.add_css_class("aero7-file-sublabel")
                slbl.add_css_class("aero7-details-cell-size")
                if is_sorted_col:
                    slbl.add_css_class("sorted-col")
                slbl.set_valign(Gtk.Align.FILL)
                slbl.set_size_request(width, -1)
                slbl.set_ellipsize(Pango.EllipsizeMode.END)
                col_cells[key].append(slbl)
                row_box.append(slbl)
            elif key == "perms":
                perm_str = ""
                if entry.path:
                    try:
                        perm_str = stat.filemode(os.lstat(entry.path).st_mode)[1:]
                    except OSError:
                        perm_str = ""
                plbl = Gtk.Label(label=perm_str, xalign=0.0)
                plbl.add_css_class("aero7-file-sublabel")
                plbl.add_css_class("aero7-details-cell")
                if is_sorted_col:
                    plbl.add_css_class("sorted-col")
                plbl.set_valign(Gtk.Align.FILL)
                plbl.set_size_request(width, -1)
                plbl.set_ellipsize(Pango.EllipsizeMode.END)
                col_cells[key].append(plbl)
                row_box.append(plbl)

            spacer = Gtk.Box()
            spacer.set_size_request(5, -1)
            row_box.append(spacer)

        row_tail = Gtk.Box()
        row_tail.set_hexpand(True)
        row_box.append(row_tail)

        row = Gtk.ListBoxRow()
        row.set_child(row_box)
        win._entry_by_widget[row] = entry
        win._widget_by_uri[entry.uri] = row
        if row_name_lbl is not None and hasattr(win, "_label_by_uri"):
            win._label_by_uri[entry.uri] = row_name_lbl

        rc = Gtk.GestureClick()
        rc.set_button(3)
        rc.connect("pressed", win._on_details_right_click, entry, lb, row)
        row.add_controller(rc)

        _attach_slow_rename_click(win, row, entry)

        attach_drag_source(win, row, entry)
        if entry.is_dir and entry.path and win.current_uri != fs.TRASH_URI:
            attach_drop_target(win, row, entry.uri)

        lb.append(row)

    lb.connect("selected-rows-changed", win._on_details_selection_changed)
    lb.connect("row-activated", win._on_details_activated)
    if grouped:
        win._active_group_lists.append(lb)
    else:
        win._active_listbox = lb
    wrapper.append(lb)
    return wrapper


def render_details_view(win: Any) -> None:
    win.content_scroll.set_child(build_details_widget(win, win.filtered_entries, grouped=False))


# ------------------------------------------------------------------
# In-Place Inline F2 Rename, Slow Double-Click Rename & 800ms Type-Ahead Helpers
# ------------------------------------------------------------------

SLOW_RENAME_DELAY_MS = 550
TYPE_AHEAD_TIMEOUT_MS = 800


class TypeAheadBuffer:
    """
    Windows 7 Explorer 800ms incremental type-ahead jump state machine.

    - Typing distinct characters within 800ms builds a case-insensitive prefix (`r` -> `re` -> `rep`).
    - Repeating the same single character within 800ms cycles to the next visible item starting with
      that character, wrapping around cleanly.
    - After 800ms of inactivity, the prefix buffer resets automatically.
    """

    def __init__(self, timeout_ms: int = TYPE_AHEAD_TIMEOUT_MS) -> None:
        self.timeout_sec: float = max(0.05, float(timeout_ms) / 1000.0)
        self._buffer: str = ""
        self._last_ts: float = 0.0

    @property
    def buffer(self) -> str:
        return self._buffer

    def reset(self) -> None:
        self._buffer = ""
        self._last_ts = 0.0

    def push(
        self,
        char: str,
        items: Sequence[tuple[str, str]],
        *,
        current_uri: str | None = None,
        now: float | None = None,
    ) -> str | None:
        """
        Feed one printable character against ordered `(display_name, uri)` pairs.
        Returns the matched item's URI or None if no item matches.
        """
        if not char or not items:
            return None
        ts = time.monotonic() if now is None else float(now)
        if self._buffer and (ts - self._last_ts) > self.timeout_sec:
            self._buffer = ""
        self._last_ts = ts

        ch = char.lower()
        norm_items = [(str(name or "").lower(), uri) for name, uri in items]

        # Repeated single character -> cycle through items starting with `ch`
        if self._buffer == ch and len(ch) == 1:
            matches = [uri for lname, uri in norm_items if lname.startswith(ch)]
            if not matches:
                return None
            if current_uri in matches:
                next_idx = (matches.index(current_uri) + 1) % len(matches)
                return matches[next_idx]
            return matches[0]

        candidate = self._buffer + ch
        for lname, uri in norm_items:
            if lname.startswith(candidate):
                self._buffer = candidate
                return uri

        if self._buffer and len(ch) == 1:
            matches = [uri for lname, uri in norm_items if lname.startswith(ch)]
            if matches:
                self._buffer = ch
                if current_uri in matches:
                    return matches[(matches.index(current_uri) + 1) % len(matches)]
                return matches[0]
        return None


def cancel_slow_rename_timer(win: Any) -> None:
    """Cancel any pending 550ms slow-double-click inline rename timer."""
    sid = getattr(win, "_slow_rename_timer_id", 0)
    if sid:
        try:
            GLib.source_remove(sid)
        except Exception:
            pass
        win._slow_rename_timer_id = 0
    if hasattr(win, "_slow_rename_uri"):
        win._slow_rename_uri = None


def schedule_slow_inline_rename(win: Any, entry: fs.FileEntry) -> bool:
    """Start the classic Win7 550ms inline-rename timer on an already-selected single item."""
    cancel_slow_rename_timer(win)
    if getattr(win, "_destroyed", False):
        return False
    if getattr(win, "single_click_open", False):
        return False
    if win.current_uri in (fs.TRASH_URI, fs.COMPUTER_URI, fs.LIBRARIES_URI, fs.NETWORK_URI):
        return False
    if getattr(win, "_inline_rename_state", None) is not None:
        return False
    sel = getattr(win, "selected_entries", [])
    if len(sel) != 1 or sel[0].uri != entry.uri:
        return False

    win._slow_rename_uri = entry.uri

    def _fire_rename() -> bool:
        win._slow_rename_timer_id = 0
        expected_uri = getattr(win, "_slow_rename_uri", None)
        win._slow_rename_uri = None
        if getattr(win, "_destroyed", False):
            return False
        if expected_uri != entry.uri:
            return False
        cur_sel = getattr(win, "selected_entries", [])
        if len(cur_sel) != 1 or cur_sel[0].uri != entry.uri:
            return False
        if getattr(win, "_inline_rename_state", None) is not None:
            return False
        if hasattr(win, "_prompt_rename"):
            win._prompt_rename(entry)
        return False

    try:
        win._slow_rename_timer_id = int(GLib.timeout_add(SLOW_RENAME_DELAY_MS, _fire_rename) or 0)
        return True
    except Exception:
        win._slow_rename_timer_id = 0
        win._slow_rename_uri = None
        return False


def _attach_slow_rename_click(win: Any, widget: Gtk.Widget, entry: fs.FileEntry) -> None:
    """Attach CAPTURE left-click handler implementing Win7 slow-double-click inline rename."""
    try:
        click = Gtk.GestureClick()
        click.set_button(1)
        if hasattr(Gtk, "PropagationPhase"):
            click.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)

        def _on_pressed(gesture: Any, n_press: int, _x: float, _y: float) -> None:
            if n_press >= 2:
                cancel_slow_rename_timer(win)
                win._slow_rename_armed_uri = None
                return
            if n_press == 1:
                try:
                    ev_state = int(gesture.get_current_event_state())
                except Exception:
                    ev_state = 0
                mod_cls = getattr(Gdk, "ModifierType", None)
                ctrl_shift = (
                    int(getattr(mod_cls, "CONTROL_MASK", 0)) | int(getattr(mod_cls, "SHIFT_MASK", 0))
                    if mod_cls is not None
                    else 0
                )
                if ev_state & ctrl_shift:
                    win._slow_rename_armed_uri = None
                    cancel_slow_rename_timer(win)
                    return
                sel = getattr(win, "selected_entries", [])
                if (
                    not getattr(win, "single_click_open", False)
                    and len(sel) == 1
                    and sel[0].uri == entry.uri
                    and getattr(win, "_inline_rename_state", None) is None
                ):
                    win._slow_rename_armed_uri = entry.uri
                else:
                    win._slow_rename_armed_uri = None
                    cancel_slow_rename_timer(win)

        def _on_released(_gesture: Any, n_press: int, _x: float, _y: float) -> None:
            armed = getattr(win, "_slow_rename_armed_uri", None)
            win._slow_rename_armed_uri = None
            if n_press == 1 and armed == entry.uri and not getattr(win, "_drag_active", False):
                schedule_slow_inline_rename(win, entry)

        click.connect("pressed", _on_pressed)
        click.connect("released", _on_released)
        widget.add_controller(click)
    except Exception:
        pass


def compute_rename_stem_end(name: str, is_dir: bool = False) -> int:
    """Return Win7 rename pre-selection end index (stem for regular files, full name for dirs)."""
    if not name or is_dir:
        return len(name)
    if name.startswith(".") and name.count(".") == 1:
        return len(name)
    dot = name.rfind(".")
    return dot if dot > 0 else len(name)


def cancel_inline_rename(win: Any) -> None:
    """Cancel and clean up any active inline F2 rename entry without committing."""
    state = getattr(win, "_inline_rename_state", None)
    if not state:
        return
    win._inline_rename_state = None
    state["done"] = True
    edit = state.get("entry_widget")
    lbl = state.get("label_widget")
    parent = state.get("parent_box")
    if parent is not None and edit is not None:
        try:
            parent.remove(edit)
        except Exception:
            pass
    if lbl is not None:
        try:
            lbl.set_visible(True)
        except Exception:
            pass


def begin_inline_rename(
    win: Any,
    entry: fs.FileEntry,
    on_commit: Callable[[str], None],
    on_cancel: Callable[[], None] | None = None,
) -> bool:
    """
    Swap the target item's `Gtk.Label` with an inline `Gtk.Entry` for Win7 F2 rename.

    Returns True when inline editing started; returns False when the item widget
    is unavailable/unmapped so the caller can fall back cleanly to a prompt dialog.
    """
    cancel_inline_rename(win)
    lbl_map = getattr(win, "_label_by_uri", None)
    if not isinstance(lbl_map, dict):
        return False
    lbl = lbl_map.get(entry.uri)
    if lbl is None:
        return False
    try:
        parent = lbl.get_parent()
        if not isinstance(parent, Gtk.Box) or lbl.get_root() is None or not lbl.get_visible():
            return False
    except Exception:
        return False

    orig_name = entry.display_name or entry.name
    edit = Gtk.Entry()
    edit.add_css_class("aero7-dialog-entry")
    edit.set_text(orig_name)
    edit.set_hexpand(win.view_mode in ("details", "content", "tiles", "list", "small"))
    if win.view_mode in ("extra_large", "large", "medium"):
        edit.set_width_chars(min(max(len(orig_name) + 2, 10), 22))
        edit.set_halign(Gtk.Align.CENTER)
    else:
        edit.set_valign(Gtk.Align.CENTER)

    state: dict[str, Any] = {
        "done": False,
        "entry_widget": edit,
        "label_widget": lbl,
        "parent_box": parent,
        "uri": entry.uri,
    }
    win._inline_rename_state = state

    def _teardown() -> None:
        if getattr(win, "_inline_rename_state", None) is state:
            win._inline_rename_state = None
        try:
            parent.remove(edit)
        except Exception:
            pass
        try:
            lbl.set_visible(True)
        except Exception:
            pass

    def _finish(commit: bool) -> None:
        if state["done"]:
            return
        state["done"] = True
        new_text = edit.get_text().strip()
        _teardown()
        if commit and new_text and new_text != orig_name:
            on_commit(new_text)
        elif on_cancel is not None:
            on_cancel()

    edit.connect("activate", lambda _e: _finish(True))

    key_ctrl = Gtk.EventControllerKey()

    def _on_key(_c: Any, keyval: int, _kc: int, _st: Any) -> bool:
        if keyval == Gdk.KEY_Escape:
            _finish(False)
            return True
        if keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            _finish(True)
            return True
        return False

    key_ctrl.connect("key-pressed", _on_key)
    edit.add_controller(key_ctrl)

    focus_ctrl = Gtk.EventControllerFocus()
    entered = [False]
    focus_ctrl.connect("enter", lambda _c: entered.__setitem__(0, True))
    focus_ctrl.connect("leave", lambda _c: _finish(True) if entered[0] else None)
    edit.add_controller(focus_ctrl)

    lbl.set_visible(False)
    parent.insert_child_after(edit, lbl)

    stem_end = compute_rename_stem_end(orig_name, entry.is_dir)

    def _focus_and_select() -> bool:
        if state["done"] or edit.get_root() is None:
            return False
        edit.grab_focus()
        edit.select_region(0, stem_end)
        return False

    GLib.idle_add(_focus_and_select)
    return True


# ------------------------------------------------------------------
# Rubber-Band Marquee & Selection Helpers
# ------------------------------------------------------------------

def _widget_bounds_in_scroll(win: Any, widget: Gtk.Widget) -> tuple[float, float, float, float] | None:
    try:
        ok, rect = widget.compute_bounds(win.content_scroll)
        if ok:
            x = float(rect.get_x())
            y = float(rect.get_y())
            return x, y, x + float(rect.get_width()), y + float(rect.get_height())
    except Exception:
        pass
    try:
        alloc = widget.get_allocation()
        adj_v = win.content_scroll.get_vadjustment().get_value()
        adj_h = win.content_scroll.get_hadjustment().get_value()
        x = float(alloc.x) - float(adj_h)
        y = float(alloc.y) - float(adj_v)
        return x, y, x + float(alloc.width), y + float(alloc.height)
    except Exception:
        return None


def _all_active_flows(win: Any) -> list[Gtk.FlowBox]:
    flows: list[Gtk.FlowBox] = []
    af = getattr(win, "_active_flow", None)
    if isinstance(af, Gtk.FlowBox):
        flows.append(af)
    for gf in getattr(win, "_active_group_flows", []):
        if isinstance(gf, Gtk.FlowBox):
            flows.append(gf)
    return flows


def _all_active_listboxes(win: Any) -> list[Gtk.ListBox]:
    lists: list[Gtk.ListBox] = []
    al = getattr(win, "_active_listbox", None)
    if isinstance(al, Gtk.ListBox):
        lists.append(al)
    for gl in getattr(win, "_active_group_lists", []):
        if isinstance(gl, Gtk.ListBox):
            lists.append(gl)
    return lists


def on_marquee_begin(win: Any, _gesture: Any, x: float, y: float) -> None:
    if win.current_uri == fs.COMPUTER_URI or getattr(win, "_inline_rename_state", None) is not None:
        return

    flows = _all_active_flows(win)
    listboxes = _all_active_listboxes(win)
    if not flows and not listboxes:
        return

    if flows:
        for fl in flows:
            child = fl.get_first_child()
            while child is not None:
                b = _widget_bounds_in_scroll(win, child)
                if b is not None and b[0] <= x <= b[2] and b[1] <= y <= b[3]:
                    return
                child = child.get_next_sibling()
        win._drag_active = True
        win._drag_start = (x, y)
        win._drag_cur = (x, y)
        for fl in flows:
            fl.unselect_all()
        win.marquee_area.queue_draw()
        return

    # Details & Content ListBox marquee selection
    name_col_w = float(win.col_widths.get("name", 210))
    for lb in listboxes:
        lb_bounds = _widget_bounds_in_scroll(win, lb)
        # Do not hijack clicks on the Details column header / resizers above the list
        if win.view_mode == "details" and lb_bounds is not None and y < lb_bounds[1]:
            return
        row = lb.get_first_child()
        while row is not None:
            b = _widget_bounds_in_scroll(win, row)
            if b is not None and b[0] <= x <= b[2] and b[1] <= y <= b[3]:
                # Keep normal row click / DnD when starting on a selected row or inside Name cell;
                # allow marquee start in empty space below rows or right-hand whitespace.
                if isinstance(row, Gtk.ListBoxRow) and row.is_selected():
                    return
                if win.view_mode == "details" and (x - b[0]) <= name_col_w:
                    return
                if win.view_mode == "content" and (x - b[0]) <= 260.0:
                    return
            row = row.get_next_sibling()

    win._drag_active = True
    win._drag_start = (x, y)
    win._drag_cur = (x, y)
    for lb in listboxes:
        lb.unselect_all()
    win.marquee_area.queue_draw()


def on_marquee_update(win: Any, _gesture: Any, offset_x: float, offset_y: float) -> None:
    if not win._drag_active:
        return
    sx, sy = win._drag_start
    cx, cy = sx + offset_x, sy + offset_y
    win._drag_cur = (cx, cy)
    win.marquee_area.queue_draw()

    rx1, rx2 = min(sx, cx), max(sx, cx)
    ry1, ry2 = min(sy, cy), max(sy, cy)

    for fl in _all_active_flows(win):
        child = fl.get_first_child()
        while child is not None:
            b = _widget_bounds_in_scroll(win, child)
            hit = b is not None and not (b[2] < rx1 or b[0] > rx2 or b[3] < ry1 or b[1] > ry2)
            if hit:
                fl.select_child(child)
            else:
                fl.unselect_child(child)
            child = child.get_next_sibling()

    for lb in _all_active_listboxes(win):
        row = lb.get_first_child()
        while row is not None:
            if isinstance(row, Gtk.ListBoxRow):
                b = _widget_bounds_in_scroll(win, row)
                hit = b is not None and not (b[2] < rx1 or b[0] > rx2 or b[3] < ry1 or b[1] > ry2)
                if hit:
                    lb.select_row(row)
                else:
                    lb.unselect_row(row)
            row = row.get_next_sibling()


def on_marquee_end(win: Any, *_args: Any) -> None:
    if win._drag_active:
        win._drag_active = False
        win.marquee_area.queue_draw()


def draw_marquee(win: Any, _area: Any, cr: Any, _w: int, _h: int) -> None:
    if not win._drag_active:
        return
    sx, sy = win._drag_start
    cx, cy = win._drag_cur
    x, y = min(sx, cx), min(sy, cy)
    w, h = abs(cx - sx), abs(cy - sy)
    if w < 3 or h < 3:
        return
    cr.set_source_rgba(0.20, 0.60, 1.0, 0.24)
    cr.rectangle(x, y, w, h)
    cr.fill()
    cr.set_source_rgba(0.16, 0.52, 0.90, 0.88)
    cr.set_line_width(1.0)
    cr.rectangle(x + 0.5, y + 0.5, w - 1.0, h - 1.0)
    cr.stroke()


def on_flow_selection_changed(win: Any, flow: Gtk.FlowBox) -> None:
    cancel_slow_rename_timer(win)
    if win._active_group_flows:
        sel: list[fs.FileEntry] = []
        for gf in win._active_group_flows:
            for c in gf.get_selected_children():
                if c in win._entry_by_widget:
                    sel.append(win._entry_by_widget[c])
        win.selected_entries = sel
    else:
        win.selected_entries = [
            win._entry_by_widget[c] for c in flow.get_selected_children() if c in win._entry_by_widget
        ]
    win._rebuild_command_bar_left()
    win._update_details_pane()
    win._update_preview_pane()


def on_details_selection_changed(win: Any, lb: Gtk.ListBox) -> None:
    cancel_slow_rename_timer(win)
    if win._active_group_lists:
        sel: list[fs.FileEntry] = []
        for gl in win._active_group_lists:
            for r in gl.get_selected_rows():
                if r in win._entry_by_widget:
                    sel.append(win._entry_by_widget[r])
        win.selected_entries = sel
    else:
        win.selected_entries = [
            win._entry_by_widget[r] for r in lb.get_selected_rows() if r in win._entry_by_widget
        ]
    win._rebuild_command_bar_left()
    win._update_details_pane()
    win._update_preview_pane()


def scroll_widget_into_view(win: Any, widget: Gtk.Widget) -> bool:
    try:
        if widget.get_root() is None:
            return False
        widget.grab_focus()
        parent = widget.get_parent()
        if parent is None:
            return False
        ok, rect = widget.compute_bounds(parent)
        if not ok:
            return False
        vadj = win.content_scroll.get_vadjustment()
        if vadj is None:
            return False
        top = rect.get_y()
        bottom = top + rect.get_height()
        cur = vadj.get_value()
        page = vadj.get_page_size()
        if page > 0:
            if top < cur:
                vadj.set_value(max(0.0, top - 12.0))
            elif bottom > cur + page:
                vadj.set_value(max(0.0, bottom - page + 12.0))
    except Exception:
        pass
    return False


def select_and_scroll_to_uri(win: Any, target_uri: str) -> fs.FileEntry | None:
    widget = win._widget_by_uri.get(target_uri)
    if widget is None:
        return None
    entry = win._entry_by_widget.get(widget)
    if entry is None:
        return None
    parent = widget.get_parent()
    if isinstance(parent, Gtk.FlowBox) and isinstance(widget, Gtk.FlowBoxChild):
        parent.unselect_all()
        parent.select_child(widget)
    elif isinstance(parent, Gtk.ListBox) and isinstance(widget, Gtk.ListBoxRow):
        parent.unselect_all()
        parent.select_row(widget)
    win.selected_entries = [entry]
    GLib.idle_add(scroll_widget_into_view, win, widget)
    return entry


def restore_selection_uris(win: Any, uris: list[str]) -> None:
    restored: list[fs.FileEntry] = []
    for uri in uris:
        widget = win._widget_by_uri.get(uri)
        if widget is None:
            continue
        entry = win._entry_by_widget.get(widget)
        if entry is None:
            continue
        parent = widget.get_parent()
        if isinstance(parent, Gtk.FlowBox) and isinstance(widget, Gtk.FlowBoxChild):
            parent.select_child(widget)
            restored.append(entry)
        elif isinstance(parent, Gtk.ListBox) and isinstance(widget, Gtk.ListBoxRow):
            parent.select_row(widget)
            restored.append(entry)
    win.selected_entries = restored


def select_all(win: Any) -> None:
    if win._active_group_lists:
        for gl in win._active_group_lists:
            gl.select_all()
    elif win._active_group_flows:
        for gf in win._active_group_flows:
            gf.select_all()
    elif win._active_listbox is not None:
        win._active_listbox.select_all()
    elif win._active_flow is not None:
        win._active_flow.select_all()


def invert_selection(win: Any) -> None:
    if win._active_listbox is not None:
        lb = win._active_listbox
        row = lb.get_first_child()
        while row is not None:
            if isinstance(row, Gtk.ListBoxRow):
                if row.is_selected():
                    lb.unselect_row(row)
                else:
                    lb.select_row(row)
            row = row.get_next_sibling()
    elif win._active_flow is not None:
        fl = win._active_flow
        child = fl.get_first_child()
        while child is not None:
            if isinstance(child, Gtk.FlowBoxChild):
                if child.is_selected():
                    fl.unselect_child(child)
                else:
                    fl.select_child(child)
            child = child.get_next_sibling()
