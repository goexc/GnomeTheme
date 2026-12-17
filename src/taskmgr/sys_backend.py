#!/usr/bin/env python3
"""
Aero7 Task Manager - Pure-Stdlib Linux System Telemetry Backend for AlmaLinux 10

Reads real kernel and desktop state with zero third-party pip dependencies:
  - CPU overall, kernel time, per-core utilization, clock speed, cache & specs (/proc/stat, /sys)
  - Memory usage, composition (Active/Modified/Cached/Free), swap & commit (/proc/meminfo)
  - Physical block disks active %, read/write throughput, avg response ms (/proc/diskstats, /sys/block)
  - Network adapters send/receive bps, IPv4/IPv6, link speed, Wi-Fi/Ethernet (/proc/net/dev, /sys/class/net)
  - GPU telemetry via AMD amdgpu sysfs, NVIDIA nvidia-smi, or generic DRM PCI fallback
  - Processes + desktop app classification (Apps / Background / System) + process tree & actions
  - Startup items via XDG autostart (/etc/xdg/autostart + ~/.config/autostart) with safe toggle
  - systemd services via systemctl with asynchronous Start / Stop / Restart (pkexec)
"""

from __future__ import annotations

import dataclasses
import os
import re
import shlex
import shutil
import signal
import socket
import subprocess
import threading
import time
from pathlib import Path
from typing import Any

try:
    import pwd
except ImportError:  # Non-POSIX hosts (e.g. unit testing on Windows)
    pwd = None  # type: ignore[assignment]


# ---------------------------------------------------------------------------
# Data Models
# ---------------------------------------------------------------------------

@dataclasses.dataclass
class CpuSnapshot:
    model_name: str = "Processor"
    total_pct: float = 0.0
    kernel_pct: float = 0.0
    per_core_pct: list[float] = dataclasses.field(default_factory=list)
    per_core_kernel_pct: list[float] = dataclasses.field(default_factory=list)
    cur_speed_ghz: float = 0.0
    base_speed_ghz: float = 0.0
    sockets: int = 1
    physical_cores: int = 1
    logical_processors: int = 1
    virtualization: str = "Disabled"
    l1_cache: str = "—"
    l2_cache: str = "—"
    l3_cache: str = "—"
    processes: int = 0
    threads: int = 0
    handles: int = 0
    uptime_seconds: float = 0.0


@dataclasses.dataclass
class MemorySnapshot:
    total_bytes: int = 0
    in_use_bytes: int = 0
    available_bytes: int = 0
    free_bytes: int = 0
    cached_bytes: int = 0
    buffers_bytes: int = 0
    dirty_bytes: int = 0
    committed_bytes: int = 0
    commit_limit_bytes: int = 0
    paged_pool_bytes: int = 0
    non_paged_pool_bytes: int = 0
    swap_total_bytes: int = 0
    swap_used_bytes: int = 0
    in_use_pct: float = 0.0
    speed_mhz: str = "—"
    form_factor: str = "DIMM"
    slots_used: str = "—"
    hardware_reserved_bytes: int = 0


@dataclasses.dataclass
class DiskSnapshot:
    dev_name: str
    index: int = 0
    model: str = ""
    disk_type: str = "SSD"
    mount_label: str = ""
    capacity_bytes: int = 0
    formatted_bytes: int = 0
    is_system_disk: bool = False
    has_pagefile: bool = False
    active_pct: float = 0.0
    read_bps: float = 0.0
    write_bps: float = 0.0
    avg_response_ms: float = 0.0


@dataclasses.dataclass
class NetSnapshot:
    iface: str
    kind: str = "Ethernet"  # "Ethernet" or "Wi-Fi"
    adapter_name: str = ""
    link_up: bool = True
    speed_mbps: int = 0
    recv_bps: float = 0.0  # bits per second (Win10 convention)
    send_bps: float = 0.0  # bits per second
    ipv4: str = "—"
    ipv6: str = "—"
    mac: str = "—"
    ssid: str = ""


@dataclasses.dataclass
class GpuSnapshot:
    index: int = 0
    name: str = "GPU"
    vendor: str = ""
    driver_version: str = "—"
    util_pct: float = 0.0
    engine_3d_pct: float = 0.0
    engine_copy_pct: float = 0.0
    engine_decode_pct: float = 0.0
    engine_encode_pct: float = 0.0
    vram_used_bytes: int = 0
    vram_total_bytes: int = 0
    shared_used_bytes: int = 0
    shared_total_bytes: int = 0
    temp_c: float | None = None
    pci_bus: str = "—"


@dataclasses.dataclass
class ProcessInfo:
    pid: int
    ppid: int
    comm: str
    display_name: str
    cmdline: str
    exe_path: str
    user: str
    uid: int
    state: str  # R, S, D, Z, T, ...
    nice: int
    threads: int
    handles: int
    cpu_pct: float
    mem_bytes: int
    mem_pct: float
    disk_bps: float
    net_bps: float
    gpu_pct: float
    category: str  # "apps", "background", "system"
    icon_name: str
    group_key: str
    description: str = ""
    is_suspended: bool = False


@dataclasses.dataclass
class ProcessGroup:
    key: str
    display_name: str
    category: str
    icon_name: str
    lead_pid: int
    children: list[ProcessInfo]
    cpu_pct: float = 0.0
    mem_bytes: int = 0
    mem_pct: float = 0.0
    disk_bps: float = 0.0
    net_bps: float = 0.0
    gpu_pct: float = 0.0
    status_text: str = ""


@dataclasses.dataclass
class StartupItem:
    filename: str
    name: str
    publisher: str
    command: str
    icon_name: str
    enabled: bool
    impact: str  # "high", "medium", "low", "none"
    source_path: str
    user_path: str
    comment: str = ""


@dataclasses.dataclass
class ServiceItem:
    name: str
    unit: str
    pid: int
    description: str
    status: str  # "running", "stopped", "failed", "starting"
    startup_state: str  # "enabled", "disabled", "static", ...
    group: str = ""


@dataclasses.dataclass
class UserSessionItem:
    user: str
    session_id: str
    uid: int
    status: str  # "Active", "Online", "Disconnected"
    client_name: str
    session_type: str  # "wayland", "x11", "tty", "ssh"


@dataclasses.dataclass
class TelemetrySnapshot:
    timestamp: float
    cpu: CpuSnapshot
    memory: MemorySnapshot
    disks: list[DiskSnapshot]
    networks: list[NetSnapshot]
    gpus: list[GpuSnapshot]
    processes: list[ProcessInfo]
    groups: list[ProcessGroup]
    total_disk_pct: float = 0.0
    total_net_pct: float = 0.0
    total_gpu_pct: float = 0.0


# ---------------------------------------------------------------------------
# Pure Parsers (also unit-testable on non-Linux hosts)
# ---------------------------------------------------------------------------

def _parse_nv_metric(raw: str) -> float | None:
    """Parse a single numeric field from `nvidia-smi` CSV/pmon output."""
    s = (raw or "").strip()
    if not s or s in ("-", "N/A", "[N/A]", "[Not Supported]"):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def parse_nvidia_smi_gpu_csv(text: str, shared_total: int = 0) -> list[GpuSnapshot]:
    """
    Parse `nvidia-smi --query-gpu=index,name,utilization.gpu,memory.used,memory.total,
    temperature.gpu,driver_version,pci.bus_id[,utilization.encoder,utilization.decoder]`
    CSV output into honest `GpuSnapshot` objects (never synthesizing fake engine values).
    """
    gpus: list[GpuSnapshot] = []
    for line in (text or "").splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 7:
            continue
        util_v = _parse_nv_metric(parts[2])
        util = min(100.0, max(0.0, util_v)) if util_v is not None else 0.0
        v_used_mb = _parse_nv_metric(parts[3])
        v_tot_mb = _parse_nv_metric(parts[4])
        v_used = int(v_used_mb * 1024 * 1024) if v_used_mb is not None and v_used_mb >= 0 else 0
        v_tot = int(v_tot_mb * 1024 * 1024) if v_tot_mb is not None and v_tot_mb >= 0 else 0
        temp = _parse_nv_metric(parts[5])
        enc_v = _parse_nv_metric(parts[8]) if len(parts) > 8 else None
        dec_v = _parse_nv_metric(parts[9]) if len(parts) > 9 else None
        enc = min(100.0, max(0.0, enc_v)) if enc_v is not None else 0.0
        dec = min(100.0, max(0.0, dec_v)) if dec_v is not None else 0.0
        gpus.append(GpuSnapshot(
            index=len(gpus),
            name=parts[1],
            vendor="NVIDIA",
            driver_version=parts[6],
            util_pct=util,
            engine_3d_pct=util,
            engine_copy_pct=0.0,
            engine_decode_pct=dec,
            engine_encode_pct=enc,
            vram_used_bytes=v_used,
            vram_total_bytes=v_tot,
            shared_used_bytes=0,
            shared_total_bytes=shared_total,
            temp_c=temp,
            pci_bus=parts[7] if len(parts) > 7 else "—",
        ))
    return gpus


def read_amdgpu_engine_busy(dev_dir: Path) -> tuple[float, float, float, float]:
    """
    Read real DRM/amdgpu sysfs engine busy percentages `(3d, copy, decode, encode)`.
    Falls back honestly to `0.0` for any engine counter not exposed by the kernel driver.
    """
    def _read_pct(filename: str) -> float:
        raw = _read_text(dev_dir / filename)
        val = _parse_nv_metric(raw)
        return min(100.0, max(0.0, val)) if val is not None else 0.0

    eng_3d = _read_pct("gpu_busy_percent")
    eng_copy = _read_pct("sdma_busy_percent")
    eng_dec = _read_pct("vcn_busy_percent") or _read_pct("uvd_busy_percent")
    eng_enc = _read_pct("vce_busy_percent")
    return eng_3d, eng_copy, eng_dec, eng_enc


def parse_nvidia_pmon(text: str) -> dict[int, float]:
    """
    Parse `nvidia-smi pmon -c 1` tabular output into `{pid: gpu_pct}` (0.0-100.0).
    Combines real SM, Encoder, and Decoder percentages per PID; skips `-` entries.
    """
    pid_idx = 1
    metric_indices: list[int] = [3, 5, 6]  # default: sm, enc, dec
    header_parsed = False
    per_pid: dict[int, float] = {}

    for raw_line in (text or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("#"):
            if not header_parsed:
                cols = line.lstrip("#").split()
                if "pid" in cols:
                    pid_idx = cols.index("pid")
                    found = [cols.index(c) for c in ("sm", "enc", "dec", "jpg", "ofa") if c in cols]
                    if found:
                        metric_indices = found
                    header_parsed = True
            continue
        parts = line.split()
        if len(parts) <= pid_idx:
            continue
        pid_tok = parts[pid_idx]
        if not pid_tok.isdigit():
            continue
        pid = int(pid_tok)
        vals: list[float] = []
        for midx in metric_indices:
            if midx < len(parts):
                mv = _parse_nv_metric(parts[midx])
                if mv is not None and mv >= 0.0:
                    vals.append(min(100.0, mv))
        pct = max(vals) if vals else 0.0
        prev = per_pid.get(pid, 0.0)
        per_pid[pid] = min(100.0, max(prev, pct))
    return per_pid


_DRM_ENGINE_RE = re.compile(
    r"^drm-engine-([a-zA-Z0-9_.-]+):\s*(\d+)\s*(ns|us|µs|ms|s)?\s*$"
)
_DRM_UNIT_MULT: dict[str, int] = {
    "ns": 1,
    "us": 1_000,
    "µs": 1_000,
    "ms": 1_000_000,
    "s": 1_000_000_000,
}


def parse_drm_fdinfo_text(text: str) -> tuple[str | None, dict[str, int]]:
    """
    Parse Linux `/proc/<pid>/fdinfo/<fd>` DRM telemetry text.
    Returns `(client_key, {engine_name: busy_nanoseconds})`.
    """
    driver = ""
    client_id = ""
    engines: dict[str, int] = {}
    for raw_line in (text or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("drm-driver:"):
            driver = line.split(":", 1)[1].strip()
        elif line.startswith("drm-client-id:"):
            client_id = line.split(":", 1)[1].strip()
        elif line.startswith("drm-engine-"):
            m = _DRM_ENGINE_RE.match(line)
            if m:
                eng = m.group(1)
                val = int(m.group(2))
                unit = m.group(3) or "ns"
                engines[eng] = val * _DRM_UNIT_MULT.get(unit, 1)
    client_key = f"{driver}:{client_id}" if client_id else None
    return client_key, engines


def sample_proc_drm_fdinfo_ns(
    pid: int,
    *,
    proc_root: Path = Path("/proc"),
    max_fds: int = 256,
) -> dict[str, int]:
    """
    Scan `/proc/<pid>/fdinfo` safely for DRM `drm-engine-*` counters (in nanoseconds),
    deduplicating shared `drm-client-id` file descriptors.
    """
    fdinfo_dir = proc_root / str(pid) / "fdinfo"
    totals: dict[str, int] = {}
    seen_clients: set[str] = set()
    scanned = 0
    try:
        with os.scandir(fdinfo_dir) as it:
            for de in it:
                if scanned >= max_fds:
                    break
                scanned += 1
                try:
                    raw = Path(de.path).read_text(encoding="utf-8", errors="ignore")
                except (PermissionError, FileNotFoundError, ProcessLookupError, OSError):
                    continue
                if "drm-engine-" not in raw:
                    continue
                client_key, eng_map = parse_drm_fdinfo_text(raw)
                if not eng_map:
                    continue
                if client_key is not None:
                    if client_key in seen_clients:
                        continue
                    seen_clients.add(client_key)
                for eng, ns in eng_map.items():
                    totals[eng] = totals.get(eng, 0) + ns
    except (PermissionError, FileNotFoundError, ProcessLookupError, NotADirectoryError, OSError):
        return {}
    return totals


def compute_drm_engine_gpu_pct(
    prev_engines: dict[str, int],
    cur_engines: dict[str, int],
    dt_sec: float,
) -> float:
    """Compute per-process GPU utilization % (0.0-100.0) from consecutive `drm-engine-*` ns maps."""
    if dt_sec <= 0.0 or not prev_engines or not cur_engines:
        return 0.0
    denom_ns = dt_sec * 1_000_000_000.0
    best = 0.0
    for eng, cur_ns in cur_engines.items():
        if eng not in prev_engines:
            continue
        delta_ns = max(0, cur_ns - prev_engines[eng])
        pct = (delta_ns / denom_ns) * 100.0
        if pct > best:
            best = pct
    return min(100.0, max(0.0, best))


def count_proc_handles(
    pid: int,
    *,
    proc_root: Path = Path("/proc"),
    max_scan: int = 8192,
) -> int:
    """Count open file descriptors in `/proc/<pid>/fd` safely (fast, capped at `max_scan`)."""
    fd_dir = proc_root / str(pid) / "fd"
    count = 0
    try:
        with os.scandir(fd_dir) as it:
            for _ in it:
                count += 1
                if count >= max_scan:
                    break
    except (PermissionError, FileNotFoundError, ProcessLookupError, NotADirectoryError, OSError):
        return 0
    return count


def parse_proc_stat(text: str) -> dict[str, tuple[int, int, int]]:
    """
    Parse /proc/stat lines into {cpu_label: (total_jiffies, busy_jiffies, kernel_jiffies)}.
    kernel_jiffies = system + irq + softirq.
    """
    result: dict[str, tuple[int, int, int]] = {}
    for line in text.splitlines():
        if not line.startswith("cpu"):
            continue
        parts = line.split()
        if len(parts) < 5:
            continue
        label = parts[0]
        vals = []
        for tok in parts[1:10]:
            try:
                vals.append(int(tok))
            except ValueError:
                vals.append(0)
        while len(vals) < 8:
            vals.append(0)
        user, nice, system, idle, iowait, irq, softirq, steal = vals[:8]
        total = user + nice + system + idle + iowait + irq + softirq + steal
        busy = total - idle - iowait
        kernel = system + irq + softirq
        result[label] = (total, busy, kernel)
    return result


def parse_proc_meminfo(text: str) -> dict[str, int]:
    """Parse /proc/meminfo into {Key: bytes}."""
    out: dict[str, int] = {}
    for line in text.splitlines():
        if ":" not in line:
            continue
        key, rest = line.split(":", 1)
        parts = rest.strip().split()
        if not parts:
            continue
        try:
            val = int(parts[0])
        except ValueError:
            continue
        unit = parts[1].lower() if len(parts) > 1 else ""
        if unit == "kb":
            val *= 1024
        elif unit == "mb":
            val *= 1024 * 1024
        out[key.strip()] = val
    return out


def parse_proc_pid_stat(text: str) -> tuple[str, str, int, int, int, int, int, int] | None:
    """
    Parse /proc/<pid>/stat safely even when comm contains spaces or parentheses.
    Returns (comm, state, ppid, utime, stime, nice, num_threads, starttime).
    """
    lparen = text.find("(")
    rparen = text.rfind(")")
    if lparen < 0 or rparen <= lparen:
        return None
    comm = text[lparen + 1 : rparen]
    rest = text[rparen + 2 :].split()
    if len(rest) < 20:
        return None
    try:
        state = rest[0]
        ppid = int(rest[1])
        utime = int(rest[11])
        stime = int(rest[12])
        nice = int(rest[16])
        num_threads = int(rest[17])
        starttime = int(rest[19])
        return comm, state, ppid, utime, stime, nice, num_threads, starttime
    except (ValueError, IndexError):
        return None


def parse_proc_diskstats(text: str) -> dict[str, tuple[int, int, int, int, int, int, int]]:
    """
    Parse /proc/diskstats into {dev: (reads_completed, sectors_read, ms_reading,
    writes_completed, sectors_written, ms_writing, ms_doing_io)}.
    """
    out: dict[str, tuple[int, int, int, int, int, int, int]] = {}
    for line in text.splitlines():
        parts = line.split()
        if len(parts) < 14:
            continue
        dev = parts[2]
        try:
            out[dev] = (
                int(parts[3]),   # reads completed
                int(parts[5]),   # sectors read
                int(parts[6]),   # ms spent reading
                int(parts[7]),   # writes completed
                int(parts[9]),   # sectors written
                int(parts[10]),  # ms spent writing
                int(parts[12]),  # ms spent doing I/O
            )
        except ValueError:
            continue
    return out


def parse_proc_net_dev(text: str) -> dict[str, tuple[int, int]]:
    """Parse /proc/net/dev into {iface: (rx_bytes, tx_bytes)}."""
    out: dict[str, tuple[int, int]] = {}
    for line in text.splitlines():
        if ":" not in line:
            continue
        iface, rest = line.split(":", 1)
        iface = iface.strip()
        parts = rest.split()
        if len(parts) < 10:
            continue
        try:
            out[iface] = (int(parts[0]), int(parts[8]))
        except ValueError:
            continue
    return out


def parse_desktop_file(text: str, lang: str = "en") -> dict[str, str]:
    """Parse the [Desktop Entry] section of a .desktop file with localized Name support."""
    in_entry = False
    raw: dict[str, str] = {}
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        if s.startswith("["):
            in_entry = s == "[Desktop Entry]"
            continue
        if not in_entry or "=" not in s:
            continue
        k, v = s.split("=", 1)
        raw[k.strip()] = v.strip()

    # Localized name resolution (e.g. zh_CN, zh-CN, zh)
    lang_norm = lang.replace("-", "_")
    lang_short = lang_norm.split("_")[0]
    for field in ("Name", "Comment"):
        if f"{field}[{lang_norm}]" in raw:
            raw[field] = raw[f"{field}[{lang_norm}]"]
        elif f"{field}[{lang_short}]" in raw:
            raw[field] = raw[f"{field}[{lang_short}]"]
    return raw


def format_bytes(n: float, precision: int = 1) -> str:
    if n < 0:
        n = 0
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(n) < 1024.0 or unit == "TB":
            if unit == "B":
                return f"{int(n)} B"
            return f"{n:.{precision}f} {unit}"
        n /= 1024.0
    return f"{n:.1f} TB"


def format_mb(n_bytes: float) -> str:
    return f"{n_bytes / (1024.0 * 1024.0):.1f} MB"


def format_gb(n_bytes: float, precision: int = 1) -> str:
    return f"{n_bytes / (1024.0 * 1024.0 * 1024.0):.{precision}f} GB"


def format_bps_rate(bytes_per_sec: float) -> str:
    if bytes_per_sec < 1024.0:
        return f"{bytes_per_sec:.0f} B/s"
    if bytes_per_sec < 1024.0 * 1024.0:
        return f"{bytes_per_sec / 1024.0:.1f} KB/s"
    if bytes_per_sec < 1024.0 * 1024.0 * 1024.0:
        return f"{bytes_per_sec / (1024.0 * 1024.0):.1f} MB/s"
    return f"{bytes_per_sec / (1024.0 * 1024.0 * 1024.0):.2f} GB/s"


def format_net_bits(bits_per_sec: float) -> str:
    if bits_per_sec < 1000.0:
        return f"{bits_per_sec:.0f} bps"
    if bits_per_sec < 1_000_000.0:
        return f"{bits_per_sec / 1000.0:.1f} Kbps"
    if bits_per_sec < 1_000_000_000.0:
        return f"{bits_per_sec / 1_000_000.0:.1f} Mbps"
    return f"{bits_per_sec / 1_000_000_000.0:.2f} Gbps"


def format_uptime(seconds: float) -> str:
    total = max(0, int(seconds))
    days, rem = divmod(total, 86400)
    hours, rem = divmod(rem, 3600)
    mins, secs = divmod(rem, 60)
    return f"{days}:{hours:02d}:{mins:02d}:{secs:02d}"


def _read_text(path: Path | str, default: str = "") -> str:
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return default


def _c_env() -> dict[str, str]:
    """Return a copy of the process environment with LC_ALL=C for locale-safe CLI parsing."""
    env = os.environ.copy()
    env["LC_ALL"] = "C"
    return env


# PCI Vendor Names for DRM GPUs
_PCI_VENDORS = {
    "0x10de": "NVIDIA",
    "0x1002": "AMD",
    "0x8086": "Intel",
    "0x1af4": "Red Hat VirtIO",
    "0x1b36": "Red Hat QXL",
    "0x15ad": "VMware SVGA",
    "0x1234": "QEMU Virtual",
    "0x80ee": "VirtualBox",
}

_KNOWN_GUI_BINARIES = {
    "firefox", "firefox-bin", "chromium", "chrome", "google-chrome", "brave", "epiphany",
    "nautilus", "aero7-explorer", "aero7_explorer.py", "aero7-taskmgr", "aero7_taskmgr.py",
    "ptyxis", "gnome-terminal-server", "kgx", "gnome-console", "alacritty", "kitty", "konsole",
    "gnome-text-editor", "gedit", "gnome-calculator", "gnome-control-center", "gnome-software",
    "gnome-system-monitor", "loupe", "eog", "evince", "totem", "rhythmbox", "vlc", "mpv",
    "code", "codium", "cursor", "soffice.bin", "gimp", "inkscape", "blender", "obs",
    "telegram-desktop", "discord", "slack", "thunderbird", "steam", "wechat", "qq",
}

_BG_DESKTOP_SERVICES = {
    "gnome-shell", "xwayland", "xdg-desktop-portal", "xdg-desktop-portal-gnome",
    "xdg-desktop-portal-gtk", "evolution-alarm-notify", "ibus-daemon", "ibus-extension-gtk3",
    "ibus-x11", "ibus-portal", "gsd-xsettings", "gsd-color", "gsd-media-keys",
    "gsd-power", "gsd-wacom", "gsd-keyboard", "at-spi-bus-launcher", "at-spi2-registryd",
    "gvfsd", "gvfs-udisks2-volume-monitor", "tracker-miner-fs-3", "goa-daemon",
}

_KNOWN_SYSTEM_COMMS = {
    "systemd", "kthreadd", "rcu_gp", "rcu_sched", "migration", "ksoftirqd", "kworker",
    "watchdog", "dbus-broker", "dbus-daemon", "NetworkManager", "firewalld", "chronyd",
    "sshd", "rsyslogd", "polkitd", "udisksd", "upowerd", "rtkit-daemon", "cupsd",
    "gdm", "gdm-session-worker", "gdm-wayland-session", "accounts-daemon", "auditd",
    "avahi-daemon", "bluetoothd", "colord", "irqbalance", "lvmetad", "ModemManager",
    "packagekitd", "power-profiles-daemon", "rpcbind", "sddm", "snapd", "tuned",
}

_HEAVY_STARTUP_HINTS = ("tracker", "software", "evolution", "dropbox", "nextcloud", "steam", "discord", "slack", "chrome", "firefox")
_LOW_STARTUP_HINTS = ("accessibility", "a11y", "xdg-user-dirs", "polkit", "ssh-agent", "keyring", "spice", "vmware", "vbox")


# ---------------------------------------------------------------------------
# Main Linux System Telemetry Collector
# ---------------------------------------------------------------------------

class SystemTelemetry:
    """Stateful Linux telemetry engine calculating accurate tick deltas."""

    def __init__(self, lang: str = "en", *, defer_desktop_index: bool = False) -> None:
        self.lang = lang
        self._is_linux = os.name == "posix" and Path("/proc/stat").is_file()
        self._clk_tck = os.sysconf("SC_CLK_TCK") if hasattr(os, "sysconf") else 100
        self._page_size = os.sysconf("SC_PAGE_SIZE") if hasattr(os, "sysconf") else 4096
        self._my_uid = os.getuid() if hasattr(os, "getuid") else 1000
        self._uid_cache: dict[int, str] = {}

        self._prev_time: float = 0.0
        self._prev_cpu: dict[str, tuple[int, int, int]] = {}
        self._prev_disk: dict[str, tuple[int, int, int, int, int, int, int]] = {}
        self._prev_net: dict[str, tuple[int, int]] = {}
        self._prev_proc_cpu: dict[tuple[int, int], int] = {}
        self._prev_proc_io: dict[tuple[int, int], int] = {}
        self._proc_meta_cache: dict[tuple[int, int], tuple[int, str, str, str, str, str, str, str]] = {}

        self._static_cpu: dict[str, Any] = {}
        self._static_mem: dict[str, Any] = {}
        self._desktop_apps: dict[str, tuple[str, str, str]] = {}  # bin -> (Name, Icon, Comment)
        self._has_nvidia_smi: bool | None = None
        self._proc_gpu_lock = threading.Lock()
        self._proc_gpu_cache: dict[int, float] = {}
        self._proc_gpu_cache_ts: float = 0.0
        self._proc_gpu_refreshing: bool = False
        self._proc_gpu_ttl: float = 2.0
        self._prev_drm_fdinfo: dict[int, tuple[float, dict[str, int]]] = {}
        self._net_ip_cache: dict[str, tuple[str, str]] = {}
        self._net_ip_cache_ts: float = 0.0
        self._last_snapshot: TelemetrySnapshot | None = None

        if self._is_linux:
            self._init_static_specs()
            if not defer_desktop_index:
                self.reload_desktop_index(lang)

    def set_language(self, lang: str) -> None:
        if lang != self.lang:
            self.lang = lang
            self._proc_meta_cache.clear()
            if self._is_linux:
                self.reload_desktop_index(lang)

    def _uid_to_name(self, uid: int) -> str:
        if uid in self._uid_cache:
            return self._uid_cache[uid]
        try:
            name = pwd.getpwuid(uid).pw_name
        except Exception:
            name = str(uid)
        self._uid_cache[uid] = name
        return name

    def reload_desktop_index(self, lang: str = "en") -> None:
        """Index installed .desktop files so GUI processes display authentic names and icons."""
        index: dict[str, tuple[str, str, str]] = {}
        dirs = [
            Path("/usr/share/applications"),
            Path("/usr/local/share/applications"),
            Path.home() / ".local/share/applications",
            Path("/var/lib/flatpak/exports/share/applications"),
        ]
        for d in dirs:
            if not d.is_dir():
                continue
            try:
                files = list(d.glob("*.desktop"))
            except OSError:
                continue
            for fp in files:
                try:
                    raw = parse_desktop_file(fp.read_text(encoding="utf-8", errors="replace"), lang)
                except OSError:
                    continue
                if raw.get("Type") != "Application":
                    continue
                name = raw.get("Name", "")
                exe_line = raw.get("Exec", "")
                icon = raw.get("Icon", "") or "application-x-executable"
                comment = raw.get("Comment", "")
                if not name or not exe_line:
                    continue
                try:
                    toks = shlex.split(exe_line)
                except ValueError:
                    toks = exe_line.split()
                bin_name = ""
                for tok in toks:
                    if "=" in tok and not tok.startswith("/"):
                        continue
                    if tok in ("env", "flatpak", "python3", "python", "bash", "sh"):
                        continue
                    bin_name = Path(tok).name.lower()
                    break
                if bin_name:
                    index[bin_name] = (name, icon, comment)
                # Also index stem of desktop file for apps like org.aero7.TaskManager / org.gnome.Nautilus
                stem = fp.stem.lower()
                short = stem.rsplit(".", 1)[-1]
                if short and short not in index:
                    index[short] = (name, icon, comment)
        # Explicit nice entries for Aero7 native apps
        index["aero7_taskmgr.py"] = (
            "任务管理器" if lang.startswith("zh") else "Task Manager",
            "utilities-system-monitor",
            "Aero7 Win10 Task Manager",
        )
        index["aero7-taskmgr"] = index["aero7_taskmgr.py"]
        index["aero7_explorer.py"] = (
            "文件资源管理器" if lang.startswith("zh") else "File Explorer",
            "system-file-manager",
            "Aero7 File Explorer",
        )
        index["aero7-explorer"] = index["aero7_explorer.py"]
        self._desktop_apps = index

    def _init_static_specs(self) -> None:
        # CPU static info from /proc/cpuinfo & sysfs
        cpuinfo = _read_text("/proc/cpuinfo")
        model = "Processor"
        phys_ids: set[str] = set()
        core_pairs: set[tuple[str, str]] = set()
        logical = 0
        virt = False
        cur_phys = "0"
        base_mhz = 0.0

        for line in cpuinfo.splitlines():
            if ":" not in line:
                continue
            k, v = [p.strip() for p in line.split(":", 1)]
            kl = k.lower()
            if kl == "processor":
                logical += 1
            elif kl in ("model name", "hardware") and model == "Processor" and v:
                model = re.sub(r"\s+", " ", v)
            elif kl == "physical id":
                cur_phys = v
                phys_ids.add(v)
            elif kl == "core id":
                core_pairs.add((cur_phys, v))
            elif kl == "flags":
                fl = v.split()
                if "vmx" in fl or "svm" in fl:
                    virt = True
            elif kl == "cpu mhz" and base_mhz == 0.0:
                try:
                    base_mhz = float(v)
                except ValueError:
                    pass

        # Prefer sysfs base_frequency / cpuinfo_max_freq when available
        for p in (
            "/sys/devices/system/cpu/cpu0/cpufreq/base_frequency",
            "/sys/devices/system/cpu/cpu0/cpufreq/cpuinfo_max_freq",
        ):
            txt = _read_text(p)
            if txt.isdigit():
                base_mhz = int(txt) / 1000.0
                break
        # Try parsing @ X.XXGHz from model name
        m_ghz = re.search(r"@\s*([0-9]+(?:\.[0-9]+)?)\s*GHz", model, re.I)
        if m_ghz:
            base_ghz = float(m_ghz.group(1))
        else:
            base_ghz = base_mhz / 1000.0

        # Cache sizes from sysfs
        l1_kb, l2_kb, l3_kb = self._detect_cpu_caches(max(1, len(core_pairs) or logical))

        self._static_cpu = {
            "model_name": model,
            "sockets": max(1, len(phys_ids)),
            "physical_cores": max(1, len(core_pairs) or logical),
            "logical_processors": max(1, logical or (os.cpu_count() or 1)),
            "base_speed_ghz": round(base_ghz, 2),
            "virtualization": "Enabled" if virt else "Disabled",
            "l1_cache": l1_kb,
            "l2_cache": l2_kb,
            "l3_cache": l3_kb,
        }

        # Memory static info (best-effort)
        self._static_mem = {
            "speed_mhz": "—",
            "form_factor": "DIMM",
            "slots_used": "—",
        }
        # If dmidecode happens to be readable (e.g. root), grab RAM speed cleanly
        if os.geteuid() == 0:
            try:
                out = subprocess.check_output(
                    ["dmidecode", "-t", "memory"],
                    stderr=subprocess.DEVNULL,
                    text=True,
                    timeout=1.0,
                    env=_c_env(),
                )
                total_slots = 0
                used_slots = 0
                speed = ""
                ff = ""
                for block in out.split("Memory Device"):
                    if "Size:" not in block:
                        continue
                    total_slots += 1
                    if "No Module Installed" not in block:
                        used_slots += 1
                        if not speed:
                            ms = re.search(r"Configured Memory Speed:\s*(\d+\s*M[HT]z)", block) or re.search(r"Speed:\s*(\d+\s*M[HT]z)", block)
                            if ms:
                                speed = ms.group(1)
                        if not ff:
                            mf = re.search(r"Form Factor:\s*(\S+)", block)
                            if mf:
                                ff = mf.group(1)
                if total_slots > 0:
                    self._static_mem["slots_used"] = f"{used_slots} of {total_slots}"
                if speed:
                    self._static_mem["speed_mhz"] = speed
                if ff:
                    self._static_mem["form_factor"] = ff
            except Exception:
                pass

    def _detect_cpu_caches(self, cores: int) -> tuple[str, str, str]:
        cache_dir = Path("/sys/devices/system/cpu/cpu0/cache")
        if not cache_dir.is_dir():
            return "—", "—", "—"
        levels: dict[int, int] = {1: 0, 2: 0, 3: 0}
        shared_counts: dict[int, int] = {1: 1, 2: 1, 3: 1}
        for idx in sorted(cache_dir.glob("index*")):
            lvl_txt = _read_text(idx / "level")
            sz_txt = _read_text(idx / "size")
            if not lvl_txt.isdigit() or not sz_txt:
                continue
            lvl = int(lvl_txt)
            if lvl not in levels:
                continue
            m = re.match(r"(\d+)\s*([KMG]?)", sz_txt, re.I)
            if not m:
                continue
            kb = int(m.group(1))
            u = m.group(2).upper()
            if u == "M":
                kb *= 1024
            elif u == "G":
                kb *= 1024 * 1024
            levels[lvl] += kb
            # Check shared_cpu_list to estimate total across cores
            scl = _read_text(idx / "shared_cpu_list")
            if "-" in scl:
                try:
                    a, b = scl.split("-", 1)
                    span = int(b.split(",")[0]) - int(a) + 1
                    shared_counts[lvl] = max(1, span)
                except ValueError:
                    pass
        logical = max(1, os.cpu_count() or 1)
        out = []
        for lvl in (1, 2, 3):
            kb = levels[lvl]
            if kb <= 0:
                out.append("—")
                continue
            # Scale L1/L2 per core group to show Windows-style total L1/L2/L3 cache
            groups = max(1, logical // max(1, shared_counts[lvl]))
            total_kb = kb * groups if lvl < 3 else kb
            if total_kb >= 1024:
                out.append(f"{total_kb / 1024.0:.1f} MB")
            else:
                out.append(f"{total_kb} KB")
        return out[0], out[1], out[2]

    # -----------------------------------------------------------------------
    # Live Sampling Entry Point
    # -----------------------------------------------------------------------

    def sample(self) -> TelemetrySnapshot:
        now = time.monotonic()
        if not self._is_linux:
            return self._sample_fallback(now)

        dt = max(0.05, now - self._prev_time) if self._prev_time > 0 else 1.0
        cpu = self._sample_cpu()
        mem = self._sample_memory()
        disks = self._sample_disks(dt)
        nets = self._sample_networks(dt, now)
        gpus = self._sample_gpus(mem.total_bytes)
        procs, groups, total_threads = self._sample_processes(dt, mem.total_bytes, cpu.logical_processors)

        cpu.processes = len(procs)
        cpu.threads = total_threads

        total_disk_pct = max((d.active_pct for d in disks), default=0.0)
        # Network overall % relative to max active link capacity (or 100Mbps fallback)
        net_total_bps = sum(n.recv_bps + n.send_bps for n in nets)
        net_cap_bps = max((n.speed_mbps * 1_000_000.0 for n in nets if n.speed_mbps > 0), default=100_000_000.0)
        total_net_pct = min(100.0, (net_total_bps / max(1.0, net_cap_bps)) * 100.0)
        total_gpu_pct = max((g.util_pct for g in gpus), default=0.0)

        self._prev_time = now
        snap = TelemetrySnapshot(
            timestamp=now,
            cpu=cpu,
            memory=mem,
            disks=disks,
            networks=nets,
            gpus=gpus,
            processes=procs,
            groups=groups,
            total_disk_pct=total_disk_pct,
            total_net_pct=total_net_pct,
            total_gpu_pct=total_gpu_pct,
        )
        self._last_snapshot = snap
        return snap

    def _sample_cpu(self) -> CpuSnapshot:
        cur = parse_proc_stat(_read_text("/proc/stat"))
        snap = CpuSnapshot(
            model_name=self._static_cpu.get("model_name", "Processor"),
            sockets=self._static_cpu.get("sockets", 1),
            physical_cores=self._static_cpu.get("physical_cores", 1),
            logical_processors=self._static_cpu.get("logical_processors", 1),
            base_speed_ghz=self._static_cpu.get("base_speed_ghz", 0.0),
            virtualization=self._static_cpu.get("virtualization", "Disabled"),
            l1_cache=self._static_cpu.get("l1_cache", "—"),
            l2_cache=self._static_cpu.get("l2_cache", "—"),
            l3_cache=self._static_cpu.get("l3_cache", "—"),
        )

        def calc_pct(label: str) -> tuple[float, float]:
            if label not in cur or label not in self._prev_cpu:
                return 0.0, 0.0
            t1, b1, k1 = self._prev_cpu[label]
            t2, b2, k2 = cur[label]
            dt_j = t2 - t1
            if dt_j <= 0:
                return 0.0, 0.0
            tot = max(0.0, min(100.0, (b2 - b1) / dt_j * 100.0))
            krn = max(0.0, min(tot, (k2 - k1) / dt_j * 100.0))
            return tot, krn

        snap.total_pct, snap.kernel_pct = calc_pct("cpu")
        core_labels = sorted(
            [k for k in cur.keys() if k != "cpu" and k[3:].isdigit()],
            key=lambda s: int(s[3:]),
        )
        for lbl in core_labels:
            t_p, k_p = calc_pct(lbl)
            snap.per_core_pct.append(t_p)
            snap.per_core_kernel_pct.append(k_p)
        self._prev_cpu = cur

        # Live CPU frequency (average across cores)
        freqs: list[float] = []
        cpu_sys = Path("/sys/devices/system/cpu")
        for idx in range(min(snap.logical_processors, 128)):
            f_txt = _read_text(cpu_sys / f"cpu{idx}" / "cpufreq" / "scaling_cur_freq")
            if f_txt.isdigit():
                freqs.append(int(f_txt) / 1_000_000.0)
        if freqs:
            snap.cur_speed_ghz = sum(freqs) / len(freqs)
        else:
            # Fallback to /proc/cpuinfo cpu MHz
            mhzs = []
            for line in _read_text("/proc/cpuinfo").splitlines():
                if line.lower().startswith("cpu mhz"):
                    try:
                        mhzs.append(float(line.split(":", 1)[1].strip()))
                    except ValueError:
                        pass
            if mhzs:
                snap.cur_speed_ghz = (sum(mhzs) / len(mhzs)) / 1000.0
            else:
                snap.cur_speed_ghz = snap.base_speed_ghz

        # Uptime
        up_txt = _read_text("/proc/uptime").split()
        if up_txt:
            try:
                snap.uptime_seconds = float(up_txt[0])
            except ValueError:
                pass

        # System open file descriptors (mapped to Handles)
        fnr = _read_text("/proc/sys/fs/file-nr").split()
        if fnr and fnr[0].isdigit():
            snap.handles = int(fnr[0])

        return snap

    def _sample_memory(self) -> MemorySnapshot:
        mi = parse_proc_meminfo(_read_text("/proc/meminfo"))
        total = mi.get("MemTotal", 0)
        free = mi.get("MemFree", 0)
        avail = mi.get("MemAvailable", free + mi.get("Buffers", 0) + mi.get("Cached", 0))
        buffers = mi.get("Buffers", 0)
        cached = mi.get("Cached", 0)
        sreclaim = mi.get("SReclaimable", 0)
        slab = mi.get("Slab", 0)
        dirty = mi.get("Dirty", 0) + mi.get("Writeback", 0)
        swap_total = mi.get("SwapTotal", 0)
        swap_free = mi.get("SwapFree", 0)
        swap_used = max(0, swap_total - swap_free)
        committed = mi.get("Committed_AS", max(0, total - avail))
        commit_limit = total + swap_total

        in_use = max(0, total - avail)
        cached_total = cached + sreclaim + buffers
        non_paged = max(0, slab - sreclaim) + mi.get("KernelStack", 0) + mi.get("PageTables", 0)
        pct = (in_use / total * 100.0) if total > 0 else 0.0

        return MemorySnapshot(
            total_bytes=total,
            in_use_bytes=in_use,
            available_bytes=avail,
            free_bytes=free,
            cached_bytes=cached_total,
            buffers_bytes=buffers,
            dirty_bytes=dirty,
            committed_bytes=committed,
            commit_limit_bytes=commit_limit,
            paged_pool_bytes=sreclaim,
            non_paged_pool_bytes=non_paged,
            swap_total_bytes=swap_total,
            swap_used_bytes=swap_used,
            in_use_pct=min(100.0, max(0.0, pct)),
            speed_mhz=self._static_mem.get("speed_mhz", "—"),
            form_factor=self._static_mem.get("form_factor", "DIMM"),
            slots_used=self._static_mem.get("slots_used", "—"),
        )

    def _sample_disks(self, dt: float) -> list[DiskSnapshot]:
        stats = parse_proc_diskstats(_read_text("/proc/diskstats"))
        mounts_text = _read_text("/proc/mounts")
        swaps_text = _read_text("/proc/swaps")

        # Map dm-* / LVM devices back to their underlying physical base disks via /sys/block/dm-*/slaves/
        dm_to_phys: dict[str, set[str]] = {}
        block_dir = Path("/sys/block")
        if block_dir.is_dir():
            for dm_entry in block_dir.glob("dm-*"):
                slaves_dir = dm_entry / "slaves"
                if not slaves_dir.is_dir():
                    continue
                for sl in slaves_dir.iterdir():
                    sname = sl.name
                    pbase = re.sub(r"p\d+$", "", sname) if re.match(r"^(nvme|mmcblk)", sname) else re.sub(r"\d+$", "", sname)
                    dm_to_phys.setdefault(dm_entry.name, set()).add(pbase)

        # Map physical base device -> mount points
        dev_mounts: dict[str, list[str]] = {}
        for line in mounts_text.splitlines():
            parts = line.split()
            if len(parts) < 2 or not parts[0].startswith("/dev/"):
                continue
            src_path = Path(parts[0])
            try:
                resolved_name = src_path.resolve().name
            except OSError:
                resolved_name = src_path.name
            mnt = parts[1]
            if mnt.startswith(("/boot/efi", "/run", "/sys", "/proc")):
                continue
            if resolved_name in dm_to_phys:
                bases = list(dm_to_phys[resolved_name])
            else:
                bases = [
                    re.sub(r"p\d+$", "", resolved_name)
                    if re.match(r"^(nvme|mmcblk)", resolved_name)
                    else re.sub(r"\d+$", "", resolved_name)
                ]
            for base in bases:
                lst = dev_mounts.setdefault(base, [])
                if mnt not in lst:
                    if mnt == "/":
                        lst.insert(0, mnt)
                    else:
                        lst.append(mnt)

        physical_devs: list[str] = []
        if block_dir.is_dir():
            for entry in sorted(block_dir.iterdir()):
                name = entry.name
                if name.startswith(("loop", "ram", "zram", "sr", "fd", "dm-", "md")):
                    continue
                size_txt = _read_text(entry / "size")
                if not size_txt.isdigit() or int(size_txt) <= 0:
                    continue
                physical_devs.append(name)

        # Fallback if inside LVM/container where only dm-0 exists
        if not physical_devs and block_dir.is_dir():
            for entry in sorted(block_dir.iterdir()):
                if entry.name.startswith("dm-"):
                    size_txt = _read_text(entry / "size")
                    if size_txt.isdigit() and int(size_txt) > 0:
                        physical_devs.append(entry.name)

        disks: list[DiskSnapshot] = []
        for idx, dev in enumerate(physical_devs):
            sys_p = block_dir / dev
            size_sectors = int(_read_text(sys_p / "size", "0") or "0")
            cap_bytes = size_sectors * 512
            model = _read_text(sys_p / "device/model") or _read_text(sys_p / "device/name") or dev.upper()
            rotational = _read_text(sys_p / "queue/rotational", "0")
            if dev.startswith("nvme"):
                dtype = "SSD (NVMe)"
            elif rotational == "0":
                dtype = "SSD"
            else:
                dtype = "HDD"

            mnts = dev_mounts.get(dev, [])
            is_sys = "/" in mnts or (idx == 0 and not any("/" in v for v in dev_mounts.values()))
            mnt_label = " ".join(mnts[:3]) if mnts else f"/dev/{dev}"
            has_swap = dev in swaps_text or (is_sys and "swap" in swaps_text.lower())

            active_pct = 0.0
            read_bps = 0.0
            write_bps = 0.0
            avg_ms = 0.0
            if dev in stats and dev in self._prev_disk:
                pr, psr, pmr, pw, psw, pmw, pmio = self._prev_disk[dev]
                cr, csr, cmr, cw, csw, cmw, cmio = stats[dev]
                d_io_ms = max(0, cmio - pmio)
                active_pct = min(100.0, (d_io_ms / (dt * 1000.0)) * 100.0)
                read_bps = max(0, csr - psr) * 512.0 / dt
                write_bps = max(0, csw - psw) * 512.0 / dt
                d_ops = max(0, (cr - pr) + (cw - pw))
                if d_ops > 0:
                    avg_ms = max(0, (cmr - pmr) + (cmw - pmw)) / d_ops

            disks.append(DiskSnapshot(
                dev_name=dev,
                index=idx,
                model=model,
                disk_type=dtype,
                mount_label=mnt_label,
                capacity_bytes=cap_bytes,
                formatted_bytes=cap_bytes,
                is_system_disk=is_sys,
                has_pagefile=has_swap,
                active_pct=active_pct,
                read_bps=read_bps,
                write_bps=write_bps,
                avg_response_ms=avg_ms,
            ))

        self._prev_disk = stats
        return disks

    def _refresh_ip_cache(self, now: float) -> None:
        if now - self._net_ip_cache_ts < 5.0 and self._net_ip_cache:
            return
        self._net_ip_cache_ts = now
        mapping: dict[str, tuple[str, str]] = {}
        try:
            out = subprocess.check_output(
                ["ip", "-o", "addr", "show"],
                stderr=subprocess.DEVNULL,
                text=True,
                timeout=0.8,
                env=_c_env(),
            )
            v4: dict[str, str] = {}
            v6: dict[str, str] = {}
            for line in out.splitlines():
                parts = line.split()
                if len(parts) < 4:
                    continue
                iface = parts[1]
                fam = parts[2]
                addr = parts[3].split("/", 1)[0]
                if fam == "inet" and iface not in v4:
                    v4[iface] = addr
                elif fam == "inet6" and iface not in v6:
                    v6[iface] = addr
            for iface in set(v4) | set(v6):
                mapping[iface] = (v4.get(iface, "—"), v6.get(iface, "—"))
        except Exception:
            pass
        self._net_ip_cache = mapping

    def _sample_networks(self, dt: float, now: float) -> list[NetSnapshot]:
        self._refresh_ip_cache(now)
        net_dev = parse_proc_net_dev(_read_text("/proc/net/dev"))
        sys_net = Path("/sys/class/net")
        nets: list[NetSnapshot] = []

        if sys_net.is_dir():
            for entry in sorted(sys_net.iterdir()):
                iface = entry.name
                if iface == "lo" or iface.startswith(("veth", "br-", "docker", "virbr", "cni", "podman")):
                    continue
                oper = _read_text(entry / "operstate", "unknown").lower()
                is_wifi = (entry / "wireless").is_dir() or iface.startswith("wl")
                # Keep active/up interfaces, or at least primary wired/wifi interface
                if oper == "down" and not is_wifi and not iface.startswith(("en", "eth")):
                    continue

                speed_txt = _read_text(entry / "speed")
                speed_mbps = int(speed_txt) if speed_txt.isdigit() and int(speed_txt) > 0 else (1000 if not is_wifi else 300)
                mac = _read_text(entry / "address", "—")
                driver = ""
                uevent = _read_text(entry / "device/uevent")
                for uline in uevent.splitlines():
                    if uline.startswith("DRIVER="):
                        driver = uline.split("=", 1)[1]
                        break
                adapter_name = f"{driver} ({iface})" if driver else iface

                recv_bps = 0.0
                send_bps = 0.0
                if iface in net_dev and iface in self._prev_net:
                    prx, ptx = self._prev_net[iface]
                    crx, ctx = net_dev[iface]
                    recv_bps = max(0, crx - prx) * 8.0 / dt
                    send_bps = max(0, ctx - ptx) * 8.0 / dt

                ipv4, ipv6 = self._net_ip_cache.get(iface, ("—", "—"))
                nets.append(NetSnapshot(
                    iface=iface,
                    kind="Wi-Fi" if is_wifi else "Ethernet",
                    adapter_name=adapter_name,
                    link_up=(oper in ("up", "unknown")),
                    speed_mbps=speed_mbps,
                    recv_bps=recv_bps,
                    send_bps=send_bps,
                    ipv4=ipv4,
                    ipv6=ipv6,
                    mac=mac,
                ))

        self._prev_net = net_dev
        return nets

    def _sample_gpus(self, sys_mem_bytes: int) -> list[GpuSnapshot]:
        gpus: list[GpuSnapshot] = []
        shared_total = sys_mem_bytes // 2

        # 1. Try NVIDIA via nvidia-smi (fast check once)
        if self._has_nvidia_smi is None:
            self._has_nvidia_smi = shutil.which("nvidia-smi") is not None
        if self._has_nvidia_smi:
            nv_out = ""
            nv_queries = (
                "index,name,utilization.gpu,memory.used,memory.total,temperature.gpu,driver_version,pci.bus_id,utilization.encoder,utilization.decoder",
                "index,name,utilization.gpu,memory.used,memory.total,temperature.gpu,driver_version,pci.bus_id",
            )
            for q_fields in nv_queries:
                try:
                    nv_out = subprocess.check_output(
                        [
                            "nvidia-smi",
                            f"--query-gpu={q_fields}",
                            "--format=csv,noheader,nounits",
                        ],
                        stderr=subprocess.DEVNULL,
                        text=True,
                        timeout=0.8,
                        env=_c_env(),
                    )
                    if nv_out.strip():
                        break
                except Exception:
                    nv_out = ""
            if nv_out:
                gpus.extend(parse_nvidia_smi_gpu_csv(nv_out, shared_total=shared_total))

        # 2. Scan Linux DRM cards (AMD amdgpu, Intel i915/xe, VirtIO/QXL/VMware)
        drm_dir = Path("/sys/class/drm")
        if drm_dir.is_dir():
            for card in sorted(drm_dir.glob("card[0-9]*")):
                if "-" in card.name:
                    continue
                dev = card / "device"
                if not dev.is_dir():
                    continue
                vendor_id = _read_text(dev / "vendor").lower()
                if vendor_id == "0x10de" and any(g.vendor == "NVIDIA" for g in gpus):
                    continue  # Already collected via nvidia-smi
                vendor_name = _PCI_VENDORS.get(vendor_id, vendor_id or "GPU")
                dev_id = _read_text(dev / "device").lower()
                uevent = _read_text(dev / "uevent")
                driver = "drm"
                pci_slot = "—"
                for uline in uevent.splitlines():
                    if uline.startswith("DRIVER="):
                        driver = uline.split("=", 1)[1]
                    elif uline.startswith("PCI_SLOT_NAME="):
                        pci_slot = uline.split("=", 1)[1]

                # AMD amdgpu / DRM sysfs real-time telemetry (honest 0.0 when unavailable)
                eng_3d, eng_copy, eng_dec, eng_enc = read_amdgpu_engine_busy(dev)
                util = eng_3d
                vram_used = int(_read_text(dev / "mem_info_vram_used", "0") or "0")
                vram_total = int(_read_text(dev / "mem_info_vram_total", "0") or "0")
                gtt_used = int(_read_text(dev / "mem_info_gtt_used", "0") or "0")
                gtt_total = int(_read_text(dev / "mem_info_gtt_total", "0") or "0") or shared_total

                # GPU Temperature via hwmon
                temp_c: float | None = None
                hwmon = dev / "hwmon"
                if hwmon.is_dir():
                    for hm in hwmon.glob("hwmon*"):
                        t_raw = _read_text(hm / "temp1_input")
                        if t_raw.isdigit():
                            temp_c = int(t_raw) / 1000.0
                            break

                friendly = f"{vendor_name} Graphics ({driver})"
                if vendor_id == "0x1002":
                    friendly = f"AMD Radeon Graphics ({driver})"
                elif vendor_id == "0x8086":
                    friendly = f"Intel Graphics ({driver})"
                elif vendor_id == "0x1af4":
                    friendly = "Red Hat VirtIO GPU"
                elif vendor_id == "0x15ad":
                    friendly = "VMware SVGA II Adapter"
                elif dev_id:
                    friendly = f"{vendor_name} ({dev_id})"

                gpus.append(GpuSnapshot(
                    index=len(gpus),
                    name=friendly,
                    vendor=vendor_name,
                    driver_version=driver,
                    util_pct=util,
                    engine_3d_pct=eng_3d,
                    engine_copy_pct=eng_copy,
                    engine_decode_pct=eng_dec,
                    engine_encode_pct=eng_enc,
                    vram_used_bytes=vram_used,
                    vram_total_bytes=vram_total,
                    shared_used_bytes=gtt_used,
                    shared_total_bytes=gtt_total,
                    temp_c=temp_c,
                    pci_bus=pci_slot,
                ))

        return gpus

    def _get_proc_gpu_snapshot(self, now: float, own_pids: list[int]) -> dict[int, float]:
        """Return cached per-PID GPU % immediately and trigger async refresh every ~2s."""
        should_spawn = False
        with self._proc_gpu_lock:
            snap = dict(self._proc_gpu_cache)
            if not self._proc_gpu_refreshing and (now - self._proc_gpu_cache_ts >= self._proc_gpu_ttl):
                self._proc_gpu_refreshing = True
                should_spawn = True
        if should_spawn:
            pids_copy = list(own_pids[:256])
            threading.Thread(
                target=self._refresh_proc_gpu_worker,
                args=(pids_copy,),
                name="aero7-tm-gpu-proc",
                daemon=True,
            ).start()
        return snap

    def _refresh_proc_gpu_worker(self, own_pids: list[int]) -> None:
        """Background collector for per-process GPU % via `nvidia-smi pmon` + DRM `fdinfo`."""
        merged: dict[int, float] = {}
        try:
            if self._has_nvidia_smi is None:
                self._has_nvidia_smi = shutil.which("nvidia-smi") is not None
            if self._has_nvidia_smi:
                try:
                    pmon_out = subprocess.check_output(
                        ["nvidia-smi", "pmon", "-c", "1"],
                        stderr=subprocess.DEVNULL,
                        text=True,
                        timeout=1.2,
                        env=_c_env(),
                    )
                    merged.update(parse_nvidia_pmon(pmon_out))
                except Exception:
                    pass

            ts = time.monotonic()
            live_pid_set = set(own_pids)
            for pid in own_pids:
                cur_ns = sample_proc_drm_fdinfo_ns(pid)
                if not cur_ns:
                    continue
                prev_entry = self._prev_drm_fdinfo.get(pid)
                self._prev_drm_fdinfo[pid] = (ts, cur_ns)
                if prev_entry is not None:
                    prev_ts, prev_ns = prev_entry
                    drm_pct = compute_drm_engine_gpu_pct(prev_ns, cur_ns, ts - prev_ts)
                    if drm_pct > merged.get(pid, 0.0):
                        merged[pid] = drm_pct
            if len(self._prev_drm_fdinfo) > len(live_pid_set) + 64:
                self._prev_drm_fdinfo = {
                    p: v for p, v in self._prev_drm_fdinfo.items() if p in live_pid_set
                }
        finally:
            with self._proc_gpu_lock:
                self._proc_gpu_cache = merged
                self._proc_gpu_cache_ts = time.monotonic()
                self._proc_gpu_refreshing = False

    def _sample_processes(
        self,
        dt: float,
        total_mem_bytes: int,
        logical_cpus: int,
    ) -> tuple[list[ProcessInfo], list[ProcessGroup], int]:
        proc_dir = Path("/proc")
        procs: list[ProcessInfo] = []
        new_cpu_map: dict[tuple[int, int], int] = {}
        new_io_map: dict[tuple[int, int], int] = {}
        seen_meta_keys: set[tuple[int, int]] = set()
        own_pids: list[int] = []
        total_threads = 0
        with self._proc_gpu_lock:
            proc_gpu_map = dict(self._proc_gpu_cache)

        try:
            entries = os.listdir("/proc")
        except OSError:
            return [], [], 0

        for name in entries:
            if not name.isdigit():
                continue
            pid = int(name)
            pdir = proc_dir / name
            stat_txt = _read_text(pdir / "stat")
            if not stat_txt:
                continue
            parsed = parse_proc_pid_stat(stat_txt)
            if parsed is None:
                continue
            comm, state, ppid, utime, stime, nice, num_threads, starttime = parsed
            total_threads += max(1, num_threads)

            statm_parts = _read_text(pdir / "statm").split()
            rss_pages = int(statm_parts[1]) if len(statm_parts) > 1 and statm_parts[1].isdigit() else 0
            mem_bytes = rss_pages * self._page_size
            mem_pct = (mem_bytes / total_mem_bytes * 100.0) if total_mem_bytes > 0 else 0.0

            # CPU % delta keyed by (pid, starttime) to prevent PID-reuse spikes
            # (Win10 displays total system CPU %, i.e. 0-100% normalized across all logical CPUs!)
            proc_key = (pid, starttime)
            tot_ticks = utime + stime
            new_cpu_map[proc_key] = tot_ticks
            cpu_pct = 0.0
            if proc_key in self._prev_proc_cpu:
                d_ticks = max(0, tot_ticks - self._prev_proc_cpu[proc_key])
                cpu_pct = (d_ticks / self._clk_tck) / dt * 100.0 / max(1, logical_cpus)
                cpu_pct = min(100.0, max(0.0, cpu_pct))

            # Cached static per-PID metadata (uid, cmdline, exe_path, display_name, icon, category, group_key, desc)
            meta_key = proc_key
            seen_meta_keys.add(meta_key)
            cached_meta = self._proc_meta_cache.get(meta_key)
            if cached_meta is not None:
                uid, cmdline, exe_path, display_name, icon_name, category, group_key, desc = cached_meta
            else:
                try:
                    uid = os.stat(pdir).st_uid
                except OSError:
                    continue
                try:
                    raw_cmd = (pdir / "cmdline").read_bytes()
                    cmdline = raw_cmd.replace(b"\x00", b" ").decode("utf-8", errors="replace").strip()
                except OSError:
                    cmdline = ""
                try:
                    exe_path = os.readlink(pdir / "exe")
                except OSError:
                    exe_path = ""

                comm_low = comm.lower()
                exe_base = Path(exe_path).name.lower() if exe_path else comm_low
                script_key = ""
                if exe_base.startswith("python") and cmdline:
                    for tok in cmdline.split()[1:4]:
                        if tok.endswith(".py"):
                            script_key = Path(tok).name.lower()
                            break

                lookup_keys = [k for k in (script_key, exe_base, comm_low) if k]
                desktop_hit = None
                for lk in lookup_keys:
                    if lk in self._desktop_apps:
                        desktop_hit = self._desktop_apps[lk]
                        break

                is_kernel_thread = (not cmdline and not exe_path) or ppid == 2 or pid == 2
                is_bg_service = (
                    comm_low in _BG_DESKTOP_SERVICES
                    or exe_base in _BG_DESKTOP_SERVICES
                    or "--gapplication-service" in cmdline
                )
                if desktop_hit is not None and not is_bg_service:
                    display_name, icon_name, desc = desktop_hit
                    category = "apps" if uid == self._my_uid else "system"
                    group_key = f"app:{display_name.lower()}"
                elif desktop_hit is not None and is_bg_service:
                    display_name, icon_name, desc = desktop_hit
                    category = "background" if uid == self._my_uid else "system"
                    group_key = f"bg:{display_name.lower()}"
                elif any(k in _KNOWN_GUI_BINARIES for k in lookup_keys) and uid == self._my_uid:
                    display_name = script_key or comm
                    icon_name = "application-x-executable"
                    desc = cmdline[:80] if cmdline else comm
                    category = "apps"
                    group_key = f"app:{comm_low}"
                elif is_kernel_thread or uid < 1000 or comm_low in _KNOWN_SYSTEM_COMMS or comm_low.startswith(("kworker", "ksoftirq", "migration", "rcu_", "irq/")):
                    display_name = comm
                    icon_name = "system-run"
                    desc = cmdline[:80] if cmdline else "Linux Kernel / System Process"
                    category = "system"
                    group_key = f"sys:{comm_low}"
                else:
                    display_name = comm
                    icon_name = "application-x-executable"
                    desc = cmdline[:80] if cmdline else comm
                    category = "background"
                    group_key = f"bg:{comm_low}"

                self._proc_meta_cache[meta_key] = (
                    uid, cmdline, exe_path, display_name, icon_name, category, group_key, desc
                )

            # Disk I/O bytes/s + real open FD handles (only read for current user's own processes to skip EACCES syscalls on root PIDs)
            disk_bps = 0.0
            handles = 0
            if uid == self._my_uid or self._my_uid == 0:
                own_pids.append(pid)
                handles = count_proc_handles(pid)
                io_txt = _read_text(pdir / "io")
                if io_txt:
                    r_b = 0
                    w_b = 0
                    for iline in io_txt.splitlines():
                        if iline.startswith("read_bytes:"):
                            try:
                                r_b = int(iline.split(":", 1)[1].strip())
                            except ValueError:
                                pass
                        elif iline.startswith("write_bytes:"):
                            try:
                                w_b = int(iline.split(":", 1)[1].strip())
                            except ValueError:
                                pass
                    tot_io = r_b + w_b
                    new_io_map[proc_key] = tot_io
                    if proc_key in self._prev_proc_io:
                        disk_bps = max(0, tot_io - self._prev_proc_io[proc_key]) / dt

            gpu_pct = round(proc_gpu_map.get(pid, 0.0), 1)

            procs.append(ProcessInfo(
                pid=pid,
                ppid=ppid,
                comm=comm,
                display_name=display_name,
                cmdline=cmdline or f"[{comm}]",
                exe_path=exe_path,
                user=self._uid_to_name(uid),
                uid=uid,
                state=state,
                nice=nice,
                threads=num_threads,
                handles=handles,
                cpu_pct=cpu_pct,
                mem_bytes=mem_bytes,
                mem_pct=mem_pct,
                disk_bps=disk_bps,
                net_bps=0.0,
                gpu_pct=gpu_pct,
                category=category,
                icon_name=icon_name,
                group_key=group_key,
                description=desc,
                is_suspended=(state == "T"),
            ))

        self._prev_proc_cpu = new_cpu_map
        self._prev_proc_io = new_io_map
        # Trigger non-blocking background per-process GPU telemetry refresh (~2s TTL)
        self._get_proc_gpu_snapshot(time.monotonic(), own_pids)
        # Prune exited PIDs from metadata cache
        if len(self._proc_meta_cache) > len(seen_meta_keys) + 64:
            self._proc_meta_cache = {k: v for k, v in self._proc_meta_cache.items() if k in seen_meta_keys}

        # Aggregate into Win10 collapsible ProcessGroups
        group_map: dict[str, list[ProcessInfo]] = {}
        for p in procs:
            group_map.setdefault(p.group_key, []).append(p)

        groups: list[ProcessGroup] = []
        for key, members in group_map.items():
            # Lead process: lowest PID or highest memory
            members.sort(key=lambda x: (-x.mem_bytes, x.pid))
            lead = members[0]
            all_susp = all(m.is_suspended for m in members)
            groups.append(ProcessGroup(
                key=key,
                display_name=lead.display_name,
                category=lead.category,
                icon_name=lead.icon_name,
                lead_pid=lead.pid,
                children=members,
                cpu_pct=min(100.0, sum(m.cpu_pct for m in members)),
                mem_bytes=sum(m.mem_bytes for m in members),
                mem_pct=min(100.0, sum(m.mem_pct for m in members)),
                disk_bps=sum(m.disk_bps for m in members),
                net_bps=sum(m.net_bps for m in members),
                gpu_pct=min(100.0, sum(m.gpu_pct for m in members)),
                status_text="suspended" if all_susp else "",
            ))

        return procs, groups, total_threads

    # -----------------------------------------------------------------------
    # Startup Items (XDG Autostart)
    # -----------------------------------------------------------------------

    def list_startup_items(self) -> list[StartupItem]:
        if not self._is_linux:
            return []
        sys_dir = Path("/etc/xdg/autostart")
        usr_dir = Path.home() / ".config/autostart"
        files: dict[str, tuple[Path, Path | None]] = {}

        if sys_dir.is_dir():
            for fp in sorted(sys_dir.glob("*.desktop")):
                files[fp.name] = (fp, None)
        if usr_dir.is_dir():
            for fp in sorted(usr_dir.glob("*.desktop")):
                if fp.name in files:
                    files[fp.name] = (files[fp.name][0], fp)
                else:
                    files[fp.name] = (fp, fp)

        items: list[StartupItem] = []
        for fname, (sys_fp, usr_fp) in sorted(files.items()):
            merged: dict[str, str] = {}
            try:
                merged.update(parse_desktop_file(sys_fp.read_text(encoding="utf-8", errors="replace"), self.lang))
            except OSError:
                pass
            if usr_fp is not None and usr_fp != sys_fp:
                try:
                    merged.update(parse_desktop_file(usr_fp.read_text(encoding="utf-8", errors="replace"), self.lang))
                except OSError:
                    pass

            name = merged.get("Name") or fname.removesuffix(".desktop")
            cmd = merged.get("Exec", "")
            icon = merged.get("Icon", "") or "application-x-executable"
            hidden = merged.get("Hidden", "false").lower() == "true"
            gnome_en = merged.get("X-GNOME-Autostart-enabled", "true").lower() != "false"
            enabled = (not hidden) and gnome_en

            # Heuristic publisher & startup impact
            low = (fname + " " + cmd + " " + name).lower()
            if "gnome" in low or "gtk" in low or "xdg" in low:
                publisher = "GNOME Project"
            elif "aero7" in low:
                publisher = "Aero7 Glass Suite"
            elif "redhat" in low or "alma" in low or "spice" in low:
                publisher = "AlmaLinux / Red Hat"
            elif "pipewire" in low or "pulse" in low or "wireplumber" in low:
                publisher = "FreeDesktop"
            else:
                publisher = Path(cmd.split()[0]).name if cmd else "Linux Desktop"

            if not enabled:
                impact = "none"
            elif any(h in low for h in _HEAVY_STARTUP_HINTS):
                impact = "high"
            elif any(h in low for h in _LOW_STARTUP_HINTS):
                impact = "low"
            else:
                impact = "medium"

            items.append(StartupItem(
                filename=fname,
                name=name,
                publisher=publisher,
                command=cmd,
                icon_name=icon,
                enabled=enabled,
                impact=impact,
                source_path=str(sys_fp),
                user_path=str(usr_dir / fname),
                comment=merged.get("Comment", ""),
            ))
        return items

    def set_startup_enabled(self, item: StartupItem, enabled: bool) -> tuple[bool, str]:
        """Non-destructively enable/disable an XDG autostart item in ~/.config/autostart."""
        usr_fp = Path(item.user_path)
        src_fp = Path(item.source_path)
        try:
            usr_fp.parent.mkdir(parents=True, exist_ok=True)
            if usr_fp.is_file():
                lines = usr_fp.read_text(encoding="utf-8", errors="replace").splitlines()
            elif src_fp.is_file():
                lines = src_fp.read_text(encoding="utf-8", errors="replace").splitlines()
            else:
                lines = ["[Desktop Entry]", "Type=Application", f"Name={item.name}", f"Exec={item.command}"]

            hidden_line = "Hidden=false" if enabled else "Hidden=true"
            gnome_line = "X-GNOME-Autostart-enabled=true" if enabled else "X-GNOME-Autostart-enabled=false"

            out_lines: list[str] = []
            in_desktop_entry = False
            saw_desktop_entry = False
            saw_hidden = False
            saw_gnome = False

            def _flush_missing_keys() -> None:
                nonlocal saw_hidden, saw_gnome
                trailing_blanks: list[str] = []
                while out_lines and out_lines[-1].strip() == "":
                    trailing_blanks.append(out_lines.pop())
                if not saw_hidden:
                    out_lines.append(hidden_line)
                    saw_hidden = True
                if not saw_gnome:
                    out_lines.append(gnome_line)
                    saw_gnome = True
                for blank in reversed(trailing_blanks):
                    out_lines.append(blank)

            for line in lines:
                s = line.strip()
                if s.startswith("[") and s.endswith("]"):
                    if in_desktop_entry:
                        _flush_missing_keys()
                    in_desktop_entry = (s == "[Desktop Entry]")
                    if in_desktop_entry:
                        saw_desktop_entry = True
                    out_lines.append(line)
                elif in_desktop_entry:
                    if s.startswith("Hidden="):
                        if not saw_hidden:
                            out_lines.append(hidden_line)
                            saw_hidden = True
                    elif s.startswith("X-GNOME-Autostart-enabled="):
                        if not saw_gnome:
                            out_lines.append(gnome_line)
                            saw_gnome = True
                    else:
                        out_lines.append(line)
                else:
                    out_lines.append(line)

            if not saw_desktop_entry:
                out_lines.append("[Desktop Entry]")
                out_lines.append(hidden_line)
                out_lines.append(gnome_line)
            elif in_desktop_entry:
                _flush_missing_keys()

            usr_fp.write_text("\n".join(out_lines) + "\n", encoding="utf-8")
            item.enabled = enabled
            return True, ""
        except OSError as exc:
            return False, str(exc)

    # -----------------------------------------------------------------------
    # systemd Services
    # -----------------------------------------------------------------------

    def list_services(self) -> list[ServiceItem]:
        if not self._is_linux:
            return []
        services: list[ServiceItem] = []

        # Map unit -> enabled/disabled state
        unit_states: dict[str, str] = {}
        try:
            out_uf = subprocess.check_output(
                ["systemctl", "list-unit-files", "--type=service", "--no-pager", "--no-legend", "--plain"],
                stderr=subprocess.DEVNULL,
                text=True,
                timeout=2.0,
                env=_c_env(),
            )
            for line in out_uf.splitlines():
                parts = line.split()
                if len(parts) >= 2:
                    unit_states[parts[0]] = parts[1]
        except Exception:
            pass

        # Map active units -> MainPID in a single fast call
        pid_map: dict[str, int] = {}
        try:
            out_p = subprocess.check_output(
                ["systemctl", "show", "*.service", "--property=Id,MainPID", "--no-pager"],
                stderr=subprocess.DEVNULL,
                text=True,
                timeout=2.5,
                env=_c_env(),
            )
            cur_id = ""
            for line in out_p.splitlines():
                if line.startswith("Id="):
                    cur_id = line.split("=", 1)[1].strip()
                elif line.startswith("MainPID=") and cur_id:
                    val = line.split("=", 1)[1].strip()
                    if val.isdigit():
                        pid_map[cur_id] = int(val)
        except Exception:
            pass

        try:
            out = subprocess.check_output(
                ["systemctl", "list-units", "--type=service", "--all", "--no-pager", "--no-legend", "--plain"],
                stderr=subprocess.DEVNULL,
                text=True,
                timeout=2.5,
                env=_c_env(),
            )
            for line in out.splitlines():
                parts = line.split(None, 4)
                if len(parts) < 4:
                    continue
                unit = parts[0]
                active = parts[2].lower()
                sub = parts[3].lower()
                desc = parts[4].strip() if len(parts) > 4 else ""
                if active == "active" and sub in ("running", "exited"):
                    status = "running" if sub == "running" else "stopped"
                    if sub == "exited":
                        status = "running"  # oneshot active service
                elif active == "failed":
                    status = "failed"
                elif active in ("activating", "reloading"):
                    status = "starting"
                else:
                    status = "stopped"

                services.append(ServiceItem(
                    name=unit.removesuffix(".service"),
                    unit=unit,
                    pid=pid_map.get(unit, 0),
                    description=desc,
                    status=status,
                    startup_state=unit_states.get(unit, "static"),
                    group=sub,
                ))
        except Exception:
            pass

        return services

    def control_service(self, unit: str, action: str) -> tuple[bool, str]:
        """Start, stop, or restart a systemd service using pkexec when unprivileged."""
        if action not in ("start", "stop", "restart"):
            return False, f"Invalid action: {action}"
        cmd = ["systemctl", action, unit] if os.geteuid() == 0 else ["pkexec", "systemctl", action, unit]
        try:
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=30.0, env=_c_env())
            if res.returncode == 0:
                return True, ""
            return False, (res.stderr or res.stdout or f"Exit code {res.returncode}").strip()
        except Exception as exc:
            return False, str(exc)

    # -----------------------------------------------------------------------
    # Process Actions
    # -----------------------------------------------------------------------

    def signal_process(self, pid: int, sig: int = signal.SIGTERM) -> tuple[bool, str]:
        try:
            os.kill(pid, sig)
            return True, ""
        except PermissionError:
            try:
                res = subprocess.run(
                    ["pkexec", "kill", f"-{int(sig)}", str(pid)],
                    capture_output=True,
                    text=True,
                    timeout=20.0,
                )
                return (res.returncode == 0), (res.stderr or "").strip()
            except Exception as exc:
                return False, str(exc)
        except ProcessLookupError:
            return True, ""
        except OSError as exc:
            return False, str(exc)

    def end_process_tree(self, root_pid: int, procs: list[ProcessInfo], force: bool = False) -> tuple[bool, str]:
        children_map: dict[int, list[int]] = {}
        for p in procs:
            children_map.setdefault(p.ppid, []).append(p.pid)
        to_kill: list[int] = []
        stack = [root_pid]
        seen = {root_pid}
        while stack:
            cur = stack.pop()
            to_kill.append(cur)
            for ch in children_map.get(cur, []):
                if ch not in seen:
                    seen.add(ch)
                    stack.append(ch)
        sig = signal.SIGKILL if force else signal.SIGTERM
        last_err = ""
        ok_all = True
        for pid in reversed(to_kill):
            ok, err = self.signal_process(pid, sig)
            if not ok:
                ok_all = False
                last_err = err
        return ok_all, last_err

    def set_process_nice(self, pid: int, nice_val: int) -> tuple[bool, str]:
        try:
            os.setpriority(os.PRIO_PROCESS, pid, nice_val)
            return True, ""
        except PermissionError:
            try:
                res = subprocess.run(
                    ["pkexec", "renice", "-n", str(nice_val), "-p", str(pid)],
                    capture_output=True,
                    text=True,
                    timeout=20.0,
                )
                return (res.returncode == 0), (res.stderr or "").strip()
            except Exception as exc:
                return False, str(exc)
        except OSError as exc:
            return False, str(exc)

    def get_process_affinity(self, pid: int) -> set[int]:
        try:
            if hasattr(os, "sched_getaffinity"):
                return set(os.sched_getaffinity(pid))
        except OSError:
            pass
        return set(range(max(1, self._static_cpu.get("logical_processors", 1))))

    def set_process_affinity(self, pid: int, cpus: set[int]) -> tuple[bool, str]:
        if not cpus:
            return False, "Select at least one CPU"
        try:
            if hasattr(os, "sched_setaffinity"):
                os.sched_setaffinity(pid, cpus)
                return True, ""
            return False, "Unsupported"
        except PermissionError:
            cpu_str = ",".join(str(c) for c in sorted(cpus))
            try:
                res = subprocess.run(
                    ["pkexec", "taskset", "-pc", cpu_str, str(pid)],
                    capture_output=True,
                    text=True,
                    timeout=20.0,
                )
                return (res.returncode == 0), (res.stderr or "").strip()
            except Exception as exc:
                return False, str(exc)
        except OSError as exc:
            return False, str(exc)

    def run_new_task(self, command: str, as_admin: bool = False) -> tuple[bool, str]:
        cmd = command.strip()
        if not cmd:
            return False, "Empty command"
        try:
            argv = shlex.split(cmd)
        except ValueError as exc:
            return False, str(exc)
        if as_admin:
            env_args = [
                f"{k}={os.environ[k]}"
                for k in ("DISPLAY", "WAYLAND_DISPLAY")
                if os.environ.get(k)
            ]
            argv = ["pkexec", "env", *env_args, "--", *argv]
        try:
            subprocess.Popen(argv, start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True, ""
        except Exception as exc:
            return False, str(exc)

    def open_file_location(self, exe_path: str) -> tuple[bool, str]:
        if not exe_path:
            return False, "Executable path unavailable"
        target = Path(exe_path)
        if target.is_dir():
            folder = target
        elif target.exists() or target.parent.exists():
            folder = target.parent
        else:
            folder = Path("/")

        explorer_bin: str | None = None
        for cand in (
            str(Path.home() / ".local/bin/aero7-explorer"),
            shutil.which("aero7-explorer") or "",
            "/usr/local/bin/aero7-explorer",
            "/usr/bin/aero7-explorer",
        ):
            if cand and Path(cand).is_file():
                explorer_bin = cand
                break

        try:
            if explorer_bin:
                subprocess.Popen([explorer_bin, folder.as_uri()], start_new_session=True)
            else:
                subprocess.Popen(["xdg-open", str(folder)], start_new_session=True)
            return True, ""
        except Exception as exc:
            return False, str(exc)

    def current_username(self) -> str:
        if pwd is not None:
            try:
                return pwd.getpwuid(os.getuid()).pw_name
            except Exception:
                pass
        return os.environ.get("USER") or os.environ.get("USERNAME") or "user"

    def list_user_sessions(self) -> list[UserSessionItem]:
        """Enumerate active Linux desktop/TTY/SSH user sessions via loginctl (with safe fallback)."""
        items: list[UserSessionItem] = []
        try:
            res = subprocess.run(
                ["loginctl", "list-sessions", "--no-legend", "--no-pager"],
                capture_output=True,
                text=True,
                timeout=3.0,
                env=_c_env(),
            )
            if res.returncode == 0:
                for line in res.stdout.splitlines():
                    parts = line.split()
                    if len(parts) < 3:
                        continue
                    sid, uid_s, uname = parts[0], parts[1], parts[2]
                    seat = parts[3] if len(parts) > 3 else ""
                    tty = parts[4] if len(parts) > 4 else ""
                    try:
                        uid_i = int(uid_s)
                    except ValueError:
                        uid_i = 0
                    # Query session type/state/remote host in one lightweight call
                    s_type = tty or seat or "console"
                    s_state = "Active"
                    client = "—"
                    try:
                        sh = subprocess.run(
                            ["loginctl", "show-session", sid, "-p", "Type", "-p", "State", "-p", "RemoteHost", "-p", "Desktop"],
                            capture_output=True,
                            text=True,
                            timeout=2.0,
                            env=_c_env(),
                        )
                        if sh.returncode == 0:
                            kv = {}
                            for sl in sh.stdout.splitlines():
                                if "=" in sl:
                                    k, v = sl.split("=", 1)
                                    kv[k.strip()] = v.strip()
                            st_val = kv.get("State", "").lower()
                            s_state = "Active" if st_val == "active" else ("Disconnected" if st_val == "closing" else "Online")
                            t_val = kv.get("Type", "")
                            desk_val = kv.get("Desktop", "")
                            if t_val and desk_val:
                                s_type = f"{desk_val} ({t_val})"
                            elif t_val:
                                s_type = t_val
                            if kv.get("RemoteHost"):
                                client = kv["RemoteHost"]
                    except Exception:
                        pass
                    items.append(
                        UserSessionItem(
                            user=uname,
                            session_id=sid,
                            uid=uid_i,
                            status=s_state,
                            client_name=client,
                            session_type=s_type,
                        )
                    )
        except Exception:
            pass

        if not items:
            items.append(
                UserSessionItem(
                    user=self.current_username(),
                    session_id="1",
                    uid=os.getuid() if hasattr(os, "getuid") else 1000,
                    status="Active",
                    client_name="localhost",
                    session_type=os.environ.get("XDG_SESSION_TYPE", "wayland"),
                )
            )
        return items

    def session_action(self, session_id: str, action: str) -> tuple[bool, str]:
        """Run lock-session (disconnect) or terminate-session (logoff) via loginctl (with pkexec fallback)."""
        cmd_verb = "lock-session" if action == "disconnect" else "terminate-session"
        try:
            res = subprocess.run(
                ["loginctl", cmd_verb, session_id],
                capture_output=True,
                text=True,
                timeout=6.0,
                env=_c_env(),
            )
            if res.returncode == 0:
                return True, ""
            err = (res.stderr or res.stdout or f"loginctl {cmd_verb} failed").strip()
            low = err.lower()
            if hasattr(os, "geteuid") and os.geteuid() != 0 and any(
                tok in low for tok in ("permission", "access denied", "interactive authentication", "not authorized")
            ):
                res2 = subprocess.run(
                    ["pkexec", "loginctl", cmd_verb, session_id],
                    capture_output=True,
                    text=True,
                    timeout=20.0,
                    env=_c_env(),
                )
                if res2.returncode == 0:
                    return True, ""
                return False, (res2.stderr or res2.stdout or err).strip()
            return False, err
        except Exception as exc:
            return False, str(exc)

    def power_action(self, action: str) -> tuple[bool, str]:
        """Classic Win7 Task Manager Shut Down menu actions."""
        cmd_map = {
            "suspend": ["systemctl", "suspend"],
            "hibernate": ["systemctl", "hibernate"],
            "poweroff": ["systemctl", "poweroff"],
            "reboot": ["systemctl", "reboot"],
            "lock": ["loginctl", "lock-session"],
            "logoff": ["gnome-session-quit", "--logout", "--no-prompt"],
        }
        argv = cmd_map.get(action)
        if not argv:
            return False, f"Unknown power action: {action}"
        try:
            subprocess.Popen(argv, start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True, ""
        except Exception as exc:
            return False, str(exc)

    def _sample_fallback(self, now: float) -> TelemetrySnapshot:
        """Minimal non-Linux stub so module imports and unit tests work anywhere."""
        return TelemetrySnapshot(
            timestamp=now,
            cpu=CpuSnapshot(logical_processors=4, physical_cores=4, per_core_pct=[12.0, 8.0, 15.0, 5.0]),
            memory=MemorySnapshot(total_bytes=16 * 1024**3, in_use_bytes=6 * 1024**3, available_bytes=10 * 1024**3, in_use_pct=37.5),
            disks=[],
            networks=[],
            gpus=[],
            processes=[],
            groups=[],
        )
