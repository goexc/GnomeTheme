"""Hardware video decoder (VA-API / NVDEC / Vulkan) & Hi-Fi audio stack diagnostics probe."""

from __future__ import annotations

import ctypes
import ctypes.util
import os
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path


class _CuvidDecodeCaps(ctypes.Structure):
    """NVIDIA Video Codec SDK CUVIDDECODECAPS ABI struct."""

    _fields_ = [
        ("eCodecType", ctypes.c_int),
        ("eChromaFormat", ctypes.c_int),
        ("nBitDepthMinus8", ctypes.c_uint),
        ("reserved1", ctypes.c_uint * 3),
        ("bIsSupported", ctypes.c_ubyte),
        ("nNumNVDECs", ctypes.c_ubyte),
        ("nOutputFormatMask", ctypes.c_ushort),
        ("nMaxWidth", ctypes.c_uint),
        ("nMaxHeight", ctypes.c_uint),
        ("nMaxMBCount", ctypes.c_uint),
        ("nMinWidth", ctypes.c_ushort),
        ("nMinHeight", ctypes.c_ushort),
        ("bIsHistogramSupported", ctypes.c_ubyte),
        ("nCounterBitDepth", ctypes.c_ubyte),
        ("nMaxHistogramBins", ctypes.c_ushort),
        ("reserved3", ctypes.c_uint * 10),
    ]


# cudaVideoCodec enum values from cuviddec.h (4:2:0 chroma format = 1)
_NVDEC_PROBE_TARGETS: tuple[tuple[str, int, int], ...] = (
    ("H.264", 4, 0),
    ("HEVC 10-bit", 8, 2),
    ("HEVC", 8, 0),
    ("VP9 10-bit", 10, 2),
    ("VP9", 10, 0),
    ("AV1", 11, 0),
    ("MPEG2", 1, 0),
)


def _probe_nvdec_codecs() -> tuple[list[str], str]:
    """Query exact per-codec NVDEC capabilities via libcuda + libnvcuvid (safe no-op if unavailable)."""
    cuda_lib_name = ctypes.util.find_library("cuda") or "libcuda.so.1"
    cuvid_lib_name = ctypes.util.find_library("nvcuvid") or "libnvcuvid.so.1"
    cuda = None
    ctx = ctypes.c_void_p()
    ctx_created = False
    try:
        cuda = ctypes.CDLL(cuda_lib_name)
        nvcuvid = ctypes.CDLL(cuvid_lib_name)
        if int(cuda.cuInit(0)) != 0:
            return ([], "")
        dev = ctypes.c_int()
        if int(cuda.cuDeviceGet(ctypes.byref(dev), 0)) != 0:
            return ([], "")
        if int(cuda.cuCtxCreate_v2(ctypes.byref(ctx), 0, dev)) != 0:
            return ([], "")
        ctx_created = True

        codecs: list[str] = []
        max_w = 0
        max_h = 0
        for label, codec_id, bit_depth_minus_8 in _NVDEC_PROBE_TARGETS:
            caps = _CuvidDecodeCaps()
            caps.eCodecType = codec_id
            caps.eChromaFormat = 1  # cudaVideoChromaFormat_420
            caps.nBitDepthMinus8 = bit_depth_minus_8
            rc = int(nvcuvid.cuvidGetDecoderCaps(ctypes.byref(caps)))
            if rc == 0 and caps.bIsSupported:
                if label == "HEVC" and "HEVC 10-bit" in codecs:
                    continue
                if label == "VP9" and "VP9 10-bit" in codecs:
                    continue
                codecs.append(label)
                if int(caps.nMaxWidth) * int(caps.nMaxHeight) > max_w * max_h:
                    max_w = int(caps.nMaxWidth)
                    max_h = int(caps.nMaxHeight)

        max_res = f"{max_w}x{max_h}" if max_w > 0 and max_h > 0 else ""
        return (codecs, max_res)
    except Exception:
        return ([], "")
    finally:
        if ctx_created and cuda is not None and ctx:
            try:
                cuda.cuCtxDestroy_v2(ctx)
            except Exception:
                pass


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
    nvdec_codecs: list[str] = field(default_factory=list)
    nvdec_max_resolution: str = ""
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
    def has_hevc_hwdec(self) -> bool:
        """True when active NVDEC or VA-API explicitly supports HEVC/H.265 decoding."""
        if any(c.startswith("HEVC") for c in self.nvdec_codecs):
            return True
        if any(c.startswith("HEVC") for c in self.vaapi_codecs):
            return True
        return False

    @property
    def has_modern_uhd_hwdec(self) -> bool:
        """True when hardware decode supports at least one modern 4K/8K codec (HEVC/VP9/AV1)."""
        modern = ("HEVC", "VP9", "AV1")
        if self.nvdec_codecs:
            return any(c.startswith(modern) for c in self.nvdec_codecs)
        if self.vaapi_codecs:
            return any(c.startswith(modern) for c in self.vaapi_codecs)
        return self.nvdec_available or self.vaapi_available

    @property
    def recommended_quality_profile(self) -> str:
        """Suggest a balanced/fast/high-quality scaling profile suited to this machine's GPU & CPU."""
        if self.is_virtual_gpu:
            return "fast"
        if not self.has_modern_uhd_hwdec and self.cpu_cores <= 4:
            return "fast"
        if not self.has_modern_uhd_hwdec or self.cpu_cores <= 4:
            return "balanced"
        return "high-quality"

    @property
    def uhd_readiness_summary(self) -> str:
        if self.nvdec_available:
            if self.nvdec_codecs:
                supported = ", ".join(self.nvdec_codecs)
                if self.has_modern_uhd_hwdec:
                    return f"4K / 8K Hardware Decode Ready (NVIDIA NVDEC: {supported})"
                return (
                    f"Partial Hardware Decode (NVIDIA NVDEC: {supported}; "
                    f"HEVC/VP9/AV1 fall back to {self.cpu_cores}-core CPU software decode)"
                )
            return "4K / 8K Hardware Decode Ready (NVIDIA NVDEC)"
        if self.vaapi_available:
            if self.vaapi_codecs and not self.has_modern_uhd_hwdec:
                codecs = ", ".join(self.vaapi_codecs)
                return (
                    f"Partial Hardware Decode (VA-API: {codecs}; "
                    f"HEVC/VP9/AV1 fall back to {self.cpu_cores}-core CPU software decode)"
                )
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

    # 4. NVIDIA NVDEC / CUDA probe (with real per-codec CUVIDDECODECAPS query)
    has_nvidia_dev = Path("/dev/nvidia0").exists()
    has_cuda = bool(ctypes.util.find_library("cuda") or ctypes.util.find_library("nvcuvid"))
    if has_nvidia_dev and has_cuda:
        diag.nvdec_available = True
        nv_codecs, nv_max_res = _probe_nvdec_codecs()
        diag.nvdec_codecs = nv_codecs
        diag.nvdec_max_resolution = nv_max_res
        if nv_codecs:
            missing_modern = [
                c for c in ("HEVC", "VP9", "AV1")
                if not any(sc.startswith(c) for sc in nv_codecs)
            ]
            parts = [", ".join(nv_codecs)]
            if nv_max_res:
                parts.append(f"max {nv_max_res}")
            if missing_modern:
                parts.append(f"no {'/'.join(missing_modern)}")
            diag.nvdec_detail = f"/dev/nvidia0 + libnvcuvid ({'; '.join(parts)})"
        else:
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
