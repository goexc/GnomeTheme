#!/usr/bin/env python3
"""
Aero7 Control Panel - Native Windows 7 Device Manager (`devmgmt.msc`).

Pure Python stdlib Linux hardware collector + PyGObject GTK4 MMC dialog:
  - Pure deterministic parsers (Windows & Linux unit-test safe):
      * `parse_lspci_mm_output(text)`  (`lspci -mm -nn`)
      * `parse_lsusb_output(text)`     (`lsusb`)
      * `parse_cpuinfo_output(text)`   (`/proc/cpuinfo`)
      * `collect_sysfs_devices(sys_root)` (`/sys/class/{net,drm,block,input,sound,bluetooth}`)
      * `collect_hardware_devices(...)`
  - Authentic Win7 `Aero7DeviceManagerDialog(Aero7DialogWindow)`:
      * Toolbar: `Action`, `View`, `Scan for hardware changes` (async refresh), `Properties`
      * Collapsible Win7 hardware category tree
      * Nested `Aero7DevicePropertiesDialog(Aero7PropertySheetDialog)` with
        `General`, `Driver`, and `Details` (`PCI\\VEN_XXXX&DEV_YYYY` / `USB\\VID_XXXX&PID_YYYY`) tabs
"""

from __future__ import annotations

import os
import platform
import re
import shlex
import shutil
import socket
import subprocess
import threading
from pathlib import Path
from typing import Any, Callable, Sequence

_HAS_GTK = False

try:
    import gi

    gi.require_version("Gtk", "4.0")
    gi.require_version("Gdk", "4.0")
    gi.require_version("Pango", "1.0")
    from gi.repository import Gdk, GLib, Gtk, Pango  # noqa: E402

    from common.aero7_window import (  # noqa: E402
        Aero7DialogWindow,
        Aero7PropertySheetDialog,
        BaseI18n,
        Win32MenuPopover,
        load_aero7_gsettings,
        make_color_icon,
        normalize_lang,
    )
    from .. import ensure_controlpanel_css  # noqa: E402
    from ..cp_i18n import CP_STRINGS  # noqa: E402

    _HAS_GTK = True
except Exception:
    _HAS_GTK = False
    Gdk = None  # type: ignore[assignment]
    GLib = None  # type: ignore[assignment]
    Gtk = None  # type: ignore[assignment]
    Pango = None  # type: ignore[assignment]
    Aero7DialogWindow = object  # type: ignore[assignment,misc]
    Aero7PropertySheetDialog = object  # type: ignore[assignment,misc]
    Win32MenuPopover = None  # type: ignore[assignment]
    CP_STRINGS = {}  # type: ignore[assignment]

    def normalize_lang(code: str | None) -> str:
        low = (code or "en").lower().replace("_", "-")
        if low.startswith(("zh-tw", "zh-hk", "zh-hant")):
            return "zh-TW"
        if low.startswith("zh"):
            return "zh-CN"
        if low.startswith("ja"):
            return "ja"
        if low.startswith("ko"):
            return "ko"
        return "en"

    def load_aero7_gsettings() -> Any:
        return None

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
# Canonical Windows 7 Device Manager Categories
# ---------------------------------------------------------------------------

# (category_id, i18n_key, icon_name, always_core)
WIN7_DEVICE_CATEGORIES: tuple[tuple[str, str, str, bool], ...] = (
    ("computer", "devmgmt.cat.computer", "computer", True),
    ("bluetooth", "devmgmt.cat.bluetooth", "bluetooth-active", False),
    ("disk_drives", "devmgmt.cat.disk_drives", "drive-harddisk", True),
    ("display_adapters", "devmgmt.cat.display_adapters", "video-display", True),
    ("hid", "devmgmt.cat.hid", "input-gaming", True),
    ("keyboards", "devmgmt.cat.keyboards", "input-keyboard", True),
    ("mice", "devmgmt.cat.mice", "input-mouse", True),
    ("network_adapters", "devmgmt.cat.network_adapters", "network-wired", True),
    ("processors", "devmgmt.cat.processors", "preferences-system", True),
    ("sound_video", "devmgmt.cat.sound_video", "audio-card", True),
    ("system_devices", "devmgmt.cat.system_devices", "computer", False),
    ("usb_controllers", "devmgmt.cat.usb_controllers", "media-removable", True),
)

_CAT_META: dict[str, tuple[str, str, bool]] = {
    cid: (i18n_k, icon, is_core)
    for cid, i18n_k, icon, is_core in WIN7_DEVICE_CATEGORIES
}

_BRACKET_ID_RE = re.compile(r"^(.*?)\s*\[([0-9a-fA-F]{4})\]\s*$")
_LSUSB_LINE_RE = re.compile(
    r"^Bus\s+(\d+)\s+Device\s+(\d+):\s+ID\s+([0-9a-fA-F]{4}):([0-9a-fA-F]{4})\s*(.*)$"
)
_PCI_SLOT_RE = re.compile(r"^(?:([0-9a-fA-F]{4}):)?([0-9a-fA-F]{2}):([0-9a-fA-F]{2})\.([0-7])$")
_BLOCK_PHYS_RE = re.compile(r"^(?:sd[a-z]+|hd[a-z]+|vd[a-z]+|xvd[a-z]+|nvme\d+n\d+|mmcblk\d+|sr\d+)$")


# ---------------------------------------------------------------------------
# Pure Deterministic Parsers & Win7 Category Classification
# ---------------------------------------------------------------------------

def _split_name_and_hex_id(token: str) -> tuple[str, str]:
    """Split `'NVIDIA Corporation [10de]'` into `('NVIDIA Corporation', '10de')`."""
    raw = (token or "").strip()
    m = _BRACKET_ID_RE.match(raw)
    if m:
        return m.group(1).strip(), m.group(2).lower()
    return raw, ""


def _format_pci_location(slot: str) -> str:
    m = _PCI_SLOT_RE.match((slot or "").strip())
    if not m:
        return f"PCI slot {slot}" if slot else "PCI bus"
    bus = int(m.group(2), 16)
    dev = int(m.group(3), 16)
    fn = int(m.group(4), 16)
    return f"PCI bus {bus}, device {dev}, function {fn}"


def classify_pci_category(pci_class: str, class_id: str = "") -> str:
    """Map an `lspci` class name / 4-hex class code into a Win7 Device Manager category ID."""
    cid = (class_id or "").strip().lower()
    low = (pci_class or "").strip().lower()
    if cid.startswith("03") or any(k in low for k in ("vga", "3d controller", "display")):
        return "display_adapters"
    if cid.startswith("02") or any(k in low for k in ("ethernet", "network", "wi-fi", "wireless", "infiniband")):
        return "network_adapters"
    if cid.startswith("04") or any(k in low for k in ("audio", "sound", "multimedia")):
        return "sound_video"
    if cid == "0c03" or "usb controller" in low or "usb" in low:
        return "usb_controllers"
    if cid.startswith("01") or any(k in low for k in ("sata", "nvme", "storage", "raid", "scsi", "ide", "ahci")):
        return "disk_drives"
    if cid.startswith("09") or "keyboard" in low:
        return "keyboards"
    return "system_devices"


def classify_usb_category(description: str) -> str:
    """Map an `lsusb` device description into a Win7 Device Manager category ID."""
    low = (description or "").strip().lower()
    if any(k in low for k in ("keyboard", "kbd")):
        return "keyboards"
    if any(k in low for k in ("mouse", "trackball", "trackpad", "touchpad", "pointing")):
        return "mice"
    if any(k in low for k in ("bluetooth", "bt adapter")):
        return "bluetooth"
    if any(k in low for k in ("audio", "headset", "microphone", "webcam", "camera", "sound", "dac", "midi")):
        return "sound_video"
    if any(k in low for k in ("ethernet", "wireless", "wi-fi", "wifi", "wlan", "lan", "802.11", "network")):
        return "network_adapters"
    if any(k in low for k in ("mass storage", "flash drive", "card reader", "external hdd", "ssd", "disk")):
        return "disk_drives"
    if any(k in low for k in ("hid", "receiver", "unifying", "gamepad", "joystick", "controller", "tablet", "wacom")):
        return "hid"
    return "usb_controllers"


def parse_lspci_mm_output(text: str) -> list[dict[str, Any]]:
    """
    Parse `lspci -mm -nn` output into normalized Win7 Device Manager device dicts.

    Example line:
      01:00.0 "VGA compatible controller [0300]" "NVIDIA Corporation [10de]" "GM107 [GeForce GTX 750 Ti] [1380]" -ra2 "ASUSTeK [1043]" "GTX 750 Ti [84bb]"
    """
    devices: list[dict[str, Any]] = []
    for raw_line in (text or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        try:
            tokens = shlex.split(line)
        except ValueError:
            continue
        if len(tokens) < 4:
            continue

        slot = tokens[0]
        if not _PCI_SLOT_RE.match(slot):
            continue

        positional: list[str] = []
        revision = ""
        for tok in tokens[1:]:
            if tok.startswith("-r") and len(tok) > 2:
                revision = tok[2:].strip().upper()
                continue
            if tok.startswith("-"):
                continue
            positional.append(tok)

        if len(positional) < 3:
            continue

        cls_name, cls_id = _split_name_and_hex_id(positional[0])
        ven_name, ven_id = _split_name_and_hex_id(positional[1])
        dev_name, dev_id = _split_name_and_hex_id(positional[2])
        sub_ven_id = ""
        sub_dev_id = ""
        if len(positional) >= 5:
            _, sub_ven_id = _split_name_and_hex_id(positional[3])
            _, sub_dev_id = _split_name_and_hex_id(positional[4])

        category = classify_pci_category(cls_name, cls_id)
        ven_u = ven_id.upper() or "0000"
        dev_u = dev_id.upper() or "0000"
        hw_ids: list[str] = []
        if sub_ven_id and sub_dev_id and revision:
            hw_ids.append(f"PCI\\VEN_{ven_u}&DEV_{dev_u}&SUBSYS_{sub_dev_id.upper()}{sub_ven_id.upper()}&REV_{revision}")
        if revision:
            hw_ids.append(f"PCI\\VEN_{ven_u}&DEV_{dev_u}&REV_{revision}")
        hw_ids.append(f"PCI\\VEN_{ven_u}&DEV_{dev_u}")
        if cls_id:
            hw_ids.append(f"PCI\\CC_{cls_id.upper()}")

        display_name = dev_name or f"{ven_name} {cls_name}".strip() or f"PCI Device {slot}"
        if ven_name and ven_name.split()[0].lower() not in display_name.lower() and category in (
            "display_adapters",
            "network_adapters",
            "sound_video",
        ):
            display_name = f"{ven_name} {display_name}"

        full_slot = slot if len(slot.split(":")) == 3 else f"0000:{slot}"
        devices.append(
            {
                "id": f"pci:{full_slot}",
                "name": display_name,
                "category": category,
                "device_type": cls_name or "PCI Device",
                "manufacturer": ven_name or "Standard PCI Device",
                "location": _format_pci_location(slot),
                "slot": full_slot,
                "bus": "pci",
                "subsystem": "pci",
                "driver": "",
                "driver_path": "",
                "hardware_id": f"PCI\\VEN_{ven_u}&DEV_{dev_u}",
                "hardware_ids": hw_ids,
                "status": "ok",
            }
        )
    return devices


def parse_lsusb_output(text: str) -> list[dict[str, Any]]:
    """
    Parse `lsusb` output into normalized Win7 Device Manager device dicts.

    Example line:
      Bus 001 Device 003: ID 046d:c52b Logitech, Inc. Unifying Receiver
    """
    devices: list[dict[str, Any]] = []
    for raw_line in (text or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        m = _LSUSB_LINE_RE.match(line)
        if not m:
            continue
        bus_num, dev_num, vid, pid, desc = m.groups()
        vid_u = vid.upper()
        pid_u = pid.upper()
        desc_clean = (desc or "").strip() or f"USB Device {vid_u}:{pid_u}"
        category = classify_usb_category(desc_clean)

        # Heuristic manufacturer extraction (e.g. "Logitech, Inc. Unifying Receiver")
        manufacturer = "Generic USB Device"
        if "," in desc_clean:
            parts = desc_clean.split(" ", 2)
            manufacturer = " ".join(parts[:2]).rstrip(",")
        elif " " in desc_clean:
            manufacturer = desc_clean.split(" ", 1)[0]

        hw_id = f"USB\\VID_{vid_u}&PID_{pid_u}"
        devices.append(
            {
                "id": f"usb:{bus_num}:{dev_num}:{vid_u}:{pid_u}",
                "name": desc_clean,
                "category": category,
                "device_type": "USB Device",
                "manufacturer": manufacturer,
                "location": f"Port_#{int(dev_num):04d}.Hub_#{int(bus_num):04d}",
                "slot": f"{bus_num}:{dev_num}",
                "bus": "usb",
                "subsystem": "usb",
                "driver": "usb" if category == "usb_controllers" else "usbhid" if category in ("hid", "keyboards", "mice") else "usb",
                "driver_path": "/sys/bus/usb/drivers",
                "hardware_id": hw_id,
                "hardware_ids": [hw_id, f"USB\\VID_{vid_u}"],
                "status": "ok",
            }
        )
    return devices


def parse_cpuinfo_output(text: str) -> list[dict[str, Any]]:
    """Parse `/proc/cpuinfo` text into one Win7 `Processors` entry per logical CPU."""
    blocks: list[dict[str, str]] = []
    current: dict[str, str] = {}
    for raw_line in (text or "").splitlines():
        line = raw_line.strip()
        if not line:
            if current:
                blocks.append(current)
                current = {}
            continue
        if ":" not in line:
            continue
        k, v = line.split(":", 1)
        key = k.strip().lower()
        val = v.strip()
        if key == "processor" and "processor" in current:
            blocks.append(current)
            current = {}
        current[key] = val
    if current:
        blocks.append(current)

    devices: list[dict[str, Any]] = []
    for idx, blk in enumerate(blocks):
        if "processor" not in blk and "model name" not in blk:
            continue
        proc_id = blk.get("processor", str(idx))
        model_name = (
            blk.get("model name")
            or blk.get("hardware")
            or blk.get("cpu model")
            or f"Generic Processor {proc_id}"
        )
        vendor_id = blk.get("vendor_id", "GenuineIntel")
        family = blk.get("cpu family", "6")
        model_num = blk.get("model", "0")
        stepping = blk.get("stepping", "0")

        mfg = vendor_id
        if vendor_id == "GenuineIntel":
            mfg = "Intel"
        elif vendor_id == "AuthenticAMD":
            mfg = "AMD"

        hw_id = f"ACPI\\{vendor_id}_-_x86_Family_{family}_Model_{model_num}"
        devices.append(
            {
                "id": f"cpu:{proc_id}",
                "name": model_name,
                "category": "processors",
                "device_type": "Processors",
                "manufacturer": mfg,
                "location": f"Processor {proc_id}",
                "slot": f"cpu{proc_id}",
                "bus": "acpi",
                "subsystem": "cpu",
                "driver": "intel_pstate" if vendor_id == "GenuineIntel" else "acpi-cpufreq",
                "driver_path": f"/sys/devices/system/cpu/cpu{proc_id}",
                "hardware_id": hw_id,
                "hardware_ids": [
                    f"{hw_id}_Stepping_{stepping}",
                    hw_id,
                    f"ACPI\\{vendor_id}_-_x86",
                ],
                "status": "ok",
            }
        )
    return devices


def _read_text_safe(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return ""


def _parse_uevent(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    raw = _read_text_safe(path)
    for line in raw.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def _read_driver_symlink(dev_dir: Path) -> tuple[str, str]:
    drv_link = dev_dir / "driver"
    try:
        if drv_link.exists() or drv_link.is_symlink():
            target = drv_link.resolve()
            return target.name, str(target)
    except OSError:
        pass
    return "", ""


def _format_capacity_short(num_bytes: int) -> str:
    if num_bytes <= 0:
        return ""
    gib = num_bytes / (1024.0 ** 3)
    if gib >= 1024.0:
        return f"{gib / 1024.0:.2f} TB"
    if gib >= 1.0:
        return f"{gib:.1f} GB"
    return f"{num_bytes / (1024.0 ** 2):.0f} MB"


def collect_sysfs_devices(sys_root: Path = Path("/sys")) -> list[dict[str, Any]]:
    """
    Collect hardware devices & kernel driver bindings from `/sys/class/{net,drm,block,input,sound,bluetooth}`.
    Pure read-only inspection; safe on non-Linux hosts (returns `[]` if `sys_root` does not exist).
    """
    devices: list[dict[str, Any]] = []
    cls_root = sys_root / "class"
    if not cls_root.is_dir():
        return devices

    # 1. /sys/class/block — physical disks
    block_dir = cls_root / "block"
    if block_dir.is_dir():
        for entry in sorted(block_dir.iterdir(), key=lambda p: p.name):
            name = entry.name
            if not _BLOCK_PHYS_RE.match(name):
                continue
            dev_sub = entry / "device"
            model = _read_text_safe(dev_sub / "model")
            vendor = _read_text_safe(dev_sub / "vendor")
            sectors_s = _read_text_safe(entry / "size")
            size_bytes = int(sectors_s) * 512 if sectors_s.isdigit() else 0
            cap_str = _format_capacity_short(size_bytes)
            drv_name, drv_path = _read_driver_symlink(dev_sub)
            uevent = _parse_uevent(dev_sub / "uevent")
            if not drv_name:
                drv_name = uevent.get("DRIVER", "nvme" if name.startswith("nvme") else "sd")
            title_parts = [p for p in (vendor, model) if p]
            disp = " ".join(title_parts) if title_parts else f"Disk Drive ({name})"
            if cap_str and cap_str not in disp:
                disp = f"{disp} ({cap_str})"
            bus_tag = "NVME" if name.startswith("nvme") else "SCSI"
            prod_tok = re.sub(r"[^A-Za-z0-9_-]+", "_", (model or name).upper()).strip("_")[:32]
            ven_tok = re.sub(r"[^A-Za-z0-9_-]+", "_", (vendor or "GENERIC").upper()).strip("_")[:16]
            hw_id = f"{bus_tag}\\DISK&VEN_{ven_tok}&PROD_{prod_tok}"
            devices.append(
                {
                    "id": f"block:{name}",
                    "name": disp,
                    "category": "disk_drives",
                    "device_type": "Disk drives",
                    "manufacturer": vendor or "(Standard disk drives)",
                    "location": f"/dev/{name}",
                    "slot": uevent.get("PCI_SLOT_NAME", name),
                    "bus": "block",
                    "subsystem": "block",
                    "driver": drv_name,
                    "driver_path": drv_path or str(dev_sub),
                    "hardware_id": hw_id,
                    "hardware_ids": [hw_id, f"BLOCK\\{name.upper()}"],
                    "status": "ok",
                }
            )

    # 2. /sys/class/drm — display adapters (enrich PCI cards or add standalone)
    drm_dir = cls_root / "drm"
    if drm_dir.is_dir():
        for entry in sorted(drm_dir.iterdir(), key=lambda p: p.name):
            if not re.match(r"^card\d+$", entry.name):
                continue
            dev_sub = entry / "device"
            uevent = _parse_uevent(dev_sub / "uevent")
            drv_name, drv_path = _read_driver_symlink(dev_sub)
            drv_name = drv_name or uevent.get("DRIVER", "")
            pci_slot = uevent.get("PCI_SLOT_NAME", "")
            ven = _read_text_safe(dev_sub / "vendor").replace("0x", "").upper()
            dev = _read_text_safe(dev_sub / "device").replace("0x", "").upper()
            hw_id = f"PCI\\VEN_{ven}&DEV_{dev}" if ven and dev else f"DRM\\{entry.name.upper()}"
            devices.append(
                {
                    "id": f"drm:{entry.name}",
                    "name": f"Display Adapter ({drv_name or entry.name})",
                    "category": "display_adapters",
                    "device_type": "Display adapters",
                    "manufacturer": drv_name.upper() if drv_name else "Standard Display",
                    "location": _format_pci_location(pci_slot) if pci_slot else f"/dev/dri/{entry.name}",
                    "slot": pci_slot,
                    "bus": "pci" if pci_slot else "drm",
                    "subsystem": "drm",
                    "driver": drv_name or "drm",
                    "driver_path": drv_path or str(dev_sub),
                    "hardware_id": hw_id,
                    "hardware_ids": [hw_id],
                    "status": "ok",
                    "_enrichment_only": bool(pci_slot),
                }
            )

    # 3. /sys/class/net — network adapters
    net_dir = cls_root / "net"
    if net_dir.is_dir():
        for entry in sorted(net_dir.iterdir(), key=lambda p: p.name):
            if entry.name == "lo":
                continue
            dev_sub = entry / "device"
            uevent = _parse_uevent(dev_sub / "uevent")
            drv_name, drv_path = _read_driver_symlink(dev_sub)
            drv_name = drv_name or uevent.get("DRIVER", "")
            pci_slot = uevent.get("PCI_SLOT_NAME", "")
            mac = _read_text_safe(entry / "address")
            oper = _read_text_safe(entry / "operstate")
            is_wifi = (entry / "wireless").is_dir() or (entry / "phy80211").exists()
            ven = _read_text_safe(dev_sub / "vendor").replace("0x", "").upper()
            dev = _read_text_safe(dev_sub / "device").replace("0x", "").upper()
            hw_id = f"PCI\\VEN_{ven}&DEV_{dev}" if ven and dev else f"NET\\{entry.name.upper()}"
            devices.append(
                {
                    "id": f"net:{entry.name}",
                    "name": f"{'Wireless' if is_wifi else 'Ethernet'} Adapter ({entry.name})",
                    "category": "network_adapters",
                    "device_type": "Network adapters",
                    "manufacturer": drv_name or "Linux Networking",
                    "location": f"Interface {entry.name} ({mac or oper or 'net'})",
                    "slot": pci_slot,
                    "bus": "pci" if pci_slot else "net",
                    "subsystem": "net",
                    "driver": drv_name or "netdev",
                    "driver_path": drv_path or str(entry),
                    "hardware_id": hw_id,
                    "hardware_ids": [hw_id],
                    "status": "ok",
                    "_enrichment_only": bool(pci_slot),
                }
            )

    # 4. /sys/class/sound — audio cards
    snd_dir = cls_root / "sound"
    if snd_dir.is_dir():
        for entry in sorted(snd_dir.iterdir(), key=lambda p: p.name):
            if not re.match(r"^card\d+$", entry.name):
                continue
            dev_sub = entry / "device"
            uevent = _parse_uevent(dev_sub / "uevent")
            drv_name, drv_path = _read_driver_symlink(dev_sub)
            drv_name = drv_name or uevent.get("DRIVER", "snd")
            pci_slot = uevent.get("PCI_SLOT_NAME", "")
            card_id = _read_text_safe(entry / "id") or entry.name
            devices.append(
                {
                    "id": f"sound:{entry.name}",
                    "name": f"High Definition Audio Device ({card_id})",
                    "category": "sound_video",
                    "device_type": "Sound, video and game controllers",
                    "manufacturer": "ALSA / PipeWire",
                    "location": _format_pci_location(pci_slot) if pci_slot else f"ALSA {entry.name}",
                    "slot": pci_slot,
                    "bus": "pci" if pci_slot else "sound",
                    "subsystem": "sound",
                    "driver": drv_name,
                    "driver_path": drv_path or str(entry),
                    "hardware_id": f"SOUND\\{card_id.upper()}",
                    "hardware_ids": [f"SOUND\\{card_id.upper()}"],
                    "status": "ok",
                    "_enrichment_only": bool(pci_slot),
                }
            )

    # 5. /sys/class/input — keyboards, mice, HID
    inp_dir = cls_root / "input"
    if inp_dir.is_dir():
        for entry in sorted(inp_dir.iterdir(), key=lambda p: p.name):
            if not re.match(r"^input\d+$", entry.name):
                continue
            iname = _read_text_safe(entry / "name")
            if not iname:
                continue
            low = iname.lower()
            vid = _read_text_safe(entry / "id" / "vendor").upper().zfill(4)
            pid = _read_text_safe(entry / "id" / "product").upper().zfill(4)
            rel_cap = _read_text_safe(entry / "capabilities" / "rel")
            key_cap = _read_text_safe(entry / "capabilities" / "key")
            drv_name, drv_path = _read_driver_symlink(entry / "device")
            if any(k in low for k in ("mouse", "trackball", "touchpad", "pointer", "ps/2 generic mouse")) or (
                rel_cap and rel_cap != "0" and "keyboard" not in low
            ):
                cat = "mice"
                dtype = "Mice and other pointing devices"
            elif any(k in low for k in ("keyboard", "kbd", "at translated set 2")) or (
                len(key_cap) > 20 and "button" not in low and "video" not in low and "hda" not in low
            ):
                cat = "keyboards"
                dtype = "Keyboards"
            elif any(k in low for k in ("hid", "consumer", "system control", "gamepad", "joystick", "touchscreen", "tablet")):
                cat = "hid"
                dtype = "Human Interface Devices"
            else:
                continue
            hw_id = f"HID\\VID_{vid}&PID_{pid}" if vid != "0000" or pid != "0000" else f"INPUT\\{entry.name.upper()}"
            devices.append(
                {
                    "id": f"input:{entry.name}",
                    "name": iname,
                    "category": cat,
                    "device_type": dtype,
                    "manufacturer": "(Standard input devices)",
                    "location": f"Input subsystem ({entry.name})",
                    "slot": entry.name,
                    "bus": "input",
                    "subsystem": "input",
                    "driver": drv_name or "evdev",
                    "driver_path": drv_path or str(entry),
                    "hardware_id": hw_id,
                    "hardware_ids": [hw_id],
                    "status": "ok",
                }
            )

    # 6. /sys/class/bluetooth — Bluetooth controllers
    bt_dir = cls_root / "bluetooth"
    if bt_dir.is_dir():
        for entry in sorted(bt_dir.iterdir(), key=lambda p: p.name):
            if not entry.name.startswith("hci"):
                continue
            addr = _read_text_safe(entry / "address")
            drv_name, drv_path = _read_driver_symlink(entry / "device")
            devices.append(
                {
                    "id": f"bt:{entry.name}",
                    "name": f"Bluetooth Radio ({entry.name})",
                    "category": "bluetooth",
                    "device_type": "Bluetooth Radios",
                    "manufacturer": "BlueZ",
                    "location": addr or entry.name,
                    "slot": entry.name,
                    "bus": "bluetooth",
                    "subsystem": "bluetooth",
                    "driver": drv_name or "btusb",
                    "driver_path": drv_path or str(entry),
                    "hardware_id": f"BTH\\{entry.name.upper()}",
                    "hardware_ids": [f"BTH\\{entry.name.upper()}"],
                    "status": "ok",
                }
            )

    return devices


def _enrich_pci_drivers_from_sysfs(pci_devices: list[dict[str, Any]], sys_root: Path = Path("/sys")) -> None:
    pci_bus = sys_root / "bus" / "pci" / "devices"
    if not pci_bus.is_dir():
        return
    for dev in pci_devices:
        slot = dev.get("slot") or ""
        if not slot:
            continue
        dev_dir = pci_bus / slot
        if not dev_dir.exists():
            continue
        drv_name, drv_path = _read_driver_symlink(dev_dir)
        if drv_name:
            dev["driver"] = drv_name
            dev["driver_path"] = drv_path


def _run_probe_cmd(argv: Sequence[str], timeout: float = 4.0) -> str:
    if not argv or not shutil.which(argv[0]):
        return ""
    try:
        res = subprocess.run(
            list(argv),
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        return res.stdout or ""
    except (OSError, subprocess.SubprocessError):
        return ""


def collect_hardware_devices(
    *,
    lspci_text: str | None = None,
    lsusb_text: str | None = None,
    cpuinfo_text: str | None = None,
    sys_root: Path = Path("/sys"),
    hostname: str | None = None,
) -> dict[str, Any]:
    """
    Collect and group hardware devices into canonical Windows 7 Device Manager categories.
    Accepts optional raw text inputs for 100% deterministic unit testing on any OS.
    """
    host = hostname or socket.gethostname() or "localhost"
    arch = platform.machine() or "x86_64"
    pc_name = f"ACPI {'x64' if '64' in arch else arch}-based PC"

    all_devices: list[dict[str, Any]] = [
        {
            "id": "computer:acpi",
            "name": pc_name,
            "category": "computer",
            "device_type": "Computer",
            "manufacturer": "(Standard computers)",
            "location": host,
            "slot": "acpi",
            "bus": "acpi",
            "subsystem": "acpi",
            "driver": "acpi",
            "driver_path": "/sys/firmware/acpi",
            "hardware_id": f"ACPI\\{arch.upper()}_PC",
            "hardware_ids": [f"ACPI\\{arch.upper()}_PC"],
            "status": "ok",
        }
    ]

    # PCI devices (`lspci -mm -nn`)
    raw_pci = lspci_text if lspci_text is not None else _run_probe_cmd(("lspci", "-mm", "-nn"))
    pci_devs = parse_lspci_mm_output(raw_pci)
    if lspci_text is None:
        _enrich_pci_drivers_from_sysfs(pci_devs, sys_root=sys_root)

    # USB devices (`lsusb`)
    raw_usb = lsusb_text if lsusb_text is not None else _run_probe_cmd(("lsusb",))
    usb_devs = parse_lsusb_output(raw_usb)

    # Processors (`/proc/cpuinfo`)
    if cpuinfo_text is not None:
        raw_cpu = cpuinfo_text
    else:
        raw_cpu = _read_text_safe(Path("/proc/cpuinfo"))
    cpu_devs = parse_cpuinfo_output(raw_cpu)

    # Sysfs devices (`/sys/class/{net,drm,block,input,sound,bluetooth}`)
    sysfs_devs = collect_sysfs_devices(sys_root=sys_root)

    # Merge PCI + sysfs enrichment without duplicating PCI cards
    pci_by_slot: dict[str, dict[str, Any]] = {d["slot"]: d for d in pci_devs if d.get("slot")}
    merged_sysfs: list[dict[str, Any]] = []
    for sd in sysfs_devs:
        slot = sd.get("slot") or ""
        if slot and slot in pci_by_slot:
            target = pci_by_slot[slot]
            if sd.get("driver") and not target.get("driver"):
                target["driver"] = sd["driver"]
                target["driver_path"] = sd.get("driver_path", "")
            if sd.get("subsystem") == "net" and sd.get("location"):
                target["location"] = f"{target['location']} ({sd['location']})"
            continue
        sd_clean = {k: v for k, v in sd.items() if not k.startswith("_")}
        merged_sysfs.append(sd_clean)

    all_devices.extend(pci_devs)
    all_devices.extend(usb_devs)
    all_devices.extend(cpu_devs)
    all_devices.extend(merged_sysfs)

    # Group into canonical Win7 category order
    grouped: dict[str, list[dict[str, Any]]] = {cid: [] for cid, _, _, _ in WIN7_DEVICE_CATEGORIES}
    for dev in all_devices:
        cat = dev.get("category", "system_devices")
        if cat not in grouped:
            cat = "system_devices"
        grouped[cat].append(dev)

    categories: list[dict[str, Any]] = []
    for cid, i18n_key, icon_name, is_core in WIN7_DEVICE_CATEGORIES:
        devs = grouped[cid]
        if cid != "processors":
            devs.sort(key=lambda d: str(d.get("name", "")).lower())
        categories.append(
            {
                "id": cid,
                "name_key": i18n_key,
                "icon": icon_name,
                "is_core": is_core,
                "devices": devs,
            }
        )

    return {
        "hostname": host,
        "categories": categories,
        "devices": all_devices,
        "total_devices": len(all_devices),
    }


# ---------------------------------------------------------------------------
# Nested Win7 Device Properties Sheet (`General` / `Driver` / `Details`)
# ---------------------------------------------------------------------------

def _resolve_cp_i18n(parent: Any | None = None, i18n: Any | None = None) -> BaseI18n:
    if i18n is not None and hasattr(i18n, "t"):
        return i18n
    parent_i18n = getattr(parent, "i18n", None)
    if parent_i18n is not None and hasattr(parent_i18n, "t"):
        return parent_i18n
    gs = getattr(parent, "gsettings", None) if parent is not None else load_aero7_gsettings()
    return BaseI18n(CP_STRINGS, gs)


class Aero7DevicePropertiesDialog(Aero7PropertySheetDialog):
    """Nested Windows 7 Device Properties modal (`General`, `Driver`, `Details`)."""

    def __init__(
        self,
        parent: Any | None,
        device: dict[str, Any],
        *,
        i18n: Any | None = None,
    ) -> None:
        if not _HAS_GTK:
            raise RuntimeError("GTK4 / PyGObject is required to instantiate Aero7DevicePropertiesDialog")
        ensure_controlpanel_css()
        self.i18n = _resolve_cp_i18n(parent, i18n)
        self.device = dict(device)
        t = self.i18n.t
        cat_meta = _CAT_META.get(str(self.device.get("category", "")), ("devmgmt.cat.system_devices", "computer", False))
        self._cat_icon = cat_meta[1]
        self._cat_label = t(cat_meta[0])

        super().__init__(
            parent,
            title=t("devmgmt.prop.title", name=self.device.get("name", t("devmgmt.unknown"))),
            icon_name=self._cat_icon,
            width=450,
            height=450,
            modal=True,
            resizable=False,
            ok_label=t("devmgmt.prop.ok"),
            cancel_label=t("devmgmt.prop.cancel"),
            show_apply=False,
        )
        self.add_css_class("cp-devmgmt-props-dialog")
        self._detail_tv: Any | None = None

        self.add_tab(t("devmgmt.prop.tab.general"), self._build_general_tab())
        self.add_tab(t("devmgmt.prop.tab.driver"), self._build_driver_tab())
        self.add_tab(t("devmgmt.prop.tab.details"), self._build_details_tab())

    def _make_header(self) -> Gtk.Box:
        hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        hdr.set_margin_bottom(6)
        hdr.append(make_color_icon(self._cat_icon, 32, "cp-cat-icon", fallback="computer"))
        title = Gtk.Label(label=str(self.device.get("name") or ""), xalign=0.0)
        title.add_css_class("cp-field-val-strong")
        title.set_wrap(True)
        title.set_selectable(True)
        title.set_hexpand(True)
        hdr.append(title)
        return hdr

    def _kv_row(self, key_label: str, val_text: str) -> Gtk.Box:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        kl = Gtk.Label(label=key_label, xalign=0.0)
        kl.add_css_class("cp-field-key")
        kl.set_size_request(126, -1)
        kl.set_valign(Gtk.Align.START)
        vl = Gtk.Label(label=val_text, xalign=0.0)
        vl.add_css_class("cp-field-val")
        vl.set_wrap(True)
        vl.set_selectable(True)
        vl.set_hexpand(True)
        row.append(kl)
        row.append(vl)
        return row

    def _build_general_tab(self) -> Gtk.Widget:
        t = self.i18n.t
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        page.append(self._make_header())
        page.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))

        page.append(self._kv_row(t("devmgmt.prop.type"), self._cat_label))
        page.append(
            self._kv_row(
                t("devmgmt.prop.manufacturer"),
                str(self.device.get("manufacturer") or t("devmgmt.unknown")),
            )
        )
        page.append(
            self._kv_row(
                t("devmgmt.prop.location"),
                str(self.device.get("location") or t("devmgmt.unknown")),
            )
        )

        grp, inner = self.make_groupbox(t("devmgmt.prop.status_group"))
        status_lbl = Gtk.Label(label=t("devmgmt.prop.status_ok"), xalign=0.0)
        status_lbl.set_wrap(True)
        status_lbl.set_selectable(True)
        inner.append(status_lbl)
        page.append(grp)
        return page

    def _build_driver_tab(self) -> Gtk.Widget:
        t = self.i18n.t
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        page.append(self._make_header())
        page.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))

        drv = str(self.device.get("driver") or "").strip()
        drv_path = str(self.device.get("driver_path") or "").strip()
        subsys = str(self.device.get("subsystem") or self.device.get("bus") or "").strip()

        page.append(
            self._kv_row(
                t("devmgmt.prop.driver_provider"),
                "Linux Kernel" if drv else str(self.device.get("manufacturer") or t("devmgmt.unknown")),
            )
        )
        page.append(self._kv_row(t("devmgmt.prop.kernel_module"), drv or t("devmgmt.none")))
        page.append(self._kv_row(t("devmgmt.prop.driver_path"), drv_path or t("devmgmt.none")))
        page.append(self._kv_row(t("devmgmt.prop.subsystem"), subsys or t("devmgmt.unknown")))
        return page

    def _build_details_tab(self) -> Gtk.Widget:
        t = self.i18n.t
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        page.append(self._make_header())

        prop_lbl = Gtk.Label(label=t("devmgmt.prop.property"), xalign=0.0)
        prop_lbl.add_css_class("cp-field-key")
        page.append(prop_lbl)

        hw_ids = self.device.get("hardware_ids") or []
        if not hw_ids and self.device.get("hardware_id"):
            hw_ids = [str(self.device["hardware_id"])]

        detail_entries: list[tuple[str, str]] = [
            (t("devmgmt.prop.detail_hwids"), "\n".join(str(x) for x in hw_ids) or t("devmgmt.none")),
            (t("devmgmt.prop.detail_desc"), str(self.device.get("name") or t("devmgmt.unknown"))),
            (t("devmgmt.prop.detail_location"), str(self.device.get("location") or t("devmgmt.unknown"))),
            (t("devmgmt.prop.detail_driver"), str(self.device.get("driver") or t("devmgmt.none"))),
            (
                t("devmgmt.prop.detail_subsystem"),
                str(self.device.get("subsystem") or self.device.get("bus") or t("devmgmt.unknown")),
            ),
        ]

        dd = Gtk.DropDown.new_from_strings([lbl for lbl, _ in detail_entries])
        dd.set_selected(0)
        page.append(dd)

        val_lbl = Gtk.Label(label=t("devmgmt.prop.value"), xalign=0.0)
        val_lbl.add_css_class("cp-field-key")
        page.append(val_lbl)

        sunken = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        sunken.add_css_class("cp-mmc-sunken")
        sunken.set_vexpand(True)

        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        sw.set_min_content_height(150)
        sw.set_vexpand(True)

        tv = Gtk.TextView()
        tv.set_editable(False)
        tv.set_cursor_visible(False)
        tv.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        tv.set_top_margin(6)
        tv.set_bottom_margin(6)
        tv.set_left_margin(8)
        tv.set_right_margin(8)
        tv.get_buffer().set_text(detail_entries[0][1])
        self._detail_tv = tv
        sw.set_child(tv)
        sunken.append(sw)
        page.append(sunken)

        def _on_prop_changed(_dd: Gtk.DropDown, _pspec: Any) -> None:
            idx = int(_dd.get_selected())
            if 0 <= idx < len(detail_entries):
                tv.get_buffer().set_text(detail_entries[idx][1])

        dd.connect("notify::selected", _on_prop_changed)
        return page


# ---------------------------------------------------------------------------
# Authentic Win7 Device Manager MMC Dialog (`Aero7DeviceManagerDialog`)
# ---------------------------------------------------------------------------

class Aero7DeviceManagerDialog(Aero7DialogWindow):
    """Authentic Windows 7 Device Manager (`devmgmt.msc`) backed by live Linux hardware probes."""

    def __init__(
        self,
        parent: Any | None,
        *,
        i18n: Any | None = None,
        initial_data: dict[str, Any] | None = None,
    ) -> None:
        if not _HAS_GTK:
            raise RuntimeError("GTK4 / PyGObject is required to instantiate Aero7DeviceManagerDialog")
        ensure_controlpanel_css()
        self._cp_win = parent
        self.i18n = _resolve_cp_i18n(parent, i18n)
        t = self.i18n.t

        super().__init__(
            parent,
            title=t("devmgmt.title"),
            icon_name="computer",
            width=760,
            height=540,
            modal=False,
            resizable=True,
            white_client=False,
        )
        self.add_css_class("cp-devmgmt-dialog")

        self._destroyed: bool = False
        self._scanning: bool = False
        self._show_empty_categories: bool = False
        self._filter_text: str = ""
        self._expanded_cats: set[str] = {
            "display_adapters",
            "network_adapters",
            "disk_drives",
            "processors",
            "sound_video",
        }
        self._row_meta: dict[Any, dict[str, Any]] = {}
        self._selected_device: dict[str, Any] | None = None
        self._active_popover: Any | None = None
        self._data: dict[str, Any] = initial_data if initial_data is not None else collect_hardware_devices()

        self._build_ui()
        self._rebuild_tree()
        self.connect("destroy", self._on_destroy)

    def _build_ui(self) -> None:
        t = self.i18n.t

        # 1. Classic MMC Menu bar (`Action`, `View`)
        menubar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        menubar.add_css_class("cp-mmc-menubar")

        btn_action = Gtk.Button(label=t("devmgmt.menu.action"))
        btn_action.add_css_class("cp-mmc-menu-btn")
        btn_action.connect("clicked", self._on_action_menu)
        menubar.append(btn_action)

        btn_view = Gtk.Button(label=t("devmgmt.menu.view"))
        btn_view.add_css_class("cp-mmc-menu-btn")
        btn_view.connect("clicked", self._on_view_menu)
        menubar.append(btn_view)
        self.client_box.append(menubar)

        # 2. Classic MMC Toolbar (`Scan for hardware changes`, `Properties`, live filter)
        toolbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        toolbar.add_css_class("cp-mmc-toolbar")

        self.btn_scan = Gtk.Button()
        self.btn_scan.add_css_class("cp-mmc-tool-btn")
        scan_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        scan_box.append(make_color_icon("view-refresh", 16, "cp-tool-icon", fallback="view-refresh-symbolic"))
        scan_box.append(Gtk.Label(label=t("devmgmt.act.scan")))
        self.btn_scan.set_child(scan_box)
        self.btn_scan.connect("clicked", lambda _b: self.scan_hardware_async())
        toolbar.append(self.btn_scan)

        self.btn_props = Gtk.Button()
        self.btn_props.add_css_class("cp-mmc-tool-btn")
        props_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        props_box.append(make_color_icon("document-properties", 16, "cp-tool-icon", fallback="preferences-system"))
        props_box.append(Gtk.Label(label=t("devmgmt.act.props")))
        self.btn_props.set_child(props_box)
        self.btn_props.set_sensitive(False)
        self.btn_props.connect("clicked", lambda _b: self.open_selected_properties())
        toolbar.append(self.btn_props)

        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        toolbar.append(spacer)

        self.filter_entry = Gtk.Entry()
        self.filter_entry.set_placeholder_text(t("devmgmt.search_placeholder"))
        self.filter_entry.set_width_chars(24)
        self.filter_entry.connect("changed", self._on_filter_changed)
        toolbar.append(self.filter_entry)
        self.client_box.append(toolbar)

        # 3. Main sunken white tree view
        sunken = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        sunken.add_css_class("cp-mmc-sunken")
        sunken.set_vexpand(True)
        sunken.set_hexpand(True)
        sunken.set_margin_top(4)
        sunken.set_margin_bottom(4)
        sunken.set_margin_start(4)
        sunken.set_margin_end(4)

        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        sw.set_vexpand(True)
        sw.set_hexpand(True)

        self.tree_list = Gtk.ListBox()
        self.tree_list.add_css_class("cp-mmc-tree")
        self.tree_list.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.tree_list.connect("row-selected", self._on_row_selected)
        self.tree_list.connect("row-activated", self._on_row_activated)
        sw.set_child(self.tree_list)
        sunken.append(sw)
        self.client_box.append(sunken)

        # 4. Status bar
        status_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        status_bar.add_css_class("cp-mmc-statusbar")
        self.status_lbl = Gtk.Label(label="", xalign=0.0)
        self.status_lbl.set_hexpand(True)
        self.status_lbl.set_ellipsize(Pango.EllipsizeMode.END)
        status_bar.append(self.status_lbl)
        self.client_box.append(status_bar)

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
        pop.add_item(t("devmgmt.act.scan"), callback=self.scan_hardware_async)
        pop.add_separator()
        pop.add_item(
            t("devmgmt.act.props"),
            callback=self.open_selected_properties,
            sensitive=self._selected_device is not None,
        )
        self._active_popover = pop
        pop.popup()

    def _on_view_menu(self, anchor: Gtk.Button) -> None:
        t = self.i18n.t
        self._close_popover()
        pop = Win32MenuPopover(parent=anchor)
        pop.add_item(f"✓  {t('devmgmt.view.by_type')}", callback=lambda: None)
        mark = "✓  " if self._show_empty_categories else "    "
        pop.add_item(f"{mark}{t('devmgmt.view.show_empty')}", callback=self._toggle_show_empty)
        self._active_popover = pop
        pop.popup()

    def _toggle_show_empty(self) -> None:
        self._show_empty_categories = not self._show_empty_categories
        self._rebuild_tree()

    def _on_filter_changed(self, entry: Gtk.Entry) -> None:
        self._filter_text = (entry.get_text() or "").strip().lower()
        self._rebuild_tree()

    def _clear_tree(self) -> None:
        while True:
            child = self.tree_list.get_first_child()
            if child is None:
                break
            self.tree_list.remove(child)
        self._row_meta.clear()

    def _rebuild_tree(self) -> None:
        t = self.i18n.t
        self._clear_tree()
        self._selected_device = None
        self.btn_props.set_sensitive(False)

        host = str(self._data.get("hostname") or "localhost")
        # Root computer row
        root_row = Gtk.ListBoxRow()
        root_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        root_box.set_margin_start(4)
        root_box.append(make_color_icon("computer", 16, "cp-tree-icon", fallback="computer"))
        rl = Gtk.Label(label=host, xalign=0.0)
        rl.add_css_class("cp-mmc-root-lbl")
        root_box.append(rl)
        root_row.set_child(root_box)
        self._row_meta[root_row] = {"kind": "root"}
        self.tree_list.append(root_row)

        flt = self._filter_text
        shown_devices = 0

        for cat in self._data.get("categories") or []:
            cid = str(cat.get("id", ""))
            devs = list(cat.get("devices") or [])
            if flt:
                devs = [
                    d
                    for d in devs
                    if flt in str(d.get("name", "")).lower()
                    or flt in str(d.get("manufacturer", "")).lower()
                    or flt in str(d.get("driver", "")).lower()
                    or flt in str(d.get("hardware_id", "")).lower()
                ]
            if not devs and not (self._show_empty_categories and not flt and cat.get("is_core")):
                continue

            is_open = bool(flt) or (cid in self._expanded_cats)
            cat_row = Gtk.ListBoxRow()
            cat_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            cat_box.set_margin_start(18)
            chev = Gtk.Label(label="▾" if is_open else "▸")
            chev.set_size_request(12, -1)
            cat_box.append(chev)
            cat_box.append(make_color_icon(str(cat.get("icon", "computer")), 16, "cp-tree-icon", fallback="computer"))
            cl = Gtk.Label(label=f"{t(str(cat.get('name_key', cid)))} ({len(devs)})", xalign=0.0)
            cl.add_css_class("cp-mmc-cat-lbl")
            cat_box.append(cl)
            cat_row.set_child(cat_box)
            self._row_meta[cat_row] = {"kind": "category", "cat_id": cid}
            self.tree_list.append(cat_row)

            if is_open:
                for dev in devs:
                    shown_devices += 1
                    dev_row = Gtk.ListBoxRow()
                    dev_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
                    dev_box.set_margin_start(44)
                    dev_box.append(
                        make_color_icon(str(cat.get("icon", "computer")), 16, "cp-tree-icon", fallback="computer")
                    )
                    dl = Gtk.Label(label=str(dev.get("name", "")), xalign=0.0)
                    dl.add_css_class("cp-mmc-dev-lbl")
                    dl.set_ellipsize(Pango.EllipsizeMode.END)
                    dl.set_hexpand(True)
                    dev_box.append(dl)
                    dev_row.set_child(dev_box)
                    self._row_meta[dev_row] = {"kind": "device", "device": dev}
                    self.tree_list.append(dev_row)
            else:
                shown_devices += len(devs)

        total = int(self._data.get("total_devices", shown_devices))
        self.status_lbl.set_text(t("devmgmt.status_summary", count=shown_devices if flt else total))

    def _on_row_selected(self, _lb: Gtk.ListBox, row: Gtk.ListBoxRow | None) -> None:
        t = self.i18n.t
        meta = self._row_meta.get(row) if row is not None else None
        if meta and meta.get("kind") == "device":
            self._selected_device = meta["device"]
            self.btn_props.set_sensitive(True)
            self.status_lbl.set_text(
                t("devmgmt.status_selected", name=self._selected_device.get("name", ""))
            )
        else:
            self._selected_device = None
            self.btn_props.set_sensitive(False)
            self.status_lbl.set_text(
                t("devmgmt.status_summary", count=int(self._data.get("total_devices", 0)))
            )

    def _on_row_activated(self, _lb: Gtk.ListBox, row: Gtk.ListBoxRow | None) -> None:
        meta = self._row_meta.get(row) if row is not None else None
        if not meta:
            return
        kind = meta.get("kind")
        if kind == "category":
            cid = str(meta.get("cat_id", ""))
            if cid in self._expanded_cats:
                self._expanded_cats.discard(cid)
            else:
                self._expanded_cats.add(cid)
            self._rebuild_tree()
        elif kind == "device":
            self._selected_device = meta["device"]
            self.open_selected_properties()

    def open_selected_properties(self) -> Aero7DevicePropertiesDialog | None:
        if self._selected_device is None:
            return None
        dlg = Aero7DevicePropertiesDialog(self, self._selected_device, i18n=self.i18n)
        dlg.present()
        return dlg

    def scan_hardware_async(self) -> None:
        if self._scanning or self._destroyed:
            return
        self._scanning = True
        self.btn_scan.set_sensitive(False)
        self.status_lbl.set_text(self.i18n.t("devmgmt.scanning"))

        def _worker() -> None:
            fresh = collect_hardware_devices()

            def _apply() -> bool:
                self._scanning = False
                if self._destroyed:
                    return False
                self._data = fresh
                self.btn_scan.set_sensitive(True)
                self._rebuild_tree()
                return False

            GLib.idle_add(_apply)

        threading.Thread(target=_worker, daemon=True, name="aero7-devmgmt-scan").start()

    def _on_destroy(self, *_args: Any) -> None:
        self._destroyed = True
        self._close_popover()
        if self._cp_win is not None and getattr(self._cp_win, "_devmgmt_dlg", None) is self:
            self._cp_win._devmgmt_dlg = None


def open_device_manager_dialog(parent: Any | None) -> Aero7DeviceManagerDialog:
    """Open or focus the singleton Windows 7 Device Manager dialog."""
    existing = getattr(parent, "_devmgmt_dlg", None) if parent is not None else None
    if existing is not None:
        try:
            if not getattr(existing, "_destroyed", False):
                existing.present()
                return existing
        except Exception:
            pass
    dlg = Aero7DeviceManagerDialog(parent)
    if parent is not None:
        parent._devmgmt_dlg = dlg
    dlg.present()
    return dlg


__all__ = [
    "WIN7_DEVICE_CATEGORIES",
    "classify_pci_category",
    "classify_usb_category",
    "parse_lspci_mm_output",
    "parse_lsusb_output",
    "parse_cpuinfo_output",
    "collect_sysfs_devices",
    "collect_hardware_devices",
    "Aero7DevicePropertiesDialog",
    "Aero7DeviceManagerDialog",
    "open_device_manager_dialog",
]
