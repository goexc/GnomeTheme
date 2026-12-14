"""Module execution entrypoint: python3 -m wgestures_ui."""

from __future__ import annotations

import sys

from .app import main

if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
