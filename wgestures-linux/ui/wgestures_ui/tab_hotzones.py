"""Tab 2 (Hot Corners & Rub Edges): Interactive 8-hotspot monitor diagram + unified CommandEditorPanel."""

from __future__ import annotations

import math
from typing import Any

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk

from .command_views import CommandEditorPanel
from .config_store import ConfigStore, summarize_command
from .dbus_client import WGesturesDBusClient
from .i18n import t

# (category, key, title_i18n_key, short_i18n_key, halign, valign)
_ZONE_DEFS: tuple[tuple[str, str, str, str, Gtk.Align, Gtk.Align], ...] = (
    ("hot_corners", "left_top", "hotzones.corner_left_top", "hotzones.short_lt", Gtk.Align.START, Gtk.Align.START),
    ("hot_corners", "right_top", "hotzones.corner_right_top", "hotzones.short_rt", Gtk.Align.END, Gtk.Align.START),
    ("hot_corners", "left_bottom", "hotzones.corner_left_bottom", "hotzones.short_lb", Gtk.Align.START, Gtk.Align.END),
    ("hot_corners", "right_bottom", "hotzones.corner_right_bottom", "hotzones.short_rb", Gtk.Align.END, Gtk.Align.END),
    ("rub_edges", "top", "hotzones.edge_top", "hotzones.short_top", Gtk.Align.CENTER, Gtk.Align.START),
    ("rub_edges", "bottom", "hotzones.edge_bottom", "hotzones.short_bottom", Gtk.Align.CENTER, Gtk.Align.END),
    ("rub_edges", "left", "hotzones.edge_left", "hotzones.short_left", Gtk.Align.START, Gtk.Align.CENTER),
    ("rub_edges", "right", "hotzones.edge_right", "hotzones.short_right", Gtk.Align.END, Gtk.Align.CENTER),
)


class TabHotZones(Gtk.Box):
    """Interactive 8-zone screen diagram + shared 12-command configuration panel."""

    def __init__(self, store: ConfigStore, dbus: WGesturesDBusClient) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.add_css_class("wg-content")
        self._store = store
        self._dbus = dbus
        self._loading = False
        self._save_timer_id: int = 0
        self._selected_zone: tuple[str, str] = ("hot_corners", "left_top")

        # Top Enable Checkboxes Bar
        top_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
        top_bar.add_css_class("wg-toolbar")
        top_bar.set_margin_bottom(0)

        self._chk_corners = Gtk.CheckButton()
        self._chk_corners.connect("toggled", self._on_top_toggle)
        self._chk_edges = Gtk.CheckButton()
        self._chk_edges.connect("toggled", self._on_top_toggle)
        self._chk_override_tl = Gtk.CheckButton()
        self._chk_override_tl.connect("toggled", self._on_top_toggle)

        top_bar.append(self._chk_corners)
        top_bar.append(self._chk_edges)
        top_bar.append(self._chk_override_tl)
        self.append(top_bar)

        # Central Interactive Monitor Stage
        stage_wrap = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        stage_wrap.set_margin_top(10)
        stage_wrap.set_margin_bottom(10)
        stage_wrap.set_margin_start(14)
        stage_wrap.set_margin_end(14)

        self._hint_lbl = Gtk.Label(xalign=0.0)
        self._hint_lbl.add_css_class("wg-muted")
        stage_wrap.append(self._hint_lbl)

        stage = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        stage.add_css_class("wg-hotzone-stage")
        stage.set_halign(Gtk.Align.FILL)

        overlay = Gtk.Overlay()
        overlay.set_halign(Gtk.Align.CENTER)
        overlay.set_size_request(400, 198)

        # Crisp Cairo-rendered flat desktop monitor backdrop
        self._monitor_canvas = Gtk.DrawingArea()
        self._monitor_canvas.set_content_width(400)
        self._monitor_canvas.set_content_height(198)
        self._monitor_canvas.set_draw_func(self._draw_monitor)
        overlay.set_child(self._monitor_canvas)

        # Center screen live readout
        center_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        center_box.set_halign(Gtk.Align.CENTER)
        center_box.set_valign(Gtk.Align.CENTER)
        center_box.set_margin_bottom(22)
        self._center_zone_lbl = Gtk.Label()
        self._center_zone_lbl.add_css_class("wg-accent-text")
        self._center_summary_lbl = Gtk.Label()
        self._center_summary_lbl.add_css_class("wg-muted")
        center_box.append(self._center_zone_lbl)
        center_box.append(self._center_summary_lbl)
        overlay.add_overlay(center_box)

        # 8 interactive hotspot toggle buttons positioned precisely on monitor frame
        self._zone_buttons: dict[tuple[str, str], Gtk.ToggleButton] = {}
        first_btn: Gtk.ToggleButton | None = None
        for cat, key, _title_k, _short_k, halign, valign in _ZONE_DEFS:
            btn = Gtk.ToggleButton()
            btn.add_css_class("wg-zone-node")
            btn.set_halign(halign)
            btn.set_valign(valign)
            # Offset neatly onto the monitor screen bezel (screen rect x=24..376, y=10..162)
            if halign == Gtk.Align.START:
                btn.set_margin_start(14)
            elif halign == Gtk.Align.END:
                btn.set_margin_end(14)
            if valign == Gtk.Align.START:
                btn.set_margin_top(6)
            elif valign == Gtk.Align.END:
                btn.set_margin_bottom(30)
            else:
                btn.set_margin_bottom(24)

            if first_btn is None:
                first_btn = btn
                btn.set_active(True)
            else:
                btn.set_group(first_btn)
            btn.connect("toggled", self._on_zone_selected, cat, key)
            overlay.add_overlay(btn)
            self._zone_buttons[(cat, key)] = btn

        stage.append(overlay)
        stage_wrap.append(stage)
        self.append(stage_wrap)

        # Bottom Command Editor Area
        editor_pane = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        editor_pane.add_css_class("wg-editor-pane")
        editor_pane.set_vexpand(True)

        sel_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self._sel_badge = Gtk.Label(xalign=0.0)
        self._sel_badge.add_css_class("wg-title-sm")
        self._disabled_note = Gtk.Label(xalign=0.0)
        self._disabled_note.add_css_class("wg-warn-banner")
        self._disabled_note.set_visible(False)
        sel_row.append(self._sel_badge)
        sel_row.append(self._disabled_note)
        editor_pane.append(sel_row)

        self._cmd_panel = CommandEditorPanel(
            on_changed=self._on_command_changed,
            on_test=self._on_test_command,
            show_execute_on_modifier=False,
        )
        editor_pane.append(self._cmd_panel)
        self.append(editor_pane)

        self.retranslate()
        self.reload_from_store()

    # ------------------------------------------------------------------
    # Custom Vector Monitor Backdrop (Zero external dependencies)
    # ------------------------------------------------------------------

    def _draw_monitor(self, _area: Gtk.DrawingArea, cr: Any, w: int, h: int) -> None:
        # Screen frame rect inside 400x198
        sx, sy, sw, sh = 34.0, 16.0, float(w) - 68.0, float(h) - 56.0

        # Monitor stand neck & base
        cr.set_source_rgb(0.78, 0.83, 0.88)
        cr.rectangle(w / 2.0 - 18.0, sy + sh + 4.0, 36.0, 20.0)
        cr.fill()
        cr.set_source_rgb(0.71, 0.77, 0.83)
        self._rounded_rect(cr, w / 2.0 - 54.0, sy + sh + 22.0, 108.0, 8.0, 3.0)
        cr.fill()

        # Monitor outer bezel
        cr.set_source_rgb(0.99, 0.995, 1.0)
        self._rounded_rect(cr, sx - 6.0, sy - 6.0, sw + 12.0, sh + 12.0, 5.0)
        cr.fill_preserve()
        cr.set_source_rgb(0.68, 0.75, 0.82)
        cr.set_line_width(1.8)
        cr.stroke()

        # Inner screen canvas
        cr.set_source_rgb(0.955, 0.978, 0.992)
        cr.rectangle(sx, sy, sw, sh)
        cr.fill_preserve()
        cr.set_source_rgb(0.84, 0.89, 0.93)
        cr.set_line_width(1.0)
        cr.stroke()

        # Highlight assigned edges & corners subtly on the bezel
        corners = self._store.gestures.get("hot_corners", {})
        edges = self._store.gestures.get("rub_edges", {})
        corners_on = bool(self._store.config.get("enable_hot_corners", True))
        edges_on = bool(self._store.config.get("enable_rub_edges", True))

        # Edge highlight strips
        edge_coords = {
            "top": (sx + 64, sy, sx + sw - 64, sy),
            "bottom": (sx + 64, sy + sh, sx + sw - 64, sy + sh),
            "left": (sx, sy + 32, sx, sy + sh - 32),
            "right": (sx + sw, sy + 32, sx + sw, sy + sh - 32),
        }
        for ekey, (x1, y1, x2, y2) in edge_coords.items():
            assigned = edges.get(ekey, {}).get("type", "do_nothing") != "do_nothing"
            is_sel = self._selected_zone == ("rub_edges", ekey)
            if is_sel:
                cr.set_source_rgb(0.122, 0.663, 0.878)  # #1FA9E0
                cr.set_line_width(4.0)
            elif assigned and edges_on:
                cr.set_source_rgba(0.153, 0.851, 0.973, 0.7)
                cr.set_line_width(3.0)
            else:
                continue
            cr.move_to(x1, y1)
            cr.line_to(x2, y2)
            cr.stroke()

        # Corner accent arcs
        corner_pts = {
            "left_top": (sx, sy),
            "right_top": (sx + sw, sy),
            "left_bottom": (sx, sy + sh),
            "right_bottom": (sx + sw, sy + sh),
        }
        for ckey, (cx, cy) in corner_pts.items():
            assigned = corners.get(ckey, {}).get("type", "do_nothing") != "do_nothing"
            is_sel = self._selected_zone == ("hot_corners", ckey)
            if is_sel:
                cr.set_source_rgba(0.122, 0.663, 0.878, 0.25)
                cr.arc(cx, cy, 16.0, 0, 2.0 * math.pi)
                cr.fill()
            elif assigned and corners_on:
                cr.set_source_rgba(0.153, 0.851, 0.973, 0.22)
                cr.arc(cx, cy, 12.0, 0, 2.0 * math.pi)
                cr.fill()

    @staticmethod
    def _rounded_rect(cr: Any, x: float, y: float, w: float, h: float, r: float) -> None:
        cr.new_sub_path()
        cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
        cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
        cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
        cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
        cr.close_path()

    # ------------------------------------------------------------------
    # State Sync
    # ------------------------------------------------------------------

    def _zone_title(self, cat: str, key: str) -> str:
        for zcat, zkey, title_k, *_ in _ZONE_DEFS:
            if zcat == cat and zkey == key:
                return t(title_k)
        return key

    def reload_from_store(self) -> None:
        self._loading = True
        cfg = self._store.config
        self._chk_corners.set_active(bool(cfg.get("enable_hot_corners", True)))
        self._chk_edges.set_active(bool(cfg.get("enable_rub_edges", True)))
        self._chk_override_tl.set_active(bool(cfg.get("override_gnome_top_left_corner", False)))
        self._chk_override_tl.set_sensitive(self._chk_corners.get_active())
        self._loading = False

        self._refresh_zone_nodes()
        self._load_selected_zone()

    def _refresh_zone_nodes(self) -> None:
        for cat, key, title_k, short_k, *_ in _ZONE_DEFS:
            btn = self._zone_buttons[(cat, key)]
            cmd = self._store.gestures.get(cat, {}).get(key, {"type": "do_nothing"})
            assigned = cmd.get("type", "do_nothing") != "do_nothing"
            btn.set_label(t(short_k))
            btn.set_tooltip_text(f"{t(title_k)}: {summarize_command(cmd, t)}")
            if assigned:
                btn.add_css_class("assigned")
            else:
                btn.remove_css_class("assigned")
        self._monitor_canvas.queue_draw()

    def _load_selected_zone(self) -> None:
        cat, key = self._selected_zone
        cmd = self._store.gestures.get(cat, {}).get(key, {"type": "do_nothing"})
        title = self._zone_title(cat, key)
        summary = summarize_command(cmd, t)

        self._center_zone_lbl.set_text(title)
        self._center_summary_lbl.set_text(summary)
        self._sel_badge.set_text(f"{t('hotzones.selected_prefix')}{title}")

        cat_enabled = (
            self._chk_corners.get_active()
            if cat == "hot_corners"
            else self._chk_edges.get_active()
        )
        self._disabled_note.set_visible(not cat_enabled)

        self._loading = True
        self._cmd_panel.load_command(cmd, execute_on_modifier=False)
        self._loading = False
        self._monitor_canvas.queue_draw()

    def _on_top_toggle(self, _chk: Gtk.CheckButton) -> None:
        if self._loading:
            return
        self._store.config["enable_hot_corners"] = self._chk_corners.get_active()
        self._store.config["enable_rub_edges"] = self._chk_edges.get_active()
        self._store.config["override_gnome_top_left_corner"] = self._chk_override_tl.get_active()
        self._chk_override_tl.set_sensitive(self._chk_corners.get_active())
        self._store.save_config(notify=True)
        self._load_selected_zone()

    def _on_zone_selected(self, btn: Gtk.ToggleButton, cat: str, key: str) -> None:
        if not btn.get_active():
            return
        self._selected_zone = (cat, key)
        self._load_selected_zone()

    def _on_command_changed(self, cmd: dict[str, Any], _exec_on_mod: bool) -> None:
        if self._loading:
            return
        cat, key = self._selected_zone
        self._store.gestures.setdefault(cat, {})[key] = cmd
        self._center_summary_lbl.set_text(summarize_command(cmd, t))
        self._refresh_zone_nodes()
        if self._save_timer_id:
            GLib.source_remove(self._save_timer_id)
        self._save_timer_id = GLib.timeout_add(250, self._flush_save)

    def _flush_save(self) -> bool:
        self._save_timer_id = 0
        self._store.save_gestures(notify=True)
        return False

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

    def retranslate(self) -> None:
        self._chk_corners.set_label(t("hotzones.enable_corners"))
        self._chk_edges.set_label(t("hotzones.enable_edges"))
        self._chk_override_tl.set_label(t("hotzones.override_gnome_tl"))
        self._chk_override_tl.set_tooltip_text(t("hotzones.override_gnome_tl_tip"))
        self._hint_lbl.set_text(t("hotzones.diagram_hint"))
        self._disabled_note.set_text(t("hotzones.zone_disabled_note"))
        self._cmd_panel.retranslate()
        self._refresh_zone_nodes()
        self._load_selected_zone()
