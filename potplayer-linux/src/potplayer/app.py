"""Application bootstrap: CLI parsing, LC_NUMERIC=C for libmpv, single-instance IPC & Qt launch."""

from __future__ import annotations

import argparse
import locale
import sys
from typing import Optional

from . import __app_id__, __app_name__, __version__
from .core.config import ConfigStore
from .core.constants import FRAME_BORDERLESS, FRAME_MINIMAL
from .core.ipc import SingleInstanceServer
from .engine import probe_all_backends
from .engine.hw_probe import probe_hardware_capabilities


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="potplayer-linux",
        description="PotPlayer for Linux — Standalone PySide6 frameless minimalist media player",
    )
    parser.add_argument("files", nargs="*", help="Media files, folders, playlists (.dpl/.m3u8), or URLs to open")
    parser.add_argument(
        "--backend",
        choices=("auto", "mpv", "gstreamer", "qt"),
        default=None,
        help="Override playback engine backend",
    )
    parser.add_argument(
        "--frame",
        choices=(FRAME_MINIMAL, FRAME_BORDERLESS),
        default=None,
        help="Override window style (minimal or borderless auto-hide)",
    )
    parser.add_argument("--enqueue", action="store_true", help="Append files to current playlist instead of replacing")
    parser.add_argument("--new-instance", action="store_true", help="Force launching a separate window instance")
    parser.add_argument("--fullscreen", action="store_true", help="Start directly in fullscreen cinema mode")
    parser.add_argument("--diagnostics", action="store_true", help="Print engine probe diagnostics and exit")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def run_diagnostics() -> int:
    print(f"{__app_name__} Linux v{__version__}")
    print("-" * 64)
    for pr in probe_all_backends():
        status = f"OK ({pr.version})" if pr.available else "MISSING"
        print(f"  {pr.name:<14}: {status:<24} | {pr.detail}")
    hw = probe_hardware_capabilities()
    print("-" * 64)
    print(f"  GPU Adapter   : {', '.join(hw.gpu_adapters) or 'Unknown'}")
    print(f"  VA-API        : {'OK' if hw.vaapi_available else 'UNAVAILABLE':<12} | {hw.vaapi_detail}")
    print(f"  NVDEC         : {'OK' if hw.nvdec_available else 'UNAVAILABLE':<12} | {hw.nvdec_detail}")
    print(f"  Vulkan        : {'OK' if hw.vulkan_available else 'UNAVAILABLE':<12} | {hw.vulkan_detail}")
    print(f"  Audio Server  : {hw.audio_server} (ALSA: {'yes' if hw.alsa_available else 'no'})")
    print(f"  4K/8K Status  : {hw.uhd_readiness_summary}")
    print(f"  Recommended   : quality_profile={hw.recommended_quality_profile}")
    return 0


def _apply_first_run_hw_defaults(config: ConfigStore) -> None:
    """Tune initial rendering profile once on brand-new installs for legacy GPUs / low-core CPUs."""
    if config.path.is_file():
        return
    try:
        hw = probe_hardware_capabilities()
    except Exception:
        return
    rec = hw.recommended_quality_profile
    if rec == "fast":
        config.set("video.quality_profile", "fast")
        config.set("video.deep_color_10bit", False)
        config.set("video.fast_sw_decode", True)
    elif rec == "balanced":
        config.set("video.quality_profile", "balanced")
        config.set("video.deep_color_10bit", False)


def main(argv: Optional[list[str]] = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    if args.diagnostics:
        return run_diagnostics()

    from PySide6.QtCore import Qt
    from PySide6.QtGui import QSurfaceFormat
    from PySide6.QtWidgets import QApplication

    # Configure alpha-capable double-buffered OpenGL surface before QApplication for QOpenGLWidget + libmpv
    fmt = QSurfaceFormat()
    fmt.setAlphaBufferSize(8)
    fmt.setDepthBufferSize(24)
    fmt.setSwapBehavior(QSurfaceFormat.SwapBehavior.DoubleBuffer)
    QSurfaceFormat.setDefaultFormat(fmt)

    qt_argv = sys.argv if argv is None else [sys.argv[0], *argv]
    app = QApplication(qt_argv)
    app.setApplicationName(__app_name__)
    app.setDesktopFileName(__app_id__)
    app.setApplicationVersion(__version__)
    app.setQuitOnLastWindowClosed(True)

    # Critical: QApplication sets LC_NUMERIC from system locale; libmpv strictly requires "C"!
    try:
        locale.setlocale(locale.LC_NUMERIC, "C")
    except locale.Error:
        pass

    config = ConfigStore()
    _apply_first_run_hw_defaults(config)

    # Single-instance PotPlayer IPC check
    allow_multi = args.new_instance or bool(config.get("general.multiple_instances", False))
    ipc: Optional[SingleInstanceServer] = None
    if not allow_multi:
        probe_ipc = SingleInstanceServer(on_message=lambda _msg: None)
        if probe_ipc.try_send_to_existing({"paths": args.files, "enqueue": bool(args.enqueue)}):
            return 0

    from .ui.main_window import PotPlayerMainWindow

    win = PotPlayerMainWindow(
        config=config,
        backend_override=args.backend,
        frame_override=args.frame,
    )

    if not allow_multi:
        ipc = SingleInstanceServer(on_message=win.handle_ipc_message)
        ipc.start()

    win.show()
    if args.fullscreen:
        win.toggle_fullscreen()

    if args.files:
        win.handle_dropped_paths(args.files, replace_album=not args.enqueue)

    try:
        return app.exec()
    finally:
        if ipc is not None:
            ipc.close()
