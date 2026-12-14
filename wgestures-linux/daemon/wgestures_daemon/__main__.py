"""CLI entrypoint for `python3 -m wgestures_daemon`."""

from __future__ import annotations

import argparse
import logging
import sys

from . import __version__
from .app import WGesturesDaemon
from .inputd_client import InputdClient, UnixSocketInputdTransport


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="wgestures-daemon",
        description="WGestures for Linux core gesture recognition and command daemon",
    )
    parser.add_argument(
        "--config-dir",
        default=None,
        help="Override config directory (default: $XDG_CONFIG_HOME/wgestures-linux)",
    )
    parser.add_argument(
        "--socket",
        default=None,
        help="Override wgestures-inputd Unix socket path (default: /run/wgestures/inputd.sock)",
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        help="Enable verbose debug logging",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"wgestures-daemon {__version__}",
    )
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.debug else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    transport = UnixSocketInputdTransport(socket_path=args.socket)
    inputd_client = InputdClient(transport=transport)
    daemon = WGesturesDaemon(
        config_dir=args.config_dir,
        inputd_client=inputd_client,
    )
    daemon.run_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
