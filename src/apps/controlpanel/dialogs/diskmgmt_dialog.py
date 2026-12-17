#!/usr/bin/env python3
"""
Aero7 Control Panel - Native Windows 7 Disk Management (`diskmgmt.msc`).

100% read-only safe block storage & volume inspector:
  - Pure-stdlib collector (`collect_disks_and_volumes`, `parse_lsblk_json`) parsing
    `lsblk -J -b -o NAME,KNAME,PATH,TYPE,SIZE,FSTYPE,LABEL,MOUNTPOINT,MODEL,PARTTYPENAME,UUID`
    enriched with `os.statvfs` capacity/free space + unallocated-space gap calculation (> 16 MiB).
  - Authentic Win7 split layout (`Aero7DiskManagementDialog(Aero7DialogWindow)`):
      * Top volume list table (`Volume`, `Layout`, `Type`, `File System`, `Status`, `Capacity`, `Free Space`, `% Free`)
      * Bottom graphical Cairo disk map (`Gtk.DrawingArea`): left disk info box + proportional horizontal
        partition blocks with Win7 top color stripes (`#000080` Primary, `#0078D7` EFI/System/Boot,
        `#008000` Extended/Logical, `#000000` Unallocated) + 45-degree diagonal hatch on selected block.
      * Safe read-only actions: `Open` (`aero7-explorer` at mountpoint), `Properties`, `Refresh`.
"""

from __future__ import annotations

import json
import math
import os
import re
import shutil
import subprocess
import threading
from pathlib import Path
from typing import Any, Callable, Sequence

_HAS_GTK = False

try:
    import cairo
    import gi

    gi.require_version("Gtk", "4.0")
    gi.require_version("Gdk", "4.0")
    gi.require_version("Pango", "1.0")
    from gi.repository import Gdk, GLib, Gtk, Pango  # noqa: E402

    from common.aero7_window import (  # noqa: E402
        Aero7DialogWindow,
        BaseI18n,
        Win32MenuPopover,
        load_aero7_gsettings,
        make_color_icon,
        make_dialog_footer,
        show_aero7_info_dialog,
    )
    from .. import ensure_controlpanel_css  # noqa: E402
    from ..backend.system_backend import spawn_detached  # noqa: E402
    from ..cp_i18n import CP_STRINGS  # noqa: E402

    _HAS_GTK = True
except Exception:
    _HAS_GTK = False
    cairo = None  # type: ignore[assignment]
    Gdk = None  # type: ignore[assignment]
    GLib = None  # type: ignore[assignment]
    Gtk = None  # type: ignore[assignment]
    Pango = None  # type: ignore[assignment]
    Aero7DialogWindow = object  # type: ignore[assignment,misc]
    Win32MenuPopover = None  # type: ignore[assignment]
    CP_STRINGS = {}  # type: ignore[assignment]

    def load_aero7_gsettings() -> Any:
        return None

    def spawn_detached(_cands: Sequence[str], _args: Sequence[str] = ()) -> tuple[bool, str]:
        return False, ""

    class BaseI18n:  # type: ignore[no-redef]
        def __init__(self, strings: dict[str, dict[str, str]], settings: Any = None) -> None:
            self._strings = strings
            self.settings = settings
            self.lang = "en"

        def t(self, key: str, **kwargs: Any) -> str:
            tbl = self._strings.get(self.lang) or self._strings.get("en", {})
            raw = tbl.get(key) or self._strings.get("en", {}).get(key) or key
            if kwargs:
                try:
                    return raw.format(**kwargs)
                except Exception:
                    return raw
            return raw


# ---------------------------------------------------------------------------
# Constants & Pure Testable Helpers
# ---------------------------------------------------------------------------

UNALLOCATED_MIN_BYTES: int = 16 * 1024 * 1024  # 16 MiB

WIN7_DISK_STRIPE_COLORS: dict[str, str] = {
    "primary": "#000080",
    "efi_system": "#0078D7",
    "extended": "#008000",
    "unallocated": "#000000",
}

LSBLK_QUERY_ARGV: tuple[str, ...] = (
    "lsblk",
    "-J",
    "-b",
    "-o",
    "NAME,KNAME,PATH,TYPE,SIZE,FSTYPE,LABEL,MOUNTPOINT,MODEL,PARTTYPENAME,UUID",
)

_IGNORED_DISK_TYPES = frozenset({"loop", "ram", "zram"})


def _hex_to_rgb01(hex_color: str) -> tuple[float, float, float]:
    h = (hex_color or "#000080").lstrip("#")
    if len(h) != 6:
        return (0.0, 0.0, 0.5)
    try:
        return (
            int(h[0:2], 16) / 255.0,
            int(h[2:4], 16) / 255.0,
            int(h[4:6], 16) / 255.0,
        )
    except ValueError:
        return (0.0, 0.0, 0.5)


def format_disk_size(num_bytes: int | float | None) -> str:
    """Format byte counts in authentic Win7 Disk Management units (GB / MB / TB)."""
    val = int(num_bytes or 0)
    if val <= 0:
        return "0 MB"
    tib = val / (1024.0 ** 4)
    if tib >= 1.0:
        return f"{tib:.2f} TB"
    gib = val / (1024.0 ** 3)
    if gib >= 1.0:
        return f"{gib:.2f} GB"
    mib = val / (1024.0 ** 2)
    return f"{mib:.0f} MB"


def _safe_int(val: Any) -> int:
    if val is None or isinstance(val, bool):
        return 0
    if isinstance(val, (int, float)):
        return max(0, int(val))
    raw = str(val).strip()
    if raw.isdigit():
        return int(raw)
    try:
        return max(0, int(float(raw)))
    except ValueError:
        return 0


def _extract_mountpoint(node: dict[str, Any]) -> str:
    mp = node.get("mountpoint")
    if isinstance(mp, str) and mp.strip():
        return mp.strip()
    mps = node.get("mountpoints")
    if isinstance(mps, list):
        for item in mps:
            if isinstance(item, str) and item.strip():
                return item.strip()
    return ""


def classify_partition_stripe(part: dict[str, Any]) -> str:
    """
    Classify a partition/volume dict into one of the 4 Win7 Disk Management stripe types:
      - `"unallocated"` (`#000000`)
      - `"efi_system"`  (`#0078D7`)
      - `"extended"`    (`#008000`)
      - `"primary"`     (`#000080`)
    """
    kind = str(part.get("kind") or part.get("type") or "").strip().lower()
    if kind == "unallocated":
        return "unallocated"

    ptn = str(part.get("parttypename") or "").strip().lower()
    fstype = str(part.get("fstype") or "").strip().lower()
    mp = str(part.get("mountpoint") or "").strip().lower()
    size_b = _safe_int(part.get("size"))

    if (
        "efi" in ptn
        or "bios boot" in ptn
        or bool(re.search(r"\b(?:efi\s+system|system\s+reserved|boot)\b", ptn))
        or mp in ("/boot", "/boot/efi", "/efi")
        or (fstype in ("vfat", "fat32", "fat16") and 0 < size_b <= 2 * 1024 ** 3 and ("efi" in ptn or mp.startswith("/boot")))
    ):
        return "efi_system"

    if (
        kind in ("extended", "logical", "lvm")
        or "extended" in ptn
        or "logical" in ptn
        or "lvm" in ptn
        or fstype == "lvm2_member"
    ):
        return "extended"

    return "primary"


def _status_key_for_partition(part: dict[str, Any], stripe_kind: str) -> str:
    if stripe_kind == "unallocated":
        return "diskmgmt.unallocated"
    mp = str(part.get("mountpoint") or "").strip()
    if stripe_kind == "efi_system":
        return "diskmgmt.status_efi"
    if mp == "/":
        return "diskmgmt.status_boot"
    if stripe_kind == "extended":
        return "diskmgmt.status_logical"
    return "diskmgmt.status_primary"


def _probe_statvfs_free(mountpoint: str, statvfs_fn: Callable[[str], Any] | None) -> tuple[int | None, int | None, float | None]:
    if not mountpoint or statvfs_fn is None or mountpoint == "[SWAP]":
        return None, None, None
    try:
        st = statvfs_fn(mountpoint)
        frsize = int(getattr(st, "f_frsize", 0) or getattr(st, "f_bsize", 0) or 0)
        blocks = int(getattr(st, "f_blocks", 0) or 0)
        bavail = int(getattr(st, "f_bavail", 0) or 0)
        if frsize <= 0 or blocks <= 0:
            return None, None, None
        total = blocks * frsize
        free = min(total, max(0, bavail * frsize))
        pct = (free * 100.0) / total if total > 0 else 0.0
        return total, free, round(pct, 1)
    except OSError:
        return None, None, None


def _build_volume_entry(
    node: dict[str, Any],
    disk_index: int,
    statvfs_fn: Callable[[str], Any] | None,
) -> dict[str, Any]:
    name = str(node.get("name") or "")
    kname = str(node.get("kname") or name)
    path = str(node.get("path") or (f"/dev/{kname}" if kname else ""))
    ntype = str(node.get("type") or "part").lower()
    size_b = _safe_int(node.get("size"))
    fstype = str(node.get("fstype") or "").strip()
    label = str(node.get("label") or "").strip()
    mp = _extract_mountpoint(node)
    parttypename = str(node.get("parttypename") or "").strip()
    uuid = str(node.get("uuid") or "").strip()

    raw_info = {
        "name": name,
        "kname": kname,
        "path": path,
        "type": ntype,
        "size": size_b,
        "fstype": fstype,
        "label": label,
        "mountpoint": mp,
        "parttypename": parttypename,
        "uuid": uuid,
        "disk_index": disk_index,
        "kind": ntype,
    }
    stripe_kind = classify_partition_stripe(raw_info)
    st_total, st_free, st_pct = _probe_statvfs_free(mp, statvfs_fn)
    cap_bytes = size_b if size_b > 0 else (st_total or 0)

    if label and mp:
        display_vol = f"{label} ({mp})"
    elif mp:
        display_vol = f"({mp})"
    elif label:
        display_vol = f"{label} ({name})"
    else:
        display_vol = name or path

    raw_info.update(
        {
            "id": f"vol:{path or name}",
            "display_name": display_vol,
            "layout": "Simple",
            "disk_type": "Basic",
            "capacity_bytes": cap_bytes,
            "capacity_str": format_disk_size(cap_bytes),
            "free_bytes": st_free,
            "free_str": format_disk_size(st_free) if st_free is not None else "—",
            "pct_free": st_pct,
            "pct_free_str": f"{st_pct:.0f} %" if st_pct is not None else "—",
            "stripe_kind": stripe_kind,
            "stripe_color": WIN7_DISK_STRIPE_COLORS.get(stripe_kind, "#000080"),
            "status_key": _status_key_for_partition(raw_info, stripe_kind),
            "is_unallocated": False,
        }
    )
    return raw_info


def parse_lsblk_json(
    raw_json: str,
    statvfs_fn: Callable[[str], Any] | None = None,
) -> dict[str, Any]:
    """
    Parse `lsblk -J -b -o ...` JSON output into structured physical disks + flat volume rows,
    including unallocated-space gap segments (`disk.size - sum(partitions.size) > 16 MiB`).
    """
    try:
        payload = json.loads(raw_json or "{}")
    except (ValueError, TypeError) as exc:
        return {
            "available": False,
            "error": str(exc),
            "disks": [],
            "volumes": [],
        }

    blockdevices = payload.get("blockdevices")
    if not isinstance(blockdevices, list):
        return {
            "available": False,
            "error": "Missing blockdevices list",
            "disks": [],
            "volumes": [],
        }

    disks: list[dict[str, Any]] = []
    volumes: list[dict[str, Any]] = []
    disk_idx = 0

    for dev in blockdevices:
        if not isinstance(dev, dict):
            continue
        dtype = str(dev.get("type") or "").strip().lower()
        name = str(dev.get("name") or "").strip()
        if dtype in _IGNORED_DISK_TYPES or name.startswith(("loop", "ram", "zram")):
            continue
        if dtype != "disk":
            continue

        disk_size = _safe_int(dev.get("size"))
        disk_path = str(dev.get("path") or f"/dev/{name}")
        model = str(dev.get("model") or "").strip() or name
        children = dev.get("children") if isinstance(dev.get("children"), list) else []

        segments: list[dict[str, Any]] = []
        allocated_bytes = 0

        for child in children:
            if not isinstance(child, dict):
                continue
            ctype = str(child.get("type") or "part").strip().lower()
            child_size = _safe_int(child.get("size"))
            allocated_bytes += child_size

            part_vol = _build_volume_entry(child, disk_idx, statvfs_fn)
            sub_children = child.get("children") if isinstance(child.get("children"), list) else []

            if sub_children:
                # LVM/crypt container partition: show physical slice on disk bar,
                # and list concrete child volumes (LVs / unlocked crypts) in the top volume table
                segments.append(part_vol)
                for sub in sub_children:
                    if not isinstance(sub, dict):
                        continue
                    sub_vol = _build_volume_entry(sub, disk_idx, statvfs_fn)
                    volumes.append(sub_vol)
                    grand = sub.get("children") if isinstance(sub.get("children"), list) else []
                    for g in grand:
                        if isinstance(g, dict):
                            volumes.append(_build_volume_entry(g, disk_idx, statvfs_fn))
            else:
                segments.append(part_vol)
                # Include non-container partitions in the top volume table
                if ctype != "extended":
                    volumes.append(part_vol)

        # Unallocated space gap detection (> 16 MiB)
        gap_bytes = max(0, disk_size - allocated_bytes)
        if disk_size > 0 and gap_bytes > UNALLOCATED_MIN_BYTES:
            unalloc = {
                "id": f"unalloc:disk{disk_idx}",
                "name": f"{name}-unallocated",
                "kname": "",
                "path": disk_path,
                "type": "unallocated",
                "kind": "unallocated",
                "size": gap_bytes,
                "capacity_bytes": gap_bytes,
                "capacity_str": format_disk_size(gap_bytes),
                "fstype": "",
                "label": "Unallocated",
                "display_name": "Unallocated",
                "mountpoint": "",
                "parttypename": "Unallocated",
                "uuid": "",
                "disk_index": disk_idx,
                "layout": "Simple",
                "disk_type": "Basic",
                "free_bytes": gap_bytes,
                "free_str": format_disk_size(gap_bytes),
                "pct_free": 100.0,
                "pct_free_str": "100 %",
                "stripe_kind": "unallocated",
                "stripe_color": WIN7_DISK_STRIPE_COLORS["unallocated"],
                "status_key": "diskmgmt.unallocated",
                "is_unallocated": True,
            }
            segments.append(unalloc)

        # Handle unpartitioned whole disk with a direct filesystem
        if not children and (dev.get("fstype") or _extract_mountpoint(dev)):
            whole_vol = _build_volume_entry(dev, disk_idx, statvfs_fn)
            segments = [whole_vol]
            volumes.append(whole_vol)

        disks.append(
            {
                "index": disk_idx,
                "name": name,
                "path": disk_path,
                "model": model,
                "size": disk_size,
                "size_str": format_disk_size(disk_size),
                "allocated_bytes": allocated_bytes,
                "unallocated_bytes": gap_bytes if gap_bytes > UNALLOCATED_MIN_BYTES else 0,
                "status": "Online",
                "disk_type": "Basic",
                "partitions": segments,
            }
        )
        disk_idx += 1

    return {
        "available": True,
        "error": "",
        "disks": disks,
        "volumes": volumes,
    }


def collect_disks_and_volumes() -> dict[str, Any]:
    """Read-only probe of physical disks and volumes via `lsblk -J -b` + `os.statvfs`."""
    if not shutil.which("lsblk"):
        return {
            "available": False,
            "error": "lsblk not installed",
            "disks": [],
            "volumes": [],
        }
    try:
        res = subprocess.run(
            list(LSBLK_QUERY_ARGV),
            capture_output=True,
            text=True,
            timeout=8,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return {
            "available": False,
            "error": str(exc),
            "disks": [],
            "volumes": [],
        }
    if res.returncode != 0 or not (res.stdout or "").strip():
        return {
            "available": False,
            "error": (res.stderr or f"lsblk exited with {res.returncode}").strip(),
            "disks": [],
            "volumes": [],
        }
    statvfs_fn = getattr(os, "statvfs", None)
    return parse_lsblk_json(res.stdout, statvfs_fn=statvfs_fn)


# ---------------------------------------------------------------------------
# Proportional Block Layout Calculation (Pure Helper for Cairo Rendering)
# ---------------------------------------------------------------------------

def compute_partition_bar_widths(
    sizes: Sequence[int],
    total_width: float,
    min_block_width: float = 88.0,
) -> list[float]:
    """
    Compute proportional horizontal pixel widths for partitions on a disk bar,
    guaranteeing small partitions (e.g. 512 MiB EFI) remain readable & clickable.
    """
    n = len(sizes)
    if n == 0 or total_width <= 0:
        return []
    if n == 1:
        return [float(total_width)]

    eff_min = min(float(min_block_width), float(total_width) / n)
    clean_sizes = [max(1, int(s or 0)) for s in sizes]
    total_sz = float(sum(clean_sizes))

    # Reserve minimum floor for each block and distribute remaining width proportionally
    remaining = max(0.0, float(total_width) - eff_min * n)
    widths = [eff_min + (remaining * (sz / total_sz)) for sz in clean_sizes]

    # Fix floating rounding drift on last block
    diff = float(total_width) - sum(widths)
    widths[-1] = max(eff_min, widths[-1] + diff)
    return widths


# ---------------------------------------------------------------------------
# Volume Properties Modal (`Aero7VolumePropertiesDialog`)
# ---------------------------------------------------------------------------

def _resolve_cp_i18n(parent: Any | None = None, i18n: Any | None = None) -> BaseI18n:
    if i18n is not None and hasattr(i18n, "t"):
        return i18n
    parent_i18n = getattr(parent, "i18n", None)
    if parent_i18n is not None and hasattr(parent_i18n, "t"):
        return parent_i18n
    gs = getattr(parent, "gsettings", None) if parent is not None else load_aero7_gsettings()
    return BaseI18n(CP_STRINGS, gs)


class Aero7VolumePropertiesDialog(Aero7DialogWindow):
    """Read-only Windows 7 Volume / Partition Properties popup."""

    def __init__(
        self,
        parent: Any | None,
        volume: dict[str, Any],
        *,
        i18n: Any | None = None,
    ) -> None:
        if not _HAS_GTK:
            raise RuntimeError("GTK4 / PyGObject is required to instantiate Aero7VolumePropertiesDialog")
        ensure_controlpanel_css()
        self.i18n = _resolve_cp_i18n(parent, i18n)
        t = self.i18n.t
        title_mount = str(volume.get("display_name") or volume.get("path") or t("diskmgmt.unallocated"))

        super().__init__(
            parent,
            title=t("diskmgmt.prop.title", mount=title_mount),
            icon_name="drive-harddisk",
            width=430,
            height=-1,
            modal=True,
            resizable=False,
            white_client=False,
        )
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        body.set_margin_top(12)
        body.set_margin_bottom(8)
        body.set_margin_start(14)
        body.set_margin_end(14)

        hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        hdr.append(make_color_icon("drive-harddisk", 32, "cp-cat-icon", fallback="drive-harddisk"))
        hl = Gtk.Label(label=title_mount, xalign=0.0)
        hl.add_css_class("cp-field-val-strong")
        hl.set_selectable(True)
        hdr.append(hl)
        body.append(hdr)
        body.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))

        cap_b = _safe_int(volume.get("capacity_bytes"))
        free_b = volume.get("free_bytes")
        used_str = "—"
        if isinstance(free_b, int) and cap_b >= free_b:
            used_str = format_disk_size(cap_b - free_b)

        rows = [
            (t("diskmgmt.prop.device"), str(volume.get("path") or "—")),
            (t("diskmgmt.prop.label"), str(volume.get("label") or "—")),
            (t("diskmgmt.prop.mount"), str(volume.get("mountpoint") or "—")),
            (t("diskmgmt.prop.fs"), str(volume.get("fstype") or "—")),
            (t("diskmgmt.prop.parttype"), str(volume.get("parttypename") or t(str(volume.get("status_key", "diskmgmt.status_healthy"))))),
            (t("diskmgmt.prop.uuid"), str(volume.get("uuid") or "—")),
            (t("diskmgmt.prop.capacity"), str(volume.get("capacity_str") or format_disk_size(cap_b))),
            (t("diskmgmt.prop.used"), used_str),
            (t("diskmgmt.prop.free"), str(volume.get("free_str") or "—")),
        ]
        for k, v in rows:
            r = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            kl = Gtk.Label(label=k, xalign=0.0)
            kl.add_css_class("cp-field-key")
            kl.set_size_request(126, -1)
            vl = Gtk.Label(label=v, xalign=0.0)
            vl.add_css_class("cp-field-val")
            vl.set_selectable(True)
            vl.set_ellipsize(Pango.EllipsizeMode.END)
            vl.set_hexpand(True)
            r.append(kl)
            r.append(vl)
            body.append(r)

        if isinstance(free_b, int) and cap_b > 0:
            pb = Gtk.ProgressBar()
            pb.set_fraction(max(0.0, min(1.0, (cap_b - free_b) / float(cap_b))))
            pb.set_margin_top(4)
            body.append(pb)

        self.client_box.append(body)
        footer, _ = make_dialog_footer([(t("diskmgmt.prop.close"), lambda _b: self.close(), True)])
        self.client_box.append(footer)


# ---------------------------------------------------------------------------
# Authentic Win7 Disk Management Dialog (`Aero7DiskManagementDialog`)
# ---------------------------------------------------------------------------

class Aero7DiskManagementDialog(Aero7DialogWindow):
    """Authentic Windows 7 Disk Management (`diskmgmt.msc`) split-pane MMC window."""

    _DISK_ROW_HEIGHT = 90
    _DISK_ROW_GAP = 10
    _LEFT_BOX_W = 166
    _STRIPE_H = 12
    _PAD = 10

    def __init__(
        self,
        parent: Any | None,
        *,
        i18n: Any | None = None,
        initial_data: dict[str, Any] | None = None,
    ) -> None:
        if not _HAS_GTK:
            raise RuntimeError("GTK4 / PyGObject is required to instantiate Aero7DiskManagementDialog")
        ensure_controlpanel_css()
        self._cp_win = parent
        self.i18n = _resolve_cp_i18n(parent, i18n)
        t = self.i18n.t

        super().__init__(
            parent,
            title=t("diskmgmt.title"),
            icon_name="drive-harddisk",
            width=880,
            height=600,
            modal=False,
            resizable=True,
            white_client=False,
        )
        self.add_css_class("cp-diskmgmt-dialog")

        self._destroyed: bool = False
        self._loading: bool = False
        self._selected_id: str | None = None
        self._selected_item: dict[str, Any] | None = None
        self._row_to_vol: dict[Any, dict[str, Any]] = {}
        self._id_to_row: dict[str, Any] = {}
        self._block_rects: list[tuple[float, float, float, float, dict[str, Any]]] = []
        self._active_popover: Any | None = None
        self._data: dict[str, Any] = initial_data if initial_data is not None else collect_disks_and_volumes()

        self._build_ui()
        self._render_data()
        self.connect("destroy", self._on_destroy)

    def _build_ui(self) -> None:
        t = self.i18n.t

        # 1. Classic MMC menu bar
        menubar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        menubar.add_css_class("cp-mmc-menubar")
        btn_action = Gtk.Button(label=t("diskmgmt.menu.action"))
        btn_action.add_css_class("cp-mmc-menu-btn")
        btn_action.connect("clicked", self._on_action_menu)
        menubar.append(btn_action)
        self.client_box.append(menubar)

        # 2. Classic MMC toolbar (`Open`, `Properties`, `Refresh`)
        toolbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        toolbar.add_css_class("cp-mmc-toolbar")

        self.btn_open = Gtk.Button()
        self.btn_open.add_css_class("cp-mmc-tool-btn")
        ob = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        ob.append(make_color_icon("folder-open", 16, "cp-tool-icon", fallback="folder"))
        ob.append(Gtk.Label(label=t("diskmgmt.act.open")))
        self.btn_open.set_child(ob)
        self.btn_open.set_sensitive(False)
        self.btn_open.connect("clicked", lambda _b: self.open_selected_mountpoint())
        toolbar.append(self.btn_open)

        self.btn_props = Gtk.Button()
        self.btn_props.add_css_class("cp-mmc-tool-btn")
        pb = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        pb.append(make_color_icon("document-properties", 16, "cp-tool-icon", fallback="preferences-system"))
        pb.append(Gtk.Label(label=t("diskmgmt.act.props")))
        self.btn_props.set_child(pb)
        self.btn_props.set_sensitive(False)
        self.btn_props.connect("clicked", lambda _b: self.open_selected_properties())
        toolbar.append(self.btn_props)

        self.btn_refresh = Gtk.Button()
        self.btn_refresh.add_css_class("cp-mmc-tool-btn")
        rb = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        rb.append(make_color_icon("view-refresh", 16, "cp-tool-icon", fallback="view-refresh-symbolic"))
        rb.append(Gtk.Label(label=t("diskmgmt.act.refresh")))
        self.btn_refresh.set_child(rb)
        self.btn_refresh.connect("clicked", lambda _b: self.refresh_async())
        toolbar.append(self.btn_refresh)
        self.client_box.append(toolbar)

        # 3. Authentic Win7 Vertical Split (`Top Volume Table` / `Bottom Graphical Disk Map`)
        paned = Gtk.Paned(orientation=Gtk.Orientation.VERTICAL)
        paned.set_vexpand(True)
        paned.set_hexpand(True)
        paned.set_position(225)
        paned.set_margin_top(4)
        paned.set_margin_bottom(4)
        paned.set_margin_start(4)
        paned.set_margin_end(4)

        # Top pane: Volume table
        top_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        top_box.add_css_class("cp-mmc-sunken")

        col_specs = (
            (t("diskmgmt.col.volume"), 150),
            (t("diskmgmt.col.layout"), 66),
            (t("diskmgmt.col.type"), 60),
            (t("diskmgmt.col.fs"), 76),
            (t("diskmgmt.col.status"), 210),
            (t("diskmgmt.col.capacity"), 82),
            (t("diskmgmt.col.free"), 82),
            (t("diskmgmt.col.pct_free"), 60),
        )
        self._col_widths = [w for _, w in col_specs]

        hdr_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        hdr_row.add_css_class("cp-disk-table-hdr")
        for title_txt, w in col_specs:
            lbl = Gtk.Label(label=title_txt, xalign=0.0)
            lbl.set_size_request(w, -1)
            lbl.set_ellipsize(Pango.EllipsizeMode.END)
            if w >= 150:
                lbl.set_hexpand(True)
            hdr_row.append(lbl)
        top_box.append(hdr_row)

        top_sw = Gtk.ScrolledWindow()
        top_sw.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        top_sw.set_vexpand(True)

        self.vol_list = Gtk.ListBox()
        self.vol_list.add_css_class("cp-mmc-tree")
        self.vol_list.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.vol_list.connect("row-selected", self._on_vol_row_selected)
        self.vol_list.connect("row-activated", self._on_vol_row_activated)
        top_sw.set_child(self.vol_list)
        top_box.append(top_sw)
        paned.set_start_child(top_box)

        # Bottom pane: Cairo Graphical Disk Map + Color Legend
        bot_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        bot_box.add_css_class("cp-mmc-sunken")

        bot_sw = Gtk.ScrolledWindow()
        bot_sw.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        bot_sw.set_vexpand(True)
        bot_sw.set_hexpand(True)

        self.disk_da = Gtk.DrawingArea()
        self.disk_da.set_hexpand(True)
        self.disk_da.set_vexpand(True)
        self.disk_da.set_draw_func(self._draw_disk_map)

        left_click = Gtk.GestureClick()
        left_click.set_button(1)
        left_click.connect("pressed", self._on_map_left_click)
        self.disk_da.add_controller(left_click)

        right_click = Gtk.GestureClick()
        right_click.set_button(3)
        right_click.connect("pressed", self._on_map_right_click)
        self.disk_da.add_controller(right_click)

        bot_sw.set_child(self.disk_da)
        bot_box.append(bot_sw)

        # Classic Win7 color legend bar
        legend = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        legend.add_css_class("cp-disk-legend-bar")
        for css_cls, lbl_key in (
            ("cp-disk-swatch-primary", "diskmgmt.legend.primary"),
            ("cp-disk-swatch-efi", "diskmgmt.legend.efi"),
            ("cp-disk-swatch-extended", "diskmgmt.legend.extended"),
            ("cp-disk-swatch-unallocated", "diskmgmt.legend.unallocated"),
        ):
            item = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
            sw_box = Gtk.Box()
            sw_box.add_css_class("cp-disk-swatch")
            sw_box.add_css_class(css_cls)
            sw_box.set_valign(Gtk.Align.CENTER)
            item.append(sw_box)
            item.append(Gtk.Label(label=t(lbl_key)))
            legend.append(item)
        bot_box.append(legend)
        paned.set_end_child(bot_box)

        self.client_box.append(paned)

        # 4. Status bar
        sb = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        sb.add_css_class("cp-mmc-statusbar")
        self.status_lbl = Gtk.Label(label="", xalign=0.0)
        self.status_lbl.set_hexpand(True)
        self.status_lbl.set_ellipsize(Pango.EllipsizeMode.END)
        sb.append(self.status_lbl)
        self.client_box.append(sb)

    def _close_popover(self) -> None:
        if self._active_popover is not None:
            try:
                self._active_popover.popdown()
            except Exception:
                pass
            self._active_popover = None

    def _on_action_menu(self, anchor: Gtk.Button) -> None:
        t = self.i18n.t
        self._close_popover()
        pop = Win32MenuPopover(parent=anchor)
        has_mp = bool(self._selected_item and self._selected_item.get("mountpoint"))
        pop.add_item(t("diskmgmt.act.open"), callback=self.open_selected_mountpoint, sensitive=has_mp)
        pop.add_item(
            t("diskmgmt.act.props"),
            callback=self.open_selected_properties,
            sensitive=self._selected_item is not None,
        )
        pop.add_separator()
        pop.add_item(t("diskmgmt.act.refresh"), callback=self.refresh_async)
        self._active_popover = pop
        pop.popup()

    def _clear_vol_list(self) -> None:
        while True:
            child = self.vol_list.get_first_child()
            if child is None:
                break
            self.vol_list.remove(child)
        self._row_to_vol.clear()
        self._id_to_row.clear()

    def _update_toolbar_sensitivity(self) -> None:
        has_sel = self._selected_item is not None
        has_mp = bool(self._selected_item and self._selected_item.get("mountpoint") and self._selected_item.get("mountpoint") != "[SWAP]")
        self.btn_props.set_sensitive(has_sel)
        self.btn_open.set_sensitive(has_mp)

    def _render_data(self) -> None:
        t = self.i18n.t
        self._clear_vol_list()
        self._selected_id = None
        self._selected_item = None
        self._update_toolbar_sensitivity()

        disks = self._data.get("disks") or []
        volumes = self._data.get("volumes") or []

        for vol in volumes:
            row = Gtk.ListBoxRow()
            hbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            hbox.set_margin_start(4)
            hbox.set_margin_end(4)

            vals = (
                str(vol.get("display_name") or ""),
                t("diskmgmt.layout_simple"),
                t("diskmgmt.type_basic"),
                str(vol.get("fstype") or "—"),
                t(str(vol.get("status_key") or "diskmgmt.status_healthy")),
                str(vol.get("capacity_str") or "—"),
                str(vol.get("free_str") or "—"),
                str(vol.get("pct_free_str") or "—"),
            )
            for idx, (val, w) in enumerate(zip(vals, self._col_widths)):
                lbl = Gtk.Label(label=val, xalign=0.0)
                lbl.set_size_request(w, -1)
                lbl.set_ellipsize(Pango.EllipsizeMode.END)
                if w >= 150:
                    lbl.set_hexpand(True)
                hbox.append(lbl)
            row.set_child(hbox)
            vid = str(vol.get("id") or "")
            self._row_to_vol[row] = vol
            if vid:
                self._id_to_row[vid] = row
            self.vol_list.append(row)

        min_h = max(
            180,
            len(disks) * (self._DISK_ROW_HEIGHT + self._DISK_ROW_GAP) + self._PAD * 2,
        )
        self.disk_da.set_content_height(min_h)
        self.disk_da.queue_draw()

        if not self._data.get("available"):
            err = str(self._data.get("error") or "")
            self.status_lbl.set_text(
                t("diskmgmt.err_lsblk", error=err) if err else t("diskmgmt.no_disks")
            )
        elif not disks:
            self.status_lbl.set_text(t("diskmgmt.no_disks"))
        else:
            self.status_lbl.set_text(
                t("diskmgmt.status_summary", disks=len(disks), volumes=len(volumes))
            )

    def _on_vol_row_selected(self, _lb: Gtk.ListBox, row: Gtk.ListBoxRow | None) -> None:
        vol = self._row_to_vol.get(row) if row is not None else None
        self._selected_item = vol
        self._selected_id = str(vol.get("id")) if vol else None
        self._update_toolbar_sensitivity()
        self.disk_da.queue_draw()

    def _on_vol_row_activated(self, _lb: Gtk.ListBox, row: Gtk.ListBoxRow | None) -> None:
        vol = self._row_to_vol.get(row) if row is not None else None
        if vol is not None:
            self._selected_item = vol
            self._selected_id = str(vol.get("id"))
            self._update_toolbar_sensitivity()
            self.open_selected_properties()

    def _hit_test_block(self, x: float, y: float) -> dict[str, Any] | None:
        for rx, ry, rw, rh, part in self._block_rects:
            if rx <= x <= rx + rw and ry <= y <= ry + rh:
                return part
        return None

    def _select_block_item(self, part: dict[str, Any]) -> None:
        pid = str(part.get("id") or "")
        self._selected_item = part
        self._selected_id = pid
        row = self._id_to_row.get(pid)
        if row is not None:
            self.vol_list.select_row(row)
        self._update_toolbar_sensitivity()
        self.disk_da.queue_draw()

    def _on_map_left_click(self, _g: Gtk.GestureClick, n_press: int, x: float, y: float) -> None:
        part = self._hit_test_block(x, y)
        if part is None:
            return
        self._select_block_item(part)
        if n_press >= 2:
            self.open_selected_properties()

    def _on_map_right_click(self, _g: Gtk.GestureClick, _n_press: int, x: float, y: float) -> None:
        part = self._hit_test_block(x, y)
        if part is not None:
            self._select_block_item(part)
        t = self.i18n.t
        self._close_popover()
        pop = Win32MenuPopover(parent=self.disk_da)
        has_mp = bool(self._selected_item and self._selected_item.get("mountpoint") and self._selected_item.get("mountpoint") != "[SWAP]")
        pop.add_item(t("diskmgmt.act.open"), callback=self.open_selected_mountpoint, sensitive=has_mp)
        pop.add_item(
            t("diskmgmt.act.props"),
            callback=self.open_selected_properties,
            sensitive=self._selected_item is not None,
        )
        pop.add_separator()
        pop.add_item(t("diskmgmt.act.refresh"), callback=self.refresh_async)
        rect = Gdk.Rectangle()
        rect.x = int(x)
        rect.y = int(y)
        rect.width = 1
        rect.height = 1
        pop.set_pointing_to(rect)
        self._active_popover = pop
        pop.popup()

    def _draw_disk_map(self, _da: Gtk.DrawingArea, cr: Any, width: int, height: int) -> None:
        t = self.i18n.t
        self._block_rects = []

        # White canvas background
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.rectangle(0, 0, width, height)
        cr.fill()

        disks = self._data.get("disks") or []
        if not disks:
            cr.set_source_rgb(0.35, 0.40, 0.46)
            cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
            cr.set_font_size(12.0)
            cr.move_to(16, 32)
            cr.show_text(t("diskmgmt.no_disks"))
            return

        y = float(self._PAD)
        row_h = float(self._DISK_ROW_HEIGHT)
        left_w = float(self._LEFT_BOX_W)
        bar_x = float(self._PAD) + left_w + 8.0
        bar_w = max(200.0, float(width) - bar_x - float(self._PAD))

        for disk in disks:
            # 1. Left Win7 Disk Info Box (`Disk 0 / Basic / 476.94 GB / Online`)
            lx = float(self._PAD)
            cr.set_source_rgb(0.94, 0.94, 0.94)
            cr.rectangle(lx, y, left_w, row_h)
            cr.fill()
            cr.set_source_rgb(0.51, 0.53, 0.56)
            cr.set_line_width(1.0)
            cr.rectangle(lx + 0.5, y + 0.5, left_w - 1.0, row_h - 1.0)
            cr.stroke()

            # Mini hard drive glyph + green online dot
            cr.set_source_rgb(0.38, 0.44, 0.50)
            cr.rectangle(lx + 10, y + 14, 18, 12)
            cr.fill()
            cr.set_source_rgb(0.18, 0.65, 0.24)
            cr.arc(lx + 26, y + 25, 4.0, 0.0, 2.0 * math.pi)
            cr.fill()

            cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
            cr.set_font_size(11.5)
            cr.set_source_rgb(0.08, 0.11, 0.15)
            cr.move_to(lx + 36, y + 22)
            cr.show_text(t("diskmgmt.disk_label", index=disk.get("index", 0)))

            cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
            cr.set_font_size(10.5)
            cr.set_source_rgb(0.18, 0.22, 0.28)
            cr.move_to(lx + 36, y + 39)
            cr.show_text(t("diskmgmt.disk_basic"))
            cr.move_to(lx + 36, y + 55)
            cr.show_text(str(disk.get("size_str") or ""))
            cr.set_source_rgb(0.12, 0.48, 0.18)
            cr.move_to(lx + 36, y + 71)
            cr.show_text(t("diskmgmt.disk_online"))

            # 2. Right Partition Track Container
            cr.set_source_rgb(0.97, 0.98, 0.99)
            cr.rectangle(bar_x, y, bar_w, row_h)
            cr.fill()
            cr.set_source_rgb(0.55, 0.58, 0.62)
            cr.rectangle(bar_x + 0.5, y + 0.5, bar_w - 1.0, row_h - 1.0)
            cr.stroke()

            parts = disk.get("partitions") or []
            widths = compute_partition_bar_widths([_safe_int(p.get("size")) for p in parts], bar_w - 2.0)
            px = bar_x + 1.0
            for part, pw in zip(parts, widths):
                if pw <= 2.0:
                    continue
                inner_h = row_h - 2.0
                py = y + 1.0
                self._block_rects.append((px, py, pw, inner_h, part))

                # Partition white body
                cr.set_source_rgb(1.0, 1.0, 1.0)
                cr.rectangle(px, py, pw, inner_h)
                cr.fill()

                # Top classic Win7 color stripe (`#000080` / `#0078D7` / `#008000` / `#000000`)
                sr, sg, sb = _hex_to_rgb01(str(part.get("stripe_color") or "#000080"))
                cr.set_source_rgb(sr, sg, sb)
                cr.rectangle(px, py, pw, float(self._STRIPE_H))
                cr.fill()

                # Selected partition: classic Win7 45-degree diagonal hatch overlay
                is_sel = bool(self._selected_id and part.get("id") == self._selected_id)
                if is_sel:
                    cr.save()
                    cr.rectangle(px, py + float(self._STRIPE_H), pw, inner_h - float(self._STRIPE_H))
                    cr.clip()
                    cr.set_source_rgba(0.20, 0.48, 0.85, 0.24)
                    cr.set_line_width(1.2)
                    step = 7.0
                    span = pw + inner_h
                    off = -inner_h
                    while off < span:
                        cr.move_to(px + off, py + float(self._STRIPE_H))
                        cr.line_to(px + off + inner_h, py + inner_h)
                        off += step
                    cr.stroke()
                    cr.restore()

                # Partition border
                if is_sel:
                    cr.set_source_rgb(0.12, 0.45, 0.85)
                    cr.set_line_width(1.5)
                else:
                    cr.set_source_rgb(0.58, 0.62, 0.67)
                    cr.set_line_width(1.0)
                cr.rectangle(px + 0.5, py + 0.5, pw - 1.0, inner_h - 1.0)
                cr.stroke()

                # Clipped text inside partition block
                cr.save()
                cr.rectangle(px + 4.0, py + float(self._STRIPE_H) + 2.0, max(0.0, pw - 8.0), inner_h - float(self._STRIPE_H) - 4.0)
                cr.clip()

                cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
                cr.set_font_size(10.5)
                cr.set_source_rgb(0.08, 0.11, 0.15)
                line1 = t("diskmgmt.unallocated") if part.get("is_unallocated") else str(part.get("display_name") or part.get("name") or "")
                cr.move_to(px + 6.0, py + float(self._STRIPE_H) + 18.0)
                cr.show_text(line1)

                cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
                cr.set_font_size(10.0)
                cr.set_source_rgb(0.20, 0.25, 0.30)
                fs = str(part.get("fstype") or "")
                line2 = f"{part.get('capacity_str', '')} {fs}".strip()
                cr.move_to(px + 6.0, py + float(self._STRIPE_H) + 35.0)
                cr.show_text(line2)

                line3 = t(str(part.get("status_key") or "diskmgmt.status_healthy"))
                cr.set_source_rgb(0.32, 0.37, 0.43)
                cr.move_to(px + 6.0, py + float(self._STRIPE_H) + 52.0)
                cr.show_text(line3)
                cr.restore()

                px += pw

            y += row_h + float(self._DISK_ROW_GAP)

    def open_selected_mountpoint(self) -> None:
        t = self.i18n.t
        if not self._selected_item:
            return
        mp = str(self._selected_item.get("mountpoint") or "").strip()
        if not mp or mp == "[SWAP]":
            show_aero7_info_dialog(self, t("diskmgmt.title"), t("diskmgmt.not_mounted"))
            return
        spawn_detached(("~/.local/bin/aero7-explorer", "aero7-explorer", "nautilus"), (mp,))

    def open_selected_properties(self) -> Aero7VolumePropertiesDialog | None:
        if not self._selected_item:
            return None
        dlg = Aero7VolumePropertiesDialog(self, self._selected_item, i18n=self.i18n)
        dlg.present()
        return dlg

    def refresh_async(self) -> None:
        if self._loading or self._destroyed:
            return
        self._loading = True
        self.btn_refresh.set_sensitive(False)

        def _worker() -> None:
            fresh = collect_disks_and_volumes()

            def _apply() -> bool:
                self._loading = False
                if self._destroyed:
                    return False
                self._data = fresh
                self.btn_refresh.set_sensitive(True)
                self._render_data()
                return False

            GLib.idle_add(_apply)

        threading.Thread(target=_worker, daemon=True, name="aero7-diskmgmt-refresh").start()

    def _on_destroy(self, *_args: Any) -> None:
        self._destroyed = True
        self._close_popover()
        if self._cp_win is not None and getattr(self._cp_win, "_diskmgmt_dlg", None) is self:
            self._cp_win._diskmgmt_dlg = None


def open_disk_management_dialog(parent: Any | None) -> Aero7DiskManagementDialog:
    """Open or focus the singleton Windows 7 Disk Management dialog."""
    existing = getattr(parent, "_diskmgmt_dlg", None) if parent is not None else None
    if existing is not None:
        try:
            if not getattr(existing, "_destroyed", False):
                existing.present()
                return existing
        except Exception:
            pass
    dlg = Aero7DiskManagementDialog(parent)
    if parent is not None:
        parent._diskmgmt_dlg = dlg
    dlg.present()
    return dlg


__all__ = [
    "UNALLOCATED_MIN_BYTES",
    "WIN7_DISK_STRIPE_COLORS",
    "LSBLK_QUERY_ARGV",
    "format_disk_size",
    "classify_partition_stripe",
    "parse_lsblk_json",
    "collect_disks_and_volumes",
    "compute_partition_bar_widths",
    "Aero7VolumePropertiesDialog",
    "Aero7DiskManagementDialog",
    "open_disk_management_dialog",
]
