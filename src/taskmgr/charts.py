#!/usr/bin/env python3
"""
Aero7 Task Manager - 1:1 Windows 10 Cairo Vector Performance Charts

Implements pixel-sharp Direct2D/Win10-style real-time performance visualizations:
  - SparklineCanvas: 60s live miniature graphs for the left Performance sidebar
  - PerfGraphCanvas: Scrolling-grid primary & secondary graphs with Win10 axis labels,
                     optional CPU kernel-times overlay, and dashed Send/Write curves
  - MultiCoreGridCanvas: Responsive N-core Logical Processor scrolling graph matrix
  - MemoryCompositionBar: Segmented Win10 memory composition bar with hover breakdown
"""

from __future__ import annotations

import math
from collections import deque
from typing import Callable

import cairo
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")

from gi.repository import Gdk, Gtk, Pango, PangoCairo  # noqa: E402


# Exact Windows 10 Task Manager hardware palettes (r, g, b in 0..1)
PALETTES: dict[str, dict[str, tuple[float, ...]]] = {
    "cpu": {
        "border": (0.067, 0.490, 0.733, 1.0),       # #117DBB
        "stroke": (0.067, 0.490, 0.733, 1.0),
        "fill": (0.067, 0.490, 0.733, 0.14),
        "grid": (0.067, 0.490, 0.733, 0.20),
        "kernel_fill": (0.067, 0.490, 0.733, 0.28),
        "kernel_stroke": (0.045, 0.360, 0.560, 0.90),
        "sec_stroke": (0.045, 0.360, 0.560, 0.90),
    },
    "memory": {
        "border": (0.545, 0.071, 0.682, 1.0),       # #8B12AE
        "stroke": (0.545, 0.071, 0.682, 1.0),
        "fill": (0.545, 0.071, 0.682, 0.13),
        "grid": (0.545, 0.071, 0.682, 0.20),
        "sec_stroke": (0.420, 0.050, 0.540, 0.85),
    },
    "disk": {
        "border": (0.302, 0.620, 0.157, 1.0),       # #4D9E28
        "stroke": (0.302, 0.620, 0.157, 1.0),
        "fill": (0.302, 0.620, 0.157, 0.13),
        "grid": (0.302, 0.620, 0.157, 0.20),
        "sec_stroke": (0.200, 0.480, 0.095, 0.95),
    },
    "network": {
        "border": (0.655, 0.310, 0.004, 1.0),       # #A74F01
        "stroke": (0.655, 0.310, 0.004, 1.0),
        "fill": (0.655, 0.310, 0.004, 0.13),
        "grid": (0.655, 0.310, 0.004, 0.20),
        "sec_stroke": (0.655, 0.310, 0.004, 0.92),
    },
    "gpu": {
        "border": (0.067, 0.490, 0.733, 1.0),       # #117DBB
        "stroke": (0.067, 0.490, 0.733, 1.0),
        "fill": (0.067, 0.490, 0.733, 0.14),
        "grid": (0.067, 0.490, 0.733, 0.20),
        "sec_stroke": (0.045, 0.360, 0.560, 0.90),
    },
}

HISTORY_LEN = 61  # 60 seconds (indices 0..60)


def _draw_text(
    cr,
    text: str,
    x: float,
    y: float,
    size_pt: float = 8.4,
    color: tuple[float, float, float, float] = (0.38, 0.38, 0.38, 1.0),
    align: Pango.Alignment = Pango.Alignment.LEFT,
    max_w: float = -1,
    bold: bool = False,
) -> tuple[int, int]:
    layout = PangoCairo.create_layout(cr)
    desc = Pango.FontDescription()
    desc.set_family("Segoe UI, Noto Sans, Sans")
    desc.set_size(int(size_pt * Pango.SCALE))
    if bold:
        desc.set_weight(Pango.Weight.SEMIBOLD)
    layout.set_font_description(desc)
    layout.set_text(text, -1)
    if max_w > 0:
        layout.set_width(int(max_w * Pango.SCALE))
        layout.set_ellipsize(Pango.EllipsizeMode.END)
    layout.set_alignment(align)
    w_px, h_px = layout.get_pixel_size()
    cr.save()
    cr.set_source_rgba(*color)
    if align == Pango.Alignment.RIGHT and max_w <= 0:
        cr.move_to(x - w_px, y)
    elif align == Pango.Alignment.CENTER and max_w <= 0:
        cr.move_to(x - w_px / 2.0, y)
    else:
        cr.move_to(x, y)
    PangoCairo.show_layout(cr, layout)
    cr.restore()
    return w_px, h_px


def pick_network_scale(max_bps: float) -> tuple[float, str]:
    """Win10 auto-scaling ladder for Network Throughput (bits/sec)."""
    steps = [
        (100_000.0, "100 Kbps"),
        (500_000.0, "500 Kbps"),
        (1_000_000.0, "1 Mbps"),
        (10_000_000.0, "10 Mbps"),
        (50_000_000.0, "50 Mbps"),
        (100_000_000.0, "100 Mbps"),
        (500_000_000.0, "500 Mbps"),
        (1_000_000_000.0, "1 Gbps"),
        (2_500_000_000.0, "2.5 Gbps"),
        (10_000_000_000.0, "10 Gbps"),
    ]
    for limit, lbl in steps:
        if max_bps <= limit * 0.92:
            return limit, lbl
    return max(max_bps * 1.2, 10_000_000_000.0), f"{max_bps / 1e9:.1f} Gbps"


def pick_disk_scale(max_bps: float) -> tuple[float, str]:
    """Win10 auto-scaling ladder for Disk Transfer Rate (bytes/sec)."""
    steps = [
        (100 * 1024.0, "100 KB/s"),
        (500 * 1024.0, "500 KB/s"),
        (1024 * 1024.0, "1 MB/s"),
        (10 * 1024 * 1024.0, "10 MB/s"),
        (50 * 1024 * 1024.0, "50 MB/s"),
        (100 * 1024 * 1024.0, "100 MB/s"),
        (500 * 1024 * 1024.0, "500 MB/s"),
        (1024 * 1024 * 1024.0, "1 GB/s"),
        (5 * 1024 * 1024 * 1024.0, "5 GB/s"),
    ]
    for limit, lbl in steps:
        if max_bps <= limit * 0.92:
            return limit, lbl
    return max(max_bps * 1.2, 5 * 1024**3), f"{max_bps / (1024**3):.1f} GB/s"


def _draw_series_box(
    cr,
    x: float,
    y: float,
    w: float,
    h: float,
    palette: dict[str, tuple[float, ...]],
    primary: list[float],
    max_val: float,
    scroll_tick: int = 0,
    secondary: list[float] | None = None,
    secondary_dashed: bool = True,
    kernel_overlay: list[float] | None = None,
    grid_rows: int = 10,
    grid_cols: int = 10,
    mini: bool = False,
) -> None:
    if w < 6 or h < 6:
        return

    # Crisp pixel-aligned outer rect
    bx = math.floor(x) + 0.5
    by = math.floor(y) + 0.5
    bw = math.floor(w) - 1.0
    bh = math.floor(h) - 1.0

    # Pure white background inside chart box
    cr.save()
    cr.set_source_rgb(1.0, 1.0, 1.0)
    cr.rectangle(bx, by, bw, bh)
    cr.fill()

    # Clip strictly to inner canvas
    cr.rectangle(bx + 0.5, by + 0.5, max(1.0, bw - 1.0), max(1.0, bh - 1.0))
    cr.clip()

    # 1. Scrolling Background Grid (signature Win10 oscilloscope feel!)
    if not mini and grid_rows > 0 and grid_cols > 0:
        cr.set_source_rgba(*palette["grid"])
        cr.set_line_width(1.0)
        # Horizontal lines
        for i in range(1, grid_rows):
            gy = math.floor(by + bh * (i / grid_rows)) + 0.5
            cr.move_to(bx, gy)
            cr.line_to(bx + bw, gy)
        # Scrolling vertical lines (each tick shifts left by 1/(HISTORY_LEN-1) of width)
        step_x = bw / float(grid_cols)
        tick_px = bw / float(HISTORY_LEN - 1)
        shift_px = (scroll_tick * tick_px) % step_x
        vx = bx + bw - shift_px
        while vx > bx:
            gx = math.floor(vx) + 0.5
            cr.move_to(gx, by)
            cr.line_to(gx, by + bh)
            vx -= step_x
        cr.stroke()

    def build_points(series: list[float]) -> list[tuple[float, float]]:
        n = len(series)
        if n < 2:
            return []
        denom = max(1e-6, max_val)
        pts: list[tuple[float, float]] = []
        span = HISTORY_LEN - 1
        start_idx = max(0, HISTORY_LEN - n)
        for i, val in enumerate(series):
            px = bx + ((start_idx + i) / float(span)) * bw
            norm = max(0.0, min(1.0, val / denom))
            py = by + bh - norm * (bh - 1.5)
            pts.append((px, py))
        return pts

    # 2. Primary translucent area fill + razor-sharp stroke
    pts1 = build_points(primary)
    if len(pts1) >= 2:
        cr.new_path()
        cr.move_to(pts1[0][0], by + bh)
        for px, py in pts1:
            cr.line_to(px, py)
        cr.line_to(pts1[-1][0], by + bh)
        cr.close_path()
        cr.set_source_rgba(*palette["fill"])
        cr.fill()

        # Optional CPU Kernel-Times darker shaded overlay
        if kernel_overlay and len(kernel_overlay) >= 2:
            ptsk = build_points(kernel_overlay)
            cr.new_path()
            cr.move_to(ptsk[0][0], by + bh)
            for px, py in ptsk:
                cr.line_to(px, py)
            cr.line_to(ptsk[-1][0], by + bh)
            cr.close_path()
            cr.set_source_rgba(*palette.get("kernel_fill", palette["fill"]))
            cr.fill()

            cr.new_path()
            cr.move_to(*ptsk[0])
            for px, py in ptsk[1:]:
                cr.line_to(px, py)
            cr.set_source_rgba(*palette.get("kernel_stroke", palette["stroke"]))
            cr.set_line_width(1.0)
            cr.set_dash([3.0, 2.0])
            cr.stroke()
            cr.set_dash([])

        cr.new_path()
        cr.move_to(*pts1[0])
        for px, py in pts1[1:]:
            cr.line_to(px, py)
        cr.set_source_rgba(*palette["stroke"])
        cr.set_line_width(1.15 if mini else 1.35)
        cr.set_line_join(cairo.LINE_JOIN_ROUND)
        cr.stroke()

    # 3. Optional Secondary Series (Network Send / Disk Write dashed line)
    if secondary and len(secondary) >= 2:
        pts2 = build_points(secondary)
        cr.new_path()
        cr.move_to(*pts2[0])
        for px, py in pts2[1:]:
            cr.line_to(px, py)
        cr.set_source_rgba(*palette.get("sec_stroke", palette["stroke"]))
        cr.set_line_width(1.0 if mini else 1.25)
        if secondary_dashed:
            cr.set_dash([3.0, 2.0] if mini else [4.0, 3.0])
        cr.stroke()
        cr.set_dash([])

    cr.restore()

    # 4. Crisp 1px hardware-tinted Win10 outer border
    cr.save()
    cr.set_source_rgba(*palette["border"])
    cr.set_line_width(1.0)
    cr.rectangle(bx, by, bw, bh)
    cr.stroke()
    cr.restore()


# ---------------------------------------------------------------------------
# Sidebar Miniature Sparkline Widget (60 x 38 px)
# ---------------------------------------------------------------------------

class SparklineCanvas(Gtk.DrawingArea):
    def __init__(self, theme_key: str = "cpu") -> None:
        super().__init__()
        self.theme_key = theme_key
        self.primary: list[float] = [0.0] * HISTORY_LEN
        self.secondary: list[float] | None = None
        self.max_val: float = 100.0
        self.set_content_width(60)
        self.set_content_height(38)
        self.set_size_request(60, 38)
        self.set_draw_func(self._on_draw)

    def update_data(
        self,
        primary: list[float] | deque[float],
        max_val: float = 100.0,
        secondary: list[float] | deque[float] | None = None,
    ) -> None:
        self.primary = list(primary)
        self.secondary = list(secondary) if secondary is not None else None
        self.max_val = max(1e-6, max_val)
        self.queue_draw()

    def _on_draw(self, _area, cr, w: int, h: int) -> None:
        pal = PALETTES.get(self.theme_key, PALETTES["cpu"])
        _draw_series_box(
            cr,
            0.0,
            0.0,
            float(w),
            float(h),
            pal,
            self.primary,
            self.max_val,
            secondary=self.secondary,
            secondary_dashed=True,
            mini=True,
        )


# ---------------------------------------------------------------------------
# Main Right-Pane Scrolling Performance Graph
# ---------------------------------------------------------------------------

class PerfGraphCanvas(Gtk.DrawingArea):
    def __init__(
        self,
        theme_key: str = "cpu",
        min_height: int = 190,
        compact_labels: bool = False,
    ) -> None:
        super().__init__()
        self.theme_key = theme_key
        self.compact_labels = compact_labels
        self.primary: list[float] = [0.0] * HISTORY_LEN
        self.secondary: list[float] | None = None
        self.kernel: list[float] | None = None
        self.show_kernel: bool = False
        self.max_val: float = 100.0
        self.scroll_tick: int = 0

        self.label_tl: str = "% Utilization"
        self.label_tr: str = "100%"
        self.label_bl: str = "60 seconds"
        self.label_br: str = "0"
        self.grid_rows: int = 10
        self.grid_cols: int = 10

        self.set_hexpand(True)
        self.set_vexpand(True)
        self.set_size_request(180, min_height)
        self.set_draw_func(self._on_draw)

    def update_data(
        self,
        primary: list[float] | deque[float],
        max_val: float = 100.0,
        scroll_tick: int = 0,
        secondary: list[float] | deque[float] | None = None,
        kernel: list[float] | deque[float] | None = None,
        show_kernel: bool = False,
        label_tl: str | None = None,
        label_tr: str | None = None,
        label_bl: str | None = None,
        label_br: str | None = None,
    ) -> None:
        self.primary = list(primary)
        self.secondary = list(secondary) if secondary is not None else None
        self.kernel = list(kernel) if kernel is not None else None
        self.show_kernel = show_kernel
        self.max_val = max(1e-6, max_val)
        self.scroll_tick = scroll_tick
        if label_tl is not None:
            self.label_tl = label_tl
        if label_tr is not None:
            self.label_tr = label_tr
        if label_bl is not None:
            self.label_bl = label_bl
        if label_br is not None:
            self.label_br = label_br
        self.queue_draw()

    def _on_draw(self, _area, cr, w: int, h: int) -> None:
        pal = PALETTES.get(self.theme_key, PALETTES["cpu"])
        top_pad = 16.0 if not self.compact_labels else 15.0
        bot_pad = 16.0 if not self.compact_labels else 4.0
        font_sz = 8.2 if not self.compact_labels else 7.8
        muted = (0.40, 0.40, 0.40, 1.0)

        if self.label_tl:
            _draw_text(cr, self.label_tl, 0.0, 0.0, size_pt=font_sz, color=muted)
        if self.label_tr:
            _draw_text(cr, self.label_tr, float(w), 0.0, size_pt=font_sz, color=muted, align=Pango.Alignment.RIGHT)

        gh = max(24.0, float(h) - top_pad - bot_pad)
        _draw_series_box(
            cr,
            0.0,
            top_pad,
            float(w),
            gh,
            pal,
            self.primary,
            self.max_val,
            scroll_tick=self.scroll_tick,
            secondary=self.secondary,
            secondary_dashed=True,
            kernel_overlay=self.kernel if self.show_kernel else None,
            grid_rows=self.grid_rows if not self.compact_labels else 4,
            grid_cols=self.grid_cols if not self.compact_labels else 8,
            mini=False,
        )

        if not self.compact_labels:
            by_lbl = top_pad + gh + 2.0
            if self.label_bl:
                _draw_text(cr, self.label_bl, 0.0, by_lbl, size_pt=font_sz, color=muted)
            if self.label_br:
                _draw_text(cr, self.label_br, float(w), by_lbl, size_pt=font_sz, color=muted, align=Pango.Alignment.RIGHT)


# ---------------------------------------------------------------------------
# Logical Processors Multi-Core Grid Canvas
# ---------------------------------------------------------------------------

class MultiCoreGridCanvas(Gtk.DrawingArea):
    def __init__(self) -> None:
        super().__init__()
        self.core_series: list[list[float]] = []
        self.core_kernel: list[list[float]] = []
        self.show_kernel: bool = False
        self.scroll_tick: int = 0
        self.label_tl: str = "% Utilization"
        self.label_tr: str = "100%"
        self.label_bl: str = "60 seconds"
        self.label_br: str = "0"
        self.set_hexpand(True)
        self.set_vexpand(True)
        self.set_size_request(240, 210)
        self.set_draw_func(self._on_draw)

    def update_data(
        self,
        core_series: list[deque[float]],
        core_kernel: list[deque[float]],
        show_kernel: bool,
        scroll_tick: int,
        label_tl: str,
        label_bl: str,
    ) -> None:
        self.core_series = [list(dq) for dq in core_series]
        self.core_kernel = [list(dq) for dq in core_kernel]
        self.show_kernel = show_kernel
        self.scroll_tick = scroll_tick
        self.label_tl = label_tl
        self.label_bl = label_bl
        self.queue_draw()

    def _on_draw(self, _area, cr, w: int, h: int) -> None:
        n = max(1, len(self.core_series))
        pal = PALETTES["cpu"]
        muted = (0.40, 0.40, 0.40, 1.0)
        top_pad = 16.0
        bot_pad = 16.0

        _draw_text(cr, self.label_tl, 0.0, 0.0, size_pt=8.2, color=muted)
        _draw_text(cr, self.label_tr, float(w), 0.0, size_pt=8.2, color=muted, align=Pango.Alignment.RIGHT)

        # Compute optimal Win10 grid geometry (e.g. 2x2, 4x2, 4x4, 6x4, 8x4)
        cols = math.ceil(math.sqrt(n * 1.45))
        cols = max(1, min(n, cols))
        rows = math.ceil(n / cols)

        gap = 6.0 if n <= 16 else 4.0
        avail_w = max(20.0, float(w))
        avail_h = max(40.0, float(h) - top_pad - bot_pad)
        cell_w = (avail_w - gap * (cols - 1)) / cols
        cell_h = (avail_h - gap * (rows - 1)) / rows

        for idx in range(n):
            r = idx // cols
            c = idx % cols
            cx = c * (cell_w + gap)
            cy = top_pad + r * (cell_h + gap)
            prim = self.core_series[idx] if idx < len(self.core_series) else [0.0] * HISTORY_LEN
            krn = self.core_kernel[idx] if (self.show_kernel and idx < len(self.core_kernel)) else None
            _draw_series_box(
                cr,
                cx,
                cy,
                cell_w,
                cell_h,
                pal,
                prim,
                100.0,
                scroll_tick=self.scroll_tick,
                kernel_overlay=krn,
                grid_rows=4 if rows >= 3 else 6,
                grid_cols=5 if cols >= 4 else 8,
                mini=(cell_h < 32),
            )
            if cell_w >= 46 and cell_h >= 28:
                _draw_text(
                    cr,
                    f"CPU {idx}",
                    cx + 4.0,
                    cy + 2.0,
                    size_pt=7.2,
                    color=(0.35, 0.45, 0.55, 0.85),
                )

        by_lbl = top_pad + avail_h + 2.0
        _draw_text(cr, self.label_bl, 0.0, by_lbl, size_pt=8.2, color=muted)
        _draw_text(cr, self.label_br, float(w), by_lbl, size_pt=8.2, color=muted, align=Pango.Alignment.RIGHT)


# ---------------------------------------------------------------------------
# Authentic Windows 10 Segmented Memory Composition Bar
# ---------------------------------------------------------------------------

class MemoryCompositionBar(Gtk.DrawingArea):
    def __init__(self) -> None:
        super().__init__()
        self.title: str = "Memory composition"
        self.total_bytes: int = 1
        self.in_use_bytes: int = 0
        self.modified_bytes: int = 0
        self.standby_bytes: int = 0
        self.free_bytes: int = 0
        self.labels: tuple[str, str, str, str] = ("In use", "Modified", "Standby", "Free")
        self.hover_seg: int = -1
        self._seg_rects: list[tuple[float, float, str, int]] = []

        self.set_hexpand(True)
        self.set_size_request(180, 56)
        self.set_draw_func(self._on_draw)

        motion = Gtk.EventControllerMotion()
        motion.connect("motion", self._on_motion)
        motion.connect("leave", self._on_leave)
        self.add_controller(motion)

    def update_data(
        self,
        title: str,
        total_bytes: int,
        in_use_bytes: int,
        modified_bytes: int,
        standby_bytes: int,
        free_bytes: int,
        labels: tuple[str, str, str, str],
    ) -> None:
        self.title = title
        self.total_bytes = max(1, total_bytes)
        self.in_use_bytes = max(0, in_use_bytes)
        self.modified_bytes = max(0, modified_bytes)
        self.standby_bytes = max(0, standby_bytes)
        self.free_bytes = max(0, free_bytes)
        self.labels = labels
        self.queue_draw()

    def _on_motion(self, _ctrl, x: float, y: float) -> None:
        hit = -1
        tip = ""
        if 16 <= y <= 50:
            for idx, (x0, x1, lbl, nbytes) in enumerate(self._seg_rects):
                if x0 <= x <= x1:
                    hit = idx
                    mb = nbytes / (1024.0 * 1024.0)
                    txt = f"{mb / 1024.0:.2f} GB" if mb >= 1024 else f"{mb:.0f} MB"
                    tip = f"{lbl}: {txt}"
                    break
        if hit != self.hover_seg:
            self.hover_seg = hit
            self.set_tooltip_text(tip if tip else None)
            self.queue_draw()

    def _on_leave(self, _ctrl) -> None:
        if self.hover_seg != -1:
            self.hover_seg = -1
            self.set_tooltip_text(None)
            self.queue_draw()

    def _on_draw(self, _area, cr, w: int, h: int) -> None:
        pal = PALETTES["memory"]
        _draw_text(cr, self.title, 0.0, 0.0, size_pt=8.4, color=(0.38, 0.38, 0.38, 1.0))

        bx = 0.5
        by = 18.5
        bw = max(20.0, float(w) - 1.0)
        bh = max(16.0, float(h) - 21.0)

        # Normalize proportions cleanly so total fills 100% of bar width
        s_use = self.in_use_bytes
        s_mod = min(self.modified_bytes, max(0, self.total_bytes - s_use))
        s_std = min(self.standby_bytes, max(0, self.total_bytes - s_use - s_mod))
        s_free = max(0, self.total_bytes - s_use - s_mod - s_std)
        denom = float(max(1, s_use + s_mod + s_std + s_free))

        segs = [
            (s_use, self.labels[0], (0.545, 0.071, 0.682, 0.34)),  # In use (Win10 medium lavender fill)
            (s_mod, self.labels[1], (0.545, 0.071, 0.682, 0.22)),  # Modified
            (s_std, self.labels[2], (0.545, 0.071, 0.682, 0.11)),  # Standby / Cached
            (s_free, self.labels[3], (1.0, 1.0, 1.0, 1.0)),        # Free
        ]

        # White base
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.rectangle(bx, by, bw, bh)
        cr.fill()

        self._seg_rects = []
        cx = bx
        for idx, (val, lbl, rgba) in enumerate(segs):
            sw = (val / denom) * bw
            if sw > 0.5:
                cr.set_source_rgba(*rgba)
                cr.rectangle(cx, by, sw, bh)
                cr.fill()

                # Subtle hover highlight overlay
                if idx == self.hover_seg:
                    cr.set_source_rgba(0.545, 0.071, 0.682, 0.14)
                    cr.rectangle(cx, by, sw, bh)
                    cr.fill()

                # Crisp vertical separator between segments
                if cx > bx + 1.0:
                    sx = math.floor(cx) + 0.5
                    cr.set_source_rgba(*pal["border"])
                    cr.set_line_width(1.0)
                    cr.move_to(sx, by)
                    cr.line_to(sx, by + bh)
                    cr.stroke()

            self._seg_rects.append((cx, cx + sw, lbl, val))
            cx += sw

        # Outer 1px Win10 purple border
        cr.set_source_rgba(*pal["border"])
        cr.set_line_width(1.0)
        cr.rectangle(bx, by, bw, bh)
        cr.stroke()


# ---------------------------------------------------------------------------
# Authentic Windows 7 Task Manager Green-on-Black Oscilloscope & LED Meters
# ---------------------------------------------------------------------------

def _draw_win7_sunken_frame(cr: cairo.Context, x: float, y: float, w: float, h: float) -> None:
    """Classic Windows 7 sunken 3D oscilloscope frame (#828790 top/left, #FFFFFF bottom/right)."""
    cr.set_source_rgb(0.0, 0.0, 0.0)
    cr.rectangle(x + 1, y + 1, max(1.0, w - 2), max(1.0, h - 2))
    cr.fill()

    cr.set_line_width(1.0)
    # Top & left shadow (#7f8791)
    cr.set_source_rgb(0.498, 0.529, 0.569)
    cr.move_to(x + 0.5, y + h - 0.5)
    cr.line_to(x + 0.5, y + 0.5)
    cr.line_to(x + w - 0.5, y + 0.5)
    cr.stroke()

    # Inner dark edge (#202428)
    cr.set_source_rgb(0.14, 0.16, 0.19)
    cr.move_to(x + 1.5, y + h - 1.5)
    cr.line_to(x + 1.5, y + 1.5)
    cr.line_to(x + w - 1.5, y + 1.5)
    cr.stroke()

    # Bottom & right bright highlight (#ffffff)
    cr.set_source_rgb(1.0, 1.0, 1.0)
    cr.move_to(x + w - 0.5, y + 0.5)
    cr.line_to(x + w - 0.5, y + h - 0.5)
    cr.line_to(x + 0.5, y + h - 0.5)
    cr.stroke()


class Win7LedMeterCanvas(Gtk.DrawingArea):
    """
    Iconic Windows 7 Task Manager vertical segmented green LED bar meter
    (black sunken box + dual glowing #00FF00 / dark #004600 horizontal bar stacks
    + optional #FF2020 kernel time lower segments + bottom green numeric readout).
    """

    def __init__(self, width: int = 86, height: int = 132) -> None:
        super().__init__()
        self.pct: float = 0.0
        self.kernel_pct: float = 0.0
        self.show_kernel: bool = False
        self.readout: str = "0%"
        self.set_content_width(width)
        self.set_content_height(height)
        self.set_size_request(width, height)
        self.set_vexpand(True)
        self.set_draw_func(self._on_draw)

    def update_data(
        self,
        pct: float,
        readout: str,
        kernel_pct: float = 0.0,
        show_kernel: bool = False,
    ) -> None:
        self.pct = max(0.0, min(100.0, float(pct)))
        self.kernel_pct = max(0.0, min(self.pct, float(kernel_pct)))
        self.show_kernel = bool(show_kernel)
        self.readout = readout
        self.queue_draw()

    def _on_draw(self, _area, cr: cairo.Context, w: int, h: int) -> None:
        _draw_win7_sunken_frame(cr, 0.0, 0.0, float(w), float(h))

        bar_top = 10.0
        bar_bot = max(bar_top + 20.0, float(h) - 24.0)
        bar_h = bar_bot - bar_top

        seg_h = 2.0
        seg_gap = 1.0
        step = seg_h + seg_gap
        num_segs = max(4, int(bar_h // step))
        active_segs = int(round((self.pct / 100.0) * num_segs))
        kernel_segs = int(round((self.kernel_pct / 100.0) * num_segs)) if self.show_kernel else 0

        # Twin classic columns centered inside the sunken black meter
        total_w = min(float(w) - 26.0, 44.0)
        col_gap = 2.0
        col_w = max(6.0, (total_w - col_gap) * 0.5)
        x_left = math.floor((w - (col_w * 2 + col_gap)) * 0.5)
        x_right = x_left + col_w + col_gap

        for idx in range(num_segs):
            # idx 0 is bottom segment, num_segs-1 is top segment
            sy = bar_bot - (idx + 1) * step
            if sy < bar_top - 1.0:
                break
            if idx < kernel_segs:
                cr.set_source_rgb(1.0, 0.15, 0.15)  # Classic Win7 red kernel segment
            elif idx < active_segs:
                cr.set_source_rgb(0.0, 1.0, 0.0)    # Iconic neon-green #00FF00 active LED
            else:
                cr.set_source_rgb(0.0, 0.30, 0.0)   # Classic dark-green #004D00 unlit LED
            cr.rectangle(x_left, sy, col_w, seg_h)
            cr.rectangle(x_right, sy, col_w, seg_h)
            cr.fill()

        # Bottom centered bright-green readout ("14%", "3.42 GB")
        _draw_text(
            cr,
            self.readout,
            w * 0.5,
            float(h) - 18.0,
            size_pt=8.4,
            rgb=(0.0, 1.0, 0.0),
            align="center",
            family="Segoe UI, Noto Sans, Sans",
        )


def _draw_win7_scope_box(
    cr: cairo.Context,
    x: float,
    y: float,
    w: float,
    h: float,
    primary: list[float] | deque[float],
    secondary: list[float] | deque[float] | None = None,
    tertiary: list[float] | deque[float] | None = None,
    max_val: float = 100.0,
    scroll_phase: int = 0,
    primary_rgb: tuple[float, float, float] = (0.0, 1.0, 0.0),
    secondary_rgb: tuple[float, float, float] = (1.0, 0.12, 0.12),
    tertiary_rgb: tuple[float, float, float] = (1.0, 0.96, 0.0),
    label: str = "",
) -> None:
    """Draw a classic Windows 7 black oscilloscope box with scrolling #007A00 12px grid."""
    _draw_win7_sunken_frame(cr, x, y, w, h)
    ix, iy = x + 2.0, y + 2.0
    iw, ih = max(2.0, w - 4.0), max(2.0, h - 4.0)

    cr.save()
    cr.rectangle(ix, iy, iw, ih)
    cr.clip()

    # Scrolling classic dark-green 12px grid (#007800)
    grid = 12.0
    cr.set_source_rgb(0.0, 0.48, 0.0)
    cr.set_line_width(1.0)
    shift = float((scroll_phase * 3) % int(grid))
    gx = ix + iw - shift
    while gx > ix:
        px = math.floor(gx) + 0.5
        cr.move_to(px, iy)
        cr.line_to(px, iy + ih)
        gx -= grid
    gy = iy + grid
    while gy < iy + ih:
        py = math.floor(gy) + 0.5
        cr.move_to(ix, py)
        cr.line_to(ix + iw, py)
        gy += grid
    cr.stroke()

    denom = max(1e-6, float(max_val))

    def _trace(series: list[float] | deque[float], rgb: tuple[float, float, float], lw: float = 1.25) -> None:
        pts = list(series)
        n = len(pts)
        if n < 2:
            return
        step_x = iw / float(max(1, n - 1))
        cr.set_source_rgb(*rgb)
        cr.set_line_width(lw)
        cr.new_path()
        for i, val in enumerate(pts):
            clamped = max(0.0, min(denom, float(val)))
            px = ix + i * step_x
            py = iy + ih - 1.0 - (clamped / denom) * (ih - 2.0)
            if i == 0:
                cr.move_to(px, py)
            else:
                cr.line_to(px, py)
        cr.stroke()

    if tertiary:
        _trace(tertiary, tertiary_rgb, 1.15)
    if primary:
        _trace(primary, primary_rgb, 1.3)
    if secondary:
        _trace(secondary, secondary_rgb, 1.15)

    if label:
        _draw_text(cr, label, ix + 5.0, iy + 3.0, size_pt=7.6, rgb=(0.0, 0.90, 0.0), align="left")

    cr.restore()


class Win7ScopeCanvas(Gtk.DrawingArea):
    """Single authentic Windows 7 Task Manager green-on-black scrolling oscilloscope."""

    def __init__(self, min_h: int = 128) -> None:
        super().__init__()
        self.primary: list[float] = [0.0] * HISTORY_LEN
        self.secondary: list[float] | None = None
        self.tertiary: list[float] | None = None
        self.max_val: float = 100.0
        self.scroll_phase: int = 0
        self.primary_rgb: tuple[float, float, float] = (0.0, 1.0, 0.0)
        self.secondary_rgb: tuple[float, float, float] = (1.0, 0.14, 0.14)
        self.tertiary_rgb: tuple[float, float, float] = (1.0, 0.96, 0.0)
        self.label: str = ""
        self.set_hexpand(True)
        self.set_vexpand(True)
        self.set_size_request(180, min_h)
        self.set_draw_func(self._on_draw)

    def update_data(
        self,
        primary: list[float] | deque[float],
        secondary: list[float] | deque[float] | None = None,
        tertiary: list[float] | deque[float] | None = None,
        max_val: float = 100.0,
        scroll_phase: int = 0,
        label: str = "",
    ) -> None:
        self.primary = list(primary)
        self.secondary = list(secondary) if secondary is not None else None
        self.tertiary = list(tertiary) if tertiary is not None else None
        self.max_val = max(1e-6, float(max_val))
        self.scroll_phase = scroll_phase
        self.label = label
        self.queue_draw()

    def _on_draw(self, _area, cr: cairo.Context, w: int, h: int) -> None:
        _draw_win7_scope_box(
            cr,
            0.0,
            0.0,
            float(w),
            float(h),
            self.primary,
            secondary=self.secondary,
            tertiary=self.tertiary,
            max_val=self.max_val,
            scroll_phase=self.scroll_phase,
            primary_rgb=self.primary_rgb,
            secondary_rgb=self.secondary_rgb,
            tertiary_rgb=self.tertiary_rgb,
            label=self.label,
        )


class Win7MultiCoreScopeCanvas(Gtk.DrawingArea):
    """Windows 7 Task Manager 'One Graph Per CPU' multi-core green oscilloscope grid."""

    def __init__(self, min_h: int = 128) -> None:
        super().__init__()
        self.cores: list[list[float]] = []
        self.kernel_cores: list[list[float]] | None = None
        self.scroll_phase: int = 0
        self.set_hexpand(True)
        self.set_vexpand(True)
        self.set_size_request(180, min_h)
        self.set_draw_func(self._on_draw)

    def update_data(
        self,
        cores: list[list[float] | deque[float]],
        kernel_cores: list[list[float] | deque[float]] | None = None,
        scroll_phase: int = 0,
    ) -> None:
        self.cores = [list(c) for c in cores]
        self.kernel_cores = [list(c) for c in kernel_cores] if kernel_cores else None
        self.scroll_phase = scroll_phase
        self.queue_draw()

    def _on_draw(self, _area, cr: cairo.Context, w: int, h: int) -> None:
        n = len(self.cores)
        if n <= 0:
            _draw_win7_scope_box(cr, 0.0, 0.0, float(w), float(h), [0.0, 0.0], scroll_phase=self.scroll_phase)
            return
        cols = n if n <= 4 else (4 if n <= 8 else (6 if n <= 12 else 8))
        rows = max(1, math.ceil(n / cols))
        gap = 4.0
        cw = (float(w) - gap * (cols - 1)) / cols
        ch = (float(h) - gap * (rows - 1)) / rows
        for idx in range(n):
            r, c = divmod(idx, cols)
            bx = c * (cw + gap)
            by = r * (ch + gap)
            k_ser = self.kernel_cores[idx] if (self.kernel_cores and idx < len(self.kernel_cores)) else None
            _draw_win7_scope_box(
                cr,
                bx,
                by,
                cw,
                ch,
                self.cores[idx],
                secondary=k_ser,
                max_val=100.0,
                scroll_phase=self.scroll_phase,
            )
