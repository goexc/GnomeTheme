#!/usr/bin/env python3
"""
Aero7 Task Manager - 1:1 Windows 10 Virtualized Heatmap & Tree Table Engine

Renders high-density Win10 Task Manager tables at 60fps with zero flicker using
Cairo + PangoCairo inside a native GTK4 container with real Gtk.Scrollbar:
  - Authentic Win10 2-line live heatmap column headers (Processes & Users) & 1-line headers
  - Smooth interactive column divider resizing (with live col-resize cursor + persist callback)
  - 4-tier Windows 10 amber/orange heatmap cell shading + cream base on metric columns
  - Exact Win10 translucent selection blue (#CCE8FF + #99D1FF border) & hover (#E5F3FF)
  - Royal-blue Win10 section group headers ("Apps (N)", "Background processes (N)")
  - Collapsible process/user tree disclosure chevrons + cached 16x16 GTK theme icon surfaces
  - Pixel-exact Win10 SysTabControl32 sharp 1px top tab strip
"""

from __future__ import annotations

import dataclasses
import math
import time
from typing import Any, Callable

import cairo
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")

from gi.repository import Gdk, GdkPixbuf, Gtk, Pango, PangoCairo  # noqa: E402


ROW_HEIGHT = 24
SECTION_HEIGHT = 27
HEADER_HEIGHT_TWO_LINE = 52
HEADER_HEIGHT_SINGLE = 28
TYPEAHEAD_TIMEOUT_SEC = 0.800

# Authentic Windows 10 Task Manager 4-tier amber heatmap palette
HEATMAP_BASE_CREAM: tuple[float, float, float, float] = (1.000, 0.980, 0.902, 1.0)  # #FFFAE6
HEATMAP_TIERS_HEX: tuple[str, str, str, str] = (
    "#FFF4C4",
    "#FFE793",
    "#FFD666",
    "#FFC04D",
)
HEATMAP_TIERS_RGBA: tuple[tuple[float, float, float, float], ...] = (
    (1.000, 0.957, 0.769, 1.0),  # Tier 1: #FFF4C4
    (1.000, 0.906, 0.576, 1.0),  # Tier 2: #FFE793
    (1.000, 0.839, 0.400, 1.0),  # Tier 3: #FFD666
    (1.000, 0.753, 0.302, 1.0),  # Tier 4: #FFC04D
)


@dataclasses.dataclass
class ColumnDef:
    key: str
    title: str
    width: int
    min_width: int = 56
    align: str = "left"        # "left" or "right"
    is_heatmap: bool = False   # Win10 metric column (amber heatmap + 2-line header %)
    header_metric: str = ""    # e.g. "14%"
    header_heat: float = 0.0   # 0.0 .. 1.0 global load heat for header tint
    visible: bool = True       # Column visibility (toggled via Select columns...)
    locked: bool = False       # Locked primary column (cannot be hidden)


@dataclasses.dataclass
class TableRow:
    row_id: str
    kind: str = "item"         # "section", "group", "child", "item"
    cells: dict[str, str] = dataclasses.field(default_factory=dict)
    heats: dict[str, float] = dataclasses.field(default_factory=dict)  # col_key -> 0..1
    cell_colors: dict[str, tuple[float, float, float, float]] = dataclasses.field(default_factory=dict)
    icon_name: str = ""
    icon_fallback: str = "app"  # "app", "bg", "sys", "svc", "user"
    indent: int = 0
    expandable: bool = False
    expanded: bool = False
    count_suffix: str = ""     # e.g. " (5)" rendered next to Name
    payload: Any = None


# ---------------------------------------------------------------------------
# Cached 16x16 GTK IconTheme -> Cairo ImageSurface Loader (GTK4-safe)
# ---------------------------------------------------------------------------

class _IconSurfaceCache:
    def __init__(self) -> None:
        self._cache: dict[tuple[str, int], cairo.ImageSurface | None] = {}
        self._theme: Gtk.IconTheme | None = None

    def _get_theme(self) -> Gtk.IconTheme | None:
        if self._theme is None:
            display = Gdk.Display.get_default()
            if display is not None:
                self._theme = Gtk.IconTheme.get_for_display(display)
        return self._theme

    def get(self, icon_name: str, size: int = 16) -> cairo.ImageSurface | None:
        if not icon_name:
            return None
        key = (icon_name, size)
        if key in self._cache:
            return self._cache[key]

        surf: cairo.ImageSurface | None = None
        try:
            theme = self._get_theme()
            if theme is not None and theme.has_icon(icon_name):
                paintable = theme.lookup_icon(
                    icon_name,
                    None,
                    size,
                    1,
                    Gtk.TextDirection.LTR,
                    Gtk.IconLookupFlags.NONE,
                )
                gfile = paintable.get_file() if paintable is not None else None
                fpath = gfile.get_path() if gfile is not None else None
                if fpath:
                    pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(fpath, size, size, True)
                    if pb is not None:
                        surf = _pixbuf_to_cairo_surface(pb)
        except Exception:
            surf = None

        if len(self._cache) > 256:
            self._cache.clear()
        self._cache[key] = surf
        return surf


def _pixbuf_to_cairo_surface(pb: GdkPixbuf.Pixbuf) -> cairo.ImageSurface:
    """Convert GdkPixbuf RGBA/RGB to premultiplied little-endian BGRA cairo.ImageSurface."""
    w = pb.get_width()
    h = pb.get_height()
    n_ch = pb.get_n_channels()
    rowstride = pb.get_rowstride()
    raw = pb.get_pixels()

    stride = cairo.ImageSurface.format_stride_for_width(cairo.FORMAT_ARGB32, w)
    buf = bytearray(stride * h)
    for y in range(h):
        src_off = y * rowstride
        dst_off = y * stride
        for x in range(w):
            si = src_off + x * n_ch
            di = dst_off + x * 4
            r = raw[si]
            g = raw[si + 1]
            b = raw[si + 2]
            a = raw[si + 3] if n_ch >= 4 else 255
            if a == 255:
                buf[di] = b
                buf[di + 1] = g
                buf[di + 2] = r
                buf[di + 3] = 255
            elif a > 0:
                buf[di] = (b * a + 127) // 255
                buf[di + 1] = (g * a + 127) // 255
                buf[di + 2] = (r * a + 127) // 255
                buf[di + 3] = a
    return cairo.ImageSurface.create_for_data(buf, cairo.FORMAT_ARGB32, w, h, stride)


_ICON_CACHE = _IconSurfaceCache()


def _heatmap_rgba(heat: float, is_header: bool = False) -> tuple[float, float, float, float]:
    """
    Authentic Windows 10 Task Manager 4-tier amber heatmap palette:
      Tier 1: #FFF4C4 | Tier 2: #FFE793 | Tier 3: #FFD666 | Tier 4: #FFC04D
    Even at 0%, Win10 metric body cells carry a subtle warm cream base (#FFFAE6),
    while 0% summary headers stay crisp white (#FFFFFF).
    """
    h = max(0.0, min(1.0, heat))
    if is_header:
        if h < 0.05:
            return (1.0, 1.0, 1.0, 1.0)
        if h < 0.25:
            return HEATMAP_TIERS_RGBA[0]  # #FFF4C4
        if h < 0.55:
            return HEATMAP_TIERS_RGBA[1]  # #FFE793
        if h < 0.80:
            return HEATMAP_TIERS_RGBA[2]  # #FFD666
        return HEATMAP_TIERS_RGBA[3]      # #FFC04D

    # Body heatmap cells
    if h < 0.008:
        return HEATMAP_BASE_CREAM         # #FFFAE6 (classic Win10 0% cream base)
    if h < 0.12:
        return HEATMAP_TIERS_RGBA[0]      # #FFF4C4
    if h < 0.35:
        return HEATMAP_TIERS_RGBA[1]      # #FFE793
    if h < 0.65:
        return HEATMAP_TIERS_RGBA[2]      # #FFD666
    return HEATMAP_TIERS_RGBA[3]          # #FFC04D


def _draw_fallback_icon(cr, kind: str, x: float, y: float) -> None:
    """Crisp 16x16 Win10-style vector fallback icons when no themed icon exists."""
    cr.save()
    if kind == "app":
        # Mini classic application window
        cr.set_source_rgb(0.96, 0.98, 1.0)
        cr.rectangle(x + 1.5, y + 2.5, 13.0, 11.0)
        cr.fill()
        cr.set_source_rgb(0.11, 0.49, 0.78)
        cr.rectangle(x + 1.5, y + 2.5, 13.0, 3.5)
        cr.fill()
        cr.set_source_rgb(0.24, 0.42, 0.62)
        cr.set_line_width(1.0)
        cr.rectangle(x + 1.5, y + 2.5, 13.0, 11.0)
        cr.stroke()
    elif kind == "user":
        # Classic Win10 blue-slate user silhouette avatar
        cx = x + 8.0
        cr.set_source_rgb(0.15, 0.44, 0.70)
        cr.arc(cx, y + 5.2, 2.9, 0, math.tau)
        cr.fill()
        cr.new_path()
        cr.arc(cx, y + 14.4, 5.4, math.pi * 1.08, math.pi * 1.92)
        cr.line_to(cx + 5.2, y + 14.5)
        cr.line_to(cx - 5.2, y + 14.5)
        cr.close_path()
        cr.fill()
    elif kind == "svc":
        # Mini green/slate service cog
        cx, cy = x + 8.0, y + 8.0
        cr.set_source_rgb(0.32, 0.56, 0.30)
        for i in range(8):
            ang = i * (math.pi / 4.0)
            cr.rectangle(cx + math.cos(ang) * 5.2 - 1.2, cy + math.sin(ang) * 5.2 - 1.2, 2.4, 2.4)
        cr.fill()
        cr.arc(cx, cy, 4.4, 0, math.tau)
        cr.fill()
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.arc(cx, cy, 1.8, 0, math.tau)
        cr.fill()
    else:
        # Classic Win10 dark-slate gear (background / system process)
        cx, cy = x + 8.0, y + 8.0
        cr.set_source_rgb(0.38, 0.44, 0.50) if kind == "bg" else cr.set_source_rgb(0.26, 0.36, 0.48)
        for i in range(8):
            ang = i * (math.pi / 4.0)
            cr.rectangle(cx + math.cos(ang) * 5.0 - 1.1, cy + math.sin(ang) * 5.0 - 1.1, 2.2, 2.2)
        cr.fill()
        cr.arc(cx, cy, 4.2, 0, math.tau)
        cr.fill()
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.arc(cx, cy, 1.7, 0, math.tau)
        cr.fill()
    cr.restore()


def _keyval_to_typeahead_char(keyval: int) -> str:
    """Convert a GDK keyval into a printable type-ahead character, or '' for non-printable keys."""
    try:
        uni = int(Gdk.keyval_to_unicode(keyval))
        if uni > 0:
            ch = chr(uni)
            if ch.isprintable():
                return ch
    except Exception:
        pass
    if 0x20 <= keyval <= 0x7E:
        return chr(keyval)
    return ""


def find_typeahead_row_index(
    rows: list[TableRow],
    col_key: str,
    prefix: str,
    current_row_idx: int = -1,
    *,
    cycle_after_current: bool = False,
) -> int | None:
    """
    Find a selectable (non-section) row index whose `col_key` text starts with `prefix`
    (case-insensitive).

    - Skips all `row.kind == "section"` headers.
    - When `cycle_after_current=True`, searches strictly after `current_row_idx` (wrapping
      around) so repeated single-character presses cycle through matching rows.
    - Otherwise searches starting at `current_row_idx` (or 0) so incremental multi-character
      typing stays on a still-matching row and advances to the first refined match.
    """
    needle = (prefix or "").lower()
    if not needle or not rows or not col_key:
        return None
    selectable = [i for i, r in enumerate(rows) if r.kind != "section"]
    if not selectable:
        return None
    n = len(selectable)
    cur_pos = -1
    if current_row_idx in selectable:
        cur_pos = selectable.index(current_row_idx)
    if cycle_after_current:
        start_pos = (cur_pos + 1) % n if cur_pos >= 0 else 0
    else:
        start_pos = cur_pos if cur_pos >= 0 else 0
    for offset in range(n):
        idx = selectable[(start_pos + offset) % n]
        cell_text = str(rows[idx].cells.get(col_key, "")).strip().lower()
        if cell_text.startswith(needle):
            return idx
    return None


# ---------------------------------------------------------------------------
# Virtualized Win10 Table Widget
# ---------------------------------------------------------------------------

class Win10Table(Gtk.Box):
    def __init__(
        self,
        columns: list[ColumnDef],
        two_line_header: bool = False,
        on_sort: Callable[[str, bool], None] | None = None,
        on_select: Callable[[TableRow | None], None] | None = None,
        on_toggle_expand: Callable[[TableRow], None] | None = None,
        on_context_menu: Callable[[TableRow, Gtk.Widget, float, float], None] | None = None,
        on_activate: Callable[[TableRow], None] | None = None,
        on_delete_key: Callable[[TableRow], None] | None = None,
        on_col_resize: Callable[[], None] | None = None,
        on_header_context_menu: Callable[[Gtk.Widget, float, float], None] | None = None,
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.add_css_class("win10-table-root")
        self.set_hexpand(True)
        self.set_vexpand(True)

        self.columns: list[ColumnDef] = columns
        self.two_line_header = two_line_header
        self.header_height = HEADER_HEIGHT_TWO_LINE if two_line_header else HEADER_HEIGHT_SINGLE

        self.on_sort = on_sort
        self.on_select = on_select
        self.on_toggle_expand = on_toggle_expand
        self.on_context_menu = on_context_menu
        self.on_activate = on_activate
        self.on_delete_key = on_delete_key
        self.on_col_resize = on_col_resize
        self.on_header_context_menu = on_header_context_menu

        self.rows: list[TableRow] = []
        self._row_offsets: list[int] = []
        self._total_height: int = 0

        self.sort_key: str = columns[0].key if columns else ""
        self.sort_asc: bool = True
        self.selected_id: str | None = None
        self.hover_row_idx: int = -1
        self.hover_chevron_idx: int = -1
        self.hover_header_idx: int = -1
        self._window_active: bool = True
        self._resize_col_idx: int = -1
        self._resize_col: ColumnDef | None = None
        self._resize_start_x: float = 0.0
        self._resize_orig_w: int = 0
        self._typeahead_buf: str = ""
        self._typeahead_last_ts: float = 0.0
        self._monotonic_fn: Callable[[], float] = time.monotonic

        # Header DrawingArea
        self.header_area = Gtk.DrawingArea()
        self.header_area.set_hexpand(True)
        self.header_area.set_size_request(200, self.header_height)
        self.header_area.set_draw_func(self._draw_header)
        self.append(self.header_area)

        # Body row: DrawingArea + Vertical Scrollbar
        body_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        body_box.set_hexpand(True)
        body_box.set_vexpand(True)
        self.append(body_box)

        self.body_area = Gtk.DrawingArea()
        self.body_area.set_hexpand(True)
        self.body_area.set_vexpand(True)
        self.body_area.set_focusable(True)
        self.body_area.set_draw_func(self._draw_body)
        body_box.append(self.body_area)

        self.vadj = Gtk.Adjustment(value=0, lower=0, upper=100, step_increment=ROW_HEIGHT, page_increment=240, page_size=100)
        self.vadj.connect("value-changed", lambda _a: self.body_area.queue_draw())
        self.vscroll = Gtk.Scrollbar(orientation=Gtk.Orientation.VERTICAL, adjustment=self.vadj)
        self.vscroll.add_css_class("win10-scrollbar")
        body_box.append(self.vscroll)

        # Horizontal scrollbar (only visible when needed)
        self.hadj = Gtk.Adjustment(value=0, lower=0, upper=100, step_increment=24, page_increment=120, page_size=100)
        self.hadj.connect("value-changed", self._on_hscroll)
        self.hscroll = Gtk.Scrollbar(orientation=Gtk.Orientation.HORIZONTAL, adjustment=self.hadj)
        self.hscroll.add_css_class("win10-scrollbar")
        self.hscroll.set_visible(False)
        self.append(self.hscroll)

        self._install_controllers()

    def _on_hscroll(self, *_args) -> None:
        self.header_area.queue_draw()
        self.body_area.queue_draw()

    def _install_controllers(self) -> None:
        # Header hover & click/resize
        hm = Gtk.EventControllerMotion()
        hm.connect("motion", self._on_header_motion)
        hm.connect("leave", self._on_header_leave)
        self.header_area.add_controller(hm)

        hd = Gtk.GestureDrag()
        hd.set_button(1)
        hd.connect("drag-begin", self._on_header_drag_begin)
        hd.connect("drag-update", self._on_header_drag_update)
        hd.connect("drag-end", self._on_header_drag_end)
        self.header_area.add_controller(hd)

        hc = Gtk.GestureClick()
        hc.set_button(3)
        hc.connect("pressed", self._on_header_right_click)
        self.header_area.add_controller(hc)

        # Body motion, click, scroll, keyboard
        bm = Gtk.EventControllerMotion()
        bm.connect("motion", self._on_body_motion)
        bm.connect("leave", self._on_body_leave)
        self.body_area.add_controller(bm)

        bc = Gtk.GestureClick()
        bc.set_button(0)  # Left & Right clicks
        bc.connect("pressed", self._on_body_pressed)
        self.body_area.add_controller(bc)

        bs = Gtk.EventControllerScroll(flags=Gtk.EventControllerScrollFlags.VERTICAL)
        bs.connect("scroll", self._on_body_scroll)
        self.body_area.add_controller(bs)

        bk = Gtk.EventControllerKey()
        bk.connect("key-pressed", self._on_body_key)
        self.body_area.add_controller(bk)

        self.body_area.connect("resize", lambda *_a: (self._sync_adjustments(), self.header_area.queue_draw()))

    # -----------------------------------------------------------------------
    # Public Data API
    # -----------------------------------------------------------------------

    def set_rows(self, rows: list[TableRow]) -> None:
        self.rows = rows
        offsets: list[int] = []
        y = 0
        for r in rows:
            offsets.append(y)
            y += SECTION_HEIGHT if r.kind == "section" else ROW_HEIGHT
        self._row_offsets = offsets
        self._total_height = y
        self._sync_adjustments()
        self.header_area.queue_draw()
        self.body_area.queue_draw()

    def set_sort(self, key: str, asc: bool) -> None:
        self.sort_key = key
        self.sort_asc = asc
        self.header_area.queue_draw()

    def set_window_active(self, active: bool) -> None:
        val = bool(active)
        if self._window_active != val:
            self._window_active = val
            self.header_area.queue_draw()
            self.body_area.queue_draw()

    def _visible_columns(self) -> list[ColumnDef]:
        vis = [c for c in self.columns if c.visible]
        return vis if vis else self.columns[:1]

    def get_column_widths(self) -> dict[str, int]:
        return {c.key: int(c.width) for c in self.columns}

    def apply_column_widths(self, widths: dict[str, int]) -> None:
        changed = False
        for c in self.columns:
            val = widths.get(c.key)
            if isinstance(val, int):
                clamped = max(c.min_width, min(1600, val))
                if clamped != c.width:
                    c.width = clamped
                    changed = True
        if changed:
            self._sync_adjustments()
            self.header_area.queue_draw()
            self.body_area.queue_draw()

    def get_column_visibility(self) -> dict[str, bool]:
        return {c.key: bool(c.visible) for c in self.columns}

    def apply_column_visibility(self, visibility: dict[str, bool]) -> None:
        changed = False
        for idx, c in enumerate(self.columns):
            if idx == 0 or c.locked:
                if not c.visible:
                    c.visible = True
                    changed = True
                continue
            if c.key in visibility and isinstance(visibility[c.key], bool):
                if c.visible != visibility[c.key]:
                    c.visible = visibility[c.key]
                    changed = True
        if changed:
            self.hover_header_idx = -1
            self._sync_adjustments()
            self.header_area.queue_draw()
            self.body_area.queue_draw()

    def set_column_visible(self, key: str, visible: bool) -> None:
        self.apply_column_visibility({key: bool(visible)})

    def get_selected_row(self) -> TableRow | None:
        if self.selected_id is None:
            return None
        for r in self.rows:
            if r.row_id == self.selected_id:
                return r
        return None

    def select_row_id(self, row_id: str, scroll_into_view: bool = True) -> None:
        self.selected_id = row_id
        idx = -1
        for i, r in enumerate(self.rows):
            if r.row_id == row_id:
                idx = i
                break
        if idx >= 0 and scroll_into_view:
            self._ensure_row_visible(idx)
        if self.on_select:
            self.on_select(self.rows[idx] if idx >= 0 else None)
        self.body_area.queue_draw()

    def _sync_adjustments(self) -> None:
        vh = max(1, self.body_area.get_height())
        vw = max(1, self.body_area.get_width())
        upper_v = max(vh, self._total_height)
        self.vadj.set_upper(upper_v)
        self.vadj.set_page_size(vh)
        if self.vadj.get_value() > upper_v - vh:
            self.vadj.set_value(max(0, upper_v - vh))

        vis_cols = self._visible_columns()
        tot_w = sum(c.width for c in vis_cols)
        need_h = tot_w > vw + 2
        self.hscroll.set_visible(need_h)
        if need_h:
            self.hadj.set_upper(tot_w)
            self.hadj.set_page_size(vw)
            if self.hadj.get_value() > tot_w - vw:
                self.hadj.set_value(max(0, tot_w - vw))
        else:
            self.hadj.set_value(0)

    def _col_bounds(self, viewport_w: float) -> list[tuple[float, float]]:
        """Compute (x0, x1) for each visible column; first column stretches to fill spare space cleanly."""
        vis_cols = self._visible_columns()
        tot = sum(c.width for c in vis_cols)
        extra = max(0.0, viewport_w - tot)
        hx = self.hadj.get_value()
        bounds: list[tuple[float, float]] = []
        cx = -hx
        for idx, col in enumerate(vis_cols):
            cw = float(col.width) + (extra if idx == 0 else 0.0)
            bounds.append((cx, cx + cw))
            cx += cw
        return bounds

    def _row_index_at_y(self, y_view: float) -> int:
        y = y_view + self.vadj.get_value()
        if y < 0 or y >= self._total_height or not self.rows:
            return -1
        lo, hi = 0, len(self.rows) - 1
        while lo <= hi:
            mid = (lo + hi) // 2
            top = self._row_offsets[mid]
            rh = SECTION_HEIGHT if self.rows[mid].kind == "section" else ROW_HEIGHT
            if top <= y < top + rh:
                return mid
            if y < top:
                hi = mid - 1
            else:
                lo = mid + 1
        return -1

    def _ensure_row_visible(self, idx: int) -> None:
        if idx < 0 or idx >= len(self.rows):
            return
        top = self._row_offsets[idx]
        rh = SECTION_HEIGHT if self.rows[idx].kind == "section" else ROW_HEIGHT
        cur = self.vadj.get_value()
        page = max(ROW_HEIGHT, self.body_area.get_height())
        if top < cur:
            self.vadj.set_value(top)
        elif top + rh > cur + page:
            self.vadj.set_value(max(0.0, top + rh - page))

    # -----------------------------------------------------------------------
    # Header Mouse Interaction (Sort + Column Resizing)
    # -----------------------------------------------------------------------

    def _header_viewport_width(self) -> float:
        bw = self.body_area.get_width()
        if bw > 0:
            return float(bw)
        return float(self.header_area.get_width())

    def _hit_splitter(self, x: float) -> int:
        bounds = self._col_bounds(self._header_viewport_width())
        for idx, (_x0, x1) in enumerate(bounds):
            if abs(x - x1) <= 4.5:
                return idx
        return -1

    def _on_header_motion(self, _ctrl, x: float, _y: float) -> None:
        if self._resize_col_idx >= 0:
            return
        sp = self._hit_splitter(x)
        if sp >= 0:
            self.header_area.set_cursor(Gdk.Cursor.new_from_name("col-resize"))
            if self.hover_header_idx != -1:
                self.hover_header_idx = -1
                self.header_area.queue_draw()
            return

        self.header_area.set_cursor(None)
        bounds = self._col_bounds(self._header_viewport_width())
        hit = -1
        for idx, (x0, x1) in enumerate(bounds):
            if x0 <= x < x1:
                hit = idx
                break
        if hit != self.hover_header_idx:
            self.hover_header_idx = hit
            self.header_area.queue_draw()

    def _on_header_leave(self, _ctrl) -> None:
        if self._resize_col_idx < 0:
            self.header_area.set_cursor(None)
        if self.hover_header_idx != -1:
            self.hover_header_idx = -1
            self.header_area.queue_draw()

    def _on_header_right_click(self, _gesture: Gtk.GestureClick, _n_press: int, x: float, y: float) -> None:
        if self.on_header_context_menu:
            self.on_header_context_menu(self.header_area, x, y)

    def _on_header_drag_begin(self, _gesture, x: float, _y: float) -> None:
        vis_cols = self._visible_columns()
        sp = self._hit_splitter(x)
        if 0 <= sp < len(vis_cols):
            self._resize_col_idx = sp
            self._resize_col = vis_cols[sp]
            self._resize_start_x = x
            bounds = self._col_bounds(self._header_viewport_width())
            self._resize_orig_w = int(bounds[sp][1] - bounds[sp][0])
            self.header_area.set_cursor(Gdk.Cursor.new_from_name("col-resize"))
        else:
            self._resize_col_idx = -1
            self._resize_col = None
            self._resize_start_x = x

    def _on_header_drag_update(self, _gesture, offset_x: float, _offset_y: float) -> None:
        if self._resize_col is not None:
            col = self._resize_col
            col.width = max(col.min_width, min(1600, int(self._resize_orig_w + offset_x)))
            self._sync_adjustments()
            self.header_area.queue_draw()
            self.body_area.queue_draw()

    def _on_header_drag_end(self, _gesture, offset_x: float, _offset_y: float) -> None:
        if self._resize_col is not None or self._resize_col_idx >= 0:
            self._resize_col_idx = -1
            self._resize_col = None
            self.header_area.set_cursor(None)
            if self.on_col_resize:
                self.on_col_resize()
            return
        # Click without drag -> sort column
        if abs(offset_x) < 5.0:
            x = self._resize_start_x
            vis_cols = self._visible_columns()
            bounds = self._col_bounds(self._header_viewport_width())
            for idx, (x0, x1) in enumerate(bounds):
                if x0 <= x < x1 and idx < len(vis_cols):
                    col = vis_cols[idx]
                    if self.sort_key == col.key:
                        self.sort_asc = not self.sort_asc
                    else:
                        self.sort_key = col.key
                        # Win10 default: metric columns sort descending first, text columns ascending
                        self.sort_asc = not col.is_heatmap
                    self.header_area.queue_draw()
                    if self.on_sort:
                        self.on_sort(self.sort_key, self.sort_asc)
                    break

    # -----------------------------------------------------------------------
    # Body Mouse & Keyboard Interaction
    # -----------------------------------------------------------------------

    def _is_in_chevron(self, row: TableRow, x: float) -> bool:
        if not row.expandable:
            return False
        hx = self.hadj.get_value()
        cx = 6.0 + row.indent * 18.0 - hx
        return cx - 4.0 <= x <= cx + 16.0

    def _on_body_motion(self, _ctrl, x: float, y: float) -> None:
        idx = self._row_index_at_y(y)
        chev = idx if (idx >= 0 and self._is_in_chevron(self.rows[idx], x)) else -1
        if idx != self.hover_row_idx or chev != self.hover_chevron_idx:
            self.hover_row_idx = idx
            self.hover_chevron_idx = chev
            self.body_area.queue_draw()

    def _on_body_leave(self, _ctrl) -> None:
        if self.hover_row_idx != -1 or self.hover_chevron_idx != -1:
            self.hover_row_idx = -1
            self.hover_chevron_idx = -1
            self.body_area.queue_draw()

    def _on_body_pressed(self, gesture: Gtk.GestureClick, n_press: int, x: float, y: float) -> None:
        self.body_area.grab_focus()
        idx = self._row_index_at_y(y)
        if idx < 0:
            return
        row = self.rows[idx]
        if row.kind == "section":
            return

        btn = gesture.get_current_button()
        if btn == 1 and self._is_in_chevron(row, x):
            if self.on_toggle_expand:
                self.on_toggle_expand(row)
            return

        if self.selected_id != row.row_id:
            self.selected_id = row.row_id
            if self.on_select:
                self.on_select(row)
            self.body_area.queue_draw()

        if btn == 1 and n_press == 2:
            if row.expandable and self.on_toggle_expand:
                self.on_toggle_expand(row)
            elif self.on_activate:
                self.on_activate(row)
        elif btn == 3 and self.on_context_menu:
            self.on_context_menu(row, self.body_area, x, y)

    def _on_body_scroll(self, ctrl: Gtk.EventControllerScroll, _dx: float, dy: float) -> bool:
        step = ROW_HEIGHT * 3.0
        get_unit = getattr(ctrl, "get_unit", None)
        if callable(get_unit):
            try:
                if get_unit() == Gdk.ScrollUnit.SURFACE:
                    step = 1.0
            except Exception:
                pass
        val = self.vadj.get_value() + dy * step
        max_v = max(0.0, self.vadj.get_upper() - self.vadj.get_page_size())
        self.vadj.set_value(max(0.0, min(max_v, val)))
        return True

    def _on_body_key(self, _ctrl, keyval: int, _keycode: int, state: Gdk.ModifierType) -> bool:
        selectable = [i for i, r in enumerate(self.rows) if r.kind != "section"]
        if not selectable:
            return False

        cur_pos = -1
        for pos, idx in enumerate(selectable):
            if self.rows[idx].row_id == self.selected_id:
                cur_pos = pos
                break

        if keyval == Gdk.KEY_Down:
            self._typeahead_buf = ""
            nxt = selectable[min(len(selectable) - 1, cur_pos + 1)] if cur_pos >= 0 else selectable[0]
            self.select_row_id(self.rows[nxt].row_id, scroll_into_view=True)
            return True
        if keyval == Gdk.KEY_Up:
            self._typeahead_buf = ""
            prv = selectable[max(0, cur_pos - 1)] if cur_pos >= 0 else selectable[0]
            self.select_row_id(self.rows[prv].row_id, scroll_into_view=True)
            return True
        if keyval == Gdk.KEY_Page_Down:
            self._typeahead_buf = ""
            jump = max(1, int(self.body_area.get_height() // ROW_HEIGHT) - 1)
            nxt = selectable[min(len(selectable) - 1, max(0, cur_pos) + jump)]
            self.select_row_id(self.rows[nxt].row_id, scroll_into_view=True)
            return True
        if keyval == Gdk.KEY_Page_Up:
            self._typeahead_buf = ""
            jump = max(1, int(self.body_area.get_height() // ROW_HEIGHT) - 1)
            prv = selectable[max(0, max(0, cur_pos) - jump)]
            self.select_row_id(self.rows[prv].row_id, scroll_into_view=True)
            return True
        if keyval == Gdk.KEY_Home:
            self._typeahead_buf = ""
            self.select_row_id(self.rows[selectable[0]].row_id, scroll_into_view=True)
            return True
        if keyval == Gdk.KEY_End:
            self._typeahead_buf = ""
            self.select_row_id(self.rows[selectable[-1]].row_id, scroll_into_view=True)
            return True
        if keyval == getattr(Gdk, "KEY_Escape", 0xFF1B) and self._typeahead_buf:
            self._typeahead_buf = ""
            return True
        if keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter) and cur_pos >= 0:
            self._typeahead_buf = ""
            row = self.rows[selectable[cur_pos]]
            if row.expandable and self.on_toggle_expand:
                self.on_toggle_expand(row)
                return True
            if self.on_activate:
                self.on_activate(row)
                return True
        if (
            (keyval == Gdk.KEY_Menu or (keyval == Gdk.KEY_F10 and bool(state & Gdk.ModifierType.SHIFT_MASK)))
            and cur_pos >= 0
            and self.on_context_menu
        ):
            self._typeahead_buf = ""
            row_idx = selectable[cur_pos]
            row = self.rows[row_idx]
            self._ensure_row_visible(row_idx)
            ry = self._row_offsets[row_idx] - self.vadj.get_value()
            rh = SECTION_HEIGHT if row.kind == "section" else ROW_HEIGHT
            bw = max(80.0, float(self.body_area.get_width()))
            bh = max(float(ROW_HEIGHT), float(self.body_area.get_height()))
            px = min(max(24.0, bw * 0.25), 140.0)
            py = max(4.0, min(bh - 4.0, ry + rh * 0.5))
            self.on_context_menu(row, self.body_area, px, py)
            return True
        if keyval == Gdk.KEY_Right and cur_pos >= 0:
            row = self.rows[selectable[cur_pos]]
            if row.expandable and not row.expanded and self.on_toggle_expand:
                self.on_toggle_expand(row)
                return True
        if keyval == Gdk.KEY_Left and cur_pos >= 0:
            row = self.rows[selectable[cur_pos]]
            if row.expandable and row.expanded and self.on_toggle_expand:
                self.on_toggle_expand(row)
                return True
        if keyval == Gdk.KEY_Delete and cur_pos >= 0:
            self._typeahead_buf = ""
            row = self.rows[selectable[cur_pos]]
            if self.on_delete_key:
                self.on_delete_key(row)
                return True

        # Authentic Win10 Task Manager 800ms incremental type-ahead row jump on first visible text column
        mod_type = getattr(Gdk, "ModifierType", None)
        ctrl_mask = int(getattr(mod_type, "CONTROL_MASK", 0)) if mod_type else 0
        alt_mask = int(getattr(mod_type, "ALT_MASK", 0)) if mod_type else 0
        super_mask = int(getattr(mod_type, "SUPER_MASK", 0)) if mod_type else 0
        if not (int(state) & (ctrl_mask | alt_mask | super_mask)):
            ch = _keyval_to_typeahead_char(keyval)
            if ch and (not ch.isspace() or bool(self._typeahead_buf)):
                vis_cols = self._visible_columns()
                first_col = next(
                    (c for c in vis_cols if not getattr(c, "is_heatmap", False)),
                    vis_cols[0] if vis_cols else None,
                )
                if first_col is not None:
                    cur_row_idx = selectable[cur_pos] if cur_pos >= 0 else -1
                    return self._handle_typeahead_char(ch, first_col.key, cur_row_idx)
        return False

    def _handle_typeahead_char(self, ch: str, col_key: str, cur_row_idx: int) -> bool:
        now = float(self._monotonic_fn())
        if (now - self._typeahead_last_ts) > TYPEAHEAD_TIMEOUT_SEC:
            self._typeahead_buf = ""
        self._typeahead_last_ts = now

        low = ch.lower()
        # Repeated single char within 800ms cycles through matching rows (skipping section headers)
        if self._typeahead_buf == low:
            hit = find_typeahead_row_index(
                self.rows,
                col_key,
                low,
                current_row_idx=cur_row_idx,
                cycle_after_current=True,
            )
            if hit is not None and hit != cur_row_idx:
                self.select_row_id(self.rows[hit].row_id, scroll_into_view=True)
                return True
            # If no other single-char match exists, try double-char prefix (e.g. "cc")
            dbl = low + low
            hit_dbl = find_typeahead_row_index(
                self.rows,
                col_key,
                dbl,
                current_row_idx=cur_row_idx,
                cycle_after_current=False,
            )
            if hit_dbl is not None:
                self._typeahead_buf = dbl
                self.select_row_id(self.rows[hit_dbl].row_id, scroll_into_view=True)
                return True
            return hit is not None

        candidate = self._typeahead_buf + low
        hit = find_typeahead_row_index(
            self.rows,
            col_key,
            candidate,
            current_row_idx=cur_row_idx,
            cycle_after_current=False,
        )
        if hit is not None:
            self._typeahead_buf = candidate
            self.select_row_id(self.rows[hit].row_id, scroll_into_view=True)
            return True

        # Fallback: restart prefix from the newly typed character
        if len(candidate) > 1:
            self._typeahead_buf = low
            hit_single = find_typeahead_row_index(
                self.rows,
                col_key,
                low,
                current_row_idx=cur_row_idx,
                cycle_after_current=True,
            )
            if hit_single is not None:
                self.select_row_id(self.rows[hit_single].row_id, scroll_into_view=True)
                return True
        return False

    # -----------------------------------------------------------------------
    # Cairo Painting (1:1 Windows 10 Header + Virtualized Body)
    # -----------------------------------------------------------------------

    def _make_layout(
        self,
        cr,
        text: str,
        size_pt: float,
        max_w: float,
        align: str = "left",
        weight: Pango.Weight = Pango.Weight.NORMAL,
    ) -> Pango.Layout:
        layout = PangoCairo.create_layout(cr)
        desc = Pango.FontDescription()
        desc.set_family("Segoe UI, Noto Sans, Sans")
        desc.set_size(int(size_pt * Pango.SCALE))
        desc.set_weight(weight)
        layout.set_font_description(desc)
        layout.set_text(text, -1)
        if max_w > 0:
            layout.set_width(int(max_w * Pango.SCALE))
            layout.set_ellipsize(Pango.EllipsizeMode.END)
        layout.set_alignment(Pango.Alignment.RIGHT if align == "right" else Pango.Alignment.LEFT)
        return layout

    def _draw_header(self, _area, cr, w: int, h: int) -> None:
        # Pure white header base
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.rectangle(0, 0, w, h)
        cr.fill()

        aa_none = getattr(cairo, "ANTIALIAS_NONE", cairo.ANTIALIAS_DEFAULT)
        aa_best = getattr(cairo, "ANTIALIAS_BEST", cairo.ANTIALIAS_DEFAULT)

        body_w = self._header_viewport_width()
        vis_cols = self._visible_columns()
        bounds = self._col_bounds(body_w)
        last_idx = len(vis_cols) - 1
        for idx, (col, (x0, x1)) in enumerate(zip(vis_cols, bounds)):
            cw = x1 - x0
            if x1 < 0 or x0 > body_w or cw <= 1:
                continue

            # Column header background (live global heatmap or hover blue)
            has_heat_bg = False
            if idx == self.hover_header_idx:
                cr.set_source_rgb(0.851, 0.922, 0.976)  # #D9EBF9 Win10 header hover
            elif col.is_heatmap and self.two_line_header:
                rgba = _heatmap_rgba(col.header_heat, is_header=True)
                has_heat_bg = col.header_heat >= 0.05
                cr.set_source_rgba(*rgba)
            else:
                cr.set_source_rgb(1.0, 1.0, 1.0)
            cr.rectangle(x0, 0, cw, h - 1)
            cr.fill()

            # Win10 centered top sort chevron (^ / v) with clean top breathing room
            if col.key == self.sort_key:
                cr.save()
                cr.set_antialias(aa_best)
                cx = math.floor(x0 + cw / 2.0) + 0.5
                cy = 7.5 if self.two_line_header else 5.0
                cr.set_source_rgb(0.28, 0.32, 0.38)
                cr.set_line_width(1.15)
                cr.set_line_cap(cairo.LINE_CAP_ROUND)
                cr.set_line_join(cairo.LINE_JOIN_ROUND)
                cr.new_path()
                if self.sort_asc:
                    cr.move_to(cx - 3.2, cy + 1.6)
                    cr.line_to(cx, cy - 1.6)
                    cr.line_to(cx + 3.2, cy + 1.6)
                else:
                    cr.move_to(cx - 3.2, cy - 1.6)
                    cr.line_to(cx, cy + 1.6)
                    cr.line_to(cx + 3.2, cy - 1.6)
                cr.stroke()
                cr.restore()

            # Text labels
            pad = 8.0
            avail = max(8.0, cw - pad * 2)
            if self.two_line_header and col.is_heatmap:
                lay_m = self._make_layout(cr, col.header_metric, 13.0, avail, align="right", weight=Pango.Weight.NORMAL)
                cr.set_source_rgb(0.09, 0.09, 0.09)
                cr.move_to(x0 + pad, 11.5)
                PangoCairo.show_layout(cr, lay_m)

                lay_t = self._make_layout(cr, col.title, 8.4, avail, align="right", weight=Pango.Weight.NORMAL)
                cr.set_source_rgb(0.29, 0.31, 0.34)
                cr.move_to(x0 + pad, h - 18.0)
                PangoCairo.show_layout(cr, lay_t)
            else:
                lay = self._make_layout(cr, col.title, 8.6, avail, align=col.align)
                _, th = lay.get_pixel_size()
                if self.two_line_header:
                    ty = h - 18.0
                else:
                    ty = (h - th) / 2.0 + (2.0 if col.key == self.sort_key else 0.5)
                cr.set_source_rgb(0.26, 0.28, 0.31)
                cr.move_to(x0 + pad, ty)
                PangoCairo.show_layout(cr, lay)

            # Crisp 0.5px pixel-aligned full-height vertical column divider
            if idx < last_idx or body_w < float(w) - 1.0:
                cr.save()
                cr.set_antialias(aa_none)
                sx = math.floor(x1) - 0.5
                next_heat = (
                    idx < last_idx
                    and self.two_line_header
                    and vis_cols[idx + 1].is_heatmap
                    and vis_cols[idx + 1].header_heat >= 0.05
                )
                if has_heat_bg or next_heat:
                    cr.set_source_rgba(0.32, 0.27, 0.16, 0.22)
                else:
                    cr.set_source_rgb(0.863, 0.863, 0.863)  # #DCDCDC
                cr.set_line_width(1.0)
                cr.move_to(sx, 0.0)
                cr.line_to(sx, h - 1.0)
                cr.stroke()
                cr.restore()

        # Crisp 1px bottom hairline separating header from table body
        cr.save()
        cr.set_antialias(aa_none)
        cr.set_source_rgb(0.835, 0.835, 0.835)  # #D5D5D5
        cr.set_line_width(1.0)
        cr.move_to(0.0, h - 0.5)
        cr.line_to(float(w), h - 0.5)
        cr.stroke()
        cr.restore()

    def _draw_body(self, _area, cr, w: int, h: int) -> None:
        aa_none = getattr(cairo, "ANTIALIAS_NONE", cairo.ANTIALIAS_DEFAULT)

        # Pure white viewport base
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.rectangle(0, 0, w, h)
        cr.fill()

        vis_cols = self._visible_columns()
        bounds = self._col_bounds(float(w))
        scroll_y = self.vadj.get_value()
        last_idx = len(vis_cols) - 1
        first_heat_idx = next((i for i, c in enumerate(vis_cols) if c.is_heatmap), -1)

        # Paint metric column cream backdrop + vertical hairlines continuously down viewport
        for idx, (col, (x0, x1)) in enumerate(zip(vis_cols, bounds)):
            if col.is_heatmap and x1 > 0 and x0 < w:
                cr.set_source_rgba(*_heatmap_rgba(0.0))
                cr.rectangle(x0, 0, x1 - x0, h)
                cr.fill()

        if first_heat_idx >= 0:
            cr.save()
            cr.set_antialias(aa_none)
            cr.set_source_rgba(0.79, 0.75, 0.65, 0.52)
            cr.set_line_width(1.0)
            for idx, (col, (x0, x1)) in enumerate(zip(vis_cols, bounds)):
                if not col.is_heatmap or x1 < 0 or x0 > w:
                    continue
                if idx == first_heat_idx:
                    lx = math.floor(x0) - 0.5
                    cr.move_to(lx, 0.0)
                    cr.line_to(lx, float(h))
                if idx < last_idx:
                    rx = math.floor(x1) - 0.5
                    cr.move_to(rx, 0.0)
                    cr.line_to(rx, float(h))
            cr.stroke()
            cr.restore()

        if not self.rows:
            return

        start_idx = max(0, self._row_index_at_y(0.0))
        if start_idx < 0:
            start_idx = 0

        for idx in range(start_idx, len(self.rows)):
            row = self.rows[idx]
            ry = self._row_offsets[idx] - scroll_y
            rh = SECTION_HEIGHT if row.kind == "section" else ROW_HEIGHT
            if ry > h:
                break
            if ry + rh < 0:
                continue

            if row.kind == "section":
                self._draw_section_row(cr, row, ry, rh, float(w))
                continue

            is_sel = (row.row_id == self.selected_id)
            is_hov = (idx == self.hover_row_idx)

            # 1. Per-column heatmap fills
            for col, (x0, x1) in zip(vis_cols, bounds):
                cw = x1 - x0
                if x1 < 0 or x0 > w or cw <= 0:
                    continue
                if col.is_heatmap:
                    heat = row.heats.get(col.key, 0.0)
                    cr.set_source_rgba(*_heatmap_rgba(heat))
                    cr.rectangle(x0, ry, cw, rh)
                    cr.fill()

            # 2. Win10 translucent Selection / Hover overlay (active vs unfocused sync)
            if is_sel:
                if self._window_active:
                    cr.set_source_rgba(0.800, 0.910, 1.0, 0.80)  # #CCE8FF active selection
                else:
                    cr.set_source_rgba(0.855, 0.875, 0.900, 0.78)  # Unfocused Win10 slate selection
                cr.rectangle(0, ry, w, rh)
                cr.fill()
            elif is_hov:
                cr.set_source_rgba(0.898, 0.953, 1.0, 0.74)  # #E5F3FF hover blend
                cr.rectangle(0, ry, w, rh)
                cr.fill()

            # 3. Column cells + aligned 0.5px vertical hairlines
            for c_idx, (col, (x0, x1)) in enumerate(zip(vis_cols, bounds)):
                cw = x1 - x0
                if x1 < 0 or x0 > w or cw <= 1:
                    continue

                if c_idx == 0:
                    self._draw_name_cell(cr, row, idx, x0, ry, cw, rh)
                else:
                    txt = row.cells.get(col.key, "")
                    if txt:
                        pad = 8.0
                        avail = max(4.0, cw - pad * 2)
                        lay = self._make_layout(cr, txt, 8.8, avail, align=col.align)
                        _, th = lay.get_pixel_size()
                        col_rgba = row.cell_colors.get(col.key, (0.11, 0.11, 0.11, 1.0))
                        cr.set_source_rgba(*col_rgba)
                        cr.move_to(x0 + pad, ry + (rh - th) / 2.0)
                        PangoCairo.show_layout(cr, lay)

                # Subtle pixel-aligned vertical borders on heatmap grid (matching header dividers)
                if col.is_heatmap:
                    cr.save()
                    cr.set_antialias(aa_none)
                    cr.set_source_rgba(0.76, 0.72, 0.62, 0.55)
                    cr.set_line_width(1.0)
                    if c_idx == first_heat_idx:
                        lx = math.floor(x0) - 0.5
                        cr.move_to(lx, ry)
                        cr.line_to(lx, ry + rh)
                    if c_idx < last_idx:
                        sx = math.floor(x1) - 0.5
                        cr.move_to(sx, ry)
                        cr.line_to(sx, ry + rh)
                    cr.stroke()
                    cr.restore()

            # Crisp faint bottom hairline under heatmap rows
            if self.two_line_header and not is_sel:
                cr.save()
                cr.set_antialias(aa_none)
                cr.set_source_rgba(0.92, 0.92, 0.92, 0.70)
                cr.set_line_width(1.0)
                cr.move_to(0, math.floor(ry + rh) - 0.5)
                cr.line_to(w, math.floor(ry + rh) - 0.5)
                cr.stroke()
                cr.restore()

            # 4. Crisp 1px Win10 selection frame (#99D1FF active / #C6CBD2 unfocused)
            if is_sel:
                cr.save()
                cr.set_antialias(aa_none)
                if self._window_active:
                    cr.set_source_rgb(0.600, 0.820, 1.0)  # #99D1FF
                else:
                    cr.set_source_rgb(0.776, 0.796, 0.824)  # #C6CBD2
                cr.set_line_width(1.0)
                cr.move_to(0, math.floor(ry) + 0.5)
                cr.line_to(w, math.floor(ry) + 0.5)
                cr.move_to(0, math.floor(ry + rh) - 0.5)
                cr.line_to(w, math.floor(ry + rh) - 0.5)
                cr.stroke()
                cr.restore()

    def _draw_section_row(self, cr, row: TableRow, ry: float, rh: float, w: float) -> None:
        # Pure white spanning section header (covers metric cream cleanly just like Win10!)
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.rectangle(0, ry, w, rh)
        cr.fill()

        title = row.cells.get(self.columns[0].key, "")
        lay = self._make_layout(cr, title, 9.8, w - 24.0, align="left")
        tw, th = lay.get_pixel_size()
        cr.set_source_rgb(0.0, 0.200, 0.600)  # Win10 exact royal blue #003399
        cr.move_to(8.0, ry + (rh - th) / 2.0 + 1.0)
        PangoCairo.show_layout(cr, lay)

        # Horizontal rule extending to right edge
        lx = 16.0 + tw
        if lx < w - 8.0:
            ly = math.floor(ry + rh / 2.0) + 1.5
            cr.set_source_rgb(0.863, 0.898, 0.937)  # #DCE5EF
            cr.set_line_width(1.0)
            cr.move_to(lx, ly)
            cr.line_to(w - 8.0, ly)
            cr.stroke()

    def _draw_name_cell(self, cr, row: TableRow, idx: int, x0: float, ry: float, cw: float, rh: float) -> None:
        cr.save()
        cr.rectangle(x0, ry, cw, rh)
        cr.clip()

        cx = x0 + 6.0 + row.indent * 18.0
        # 1. Tree disclosure chevron (> / v)
        if row.expandable:
            cy = ry + rh / 2.0
            if idx == self.hover_chevron_idx:
                cr.set_source_rgb(0.0, 0.471, 0.843)  # #0078D7 hover blue
            else:
                cr.set_source_rgb(0.38, 0.38, 0.38)
            cr.set_line_width(1.25)
            cr.new_path()
            if row.expanded:
                cr.move_to(cx + 1.0, cy - 2.2)
                cr.line_to(cx + 4.5, cy + 1.8)
                cr.line_to(cx + 8.0, cy - 2.2)
            else:
                cr.move_to(cx + 2.5, cy - 3.6)
                cr.line_to(cx + 6.5, cy)
                cr.line_to(cx + 2.5, cy + 3.6)
            cr.stroke()
        if self.two_line_header:
            cx += 15.0  # Reserve chevron gutter consistently in Processes & Users tabs

        # 2. 16x16 crisp icon
        iy = math.floor(ry + (rh - 16.0) / 2.0)
        if row.icon_name or row.icon_fallback:
            surf = _ICON_CACHE.get(row.icon_name, 16) if row.icon_name else None
            if surf is not None:
                cr.set_source_surface(surf, math.floor(cx), iy)
                cr.paint()
            else:
                _draw_fallback_icon(cr, row.icon_fallback, math.floor(cx), iy)
            cx += 21.0

        # 3. Process / Service / User / App Name + optional " (N)" child count suffix
        name_txt = row.cells.get(self.columns[0].key, "")
        full_txt = f"{name_txt}{row.count_suffix}" if row.count_suffix else name_txt
        avail = max(12.0, (x0 + cw) - cx - 6.0)
        lay = self._make_layout(cr, full_txt, 8.9, avail, align="left")
        _, th = lay.get_pixel_size()
        col_rgba = row.cell_colors.get(self.columns[0].key, (0.10, 0.10, 0.10, 1.0))
        cr.set_source_rgba(*col_rgba)
        cr.move_to(cx, ry + (rh - th) / 2.0)
        PangoCairo.show_layout(cr, lay)

        cr.restore()


# ---------------------------------------------------------------------------
# 1:1 Windows 10 SysTabControl32 Tab Strip (Pixel-Exact Cairo Rendering)
# ---------------------------------------------------------------------------

class Win10TabStrip(Gtk.DrawingArea):
    """
    Pixel-accurate Windows 10 Task Manager tab bar:
      - Pure white strip with crisp 1px #D9D9D9 full-width bottom baseline
      - Inactive tabs: #F0F0F0 fill, 2px shorter (y=4..26), #D9D9D9 shared 1px borders,
        hover shifts to exact Win10 sky-blue #D8EAF9 with #7EB4EA border
      - Active tab: elevates 2px taller (y=2..27) and widens +/-1px on top of neighbors,
        pure #FFFFFF fill erasing the baseline cleanly so it merges seamlessly into content
    """

    def __init__(
        self,
        tabs: list[tuple[str, str]],
        active_id: str,
        on_change: Callable[[str], None] | None = None,
    ) -> None:
        super().__init__()
        self.add_css_class("win10-tabstrip-canvas")
        self.tabs: list[tuple[str, str]] = list(tabs)
        self.active_id: str = active_id
        self.on_change = on_change
        self._hover_id: str | None = None
        self._window_active: bool = True
        self._tab_rects: list[tuple[str, float, float]] = []  # (id, x0, x1)

        self.set_hexpand(True)
        self.set_focusable(True)
        self.set_size_request(240, 28)
        self.set_content_height(28)
        self.set_draw_func(self._on_draw)

        motion = Gtk.EventControllerMotion()
        motion.connect("motion", self._on_motion)
        motion.connect("leave", self._on_leave)
        self.add_controller(motion)

        click = Gtk.GestureClick()
        click.set_button(1)
        click.connect("pressed", self._on_pressed)
        self.add_controller(click)

        key_ctrl = Gtk.EventControllerKey()
        key_ctrl.connect("key-pressed", self._on_key_pressed)
        self.add_controller(key_ctrl)

        self.connect("notify::has-focus", lambda *_a: self.queue_draw())

    def set_active(self, tab_id: str) -> None:
        if self.active_id != tab_id:
            self.active_id = tab_id
            self.queue_draw()

    def set_labels(self, labels: dict[str, str]) -> None:
        self.tabs = [(tid, labels.get(tid, lbl)) for tid, lbl in self.tabs]
        self.queue_draw()

    def set_window_active(self, active: bool) -> None:
        val = bool(active)
        if self._window_active != val:
            self._window_active = val
            self.queue_draw()

    def _hit_tab(self, x: float, y: float) -> str | None:
        if y < 2.0 or y > 28.0:
            return None
        for tid, x0, x1 in self._tab_rects:
            if x0 <= x < x1:
                return tid
        return None

    def _on_motion(self, _ctrl, x: float, y: float) -> None:
        hit = self._hit_tab(x, y)
        if hit != self._hover_id:
            self._hover_id = hit
            self.queue_draw()

    def _on_leave(self, _ctrl) -> None:
        if self._hover_id is not None:
            self._hover_id = None
            self.queue_draw()

    def _on_pressed(self, _gesture, _n_press: int, x: float, y: float) -> None:
        self.grab_focus()
        hit = self._hit_tab(x, y)
        if hit is not None and hit != self.active_id:
            self.active_id = hit
            self.queue_draw()
            if self.on_change:
                self.on_change(hit)

    def _on_key_pressed(self, _ctrl, keyval: int, _keycode: int, _state: Gdk.ModifierType) -> bool:
        if not self.tabs:
            return False
        ids = [tid for tid, _lbl in self.tabs]
        try:
            cur = ids.index(self.active_id)
        except ValueError:
            cur = 0

        nxt_idx: int | None = None
        if keyval == Gdk.KEY_Right:
            nxt_idx = (cur + 1) % len(ids)
        elif keyval == Gdk.KEY_Left:
            nxt_idx = (cur - 1) % len(ids)
        elif keyval == Gdk.KEY_Home:
            nxt_idx = 0
        elif keyval == Gdk.KEY_End:
            nxt_idx = len(ids) - 1

        if nxt_idx is not None:
            nxt_id = ids[nxt_idx]
            if nxt_id != self.active_id:
                self.active_id = nxt_id
                self.queue_draw()
                if self.on_change:
                    self.on_change(nxt_id)
            return True
        return False

    def _make_tab_layout(self, cr, text: str) -> Pango.Layout:
        lay = PangoCairo.create_layout(cr)
        desc = Pango.FontDescription()
        desc.set_family("Segoe UI, Noto Sans, Sans")
        desc.set_size(int(8.7 * Pango.SCALE))
        desc.set_weight(Pango.Weight.NORMAL)
        lay.set_font_description(desc)
        lay.set_text(text, -1)
        return lay

    def _on_draw(self, _area, cr, w: int, h: int) -> None:
        # 1. Pure white strip backdrop
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.rectangle(0, 0, w, h)
        cr.fill()

        # Compute tab pixel geometry dynamically from text metrics (gently compacting on narrow widths)
        layouts: dict[str, tuple[Pango.Layout, int, int]] = {}
        pad_x = 12.0
        min_tab_w = 50.0
        for tid, lbl in self.tabs:
            lay = self._make_tab_layout(cr, lbl)
            tw, th = lay.get_pixel_size()
            layouts[tid] = (lay, tw, th)

        est_total = 6.0 + sum(max(min_tab_w, float(layouts[tid][1]) + pad_x * 2.0) - 1.0 for tid, _ in self.tabs)
        if est_total > max(120.0, float(w) - 6.0):
            pad_x = 6.0
            min_tab_w = 38.0

        rects: list[tuple[str, float, float]] = []
        cx = 6.0
        for tid, _lbl in self.tabs:
            _lay, tw, _th = layouts[tid]
            tab_w = float(max(int(min_tab_w), int(tw + pad_x * 2)))
            rects.append((tid, cx, cx + tab_w))
            cx += tab_w - 1.0  # Share crisp 1px border between adjacent tabs
        self._tab_rects = rects

        base_y = float(h) - 0.5
        inact_top = 5.5
        act_top = 3.5
        aa_none = getattr(cairo, "ANTIALIAS_NONE", cairo.ANTIALIAS_DEFAULT)

        # 2. Draw all inactive tabs first
        for tid, x0, x1 in rects:
            if tid == self.active_id:
                continue
            is_hot = (tid == self._hover_id)
            bx0 = math.floor(x0) + 0.5
            bx1 = math.floor(x1) - 0.5
            bw = max(2.0, bx1 - bx0)

            # Fill (#F3F3F3 normal, #D8EAF9 Win10 hover)
            cr.save()
            cr.set_antialias(aa_none)
            if is_hot:
                cr.set_source_rgb(0.847, 0.918, 0.976)  # #D8EAF9
            else:
                cr.set_source_rgb(0.953, 0.953, 0.953)  # #F3F3F3
            cr.rectangle(bx0, inact_top, bw, base_y - inact_top)
            cr.fill()

            # Crisp 1px top/left/right border
            if is_hot:
                cr.set_source_rgb(0.494, 0.706, 0.918)  # #7EB4EA
            else:
                cr.set_source_rgb(0.835, 0.835, 0.835)  # #D5D5D5
            cr.set_line_width(1.0)
            cr.new_path()
            cr.move_to(bx0, base_y)
            cr.line_to(bx0, inact_top)
            cr.line_to(bx1, inact_top)
            cr.line_to(bx1, base_y)
            cr.stroke()
            cr.restore()

            lay, tw, th = layouts[tid]
            cr.set_source_rgb(0.16, 0.16, 0.16) if self._window_active else cr.set_source_rgb(0.36, 0.36, 0.36)
            cr.move_to(bx0 + (bw - tw) / 2.0, inact_top + ((base_y - inact_top) - th) / 2.0)
            PangoCairo.show_layout(cr, lay)

        # 3. Full-width 1px #D0D0D0 baseline separating tab strip from white page content
        cr.save()
        cr.set_antialias(aa_none)
        cr.set_source_rgb(0.816, 0.816, 0.816)  # #D0D0D0
        cr.set_line_width(1.0)
        cr.move_to(0.0, base_y)
        cr.line_to(float(w), base_y)
        cr.stroke()
        cr.restore()

        # 4. Draw Active Tab LAST: elevated +2px taller, widened +/-1px, pure white erasing baseline!
        for tid, x0, x1 in rects:
            if tid != self.active_id:
                continue
            bx0 = max(0.5, math.floor(x0) - 0.5)
            bx1 = math.floor(x1) + 0.5
            bw = max(2.0, bx1 - bx0)

            # Pure white body strictly inside border extending all the way to y = h (zero seam!)
            cr.save()
            cr.set_antialias(aa_none)
            cr.set_source_rgb(1.0, 1.0, 1.0)
            cr.rectangle(bx0 + 0.5, act_top + 0.5, max(1.0, bw - 1.0), float(h) - act_top)
            cr.fill()

            # Crisp 1px top, left, right #CBCBCB borders (open bottom merging into content!)
            cr.set_source_rgb(0.796, 0.796, 0.796)  # #CBCBCB
            cr.set_line_width(1.0)
            cr.new_path()
            cr.move_to(bx0, float(h))
            cr.line_to(bx0, act_top)
            cr.line_to(bx1, act_top)
            cr.line_to(bx1, float(h))
            cr.stroke()
            cr.restore()

            lay, tw, th = layouts[tid]
            cr.set_source_rgb(0.0, 0.0, 0.0) if self._window_active else cr.set_source_rgb(0.28, 0.28, 0.28)
            cr.move_to(bx0 + (bw - tw) / 2.0, act_top + ((base_y - act_top) - th) / 2.0)
            PangoCairo.show_layout(cr, lay)

            if self.has_focus():
                cr.save()
                cr.set_antialias(aa_none)
                cr.set_source_rgba(0.18, 0.36, 0.56, 0.72)
                cr.set_line_width(1.0)
                cr.set_dash([1.0, 1.0], 0.0)
                cr.rectangle(bx0 + 2.5, act_top + 2.5, max(2.0, bw - 5.0), max(2.0, (base_y - act_top) - 4.0))
                cr.stroke()
                cr.restore()
            break
