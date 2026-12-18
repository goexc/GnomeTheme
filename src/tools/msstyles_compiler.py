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
    # ComboBox (IMAGE/520 7x84, IMAGE/524 editable btn 5x84, IMAGE/522 125% arrow glyph 9x20,
    #           IMAGE/526 outer border 5x20, IMAGE/527 readonly CBS_DROPDOWNLIST 7x84)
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
    (522, 4, (0, 0, 0, 0), (
        "combo-arrow-normal.png",
        "combo-arrow-hover.png",
        "combo-arrow-pressed.png",
        "combo-arrow-disabled.png",
    )),
    (526, 4, (2, 2, 2, 2), (
        "combo-border-normal.png",
        "combo-border-hover.png",
        "combo-border-focused.png",
        "combo-border-disabled.png",
    )),
    (527, 4, (3, 3, 4, 4), (
        "combo-readonly-normal.png",
        "combo-readonly-hover.png",
        "combo-readonly-pressed.png",
        "combo-readonly-disabled.png",
    )),
    # SpinButton up/down plates (IMAGE/742, 734, 8x64, 4 states) & 125% arrow glyphs (IMAGE/744, 736)
    # plus horizontal up/down plates (IMAGE/746, 738) & arrow glyphs (IMAGE/747, 739)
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
    (744, 4, (0, 0, 0, 0), (
        "spin-up-glyph-normal.png",
        "spin-up-glyph-hover.png",
        "spin-up-glyph-pressed.png",
        "spin-up-glyph-disabled.png",
    )),
    (736, 4, (0, 0, 0, 0), (
        "spin-down-glyph-normal.png",
        "spin-down-glyph-hover.png",
        "spin-down-glyph-pressed.png",
        "spin-down-glyph-disabled.png",
    )),
    (746, 4, (2, 2, 2, 2), (
        "spin-uphorz-normal.png",
        "spin-uphorz-hover.png",
        "spin-uphorz-pressed.png",
        "spin-uphorz-disabled.png",
    )),
    (738, 4, (2, 2, 2, 2), (
        "spin-downhorz-normal.png",
        "spin-downhorz-hover.png",
        "spin-downhorz-pressed.png",
        "spin-downhorz-disabled.png",
    )),
    (747, 4, (0, 0, 0, 0), (
        "spin-uphorz-glyph-normal.png",
        "spin-uphorz-glyph-hover.png",
        "spin-uphorz-glyph-pressed.png",
        "spin-uphorz-glyph-disabled.png",
    )),
    (739, 4, (0, 0, 0, 0), (
        "spin-downhorz-glyph-normal.png",
        "spin-downhorz-glyph-hover.png",
        "spin-downhorz-glyph-pressed.png",
        "spin-downhorz-glyph-disabled.png",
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
    # MenuBar & MenuPopup sprites (verified from aero.msstyles Menu p7..p16: IMAGE/972..982)
    (972, 2, (1, 1, 4, 4), (
        "menubar-bg-active.png",
        "menubar-bg-inactive.png",
    )),
    (973, 6, (4, 4, 4, 4), (
        "menubar-item-normal.png",
        "menubar-item-hover.png",
        "menubar-item-pressed.png",
        "menubar-item-disabled.png",
        "menubar-item-disabled-hover.png",
        "menubar-item-disabled-pressed.png",
    )),
    (974, 1, (0, 0, 0, 0), ("menu-popup-bg.png",)),
    (975, 1, (1, 1, 1, 1), ("menu-popup-border.png",)),
    (977, 4, (0, 0, 0, 0), (
        "menu-check-normal.png",
        "menu-check-disabled.png",
        "menu-bullet-normal.png",
        "menu-bullet-disabled.png",
    )),
    (976, 4, (0, 0, 0, 0), (
        "menu-check-96-normal.png",
        "menu-check-96-disabled.png",
        "menu-bullet-96-normal.png",
        "menu-bullet-96-disabled.png",
    )),
    (978, 3, (3, 3, 3, 3), (
        "menu-check-bg-disabled.png",
        "menu-check-bg.png",
        "menu-check-bg-bitmap.png",
    )),
    (979, 1, (0, 2, 0, 0), ("menu-gutter.png",)),
    (980, 4, (3, 3, 3, 3), (
        "menu-item-normal.png",
        "menu-item-hover.png",
        "menu-item-disabled.png",
        "menu-item-disabled-hover.png",
    )),
    (981, 1, (0, 0, 3, 1), ("menu-separator.png",)),
    (982, 2, (0, 0, 0, 0), (
        "menu-submenu-arrow.png",
        "menu-submenu-arrow-disabled.png",
    )),
    # Header & ItemsView::Header (IMAGE/554, 565, 570, 571, 574, 575, 581, 586, 591, 592)
    (574, 2, (2, 0, 4, 4), (
        "header-bg.png",
        "header-bg-hover.png",
    )),
    (554, 12, (2, 3, 4, 4), (
        "header-normal.png",
        "header-hover.png",
        "header-pressed.png",
        "header-sorted.png",
        "header-sorted-hover.png",
        "header-sorted-pressed.png",
    )),
    (571, 2, (0, 0, 0, 0), (
        "header-sort-up.png",
        "header-sort-down.png",
    )),
    (570, 2, (0, 0, 0, 0), (
        "header-sort-up-96.png",
        "header-sort-down-96.png",
    )),
    (565, 2, (3, 4, 4, 4), (
        "header-overflow-normal.png",
        "header-overflow-hover.png",
    )),
    (575, 12, (2, 2, 4, 4), (
        "itemsview-header-normal.png",
        "itemsview-header-hover.png",
        "itemsview-header-pressed.png",
        "itemsview-header-sorted.png",
    )),
    (581, 3, (2, 0, 4, 4), (
        "itemsview-header-filter-normal.png",
        "itemsview-header-filter-hover.png",
        "itemsview-header-filter-pressed.png",
    )),
    (586, 2, (3, 4, 4, 4), (
        "itemsview-header-overflow-normal.png",
        "itemsview-header-overflow-hover.png",
    )),
    (592, 2, (0, 0, 0, 0), (
        "itemsview-sort-up.png",
        "itemsview-sort-down.png",
    )),
    (591, 2, (0, 0, 0, 0), (
        "itemsview-sort-up-96.png",
        "itemsview-sort-down-96.png",
    )),
    # Toolbar buttons, split buttons & 125% dropdown arrow (IMAGE/849, 852, 853, 855)
    (849, 8, (3, 3, 4, 4), (
        "toolbar-btn-normal.png",
        "toolbar-btn-hover.png",
        "toolbar-btn-pressed.png",
        "toolbar-btn-disabled.png",
        "toolbar-btn-checked.png",
        "toolbar-btn-hotchecked.png",
    )),
    (852, 8, (3, 2, 4, 4), (
        "toolbar-split-normal.png",
        "toolbar-split-hover.png",
        "toolbar-split-pressed.png",
        "toolbar-split-disabled.png",
        "toolbar-split-checked.png",
        "toolbar-split-hotchecked.png",
    )),
    (853, 8, (1, 3, 4, 4), (
        "toolbar-splitdrop-normal.png",
        "toolbar-splitdrop-hover.png",
        "toolbar-splitdrop-pressed.png",
        "toolbar-splitdrop-disabled.png",
        "toolbar-splitdrop-checked.png",
        "toolbar-splitdrop-hotchecked.png",
    )),
    (855, 8, (0, 0, 0, 0), (
        "toolbar-drop-arrow-normal.png",
        "toolbar-drop-arrow-hover.png",
        "toolbar-drop-arrow-pressed.png",
        "toolbar-drop-arrow-disabled.png",
    )),
    # GroupBox etched 2px frame (Button:p4, IMAGE/515, 5x6)
    (515, 1, (2, 2, 2, 2), ("groupbox-border.png",)),
    # StatusBar background, pane divider & resize grip (Status:p0/p1/p3, IMAGE/819, 818, 729, 730)
    (819, 1, (1, 1, 2, 1), ("statusbar-bg.png",)),
    (818, 1, (0, 1, 0, 1), ("statusbar-pane.png",)),
    (729, 8, (0, 0, 0, 0), ("statusbar-grip.png",)),
    (730, 8, (0, 0, 0, 0), ("statusbar-grip-125.png",)),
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


def _unpremultiply_rgba_rows(rgba_rows: list[bytes], width: int) -> list[bytes]:
    """Convert Win32 GdiAlphaBlend premultiplied RGBA rows to straight RGBA for PNG/Cairo/GTK."""
    semi = 0
    exceeds = 0
    for row in rgba_rows:
        for off in range(0, width * 4, 4):
            a = row[off + 3]
            if 0 < a < 255:
                semi += 1
                if row[off] > a or row[off + 1] > a or row[off + 2] > a:
                    exceeds += 1
                    break
        if exceeds:
            break
    if semi == 0 or exceeds > 0:
        return rgba_rows

    fixed: list[bytes] = []
    for row in rgba_rows:
        buf = bytearray(row)
        for off in range(0, width * 4, 4):
            a = buf[off + 3]
            if a == 0:
                buf[off] = 0
                buf[off + 1] = 0
                buf[off + 2] = 0
            elif a < 255:
                buf[off] = min(255, (buf[off] * 255 + (a >> 1)) // a)
                buf[off + 1] = min(255, (buf[off + 1] * 255 + (a >> 1)) // a)
                buf[off + 2] = min(255, (buf[off + 2] * 255 + (a >> 1)) // a)
        fixed.append(bytes(buf))
    return fixed


def slice_vertical_strip(
    png_bytes: bytes,
    frame_count: int,
    *,
    unpremultiply: bool = False,
) -> list[tuple[int, int, bytes]]:
    """Slice a vertically stacked PNG sprite strip into `frame_count` equal PNG frames."""
    dec = decode_png_to_rgba(png_bytes)
    if not dec or frame_count <= 0:
        return []
    w, h, rgba = dec
    if unpremultiply:
        rgba = _unpremultiply_rgba_rows(rgba, w)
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
            if res_id != 0:
                payload = b""
                step = 32
            else:
                if dlen > vlen - pos - 32:
                    break
                payload = variant_raw[pos + 32 : pos + 32 + dlen]
                step = 32 + ((dlen + 7) & ~7)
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
                if prop == TMT_ATLASRECT and len(payload) == 16:
                    x0, y0, x1, y1 = struct.unpack("<iiii", payload)
                    rec["rect"] = [x0, y0, x1, y1]
                    rec["width"] = x1 - x0
                    rec["height"] = y1 - y0
                elif prop == TMT_SIZINGMARGINS and len(payload) == 16:
                    rec["sizing_margins"] = list(struct.unpack("<iiii", payload))
                elif prop == TMT_CONTENTMARGINS and len(payload) == 16:
                    rec["content_margins"] = list(struct.unpack("<iiii", payload))
                elif prop == TMT_IMAGECOUNT and len(payload) == 4:
                    rec["count"] = struct.unpack("<i", payload)[0]

            if prop == TMT_TRANSITIONDURATIONS and len(payload) >= 8:
                cnt = struct.unpack_from("<I", payload, 0)[0]
                max_ints = (len(payload) - 4) // 4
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

            if prop in (
                TMT_IMAGEFILE,
                TMT_IMAGEFILE1,
                TMT_IMAGEFILE2,
                TMT_IMAGEFILE3,
                TMT_IMAGEFILE4,
                TMT_IMAGEFILE5,
                TMT_GLYPHIMAGEFILE,
            ) and res_id > 0:
                crec = self.class_images.setdefault(cname, {}).setdefault(f"p{part}_s{state}", {})
                crec[f"prop_{prop}"] = res_id
            elif prop == TMT_SIZINGMARGINS and len(payload) == 16 and cname in self.class_images:
                crec = self.class_images[cname].setdefault(f"p{part}_s{state}", {})
                crec["sizing_margins"] = list(struct.unpack("<iiii", payload))

            pos += step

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
            "button.aero7-msstyles-9slice:not(.flat):not(.titlebutton):not(.minimize):not(.maximize):not(.close):not(.aero7-cap-btn) {",
            "  border: 3px solid transparent;",
            f"  {bimg('btn-normal.png', 3, 3, 3, 3)}",
            "}",
            f"{btn_sel} {{",
            "  border-image: none;",
            "  border: 1px solid #707070;",
            "  border-radius: 3px;",
            "  background-color: transparent;",
            "  background-image:",
            "    linear-gradient(to bottom, rgba(242, 242, 242, 0.22) 0%, rgba(235, 235, 235, 0.22) 47%, rgba(221, 221, 221, 0.22) 50%, rgba(207, 207, 207, 0.22) 100%),",
            '    url("assets/msstyles/btn-normal.png");',
            "  background-repeat: no-repeat;",
            "  background-size: 100% 100%;",
            "  box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.88);",
            f"  {btn_trans_out}",
            "}",
            f"{btn_sel}:hover {{",
            "  border-image: none;",
            "  border-color: #3c7fb1;",
            "  background-image:",
            "    linear-gradient(to bottom, rgba(234, 246, 253, 0.24) 0%, rgba(217, 240, 252, 0.24) 47%, rgba(190, 230, 253, 0.24) 50%, rgba(167, 217, 245, 0.24) 100%),",
            '    url("assets/msstyles/btn-hover.png");',
            "  box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.94), 0 0 5px rgba(60, 214, 250, 0.55);",
            f"  {btn_trans_in}",
            "}",
            f"{btn_sel}:active,",
            f"{btn_sel}:checked {{",
            "  border-image: none;",
            "  border-color: #2c628b;",
            "  background-image:",
            "    linear-gradient(to bottom, rgba(229, 244, 252, 0.26) 0%, rgba(196, 229, 246, 0.26) 47%, rgba(152, 209, 239, 0.26) 50%, rgba(104, 179, 219, 0.26) 100%),",
            '    url("assets/msstyles/btn-pressed.png");',
            "  box-shadow: inset 0 1px 2px rgba(12, 52, 88, 0.30);",
            f"  {btn_trans_press}",
            "}",
            "@keyframes aero7-uxtheme-default-pulse {",
            "  0% {",
            "    border-color: #3c7fb1;",
            "    background-image:",
            "      linear-gradient(to bottom, rgba(242, 242, 242, 0.18) 0%, rgba(235, 235, 235, 0.18) 47%, rgba(221, 221, 221, 0.18) 50%, rgba(207, 207, 207, 0.18) 100%),",
            f'      url("assets/msstyles/{default_base_png}");',
            "    box-shadow: inset 0 0 0 1px #42d1f5, inset 0 1px 0 rgba(255, 255, 255, 0.92), 0 0 2px rgba(60, 214, 250, 0.28);",
            "  }",
            "  50% {",
            "    border-color: #3c7fb1;",
            "    background-image:",
            "      linear-gradient(to bottom, rgba(228, 244, 253, 0.28) 0%, rgba(201, 234, 252, 0.28) 47%, rgba(168, 224, 253, 0.28) 50%, rgba(116, 214, 250, 0.28) 100%),",
            f'      url("assets/msstyles/{default_anim_png}");',
            "    box-shadow: inset 0 0 0 2px #27d2fe, inset 0 1px 0 rgba(255, 255, 255, 0.96), 0 0 6px rgba(39, 210, 254, 0.72);",
            "  }",
            "  100% {",
            "    border-color: #3c7fb1;",
            "    background-image:",
            "      linear-gradient(to bottom, rgba(242, 242, 242, 0.18) 0%, rgba(235, 235, 235, 0.18) 47%, rgba(221, 221, 221, 0.18) 50%, rgba(207, 207, 207, 0.18) 100%),",
            f'      url("assets/msstyles/{default_base_png}");',
            "    box-shadow: inset 0 0 0 1px #42d1f5, inset 0 1px 0 rgba(255, 255, 255, 0.92), 0 0 2px rgba(60, 214, 250, 0.28);",
            "  }",
            "}",
            "button.suggested-action:not(.flat):not(.titlebutton):not(.minimize):not(.maximize):not(.close):not(.aero7-cap-btn):not(:disabled):not(:backdrop),",
            "button.default:not(.flat):not(.titlebutton):not(.minimize):not(.maximize):not(.close):not(.aero7-cap-btn):not(:disabled):not(:backdrop) {",
            "  border-image: none;",
            "  border: 1px solid #3c7fb1;",
            "  border-radius: 3px;",
            "  color: #000000;",
            "  background-size: 100% 100%;",
            "  animation: aero7-uxtheme-default-pulse 2000ms ease-in-out infinite;",
            "}",
            "button.suggested-action:not(.flat):not(.titlebutton):not(.minimize):not(.maximize):not(.close):not(.aero7-cap-btn):hover,",
            "button.suggested-action:not(.flat):not(.titlebutton):not(.minimize):not(.maximize):not(.close):not(.aero7-cap-btn):active,",
            "button.suggested-action:not(.flat):not(.titlebutton):not(.minimize):not(.maximize):not(.close):not(.aero7-cap-btn):backdrop,",
            "button.default:not(.flat):not(.titlebutton):not(.minimize):not(.maximize):not(.close):not(.aero7-cap-btn):hover,",
            "button.default:not(.flat):not(.titlebutton):not(.minimize):not(.maximize):not(.close):not(.aero7-cap-btn):active,",
            "button.default:not(.flat):not(.titlebutton):not(.minimize):not(.maximize):not(.close):not(.aero7-cap-btn):backdrop {",
            "  animation: none;",
            "}",
        ])
        if has("btn-disabled.png"):
            lines.extend([
                f"{btn_sel}:disabled {{",
                "  border-image: none;",
                "  border-color: #adb2b5;",
                "  background-image:",
                "    linear-gradient(to bottom, rgba(244, 244, 244, 0.20) 0%, rgba(244, 244, 244, 0.20) 100%),",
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

    # 11. Menu (MenuPopup + MenuBar, IMAGE/972..982)
    if (
        has("menu-gutter.png")
        or has("menu-item-hover.png")
        or has("menu-separator.png")
        or has("menu-check-bg.png")
        or has("menu-submenu-arrow.png")
        or has("menubar-bg-active.png")
        or has("menubar-item-hover.png")
    ):
        lines.append("/* 11. Win7 aero.msstyles Menu (MenuPopup & MenuBar, IMAGE/972..982) */")
        if has("menu-gutter.png"):
            lines.extend([
                "popover.menu > contents,",
                "popover.aero7-win32-menu > contents {",
                "  background-color: #f0f0f0;",
                '  background-image: url("assets/msstyles/menu-gutter.png");',
                "  background-repeat: repeat-y;",
                "  background-position: 28px 0;",
                "  background-size: 3px 100%;",
                "}",
            ])
        if has("menu-item-hover.png"):
            lines.extend([
                "popover.menu modelbutton,",
                "popover.aero7-win32-menu button.aero7-win32-menu-row,",
                f"popover.aero7-win32-menu {btn_sel}.aero7-win32-menu-row {{",
                "  border: 3px solid transparent;",
                "  border-image: none;",
                "}",
                "popover.menu modelbutton:hover,",
                "popover.aero7-win32-menu button.aero7-win32-menu-row:hover,",
                f"popover.aero7-win32-menu {btn_sel}.aero7-win32-menu-row:hover,",
                "popover.aero7-win32-menu button.aero7-win32-menu-row.submenu-open,",
                f"popover.aero7-win32-menu {btn_sel}.aero7-win32-menu-row.submenu-open {{",
                "  border: 3px solid transparent;",
                "  background-color: transparent;",
                "  background-image: none;",
                "  box-shadow: none;",
                f"  {bimg('menu-item-hover.png', 3, 3, 3, 3)}",
                "  color: #0d1c2c;",
                "}",
            ])
            if has("menu-item-disabled-hover.png"):
                lines.extend([
                    "popover.menu modelbutton:disabled:hover {",
                    "  border: 3px solid transparent;",
                    "  background-color: transparent;",
                    "  background-image: none;",
                    f"  {bimg('menu-item-disabled-hover.png', 3, 3, 3, 3)}",
                    "}",
                ])
        if has("menu-separator.png"):
            lines.extend([
                "popover.menu separator,",
                "popover.aero7-win32-menu separator {",
                "  min-height: 6px;",
                "  border: none;",
                "  background-color: transparent;",
                "  box-shadow: none;",
                '  background-image: url("assets/msstyles/menu-separator.png");',
                "  background-repeat: repeat-x;",
                "  background-position: left center;",
                "  background-size: 100% 6px;",
                "}",
            ])
        if has("menu-check-bg.png"):
            lines.extend([
                "popover.menu modelbutton > check:checked,",
                "popover.menu modelbutton > radio:checked {",
                "  min-width: 18px; min-height: 18px;",
                "  border: 3px solid transparent;",
                "  border-radius: 2px;",
                "  background-color: transparent;",
                "  box-shadow: none;",
                f"  {bimg('menu-check-bg.png', 3, 3, 3, 3)}",
                "}",
            ])
            if has("menu-check-normal.png"):
                lines.extend([
                    "popover.menu modelbutton > check:checked {",
                    "  -gtk-icon-source: none;",
                    '  background-image: url("assets/msstyles/menu-check-normal.png");',
                    "  background-repeat: no-repeat; background-position: center; background-size: 16px 16px;",
                    "}",
                ])
            if has("menu-bullet-normal.png"):
                lines.extend([
                    "popover.menu modelbutton > radio:checked {",
                    "  -gtk-icon-source: none;",
                    '  background-image: url("assets/msstyles/menu-bullet-normal.png");',
                    "  background-repeat: no-repeat; background-position: center; background-size: 16px 16px;",
                    "}",
                ])
        if has("menu-submenu-arrow.png"):
            lines.extend([
                "popover.menu modelbutton > arrow.right {",
                "  min-width: 9px; min-height: 9px;",
                "  -gtk-icon-source: none;",
                "  color: transparent;",
                '  background-image: url("assets/msstyles/menu-submenu-arrow.png");',
                "  background-repeat: no-repeat; background-position: center; background-size: 9px 9px;",
                "}",
            ])
            if has("menu-submenu-arrow-disabled.png"):
                lines.extend([
                    "popover.menu modelbutton:disabled > arrow.right {",
                    '  background-image: url("assets/msstyles/menu-submenu-arrow-disabled.png");',
                    "}",
                ])
        if has("menubar-bg-active.png"):
            lines.extend([
                "menubar {",
                "  background-color: #e9edf6;",
                '  background-image: url("assets/msstyles/menubar-bg-active.png");',
                "  background-repeat: repeat-x;",
                "  background-size: 100% 100%;",
                "  border-bottom: 1px solid #b6bcc6;",
                "}",
            ])
            if has("menubar-bg-inactive.png"):
                lines.extend([
                    "menubar:backdrop {",
                    '  background-image: url("assets/msstyles/menubar-bg-inactive.png");',
                    "}",
                ])
        if has("menubar-item-hover.png"):
            lines.extend([
                "menubar > item {",
                "  border: 3px solid transparent;",
                "  border-image: none;",
                "  background-color: transparent;",
                "  background-image: none;",
                "  padding: 1px 7px;",
                "}",
                "menubar > item:hover {",
                "  border: 3px solid transparent;",
                "  background-color: transparent;",
                "  background-image: linear-gradient(to bottom, rgba(242, 249, 255, 0.45) 0%, rgba(206, 232, 252, 0.35) 100%);",
                f"  {bimg('menubar-item-hover.png', 4, 4, 4, 4)}",
                "}",
            ])
            if has("menubar-item-pressed.png"):
                lines.extend([
                    "menubar > item:active,",
                    "menubar > item:selected {",
                    "  border: 3px solid transparent;",
                    "  background-color: transparent;",
                    "  background-image: linear-gradient(to bottom, rgba(204, 232, 255, 0.48) 0%, rgba(154, 208, 248, 0.42) 100%);",
                    f"  {bimg('menubar-item-pressed.png', 4, 4, 4, 4)}",
                    "}",
                ])
        lines.append("")

    # 12. Header & ItemsView::Header (IMAGE/554, 571, 574)
    if has("header-normal.png"):
        lines.extend([
            "/* 12. Win7 aero.msstyles ColumnView Header (IMAGE/554 & 571) */",
            "columnview > header > button,",
            f"columnview > header > {btn_sel} {{",
            "  border: 3px solid transparent;",
            "  border-radius: 0;",
            "  background-color: transparent;",
            "  background-image: none;",
            "  box-shadow: none;",
            f"  {bimg('header-normal.png', 2, 3, 4, 4)}",
            "}",
        ])
        if has("header-hover.png"):
            lines.extend([
                "columnview > header > button:hover,",
                f"columnview > header > {btn_sel}:hover {{",
                f"  {bimg('header-hover.png', 2, 3, 4, 4)}",
                "}",
            ])
        if has("header-pressed.png"):
            lines.extend([
                "columnview > header > button:active,",
                f"columnview > header > {btn_sel}:active {{",
                f"  {bimg('header-pressed.png', 2, 3, 4, 4)}",
                "}",
            ])
        if has("header-sorted.png"):
            lines.extend([
                "columnview > header > button.sorted,",
                f"columnview > header > {btn_sel}.sorted,",
                "columnview > header > button:checked,",
                f"columnview > header > {btn_sel}:checked {{",
                f"  {bimg('header-sorted.png', 2, 3, 4, 4)}",
                "}",
            ])
            if has("header-sorted-hover.png"):
                lines.extend([
                    "columnview > header > button.sorted:hover,",
                    f"columnview > header > {btn_sel}.sorted:hover {{",
                    f"  {bimg('header-sorted-hover.png', 2, 3, 4, 4)}",
                    "}",
                ])
            if has("header-sorted-pressed.png"):
                lines.extend([
                    "columnview > header > button.sorted:active,",
                    f"columnview > header > {btn_sel}.sorted:active {{",
                    f"  {bimg('header-sorted-pressed.png', 2, 3, 4, 4)}",
                    "}",
                ])
        if has("header-sort-up.png") and has("header-sort-down.png"):
            lines.extend([
                "columnview > header > button sort-indicator.ascending {",
                "  min-width: 16px; min-height: 6px;",
                "  -gtk-icon-source: none;",
                "  color: transparent;",
                '  background-image: url("assets/msstyles/header-sort-up.png");',
                "  background-repeat: no-repeat; background-position: center; background-size: 16px 6px;",
                "}",
                "columnview > header > button sort-indicator.descending {",
                "  min-width: 16px; min-height: 6px;",
                "  -gtk-icon-source: none;",
                "  color: transparent;",
                '  background-image: url("assets/msstyles/header-sort-down.png");',
                "  background-repeat: no-repeat; background-position: center; background-size: 16px 6px;",
                "}",
            ])
        lines.append("")

    # 13. ItemsView::ListView Selection Pills (IMAGE/629..632)
    # Keep border-width invariant (1px) across normal/hover/selected states so border-image
    # paints crisp 3px corners inward WITHOUT changing layout box width/height or triggering
    # homogeneous FlowBox/GridView reflow on hover!
    if has("listview-hover.png") or has("listview-selected.png"):
        lines.append("/* 13. Win7 aero.msstyles ItemsView::ListView Selections (IMAGE/629..632) */")
        lines.extend([
            "listview > row,",
            "gridview > child,",
            "flowboxchild,",
            "listbox > row {",
            "  border: 1px solid transparent;",
            "  border-image: none;",
            "}",
        ])
        if has("listview-hover.png"):
            lines.extend([
                "listview > row:hover,",
                "gridview > child:hover,",
                "flowboxchild:hover,",
                "listbox > row:hover {",
                "  border: 1px solid transparent;",
                "  background-color: transparent;",
                "  background-image: none;",
                "  box-shadow: none;",
                f"  {bimg('listview-hover.png', 3, 3, 3, 3)}",
                "}",
            ])
        if has("listview-selected.png"):
            lines.extend([
                "listview > row:selected,",
                "gridview > child:selected,",
                "flowboxchild:selected,",
                "listbox > row:selected {",
                "  border: 1px solid transparent;",
                "  background-color: transparent;",
                "  background-image: none;",
                "  box-shadow: none;",
                "  color: #0d1c2c;",
                f"  {bimg('listview-selected.png', 3, 3, 3, 3)}",
                "}",
            ])
        if has("listview-hot-selected.png"):
            lines.extend([
                "listview > row:selected:hover,",
                "gridview > child:selected:hover,",
                "flowboxchild:selected:hover,",
                "listbox > row:selected:hover {",
                "  border: 1px solid transparent;",
                "  background-color: transparent;",
                "  background-image: none;",
                "  box-shadow: none;",
                "  color: #0d1c2c;",
                f"  {bimg('listview-hot-selected.png', 3, 3, 3, 3)}",
                "}",
            ])
        if has("listview-selected-unfocused.png"):
            lines.extend([
                "listview > row:selected:backdrop,",
                "gridview > child:selected:backdrop,",
                "flowboxchild:selected:backdrop,",
                "listbox > row:selected:backdrop {",
                "  border: 1px solid transparent;",
                "  background-color: transparent;",
                "  background-image: none;",
                "  box-shadow: none;",
                "  color: #1e1e1e;",
                f"  {bimg('listview-selected-unfocused.png', 3, 3, 3, 3)}",
                "}",
            ])
        # Preserve Win32 CBS_DROPDOWNLIST solid #3399ff selection inside GtkDropDown popovers
        lines.extend([
            "dropdown > popover listview > row {",
            "  border: none;",
            "  border-image: none;",
            "}",
            "dropdown > popover listview > row:hover,",
            "dropdown > popover listview > row:selected,",
            "dropdown > popover listview > row:selected:hover {",
            "  border: none;",
            "  border-image: none;",
            "  background-color: #3399ff;",
            "  background-image: none;",
            "  color: #ffffff;",
            "}",
            "",
        ])

    # 14. SpinButton Plates & Triangle Arrow Glyphs (IMAGE/742, 734, 744, 736)
    if has("spin-up-normal.png") and has("spin-down-normal.png"):
        lines.append("/* 14. Win7 aero.msstyles SpinButton Plates & Arrow Glyphs (IMAGE/742, 734, 744, 736) */")
        has_spin_glyphs = has("spin-up-glyph-normal.png") and has("spin-down-glyph-normal.png")
        if has_spin_glyphs:
            lines.extend([
                "spinbutton > button.up > image,",
                "spinbutton > button.down > image,",
                "spinbutton.vertical > button.up > image,",
                "spinbutton.vertical > button.down > image {",
                "  -gtk-icon-source: none;",
                "  color: transparent;",
                "  opacity: 0;",
                "}",
            ])

        def _spin_bg(direction: str, state: str, fallback_plate: str) -> str:
            plate = f"spin-{direction}-{state}.png"
            if not has(plate):
                plate = fallback_plate
            if has_spin_glyphs:
                glyph = f"spin-{direction}-glyph-{state}.png"
                if not has(glyph):
                    glyph = f"spin-{direction}-glyph-normal.png"
                return f'  background-image: url("assets/msstyles/{glyph}"), url("assets/msstyles/{plate}");'
            return f'  background-image: url("assets/msstyles/{plate}");'

        bg_size = "7px 5px, 100% 100%" if has_spin_glyphs else "100% 100%"
        bg_pos = "center, center" if has_spin_glyphs else "center"
        bg_rep = "no-repeat, no-repeat" if has_spin_glyphs else "no-repeat"
        lines.extend([
            "spinbutton > button.up,",
            f"spinbutton > {btn_sel}.up,",
            "spinbutton > button.down,",
            f"spinbutton > {btn_sel}.down,",
            "spinbutton.vertical > button.up,",
            f"spinbutton.vertical > {btn_sel}.up,",
            "spinbutton.vertical > button.down,",
            f"spinbutton.vertical > {btn_sel}.down {{",
            "  border-image: none;",
            "  border: none;",
            "  border-radius: 0;",
            "  background-color: transparent;",
            f"  background-repeat: {bg_rep};",
            f"  background-position: {bg_pos};",
            f"  background-size: {bg_size};",
            "  box-shadow: none;",
            f"  {btn_trans_out}",
            "}",
            "spinbutton > button.up,",
            f"spinbutton > {btn_sel}.up,",
            "spinbutton.vertical > button.up,",
            f"spinbutton.vertical > {btn_sel}.up {{",
            _spin_bg("up", "normal", "spin-up-normal.png"),
            "}",
            "spinbutton > button.up:hover,",
            f"spinbutton > {btn_sel}.up:hover,",
            "spinbutton.vertical > button.up:hover,",
            f"spinbutton.vertical > {btn_sel}.up:hover {{",
            _spin_bg("up", "hover", "spin-up-normal.png"),
            f"  {btn_trans_in}",
            "}",
            "spinbutton > button.up:active,",
            f"spinbutton > {btn_sel}.up:active,",
            "spinbutton.vertical > button.up:active,",
            f"spinbutton.vertical > {btn_sel}.up:active {{",
            _spin_bg("up", "pressed", "spin-up-normal.png"),
            f"  {btn_trans_press}",
            "}",
            "spinbutton > button.up:disabled,",
            f"spinbutton > {btn_sel}.up:disabled,",
            "spinbutton.vertical > button.up:disabled,",
            f"spinbutton.vertical > {btn_sel}.up:disabled {{",
            _spin_bg("up", "disabled", "spin-up-normal.png"),
            "}",
            "spinbutton > button.down,",
            f"spinbutton > {btn_sel}.down,",
            "spinbutton.vertical > button.down,",
            f"spinbutton.vertical > {btn_sel}.down {{",
            _spin_bg("down", "normal", "spin-down-normal.png"),
            "}",
            "spinbutton > button.down:hover,",
            f"spinbutton > {btn_sel}.down:hover,",
            "spinbutton.vertical > button.down:hover,",
            f"spinbutton.vertical > {btn_sel}.down:hover {{",
            _spin_bg("down", "hover", "spin-down-normal.png"),
            f"  {btn_trans_in}",
            "}",
            "spinbutton > button.down:active,",
            f"spinbutton > {btn_sel}.down:active,",
            "spinbutton.vertical > button.down:active,",
            f"spinbutton.vertical > {btn_sel}.down:active {{",
            _spin_bg("down", "pressed", "spin-down-normal.png"),
            f"  {btn_trans_press}",
            "}",
            "spinbutton > button.down:disabled,",
            f"spinbutton > {btn_sel}.down:disabled,",
            "spinbutton.vertical > button.down:disabled,",
            f"spinbutton.vertical > {btn_sel}.down:disabled {{",
            _spin_bg("down", "disabled", "spin-down-normal.png"),
            "}",
            "",
        ])

    # 15. ComboBox & DropDown (IMAGE/520, 524, 522, 526 + CBS_DROPDOWNLIST #3399ff focus)
    if has("combo-normal.png"):
        lines.extend([
            "/* 15. Win7 aero.msstyles ComboBox / DropDown (IMAGE/520, 524, 522, 526) */",
            "dropdown > button,",
            f"dropdown > {btn_sel},",
            "combobox > box > button.combo,",
            f"combobox > box > {btn_sel}.combo {{",
            "  border: 3px solid transparent;",
            "  border-radius: 3px;",
            "  background-color: transparent;",
            "  background-image: none;",
            "  box-shadow: none;",
            f"  {bimg('combo-normal.png', 3, 3, 3, 3)}",
            "}",
        ])
        if has("combo-hover.png"):
            lines.extend([
                "dropdown > button:hover,",
                f"dropdown > {btn_sel}:hover,",
                "combobox > box > button.combo:hover,",
                f"combobox > box > {btn_sel}.combo:hover {{",
                f"  {bimg('combo-hover.png', 3, 3, 3, 3)}",
                "}",
            ])
        if has("combo-pressed.png"):
            lines.extend([
                "dropdown > button:active,",
                f"dropdown > {btn_sel}:active,",
                "dropdown > button:checked,",
                f"dropdown > {btn_sel}:checked,",
                "combobox > box > button.combo:active,",
                f"combobox > box > {btn_sel}.combo:active,",
                "combobox > box > button.combo:checked,",
                f"combobox > box > {btn_sel}.combo:checked {{",
                f"  {bimg('combo-pressed.png', 3, 3, 3, 3)}",
                "}",
            ])
        if has("combo-disabled.png"):
            lines.extend([
                "dropdown > button:disabled,",
                f"dropdown > {btn_sel}:disabled,",
                "combobox > box > button.combo:disabled,",
                f"combobox > box > {btn_sel}.combo:disabled {{",
                f"  {bimg('combo-disabled.png', 3, 3, 3, 3)}",
                "}",
            ])
        # Authentic Win7 CBS_DROPDOWNLIST focused interior #3399ff highlight plate
        lines.extend([
            "dropdown > button:focus > box > stack,",
            "dropdown > button:focus-visible > box > stack,",
            "combobox:not(.linked) > box > button.combo:focus > cellview {",
            "  background-color: #3399ff;",
            "  color: #ffffff;",
            "  border-radius: 0;",
            "}",
            "dropdown > button:focus > box > stack label,",
            "dropdown > button:focus-visible > box > stack label {",
            "  color: #ffffff;",
            "}",
        ])
        if has("combo-btn-normal.png"):
            lines.extend([
                "combobox.linked > box > button.combo,",
                f"combobox.linked > box > {btn_sel}.combo,",
                "combobox.linked > button.combo,",
                f"combobox.linked > {btn_sel}.combo {{",
                "  border: 2px solid transparent;",
                "  border-radius: 0 2px 2px 0;",
                "  background-color: transparent;",
                "  background-image: none;",
                "  box-shadow: none;",
                f"  {bimg('combo-btn-normal.png', 2, 2, 2, 2)}",
                "}",
            ])
            if has("combo-btn-hover.png"):
                lines.extend([
                    "combobox.linked > box > button.combo:hover,",
                    f"combobox.linked > box > {btn_sel}.combo:hover,",
                    "combobox.linked > button.combo:hover,",
                    f"combobox.linked > {btn_sel}.combo:hover {{",
                    f"  {bimg('combo-btn-hover.png', 2, 2, 2, 2)}",
                    "}",
                ])
            if has("combo-btn-pressed.png"):
                lines.extend([
                    "combobox.linked > box > button.combo:active,",
                    f"combobox.linked > box > {btn_sel}.combo:active,",
                    "combobox.linked > box > button.combo:checked,",
                    f"combobox.linked > box > {btn_sel}.combo:checked,",
                    "combobox.linked > button.combo:active,",
                    f"combobox.linked > {btn_sel}.combo:active,",
                    "combobox.linked > button.combo:checked,",
                    f"combobox.linked > {btn_sel}.combo:checked {{",
                    f"  {bimg('combo-btn-pressed.png', 2, 2, 2, 2)}",
                    "}",
                ])
            if has("combo-btn-disabled.png"):
                lines.extend([
                    "combobox.linked > box > button.combo:disabled,",
                    f"combobox.linked > box > {btn_sel}.combo:disabled,",
                    "combobox.linked > button.combo:disabled,",
                    f"combobox.linked > {btn_sel}.combo:disabled {{",
                    f"  {bimg('combo-btn-disabled.png', 2, 2, 2, 2)}",
                    "}",
                ])
        if has("combo-arrow-normal.png"):
            lines.extend([
                "dropdown > button arrow,",
                "combobox > box > button.combo arrow,",
                "combobox.linked > button.combo arrow {",
                "  min-width: 9px; min-height: 5px;",
                "  -gtk-icon-source: none;",
                "  color: transparent;",
                '  background-image: url("assets/msstyles/combo-arrow-normal.png");',
                "  background-repeat: no-repeat; background-position: center; background-size: 9px 5px;",
                "}",
            ])
            if has("combo-arrow-hover.png"):
                lines.extend([
                    "dropdown > button:hover arrow,",
                    "combobox > box > button.combo:hover arrow,",
                    "combobox.linked > button.combo:hover arrow {",
                    '  background-image: url("assets/msstyles/combo-arrow-hover.png");',
                    "}",
                ])
            if has("combo-arrow-pressed.png"):
                lines.extend([
                    "dropdown > button:active arrow,",
                    "combobox > box > button.combo:active arrow,",
                    "combobox.linked > button.combo:active arrow {",
                    '  background-image: url("assets/msstyles/combo-arrow-pressed.png");',
                    "}",
                ])
            if has("combo-arrow-disabled.png"):
                lines.extend([
                    "dropdown > button:disabled arrow,",
                    "combobox > box > button.combo:disabled arrow,",
                    "combobox.linked > button.combo:disabled arrow {",
                    '  background-image: url("assets/msstyles/combo-arrow-disabled.png");',
                    "}",
                ])
        lines.append("")

    # 16. Toolbar Borderless Glass Pills (IMAGE/849, 852, 853, 855)
    if has("toolbar-btn-hover.png"):
        tb_btn_a = ".toolbar button:not(.minimize):not(.maximize):not(.close):not(.aero7-cap-btn)"
        tb_btn_b = f".toolbar {btn_sel}"
        tb_mbtn_a = ".toolbar menubutton > button:not(.minimize):not(.maximize):not(.close):not(.aero7-cap-btn)"
        tb_mbtn_b = f".toolbar menubutton > {btn_sel}"
        lines.extend([
            "/* 16. Win7 aero.msstyles Toolbar Borderless Glass Pills (IMAGE/849, 852, 853) */",
            f"{tb_btn_a},",
            f"{tb_btn_b},",
            f"{tb_mbtn_a},",
            f"{tb_mbtn_b} {{",
            "  border: 3px solid transparent;",
            "  border-image: none;",
            "  background-color: transparent;",
            "  background-image: none;",
            "  box-shadow: none;",
            "}",
            f"{tb_btn_a}:hover,",
            f"{tb_btn_b}:hover,",
            f"{tb_mbtn_a}:hover,",
            f"{tb_mbtn_b}:hover {{",
            "  border: 3px solid transparent;",
            "  background-color: transparent;",
            "  background-image: linear-gradient(to bottom, rgba(242, 249, 255, 0.50) 0%, rgba(206, 232, 252, 0.40) 100%);",
            f"  {bimg('toolbar-btn-hover.png', 3, 3, 4, 4)}",
            "}",
        ])
        if has("toolbar-btn-pressed.png"):
            lines.extend([
                f"{tb_btn_a}:active,",
                f"{tb_btn_b}:active,",
                f"{tb_mbtn_a}:active,",
                f"{tb_mbtn_b}:active {{",
                "  border: 3px solid transparent;",
                "  background-color: transparent;",
                "  background-image: linear-gradient(to bottom, rgba(204, 232, 255, 0.52) 0%, rgba(154, 208, 248, 0.44) 100%);",
                f"  {bimg('toolbar-btn-pressed.png', 3, 3, 4, 4)}",
                "}",
            ])
        if has("toolbar-btn-checked.png"):
            lines.extend([
                f"{tb_btn_a}:checked,",
                f"{tb_btn_b}:checked,",
                f"{tb_mbtn_a}:checked,",
                f"{tb_mbtn_b}:checked {{",
                "  border: 3px solid transparent;",
                "  background-color: transparent;",
                "  background-image: linear-gradient(to bottom, rgba(204, 232, 255, 0.48) 0%, rgba(164, 214, 250, 0.42) 100%);",
                f"  {bimg('toolbar-btn-checked.png', 3, 3, 4, 4)}",
                "}",
            ])
        if has("toolbar-btn-hotchecked.png"):
            lines.extend([
                f"{tb_btn_a}:checked:hover,",
                f"{tb_btn_b}:checked:hover,",
                f"{tb_mbtn_a}:checked:hover,",
                f"{tb_mbtn_b}:checked:hover {{",
                "  border: 3px solid transparent;",
                "  background-color: transparent;",
                "  background-image: linear-gradient(to bottom, rgba(220, 240, 255, 0.56) 0%, rgba(172, 218, 252, 0.48) 100%);",
                f"  {bimg('toolbar-btn-hotchecked.png', 3, 3, 4, 4)}",
                "}",
            ])
        lines.extend([
            f"{tb_btn_a}:disabled,",
            f"{tb_btn_b}:disabled,",
            f"{tb_mbtn_a}:disabled,",
            f"{tb_mbtn_b}:disabled {{",
            "  border-image: none;",
            "  background-color: transparent;",
            "  background-image: none;",
            "  box-shadow: none;",
            "  opacity: 0.55;",
            "}",
        ])
        if has("toolbar-drop-arrow-normal.png"):
            lines.extend([
                ".toolbar menubutton > button arrow {",
                "  min-width: 9px; min-height: 5px;",
                "  -gtk-icon-source: none;",
                "  color: transparent;",
                '  background-image: url("assets/msstyles/toolbar-drop-arrow-normal.png");',
                "  background-repeat: no-repeat; background-position: center; background-size: 9px 5px;",
                "}",
            ])
        lines.append("")

    # 17. GroupBox Etched 9-Slice Border (Button:p4, IMAGE/515 — GTK4 targets `frame` directly)
    if has("groupbox-border.png"):
        lines.extend([
            "/* 17. Win7 aero.msstyles GroupBox 2px Etched Frame (Button:p4, IMAGE/515) */",
            "frame:not(.flat):not(.aero7-no-border),",
            "frame.aero7-propsheet-groupbox {",
            "  border: 2px solid transparent;",
            "  border-radius: 4px;",
            "  background-color: transparent;",
            "  background-image: none;",
            "  box-shadow: none;",
            '  border-image: url("assets/msstyles/groupbox-border.png") 2 2 2 2 / 2px 2px 2px 2px stretch;',
            "}",
            "",
        ])

    # 18. StatusBar Grip & Surface (Status:p0/p3, IMAGE/819 & 729)
    if has("statusbar-grip.png"):
        lines.append("/* 18. Win7 aero.msstyles StatusBar Grip (Status:p3, IMAGE/729) */")
        if has("statusbar-bg.png"):
            lines.extend([
                "statusbar {",
                "  min-height: 22px;",
                "  padding: 2px 20px 2px 8px;",
                "  border-top: 1px solid #d7d7d7;",
                "  background-color: #f0f0f0;",
                '  background-image: url("assets/msstyles/statusbar-grip.png"), url("assets/msstyles/statusbar-bg.png");',
                "  background-repeat: no-repeat, repeat-x;",
                "  background-position: right bottom, left top;",
                "  background-size: 16px 16px, 100% 100%;",
                "  color: #1e1e1e;",
                "  font-size: 9pt;",
                "}",
            ])
        else:
            lines.extend([
                "statusbar {",
                "  min-height: 22px;",
                "  padding: 2px 20px 2px 8px;",
                "  border-top: 1px solid #d7d7d7;",
                "  background-color: #f0f0f0;",
                '  background-image: url("assets/msstyles/statusbar-grip.png");',
                "  background-repeat: no-repeat;",
                "  background-position: right bottom;",
                "  background-size: 16px 16px;",
                "  color: #1e1e1e;",
                "  font-size: 9pt;",
                "}",
            ])
        lines.append("")

    # Preserve transparent headerbar glass cutout for Mutter windowGlass.js
    lines.extend([
        "/* 19. Preserve Aero7 Headerbar Glass Cutout */",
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
            "    linear-gradient(to bottom, rgba(242, 242, 242, 0.22) 0%, rgba(235, 235, 235, 0.22) 47%, rgba(221, 221, 221, 0.22) 50%, rgba(207, 207, 207, 0.22) 100%),",
            '    url("assets/msstyles/btn-normal.png");',
            "  background-repeat: no-repeat;",
            "  background-size: 100% 100%;",
            "  box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.88);",
            f"  {btn_trans_out}",
            "}",
            f"{btn_sel}:hover, combobox > box > button.combo:hover {{",
            "  border-image: none;",
            "  border-color: #3c7fb1;",
            "  background-image:",
            "    linear-gradient(to bottom, rgba(234, 246, 253, 0.24) 0%, rgba(217, 240, 252, 0.24) 47%, rgba(190, 230, 253, 0.24) 50%, rgba(167, 217, 245, 0.24) 100%),",
            '    url("assets/msstyles/btn-hover.png");',
            "  box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.94), 0 0 5px rgba(60, 214, 250, 0.55);",
            f"  {btn_trans_in}",
            "}",
            f"{btn_sel}:active, {btn_sel}:checked, combobox > box > button.combo:active, combobox > box > button.combo:checked {{",
            "  border-image: none;",
            "  border-color: #2c628b;",
            "  background-image:",
            "    linear-gradient(to bottom, rgba(229, 244, 252, 0.26) 0%, rgba(196, 229, 246, 0.26) 47%, rgba(152, 209, 239, 0.26) 50%, rgba(104, 179, 219, 0.26) 100%),",
            '    url("assets/msstyles/btn-pressed.png");',
            "  box-shadow: inset 0 1px 2px rgba(12, 52, 88, 0.30);",
            f"  {btn_trans_press}",
            "}",
            "@keyframes aero7-uxtheme-default-pulse {",
            "  0% {",
            "    border-color: #3c7fb1;",
            "    background-image:",
            "      linear-gradient(to bottom, rgba(242, 242, 242, 0.18) 0%, rgba(235, 235, 235, 0.18) 47%, rgba(221, 221, 221, 0.18) 50%, rgba(207, 207, 207, 0.18) 100%),",
            f'      url("assets/msstyles/{default_base_png}");',
            "    box-shadow: inset 0 0 0 1px #42d1f5, inset 0 1px 0 rgba(255, 255, 255, 0.92), 0 0 2px rgba(60, 214, 250, 0.28);",
            "  }",
            "  50% {",
            "    border-color: #3c7fb1;",
            "    background-image:",
            "      linear-gradient(to bottom, rgba(228, 244, 253, 0.28) 0%, rgba(201, 234, 252, 0.28) 47%, rgba(168, 224, 253, 0.28) 50%, rgba(116, 214, 250, 0.28) 100%),",
            f'      url("assets/msstyles/{default_anim_png}");',
            "    box-shadow: inset 0 0 0 2px #27d2fe, inset 0 1px 0 rgba(255, 255, 255, 0.96), 0 0 6px rgba(39, 210, 254, 0.72);",
            "  }",
            "  100% {",
            "    border-color: #3c7fb1;",
            "    background-image:",
            "      linear-gradient(to bottom, rgba(242, 242, 242, 0.18) 0%, rgba(235, 235, 235, 0.18) 47%, rgba(221, 221, 221, 0.18) 50%, rgba(207, 207, 207, 0.18) 100%),",
            f'      url("assets/msstyles/{default_base_png}");',
            "    box-shadow: inset 0 0 0 1px #42d1f5, inset 0 1px 0 rgba(255, 255, 255, 0.92), 0 0 2px rgba(60, 214, 250, 0.28);",
            "  }",
            "}",
            "button.suggested-action:not(.flat):not(.titlebutton):not(.minimize):not(.maximize):not(.close):not(:disabled):not(:backdrop),",
            "button.default:not(.flat):not(.titlebutton):not(.minimize):not(.maximize):not(.close):not(:disabled):not(:backdrop) {",
            "  border-image: none;",
            "  border: 1px solid #3c7fb1;",
            "  border-radius: 3px;",
            "  color: #000000;",
            "  background-size: 100% 100%;",
            "  animation: aero7-uxtheme-default-pulse 2000ms ease-in-out infinite;",
            "}",
            "button.suggested-action:not(.flat):not(.titlebutton):not(.minimize):not(.maximize):not(.close):hover,",
            "button.suggested-action:not(.flat):not(.titlebutton):not(.minimize):not(.maximize):not(.close):active,",
            "button.suggested-action:not(.flat):not(.titlebutton):not(.minimize):not(.maximize):not(.close):backdrop,",
            "button.default:not(.flat):not(.titlebutton):not(.minimize):not(.maximize):not(.close):hover,",
            "button.default:not(.flat):not(.titlebutton):not(.minimize):not(.maximize):not(.close):active,",
            "button.default:not(.flat):not(.titlebutton):not(.minimize):not(.maximize):not(.close):backdrop {",
            "  animation: none;",
            "}",
        ])
        if has("btn-disabled.png"):
            lines.extend([
                f"{btn_sel}:disabled, combobox > box > button.combo:disabled {{",
                "  border-image: none;",
                "  border-color: #adb2b5;",
                "  background-image:",
                "    linear-gradient(to bottom, rgba(244, 244, 244, 0.20) 0%, rgba(244, 244, 244, 0.20) 100%),",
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
            "scrollbar button.up, scrollbar button.down, scrollbar button.left, scrollbar button.right,",
            f"scrollbar {btn_sel}.up, scrollbar {btn_sel}.down, scrollbar {btn_sel}.left, scrollbar {btn_sel}.right {{",
            "  min-width: 17px; min-height: 17px;",
            "  padding: 0; margin: 0; border-radius: 0;",
            "  border: none; border-image: none; box-shadow: none; background-color: transparent;",
            "  -gtk-icon-source: none; color: transparent;",
            "  background-repeat: no-repeat;",
            "  background-position: center, center;",
            "  background-size: 16px 16px, 100% 100%;",
            f"  {btn_trans_out}",
            "}",
            "scrollbar button.up:hover, scrollbar button.down:hover, scrollbar button.left:hover, scrollbar button.right:hover,",
            f"scrollbar {btn_sel}.up:hover, scrollbar {btn_sel}.down:hover, scrollbar {btn_sel}.left:hover, scrollbar {btn_sel}.right:hover {{",
            f"  {btn_trans_in}",
            "}",
            "scrollbar button.up:active, scrollbar button.down:active, scrollbar button.left:active, scrollbar button.right:active,",
            f"scrollbar {btn_sel}.up:active, scrollbar {btn_sel}.down:active, scrollbar {btn_sel}.left:active, scrollbar {btn_sel}.right:active {{",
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
                f'scrollbar button.{d}, scrollbar {btn_sel}.{d} {{ background-image: url("assets/msstyles/scrollbar-arrow-{d}-normal.png"), {bg_norm}; }}',
                f'scrollbar:hover button.{d}, scrollbar:hover {btn_sel}.{d} {{ background-image: url("assets/msstyles/scrollbar-arrow-{d}-normal.png"), {bg_trk}; }}',
                f'scrollbar button.{d}:hover, scrollbar {btn_sel}.{d}:hover {{ background-image: url("assets/msstyles/scrollbar-arrow-{d}-hover.png"), {bg_hov}; }}',
                f'scrollbar button.{d}:active, scrollbar {btn_sel}.{d}:active {{ background-image: url("assets/msstyles/scrollbar-arrow-{d}-pressed.png"), {bg_prs}; }}',
                f'scrollbar button.{d}:disabled, scrollbar {btn_sel}.{d}:disabled {{ background-image: url("assets/msstyles/scrollbar-arrow-{d}-disabled.png"), {bg_dis}; }}',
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

    # 11. Menu (MenuPopup + MenuBar, GTK3 selectors only)
    if (
        has("menu-gutter.png")
        or has("menu-item-hover.png")
        or has("menu-separator.png")
        or has("menu-check-bg.png")
        or has("menu-submenu-arrow.png")
        or has("menubar-bg-active.png")
        or has("menubar-item-hover.png")
    ):
        lines.append("/* 11. Win7 aero.msstyles Menu (MenuPopup & MenuBar, GTK3 IMAGE/972..982) */")
        if has("menu-gutter.png"):
            lines.extend([
                "menu,",
                ".menu,",
                ".context-menu {",
                "  background-color: #f0f0f0;",
                '  background-image: url("assets/msstyles/menu-gutter.png");',
                "  background-repeat: repeat-y;",
                "  background-position: 28px 0;",
                "  background-size: 3px 100%;",
                "}",
            ])
        if has("menu-item-hover.png"):
            lines.extend([
                "menu menuitem,",
                ".menu menuitem,",
                ".context-menu menuitem {",
                "  border: 3px solid transparent;",
                "  border-image: none;",
                "}",
                "menu menuitem:hover,",
                ".menu menuitem:hover,",
                ".context-menu menuitem:hover {",
                "  border: 3px solid transparent;",
                "  background-color: transparent;",
                "  background-image: none;",
                "  box-shadow: none;",
                f"  {bimg('menu-item-hover.png', 3, 3, 3, 3)}",
                "  color: #0d1c2c;",
                "}",
            ])
            if has("menu-item-disabled-hover.png"):
                lines.extend([
                    "menu menuitem:disabled:hover {",
                    "  border: 3px solid transparent;",
                    "  background-color: transparent;",
                    "  background-image: none;",
                    f"  {bimg('menu-item-disabled-hover.png', 3, 3, 3, 3)}",
                    "}",
                ])
        if has("menu-separator.png"):
            lines.extend([
                "menu separator,",
                ".menu separator,",
                ".context-menu separator {",
                "  min-height: 6px;",
                "  border: none;",
                "  background-color: transparent;",
                "  box-shadow: none;",
                '  background-image: url("assets/msstyles/menu-separator.png");',
                "  background-repeat: repeat-x;",
                "  background-position: left center;",
                "  background-size: 100% 6px;",
                "}",
            ])
        if has("menu-check-bg.png"):
            lines.extend([
                "menu menuitem check:checked,",
                "menu menuitem radio:checked {",
                "  min-width: 18px; min-height: 18px;",
                "  border: 3px solid transparent;",
                "  border-radius: 2px;",
                "  background-color: transparent;",
                "  box-shadow: none;",
                f"  {bimg('menu-check-bg.png', 3, 3, 3, 3)}",
                "}",
            ])
            if has("menu-check-normal.png"):
                lines.extend([
                    "menu menuitem check:checked {",
                    "  -gtk-icon-source: none;",
                    '  background-image: url("assets/msstyles/menu-check-normal.png");',
                    "  background-repeat: no-repeat; background-position: center; background-size: 16px 16px;",
                    "}",
                ])
            if has("menu-bullet-normal.png"):
                lines.extend([
                    "menu menuitem radio:checked {",
                    "  -gtk-icon-source: none;",
                    '  background-image: url("assets/msstyles/menu-bullet-normal.png");',
                    "  background-repeat: no-repeat; background-position: center; background-size: 16px 16px;",
                    "}",
                ])
        if has("menu-submenu-arrow.png"):
            lines.extend([
                "menu menuitem arrow {",
                "  min-width: 9px; min-height: 9px;",
                "  -gtk-icon-source: none;",
                "  color: transparent;",
                '  background-image: url("assets/msstyles/menu-submenu-arrow.png");',
                "  background-repeat: no-repeat; background-position: center; background-size: 9px 9px;",
                "}",
            ])
            if has("menu-submenu-arrow-disabled.png"):
                lines.extend([
                    "menu menuitem:disabled arrow {",
                    '  background-image: url("assets/msstyles/menu-submenu-arrow-disabled.png");',
                    "}",
                ])
        if has("menubar-bg-active.png"):
            lines.extend([
                "menubar {",
                "  background-color: #e9edf6;",
                '  background-image: url("assets/msstyles/menubar-bg-active.png");',
                "  background-repeat: repeat-x;",
                "  background-size: 100% 100%;",
                "  border-bottom: 1px solid #b6bcc6;",
                "}",
            ])
            if has("menubar-bg-inactive.png"):
                lines.extend([
                    "menubar:backdrop {",
                    '  background-image: url("assets/msstyles/menubar-bg-inactive.png");',
                    "}",
                ])
        if has("menubar-item-hover.png"):
            lines.extend([
                "menubar > menuitem {",
                "  border: 3px solid transparent;",
                "  border-image: none;",
                "  background-color: transparent;",
                "  background-image: none;",
                "  padding: 1px 7px;",
                "}",
                "menubar > menuitem:hover {",
                "  border: 3px solid transparent;",
                "  background-color: transparent;",
                "  background-image: linear-gradient(to bottom, rgba(242, 249, 255, 0.45) 0%, rgba(206, 232, 252, 0.35) 100%);",
                f"  {bimg('menubar-item-hover.png', 4, 4, 4, 4)}",
                "}",
            ])
            if has("menubar-item-pressed.png"):
                lines.extend([
                    "menubar > menuitem:active,",
                    "menubar > menuitem:selected {",
                    "  border: 3px solid transparent;",
                    "  background-color: transparent;",
                    "  background-image: linear-gradient(to bottom, rgba(204, 232, 255, 0.48) 0%, rgba(154, 208, 248, 0.42) 100%);",
                    f"  {bimg('menubar-item-pressed.png', 4, 4, 4, 4)}",
                    "}",
                ])
        # Keep GTK3 ComboBox popup menus sharp white with Win32 #3399ff highlight
        lines.extend([
            "combobox window.popup,",
            "combobox menu {",
            "  background-color: #ffffff;",
            "  background-image: none;",
            "  border-image: none;",
            "}",
            "combobox menu menuitem:hover,",
            "combobox menu menuitem:selected {",
            "  border: none;",
            "  border-image: none;",
            "  background-color: #3399ff;",
            "  background-image: none;",
            "  color: #ffffff;",
            "}",
            "",
        ])

    # 12. TreeView Header Buttons (GTK3 IMAGE/554 & 571)
    if has("header-normal.png"):
        lines.extend([
            "/* 12. Win7 aero.msstyles TreeView Header (GTK3 IMAGE/554 & 571) */",
            "treeview header button,",
            f"treeview header {btn_sel} {{",
            "  border: 3px solid transparent;",
            "  border-radius: 0;",
            "  background-color: transparent;",
            "  background-image: none;",
            "  box-shadow: none;",
            f"  {bimg('header-normal.png', 2, 3, 4, 4)}",
            "}",
        ])
        if has("header-hover.png"):
            lines.extend([
                "treeview header button:hover,",
                f"treeview header {btn_sel}:hover {{",
                f"  {bimg('header-hover.png', 2, 3, 4, 4)}",
                "}",
            ])
        if has("header-pressed.png"):
            lines.extend([
                "treeview header button:active,",
                f"treeview header {btn_sel}:active {{",
                f"  {bimg('header-pressed.png', 2, 3, 4, 4)}",
                "}",
            ])
        if has("header-sorted.png"):
            lines.extend([
                "treeview header button.sorted,",
                f"treeview header {btn_sel}.sorted,",
                "treeview header button:checked,",
                f"treeview header {btn_sel}:checked {{",
                f"  {bimg('header-sorted.png', 2, 3, 4, 4)}",
                "}",
            ])
            if has("header-sorted-hover.png"):
                lines.extend([
                    "treeview header button.sorted:hover,",
                    f"treeview header {btn_sel}.sorted:hover {{",
                    f"  {bimg('header-sorted-hover.png', 2, 3, 4, 4)}",
                    "}",
                ])
            if has("header-sorted-pressed.png"):
                lines.extend([
                    "treeview header button.sorted:active,",
                    f"treeview header {btn_sel}.sorted:active {{",
                    f"  {bimg('header-sorted-pressed.png', 2, 3, 4, 4)}",
                    "}",
                ])
        if has("header-sort-up.png") and has("header-sort-down.png"):
            lines.extend([
                "treeview header button.ascending image {",
                "  min-width: 16px; min-height: 6px;",
                "  -gtk-icon-source: none;",
                "  color: transparent;",
                '  background-image: url("assets/msstyles/header-sort-up.png");',
                "  background-repeat: no-repeat; background-position: center; background-size: 16px 6px;",
                "}",
                "treeview header button.descending image {",
                "  min-width: 16px; min-height: 6px;",
                "  -gtk-icon-source: none;",
                "  color: transparent;",
                '  background-image: url("assets/msstyles/header-sort-down.png");',
                "  background-repeat: no-repeat; background-position: center; background-size: 16px 6px;",
                "}",
            ])
        lines.append("")

    # 13. ItemsView Selection Pills (GTK3 treeview.view, iconview, list row, listbox row)
    # Keep border-width invariant across normal/hover/selected states so list/listbox rows never jump on hover.
    if has("listview-hover.png") or has("listview-selected.png"):
        lines.append("/* 13. Win7 aero.msstyles ItemsView Selection Pills (GTK3 IMAGE/629..632) */")
        lines.extend([
            "list row,",
            "listbox row {",
            "  border: 1px solid transparent;",
            "  border-image: none;",
            "}",
        ])
        if has("listview-hover.png"):
            lines.extend([
                "treeview.view:hover,",
                "iconview:hover,",
                "list row:hover,",
                "listbox row:hover {",
                "  border: 1px solid transparent;",
                "  background-color: transparent;",
                "  background-image: none;",
                "  box-shadow: none;",
                f"  {bimg('listview-hover.png', 3, 3, 3, 3)}",
                "}",
            ])
        if has("listview-selected.png"):
            lines.extend([
                "treeview.view:selected,",
                "iconview:selected,",
                "list row:selected,",
                "listbox row:selected {",
                "  border: 1px solid transparent;",
                "  background-color: transparent;",
                "  background-image: none;",
                "  box-shadow: none;",
                "  color: #0d1c2c;",
                f"  {bimg('listview-selected.png', 3, 3, 3, 3)}",
                "}",
            ])
        if has("listview-hot-selected.png"):
            lines.extend([
                "treeview.view:selected:hover,",
                "iconview:selected:hover,",
                "list row:selected:hover,",
                "listbox row:selected:hover {",
                "  border: 1px solid transparent;",
                "  background-color: transparent;",
                "  background-image: none;",
                "  box-shadow: none;",
                "  color: #0d1c2c;",
                f"  {bimg('listview-hot-selected.png', 3, 3, 3, 3)}",
                "}",
            ])
        if has("listview-selected-unfocused.png"):
            lines.extend([
                "treeview.view:selected:backdrop,",
                "iconview:selected:backdrop,",
                "list row:selected:backdrop,",
                "listbox row:selected:backdrop {",
                "  border: 1px solid transparent;",
                "  background-color: transparent;",
                "  background-image: none;",
                "  box-shadow: none;",
                "  color: #1e1e1e;",
                f"  {bimg('listview-selected-unfocused.png', 3, 3, 3, 3)}",
                "}",
            ])
        lines.append("")

    # 14. SpinButton Plates & Triangle Arrow Glyphs (GTK3 IMAGE/742, 734, 744, 736)
    if has("spin-up-normal.png") and has("spin-down-normal.png"):
        lines.append("/* 14. Win7 aero.msstyles SpinButton Plates & Arrow Glyphs (GTK3 IMAGE/742, 734, 744, 736) */")
        has_spin_glyphs = has("spin-up-glyph-normal.png") and has("spin-down-glyph-normal.png")

        def _spin3_bg(direction: str, state: str, fallback_plate: str) -> str:
            plate = f"spin-{direction}-{state}.png"
            if not has(plate):
                plate = fallback_plate
            if has_spin_glyphs:
                glyph = f"spin-{direction}-glyph-{state}.png"
                if not has(glyph):
                    glyph = f"spin-{direction}-glyph-normal.png"
                return f'  background-image: url("assets/msstyles/{glyph}"), url("assets/msstyles/{plate}");'
            return f'  background-image: url("assets/msstyles/{plate}");'

        bg_size = "7px 5px, 100% 100%" if has_spin_glyphs else "100% 100%"
        bg_pos = "center, center" if has_spin_glyphs else "center"
        bg_rep = "no-repeat, no-repeat" if has_spin_glyphs else "no-repeat"
        lines.extend([
            "spinbutton button.up,",
            f"spinbutton {btn_sel}.up,",
            "spinbutton button.down,",
            f"spinbutton {btn_sel}.down,",
            "spinbutton.vertical button.up,",
            f"spinbutton.vertical {btn_sel}.up,",
            "spinbutton.vertical button.down,",
            f"spinbutton.vertical {btn_sel}.down {{",
            "  border-image: none;",
            "  border: none;",
            "  border-radius: 0;",
            "  background-color: transparent;",
            f"  background-repeat: {bg_rep};",
            f"  background-position: {bg_pos};",
            f"  background-size: {bg_size};",
            "  box-shadow: none;",
            f"  {btn_trans_out}",
            "}",
        ])
        if has_spin_glyphs:
            lines.extend([
                "spinbutton button.up,",
                "spinbutton button.down,",
                "spinbutton button.up image,",
                "spinbutton button.down image {",
                "  -gtk-icon-source: none;",
                "  color: transparent;",
                "}",
            ])
        lines.extend([
            "spinbutton button.up,",
            f"spinbutton {btn_sel}.up,",
            "spinbutton.vertical button.up,",
            f"spinbutton.vertical {btn_sel}.up {{",
            _spin3_bg("up", "normal", "spin-up-normal.png"),
            "}",
            "spinbutton button.up:hover,",
            f"spinbutton {btn_sel}.up:hover,",
            "spinbutton.vertical button.up:hover,",
            f"spinbutton.vertical {btn_sel}.up:hover {{",
            _spin3_bg("up", "hover", "spin-up-normal.png"),
            f"  {btn_trans_in}",
            "}",
            "spinbutton button.up:active,",
            f"spinbutton {btn_sel}.up:active,",
            "spinbutton.vertical button.up:active,",
            f"spinbutton.vertical {btn_sel}.up:active {{",
            _spin3_bg("up", "pressed", "spin-up-normal.png"),
            f"  {btn_trans_press}",
            "}",
            "spinbutton button.up:disabled,",
            f"spinbutton {btn_sel}.up:disabled,",
            "spinbutton.vertical button.up:disabled,",
            f"spinbutton.vertical {btn_sel}.up:disabled {{",
            _spin3_bg("up", "disabled", "spin-up-normal.png"),
            "}",
            "spinbutton button.down,",
            f"spinbutton {btn_sel}.down,",
            "spinbutton.vertical button.down,",
            f"spinbutton.vertical {btn_sel}.down {{",
            _spin3_bg("down", "normal", "spin-down-normal.png"),
            "}",
            "spinbutton button.down:hover,",
            f"spinbutton {btn_sel}.down:hover,",
            "spinbutton.vertical button.down:hover,",
            f"spinbutton.vertical {btn_sel}.down:hover {{",
            _spin3_bg("down", "hover", "spin-down-normal.png"),
            f"  {btn_trans_in}",
            "}",
            "spinbutton button.down:active,",
            f"spinbutton {btn_sel}.down:active,",
            "spinbutton.vertical button.down:active,",
            f"spinbutton.vertical {btn_sel}.down:active {{",
            _spin3_bg("down", "pressed", "spin-down-normal.png"),
            f"  {btn_trans_press}",
            "}",
            "spinbutton button.down:disabled,",
            f"spinbutton {btn_sel}.down:disabled,",
            "spinbutton.vertical button.down:disabled,",
            f"spinbutton.vertical {btn_sel}.down:disabled {{",
            _spin3_bg("down", "disabled", "spin-down-normal.png"),
            "}",
            "",
        ])

    # 15. ComboBox Plates, Split Editable Button & Arrow Glyphs (GTK3 IMAGE/520, 524, 522, 526)
    if has("combo-normal.png"):
        lines.extend([
            "/* 15. Win7 aero.msstyles ComboBox Plates & Arrow Glyphs (GTK3 IMAGE/520, 524, 522, 526) */",
            "combobox > box > button.combo,",
            f"combobox > box > {btn_sel}.combo {{",
            "  border: 3px solid transparent;",
            "  border-radius: 3px;",
            "  background-color: transparent;",
            "  background-image: none;",
            "  box-shadow: none;",
            f"  {bimg('combo-normal.png', 3, 3, 3, 3)}",
            "}",
        ])
        if has("combo-hover.png"):
            lines.extend([
                "combobox > box > button.combo:hover,",
                f"combobox > box > {btn_sel}.combo:hover {{",
                f"  {bimg('combo-hover.png', 3, 3, 3, 3)}",
                "}",
            ])
        if has("combo-pressed.png"):
            lines.extend([
                "combobox > box > button.combo:active,",
                f"combobox > box > {btn_sel}.combo:active,",
                "combobox > box > button.combo:checked,",
                f"combobox > box > {btn_sel}.combo:checked {{",
                f"  {bimg('combo-pressed.png', 3, 3, 3, 3)}",
                "}",
            ])
        if has("combo-disabled.png"):
            lines.extend([
                "combobox > box > button.combo:disabled,",
                f"combobox > box > {btn_sel}.combo:disabled {{",
                f"  {bimg('combo-disabled.png', 3, 3, 3, 3)}",
                "}",
            ])
        # Win32 non-editable ComboBox focused interior #3399ff blue highlight plate
        lines.extend([
            "combobox:not(.linked) > box > button.combo:focus cellview {",
            "  background-color: #3399ff;",
            "  color: #ffffff;",
            "}",
        ])
        if has("combo-btn-normal.png"):
            lines.extend([
                "combobox.linked > box > button.combo,",
                f"combobox.linked > box > {btn_sel}.combo,",
                "combobox.linked > button.combo,",
                f"combobox.linked > {btn_sel}.combo {{",
                "  border: 2px solid transparent;",
                "  border-radius: 0 2px 2px 0;",
                "  background-color: transparent;",
                "  background-image: none;",
                "  box-shadow: none;",
                f"  {bimg('combo-btn-normal.png', 2, 2, 2, 2)}",
                "}",
            ])
            if has("combo-btn-hover.png"):
                lines.extend([
                    "combobox.linked > box > button.combo:hover,",
                    f"combobox.linked > box > {btn_sel}.combo:hover,",
                    "combobox.linked > button.combo:hover,",
                    f"combobox.linked > {btn_sel}.combo:hover {{",
                    f"  {bimg('combo-btn-hover.png', 2, 2, 2, 2)}",
                    "}",
                ])
            if has("combo-btn-pressed.png"):
                lines.extend([
                    "combobox.linked > box > button.combo:active,",
                    f"combobox.linked > box > {btn_sel}.combo:active,",
                    "combobox.linked > box > button.combo:checked,",
                    f"combobox.linked > box > {btn_sel}.combo:checked,",
                    "combobox.linked > button.combo:active,",
                    f"combobox.linked > {btn_sel}.combo:active,",
                    "combobox.linked > button.combo:checked,",
                    f"combobox.linked > {btn_sel}.combo:checked {{",
                    f"  {bimg('combo-btn-pressed.png', 2, 2, 2, 2)}",
                    "}",
                ])
            if has("combo-btn-disabled.png"):
                lines.extend([
                    "combobox.linked > box > button.combo:disabled,",
                    f"combobox.linked > box > {btn_sel}.combo:disabled,",
                    "combobox.linked > button.combo:disabled,",
                    f"combobox.linked > {btn_sel}.combo:disabled {{",
                    f"  {bimg('combo-btn-disabled.png', 2, 2, 2, 2)}",
                    "}",
                ])
        if has("combo-arrow-normal.png"):
            lines.extend([
                "combobox > box > button.combo arrow,",
                "combobox.linked > button.combo arrow {",
                "  min-width: 9px; min-height: 5px;",
                "  -gtk-icon-source: none;",
                "  color: transparent;",
                '  background-image: url("assets/msstyles/combo-arrow-normal.png");',
                "  background-repeat: no-repeat; background-position: center; background-size: 9px 5px;",
                "}",
            ])
            if has("combo-arrow-hover.png"):
                lines.extend([
                    "combobox > box > button.combo:hover arrow,",
                    "combobox.linked > button.combo:hover arrow {",
                    '  background-image: url("assets/msstyles/combo-arrow-hover.png");',
                    "}",
                ])
            if has("combo-arrow-pressed.png"):
                lines.extend([
                    "combobox > box > button.combo:active arrow,",
                    "combobox.linked > button.combo:active arrow {",
                    '  background-image: url("assets/msstyles/combo-arrow-pressed.png");',
                    "}",
                ])
            if has("combo-arrow-disabled.png"):
                lines.extend([
                    "combobox > box > button.combo:disabled arrow,",
                    "combobox.linked > button.combo:disabled arrow {",
                    '  background-image: url("assets/msstyles/combo-arrow-disabled.png");',
                    "}",
                ])
        lines.append("")

    # 16. Toolbar Borderless Glass Pills (GTK3 IMAGE/849, 852, 853)
    if has("toolbar-btn-hover.png"):
        tb3_sels = (
            "toolbar button:not(.minimize):not(.maximize):not(.close)",
            f"toolbar {btn_sel}",
            ".toolbar button:not(.minimize):not(.maximize):not(.close)",
            f".toolbar {btn_sel}",
            "toolbar menubutton > button:not(.minimize):not(.maximize):not(.close)",
            f"toolbar menubutton > {btn_sel}",
            ".toolbar menubutton > button:not(.minimize):not(.maximize):not(.close)",
            f".toolbar menubutton > {btn_sel}",
        )
        lines.append("/* 16. Win7 aero.msstyles Toolbar Borderless Glass Pills (GTK3 IMAGE/849, 852, 853) */")
        lines.append(",\n".join(tb3_sels) + " {")
        lines.extend([
            "  border: 3px solid transparent;",
            "  border-image: none;",
            "  background-color: transparent;",
            "  background-image: none;",
            "  box-shadow: none;",
            "}",
        ])
        lines.append(",\n".join(f"{s}:hover" for s in tb3_sels) + " {")
        lines.extend([
            "  border: 3px solid transparent;",
            "  background-color: transparent;",
            "  background-image: linear-gradient(to bottom, rgba(242, 249, 255, 0.50) 0%, rgba(206, 232, 252, 0.40) 100%);",
            f"  {bimg('toolbar-btn-hover.png', 3, 3, 4, 4)}",
            "}",
        ])
        if has("toolbar-btn-pressed.png"):
            lines.append(",\n".join(f"{s}:active" for s in tb3_sels) + " {")
            lines.extend([
                "  border: 3px solid transparent;",
                "  background-color: transparent;",
                "  background-image: linear-gradient(to bottom, rgba(204, 232, 255, 0.52) 0%, rgba(154, 208, 248, 0.44) 100%);",
                f"  {bimg('toolbar-btn-pressed.png', 3, 3, 4, 4)}",
                "}",
            ])
        if has("toolbar-btn-checked.png"):
            lines.append(",\n".join(f"{s}:checked" for s in tb3_sels) + " {")
            lines.extend([
                "  border: 3px solid transparent;",
                "  background-color: transparent;",
                "  background-image: linear-gradient(to bottom, rgba(204, 232, 255, 0.48) 0%, rgba(164, 214, 250, 0.42) 100%);",
                f"  {bimg('toolbar-btn-checked.png', 3, 3, 4, 4)}",
                "}",
            ])
        if has("toolbar-btn-hotchecked.png"):
            lines.append(",\n".join(f"{s}:checked:hover" for s in tb3_sels) + " {")
            lines.extend([
                "  border: 3px solid transparent;",
                "  background-color: transparent;",
                "  background-image: linear-gradient(to bottom, rgba(220, 240, 255, 0.56) 0%, rgba(172, 218, 252, 0.48) 100%);",
                f"  {bimg('toolbar-btn-hotchecked.png', 3, 3, 4, 4)}",
                "}",
            ])
        lines.append(",\n".join(f"{s}:disabled" for s in tb3_sels) + " {")
        lines.extend([
            "  border-image: none;",
            "  background-color: transparent;",
            "  background-image: none;",
            "  box-shadow: none;",
            "  opacity: 0.55;",
            "}",
        ])
        if has("toolbar-drop-arrow-normal.png"):
            lines.extend([
                "toolbar menubutton > button arrow,",
                ".toolbar menubutton > button arrow {",
                "  min-width: 9px; min-height: 5px;",
                "  -gtk-icon-source: none;",
                "  color: transparent;",
                '  background-image: url("assets/msstyles/toolbar-drop-arrow-normal.png");',
                "  background-repeat: no-repeat; background-position: center; background-size: 9px 5px;",
                "}",
            ])
        lines.append("")

    # 17. GroupBox Etched 9-Slice Border (GTK3 frame > border, Button:p4 IMAGE/515)
    if has("groupbox-border.png"):
        lines.extend([
            "/* 17. Win7 aero.msstyles GroupBox 2px Etched Frame (GTK3 frame > border, IMAGE/515) */",
            "frame > border {",
            "  border: 2px solid transparent;",
            "  border-radius: 4px;",
            "  background-color: transparent;",
            "  background-image: none;",
            "  box-shadow: none;",
            '  border-image: url("assets/msstyles/groupbox-border.png") 2 2 2 2 / 2px 2px 2px 2px stretch;',
            "}",
            "",
        ])

    # 18. StatusBar Grip & Surface (GTK3 Status:p0/p3, IMAGE/819 & 729)
    if has("statusbar-grip.png"):
        lines.append("/* 18. Win7 aero.msstyles StatusBar Grip (GTK3 Status:p3, IMAGE/729) */")
        if has("statusbar-bg.png"):
            lines.extend([
                "statusbar {",
                "  min-height: 22px;",
                "  padding: 2px 20px 2px 8px;",
                "  border-top: 1px solid #d7d7d7;",
                "  background-color: #f0f0f0;",
                '  background-image: url("assets/msstyles/statusbar-grip.png"), url("assets/msstyles/statusbar-bg.png");',
                "  background-repeat: no-repeat, repeat-x;",
                "  background-position: right bottom, left top;",
                "  background-size: 16px 16px, 100% 100%;",
                "  color: #1e1e1e;",
                "  font-size: 9pt;",
                "}",
            ])
        else:
            lines.extend([
                "statusbar {",
                "  min-height: 22px;",
                "  padding: 2px 20px 2px 8px;",
                "  border-top: 1px solid #d7d7d7;",
                "  background-color: #f0f0f0;",
                '  background-image: url("assets/msstyles/statusbar-grip.png");',
                "  background-repeat: no-repeat;",
                "  background-position: right bottom;",
                "  background-size: 16px 16px;",
                "  color: #1e1e1e;",
                "  font-size: 9pt;",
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
            frames = slice_vertical_strip(raw, fcnt, unpremultiply=True)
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
