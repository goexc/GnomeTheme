"""Hardware video decoder (VA-API / NVDEC / Vulkan) & Hi-Fi audio stack diagnostics probe."""

from __future__ import annotations

import ctypes.util
import os
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class HardwareDecodeDiagnostics:
    """Summary of real system GPU / VA-API / NVDEC / Vulkan / Audio capabilities."""

    gpu_adapters: list[str] = field(default_factory=list)
    drm_render_nodes: list[str] = field(default_factory=list)
    vaapi_available: bool = False
    vaapi_detail: str = ""
    vaapi_codecs: list[str] = field(default_factory=list)
    nvdec_available: bool = False
    nvdec_detail: str = ""
    vulkan_available: bool = False
    vulkan_detail: str = ""
    audio_server: str = ""
    alsa_available: bool = False
    cpu_cores: int = 1
    is_virtual_gpu: bool = False

    @property
    def has_hwdec(self) -> bool:
        return self.vaapi_available or self.nvdec_available

    @property
    def uhd_readiness_summary(self) -> str:
        if self.nvdec_available:
            return "4K / 8K Hardware Decode Ready (NVIDIA NVDEC)"
        if self.vaapi_available:
            codecs = ", ".join(self.vaapi_codecs) if self.vaapi_codecs else "VA-API"
            return f"4K / 8K Hardware Decode Ready ({codecs})"
        if self.is_virtual_gpu:
            return (
                f"Software CPU Decode Only ({self.cpu_cores} cores, Virtual GPU: "
                f"{self.gpu_adapters[0] if self.gpu_adapters else 'VM'}) — 4K/8K uses multi-threaded CPU"
            )
        return f"Software CPU Decode Only ({self.cpu_cores} cores) — install VA-API/NVDEC drivers for 4K/8K H/W decode"


def _run_quick(cmd: list[str], timeout: float = 2.0) -> tuple[int, str]:
    try:
        proc = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=timeout,
            check=False,
        )
        return proc.returncode, proc.stdout or ""
    except Exception:
        return -1, ""


def probe_hardware_capabilities() -> HardwareDecodeDiagnostics:
    """Safely inspect GPU adapters, VA-API, NVDEC, Vulkan, and audio server readiness."""
    diag = HardwareDecodeDiagnostics(cpu_cores=os.cpu_count() or 1)

    # 1. DRM render nodes
    dri = Path("/dev/dri")
    if dri.is_dir():
        diag.drm_render_nodes = sorted(str(p) for p in dri.glob("renderD*"))

    # 2. GPU adapters via lspci (non-fatal)
    if shutil.which("lspci"):
        rc, out = _run_quick(["lspci"])
        if rc == 0:
            for line in out.splitlines():
                low = line.lower()
                if any(k in low for k in ("vga compatible", "3d controller", "display controller")):
                    parts = line.split(":", 2)
                    name = parts[-1].strip() if len(parts) >= 3 else line.strip()
                    diag.gpu_adapters.append(name)
                    if any(v in low for v in ("vmware", "virtualbox", "qxl", "bochs", "virtio", "hyper-v")):
                        diag.is_virtual_gpu = True

    # 3. VA-API probe
    vainfo_bin = shutil.which("vainfo")
    if vainfo_bin:
        rc, out = _run_quick([vainfo_bin], timeout=2.5)
        if rc == 0 and "VAEntrypointVLD" in out:
            diag.vaapi_available = True
            codecs: list[str] = []
            for label, needle in (
                ("H.264", "VAProfileH264"),
                ("HEVC 10-bit", "VAProfileHEVCMain10"),
                ("HEVC", "VAProfileHEVCMain"),
                ("VP9", "VAProfileVP9"),
                ("AV1", "VAProfileAV1"),
            ):
                if needle in out and label not in codecs:
                    if label == "HEVC" and "HEVC 10-bit" in codecs:
                        continue
                    codecs.append(label)
            diag.vaapi_codecs = codecs
            driver_line = next((l.strip() for l in out.splitlines() if "Driver version:" in l), "VA-API active")
            diag.vaapi_detail = f"{driver_line} ({', '.join(codecs) or 'VLD'})"
        else:
            diag.vaapi_detail = "vainfo found no active VA-API hardware decode driver"
    else:
        has_libva = bool(ctypes.util.find_library("va"))
        if has_libva and diag.drm_render_nodes and not diag.is_virtual_gpu:
            diag.vaapi_available = True
            diag.vaapi_detail = f"libva + {', '.join(diag.drm_render_nodes)} present (install libva-utils for profile list)"
        else:
            diag.vaapi_detail = (
                "Unavailable on virtual GPU"
                if diag.is_virtual_gpu
                else "No VA-API render driver detected (libva / mesa-va-drivers)"
            )

    # 4. NVIDIA NVDEC / CUDA probe
    has_nvidia_dev = Path("/dev/nvidia0").exists()
    has_cuda = bool(ctypes.util.find_library("cuda") or ctypes.util.find_library("nvcuvid"))
    if has_nvidia_dev and has_cuda:
        diag.nvdec_available = True
        diag.nvdec_detail = "/dev/nvidia0 + libcuda/libnvcuvid available"
    elif has_cuda:
        diag.nvdec_detail = "CUDA library found without active /dev/nvidia0 device"
    else:
        diag.nvdec_detail = "No NVIDIA NVDEC runtime detected"

    # 5. Vulkan probe
    has_vulkan = bool(ctypes.util.find_library("vulkan"))
    if has_vulkan and not diag.is_virtual_gpu:
        diag.vulkan_available = True
        diag.vulkan_detail = "libvulkan available"
    elif has_vulkan:
        diag.vulkan_detail = "libvulkan installed (software/virtual GPU)"
    else:
        diag.vulkan_detail = "libvulkan not installed"

    # 6. Audio stack (PipeWire / PulseAudio / ALSA)
    if shutil.which("pactl"):
        rc, out = _run_quick(["pactl", "info"])
        if rc == 0:
            srv = next((l.split(":", 1)[1].strip() for l in out.splitlines() if l.startswith("Server Name:")), "")
            spec = next((l.split(":", 1)[1].strip() for l in out.splitlines() if l.startswith("Default Sample Specification:")), "")
            diag.audio_server = f"{srv} ({spec})" if srv and spec else (srv or "PulseAudio/PipeWire")
    if not diag.audio_server:
        diag.audio_server = "PipeWire" if shutil.which("pipewire") else "ALSA / System Audio"
    diag.alsa_available = Path("/proc/asound/cards").is_file() or bool(shutil.which("aplay"))

    return diag
