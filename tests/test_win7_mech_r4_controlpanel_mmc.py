#!/usr/bin/env python3
"""
Track R4-4 (Control Panel MMC Applets, Native Firewall & System Protection)
Unit & Contract Test Suite.

Pure Python standard library `unittest` (zero GTK display server, zero third-party pip deps;
runs identically on Windows dev hosts and AlmaLinux 10).

Covers:
  1. Native Device Manager (`devmgmt_dialog.py`):
     `parse_lspci_mm_output`, `parse_lsusb_output`, `parse_cpuinfo_output`,
     `collect_sysfs_devices`, `collect_hardware_devices`, & Win7 category mapping.
  2. Native Disk Management (`diskmgmt_dialog.py`):
     `parse_lsblk_json`, unallocated-space gap calculation (> 16 MiB), `statvfs` free-space math,
     Win7 partition stripe classification (`#000080`, `#0078D7`, `#008000`, `#000000`),
     proportional bar widths, and zero destructive disk command guard.
  3. Native Windows Firewall (`firewall_dialog.py` + `pages/system_pages.py`):
     `parse_firewall_cmd_list_all`, `parse_firewall_cmd_active_zones`, `query_firewalld_status`
     (running / not running / unprivileged / unavailable), validators & `pkexec` command builders.
  4. System Protection (`sysdm_dialog.py`):
     `parse_snapper_list`, `parse_timeshift_list`, `parse_btrfs_subvolume_list`,
     `parse_lvm_snapshots`, `detect_restore_providers` (active + honest no-provider state),
     and `pkexec` create/configure command builders.
  5. Wiring & Routing:
     `aero7_run.py` (`devmgmt.msc`, `diskmgmt.msc`, `firewall.cpl`, `wf.msc`),
     Control Panel `--dialog=` CLI dispatch, `_CP_ADDRESS_ROUTES`, and search index.
  6. Cross-Cutting Permanent Locks:
     100% 5-language `cp_i18n.py` key + `{placeholder}` parity, ZERO screensaver strings/symbols,
     ZERO `XDG_RUNTIME_DIR=` in `pkexec` invocations, pure Unix LF, and zero third-party pip imports.
"""

from __future__ import annotations

import ast
import importlib
import json
import re
import sys
import tempfile
import types
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
APPS_DIR = SRC_DIR / "apps"
CP_DIR = APPS_DIR / "controlpanel"
RUN_DIR = APPS_DIR / "run"

LANGS = ("en", "zh-CN", "zh-TW", "ja", "ko")
PLACEHOLDER_RE = re.compile(r"\{([a-zA-Z_][a-zA-Z0-9_]*)(?:[^}]*)\}")


def _make_headless_gi_cairo_stubs() -> dict[str, types.ModuleType]:
    class _DummyWidget:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        def __getattr__(self, _name: str) -> Any:
            return lambda *_a, **_kw: None

    class _DummyGObject:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

    class _DummyDisplay:
        @staticmethod
        def get_default() -> None:
            return None

    gtk_mod = types.SimpleNamespace(
        Application=_DummyWidget,
        ApplicationWindow=_DummyWidget,
        Window=_DummyWidget,
        Popover=_DummyWidget,
        Box=_DummyWidget,
        Paned=_DummyWidget,
        Frame=_DummyWidget,
        Notebook=_DummyWidget,
        DrawingArea=_DummyWidget,
        CheckButton=_DummyWidget,
        Button=_DummyWidget,
        ToggleButton=_DummyWidget,
        Label=_DummyWidget,
        Image=_DummyWidget,
        Entry=_DummyWidget,
        PasswordEntry=_DummyWidget,
        TextView=_DummyWidget,
        ProgressBar=_DummyWidget,
        ScrolledWindow=_DummyWidget,
        ListBox=_DummyWidget,
        ListBoxRow=_DummyWidget,
        DropDown=_DummyWidget,
        Scale=_DummyWidget,
        Separator=_DummyWidget,
        SpinButton=_DummyWidget,
        Overlay=_DummyWidget,
        Expander=_DummyWidget,
        ColumnView=_DummyWidget,
        ColumnViewColumn=_DummyWidget,
        SignalListItemFactory=_DummyWidget,
        CustomFilter=_DummyWidget,
        FilterListModel=_DummyWidget,
        SingleSelection=_DummyWidget,
        GestureClick=_DummyWidget,
        EventControllerKey=_DummyWidget,
        CssProvider=_DummyWidget,
        StyleContext=types.SimpleNamespace(add_provider_for_display=lambda *_a, **_kw: None),
        IconTheme=types.SimpleNamespace(get_for_display=lambda _d: None),
        StringList=types.SimpleNamespace(new=lambda items: list(items)),
        Adjustment=_DummyWidget,
        Widget=_DummyWidget,
        Orientation=types.SimpleNamespace(HORIZONTAL=0, VERTICAL=1),
        Align=types.SimpleNamespace(FILL=0, START=1, END=2, CENTER=3),
        PolicyType=types.SimpleNamespace(ALWAYS=0, AUTOMATIC=1, NEVER=2),
        SelectionMode=types.SimpleNamespace(NONE=0, SINGLE=1),
        PositionType=types.SimpleNamespace(LEFT=0, RIGHT=1, TOP=2, BOTTOM=3),
        WrapMode=types.SimpleNamespace(WORD=0, CHAR=1, WORD_CHAR=2),
        FilterChange=types.SimpleNamespace(DIFFERENT=0),
        Ordering=types.SimpleNamespace(SMALLER=-1, EQUAL=0, LARGER=1),
        INVALID_LIST_POSITION=0xFFFFFFFF,
        STYLE_PROVIDER_PRIORITY_USER=800,
    )
    gdk_mod = types.SimpleNamespace(
        Display=_DummyDisplay,
        Rectangle=_DummyWidget,
        ModifierType=types.SimpleNamespace(CONTROL_MASK=1, SHIFT_MASK=2, ALT_MASK=4, SUPER_MASK=8),
    )
    gio_mod = types.SimpleNamespace(
        Settings=_DummyWidget,
        SettingsSchemaSource=types.SimpleNamespace(get_default=lambda: None),
        ListStore=types.SimpleNamespace(new=lambda *_a: _DummyWidget()),
        File=types.SimpleNamespace(new_for_path=lambda p: p, new_for_uri=lambda u: u),
        ApplicationFlags=types.SimpleNamespace(HANDLES_COMMAND_LINE=1),
        ApplicationCommandLine=_DummyWidget,
        AppInfo=types.SimpleNamespace(
            get_default_for_type=lambda *_a, **_kw: None,
            get_all_for_type=lambda *_a, **_kw: [],
            get_all=lambda *_a, **_kw: [],
        ),
        AsyncResult=_DummyWidget,
    )
    glib_mod = types.SimpleNamespace(
        idle_add=lambda fn, *a: (fn(*a), 0)[1] if callable(fn) else 0,
        timeout_add=lambda *_a, **_kw: 1,
        timeout_add_seconds=lambda *_a, **_kw: 1,
        source_remove=lambda *_a, **_kw: True,
    )
    gobject_mod = types.SimpleNamespace(Object=_DummyGObject)
    pango_mod = types.SimpleNamespace(
        EllipsizeMode=types.SimpleNamespace(NONE=0, START=1, MIDDLE=2, END=3),
    )
    pixbuf_mod = types.SimpleNamespace(Pixbuf=_DummyWidget)

    gi_mod = types.ModuleType("gi")
    gi_mod.require_version = lambda *_a, **_kw: None  # type: ignore[attr-defined]
    repo_mod = types.ModuleType("gi.repository")
    repo_mod.Gtk = gtk_mod  # type: ignore[attr-defined]
    repo_mod.Gdk = gdk_mod  # type: ignore[attr-defined]
    repo_mod.Gio = gio_mod  # type: ignore[attr-defined]
    repo_mod.GLib = glib_mod  # type: ignore[attr-defined]
    repo_mod.GObject = gobject_mod  # type: ignore[attr-defined]
    repo_mod.Pango = pango_mod  # type: ignore[attr-defined]
    repo_mod.PangoCairo = types.SimpleNamespace()  # type: ignore[attr-defined]
    repo_mod.GdkPixbuf = pixbuf_mod  # type: ignore[attr-defined]
    gi_mod.repository = repo_mod  # type: ignore[attr-defined]

    cairo_mod = types.ModuleType("cairo")
    cairo_mod.ImageSurface = _DummyWidget  # type: ignore[attr-defined]
    cairo_mod.Context = _DummyWidget  # type: ignore[attr-defined]
    cairo_mod.LinearGradient = _DummyWidget  # type: ignore[attr-defined]
    cairo_mod.RadialGradient = _DummyWidget  # type: ignore[attr-defined]
    cairo_mod.FORMAT_ARGB32 = 0  # type: ignore[attr-defined]
    cairo_mod.LINE_CAP_ROUND = 1  # type: ignore[attr-defined]
    cairo_mod.LINE_JOIN_ROUND = 1  # type: ignore[attr-defined]
    cairo_mod.FONT_SLANT_NORMAL = 0  # type: ignore[attr-defined]
    cairo_mod.FONT_WEIGHT_NORMAL = 0  # type: ignore[attr-defined]
    cairo_mod.FONT_WEIGHT_BOLD = 1  # type: ignore[attr-defined]

    return {"gi": gi_mod, "gi.repository": repo_mod, "cairo": cairo_mod}


def _ensure_headless_imports() -> None:
    for p in (str(APPS_DIR), str(CP_DIR), str(RUN_DIR)):
        if p not in sys.path:
            sys.path.insert(0, p)
    need_stubs = False
    try:
        __import__("cairo")
        import gi as _gi  # type: ignore[import-not-found]
        _gi.require_version("Gtk", "4.0")
        from gi.repository import GObject as _GO, Gtk as _Gtk  # noqa: F401
        if not hasattr(_GO, "Object"):
            need_stubs = True
    except Exception:
        need_stubs = True

    if need_stubs:
        for name, mod in _make_headless_gi_cairo_stubs().items():
            sys.modules[name] = mod
        for key in list(sys.modules.keys()):
            if (
                key in ("controlpanel", "common", "aero7_run", "aero7_control_panel")
                or key.startswith("controlpanel.")
                or key.startswith("common.")
            ):
                del sys.modules[key]


# ---------------------------------------------------------------------------
# 1. Native Device Manager (`devmgmt_dialog.py`)
# ---------------------------------------------------------------------------

class TestR4DeviceManagerParsersAndCollector(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        _ensure_headless_imports()
        cls.devmgmt = importlib.import_module("controlpanel.dialogs.devmgmt_dialog")

    def test_parse_lspci_mm_output_and_win7_categories(self) -> None:
        sample = "\n".join(
            [
                '01:00.0 "VGA compatible controller [0300]" "NVIDIA Corporation [10de]" "GM107 [GeForce GTX 750 Ti] [1380]" -ra2 "ASUSTeK Computer Inc. [1043]" "GTX 750 Ti [84bb]"',
                '01:00.1 "Audio device [0403]" "NVIDIA Corporation [10de]" "GM107 High Definition Audio Controller [0fbc]" -ra1 "ASUSTeK [1043]" "Audio [84bb]"',
                '03:00.0 "Ethernet controller [0200]" "Realtek Semiconductor Co., Ltd. [10ec]" "RTL8111/8168/8211/8411 PCI Express Gigabit Ethernet Controller [8168]" -r0c',
                '00:14.0 "USB controller [0c03]" "Intel Corporation [8086]" "8 Series/C220 Series Chipset Family USB xHCI [8c31]" -r05',
                '00:1f.2 "SATA controller [0106]" "Intel Corporation [8086]" "8 Series/C220 Series Chipset Family 6-port SATA Controller 1 [AHCI mode] [8c02]" -r05',
                '00:00.0 "Host bridge [0600]" "Intel Corporation [8086]" "4th Gen Core Processor DRAM Controller [0c00]" -r06',
            ]
        )
        devs = self.devmgmt.parse_lspci_mm_output(sample)
        self.assertEqual(len(devs), 6)

        by_slot = {d["slot"]: d for d in devs}
        gpu = by_slot["0000:01:00.0"]
        self.assertEqual(gpu["category"], "display_adapters")
        self.assertEqual(gpu["hardware_id"], "PCI\\VEN_10DE&DEV_1380")
        self.assertIn("PCI\\VEN_10DE&DEV_1380&SUBSYS_84BB1043&REV_A2", gpu["hardware_ids"])
        self.assertEqual(gpu["location"], "PCI bus 1, device 0, function 0")
        self.assertIn("GTX 750 Ti", gpu["name"])

        self.assertEqual(by_slot["0000:01:00.1"]["category"], "sound_video")
        self.assertEqual(by_slot["0000:03:00.0"]["category"], "network_adapters")
        self.assertEqual(by_slot["0000:00:14.0"]["category"], "usb_controllers")
        self.assertEqual(by_slot["0000:00:1f.2"]["category"], "disk_drives")
        self.assertEqual(by_slot["0000:00:00.0"]["category"], "system_devices")

    def test_parse_lsusb_output_and_categories(self) -> None:
        sample = "\n".join(
            [
                "Bus 001 Device 001: ID 1d6b:0002 Linux Foundation 2.0 root hub",
                "Bus 001 Device 003: ID 046d:c52b Logitech, Inc. Unifying Receiver",
                "Bus 001 Device 004: ID 046d:c077 Logitech, Inc. Mouse",
                "Bus 001 Device 005: ID 17ef:608d Lenovo Preferred Pro II Keyboard",
                "Bus 001 Device 006: ID 0bda:8153 Realtek Semiconductor Corp. RTL8153 Gigabit Ethernet Adapter",
                "Bus 001 Device 007: ID 0d8c:0014 C-Media Electronics, Inc. Audio Adapter",
                "Bus 001 Device 008: ID 8087:0029 Intel Corp. AX200 Bluetooth",
            ]
        )
        devs = self.devmgmt.parse_lsusb_output(sample)
        self.assertEqual(len(devs), 7)

        by_hwid = {d["hardware_id"]: d for d in devs}
        self.assertEqual(by_hwid["USB\\VID_1D6B&PID_0002"]["category"], "usb_controllers")
        self.assertEqual(by_hwid["USB\\VID_046D&PID_C52B"]["category"], "hid")
        self.assertEqual(by_hwid["USB\\VID_046D&PID_C077"]["category"], "mice")
        self.assertEqual(by_hwid["USB\\VID_17EF&PID_608D"]["category"], "keyboards")
        self.assertEqual(by_hwid["USB\\VID_0BDA&PID_8153"]["category"], "network_adapters")
        self.assertEqual(by_hwid["USB\\VID_0D8C&PID_0014"]["category"], "sound_video")
        self.assertEqual(by_hwid["USB\\VID_8087&PID_0029"]["category"], "bluetooth")

    def test_parse_cpuinfo_output(self) -> None:
        sample = (
            "processor\t: 0\n"
            "vendor_id\t: GenuineIntel\n"
            "cpu family\t: 6\n"
            "model\t\t: 60\n"
            "model name\t: Intel(R) Core(TM) i5-4460  CPU @ 3.20GHz\n"
            "stepping\t: 3\n"
            "\n"
            "processor\t: 1\n"
            "vendor_id\t: GenuineIntel\n"
            "cpu family\t: 6\n"
            "model\t\t: 60\n"
            "model name\t: Intel(R) Core(TM) i5-4460  CPU @ 3.20GHz\n"
            "stepping\t: 3\n"
        )
        cpus = self.devmgmt.parse_cpuinfo_output(sample)
        self.assertEqual(len(cpus), 2)
        self.assertEqual(cpus[0]["category"], "processors")
        self.assertEqual(cpus[0]["manufacturer"], "Intel")
        self.assertEqual(cpus[0]["hardware_id"], "ACPI\\GenuineIntel_-_x86_Family_6_Model_60")
        self.assertEqual(cpus[1]["location"], "Processor 1")

    def test_collect_hardware_devices_merges_sysfs_and_has_10_core_categories(self) -> None:
        with tempfile.TemporaryDirectory(prefix="aero7_r4_sysfs_") as td:
            sys_root = Path(td)
            # Fake /sys/class/block/sda
            sda_dev = sys_root / "class" / "block" / "sda" / "device"
            sda_dev.mkdir(parents=True)
            (sda_dev / "vendor").write_text("Samsung\n", encoding="utf-8")
            (sda_dev / "model").write_text("SSD 860 EVO 500GB\n", encoding="utf-8")
            (sys_root / "class" / "block" / "sda" / "size").write_text("976773168\n", encoding="utf-8")

            # Fake /sys/class/drm/card0 matching PCI slot 0000:01:00.0
            drm_dev = sys_root / "class" / "drm" / "card0" / "device"
            drm_dev.mkdir(parents=True)
            (drm_dev / "uevent").write_text("DRIVER=nvidia\nPCI_SLOT_NAME=0000:01:00.0\n", encoding="utf-8")

            # Fake /sys/class/input/input2 (keyboard) and input3 (mouse)
            inp_kb = sys_root / "class" / "input" / "input2"
            (inp_kb / "id").mkdir(parents=True)
            (inp_kb / "name").write_text("AT Translated Set 2 keyboard\n", encoding="utf-8")
            (inp_kb / "id" / "vendor").write_text("0001\n", encoding="utf-8")
            (inp_kb / "id" / "product").write_text("0001\n", encoding="utf-8")

            inp_ms = sys_root / "class" / "input" / "input3"
            (inp_ms / "id").mkdir(parents=True)
            (inp_ms / "name").write_text("USB Optical Mouse\n", encoding="utf-8")
            (inp_ms / "id" / "vendor").write_text("046d\n", encoding="utf-8")
            (inp_ms / "id" / "product").write_text("c077\n", encoding="utf-8")

            result = self.devmgmt.collect_hardware_devices(
                lspci_text='01:00.0 "VGA compatible controller [0300]" "NVIDIA Corporation [10de]" "GeForce GTX 750 Ti [1380]" -ra2\n',
                lsusb_text="Bus 001 Device 001: ID 1d6b:0002 Linux Foundation 2.0 root hub\n",
                cpuinfo_text="processor : 0\nvendor_id : GenuineIntel\nmodel name : Core i5-4460\n",
                sys_root=sys_root,
                hostname="gallery",
            )

        self.assertEqual(result["hostname"], "gallery")
        cat_map = {c["id"]: c for c in result["categories"]}
        for required_cat in (
            "computer",
            "disk_drives",
            "display_adapters",
            "hid",
            "keyboards",
            "mice",
            "network_adapters",
            "processors",
            "sound_video",
            "usb_controllers",
        ):
            self.assertIn(required_cat, cat_map)

        # GPU PCI device enriched with sysfs DRM driver `nvidia`, without duplication
        self.assertEqual(len(cat_map["display_adapters"]["devices"]), 1)
        self.assertEqual(cat_map["display_adapters"]["devices"][0]["driver"], "nvidia")
        self.assertTrue(any("860 EVO" in d["name"] for d in cat_map["disk_drives"]["devices"]))
        self.assertEqual(len(cat_map["keyboards"]["devices"]), 1)
        self.assertEqual(len(cat_map["mice"]["devices"]), 1)


# ---------------------------------------------------------------------------
# 2. Native Disk Management (`diskmgmt_dialog.py`)
# ---------------------------------------------------------------------------

class TestR4DiskManagementParserAndStripes(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        _ensure_headless_imports()
        cls.diskmgmt = importlib.import_module("controlpanel.dialogs.diskmgmt_dialog")

    def test_parse_lsblk_json_unallocated_gap_statvfs_and_stripes(self) -> None:
        gib = 1024 ** 3
        payload = {
            "blockdevices": [
                {
                    "name": "loop0",
                    "kname": "loop0",
                    "path": "/dev/loop0",
                    "type": "loop",
                    "size": 100 * 1024 * 1024,
                },
                {
                    "name": "nvme0n1",
                    "kname": "nvme0n1",
                    "path": "/dev/nvme0n1",
                    "type": "disk",
                    "size": 500 * gib,
                    "model": "Samsung SSD 970 EVO Plus 500GB",
                    "children": [
                        {
                            "name": "nvme0n1p1",
                            "kname": "nvme0n1p1",
                            "path": "/dev/nvme0n1p1",
                            "type": "part",
                            "size": 512 * 1024 * 1024,
                            "fstype": "vfat",
                            "label": "EFI",
                            "mountpoint": "/boot/efi",
                            "parttypename": "EFI System",
                            "uuid": "ABCD-1234",
                        },
                        {
                            "name": "nvme0n1p2",
                            "kname": "nvme0n1p2",
                            "path": "/dev/nvme0n1p2",
                            "type": "part",
                            "size": 400 * gib,
                            "fstype": "xfs",
                            "label": "AlmaRoot",
                            "mountpoint": "/",
                            "parttypename": "Linux filesystem",
                            "uuid": "1111-2222-3333",
                        },
                        {
                            "name": "nvme0n1p3",
                            "kname": "nvme0n1p3",
                            "path": "/dev/nvme0n1p3",
                            "type": "part",
                            "size": 50 * gib,
                            "fstype": "LVM2_member",
                            "label": "",
                            "mountpoint": None,
                            "parttypename": "Linux LVM",
                            "uuid": "4444-5555",
                            "children": [
                                {
                                    "name": "almalinux-home",
                                    "kname": "dm-0",
                                    "path": "/dev/mapper/almalinux-home",
                                    "type": "lvm",
                                    "size": 50 * gib,
                                    "fstype": "xfs",
                                    "label": "Home",
                                    "mountpoint": "/home",
                                    "parttypename": "",
                                    "uuid": "6666-7777",
                                }
                            ],
                        },
                    ],
                },
            ]
        }

        def _fake_statvfs(mp: str) -> Any:
            if mp == "/":
                return types.SimpleNamespace(f_frsize=4096, f_blocks=100_000_000, f_bavail=60_000_000)
            if mp == "/boot/efi":
                return types.SimpleNamespace(f_frsize=4096, f_blocks=131_072, f_bavail=118_000)
            raise OSError("not mounted")

        parsed = self.diskmgmt.parse_lsblk_json(json.dumps(payload), statvfs_fn=_fake_statvfs)
        self.assertTrue(parsed["available"])
        # loop0 skipped -> 1 physical disk
        self.assertEqual(len(parsed["disks"]), 1)
        disk0 = parsed["disks"][0]
        self.assertEqual(disk0["index"], 0)
        self.assertEqual(disk0["size"], 500 * gib)

        # 3 physical partitions + 1 synthetic unallocated gap (~49.5 GiB > 16 MiB)
        parts = disk0["partitions"]
        self.assertEqual(len(parts), 4)
        self.assertEqual(parts[0]["stripe_kind"], "efi_system")
        self.assertEqual(parts[0]["stripe_color"], "#0078D7")
        self.assertEqual(parts[1]["stripe_kind"], "primary")
        self.assertEqual(parts[1]["stripe_color"], "#000080")
        self.assertAlmostEqual(parts[1]["pct_free"], 60.0, places=1)
        self.assertEqual(parts[2]["stripe_kind"], "extended")
        self.assertEqual(parts[2]["stripe_color"], "#008000")
        self.assertTrue(parts[3]["is_unallocated"])
        self.assertEqual(parts[3]["stripe_kind"], "unallocated")
        self.assertEqual(parts[3]["stripe_color"], "#000000")
        self.assertGreater(disk0["unallocated_bytes"], 49 * gib)

        # Top volumes table lists EFI, root, and LVM logical volume /home
        mps = [v["mountpoint"] for v in parsed["volumes"]]
        self.assertEqual(mps, ["/boot/efi", "/", "/home"])

        # Proportional width math stays within total width and enforces min readable floor
        widths = self.diskmgmt.compute_partition_bar_widths([p["size"] for p in parts], 600.0)
        self.assertEqual(len(widths), 4)
        self.assertAlmostEqual(sum(widths), 600.0, places=2)
        self.assertGreaterEqual(widths[0], 88.0)

    def test_small_alignment_gap_under_16mib_not_shown_as_unallocated(self) -> None:
        payload = {
            "blockdevices": [
                {
                    "name": "sda",
                    "type": "disk",
                    "size": 100 * 1024 * 1024 * 1024,
                    "children": [
                        {
                            "name": "sda1",
                            "type": "part",
                            "size": 100 * 1024 * 1024 * 1024 - 4 * 1024 * 1024,
                            "fstype": "ext4",
                            "mountpoint": "/",
                        }
                    ],
                }
            ]
        }
        parsed = self.diskmgmt.parse_lsblk_json(json.dumps(payload))
        self.assertEqual(len(parsed["disks"][0]["partitions"]), 1)
        self.assertEqual(parsed["disks"][0]["unallocated_bytes"], 0)

    def test_diskmgmt_zero_destructive_commands_guard(self) -> None:
        src = (CP_DIR / "dialogs" / "diskmgmt_dialog.py").read_text(encoding="utf-8")
        for forbidden in ("mkfs", "wipefs", "parted", "fdisk", "sgdisk", "gdisk", '"dd"', "'dd'"):
            self.assertNotIn(forbidden, src, f"Forbidden destructive disk token {forbidden!r} found")


# ---------------------------------------------------------------------------
# 3. Native Windows Firewall (`firewall_dialog.py` + `pages/system_pages.py`)
# ---------------------------------------------------------------------------

class TestR4FirewallBackendAndGuards(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        _ensure_headless_imports()
        cls.fw = importlib.import_module("controlpanel.dialogs.firewall_dialog")

    def test_parse_firewall_cmd_list_all_and_active_zones(self) -> None:
        list_all_sample = (
            "public (active)\n"
            "  target: default\n"
            "  icmp-block-inversion: no\n"
            "  interfaces: enp3s0 wlp4s0\n"
            "  sources: 192.168.10.0/24\n"
            "  services: cockpit dhcpv6-client http https ssh\n"
            "  ports: 8080/tcp 5353/udp\n"
            "  protocols:\n"
            "  masquerade: no\n"
        )
        parsed = self.fw.parse_firewall_cmd_list_all(list_all_sample)
        self.assertEqual(parsed["zone"], "public")
        self.assertTrue(parsed["active"])
        self.assertEqual(parsed["interfaces"], ["enp3s0", "wlp4s0"])
        self.assertEqual(parsed["services"], ["cockpit", "dhcpv6-client", "http", "https", "ssh"])
        self.assertEqual(parsed["ports"], ["8080/tcp", "5353/udp"])
        self.assertFalse(parsed["masquerade"])

        active_zones_sample = (
            "home\n"
            "  interfaces: enp3s0\n"
            "public\n"
            "  interfaces: wlp4s0\n"
            "  sources: 10.0.0.0/8\n"
        )
        az = self.fw.parse_firewall_cmd_active_zones(active_zones_sample)
        self.assertEqual(az["home"]["interfaces"], ["enp3s0"])
        self.assertEqual(az["public"]["interfaces"], ["wlp4s0"])
        self.assertEqual(az["public"]["sources"], ["10.0.0.0/8"])

    def test_query_firewalld_status_running_and_graceful_fallbacks(self) -> None:
        # 1. Running with full query
        def _run_ok(argv: list[str]) -> tuple[int, str, str]:
            if "--state" in argv:
                return 0, "running\n", ""
            if "--get-default-zone" in argv:
                return 0, "public\n", ""
            if "--get-active-zones" in argv:
                return 0, "public\n  interfaces: enp3s0\n", ""
            if "--list-all" in argv:
                return 0, "public (active)\n  interfaces: enp3s0\n  services: ssh mdns\n  ports: 8443/tcp\n", ""
            return 1, "", ""

        st = self.fw.query_firewalld_status(which_fn=lambda b: f"/usr/bin/{b}", run_fn=_run_ok)
        self.assertEqual(st["state"], "running")
        self.assertTrue(st["active"])
        self.assertEqual(st["default_zone"], "public")
        self.assertEqual(st["services"], ["mdns", "ssh"])
        self.assertEqual(st["ports"], ["8443/tcp"])
        self.assertTrue(st["public_connected"])
        self.assertFalse(st["private_connected"])
        self.assertFalse(st["read_only"])

        # 2. Inactive firewalld
        st_off = self.fw.query_firewalld_status(
            which_fn=lambda b: f"/usr/bin/{b}",
            run_fn=lambda argv: (252, "", "not running\n"),
        )
        self.assertEqual(st_off["state"], "not running")
        self.assertFalse(st_off["active"])

        # 3. Missing firewall-cmd binary -> graceful unavailable read-only fallback
        st_missing = self.fw.query_firewalld_status(
            which_fn=lambda _b: None,
            run_fn=lambda _argv: (127, "", "not found"),
        )
        self.assertEqual(st_missing["state"], "unavailable")
        self.assertFalse(st_missing["active"])
        self.assertTrue(st_missing["read_only"])

        # 4. Unprivileged firewall-cmd -> falls back to systemctl is-active firewalld (read-only)
        def _run_unpriv(argv: list[str]) -> tuple[int, str, str]:
            if argv[0] == "firewall-cmd":
                return 1, "", "Authorization failed."
            if argv[:2] == ["systemctl", "is-active"]:
                return 0, "active\n", ""
            return 1, "", ""

        st_unpriv = self.fw.query_firewalld_status(which_fn=lambda b: f"/usr/bin/{b}", run_fn=_run_unpriv)
        self.assertEqual(st_unpriv["state"], "running")
        self.assertTrue(st_unpriv["active"])
        self.assertTrue(st_unpriv["read_only"])

    def test_firewall_validators_and_safe_pkexec_commands(self) -> None:
        self.assertTrue(self.fw.is_valid_firewall_service("https"))
        self.assertTrue(self.fw.is_valid_firewall_service("dhcpv6-client"))
        self.assertFalse(self.fw.is_valid_firewall_service("--reload"))
        self.assertFalse(self.fw.is_valid_firewall_service("http; rm -rf /"))

        self.assertTrue(self.fw.is_valid_firewall_port("8080/tcp"))
        self.assertTrue(self.fw.is_valid_firewall_port("5000-5010/udp"))
        self.assertFalse(self.fw.is_valid_firewall_port("0/tcp"))
        self.assertFalse(self.fw.is_valid_firewall_port("70000/tcp"))
        self.assertFalse(self.fw.is_valid_firewall_port("9000-8000/tcp"))
        self.assertFalse(self.fw.is_valid_firewall_port("80/icmp"))

        cmds = self.fw.build_firewall_add_service_cmds("https", zone="public")
        self.assertEqual(cmds[0], ["pkexec", "firewall-cmd", "--permanent", "--zone=public", "--add-service=https"])
        self.assertEqual(cmds[1], ["pkexec", "firewall-cmd", "--reload"])
        for cmd in cmds:
            self.assertFalse(any("XDG_RUNTIME_DIR=" in tok for tok in cmd))

        pcmds = self.fw.build_firewall_add_port_cmds("8080/tcp")
        self.assertEqual(pcmds[0], ["pkexec", "firewall-cmd", "--permanent", "--add-port=8080/tcp"])

        tcmd_on = self.fw.build_firewall_toggle_cmd(True)
        tcmd_off = self.fw.build_firewall_toggle_cmd(False)
        self.assertEqual(tcmd_on, ["pkexec", "systemctl", "enable", "--now", "firewalld"])
        self.assertEqual(tcmd_off, ["pkexec", "systemctl", "disable", "--now", "firewalld"])
        self.assertFalse(any("XDG_RUNTIME_DIR=" in tok for tok in tcmd_on + tcmd_off))


# ---------------------------------------------------------------------------
# 4. System Protection Tab (`sysdm_dialog.py`)
# ---------------------------------------------------------------------------

class TestR4SystemProtectionParsersAndCommands(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        _ensure_headless_imports()
        cls.sysdm = importlib.import_module("controlpanel.dialogs.sysdm_dialog")

    def test_parse_snapper_and_timeshift_lists(self) -> None:
        snapper_out = (
            " # | Type   | Pre # | Date                     | User | Cleanup | Description           | Userdata\n"
            "---+--------+-------+--------------------------+------+---------+-----------------------+---------\n"
            "0  | single |       |                          | root |         | current               |\n"
            "1* | single |       | Mon 14 Dec 2026 10:00:00 | root | number  | Before Aero7 upgrade  |\n"
            "2  | pre    |       | Tue 15 Dec 2026 18:30:00 | root | number  | dnf update            |\n"
        )
        spts = self.sysdm.parse_snapper_list(snapper_out)
        self.assertEqual(len(spts), 2)
        self.assertEqual(spts[0]["id"], "1")
        self.assertEqual(spts[0]["provider"], "snapper")
        self.assertEqual(spts[0]["description"], "Before Aero7 upgrade")
        self.assertEqual(spts[1]["id"], "2")

        ts_out = (
            "Device : /dev/nvme0n1p2\n"
            "Num     Name                 Tags  Description\n"
            "------------------------------------------------------------------------------\n"
            "0    >  2026-12-14_10-30-00  O     Before Aero7 install\n"
            "1    >  2026-12-15_08-00-00  D     Daily backup\n"
        )
        tpts = self.sysdm.parse_timeshift_list(ts_out)
        self.assertEqual(len(tpts), 2)
        self.assertEqual(tpts[0]["provider"], "timeshift")
        self.assertEqual(tpts[0]["date"], "2026-12-14 10:30:00")
        self.assertEqual(tpts[0]["description"], "Before Aero7 install")
        self.assertEqual(tpts[1]["type"], "D")

    def test_detect_restore_providers_active_and_honest_empty(self) -> None:
        # 1. Honest no-provider state
        empty = self.sysdm.detect_restore_providers(
            which_fn=lambda _b: None,
            run_fn=lambda _a: (127, "", "not found"),
            volumes=[{"mount": "/", "used_gb": 22.0, "total_gb": 100.0, "free_gb": 78.0}],
        )
        self.assertEqual(empty["providers"], [])
        self.assertIsNone(empty["active_provider"])
        self.assertFalse(empty["configured"])
        self.assertFalse(empty["protection_on"])
        self.assertEqual(empty["restore_points"], [])
        self.assertEqual(empty["drives"][0]["label"], "Local Disk (/)")
        self.assertFalse(empty["drives"][0]["protection_on"])

        # 2. Active Snapper provider with snapshots
        def _run_snapper(argv: list[str]) -> tuple[int, str, str]:
            if argv == ["snapper", "list-configs"]:
                return 0, "Config | Subvolume\n-------+----------\nroot   | /\n", ""
            if "list" in argv:
                return (
                    0,
                    " # | Type | Pre # | Date | User | Cleanup | Description | Userdata\n"
                    "---+------+-------+------+------+---------+-------------+---------\n"
                    "1  | single | | 2026-12-16 09:00 | root | number | Clean baseline |\n",
                    "",
                )
            return 1, "", ""

        active = self.sysdm.detect_restore_providers(
            which_fn=lambda b: "/usr/bin/snapper" if b == "snapper" else None,
            run_fn=_run_snapper,
            volumes=[{"mount": "/", "used_gb": 22.0, "total_gb": 100.0, "free_gb": 78.0}],
        )
        self.assertEqual(active["active_provider"], "snapper")
        self.assertTrue(active["configured"])
        self.assertTrue(active["protection_on"])
        self.assertEqual(len(active["restore_points"]), 1)
        self.assertTrue(active["drives"][0]["protection_on"])

    def test_restore_point_pkexec_command_builders(self) -> None:
        cmd_s = self.sysdm.build_create_restore_point_cmd("snapper", "Before theme update")
        self.assertEqual(cmd_s, ["pkexec", "snapper", "create", "--description", "Before theme update"])
        cmd_t = self.sysdm.build_create_restore_point_cmd("timeshift", "Manual checkpoint")
        self.assertEqual(cmd_t, ["pkexec", "timeshift", "--create", "--comments", "Manual checkpoint"])
        cmd_c = self.sysdm.build_configure_protection_cmd("snapper", True, 15)
        self.assertEqual(cmd_c, ["pkexec", "snapper", "-c", "root", "set-config", "SPACE_LIMIT=0.15"])
        for cmd in (cmd_s, cmd_t, cmd_c):
            self.assertFalse(any("XDG_RUNTIME_DIR=" in tok for tok in cmd))

        with self.assertRaises(ValueError):
            self.sysdm.build_create_restore_point_cmd("snapper", "--evil-flag")
        with self.assertRaises(ValueError):
            self.sysdm.build_create_restore_point_cmd("unknown", "Valid desc")


# ---------------------------------------------------------------------------
# 5. Run Aliases, Control Panel CLI `--dialog=`, Address Bar & Search Index
# ---------------------------------------------------------------------------

class TestR4WiringRunCliAndSearch(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        _ensure_headless_imports()
        cls.run_mod = importlib.import_module("aero7_run")
        cls.cp_mod = importlib.import_module("controlpanel.aero7_control_panel")
        cls.home_mod = importlib.import_module("controlpanel.pages.home_pages")
        cls.sys_be = importlib.import_module("controlpanel.backend.system_backend")

    def test_run_aliases_for_devmgmt_diskmgmt_firewall(self) -> None:
        expected = {
            "devmgmt.msc": ("aero7-control-panel", ("--dialog=devmgmt",)),
            "diskmgmt.msc": ("aero7-control-panel", ("--dialog=diskmgmt",)),
            "firewall.cpl": ("aero7-control-panel", ("--dialog=firewall",)),
            "wf.msc": ("aero7-control-panel", ("--dialog=firewall",)),
        }
        for alias, (exp_bin, exp_args) in expected.items():
            self.assertIn(alias, self.run_mod._WIN_ALIASES)
            self.assertIn(alias, self.run_mod._COMPLETION_ALIASES)
            cands, flags = self.run_mod._WIN_ALIASES[alias]
            self.assertTrue(any(exp_bin in c for c in cands))
            self.assertEqual(flags, exp_args)

            spawned: list[list[str]] = []
            with (
                mock.patch.object(
                    self.run_mod,
                    "_resolve_first",
                    side_effect=lambda cs: f"/mock/bin/{Path(cs[0]).name}",
                ),
                mock.patch.object(
                    self.run_mod,
                    "_spawn_detached",
                    side_effect=lambda argv, as_admin=False: spawned.append(list(argv)),
                ),
            ):
                ok, err_key, _ = self.run_mod.resolve_and_launch(alias)
            self.assertTrue(ok, f"resolve_and_launch({alias!r}) failed: {err_key}")
            self.assertEqual(spawned[0][1:], list(exp_args))

    def test_control_panel_cli_dialog_address_routes_and_search(self) -> None:
        self.assertIn("firewall", self.sys_be.VALID_PAGES)
        self.assertEqual(self.sys_be.resolve_page_alias("firewall.cpl"), "firewall")
        self.assertEqual(self.sys_be.resolve_page_alias("windows-firewall"), "firewall")

        resolve_cli = self.cp_mod.resolve_cli_dialog_target
        self.assertEqual(resolve_cli("devmgmt"), ("devmgmt", ""))
        self.assertEqual(resolve_cli("devmgmt.msc"), ("devmgmt", ""))
        self.assertEqual(resolve_cli("diskmgmt"), ("diskmgmt", ""))
        self.assertEqual(resolve_cli("diskmgmt.msc"), ("diskmgmt", ""))
        self.assertEqual(resolve_cli("firewall"), ("firewall", "page"))
        self.assertEqual(resolve_cli("firewall.cpl"), ("firewall", "page"))
        self.assertEqual(resolve_cli("firewall-apps"), ("firewall", "apps"))
        self.assertEqual(resolve_cli("firewall-toggle"), ("firewall", "toggle"))

        resolve_addr = self.cp_mod.resolve_control_panel_address
        self.assertEqual(resolve_addr("devmgmt.msc"), ("devmgmt_dialog", ""))
        self.assertEqual(resolve_addr("Device Manager"), ("devmgmt_dialog", ""))
        self.assertEqual(resolve_addr("diskmgmt.msc"), ("diskmgmt_dialog", ""))
        self.assertEqual(resolve_addr("Disk Management"), ("diskmgmt_dialog", ""))
        self.assertEqual(resolve_addr("firewall.cpl"), ("page", "firewall"))
        self.assertEqual(resolve_addr("Windows Firewall"), ("page", "firewall"))

        # Search catalog hits for devmgmt.msc, diskmgmt.msc, firewall.cpl
        for q, expected_id, expected_action in (
            ("devmgmt.msc", "sys_device_mgr", ("devmgmt_dialog", "")),
            ("diskmgmt.msc", "sys_disk_mgmt", ("diskmgmt_dialog", "")),
            ("firewall.cpl", "firewall_status", ("page", "firewall")),
        ):
            groups = self.home_mod.search_control_panel_tasks(q, lang="en")
            tasks = [t for g in groups for t in g["tasks"]]
            match = [t for t in tasks if t["id"] == expected_id]
            self.assertTrue(match, f"Search query {q!r} did not return {expected_id}")
            self.assertEqual(match[0]["action"], expected_action)


# ---------------------------------------------------------------------------
# 6. 5-Language i18n Parity, Zero Screensaver Lock & Security Hygiene
# ---------------------------------------------------------------------------

class TestR4CrossCuttingInvariants(unittest.TestCase):
    def test_cp_i18n_and_sysdm_5lang_key_and_placeholder_parity(self) -> None:
        _ensure_headless_imports()
        cp_i18n = importlib.import_module("controlpanel.cp_i18n")
        sysdm = importlib.import_module("controlpanel.dialogs.sysdm_dialog")

        for name, tbl in (
            ("CP_STRINGS", cp_i18n.CP_STRINGS),
            ("PERS_STRINGS", cp_i18n.PERS_STRINGS),
            ("HW_STRINGS", cp_i18n.HW_STRINGS),
            ("TASK_SEARCH_STRINGS", cp_i18n.TASK_SEARCH_STRINGS),
            ("SYSDM_STRINGS", sysdm.SYSDM_STRINGS),
        ):
            self.assertEqual(set(tbl.keys()), set(LANGS), f"{name} missing languages")
            en_keys = set(tbl["en"].keys())
            for lg in LANGS:
                self.assertEqual(set(tbl[lg].keys()), en_keys, f"{name}[{lg}] key mismatch")
                for k, v in tbl[lg].items():
                    self.assertTrue(v.strip(), f"Empty {name}[{lg}][{k}]")
                    self.assertNotRegex(k, r"screen.?saver", f"ADR-0001 L2 violation in {name}: {k}")
                    self.assertNotRegex(v.lower(), r"screen\s*saver", f"ADR-0001 L2 violation in {name}[{lg}][{k}]")
                    en_ph = set(PLACEHOLDER_RE.findall(tbl["en"][k]))
                    lg_ph = set(PLACEHOLDER_RE.findall(v))
                    self.assertEqual(lg_ph, en_ph, f"Placeholder mismatch in {name}[{lg}][{k}]")

    def test_r4_files_unix_lf_zero_xdg_runtime_in_pkexec_and_stdlib_only(self) -> None:
        r4_files = [
            CP_DIR / "dialogs" / "devmgmt_dialog.py",
            CP_DIR / "dialogs" / "diskmgmt_dialog.py",
            CP_DIR / "dialogs" / "firewall_dialog.py",
            CP_DIR / "dialogs" / "sysdm_dialog.py",
            CP_DIR / "pages" / "system_pages.py",
            CP_DIR / "pages" / "home_pages.py",
            CP_DIR / "pages" / "hardware_pages.py",
            CP_DIR / "backend" / "system_backend.py",
            CP_DIR / "aero7_control_panel.py",
            CP_DIR / "cp_i18n.py",
            CP_DIR / "controlpanel_dialogs.css",
            RUN_DIR / "aero7_run.py",
        ]
        allowed_non_stdlib = {"gi", "cairo", "common", "controlpanel"}
        stdlib = sys.stdlib_module_names

        for fpath in r4_files:
            raw = fpath.read_bytes()
            self.assertNotIn(b"\r\n", raw, f"CRLF detected in {fpath.name}")
            if fpath.suffix == ".py":
                text = raw.decode("utf-8")
                tree = ast.parse(text)
                for node in ast.walk(tree):
                    if isinstance(node, ast.Import):
                        for alias in node.names:
                            top = alias.name.split(".")[0]
                            self.assertTrue(
                                top in stdlib or top in allowed_non_stdlib,
                                f"Disallowed third-party import {top!r} in {fpath.name}",
                            )
                    elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                        top = node.module.split(".")[0]
                        self.assertTrue(
                            top in stdlib or top in allowed_non_stdlib,
                            f"Disallowed third-party import {top!r} in {fpath.name}",
                        )
                if fpath.parent.name == "dialogs":
                    self.assertNotIn("XDG_RUNTIME_DIR=", text, f"Must not pass XDG_RUNTIME_DIR= in {fpath.name}")
                    for svc in ("nginx", "postgresql", "photogallery", "frpc-photogallery"):
                        self.assertNotIn(svc, text, f"Protected host service {svc!r} referenced in {fpath.name}")


if __name__ == "__main__":
    unittest.main()
