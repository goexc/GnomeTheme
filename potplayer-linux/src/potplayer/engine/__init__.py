"""Playback engine factory: libmpv primary -> GStreamer automatic fallback -> QtMultimedia -> Dummy."""

from __future__ import annotations

from typing import Optional

from .base import BackendProbeResult, MediaBackend
from .libmpv_ctypes import find_and_load_libmpv


def probe_libmpv() -> BackendProbeResult:
    lib, path = find_and_load_libmpv()
    if lib is None:
        return BackendProbeResult(
            name="libmpv",
            available=False,
            detail="libmpv.so.2 / libmpv.so.1 not found (install mpv-libs / libmpv2)",
        )
    try:
        ver = int(lib.mpv_client_api_version())
        ver_str = f"API {ver >> 16}.{ver & 0xFFFF}"
    except Exception:
        ver_str = "detected"
    return BackendProbeResult(name="libmpv", available=True, version=ver_str, detail=path)


def probe_gstreamer() -> BackendProbeResult:
    try:
        import gi

        gi.require_version("Gst", "1.0")
        from gi.repository import Gst

        if not Gst.is_initialized():
            Gst.init([])
        return BackendProbeResult(
            name="GStreamer",
            available=True,
            version=Gst.version_string(),
            detail="gi.repository.Gst 1.0",
        )
    except Exception as exc:
        return BackendProbeResult(name="GStreamer", available=False, detail=f"Unavailable: {exc}")


def probe_qt_multimedia() -> BackendProbeResult:
    try:
        from PySide6.QtMultimedia import QMediaPlayer  # noqa: F401

        return BackendProbeResult(
            name="QtMultimedia",
            available=True,
            version="PySide6.QtMultimedia",
            detail="Built-in Qt6 fallback",
        )
    except Exception as exc:
        return BackendProbeResult(name="QtMultimedia", available=False, detail=str(exc))


def probe_all_backends() -> list[BackendProbeResult]:
    """Return live availability diagnostics for all supported engines."""
    return [
        probe_libmpv(),
        probe_gstreamer(),
        probe_qt_multimedia(),
    ]


def select_backend_id(preferred: str = "auto", probes: Optional[list[BackendProbeResult]] = None) -> str:
    """Resolve the best available backend ID given user preference and probe table."""
    table = probes if probes is not None else probe_all_backends()
    avail = {p.name.lower(): p.available for p in table}
    map_key = {"mpv": "libmpv", "gstreamer": "gstreamer", "qt": "qtmultimedia"}

    pref = (preferred or "auto").lower()
    if pref in map_key and avail.get(map_key[pref], False):
        return pref

    # Priority order: libmpv -> GStreamer -> QtMultimedia -> Dummy
    for bid, pname in (("mpv", "libmpv"), ("gstreamer", "gstreamer"), ("qt", "qtmultimedia")):
        if avail.get(pname, False):
            return bid
    return "dummy"


def create_backend(
    preferred: str = "auto",
    parent=None,
    hwdec: str = "auto-safe",
    volume_max: int = 200,
) -> MediaBackend:
    """Instantiate the selected playback backend with automatic graceful fallback on runtime error."""
    chosen = select_backend_id(preferred)
    order: list[str] = [chosen]
    for fallback in ("mpv", "gstreamer", "qt", "dummy"):
        if fallback not in order:
            order.append(fallback)

    for bid in order:
        try:
            if bid == "mpv":
                from .mpv_backend import LibMpvBackend

                return LibMpvBackend(parent=parent, hwdec=hwdec, volume_max=volume_max)
            if bid == "gstreamer":
                from .gst_backend import GStreamerBackend

                return GStreamerBackend(parent=parent, hwdec=hwdec, volume_max=volume_max)
            if bid == "qt":
                from .qt_backend import QtMultimediaBackend

                return QtMultimediaBackend(parent=parent, hwdec=hwdec, volume_max=volume_max)
            from .qt_backend import DummyBackend

            return DummyBackend(parent=parent)
        except Exception:
            continue

    from .qt_backend import DummyBackend

    return DummyBackend(parent=parent)
