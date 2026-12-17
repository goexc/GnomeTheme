#!/usr/bin/env python3
"""
Aero7 Glass Suite — Pure-Python Windows 7 `aero.msstyles` Binary Compiler (ADR-0005 L17)

Zero third-party pip dependencies (Python 3 stdlib only, reusing `win_asset_converter.py`'s
PE resource reader & pure-Python PNG decoder/encoder).

Reads the user's local gitignored `extracted/win7-ultimate/Windows/Resources/Themes/Aero/aero.msstyles`
and deterministically extracts:
  1. Full `CMAP` (257 UxTheme classes) + `VARIANT` binary property table (3,337+ entries),
     including all 71 `DWMWindow` `TMT_ATLASRECT` bounding boxes, `SIZINGMARGINS`,
     `CONTENTMARGINS`, `IMAGECOUNT`, and exact `TMT_TRANSITIONDURATIONS` matrices.
  2. Master `STREAM/971` DWM texture atlas (`1357x780`) + authentic `DWMWindow p=40`
     (`555,0,1357,604` = `802x604`) glass reflection map (fixing the legacy `IMAGE/899`
     55px CommandModule shine mis-mapping), plus sliced 125% DPI caption buttons & glyphs.
  3. Sliced 125% DPI Win32 & Shell 9-slice control sprites from `aero.msstyles:IMAGE/*`
     for GTK4 (`local-assets/msstyles/gtk/`), GTK3, GNOME Shell (`local-assets/msstyles/shell/`),
     and `aero7-dwm` (`local-assets/atlas/` + `local-assets/dwm/`).
  4. Generated GTK4 / GTK3 / St CSS overlay sheets (`gtk4-uxtheme.css`, `gtk3-uxtheme.css`,
     `shell-uxtheme.css`) with verified `border-image` 9-slice margins and Win7 asymmetric
     UxTheme transitions (`225ms` hover-in / `1000ms` button & spin afterglow / `635ms` edit).

All outputs land strictly inside gitignored `local-assets/` (ADR-0005 L18).
"""

from __future__ import annotations

import argparse
import json
import os
import stat
import struct
import sys
from pathlib import Path
from typing import Any

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from win_asset_converter import (  # noqa: E402
    PEResourceReader,
    PNG_MAGIC,
    decode_png_to_rgba,
    encode_rgba_png,
    png_dimensions,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SOURCE = REPO_ROOT / "extracted" / "win7-ultimate"
DEFAULT_OUT = REPO_ROOT / "local-assets"

# Standard Win7 UxTheme VARIANT property IDs (vssym32.h public enum values)
TMT_IMAGECOUNT = 2401
TMT_IMAGEFILE = 3001
TMT_IMAGEFILE1 = 3002
TMT_IMAGEFILE2 = 3003
TMT_IMAGEFILE3 = 3004
TMT_IMAGEFILE4 = 3005
TMT_IMAGEFILE5 = 3006
TMT_GLYPHIMAGEFILE = 3008
TMT_SIZINGMARGINS = 3601
TMT_CONTENTMARGINS = 3602
TMT_TRANSITIONDURATIONS = 6000
TMT_ATLASRECT = 8002

# Semantic names for key DWMWindow (class 202) STREAM/971 atlas parts
DWM_PART_NAMES: dict[int, str] = {
    1: "frame_top_accent",
    2: "frame_top_maximized",
    3: "caption_btn_left_active",
    4: "caption_btn_left_inactive",
    5: "caption_btn_mid_active",
    6: "caption_btn_mid_inactive",
    7: "caption_btn_close_active",
    8: "caption_btn_close_inactive",
    9: "caption_btn_close_lone_active",
    10: "caption_btn_close_lone_inactive",
    11: "caption_glow_close",
    12: "glyph_close_96",
    13: "glyph_close_120",
    14: "glyph_close_144",
    15: "glyph_close_192",
    16: "caption_glow_minmax",
    17: "glyph_help_96",
    18: "glyph_help_120",
    19: "glyph_help_144",
    20: "glyph_help_192",
    21: "glyph_max_96",
    22: "glyph_max_120",
    23: "glyph_max_144",
    24: "glyph_max_192",
    25: "glyph_min_96",
    26: "glyph_min_120",
    27: "glyph_min_144",
    28: "glyph_min_192",
    29: "glyph_restore_96",
    30: "glyph_restore_120",
    31: "glyph_restore_144",
    32: "glyph_restore_192",
    33: "frame_left_faded",
    34: "outer_shadow",
    35: "frame_top_shadowless",
    36: "frame_bottom_faded",
    37: "frame_left_active",
    38: "frame_right_active",
    39: "frame_top_active",
    40: "window_reflection",
    41: "frame_right_faded",
    42: "frame_top_bevel",
    43: "frame_border_strip",
    44: "frame_bottom_left_corner",
    45: "tool_close_active",
    46: "tool_close_inactive",
    47: "tool_close_glow",
    55: "title_text_glow",
    57: "frame_top_highlight",
    68: "peek_edge_strip",
    69: "flip3d_border_strip",
}

# Canonical aero.msstyles IMAGE strip slice definitions:
#   (category, image_id, frame_count, sizing_margins[L,R,T,B], [frame_filenames])
MSSTYLES_GTK_STRIPS: tuple[tuple[int, int, tuple[int, int, int, int], tuple[str, ...]], ...] = (
    # PushButton (IMAGE/516, 13x138, 6 vertical states)
    (516, 6, (3, 3, 3, 3), (
        "btn-normal.png",
        "btn-hover.png",
        "btn-pressed.png",
        "btn-disabled.png",
        "btn-defaulted.png",
        "btn-defaulted-anim.png",
    )),
    # CheckBox 125% DPI (IMAGE/509, 16x320, 20 vertical states: 4 unchecked, 4 checked, 4 mixed, 4 excluded...)
    (509, 20, (0, 0, 0, 0), (
        "check-unchecked-normal.png",
        "check-unchecked-hover.png",
        "check-unchecked-pressed.png",
        "check-unchecked-disabled.png",
        "check-checked-normal.png",
        "check-checked-hover.png",
        "check-checked-pressed.png",
        "check-checked-disabled.png",
        "check-mixed-normal.png",
        "check-mixed-hover.png",
        "check-mixed-pressed.png",
        "check-mixed-disabled.png",
    )),
    # RadioButton 125% DPI (IMAGE/518, 16x128, 8 vertical states)
    (518, 8, (0, 0, 0, 0), (
        "radio-unchecked-normal.png",
        "radio-unchecked-hover.png",
        "radio-unchecked-pressed.png",
        "radio-unchecked-disabled.png",
        "radio-checked-normal.png",
        "radio-checked-hover.png",
        "radio-checked-pressed.png",
        "radio-checked-disabled.png",
    )),
    # TrackBar horizontal pointed bottom thumb 125% DPI (IMAGE/912, 15x120, 5 states)
    (912, 5, (0, 0, 0, 0), (
        "trackbar-thumb-bottom-normal.png",
        "trackbar-thumb-bottom-hover.png",
        "trackbar-thumb-bottom-pressed.png",
        "trackbar-thumb-bottom-focused.png",
        "trackbar-thumb-bottom-disabled.png",
    )),
    # TrackBar vertical pointed right thumb 125% DPI (IMAGE/918, 25x75, 5 states)
    (918, 5, (0, 0, 0, 0), (
        "trackbar-thumb-right-normal.png",
        "trackbar-thumb-right-hover.png",
        "trackbar-thumb-right-pressed.png",
        "trackbar-thumb-right-focused.png",
        "trackbar-thumb-right-disabled.png",
    )),
    # TrackBar rail (IMAGE/924, 3x3)
    (924, 1, (1, 1, 1, 1), ("trackbar-track.png",)),
    # Progress bar trough (IMAGE/648, 19x14) & 4-state fills & sheen (IMAGE/656..664)
    (648, 1, (3, 3, 3, 3), ("progress-trough.png",)),
    (649, 1, (3, 3, 3, 3), ("progress-trough-vert.png",)),
    (656, 1, (2, 2, 2, 2), ("progress-fill-normal.png",)),
    (657, 1, (2, 2, 2, 2), ("progress-fill-error.png",)),
    (658, 1, (2, 2, 2, 2), ("progress-fill-paused.png",)),
    (659, 1, (2, 2, 2, 2), ("progress-fill-partial.png",)),
    (664, 1, (0, 0, 0, 0), ("progress-sheen.png",)),
    (665, 1, (0, 0, 0, 0), ("progress-sheen-vert.png",)),
    # ScrollBar thumbs, grippers & tracks (IMAGE/722, 725, 727, 728, 732, 733)
    (733, 5, (4, 4, 4, 4), (
        "scrollbar-thumb-vert-normal.png",
        "scrollbar-thumb-vert-hover.png",
        "scrollbar-thumb-vert-pressed.png",
        "scrollbar-thumb-vert-disabled.png",
        "scrollbar-thumb-vert-hot.png",
    )),
    (732, 5, (4, 4, 4, 4), (
        "scrollbar-thumb-horz-normal.png",
        "scrollbar-thumb-horz-hover.png",
        "scrollbar-thumb-horz-pressed.png",
        "scrollbar-thumb-horz-disabled.png",
        "scrollbar-thumb-horz-hot.png",
    )),
    (725, 5, (0, 0, 0, 0), (
        "scrollbar-gripper-vert-normal.png",
        "scrollbar-gripper-vert-hover.png",
        "scrollbar-gripper-vert-pressed.png",
        "scrollbar-gripper-vert-disabled.png",
        "scrollbar-gripper-vert-hot.png",
    )),
    (722, 5, (0, 0, 0, 0), (
        "scrollbar-gripper-horz-normal.png",
        "scrollbar-gripper-horz-hover.png",
        "scrollbar-gripper-horz-pressed.png",
        "scrollbar-gripper-horz-disabled.png",
        "scrollbar-gripper-horz-hot.png",
    )),
    (727, 5, (0, 0, 1, 1), ("scrollbar-track-horz.png",)),
    (728, 1, (1, 1, 0, 0), ("scrollbar-track-vert.png",)),
    # ScrollBar stepper plates (IMAGE/717, 17x340, 20 states) & 125% arrow glyphs (IMAGE/719, 16x320, 20 states)
    (717, 20, (3, 3, 3, 3), (
        "scrollbar-arrow-bg-up-normal.png",
        "scrollbar-arrow-bg-up-hover.png",
        "scrollbar-arrow-bg-up-pressed.png",
        "scrollbar-arrow-bg-up-disabled.png",
        "scrollbar-arrow-bg-down-normal.png",
        "scrollbar-arrow-bg-down-hover.png",
        "scrollbar-arrow-bg-down-pressed.png",
        "scrollbar-arrow-bg-down-disabled.png",
        "scrollbar-arrow-bg-left-normal.png",
        "scrollbar-arrow-bg-left-hover.png",
        "scrollbar-arrow-bg-left-pressed.png",
        "scrollbar-arrow-bg-left-disabled.png",
        "scrollbar-arrow-bg-right-normal.png",
        "scrollbar-arrow-bg-right-hover.png",
        "scrollbar-arrow-bg-right-pressed.png",
        "scrollbar-arrow-bg-right-disabled.png",
        "scrollbar-arrow-bg-up-trackhover.png",
        "scrollbar-arrow-bg-down-trackhover.png",
        "scrollbar-arrow-bg-left-trackhover.png",
        "scrollbar-arrow-bg-right-trackhover.png",
    )),
    (719, 20, (0, 0, 0, 0), (
        "scrollbar-arrow-up-normal.png",
        "scrollbar-arrow-up-hover.png",
        "scrollbar-arrow-up-pressed.png",
        "scrollbar-arrow-up-disabled.png",
        "scrollbar-arrow-down-normal.png",
        "scrollbar-arrow-down-hover.png",
        "scrollbar-arrow-down-pressed.png",
        "scrollbar-arrow-down-disabled.png",
        "scrollbar-arrow-left-normal.png",
        "scrollbar-arrow-left-hover.png",
        "scrollbar-arrow-left-pressed.png",
        "scrollbar-arrow-left-disabled.png",
        "scrollbar-arrow-right-normal.png",
        "scrollbar-arrow-right-hover.png",
        "scrollbar-arrow-right-pressed.png",
        "scrollbar-arrow-right-disabled.png",
    )),
    # Tab item (IMAGE/822, 5x95, 5 states)
    (822, 5, (2, 2, 2, 2), (
        "tab-normal.png",
        "tab-hover.png",
        "tab-selected.png",
        "tab-disabled.png",
        "tab-focused.png",
    )),
    # Edit border (IMAGE/531, 5x20, 4 states)
    (531, 4, (2, 2, 2, 2), (
        "edit-normal.png",
        "edit-hover.png",
        "edit-disabled.png",
        "edit-focused.png",
    )),
    # ComboBox (IMAGE/520, 7x84, 4 states) & dropdown button (IMAGE/524, 5x84, 4 states)
    (520, 4, (3, 3, 3, 3), (
        "combo-normal.png",
        "combo-hover.png",
        "combo-pressed.png",
        "combo-disabled.png",
    )),
    (524, 4, (2, 2, 2, 2), (
        "combo-btn-normal.png",
        "combo-btn-hover.png",
        "combo-btn-pressed.png",
        "combo-btn-disabled.png",
    )),
    # SpinButton up/down (IMAGE/742, 734, 8x64, 4 states)
    (742, 4, (2, 2, 2, 2), (
        "spin-up-normal.png",
        "spin-up-hover.png",
        "spin-up-pressed.png",
        "spin-up-disabled.png",
    )),
    (734, 4, (2, 2, 2, 2), (
        "spin-down-normal.png",
        "spin-down-hover.png",
        "spin-down-pressed.png",
        "spin-down-disabled.png",
    )),
    # ListView selection items (IMAGE/629..632, 7x74)
    (630, 1, (3, 3, 3, 3), ("listview-hover.png",)),
    (629, 1, (3, 3, 3, 3), ("listview-selected.png",)),
    (631, 1, (3, 3, 3, 3), ("listview-selected-unfocused.png",)),
    (632, 1, (3, 3, 3, 3), ("listview-hot-selected.png",)),
    # Explorer TreeView triangle chevrons 125% DPI (IMAGE/929 normal & IMAGE/932 hot, 20x40, 2 states)
    (929, 2, (0, 0, 0, 0), (
        "treeview-chevron-closed.png",
        "treeview-chevron-open.png",
    )),
    (932, 2, (0, 0, 0, 0), (
        "treeview-chevron-closed-hover.png",
        "treeview-chevron-open-hover.png",
    )),
    # Menu sprites (IMAGE/975, 976, 979, 980, 982)
    (975, 1, (1, 1, 1, 1), ("menu-gutter.png",)),
    (976, 4, (2, 2, 2, 2), (
        "menu-check-bg-disabled.png",
        "menu-check-bg-normal.png",
        "menu-check-bg-bitmap.png",
        "menu-check-bg-hover.png",
    )),
    (979, 1, (1, 1, 0, 0), ("menu-separator.png",)),
    (980, 4, (3, 3, 3, 3), (
        "menu-item-normal.png",
        "menu-item-hover.png",
        "menu-item-disabled.png",
        "menu-item-disabled-hover.png",
    )),
    (982, 2, (0, 0, 0, 0), (
        "menu-submenu-normal.png",
        "menu-submenu-disabled.png",
    )),
    # Tooltip & Balloon (IMAGE/881, 882, 884 125% close)
    (881, 1, (4, 4, 4, 4), ("tooltip-bg.png",)),
    (882, 1, (4, 4, 4, 4), ("tooltip-balloon.png",)),
    (884, 6, (0, 0, 0, 0), (
        "tooltip-close-normal.png",
        "tooltip-close-hover.png",
        "tooltip-close-pressed.png",
    )),
    # CommandModule / Explorer Command Bar (IMAGE/892 4 states, IMAGE/899 shine 830x55)
    (892, 4, (3, 3, 3, 3), (
        "commandbar-btn-normal.png",
        "commandbar-btn-hover.png",
        "commandbar-btn-pressed.png",
        "commandbar-btn-focused.png",
    )),
    (899, 1, (0, 0, 0, 0), ("commandbar-shine.png",)),
)

MSSTYLES_SHELL_STRIPS: tuple[tuple[int, int, tuple[int, int, int, int], tuple[str, ...]], ...] = (
    # Taskbar tiles (IMAGE/1014 10 states, IMAGE/1015 7 states 2-stack, IMAGE/1017 7 states 3-stack)
    (1014, 10, (6, 6, 6, 6), (
        "task-tile-normal.png",
        "task-tile-hover.png",
        "task-tile-active.png",
        "task-tile-active-hover.png",
        "task-tile-pressed.png",
        "task-tile-active-pressed.png",
        "task-tile-flash.png",
        "task-tile-pinned-hover.png",
        "task-tile-pinned-pressed.png",
        "task-tile-unfocused.png",
    )),
    (1015, 7, (6, 6, 6, 6), (
        "task-stack2-normal.png",
        "task-stack2-hover.png",
        "task-stack2-active.png",
        "task-stack2-active-hover.png",
        "task-stack2-pressed.png",
        "task-stack2-active-pressed.png",
        "task-stack2-flash.png",
    )),
    (1017, 7, (6, 6, 6, 6), (
        "task-stack3-normal.png",
        "task-stack3-hover.png",
        "task-stack3-active.png",
        "task-stack3-active-hover.png",
        "task-stack3-pressed.png",
        "task-stack3-active-pressed.png",
        "task-stack3-flash.png",
    )),
    # Show Desktop strip (IMAGE/1107 17x120 3 states horiz; IMAGE/1108 64x45 3 states vert)
    (1107, 3, (3, 3, 3, 3), (
        "show-desktop-normal.png",
        "show-desktop-hover.png",
        "show-desktop-pressed.png",
    )),
    (1108, 3, (3, 3, 3, 3), (
        "show-desktop-vert-normal.png",
        "show-desktop-vert-hover.png",
        "show-desktop-vert-pressed.png",
    )),
    # Aero Peek / TaskbandExtendedUI (IMAGE/1032 bg, IMAGE/1033 hover card, IMAGE/1041 125% close 8 states)
    (1032, 1, (6, 6, 6, 6), ("peek-bg.png",)),
    (1033, 1, (6, 6, 6, 6), ("peek-card-hover.png",)),
    (1041, 8, (0, 0, 0, 0), (
        "peek-close-normal.png",
        "peek-close-hover.png",
        "peek-close-pressed.png",
        "peek-close-disabled.png",
    )),
    # Tray Chevron 125% (IMAGE/1063 closed, IMAGE/1067 open, 25x72 3 states) & Clock Hover (IMAGE/1060 55x87 3 states)
    (1063, 3, (0, 0, 0, 0), (
        "tray-chevron-normal.png",
        "tray-chevron-hover.png",
        "tray-chevron-pressed.png",
    )),
    (1067, 3, (0, 0, 0, 0), (
        "tray-chevron-open-normal.png",
        "tray-chevron-open-hover.png",
        "tray-chevron-open-pressed.png",
    )),
    (1060, 3, (4, 4, 4, 4), (
        "tray-clock-normal.png",
        "tray-clock-hover.png",
        "tray-clock-pressed.png",
    )),
    # Start Menu composited panels & Power Split Button (IMAGE/795, 796, 806..816, 1096)
    (796, 4, (3, 3, 3, 3), (
        "start-power-main-normal.png",
        "start-power-main-hover.png",
        "start-power-main-pressed.png",
        "start-power-main-disabled.png",
    )),
    (795, 4, (3, 3, 3, 3), (
        "start-power-arrow-normal.png",
        "start-power-arrow-hover.png",
        "start-power-arrow-pressed.png",
        "start-power-arrow-disabled.png",
    )),
    (775, 1, (0, 0, 0, 0), ("start-programs-arrow.png",)),
    (780, 1, (0, 0, 1, 1), ("start-sep-horiz.png",)),
    (804, 1, (1, 1, 0, 0), ("start-sep-vert.png",)),
    (806, 1, (5, 5, 5, 5), ("start-panel-top.png",)),
    (811, 1, (6, 6, 6, 6), ("start-panel-places.png",)),
    (815, 1, (6, 6, 6, 6), ("start-panel-programs.png",)),
    (1096, 1, (10, 10, 10, 10), ("start-avatar-frame.png",)),
    # Alt+Tab (IMAGE/533..535)
    (533, 1, (2, 2, 2, 2), ("alttab-bg.png",)),
    (534, 1, (3, 3, 3, 3), ("alttab-focus.png",)),
    (535, 1, (3, 3, 3, 3), ("alttab-hover.png",)),
)


def _make_writable(path: Path) -> None:
    try:
        os.chmod(path, os.stat(path).st_mode | stat.S_IWRITE)
    except OSError:
        pass


def _write_bytes(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        _make_writable(path)
    path.write_bytes(payload)
    _make_writable(path)


def _write_lf(path: Path, text: str) -> None:
    _write_bytes(path, text.replace("\r\n", "\n").encode("utf-8"))


def crop_rgba(
    rgba_rows: list[bytes],
    src_w: int,
    src_h: int,
    x0: int,
    y0: int,
    x1: int,
    y1: int,
) -> tuple[int, int, list[bytes]]:
    """Crop rectangle [x0..x1, y0..y1) from straight RGBA8 scanline rows."""
    x0 = max(0, min(src_w, x0))
    y0 = max(0, min(src_h, y0))
    x1 = max(x0, min(src_w, x1))
    y1 = max(y0, min(src_h, y1))
    cw = x1 - x0
    ch = y1 - y0
    if cw <= 0 or ch <= 0:
        return 0, 0, []
    b0 = x0 * 4
    b1 = x1 * 4
    return cw, ch, [rgba_rows[y][b0:b1] for y in range(y0, y1)]


def slice_vertical_strip(png_bytes: bytes, frame_count: int) -> list[tuple[int, int, bytes]]:
    """Slice a vertically stacked PNG sprite strip into `frame_count` equal PNG frames."""
    dec = decode_png_to_rgba(png_bytes)
    if not dec or frame_count <= 0:
        return []
    w, h, rgba = dec
    fh = h // frame_count
    if w <= 0 or fh <= 0:
        return []
    out: list[tuple[int, int, bytes]] = []
    for idx in range(frame_count):
        cw, ch, sub = crop_rgba(rgba, w, h, 0, idx * fh, w, (idx + 1) * fh)
        if cw > 0 and ch > 0:
            out.append((cw, ch, encode_rgba_png(cw, ch, sub)))
    return out


class MsStylesParser:
    """Pure-Python parser for Windows 7 `aero.msstyles` PE (`CMAP`, `VARIANT`, `STREAM`, `IMAGE`)."""

    def __init__(self, msstyles_path: Path) -> None:
        self.path = msstyles_path
        self.pe = PEResourceReader(msstyles_path)
        self.classes: list[str] = []
        self.dwm_parts: dict[int, dict[str, Any]] = {}
        self.transitions: dict[str, dict[str, Any]] = {}
        self.class_images: dict[str, dict[str, Any]] = {}
        self._parse_tables()

    def _extract_single_resource(self, type_name: str) -> bytes:
        want = type_name.upper()
        for rtype, is_dir, type_off in self.pe._read_dir_entries(self.pe.rsrc_raw):
            if not is_dir or str(rtype).upper() != want:
                continue
            for _key, idir, off in self.pe._read_dir_entries(type_off):
                if idir:
                    raw = self.pe._extract_first_leaf(off)
                    if raw:
                        return raw
        return b""

    def _parse_tables(self) -> None:
        cmap_raw = self._extract_single_resource("CMAP")
        if cmap_raw:
            self.classes = [s for s in cmap_raw.decode("utf-16le", errors="ignore").split("\x00") if s]

        variant_raw = self._extract_single_resource("VARIANT")
        if not variant_raw:
            return

        dwm_class_idx = -1
        for idx, cname in enumerate(self.classes):
            if cname == "DWMWindow":
                dwm_class_idx = idx
                break

        pos = 0
        vlen = len(variant_raw)
        while pos + 32 <= vlen:
            prop, _ptype, cls_i, part, state, res_id, _unk, dlen = struct.unpack_from(
                "<IIiiiIII", variant_raw, pos
            )
            if dlen > vlen - pos - 32:
                break
            payload = variant_raw[pos + 32 : pos + 32 + dlen]
            cname = self.classes[cls_i] if 0 <= cls_i < len(self.classes) else f"class_{cls_i}"

            if cls_i == dwm_class_idx:
                rec = self.dwm_parts.setdefault(
                    part,
                    {
                        "part": part,
                        "name": DWM_PART_NAMES.get(part, f"dwm_part_{part}"),
                        "count": 1,
                    },
                )
                if prop == TMT_ATLASRECT and dlen == 16:
                    x0, y0, x1, y1 = struct.unpack("<iiii", payload)
                    rec["rect"] = [x0, y0, x1, y1]
                    rec["width"] = x1 - x0
                    rec["height"] = y1 - y0
                elif prop == TMT_SIZINGMARGINS and dlen == 16:
                    rec["sizing_margins"] = list(struct.unpack("<iiii", payload))
                elif prop == TMT_CONTENTMARGINS and dlen == 16:
                    rec["content_margins"] = list(struct.unpack("<iiii", payload))
                elif prop == TMT_IMAGECOUNT and dlen == 4:
                    rec["count"] = struct.unpack("<i", payload)[0]

            if prop == TMT_TRANSITIONDURATIONS and dlen >= 8:
                cnt = struct.unpack_from("<I", payload, 0)[0]
                max_ints = (dlen - 4) // 4
                vals = list(struct.unpack_from(f"<{min(cnt, max_ints)}I", payload, 4))
                n_states = vals[0] if vals else 0
                matrix = vals[1:]
                key = f"{cname}:p{part}"
                info: dict[str, Any] = {
                    "class": cname,
                    "part": part,
                    "state": state,
                    "num_states": n_states,
                    "matrix_ms": matrix,
                }
                if n_states >= 2 and len(matrix) >= n_states * 2:
                    info["normal_to_hot_ms"] = matrix[1]
                    info["hot_to_normal_ms"] = matrix[n_states]
                if n_states >= 3 and len(matrix) >= 3:
                    info["normal_to_pressed_ms"] = matrix[2]
                self.transitions[key] = info

            if prop in (TMT_IMAGEFILE, TMT_IMAGEFILE1, TMT_IMAGEFILE2, TMT_IMAGEFILE3, TMT_GLYPHIMAGEFILE) and res_id > 0:
                crec = self.class_images.setdefault(cname, {}).setdefault(f"p{part}_s{state}", {})
                crec[f"prop_{prop}"] = res_id
            elif prop == TMT_SIZINGMARGINS and dlen == 16 and cname in self.class_images:
                crec = self.class_images[cname].setdefault(f"p{part}_s{state}", {})
                crec["sizing_margins"] = list(struct.unpack("<iiii", payload))

            pos += 32 + ((dlen + 7) & ~7)

    def extract_dwm_atlas_png(self) -> tuple[str, bytes] | None:
        for rtype, is_dir, type_off in self.pe._read_dir_entries(self.pe.rsrc_raw):
            if not is_dir or str(rtype).upper() != "STREAM":
                continue
            for key_id, idir, off in self.pe._read_dir_entries(type_off):
                if not idir:
                    continue
                raw = self.pe._extract_first_leaf(off)
                if raw and raw.startswith(PNG_MAGIC):
                    w, h = png_dimensions(raw)
                    if w >= 800 and h >= 400:
                        return f"STREAM/{key_id}", raw
        return None

    def extract_image_png(self, image_id: int) -> bytes | None:
        raw = self.pe.extract_named_resource("IMAGE", image_id)
        if raw and raw.startswith(PNG_MAGIC):
            return raw
        return None


def resolve_msstyles_path(source_dir: Path | None) -> Path | None:
    roots = [r for r in (source_dir, DEFAULT_SOURCE, Path("C:/Windows")) if r is not None and r.exists()]
    for root in roots:
        for rel in (
            Path("Windows/Resources/Themes/Aero/aero.msstyles"),
            Path("Resources/Themes/Aero/aero.msstyles"),
            Path("aero.msstyles"),
        ):
            cand = root / rel
            if cand.is_file():
                return cand
    return None


def _generate_gtk4_uxtheme_css(gtk_sprites: dict[str, dict[str, Any]], transitions: dict[str, Any]) -> str:
    """Generate GTK 4.16 interpolatable UxTheme cross-fade, 9-slice & TreeView auto-fade overlay CSS."""
    btn_t = transitions.get("Button:p1", {})
    btn_in = int(btn_t.get("normal_to_hot_ms", 225) or 225)
    btn_out = int(btn_t.get("hot_to_normal_ms", 1000) or 1000)
    btn_press = int(btn_t.get("normal_to_pressed_ms", 150) or 150)
    edit_t = transitions.get("Edit:p7", {})
    edit_in = int(edit_t.get("normal_to_hot_ms", 225) or 225)
    edit_out = int(edit_t.get("hot_to_normal_ms", 635) or 635)

    def has(name: str) -> bool:
        return name in gtk_sprites

    def bimg(name: str, l: int, r: int, t: int, b: int) -> str:
        return f'border-image: url("assets/msstyles/{name}") {t} {r} {b} {l} fill / {t}px {r}px {b}px {l}px stretch;'

    btn_sel = (
        "button:not(.flat):not(.titlebutton):not(.circular)"
        ":not(.minimize):not(.maximize):not(.close):not(.aero7-cap-btn)"
        ":not(.aero7-orb):not(.aero7-nav-orb):not(.aero7-calc-btn):not(.aero7-pv-btn)"
    )
    btn_trans_out = (
        f"transition: background-image {btn_out}ms ease-out, background-color {btn_out}ms ease-out, "
        f"border-color {btn_out}ms ease-out, box-shadow {btn_out}ms ease-out;"
    )
    btn_trans_in = (
        f"transition: background-image {btn_in}ms ease-out, background-color {btn_in}ms ease-out, "
        f"border-color {btn_in}ms ease-out, box-shadow {btn_in}ms ease-out;"
    )
    btn_trans_press = (
        f"transition: background-image {btn_press}ms ease-out, background-color {btn_press}ms ease-out, "
        f"border-color {btn_press}ms ease-out, box-shadow {btn_press}ms ease-out;"
    )

    lines: list[str] = [
        "/* Auto-generated from local Windows 7 aero.msstyles (ADR-0005 L17) */",
        "/* Strictly gitignored local asset overlay — never committed to Git. */",
        "",
        "/* 1. Win7 Binary-Verified UxTheme Asymmetric Interpolatable Transitions */",
        f"spinbutton > button, notebook > header.top > tabs > tab {{ transition: all {btn_out}ms ease-out; }}",
        f"spinbutton > button:hover, notebook > header.top > tabs > tab:hover {{ transition: all {btn_in}ms ease-out; }}",
        f"spinbutton > button:active, notebook > header.top > tabs > tab:active {{ transition: all {btn_press}ms ease-out; }}",
        f"{btn_sel} {{ {btn_trans_out} }}",
        f"{btn_sel}:hover {{ {btn_trans_in} }}",
        f"{btn_sel}:active {{ {btn_trans_press} }}",
        f"entry, textview {{ transition: border-color {edit_out}ms ease-out, box-shadow {edit_out}ms ease-out; }}",
        f"entry:hover, entry:focus-within {{ transition: border-color {edit_in}ms ease-out, box-shadow {edit_in}ms ease-out; }}",
        "",
    ]

    if has("btn-normal.png") and has("btn-hover.png") and has("btn-pressed.png"):
        default_base_png = "btn-defaulted.png" if has("btn-defaulted.png") else "btn-normal.png"
        default_anim_png = (
            "btn-defaulted-anim.png"
            if has("btn-defaulted-anim.png")
            else ("btn-hover.png" if has("btn-hover.png") else default_base_png)
        )
        lines.extend([
            "/* 2. Win7 aero.msstyles PushButton (IMAGE/516 — Interpolatable background-image Cross-Fade) */",
            "/* Note: border-image is discrete in GTK4 and occludes inset box-shadow; keep 9-slice opt-in static */",
            "button.aero7-msstyles-9slice:not(.flat):not(.titlebutton) {",
            "  border: 3px solid transparent;",
            f"  {bimg('btn-normal.png', 3, 3, 3, 3)}",
            "}",
            f"{btn_sel} {{",
            "  border-image: none;",
            "  border: 1px solid #707070;",
            "  border-radius: 3px;",
            "  background-color: transparent;",
            "  background-image:",
            "    linear-gradient(to bottom, rgba(242, 242, 242, 0.94) 0%, rgba(235, 235, 235, 0.94) 47%, rgba(221, 221, 221, 0.94) 50%, rgba(207, 207, 207, 0.94) 100%),",
            '    url("assets/msstyles/btn-normal.png");',
            "  background-repeat: no-repeat;",
            "  background-size: 100% 100%;",
            "  box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.92);",
            f"  {btn_trans_out}",
            "}",
            f"{btn_sel}:hover {{",
            "  border-image: none;",
            "  border-color: #3c7fb1;",
            "  background-image:",
            "    linear-gradient(to bottom, rgba(234, 246, 253, 0.92) 0%, rgba(217, 240, 252, 0.92) 47%, rgba(190, 230, 253, 0.92) 50%, rgba(167, 217, 245, 0.92) 100%),",
            '    url("assets/msstyles/btn-hover.png");',
            "  box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.96), 0 0 5px rgba(60, 214, 250, 0.55);",
            f"  {btn_trans_in}",
            "}",
            f"{btn_sel}:active,",
            f"{btn_sel}:checked {{",
            "  border-image: none;",
            "  border-color: #2c628b;",
            "  background-image:",
            "    linear-gradient(to bottom, rgba(229, 244, 252, 0.94) 0%, rgba(196, 229, 246, 0.94) 47%, rgba(152, 209, 239, 0.94) 50%, rgba(104, 179, 219, 0.94) 100%),",
            '    url("assets/msstyles/btn-pressed.png");',
            "  box-shadow: inset 0 1px 2px rgba(12, 52, 88, 0.30);",
            f"  {btn_trans_press}",
            "}",
            "@keyframes aero7-uxtheme-default-pulse {",
            "  0% {",
            "    border-color: #3c7fb1;",
            "    background-image:",
            "      linear-gradient(to bottom, rgba(242, 242, 242, 0.84) 0%, rgba(235, 235, 235, 0.84) 47%, rgba(221, 221, 221, 0.84) 50%, rgba(207, 207, 207, 0.84) 100%),",
            f'      url("assets/msstyles/{default_base_png}");',
            "    box-shadow: inset 0 0 0 1px #42d1f5, inset 0 1px 0 rgba(255, 255, 255, 0.94), 0 0 2px rgba(60, 214, 250, 0.28);",
            "  }",
            "  50% {",
            "    border-color: #3c7fb1;",
            "    background-image:",
            "      linear-gradient(to bottom, rgba(228, 244, 253, 0.72) 0%, rgba(201, 234, 252, 0.72) 47%, rgba(168, 224, 253, 0.72) 50%, rgba(116, 214, 250, 0.72) 100%),",
            f'      url("assets/msstyles/{default_anim_png}");',
            "    box-shadow: inset 0 0 0 2px #27d2fe, inset 0 1px 0 rgba(255, 255, 255, 0.98), 0 0 6px rgba(39, 210, 254, 0.72);",
            "  }",
            "  100% {",
            "    border-color: #3c7fb1;",
            "    background-image:",
            "      linear-gradient(to bottom, rgba(242, 242, 242, 0.84) 0%, rgba(235, 235, 235, 0.84) 47%, rgba(221, 221, 221, 0.84) 50%, rgba(207, 207, 207, 0.84) 100%),",
            f'      url("assets/msstyles/{default_base_png}");',
            "    box-shadow: inset 0 0 0 1px #42d1f5, inset 0 1px 0 rgba(255, 255, 255, 0.94), 0 0 2px rgba(60, 214, 250, 0.28);",
            "  }",
            "}",
            "button.suggested-action:not(.flat):not(.titlebutton):not(:disabled):not(:backdrop),",
            "button.default:not(.flat):not(.titlebutton):not(:disabled):not(:backdrop) {",
            "  border-image: none;",
            "  border: 1px solid #3c7fb1;",
            "  border-radius: 3px;",
            "  color: #000000;",
            "  background-size: 100% 100%;",
            "  animation: aero7-uxtheme-default-pulse 2000ms ease-in-out infinite;",
            "}",
            "button.suggested-action:not(.flat):not(.titlebutton):hover,",
            "button.suggested-action:not(.flat):not(.titlebutton):active,",
            "button.suggested-action:not(.flat):not(.titlebutton):backdrop,",
            "button.default:not(.flat):not(.titlebutton):hover,",
            "button.default:not(.flat):not(.titlebutton):active,",
            "button.default:not(.flat):not(.titlebutton):backdrop {",
            "  animation: none;",
            "}",
        ])
        if has("btn-disabled.png"):
            lines.extend([
                f"{btn_sel}:disabled {{",
                "  border-image: none;",
                "  border-color: #adb2b5;",
                "  background-image:",
                "    linear-gradient(to bottom, rgba(244, 244, 244, 0.96) 0%, rgba(244, 244, 244, 0.96) 100%),",
                '    url("assets/msstyles/btn-disabled.png");',
                "  box-shadow: none;",
                "}",
            ])
        lines.append("")

    if has("check-unchecked-normal.png") and has("check-checked-normal.png"):
        lines.extend([
            "/* 3. Win7 aero.msstyles 125% CheckBox (IMAGE/509, 16x16 crisp states) */",
            "checkbutton > check {",
            "  min-width: 16px; min-height: 16px;",
            "  border: none; border-radius: 0; box-shadow: none; background-color: transparent;",
            "  -gtk-icon-source: none;",
            '  background-image: url("assets/msstyles/check-unchecked-normal.png");',
            "  background-repeat: no-repeat; background-position: center; background-size: 16px 16px;",
            "  transition: background-image 225ms ease-out;",
            "}",
            'checkbutton:hover > check { background-image: url("assets/msstyles/check-unchecked-hover.png"); }',
            'checkbutton:active > check { background-image: url("assets/msstyles/check-unchecked-pressed.png"); }',
            'checkbutton:disabled > check { background-image: url("assets/msstyles/check-unchecked-disabled.png"); }',
            'checkbutton > check:checked { background-image: url("assets/msstyles/check-checked-normal.png"); }',
            'checkbutton:hover > check:checked { background-image: url("assets/msstyles/check-checked-hover.png"); }',
            'checkbutton:active > check:checked { background-image: url("assets/msstyles/check-checked-pressed.png"); }',
            'checkbutton:disabled > check:checked { background-image: url("assets/msstyles/check-checked-disabled.png"); }',
            'checkbutton > check:indeterminate { background-image: url("assets/msstyles/check-mixed-normal.png"); }',
            'checkbutton:hover > check:indeterminate { background-image: url("assets/msstyles/check-mixed-hover.png"); }',
            "",
        ])

    if has("radio-unchecked-normal.png") and has("radio-checked-normal.png"):
        lines.extend([
            "/* 4. Win7 aero.msstyles 125% RadioButton (IMAGE/518, 16x16 crisp states) */",
            "checkbutton > radio {",
            "  min-width: 16px; min-height: 16px;",
            "  border: none; border-radius: 0; box-shadow: none; background-color: transparent;",
            "  -gtk-icon-source: none;",
            '  background-image: url("assets/msstyles/radio-unchecked-normal.png");',
            "  background-repeat: no-repeat; background-position: center; background-size: 16px 16px;",
            "  transition: background-image 225ms ease-out;",
            "}",
            'checkbutton:hover > radio { background-image: url("assets/msstyles/radio-unchecked-hover.png"); }',
            'checkbutton:active > radio { background-image: url("assets/msstyles/radio-unchecked-pressed.png"); }',
            'checkbutton:disabled > radio { background-image: url("assets/msstyles/radio-unchecked-disabled.png"); }',
            'checkbutton > radio:checked { background-image: url("assets/msstyles/radio-checked-normal.png"); }',
            'checkbutton:hover > radio:checked { background-image: url("assets/msstyles/radio-checked-hover.png"); }',
            'checkbutton:active > radio:checked { background-image: url("assets/msstyles/radio-checked-pressed.png"); }',
            'checkbutton:disabled > radio:checked { background-image: url("assets/msstyles/radio-checked-disabled.png"); }',
            "",
        ])

    if has("trackbar-thumb-bottom-normal.png"):
        lines.extend([
            "/* 5. Win7 aero.msstyles 125% Pointed 5-Sided TrackBar Thumbs (IMAGE/912 & 918) */",
            "scale.horizontal > trough > slider {",
            "  min-width: 15px; min-height: 24px;",
            "  border: none; border-radius: 0; box-shadow: none; background-color: transparent;",
            '  background-image: url("assets/msstyles/trackbar-thumb-bottom-normal.png");',
            "  background-repeat: no-repeat; background-position: center; background-size: 15px 24px;",
            "  transition: background-image 225ms ease-out;",
            "}",
            'scale.horizontal > trough > slider:hover { background-image: url("assets/msstyles/trackbar-thumb-bottom-hover.png"); }',
            'scale.horizontal > trough > slider:active { background-image: url("assets/msstyles/trackbar-thumb-bottom-pressed.png"); }',
            'scale.horizontal > trough > slider:disabled { background-image: url("assets/msstyles/trackbar-thumb-bottom-disabled.png"); }',
            "scale.vertical > trough > slider {",
            "  min-width: 25px; min-height: 15px;",
            "  border: none; border-radius: 0; box-shadow: none; background-color: transparent;",
            '  background-image: url("assets/msstyles/trackbar-thumb-right-normal.png");',
            "  background-repeat: no-repeat; background-position: center; background-size: 25px 15px;",
            "  transition: background-image 225ms ease-out;",
            "}",
            'scale.vertical > trough > slider:hover { background-image: url("assets/msstyles/trackbar-thumb-right-hover.png"); }',
            'scale.vertical > trough > slider:active { background-image: url("assets/msstyles/trackbar-thumb-right-pressed.png"); }',
            "",
        ])

    if has("progress-trough.png") and has("progress-fill-normal.png"):
        lines.extend([
            "/* 6. Win7 aero.msstyles Progress Bar (IMAGE/648, 656-659) */",
            "progressbar > trough {",
            "  background-image: none; background-color: transparent; border: 3px solid transparent;",
            f"  {bimg('progress-trough.png', 3, 3, 3, 3)}",
            "}",
            "progressbar > trough > progress {",
            "  background-image: none; background-color: transparent; border: 2px solid transparent;",
            f"  {bimg('progress-fill-normal.png', 2, 2, 2, 2)}",
            "}",
            "progressbar.warning > trough > progress, progressbar.paused > trough > progress {",
            f"  {bimg('progress-fill-paused.png', 2, 2, 2, 2)}",
            "}",
            "progressbar.error > trough > progress {",
            f"  {bimg('progress-fill-error.png', 2, 2, 2, 2)}",
            "}",
            "",
        ])

    if has("scrollbar-thumb-vert-normal.png") and has("scrollbar-gripper-vert-normal.png"):
        lines.extend([
            "/* 7. Win7 aero.msstyles ScrollBar Thumbs & 3-Line Grippers (IMAGE/733, 732, 725, 722) */",
            "scrollbar.vertical > range > trough > slider {",
            "  border: 4px solid transparent; border-radius: 0; background-color: transparent;",
            f"  {bimg('scrollbar-thumb-vert-normal.png', 4, 4, 4, 4)}",
            '  background-image: url("assets/msstyles/scrollbar-gripper-vert-normal.png");',
            "  background-repeat: no-repeat; background-position: center;",
            f"  {btn_trans_out}",
            "}",
            "scrollbar.vertical > range > trough > slider:hover {",
            f"  {bimg('scrollbar-thumb-vert-hover.png', 4, 4, 4, 4)}",
            '  background-image: url("assets/msstyles/scrollbar-gripper-vert-hover.png");',
            f"  {btn_trans_in}",
            "}",
            "scrollbar.vertical > range > trough > slider:active {",
            f"  {bimg('scrollbar-thumb-vert-pressed.png', 4, 4, 4, 4)}",
            '  background-image: url("assets/msstyles/scrollbar-gripper-vert-pressed.png");',
            f"  {btn_trans_press}",
            "}",
            "scrollbar.horizontal > range > trough > slider {",
            "  border: 4px solid transparent; border-radius: 0; background-color: transparent;",
            f"  {bimg('scrollbar-thumb-horz-normal.png', 4, 4, 4, 4)}",
            '  background-image: url("assets/msstyles/scrollbar-gripper-horz-normal.png");',
            "  background-repeat: no-repeat; background-position: center;",
            f"  {btn_trans_out}",
            "}",
            "scrollbar.horizontal > range > trough > slider:hover {",
            f"  {bimg('scrollbar-thumb-horz-hover.png', 4, 4, 4, 4)}",
            '  background-image: url("assets/msstyles/scrollbar-gripper-horz-hover.png");',
            f"  {btn_trans_in}",
            "}",
            "scrollbar.horizontal > range > trough > slider:active {",
            f"  {bimg('scrollbar-thumb-horz-pressed.png', 4, 4, 4, 4)}",
            '  background-image: url("assets/msstyles/scrollbar-gripper-horz-pressed.png");',
            f"  {btn_trans_press}",
            "}",
            "",
        ])

    if has("tab-normal.png") and has("tab-selected.png"):
        lines.extend([
            "/* 8. Win7 aero.msstyles Notebook Tabs (IMAGE/822) */",
            "notebook > header.top > tabs > tab {",
            "  background-image: none; background-color: transparent; border: 2px solid transparent;",
            f"  {bimg('tab-normal.png', 2, 2, 2, 2)}",
            "}",
            "notebook > header.top > tabs > tab:hover:not(:checked) {",
            f"  {bimg('tab-hover.png', 2, 2, 2, 2)}",
            "}",
            "notebook > header.top > tabs > tab:checked {",
            f"  {bimg('tab-selected.png', 2, 2, 2, 2)}",
            "}",
            "",
        ])

    if has("tooltip-bg.png"):
        lines.extend([
            "/* 9. Win7 aero.msstyles Tooltip (IMAGE/881) & Arrowless Win32 ComboBox Popover */",
            "tooltip.background {",
            "  background-image: none; background-color: transparent; border: 4px solid transparent;",
            f"  {bimg('tooltip-bg.png', 4, 4, 4, 4)}",
            "}",
            "dropdown > popover > arrow {",
            "  min-width: 0; min-height: 0; border: none; background: transparent; box-shadow: none;",
            "}",
            "",
        ])

    if has("treeview-chevron-closed.png") and has("treeview-chevron-open.png"):
        lines.extend([
            "/* 10. Win7 Explorer TreeView Auto-Fade Expanders (TVS_EX_FADEINOUTEXPANDOS, IMAGE/929 & 932) */",
            "listview treeexpander,",
            "listview row treeexpander {",
            "  opacity: 0;",
            "  transition: opacity 500ms ease-out;",
            "}",
            "listview:hover treeexpander,",
            "listview:hover row treeexpander,",
            "listview:focus-within treeexpander,",
            "listview row:hover treeexpander,",
            "listview row:selected treeexpander,",
            "treeexpander:hover,",
            "treeexpander:focus-within {",
            "  opacity: 1;",
            "  transition: opacity 250ms ease-in;",
            "}",
            "treeexpander > image,",
            "listview row treeexpander > image {",
            "  min-width: 16px; min-height: 16px;",
            "  -gtk-icon-source: none;",
            "  color: transparent;",
            '  background-image: url("assets/msstyles/treeview-chevron-closed.png");',
            "  background-repeat: no-repeat; background-position: center; background-size: 16px 16px;",
            "  transition: background-image 250ms ease-in, opacity 500ms ease-out;",
            "}",
            "treeexpander:checked > image,",
            "listview row treeexpander:checked > image {",
            '  background-image: url("assets/msstyles/treeview-chevron-open.png");',
            "}",
        ])
        if has("treeview-chevron-closed-hover.png") and has("treeview-chevron-open-hover.png"):
            lines.extend([
                "treeexpander:hover > image,",
                "listview row treeexpander:hover > image {",
                '  background-image: url("assets/msstyles/treeview-chevron-closed-hover.png");',
                "}",
                "treeexpander:checked:hover > image,",
                "listview row treeexpander:checked:hover > image {",
                '  background-image: url("assets/msstyles/treeview-chevron-open-hover.png");',
                "}",
            ])
        lines.append("")

    # Preserve transparent headerbar glass cutout for Mutter windowGlass.js
    lines.extend([
        "/* 11. Preserve Aero7 Headerbar Glass Cutout */",
        "headerbar:not(.aero7-opaque-headerbar) {",
        "  border-image: none;",
        "}",
        "",
    ])

    return "\n".join(lines) + "\n"


def _generate_gtk3_uxtheme_css(gtk_sprites: dict[str, dict[str, Any]], transitions: dict[str, Any]) -> str:
    """Generate dedicated GTK 3.24 UxTheme CSS (valid GTK3 selectors only, zero GTK4-only selectors)."""
    btn_t = transitions.get("Button:p1", {})
    btn_in = int(btn_t.get("normal_to_hot_ms", 225) or 225)
    btn_out = int(btn_t.get("hot_to_normal_ms", 1000) or 1000)
    btn_press = int(btn_t.get("normal_to_pressed_ms", 150) or 150)
    edit_t = transitions.get("Edit:p7", {})
    edit_in = int(edit_t.get("normal_to_hot_ms", 225) or 225)
    edit_out = int(edit_t.get("hot_to_normal_ms", 635) or 635)

    def has(name: str) -> bool:
        return name in gtk_sprites

    def bimg(name: str, l: int, r: int, t: int, b: int) -> str:
        return f'border-image: url("assets/msstyles/{name}") {t} {r} {b} {l} fill / {t}px {r}px {b}px {l}px stretch;'

    btn_sel = (
        "button:not(.flat):not(.titlebutton):not(.circular)"
        ":not(.minimize):not(.maximize):not(.close):not(.radio):not(.check)"
    )
    btn_trans_out = (
        f"transition: background-image {btn_out}ms ease-out, background-color {btn_out}ms ease-out, "
        f"border-color {btn_out}ms ease-out, box-shadow {btn_out}ms ease-out;"
    )
    btn_trans_in = (
        f"transition: background-image {btn_in}ms ease-out, background-color {btn_in}ms ease-out, "
        f"border-color {btn_in}ms ease-out, box-shadow {btn_in}ms ease-out;"
    )
    btn_trans_press = (
        f"transition: background-image {btn_press}ms ease-out, background-color {btn_press}ms ease-out, "
        f"border-color {btn_press}ms ease-out, box-shadow {btn_press}ms ease-out;"
    )

    lines: list[str] = [
        "/* Auto-generated GTK 3.24 overlay from local Windows 7 aero.msstyles (ADR-0005 L17) */",
        "/* Dedicated GTK 3.24 selector set (zero GTK4-only selectors). */",
        "",
        "/* 1. Win7 Binary-Verified UxTheme Asymmetric Transitions (GTK3) */",
        f"{btn_sel}, combobox > box > button.combo {{ {btn_trans_out} }}",
        f"{btn_sel}:hover, combobox > box > button.combo:hover {{ {btn_trans_in} }}",
        f"{btn_sel}:active, combobox > box > button.combo:active {{ {btn_trans_press} }}",
        f"entry, textview {{ transition: border-color {edit_out}ms ease-out, box-shadow {edit_out}ms ease-out; }}",
        f"entry:hover, entry:focus, textview:focus {{ transition: border-color {edit_in}ms ease-out, box-shadow {edit_in}ms ease-out; }}",
        "",
    ]

    if has("btn-normal.png") and has("btn-hover.png") and has("btn-pressed.png"):
        default_base_png = "btn-defaulted.png" if has("btn-defaulted.png") else "btn-normal.png"
        default_anim_png = (
            "btn-defaulted-anim.png"
            if has("btn-defaulted-anim.png")
            else ("btn-hover.png" if has("btn-hover.png") else default_base_png)
        )
        lines.extend([
            "/* 2. Win7 aero.msstyles PushButton & ComboBox (IMAGE/516 — Interpolatable Cross-Fade) */",
            f"{btn_sel}, combobox > box > button.combo {{",
            "  border-image: none;",
            "  border: 1px solid #707070;",
            "  border-radius: 3px;",
            "  background-color: transparent;",
            "  background-image:",
            "    linear-gradient(to bottom, rgba(242, 242, 242, 0.94) 0%, rgba(235, 235, 235, 0.94) 47%, rgba(221, 221, 221, 0.94) 50%, rgba(207, 207, 207, 0.94) 100%),",
            '    url("assets/msstyles/btn-normal.png");',
            "  background-repeat: no-repeat;",
            "  background-size: 100% 100%;",
            "  box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.92);",
            f"  {btn_trans_out}",
            "}",
            f"{btn_sel}:hover, combobox > box > button.combo:hover {{",
            "  border-image: none;",
            "  border-color: #3c7fb1;",
            "  background-image:",
            "    linear-gradient(to bottom, rgba(234, 246, 253, 0.92) 0%, rgba(217, 240, 252, 0.92) 47%, rgba(190, 230, 253, 0.92) 50%, rgba(167, 217, 245, 0.92) 100%),",
            '    url("assets/msstyles/btn-hover.png");',
            "  box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.96), 0 0 5px rgba(60, 214, 250, 0.55);",
            f"  {btn_trans_in}",
            "}",
            f"{btn_sel}:active, {btn_sel}:checked, combobox > box > button.combo:active, combobox > box > button.combo:checked {{",
            "  border-image: none;",
            "  border-color: #2c628b;",
            "  background-image:",
            "    linear-gradient(to bottom, rgba(229, 244, 252, 0.94) 0%, rgba(196, 229, 246, 0.94) 47%, rgba(152, 209, 239, 0.94) 50%, rgba(104, 179, 219, 0.94) 100%),",
            '    url("assets/msstyles/btn-pressed.png");',
            "  box-shadow: inset 0 1px 2px rgba(12, 52, 88, 0.30);",
            f"  {btn_trans_press}",
            "}",
            "@keyframes aero7-uxtheme-default-pulse {",
            "  0% {",
            "    border-color: #3c7fb1;",
            "    background-image:",
            "      linear-gradient(to bottom, rgba(242, 242, 242, 0.84) 0%, rgba(235, 235, 235, 0.84) 47%, rgba(221, 221, 221, 0.84) 50%, rgba(207, 207, 207, 0.84) 100%),",
            f'      url("assets/msstyles/{default_base_png}");',
            "    box-shadow: inset 0 0 0 1px #42d1f5, inset 0 1px 0 rgba(255, 255, 255, 0.94), 0 0 2px rgba(60, 214, 250, 0.28);",
            "  }",
            "  50% {",
            "    border-color: #3c7fb1;",
            "    background-image:",
            "      linear-gradient(to bottom, rgba(228, 244, 253, 0.72) 0%, rgba(201, 234, 252, 0.72) 47%, rgba(168, 224, 253, 0.72) 50%, rgba(116, 214, 250, 0.72) 100%),",
            f'      url("assets/msstyles/{default_anim_png}");',
            "    box-shadow: inset 0 0 0 2px #27d2fe, inset 0 1px 0 rgba(255, 255, 255, 0.98), 0 0 6px rgba(39, 210, 254, 0.72);",
            "  }",
            "  100% {",
            "    border-color: #3c7fb1;",
            "    background-image:",
            "      linear-gradient(to bottom, rgba(242, 242, 242, 0.84) 0%, rgba(235, 235, 235, 0.84) 47%, rgba(221, 221, 221, 0.84) 50%, rgba(207, 207, 207, 0.84) 100%),",
            f'      url("assets/msstyles/{default_base_png}");',
            "    box-shadow: inset 0 0 0 1px #42d1f5, inset 0 1px 0 rgba(255, 255, 255, 0.94), 0 0 2px rgba(60, 214, 250, 0.28);",
            "  }",
            "}",
            "button.suggested-action:not(.flat):not(.titlebutton):not(:disabled):not(:backdrop),",
            "button.default:not(.flat):not(.titlebutton):not(:disabled):not(:backdrop) {",
            "  border-image: none;",
            "  border: 1px solid #3c7fb1;",
            "  border-radius: 3px;",
            "  color: #000000;",
            "  background-size: 100% 100%;",
            "  animation: aero7-uxtheme-default-pulse 2000ms ease-in-out infinite;",
            "}",
            "button.suggested-action:not(.flat):not(.titlebutton):hover,",
            "button.suggested-action:not(.flat):not(.titlebutton):active,",
            "button.suggested-action:not(.flat):not(.titlebutton):backdrop,",
            "button.default:not(.flat):not(.titlebutton):hover,",
            "button.default:not(.flat):not(.titlebutton):active,",
            "button.default:not(.flat):not(.titlebutton):backdrop {",
            "  animation: none;",
            "}",
        ])
        if has("btn-disabled.png"):
            lines.extend([
                f"{btn_sel}:disabled, combobox > box > button.combo:disabled {{",
                "  border-image: none;",
                "  border-color: #adb2b5;",
                "  background-image:",
                "    linear-gradient(to bottom, rgba(244, 244, 244, 0.96) 0%, rgba(244, 244, 244, 0.96) 100%),",
                '    url("assets/msstyles/btn-disabled.png");',
                "  box-shadow: none;",
                "}",
            ])
        lines.append("")

    if has("check-unchecked-normal.png") and has("check-checked-normal.png"):
        lines.extend([
            "/* 3. Win7 aero.msstyles 125% CheckBox (GTK3 checkbutton > check) */",
            "checkbutton > check {",
            "  min-width: 16px; min-height: 16px;",
            "  border: none; border-radius: 0; box-shadow: none; background-color: transparent;",
            "  -gtk-icon-source: none;",
            '  background-image: url("assets/msstyles/check-unchecked-normal.png");',
            "  background-repeat: no-repeat; background-position: center; background-size: 16px 16px;",
            "  transition: background-image 225ms ease-out;",
            "}",
            'checkbutton:hover > check { background-image: url("assets/msstyles/check-unchecked-hover.png"); }',
            'checkbutton:active > check { background-image: url("assets/msstyles/check-unchecked-pressed.png"); }',
            'checkbutton:disabled > check { background-image: url("assets/msstyles/check-unchecked-disabled.png"); }',
            'checkbutton > check:checked { background-image: url("assets/msstyles/check-checked-normal.png"); }',
            'checkbutton:hover > check:checked { background-image: url("assets/msstyles/check-checked-hover.png"); }',
            'checkbutton:active > check:checked { background-image: url("assets/msstyles/check-checked-pressed.png"); }',
            'checkbutton:disabled > check:checked { background-image: url("assets/msstyles/check-checked-disabled.png"); }',
            'checkbutton > check:indeterminate { background-image: url("assets/msstyles/check-mixed-normal.png"); }',
            'checkbutton:hover > check:indeterminate { background-image: url("assets/msstyles/check-mixed-hover.png"); }',
            "",
        ])

    if has("radio-unchecked-normal.png") and has("radio-checked-normal.png"):
        lines.extend([
            "/* 4. Win7 aero.msstyles 125% RadioButton (GTK3 radiobutton > radio) */",
            "radiobutton > radio {",
            "  min-width: 16px; min-height: 16px;",
            "  border: none; border-radius: 0; box-shadow: none; background-color: transparent;",
            "  -gtk-icon-source: none;",
            '  background-image: url("assets/msstyles/radio-unchecked-normal.png");',
            "  background-repeat: no-repeat; background-position: center; background-size: 16px 16px;",
            "  transition: background-image 225ms ease-out;",
            "}",
            'radiobutton:hover > radio { background-image: url("assets/msstyles/radio-unchecked-hover.png"); }',
            'radiobutton:active > radio { background-image: url("assets/msstyles/radio-unchecked-pressed.png"); }',
            'radiobutton:disabled > radio { background-image: url("assets/msstyles/radio-unchecked-disabled.png"); }',
            'radiobutton > radio:checked { background-image: url("assets/msstyles/radio-checked-normal.png"); }',
            'radiobutton:hover > radio:checked { background-image: url("assets/msstyles/radio-checked-hover.png"); }',
            'radiobutton:active > radio:checked { background-image: url("assets/msstyles/radio-checked-pressed.png"); }',
            'radiobutton:disabled > radio:checked { background-image: url("assets/msstyles/radio-checked-disabled.png"); }',
            "",
        ])

    if has("trackbar-thumb-bottom-normal.png"):
        lines.extend([
            "/* 5. Win7 aero.msstyles 125% TrackBar Thumbs (GTK3 scale trough slider) */",
            "scale.horizontal trough slider {",
            "  min-width: 15px; min-height: 24px;",
            "  border: none; border-radius: 0; box-shadow: none; background-color: transparent;",
            '  background-image: url("assets/msstyles/trackbar-thumb-bottom-normal.png");',
            "  background-repeat: no-repeat; background-position: center; background-size: 15px 24px;",
            "  transition: background-image 225ms ease-out;",
            "}",
            'scale.horizontal trough slider:hover { background-image: url("assets/msstyles/trackbar-thumb-bottom-hover.png"); }',
            'scale.horizontal trough slider:active { background-image: url("assets/msstyles/trackbar-thumb-bottom-pressed.png"); }',
            'scale.horizontal trough slider:disabled { background-image: url("assets/msstyles/trackbar-thumb-bottom-disabled.png"); }',
            "scale.vertical trough slider {",
            "  min-width: 25px; min-height: 15px;",
            "  border: none; border-radius: 0; box-shadow: none; background-color: transparent;",
            '  background-image: url("assets/msstyles/trackbar-thumb-right-normal.png");',
            "  background-repeat: no-repeat; background-position: center; background-size: 25px 15px;",
            "  transition: background-image 225ms ease-out;",
            "}",
            'scale.vertical trough slider:hover { background-image: url("assets/msstyles/trackbar-thumb-right-hover.png"); }',
            'scale.vertical trough slider:active { background-image: url("assets/msstyles/trackbar-thumb-right-pressed.png"); }',
            "",
        ])

    if has("progress-trough.png") and has("progress-fill-normal.png"):
        lines.extend([
            "/* 6. Win7 aero.msstyles Progress Bar (GTK3 progressbar trough/progress) */",
            "progressbar trough {",
            "  background-image: none; background-color: transparent; border: 3px solid transparent;",
            f"  {bimg('progress-trough.png', 3, 3, 3, 3)}",
            "}",
            "progressbar progress {",
            "  background-image: none; background-color: transparent; border: 2px solid transparent;",
            f"  {bimg('progress-fill-normal.png', 2, 2, 2, 2)}",
            "}",
            "progressbar.warning progress, progressbar.paused progress {",
            f"  {bimg('progress-fill-paused.png', 2, 2, 2, 2)}",
            "}",
            "progressbar.error progress {",
            f"  {bimg('progress-fill-error.png', 2, 2, 2, 2)}",
            "}",
            "",
        ])

    if has("scrollbar-thumb-vert-normal.png") and has("scrollbar-gripper-vert-normal.png"):
        lines.extend([
            "/* 7. Win7 aero.msstyles ScrollBar Thumbs, Grippers & Asymmetric Transitions (GTK3) */",
            "scrollbar slider,",
            "scrollbar.vertical slider {",
            "  border: 4px solid transparent; border-radius: 0; background-color: transparent;",
            f"  {bimg('scrollbar-thumb-vert-normal.png', 4, 4, 4, 4)}",
            '  background-image: url("assets/msstyles/scrollbar-gripper-vert-normal.png");',
            "  background-repeat: no-repeat; background-position: center;",
            f"  {btn_trans_out}",
            "}",
            "scrollbar slider:hover,",
            "scrollbar.vertical slider:hover {",
            f"  {bimg('scrollbar-thumb-vert-hover.png', 4, 4, 4, 4)}",
            '  background-image: url("assets/msstyles/scrollbar-gripper-vert-hover.png");',
            f"  {btn_trans_in}",
            "}",
            "scrollbar slider:active,",
            "scrollbar.vertical slider:active {",
            f"  {bimg('scrollbar-thumb-vert-pressed.png', 4, 4, 4, 4)}",
            '  background-image: url("assets/msstyles/scrollbar-gripper-vert-pressed.png");',
            f"  {btn_trans_press}",
            "}",
            "scrollbar.horizontal slider {",
            "  border: 4px solid transparent; border-radius: 0; background-color: transparent;",
            f"  {bimg('scrollbar-thumb-horz-normal.png', 4, 4, 4, 4)}",
            '  background-image: url("assets/msstyles/scrollbar-gripper-horz-normal.png");',
            "  background-repeat: no-repeat; background-position: center;",
            f"  {btn_trans_out}",
            "}",
            "scrollbar.horizontal slider:hover {",
            f"  {bimg('scrollbar-thumb-horz-hover.png', 4, 4, 4, 4)}",
            '  background-image: url("assets/msstyles/scrollbar-gripper-horz-hover.png");',
            f"  {btn_trans_in}",
            "}",
            "scrollbar.horizontal slider:active {",
            f"  {bimg('scrollbar-thumb-horz-pressed.png', 4, 4, 4, 4)}",
            '  background-image: url("assets/msstyles/scrollbar-gripper-horz-pressed.png");',
            f"  {btn_trans_press}",
            "}",
            "",
        ])

    if (
        has("scrollbar-arrow-up-normal.png")
        and has("scrollbar-arrow-down-normal.png")
        and has("scrollbar-arrow-left-normal.png")
        and has("scrollbar-arrow-right-normal.png")
    ):
        lines.extend([
            "/* 7b. Win7 aero.msstyles ScrollBar Classic Stepper Sprites (GTK3 IMAGE/717 & 719) */",
            "scrollbar button.up, scrollbar button.down, scrollbar button.left, scrollbar button.right {",
            "  min-width: 17px; min-height: 17px;",
            "  padding: 0; margin: 0; border-radius: 0;",
            "  border: none; box-shadow: none; background-color: transparent;",
            "  -gtk-icon-source: none; color: transparent;",
            "  background-repeat: no-repeat;",
            "  background-position: center, center;",
            "  background-size: 16px 16px, 100% 100%;",
            f"  {btn_trans_out}",
            "}",
            "scrollbar button.up:hover, scrollbar button.down:hover, scrollbar button.left:hover, scrollbar button.right:hover {",
            f"  {btn_trans_in}",
            "}",
            "scrollbar button.up:active, scrollbar button.down:active, scrollbar button.left:active, scrollbar button.right:active {",
            f"  {btn_trans_press}",
            "}",
        ])
        for d in ("up", "down", "left", "right"):
            bg_norm = f'url("assets/msstyles/scrollbar-arrow-bg-{d}-normal.png")' if has(f"scrollbar-arrow-bg-{d}-normal.png") else "none"
            bg_trk = f'url("assets/msstyles/scrollbar-arrow-bg-{d}-trackhover.png")' if has(f"scrollbar-arrow-bg-{d}-trackhover.png") else bg_norm
            bg_hov = f'url("assets/msstyles/scrollbar-arrow-bg-{d}-hover.png")' if has(f"scrollbar-arrow-bg-{d}-hover.png") else bg_norm
            bg_prs = f'url("assets/msstyles/scrollbar-arrow-bg-{d}-pressed.png")' if has(f"scrollbar-arrow-bg-{d}-pressed.png") else bg_norm
            bg_dis = f'url("assets/msstyles/scrollbar-arrow-bg-{d}-disabled.png")' if has(f"scrollbar-arrow-bg-{d}-disabled.png") else bg_norm
            lines.extend([
                f'scrollbar button.{d} {{ background-image: url("assets/msstyles/scrollbar-arrow-{d}-normal.png"), {bg_norm}; }}',
                f'scrollbar:hover button.{d} {{ background-image: url("assets/msstyles/scrollbar-arrow-{d}-normal.png"), {bg_trk}; }}',
                f'scrollbar button.{d}:hover {{ background-image: url("assets/msstyles/scrollbar-arrow-{d}-hover.png"), {bg_hov}; }}',
                f'scrollbar button.{d}:active {{ background-image: url("assets/msstyles/scrollbar-arrow-{d}-pressed.png"), {bg_prs}; }}',
                f'scrollbar button.{d}:disabled {{ background-image: url("assets/msstyles/scrollbar-arrow-{d}-disabled.png"), {bg_dis}; }}',
            ])
        lines.append("")

    if has("tab-normal.png") and has("tab-selected.png"):
        lines.extend([
            "/* 8. Win7 aero.msstyles Notebook Tabs (GTK3) */",
            "notebook > header.top > tabs > tab {",
            "  background-image: none; background-color: transparent; border: 2px solid transparent;",
            f"  {bimg('tab-normal.png', 2, 2, 2, 2)}",
            "}",
            "notebook > header.top > tabs > tab:hover:not(:checked) {",
            f"  {bimg('tab-hover.png', 2, 2, 2, 2)}",
            "}",
            "notebook > header.top > tabs > tab:checked {",
            f"  {bimg('tab-selected.png', 2, 2, 2, 2)}",
            "}",
            "",
        ])

    if has("tooltip-bg.png"):
        lines.extend([
            "/* 9. Win7 aero.msstyles Tooltip (GTK3) */",
            "tooltip.background {",
            "  background-image: none; background-color: transparent; border: 4px solid transparent;",
            f"  {bimg('tooltip-bg.png', 4, 4, 4, 4)}",
            "}",
            "",
        ])

    if has("treeview-chevron-closed.png") and has("treeview-chevron-open.png"):
        lines.extend([
            "/* 10. Win7 Explorer TreeView Auto-Fade Expanders (GTK3 TVS_EX_FADEINOUTEXPANDOS, IMAGE/929 & 932) */",
            "treeview.view.expander {",
            "  min-width: 16px; min-height: 16px;",
            "  -gtk-icon-source: none;",
            "  color: transparent;",
            '  background-image: url("assets/msstyles/treeview-chevron-closed.png");',
            "  background-repeat: no-repeat; background-position: center; background-size: 16px 16px;",
            "  opacity: 0;",
            "  transition: opacity 500ms ease-out, background-image 250ms ease-in;",
            "}",
            "scrolledwindow:hover treeview.view.expander,",
            "scrolledwindow:focus treeview.view.expander,",
            "treeview.view:hover.expander,",
            "treeview.view.expander:hover,",
            "treeview.view.expander:selected {",
            "  opacity: 1;",
            "  transition: opacity 250ms ease-in, background-image 250ms ease-in;",
            "}",
            "treeview.view.expander:checked {",
            '  background-image: url("assets/msstyles/treeview-chevron-open.png");',
            "}",
        ])
        if has("treeview-chevron-closed-hover.png") and has("treeview-chevron-open-hover.png"):
            lines.extend([
                "treeview.view.expander:hover {",
                '  background-image: url("assets/msstyles/treeview-chevron-closed-hover.png");',
                "}",
                "treeview.view.expander:checked:hover {",
                '  background-image: url("assets/msstyles/treeview-chevron-open-hover.png");',
                "}",
            ])
        lines.append("")

    return "\n".join(lines) + "\n"


def _generate_shell_uxtheme_css(shell_sprites: dict[str, dict[str, Any]]) -> str:
    """Generate GNOME Shell St-17 compatible 9-slice border-image overlay (4 integers, NO 'fill'/'/'/'stretch')."""

    def has(name: str) -> bool:
        return name in shell_sprites

    lines = [
        "/* Auto-generated GNOME Shell 47-49 St CSS overlay from Win7 aero.msstyles (ADR-0005 L17) */",
        "/* Uses strict St-17 4-integer border-image syntax (zero unsupported CSS3 keywords). */",
        "",
    ]
    if has("peek-card-hover.png"):
        lines.extend([
            ".aero7-peek-card:hover {",
            '  border-image: url("assets/msstyles/peek-card-hover.png") 6 6 6 6;',
            "}",
        ])
    if has("show-desktop-normal.png") and has("show-desktop-hover.png"):
        lines.extend([
            ".aero7-show-desktop-btn {",
            '  border-image: url("assets/msstyles/show-desktop-normal.png") 3 3 3 3;',
            "}",
            ".aero7-show-desktop-btn:hover {",
            '  border-image: url("assets/msstyles/show-desktop-hover.png") 3 3 3 3;',
            "}",
            ".aero7-show-desktop-btn:active {",
            '  border-image: url("assets/msstyles/show-desktop-pressed.png") 3 3 3 3;',
            "}",
        ])
    if has("start-power-main-normal.png") and has("start-power-arrow-normal.png"):
        lines.extend([
            ".aero7-start-power-main {",
            '  border-image: url("assets/msstyles/start-power-main-normal.png") 3 3 3 3;',
            "}",
            ".aero7-start-power-main:hover {",
            '  border-image: url("assets/msstyles/start-power-main-hover.png") 3 3 3 3;',
            "}",
            ".aero7-start-power-main:active {",
            '  border-image: url("assets/msstyles/start-power-main-pressed.png") 3 3 3 3;',
            "}",
            ".aero7-start-power-arrow {",
            '  border-image: url("assets/msstyles/start-power-arrow-normal.png") 3 3 3 3;',
            "}",
            ".aero7-start-power-arrow:hover {",
            '  border-image: url("assets/msstyles/start-power-arrow-hover.png") 3 3 3 3;',
            "}",
            ".aero7-start-power-arrow:active {",
            '  border-image: url("assets/msstyles/start-power-arrow-pressed.png") 3 3 3 3;',
            "}",
        ])
    if has("alttab-focus.png") and has("alttab-hover.png"):
        lines.extend([
            ".aero7-alttab-card:hover {",
            '  border-image: url("assets/msstyles/alttab-hover.png") 3 3 3 3;',
            "}",
            ".aero7-alttab-card.selected {",
            '  border-image: url("assets/msstyles/alttab-focus.png") 3 3 3 3;',
            "}",
        ])
    return "\n".join(lines) + "\n"


def compile_msstyles(
    source_dir: Path | None = DEFAULT_SOURCE,
    out_dir: Path = DEFAULT_OUT,
) -> dict[str, Any]:
    """Compile local `aero.msstyles` into gitignored `local-assets/msstyles/` + `atlas/` + `dwm/`."""
    ms_path = resolve_msstyles_path(source_dir)
    if ms_path is None:
        return {"found": False, "dwm_parts": 0, "gtk_sprites": 0, "shell_sprites": 0, "dwm_slices": 0}

    parser = MsStylesParser(ms_path)
    ms_root = out_dir / "msstyles"
    gtk_dir = ms_root / "gtk"
    shell_dir = ms_root / "shell"
    dwm_dir = ms_root / "dwm"
    atlas_dir = out_dir / "atlas"
    byoa_dwm_dir = out_dir / "dwm"

    for d in (gtk_dir, shell_dir, dwm_dir, atlas_dir, byoa_dwm_dir):
        d.mkdir(parents=True, exist_ok=True)

    dwm_slices = 0
    dwm_atlas_res = parser.extract_dwm_atlas_png()
    dwm_atlas_info: dict[str, Any] = {}
    if dwm_atlas_res is not None:
        stream_ref, atlas_png = dwm_atlas_res
        aw, ah = png_dimensions(atlas_png)
        _write_bytes(dwm_dir / "dwm_atlas.png", atlas_png)
        _write_bytes(atlas_dir / "dwm_atlas.png", atlas_png)
        dwm_atlas_info = {"source_ref": f"aero.msstyles:{stream_ref}", "width": aw, "height": ah}

        dec = decode_png_to_rgba(atlas_png)
        if dec is not None:
            src_w, src_h, rgba = dec
            # 1. Extract authentic DWMWindow p=40 (555,0,1357,604 = 802x604) glass reflection!
            p40 = parser.dwm_parts.get(40)
            if p40 and "rect" in p40:
                x0, y0, x1, y1 = p40["rect"]
                rw, rh, r_rgba = crop_rgba(rgba, src_w, src_h, x0, y0, x1, y1)
                if rw >= 400 and rh >= 300:
                    refl_png = encode_rgba_png(rw, rh, r_rgba)
                    _write_bytes(dwm_dir / "window_reflection.png", refl_png)
                    _write_bytes(byoa_dwm_dir / "reflection.png", refl_png)
                    _write_bytes(atlas_dir / "window_reflection.png", refl_png)
                    dwm_slices += 1

            # 2. Slice key DWMWindow caption buttons, glows & 125% DPI glyphs for GTK4/GTK3 CSD & tools
            slice_specs = (
                (3, ("caption-btn-left-active-normal.png", "caption-btn-left-active-hover.png", "caption-btn-left-active-pressed.png", "caption-btn-left-active-disabled.png")),
                (4, ("caption-btn-left-inactive-normal.png", "caption-btn-left-inactive-hover.png", "caption-btn-left-inactive-pressed.png", "caption-btn-left-inactive-disabled.png")),
                (5, ("caption-btn-mid-active-normal.png", "caption-btn-mid-active-hover.png", "caption-btn-mid-active-pressed.png", "caption-btn-mid-active-disabled.png")),
                (7, ("caption-btn-close-active-normal.png", "caption-btn-close-active-hover.png", "caption-btn-close-active-pressed.png", "caption-btn-close-active-disabled.png")),
                (8, ("caption-btn-close-inactive-normal.png", "caption-btn-close-inactive-hover.png", "caption-btn-close-inactive-pressed.png", "caption-btn-close-inactive-disabled.png")),
                (9, ("caption-btn-close-lone-active-normal.png", "caption-btn-close-lone-active-hover.png", "caption-btn-close-lone-active-pressed.png", "caption-btn-close-lone-active-disabled.png")),
                (11, ("caption-glow-close.png",)),
                (16, ("caption-glow-minmax.png",)),
                (13, ("glyph-close-125-normal.png", "glyph-close-125-hover.png", "glyph-close-125-pressed.png", "glyph-close-125-disabled.png")),
                (18, ("glyph-help-125-normal.png", "glyph-help-125-hover.png", "glyph-help-125-pressed.png", "glyph-help-125-disabled.png")),
                (22, ("glyph-max-125-normal.png", "glyph-max-125-hover.png", "glyph-max-125-pressed.png", "glyph-max-125-disabled.png")),
                (26, ("glyph-min-125-normal.png", "glyph-min-125-hover.png", "glyph-min-125-pressed.png", "glyph-min-125-disabled.png")),
                (30, ("glyph-restore-125-normal.png", "glyph-restore-125-hover.png", "glyph-restore-125-pressed.png", "glyph-restore-125-disabled.png")),
                (34, ("outer-shadow-active.png", "outer-shadow-inactive.png")),
                (55, ("title-text-glow.png",)),
            )
            for part_id, names in slice_specs:
                pinfo = parser.dwm_parts.get(part_id)
                if not pinfo or "rect" not in pinfo:
                    continue
                x0, y0, x1, y1 = pinfo["rect"]
                cnt = max(1, int(pinfo.get("count", len(names))))
                cw, ch, part_rgba = crop_rgba(rgba, src_w, src_h, x0, y0, x1, y1)
                if cw <= 0 or ch <= 0:
                    continue
                fh = ch // cnt
                if fh <= 0:
                    continue
                for idx, fname in enumerate(names):
                    if idx >= cnt:
                        break
                    fw, fhh, f_rgba = crop_rgba(part_rgba, cw, ch, 0, idx * fh, cw, (idx + 1) * fh)
                    if fw > 0 and fhh > 0:
                        _write_bytes(dwm_dir / fname, encode_rgba_png(fw, fhh, f_rgba))
                        dwm_slices += 1

    # Write machine-readable DWM atlas manifest (all 71 TMT_ATLASRECTs + sizing/content margins!)
    dwm_manifest = {
        "schema_version": "2.0.0",
        "source": "aero.msstyles",
        "atlas": dwm_atlas_info,
        "parts": {
            str(pid): pdata
            for pid, pdata in sorted(parser.dwm_parts.items())
            if "rect" in pdata
        },
        "by_name": {
            pdata["name"]: pdata
            for _pid, pdata in sorted(parser.dwm_parts.items())
            if "rect" in pdata
        },
    }
    dwm_manifest_json = json.dumps(dwm_manifest, ensure_ascii=False, indent=2) + "\n"
    _write_lf(ms_root / "dwm_atlas_manifest.json", dwm_manifest_json)
    _write_lf(atlas_dir / "dwm_atlas_manifest.json", dwm_manifest_json)

    # Extract GTK & Shell control sprite strips
    def _extract_group(
        specs: tuple[tuple[int, int, tuple[int, int, int, int], tuple[str, ...]], ...],
        dst_dir: Path,
    ) -> dict[str, dict[str, Any]]:
        out_map: dict[str, dict[str, Any]] = {}
        for img_id, fcnt, margins, names in specs:
            raw = parser.extract_image_png(img_id)
            if not raw:
                continue
            frames = slice_vertical_strip(raw, fcnt)
            for idx, fname in enumerate(names):
                if idx >= len(frames):
                    break
                fw, fh, fpng = frames[idx]
                _write_bytes(dst_dir / fname, fpng)
                out_map[fname] = {
                    "image_id": img_id,
                    "frame_index": idx,
                    "frame_count": fcnt,
                    "width": fw,
                    "height": fh,
                    "sizing_margins": list(margins),
                }
        return out_map

    gtk_sprites = _extract_group(MSSTYLES_GTK_STRIPS, gtk_dir)
    shell_sprites = _extract_group(MSSTYLES_SHELL_STRIPS, shell_dir)

    # Mirror high-priority shell sprites directly into local-assets/atlas/ for aero7-dwm Scheme I consumption
    for mirror_name in (
        "show-desktop-normal.png",
        "show-desktop-hover.png",
        "show-desktop-pressed.png",
        "tray-chevron-normal.png",
        "tray-chevron-hover.png",
        "tray-chevron-pressed.png",
        "peek-bg.png",
        "peek-card-hover.png",
        "peek-close-normal.png",
        "peek-close-hover.png",
        "peek-close-pressed.png",
        "start-power-main-normal.png",
        "start-power-main-hover.png",
        "start-power-main-pressed.png",
        "start-power-arrow-normal.png",
        "start-power-arrow-hover.png",
        "start-power-arrow-pressed.png",
        "start-avatar-frame.png",
        "alttab-focus.png",
        "alttab-hover.png",
    ):
        src_p = shell_dir / mirror_name
        if src_p.is_file():
            _write_bytes(atlas_dir / mirror_name, src_p.read_bytes())
    # Canonical tray_chevron.png alias requested by aero7-dwm/shell/atlas.rs
    if (shell_dir / "tray-chevron-normal.png").is_file():
        _write_bytes(atlas_dir / "tray_chevron.png", (shell_dir / "tray-chevron-normal.png").read_bytes())

    # Generate dedicated GTK4, GTK3, and GNOME Shell CSS overlays
    gtk4_css = _generate_gtk4_uxtheme_css(gtk_sprites, parser.transitions)
    gtk3_css = _generate_gtk3_uxtheme_css(gtk_sprites, parser.transitions)
    shell_css = _generate_shell_uxtheme_css(shell_sprites)
    _write_lf(ms_root / "gtk4-uxtheme.css", gtk4_css)
    _write_lf(ms_root / "gtk3-uxtheme.css", gtk3_css)
    _write_lf(ms_root / "shell-uxtheme.css", shell_css)

    manifest = {
        "schema_version": "2.0.0",
        "source": str(ms_path.name),
        "dpi_baseline": 120,
        "cmap_class_count": len(parser.classes),
        "dwm_part_count": len(dwm_manifest["parts"]),
        "transitions": parser.transitions,
        "gtk_sprites": gtk_sprites,
        "shell_sprites": shell_sprites,
    }
    _write_lf(ms_root / "msstyles_manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")

    return {
        "found": True,
        "cmap_classes": len(parser.classes),
        "dwm_parts": len(dwm_manifest["parts"]),
        "dwm_slices": dwm_slices,
        "gtk_sprites": len(gtk_sprites),
        "shell_sprites": len(shell_sprites),
        "transitions": len(parser.transitions),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Compile local Win7 aero.msstyles into gitignored local-assets/msstyles/")
    ap.add_argument("--source", type=Path, default=DEFAULT_SOURCE, help="Unpacked Win7 source root")
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT, help="Local gitignored asset output root")
    args = ap.parse_args()
    stats = compile_msstyles(source_dir=args.source, out_dir=args.out)
    print(f"[Aero7-MsStyles] {json.dumps(stats, ensure_ascii=False)}")
    return 0 if stats.get("found") else 1


if __name__ == "__main__":
    raise SystemExit(main())
