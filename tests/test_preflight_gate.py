#!/usr/bin/env python3
"""
Gate test wrapping `.agents/skills/aero7-deploy-verify/scripts/preflight.py --strict-i18n`.

Avoids duplicating the fast local static checks (Python compile, token & CSS template
validation, extension metadata/XML/JS syntax, 5-language i18n parity, windowGlass APP_ID
coverage, and icon-manifest.json integrity) while keeping them enforced inside `unittest`
and `pytest` runs.
"""

from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
PREFLIGHT_SCRIPT = (
    REPO_ROOT / ".agents" / "skills" / "aero7-deploy-verify" / "scripts" / "preflight.py"
)


class TestPreflightGate(unittest.TestCase):
    def test_preflight_script_exists(self) -> None:
        self.assertTrue(
            PREFLIGHT_SCRIPT.is_file(),
            f"Missing preflight script at {PREFLIGHT_SCRIPT}",
        )

    def test_preflight_strict_i18n_passes(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(PREFLIGHT_SCRIPT), "--strict-i18n"],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
        )
        combined = f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
        self.assertEqual(
            proc.returncode,
            0,
            f"preflight.py --strict-i18n failed with exit code {proc.returncode}.\n{combined}",
        )
        self.assertIn("--- Preflight PASSED", proc.stdout, combined)
        self.assertIn("errors=0", proc.stdout, combined)
        for expected_ok in (
            "[OK]   Python compile",
            "[OK]   Tokens & templates",
            "[OK]   Extension metadata, XML schema & JS",
            "[OK]   App i18n parity",
            "[OK]   icon-manifest.json",
        ):
            self.assertIn(expected_ok, proc.stdout, combined)


if __name__ == "__main__":
    unittest.main()
