"""Tab 1 (Gestures): App sidebar (DnD + CRUD), multi-column gesture table (DnD + CRUD + native JSON I/O), and 12-command editor."""

from __future__ import annotations

import copy
import os
import uuid
from pathlib import Path
from typing import Any, Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, Gio, GLib, GObject, Gtk, Pango

from .command_views import CommandEditorPanel
from .config_store import (
    ConfigStore,
    default_command_for_type,
    format_mnemonic,
    normalize_app_entry,
    normalize_intent,
    summarize_command,
)
from .dbus_client import WGesturesDBusClient
from .dialogs import EditAppDialog, EditGestureDialog
from .i18n import get_language, t

GLOBAL_SCOPE_ID = "__global__"


class TabGestures(Gtk.Box):
    """Primary WGestures configuration tab matching FEATURE_SPEC §5.2 item 1."""

    def __init__(
        self,
        store: ConfigStore,
        dbus: WGesturesDBusClient,
        on_gestures_reset: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        self._store = store
        self._dbus = dbus
        self._on_gestures_reset = on_gestures_reset

        self._selected_scope_id: str = GLOBAL_SCOPE_ID
        self._selected_intent_id: str | None = None
        self._loading = False
        self._save_timer_id: int = 0

        # ================================================================
        # Left Sidebar (~204px): App List + Add/Edit/Remove bar
        # ================================================================
        sidebar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        sidebar.add_css_class("wg-sidebar")
        sidebar.set_size_request(204, -1)

        self._app_list = Gtk.ListBox()
        self._app_list.add_css_class("wg-list")
        self._app_list.add_css_class("wg-app-list")
        self._app_list.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self._app_list.connect("row-selected", self._on_app_row_selected)

        app_scroll = Gtk.ScrolledWindow()
        app_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        app_scroll.set_vexpand(True)
        app_scroll.set_child(self._app_list)
        sidebar.append(app_scroll)

        app_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        app_bar.add_css_class("wg-toolbar-bottom")
        self._btn_app_add = Gtk.Button()
        self._btn_app_add.add_css_class("wg-btn")
        self._btn_app_add.add_css_class("wg-btn-compact")
        self._btn_app_add.set_hexpand(True)
        self._btn_app_add.connect("clicked", self._on_add_app)

        self._btn_app_edit = Gtk.Button()
        self._btn_app_edit.add_css_class("wg-btn")
        self._btn_app_edit.add_css_class("wg-btn-compact")
        self._btn_app_edit.connect("clicked", self._on_edit_app)

        self._btn_app_rm = Gtk.Button()
        self._btn_app_rm.add_css_class("wg-btn")
        self._btn_app_rm.add_css_class("wg-btn-compact")
        self._btn_app_rm.connect("clicked", self._on_remove_app)

        app_bar.append(self._btn_app_add)
        app_bar.append(self._btn_app_edit)
        app_bar.append(self._btn_app_rm)
        sidebar.append(app_bar)
        self.append(sidebar)

        # ================================================================
        # Right Pane: App Header + Gesture Toolbar + Table + Editor
        # ================================================================
        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        right.add_css_class("wg-content")
        right.set_hexpand(True)
        right.set_vexpand(True)

        # App Header
        app_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        app_hdr.add_css_class("wg-app-header")
        self._hdr_icon = Gtk.Image.new_from_icon_name("preferences-desktop-apps")
        self._hdr_icon.set_pixel_size(24)
        hdr_text_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        hdr_text_col.set_hexpand(True)
        self._hdr_title = Gtk.Label(xalign=0.0)
        self._hdr_title.add_css_class("wg-title-sm")
        self._hdr_sub = Gtk.Label(xalign=0.0)
        self._hdr_sub.add_css_class("wg-muted")
        self._hdr_sub.set_ellipsize(Pango.EllipsizeMode.END)
        hdr_text_col.append(self._hdr_title)
        hdr_text_col.append(self._hdr_sub)

        self._chk_disable = Gtk.CheckButton()
        self._chk_disable.connect("toggled", self._on_app_flag_toggled)
        self._chk_inherit = Gtk.CheckButton()
        self._chk_inherit.connect("toggled", self._on_app_flag_toggled)

        app_hdr.append(self._hdr_icon)
        app_hdr.append(hdr_text_col)
        app_hdr.append(self._chk_disable)
        app_hdr.append(self._chk_inherit)
        right.append(app_hdr)

        # Gesture Action Toolbar
        g_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        g_bar.add_css_class("wg-toolbar")

        self._btn_g_add = Gtk.Button()
        self._btn_g_add.add_css_class("wg-btn")
        self._btn_g_add.connect("clicked", self._on_add_gesture)

        self._btn_g_edit = Gtk.Button()
        self._btn_g_edit.add_css_class("wg-btn")
        self._btn_g_edit.connect("clicked", self._on_modify_gesture)

        self._btn_g_del = Gtk.Button()
        self._btn_g_del.add_css_class("wg-btn")
        self._btn_g_del.connect("clicked", self._on_delete_gesture)

        self._toast_lbl = Gtk.Label(xalign=1.0)
        self._toast_lbl.add_css_class("wg-muted")
        self._toast_lbl.set_hexpand(True)
        self._toast_lbl.set_ellipsize(Pango.EllipsizeMode.END)

        # More dropdown menu (Export JSON / Import Merge / Import Replace / Restore Defaults)
        self._more_btn = Gtk.MenuButton()
        self._more_btn.add_css_class("wg-menubtn")
        self._more_pop = Gtk.Popover()
        pop_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        self._mi_export = Gtk.Button()
        self._mi_export.add_css_class("wg-menu-item")
        self._mi_export.connect("clicked", self._on_export_json)

        self._mi_imp_merge = Gtk.Button()
        self._mi_imp_merge.add_css_class("wg-menu-item")
        self._mi_imp_merge.connect("clicked", self._on_import_json, "merge")

        self._mi_imp_replace = Gtk.Button()
        self._mi_imp_replace.add_css_class("wg-menu-item")
        self._mi_imp_replace.connect("clicked", self._on_import_json, "replace")

        self._mi_restore = Gtk.Button()
        self._mi_restore.add_css_class("wg-menu-item")
        self._mi_restore.connect("clicked", self._on_restore_defaults)

        pop_box.append(self._mi_export)
        pop_box.append(self._mi_imp_merge)
        pop_box.append(self._mi_imp_replace)
        pop_box.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))
        pop_box.append(self._mi_restore)
        self._more_pop.set_child(pop_box)
        self._more_btn.set_popover(self._more_pop)

        g_bar.append(self._btn_g_add)
        g_bar.append(self._btn_g_edit)
        g_bar.append(self._btn_g_del)
        g_bar.append(self._toast_lbl)
        g_bar.append(self._more_btn)
        right.append(g_bar)

        # Multi-column Table Header
        tbl_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        tbl_hdr.add_css_class("wg-table-header")
        self._col_hdr_mnemonic = Gtk.Label(xalign=0.0)
        self._col_hdr_mnemonic.set_size_request(116, -1)
        self._col_hdr_name = Gtk.Label(xalign=0.0)
        self._col_hdr_name.set_size_request(144, -1)
        self._col_hdr_action = Gtk.Label(xalign=0.0)
        self._col_hdr_action.set_hexpand(True)
        tbl_hdr.append(self._col_hdr_mnemonic)
        tbl_hdr.append(self._col_hdr_name)
        tbl_hdr.append(self._col_hdr_action)
        right.append(tbl_hdr)

        # Gesture List
        self._gesture_list = Gtk.ListBox()
        self._gesture_list.add_css_class("wg-list")
        self._gesture_list.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self._gesture_list.connect("row-selected", self._on_gesture_row_selected)
        self._gesture_list.connect("row-activated", lambda _lb, _r: self._on_modify_gesture(None))

        self._empty_placeholder = Gtk.Label()
        self._empty_placeholder.add_css_class("wg-muted")
        self._empty_placeholder.set_margin_top(24)
        self._empty_placeholder.set_margin_bottom(24)
        self._gesture_list.set_placeholder(self._empty_placeholder)

        g_scroll = Gtk.ScrolledWindow()
        g_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        g_scroll.set_vexpand(True)
        g_scroll.set_min_content_height(140)
        g_scroll.set_child(self._gesture_list)
        right.append(g_scroll)

        # Bottom Action Configuration Area
        editor_pane = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        editor_pane.add_css_class("wg-editor-pane")

        self._no_sel_lbl = Gtk.Label(xalign=0.0)
        self._no_sel_lbl.add_css_class("wg-muted")
        editor_pane.append(self._no_sel_lbl)

        self._editor_inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        name_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self._lbl_intent_name = Gtk.Label(xalign=0.0)
        self._lbl_intent_name.set_size_request(70, -1)
        self._intent_name_entry = Gtk.Entry()
        self._intent_name_entry.set_hexpand(True)
        self._intent_name_entry.connect("changed", self._on_intent_name_changed)
        name_row.append(self._lbl_intent_name)
        name_row.append(self._intent_name_entry)
        self._editor_inner.append(name_row)

        self._cmd_panel = CommandEditorPanel(
            on_changed=self._on_command_changed,
            on_test=self._on_test_command,
            show_execute_on_modifier=True,
        )
        self._editor_inner.append(self._cmd_panel)
        editor_pane.append(self._editor_inner)
        right.append(editor_pane)

        self.append(right)

        self.retranslate()
        self.reload_from_store()

    # ------------------------------------------------------------------
    # Data accessors
    # ------------------------------------------------------------------

    def _current_scope_dict(self) -> dict[str, Any]:
        if self._selected_scope_id == GLOBAL_SCOPE_ID:
            return self._store.gestures["global"]
        for app in self._store.gestures["apps"]:
            if app["id"] == self._selected_scope_id:
                return app
        self._selected_scope_id = GLOBAL_SCOPE_ID
        return self._store.gestures["global"]

    def _current_intents(self) -> list[dict[str, Any]]:
        return self._current_scope_dict()["intents"]

    def _current_intent(self) -> dict[str, Any] | None:
        if not self._selected_intent_id:
            return None
        for it in self._current_intents():
            if it["id"] == self._selected_intent_id:
                return it
        return None

    def _parent_window(self) -> Gtk.Window | None:
        root = self.get_root()
        return root if isinstance(root, Gtk.Window) else None

    def _show_toast(self, text: str, is_error: bool = False) -> None:
        self._toast_lbl.remove_css_class("wg-danger")
        self._toast_lbl.remove_css_class("wg-muted")
        self._toast_lbl.add_css_class("wg-danger" if is_error else "wg-muted")
        self._toast_lbl.set_text(text)

    def _schedule_save(self, immediate: bool = False) -> None:
        if self._save_timer_id:
            GLib.source_remove(self._save_timer_id)
            self._save_timer_id = 0
        if immediate:
            self._store.save_gestures(notify=True)
            return
        self._save_timer_id = GLib.timeout_add(250, self._flush_save)

    def _flush_save(self) -> bool:
        self._save_timer_id = 0
        self._store.save_gestures(notify=True)
        return False

    # ------------------------------------------------------------------
    # Population & Rendering
    # ------------------------------------------------------------------

    def reload_from_store(self) -> None:
        self._populate_apps()
        self._sync_scope_header()
        self._populate_gestures()

    def _populate_apps(self) -> None:
        self._loading = True
        while True:
            child = self._app_list.get_first_child()
            if child is None:
                break
            self._app_list.remove(child)

        # Row 0: pinned (Global)
        g_row = self._make_app_row(
            GLOBAL_SCOPE_ID,
            t("gestures.global_app"),
            "preferences-desktop-apps",
            enabled=bool(self._store.gestures["global"].get("enabled", True)),
            draggable=False,
        )
        self._app_list.append(g_row)
        target_row = g_row

        for app in self._store.gestures["apps"]:
            row = self._make_app_row(
                app["id"],
                app["name"],
                app.get("icon_name", "application-x-executable"),
                enabled=bool(app.get("enabled", True)),
                draggable=True,
            )
            self._app_list.append(row)
            if app["id"] == self._selected_scope_id:
                target_row = row

        self._app_list.select_row(target_row)
        self._selected_scope_id = getattr(target_row, "_scope_id", GLOBAL_SCOPE_ID)
        self._loading = False
        self._update_app_buttons()

    def _make_app_row(
        self,
        scope_id: str,
        name: str,
        icon_name: str,
        enabled: bool,
        draggable: bool,
    ) -> Gtk.ListBoxRow:
        row = Gtk.ListBoxRow()
        row._scope_id = scope_id  # type: ignore[attr-defined]

        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=7)
        if os.path.isabs(icon_name) and os.path.isfile(icon_name):
            img = Gtk.Image.new_from_file(icon_name)
        else:
            img = Gtk.Image.new_from_icon_name(icon_name or "application-x-executable")
        img.set_pixel_size(18)

        lbl = Gtk.Label(label=name, xalign=0.0)
        lbl.set_hexpand(True)
        lbl.set_ellipsize(Pango.EllipsizeMode.END)
        box.append(img)
        box.append(lbl)

        if not enabled:
            badge = Gtk.Label(label=t("gestures.app_disabled_badge"))
            badge.add_css_class("wg-badge-muted")
            box.append(badge)

        row.set_child(box)

        if draggable:
            drag_src = Gtk.DragSource(actions=Gdk.DragAction.MOVE)
            drag_src.connect("prepare", self._on_drag_prepare, f"app:{scope_id}")
            row.add_controller(drag_src)

            drop_tgt = Gtk.DropTarget.new(GObject.TYPE_STRING, Gdk.DragAction.MOVE)
            drop_tgt.connect("drop", self._on_app_drop, scope_id)
            drop_tgt.connect("enter", lambda _d, _x, _y, r=row: (r.add_css_class("wg-drop-target"), Gdk.DragAction.MOVE)[1])
            drop_tgt.connect("leave", lambda _d, r=row: r.remove_css_class("wg-drop-target"))
            row.add_controller(drop_tgt)

        return row

    def _sync_scope_header(self) -> None:
        self._loading = True
        is_global = self._selected_scope_id == GLOBAL_SCOPE_ID
        scope = self._current_scope_dict()
        if is_global:
            self._hdr_icon.set_from_icon_name("preferences-desktop-apps")
            self._hdr_title.set_text(t("gestures.global_app"))
            self._hdr_sub.set_text(t("gestures.global_desc"))
            self._chk_inherit.set_visible(False)
        else:
            icon = scope.get("icon_name", "application-x-executable")
            if os.path.isabs(icon) and os.path.isfile(icon):
                self._hdr_icon.set_from_file(icon)
            else:
                self._hdr_icon.set_from_icon_name(icon)
            self._hdr_title.set_text(scope.get("name", ""))
            m = scope.get("match") or {}
            parts = [p for p in (m.get("app_id"), m.get("wm_class"), m.get("exe_path")) if p]
            self._hdr_sub.set_text(" · ".join(parts))
            self._chk_inherit.set_visible(True)
            self._chk_inherit.set_active(bool(scope.get("inherit_global", True)))

        self._chk_disable.set_active(not bool(scope.get("enabled", True)))
        self._loading = False

    def _populate_gestures(self) -> None:
        self._loading = True
        while True:
            child = self._gesture_list.get_first_child()
            if child is None:
                break
            self._gesture_list.remove(child)

        intents = self._current_intents()
        target_row: Gtk.ListBoxRow | None = None
        for it in intents:
            row = self._make_gesture_row(it)
            self._gesture_list.append(row)
            if it["id"] == self._selected_intent_id:
                target_row = row

        if target_row is None and intents:
            target_row = self._gesture_list.get_row_at_index(0)

        if target_row is not None:
            self._gesture_list.select_row(target_row)
            self._selected_intent_id = getattr(target_row, "_intent_id", None)
        else:
            self._selected_intent_id = None

        self._loading = False
        self._sync_editor_to_selected()

    def _make_gesture_row(self, intent: dict[str, Any]) -> Gtk.ListBoxRow:
        row = Gtk.ListBoxRow()
        iid = intent["id"]
        row._intent_id = iid  # type: ignore[attr-defined]

        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        mnem_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        mnem_box.set_size_request(116, -1)

        lbl_mnem = Gtk.Label(label=format_mnemonic(intent.get("gesture")), xalign=0.0)
        lbl_mnem.add_css_class("wg-mnemonic")
        mnem_box.append(lbl_mnem)
        if intent.get("execute_on_modifier"):
            imm = Gtk.Label(label="⚡")
            imm.add_css_class("wg-badge")
            imm.set_tooltip_text(t("gestures.execute_on_modifier"))
            mnem_box.append(imm)

        lbl_name = Gtk.Label(label=intent.get("name", ""), xalign=0.0)
        lbl_name.set_size_request(144, -1)
        lbl_name.set_ellipsize(Pango.EllipsizeMode.END)

        lbl_act = Gtk.Label(label=summarize_command(intent.get("command"), t), xalign=0.0)
        lbl_act.add_css_class("wg-muted")
        lbl_act.set_hexpand(True)
        lbl_act.set_ellipsize(Pango.EllipsizeMode.END)

        box.append(mnem_box)
        box.append(lbl_name)
        box.append(lbl_act)
        row.set_child(box)

        # Store label references for instant live update without rebuilding rows
        row._lbl_mnem = lbl_mnem  # type: ignore[attr-defined]
        row._lbl_name = lbl_name  # type: ignore[attr-defined]
        row._lbl_act = lbl_act  # type: ignore[attr-defined]

        # Drag-and-drop reorder
        drag_src = Gtk.DragSource(actions=Gdk.DragAction.MOVE)
        drag_src.connect("prepare", self._on_drag_prepare, f"intent:{iid}")
        row.add_controller(drag_src)

        drop_tgt = Gtk.DropTarget.new(GObject.TYPE_STRING, Gdk.DragAction.MOVE)
        drop_tgt.connect("drop", self._on_intent_drop, iid)
        drop_tgt.connect("enter", lambda _d, _x, _y, r=row: (r.add_css_class("wg-drop-target"), Gdk.DragAction.MOVE)[1])
        drop_tgt.connect("leave", lambda _d, r=row: r.remove_css_class("wg-drop-target"))
        row.add_controller(drop_tgt)

        # Right-click context menu
        rclick = Gtk.GestureClick(button=3)
        rclick.connect("pressed", self._on_gesture_row_right_click, row, iid)
        row.add_controller(rclick)

        return row

    def _sync_editor_to_selected(self) -> None:
        intent = self._current_intent()
        has_sel = intent is not None
        self._btn_g_edit.set_sensitive(has_sel)
        self._btn_g_del.set_sensitive(has_sel)
        self._no_sel_lbl.set_visible(not has_sel)
        self._editor_inner.set_visible(has_sel)
        if not has_sel or intent is None:
            return

        self._loading = True
        self._intent_name_entry.set_text(str(intent.get("name", "")))
        self._cmd_panel.load_command(
            intent.get("command"),
            execute_on_modifier=bool(intent.get("execute_on_modifier", False)),
        )
        self._loading = False

    def _update_app_buttons(self) -> None:
        is_app = self._selected_scope_id != GLOBAL_SCOPE_ID
        self._btn_app_edit.set_sensitive(is_app)
        self._btn_app_rm.set_sensitive(is_app)

    # ------------------------------------------------------------------
    # Drag-and-Drop Handlers
    # ------------------------------------------------------------------

    @staticmethod
    def _on_drag_prepare(_src: Gtk.DragSource, _x: float, _y: float, payload: str) -> Gdk.ContentProvider:
        return Gdk.ContentProvider.new_for_value(payload)

    def _on_app_drop(
        self, _target: Gtk.DropTarget, value: Any, _x: float, _y: float, dest_id: str
    ) -> bool:
        if not isinstance(value, str) or not value.startswith("app:"):
            return False
        src_id = value[4:]
        if src_id == dest_id:
            return False
        apps = self._store.gestures["apps"]
        src_idx = next((i for i, a in enumerate(apps) if a["id"] == src_id), -1)
        dst_idx = next((i for i, a in enumerate(apps) if a["id"] == dest_id), -1)
        if src_idx < 0 or dst_idx < 0:
            return False
        item = apps.pop(src_idx)
        apps.insert(dst_idx, item)
        self._schedule_save(immediate=True)
        self._populate_apps()
        return True

    def _on_intent_drop(
        self, _target: Gtk.DropTarget, value: Any, _x: float, _y: float, dest_id: str
    ) -> bool:
        if not isinstance(value, str) or not value.startswith("intent:"):
            return False
        src_id = value[7:]
        if src_id == dest_id:
            return False
        intents = self._current_intents()
        src_idx = next((i for i, it in enumerate(intents) if it["id"] == src_id), -1)
        dst_idx = next((i for i, it in enumerate(intents) if it["id"] == dest_id), -1)
        if src_idx < 0 or dst_idx < 0:
            return False
        item = intents.pop(src_idx)
        intents.insert(dst_idx, item)
        self._selected_intent_id = src_id
        self._schedule_save(immediate=True)
        self._populate_gestures()
        return True

    # ------------------------------------------------------------------
    # Selection & Editing Callbacks
    # ------------------------------------------------------------------

    def _on_app_row_selected(self, _lb: Gtk.ListBox, row: Gtk.ListBoxRow | None) -> None:
        if self._loading or row is None:
            return
        self._selected_scope_id = getattr(row, "_scope_id", GLOBAL_SCOPE_ID)
        self._selected_intent_id = None
        self._update_app_buttons()
        self._sync_scope_header()
        self._populate_gestures()

    def _on_app_flag_toggled(self, _chk: Gtk.CheckButton) -> None:
        if self._loading:
            return
        scope = self._current_scope_dict()
        scope["enabled"] = not self._chk_disable.get_active()
        if self._selected_scope_id != GLOBAL_SCOPE_ID:
            scope["inherit_global"] = self._chk_inherit.get_active()
        self._schedule_save(immediate=True)
        self._populate_apps()

    def _on_gesture_row_selected(self, _lb: Gtk.ListBox, row: Gtk.ListBoxRow | None) -> None:
        if self._loading:
            return
        self._selected_intent_id = getattr(row, "_intent_id", None) if row is not None else None
        self._sync_editor_to_selected()

    def _on_gesture_row_right_click(
        self, _gesture: Gtk.GestureClick, _n_press: int, x: float, y: float,
        row: Gtk.ListBoxRow, intent_id: str,
    ) -> None:
        self._gesture_list.select_row(row)
        self._selected_intent_id = intent_id
        pop = Gtk.Popover()
        pop.set_parent(row)
        rect = Gdk.Rectangle()
        rect.x, rect.y, rect.width, rect.height = int(x), int(y), 1, 1
        pop.set_pointing_to(rect)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        b_mod = Gtk.Button(label=t("gestures.modify_gesture"))
        b_mod.add_css_class("wg-menu-item")
        b_mod.connect("clicked", lambda _b: (pop.popdown(), self._on_modify_gesture(None)))

        b_dup = Gtk.Button(label=t("common.duplicate"))
        b_dup.add_css_class("wg-menu-item")
        b_dup.connect("clicked", lambda _b: (pop.popdown(), self._duplicate_selected_gesture()))

        b_del = Gtk.Button(label=t("common.delete"))
        b_del.add_css_class("wg-menu-item")
        b_del.connect("clicked", lambda _b: (pop.popdown(), self._on_delete_gesture(None)))

        box.append(b_mod)
        box.append(b_dup)
        box.append(b_del)
        pop.set_child(box)
        pop.connect("closed", lambda p: p.unparent())
        pop.popup()

    def _on_intent_name_changed(self, _entry: Gtk.Entry) -> None:
        if self._loading:
            return
        intent = self._current_intent()
        if intent is None:
            return
        new_name = self._intent_name_entry.get_text()
        intent["name"] = new_name
        row = self._gesture_list.get_selected_row()
        if row is not None and hasattr(row, "_lbl_name"):
            row._lbl_name.set_text(new_name)  # type: ignore[attr-defined]
        self._schedule_save(immediate=False)

    def _on_command_changed(self, cmd: dict[str, Any], exec_on_mod: bool) -> None:
        if self._loading:
            return
        intent = self._current_intent()
        if intent is None:
            return
        prev_exec = bool(intent.get("execute_on_modifier", False))
        intent["command"] = cmd
        intent["execute_on_modifier"] = exec_on_mod
        row = self._gesture_list.get_selected_row()
        if prev_exec != exec_on_mod:
            self._populate_gestures()
        elif row is not None and hasattr(row, "_lbl_act"):
            row._lbl_act.set_text(summarize_command(cmd, t))  # type: ignore[attr-defined]
        self._schedule_save(immediate=False)

    def _on_test_command(self, cmd: dict[str, Any]) -> None:
        status = self._dbus.get_status()
        if not status.get("daemon_connected"):
            self._cmd_panel.show_test_feedback(t("common.test_offline"), is_error=True)
            return
        ok, err = self._dbus.test_command(cmd)
        if ok:
            self._cmd_panel.show_test_feedback(t("common.test_ok"), is_error=False)
        else:
            self._cmd_panel.show_test_feedback(t("common.test_failed", err=err or "?"), is_error=True)

    # ------------------------------------------------------------------
    # App CRUD
    # ------------------------------------------------------------------

    def _on_add_app(self, _btn: Gtk.Button) -> None:
        def _accept(payload: dict[str, Any]) -> None:
            new_app = normalize_app_entry({
                "id": f"app-{uuid.uuid4().hex[:8]}",
                "name": payload["name"],
                "icon_name": payload["icon_name"],
                "match": payload["match"],
                "enabled": True,
                "inherit_global": True,
                "intents": [],
            })
            self._store.gestures["apps"].append(new_app)
            self._selected_scope_id = new_app["id"]
            self._selected_intent_id = None
            self._schedule_save(immediate=True)
            self.reload_from_store()

        dlg = EditAppDialog(self._parent_window(), self._dbus, None, on_accept=_accept)
        dlg.present()

    def _on_edit_app(self, _btn: Gtk.Button) -> None:
        if self._selected_scope_id == GLOBAL_SCOPE_ID:
            return
        app = self._current_scope_dict()

        def _accept(payload: dict[str, Any]) -> None:
            app["name"] = payload["name"]
            app["icon_name"] = payload["icon_name"]
            app["match"] = payload["match"]
            self._schedule_save(immediate=True)
            self.reload_from_store()

        dlg = EditAppDialog(self._parent_window(), self._dbus, app, on_accept=_accept)
        dlg.present()

    def _on_remove_app(self, _btn: Gtk.Button) -> None:
        if self._selected_scope_id == GLOBAL_SCOPE_ID:
            return
        app = self._current_scope_dict()
        alert = Gtk.AlertDialog(
            message=t("gestures.delete_app_title"),
            detail=t("gestures.delete_app_body", name=app.get("name", "")),
            buttons=[t("common.cancel"), t("common.delete")],
            cancel_button=0,
            default_button=1,
        )
        alert.choose(self._parent_window(), None, self._on_remove_app_confirmed, app["id"])

    def _on_remove_app_confirmed(
        self, dialog: Gtk.AlertDialog, res: Gio.AsyncResult, app_id: str
    ) -> None:
        try:
            choice = dialog.choose_finish(res)
        except GLib.Error:
            return
        if choice != 1:
            return
        self._store.gestures["apps"] = [
            a for a in self._store.gestures["apps"] if a["id"] != app_id
        ]
        self._selected_scope_id = GLOBAL_SCOPE_ID
        self._selected_intent_id = None
        self._schedule_save(immediate=True)
        self.reload_from_store()

    # ------------------------------------------------------------------
    # Gesture CRUD
    # ------------------------------------------------------------------

    def _on_add_gesture(self, _btn: Gtk.Button | None) -> None:
        intents = self._current_intents()
        enable_8 = bool(self._store.config.get("enable_8_dir", True))

        def _accept(gesture: dict[str, Any], name: str) -> None:
            item = normalize_intent({
                "id": f"intent-{uuid.uuid4().hex[:8]}",
                "name": name,
                "gesture": gesture,
                "execute_on_modifier": False,
                "command": default_command_for_type("hotkey"),
            })
            intents.append(item)
            self._selected_intent_id = item["id"]
            self._schedule_save(immediate=True)
            self._populate_gestures()

        dlg = EditGestureDialog(
            self._parent_window(), self._dbus, intents, None, enable_8, on_accept=_accept
        )
        dlg.present()

    def _on_modify_gesture(self, _btn: Gtk.Button | None) -> None:
        intent = self._current_intent()
        if intent is None:
            return
        intents = self._current_intents()
        enable_8 = bool(self._store.config.get("enable_8_dir", True))

        def _accept(gesture: dict[str, Any], name: str) -> None:
            intent["gesture"] = gesture
            intent["name"] = name
            self._schedule_save(immediate=True)
            self._populate_gestures()

        dlg = EditGestureDialog(
            self._parent_window(), self._dbus, intents, intent, enable_8, on_accept=_accept
        )
        dlg.present()

    def _duplicate_selected_gesture(self) -> None:
        intent = self._current_intent()
        if intent is None:
            return
        intents = self._current_intents()
        # Open EditGestureDialog seeded with copy's name so user draws a non-conflicting gesture
        cloned = copy.deepcopy(intent)
        cloned["id"] = f"intent-{uuid.uuid4().hex[:8]}"
        cloned["name"] = f"{intent.get('name', '')} (2)".strip()
        enable_8 = bool(self._store.config.get("enable_8_dir", True))

        def _accept(gesture: dict[str, Any], name: str) -> None:
            cloned["gesture"] = gesture
            cloned["name"] = name
            intents.append(cloned)
            self._selected_intent_id = cloned["id"]
            self._schedule_save(immediate=True)
            self._populate_gestures()

        dlg = EditGestureDialog(
            self._parent_window(), self._dbus, intents, None, enable_8, on_accept=_accept
        )
        dlg._name_entry.set_text(cloned["name"])
        dlg.present()

    def _on_delete_gesture(self, _btn: Gtk.Button | None) -> None:
        if not self._selected_intent_id:
            return
        intents = self._current_intents()
        idx = next((i for i, it in enumerate(intents) if it["id"] == self._selected_intent_id), -1)
        if idx < 0:
            return
        intents.pop(idx)
        if intents:
            self._selected_intent_id = intents[min(idx, len(intents) - 1)]["id"]
        else:
            self._selected_intent_id = None
        self._schedule_save(immediate=True)
        self._populate_gestures()

    # ------------------------------------------------------------------
    # Native JSON Export / Import & Restore Defaults
    # ------------------------------------------------------------------

    @staticmethod
    def _json_filter_store() -> Gio.ListStore:
        f = Gtk.FileFilter()
        f.set_name("WGestures JSON (*.json)")
        f.add_pattern("*.json")
        store = Gio.ListStore.new(Gtk.FileFilter)
        store.append(f)
        return store

    def _on_export_json(self, _btn: Gtk.Button) -> None:
        self._more_pop.popdown()
        dialog = Gtk.FileDialog(
            title=t("gestures.export_title"),
            initial_name="wgestures-backup.json",
            filters=self._json_filter_store(),
        )
        dialog.save(self._parent_window(), None, self._on_export_done)

    def _on_export_done(self, dialog: Gtk.FileDialog, res: Gio.AsyncResult) -> None:
        try:
            gfile = dialog.save_finish(res)
        except GLib.Error:
            return
        if not gfile or not gfile.get_path():
            return
        try:
            self._store.export_native_json(Path(gfile.get_path()))
            self._show_toast(t("gestures.export_success", path=os.path.basename(gfile.get_path())))
        except Exception as exc:
            self._show_toast(t("gestures.export_error", err=str(exc)), is_error=True)

    def _on_import_json(self, _btn: Gtk.Button, mode: str) -> None:
        self._more_pop.popdown()
        dialog = Gtk.FileDialog(
            title=t("gestures.import_title"),
            filters=self._json_filter_store(),
        )
        dialog.open(self._parent_window(), None, self._on_import_done, mode)

    def _on_import_done(self, dialog: Gtk.FileDialog, res: Gio.AsyncResult, mode: str) -> None:
        try:
            gfile = dialog.open_finish(res)
        except GLib.Error:
            return
        if not gfile or not gfile.get_path():
            return
        try:
            self._store.import_native_json(Path(gfile.get_path()), mode=mode, notify=True)
            self._selected_scope_id = GLOBAL_SCOPE_ID
            self._selected_intent_id = None
            self.reload_from_store()
            if self._on_gestures_reset:
                self._on_gestures_reset()
            self._show_toast(t("gestures.import_success"))
        except Exception as exc:
            self._show_toast(t("gestures.import_error", err=str(exc)), is_error=True)

    def _on_restore_defaults(self, _btn: Gtk.Button) -> None:
        self._more_pop.popdown()
        alert = Gtk.AlertDialog(
            message=t("gestures.restore_confirm_title"),
            detail=t("gestures.restore_confirm_body"),
            buttons=[t("common.cancel"), t("common.ok")],
            cancel_button=0,
            default_button=1,
        )
        alert.choose(self._parent_window(), None, self._on_restore_confirmed)

    def _on_restore_confirmed(self, dialog: Gtk.AlertDialog, res: Gio.AsyncResult) -> None:
        try:
            choice = dialog.choose_finish(res)
        except GLib.Error:
            return
        if choice != 1:
            return
        # Prefer local native reset + notify daemon (or call Daemon.ResetDefaultGestures if preferred)
        self._store.reset_default_gestures(lang=get_language(), notify=True)
        self._selected_scope_id = GLOBAL_SCOPE_ID
        self._selected_intent_id = None
        self.reload_from_store()
        if self._on_gestures_reset:
            self._on_gestures_reset()
        self._show_toast(t("gestures.restore_done"))

    # ------------------------------------------------------------------
    # Live Retranslation
    # ------------------------------------------------------------------

    def retranslate(self) -> None:
        self._btn_app_add.set_label(t("gestures.app_add"))
        self._btn_app_edit.set_label(t("gestures.app_edit"))
        self._btn_app_rm.set_label(t("gestures.app_remove"))
        self._chk_disable.set_label(t("gestures.disable_for_app"))
        self._chk_inherit.set_label(t("gestures.inherit_global"))
        self._btn_g_add.set_label(t("gestures.add_gesture"))
        self._btn_g_edit.set_label(t("gestures.modify_gesture"))
        self._btn_g_del.set_label(t("gestures.delete_gesture"))
        self._more_btn.set_label(t("common.more"))
        self._mi_export.set_label(t("gestures.menu_export"))
        self._mi_imp_merge.set_label(t("gestures.menu_import_merge"))
        self._mi_imp_replace.set_label(t("gestures.menu_import_replace"))
        self._mi_restore.set_label(t("gestures.menu_restore_defaults"))
        self._col_hdr_mnemonic.set_text(t("gestures.col_mnemonic"))
        self._col_hdr_name.set_text(t("gestures.col_name"))
        self._col_hdr_action.set_text(t("gestures.col_action"))
        self._empty_placeholder.set_text(t("gestures.empty_list"))
        self._no_sel_lbl.set_text(t("gestures.no_selection"))
        self._lbl_intent_name.set_text(t("gestures.intent_name"))
        self._cmd_panel.retranslate()
        self.reload_from_store()
