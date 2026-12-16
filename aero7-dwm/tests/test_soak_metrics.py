#!/usr/bin/env python3
"""
Unit test suite for `aero7-dwm/scripts/soak_test.sh` (Track C3 / RC v0.6.0).

Verifies:
  - Script presence, executable bash shebang, pure Unix LF line endings, no UTF-8 BOM
  - Clean-room OSS compliance (zero private IPs, zero credentials, zero hardcoded services)
  - Safety redlines (`trap cleanup EXIT INT TERM`, transient unit stop/reset-failed,
    guaranteed `chvt $RETURN_VT` restore, read-only `systemctl is-active` on protected services)
  - `bash -n` syntax check when `bash` is available in PATH (plus structural validation)
  - Embedded Python 3 soak analyzer extracted directly from `soak_test.sh`:
      * stdlib-only import audit
      * steady-state RSS drift (20% warmup exclusion, leak detection, negative drift, boundary)
      * peak VRAM budget enforcement & `nvidia-smi` zero-fallback tolerance
      * compositor liveness (non-zero exit, dead PID, PID restart, premature exit)
      * protected services pre/during/post enforcement
      * malformed/empty/single-row CSV resilience
      * CLI subprocess `summary.json` generation & PASS(0)/FAIL(1) exit codes
"""

from __future__ import annotations

import ast
import json
import re
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from typing import Any

DWM_ROOT = Path(__file__).resolve().parents[1]
SOAK_SCRIPT = DWM_ROOT / "scripts" / "soak_test.sh"

BEGIN_MARKER = "# --- BEGIN AERO7 SOAK ANALYZER ---"
END_MARKER = "# --- END AERO7 SOAK ANALYZER ---"

CSV_HEADER = (
    "elapsed_s,compositor_pid,rss_kib,fd_count,"
    "gpu_util_pct,vram_mib,pstate,temp_c,protected_ok"
)


def _extract_embedded_analyzer_source() -> str:
    text = SOAK_SCRIPT.read_text(encoding="utf-8")
    start = text.find(BEGIN_MARKER)
    end = text.find(END_MARKER)
    if start == -1 or end == -1 or end <= start:
        raise AssertionError("Embedded Python analyzer markers not found in soak_test.sh")
    return text[start : end + len(END_MARKER)] + "\n"


def _load_embedded_analyzer() -> types.ModuleType:
    source = _extract_embedded_analyzer_source()
    mod = types.ModuleType("aero7_soak_analyzer")
    code = compile(source, str(SOAK_SCRIPT), "exec")
    exec(code, mod.__dict__)
    return mod


def _write_csv(path: Path, rows: list[tuple[Any, ...]], *, header: str = CSV_HEADER) -> Path:
    lines = [header]
    for row in rows:
        lines.append(",".join(str(cell) for cell in row))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


analyzer = _load_embedded_analyzer()


class TestSoakScriptContracts(unittest.TestCase):
    def test_script_exists_shebang_lf_and_no_bom(self) -> None:
        self.assertTrue(SOAK_SCRIPT.is_file(), f"Missing {SOAK_SCRIPT}")
        for file_path in (SOAK_SCRIPT, Path(__file__).resolve()):
            raw = file_path.read_bytes()
            self.assertFalse(
                raw.startswith(b"\xef\xbb\xbf"),
                f"{file_path.name} must not have UTF-8 BOM",
            )
            self.assertNotIn(
                b"\r\n",
                raw,
                f"{file_path.name} must use pure Unix LF line endings",
            )
        text = SOAK_SCRIPT.read_text(encoding="utf-8")
        self.assertTrue(
            text.startswith("#!/usr/bin/env bash\n"),
            "soak_test.sh must start with #!/usr/bin/env bash",
        )

    def test_clean_room_oss_audit(self) -> None:
        text = SOAK_SCRIPT.read_text(encoding="utf-8")

        # No RFC-1918 private LAN IPv4 literals anywhere in the script
        rfc1918_patterns = (
            r"\b192\.168\.\d{1,3}\.\d{1,3}\b",
            r"\b10\.\d{1,3}\.\d{1,3}\.\d{1,3}\b",
            r"\b172\.(?:1[6-9]|2\d|3[0-1])\.\d{1,3}\.\d{1,3}\b",
        )
        for pat in rfc1918_patterns:
            self.assertIsNone(
                re.search(pat, text),
                f"Private IP literal matched forbidden pattern {pat}",
            )

        # No hardcoded credential / password patterns
        cred_patterns = (
            r"\bsshpass\b",
            r"\bSSHPASS\b",
            r"(?i)\b(?:password|passwd|api_key|secret_key)\s*=",
        )
        for pat in cred_patterns:
            self.assertIsNone(
                re.search(pat, text),
                f"Credential literal matched forbidden pattern {pat}",
            )

        # Protected services default must come strictly from AERO7_PROTECTED_SERVICES (empty default)
        self.assertIn('PROTECT_SERVICES="${AERO7_PROTECTED_SERVICES:-}"', text)

        # Every destructive systemctl verb must target ONLY the transient "${UNIT}.service"
        for match in re.finditer(
            r"^\s*systemctl\s+(stop|restart|reload|kill|reset-failed|disable|mask)\s+(.+)$",
            text,
            re.MULTILINE,
        ):
            verb, target = match.group(1), match.group(2).strip()
            self.assertIn(
                '"${UNIT}.service"',
                target,
                f"systemctl {verb} must only target transient UNIT, got: {target}",
            )
            self.assertNotIn("$svc", target)

        # Protected services audit must use strictly read-only `systemctl is-active`
        self.assertRegex(text, r'systemctl\s+is-active\s+--quiet\s+"\$svc"')

    def test_safety_trap_cli_flags_and_kms_launch_contract(self) -> None:
        text = SOAK_SCRIPT.read_text(encoding="utf-8")

        # Mandatory trap & cleanup guarantees
        self.assertIn("trap cleanup EXIT INT TERM", text)
        self.assertIn('systemctl stop "${UNIT}.service"', text)
        self.assertIn('systemctl reset-failed "${UNIT}.service"', text)
        self.assertIn('chvt "$RETURN_VT"', text)

        # All required CLI flags
        required_flags = (
            "--duration-secs",
            "--sample-interval-secs",
            "--vt",
            "--return-vt",
            "--user",
            "--dwm-bin",
            "--out-dir",
            "--max-vram-mib",
            "--max-rss-drift-pct",
            "--protect-services",
            "--workloads",
            "--dry-run",
            "--analyze-csv",
        )
        for flag in required_flags:
            self.assertIn(flag, text, f"Missing CLI flag {flag}")

        # PID-1 systemd-run KMS invocation properties
        required_systemd_tokens = (
            "systemd-run",
            '--property="TTYPath=/dev/tty${VT}"',
            '--property="StandardInput=tty-force"',
            '--setenv="XDG_SEAT=seat0"',
            '--setenv="XDG_VTNR=${VT}"',
            '/usr/sbin/runuser -l "$TARGET_USER" -c "$INNER_CMD"',
            "--kms --exit-after-ms",
        )
        for token in required_systemd_tokens:
            self.assertIn(token, text, f"Missing KMS launch token: {token}")

        # Exact CSV schema, /proc probes, nvidia-smi query & optional portal self-test
        self.assertIn(CSV_HEADER, text)
        self.assertIn("VmRSS:", text)
        self.assertIn("/proc/${pid}/fd", text)
        self.assertIn(
            "--query-gpu=utilization.gpu,memory.used,pstate,temperature.gpu",
            text,
        )
        self.assertIn("xdg-desktop-portal-aero7", text)
        self.assertIn("--self-test-screenshot", text)

    def test_bash_syntax_and_structure(self) -> None:
        text = SOAK_SCRIPT.read_text(encoding="utf-8")
        # Structural heredoc & block sanity check (runs on both Windows and Linux)
        self.assertEqual(text.count("<<'__AERO7_SOAK_ANALYZER_PY__'"), 1)
        self.assertEqual(
            len(re.findall(r"^__AERO7_SOAK_ANALYZER_PY__$", text, re.MULTILINE)),
            1,
        )
        # Strip embedded Python & usage heredocs before counting bash block keywords
        bash_only = re.sub(
            r"<<'__AERO7_SOAK_ANALYZER_PY__'.*?^__AERO7_SOAK_ANALYZER_PY__$",
            "",
            text,
            flags=re.DOTALL | re.MULTILINE,
        )
        bash_only = re.sub(
            r"<<'EOF'.*?^EOF$",
            "",
            bash_only,
            flags=re.DOTALL | re.MULTILINE,
        )
        # Strip full-line comments and check block delimiters per line
        bash_lines = [ln for ln in bash_only.splitlines() if not ln.lstrip().startswith("#")]
        if_count = sum(1 for ln in bash_lines if re.match(r"^\s*if\s", ln))
        fi_count = sum(1 for ln in bash_lines if re.match(r"^\s*fi(?:\s|;|$)", ln))
        self.assertEqual(if_count, fi_count, f"Unbalanced if ({if_count}) / fi ({fi_count})")
        case_count = sum(1 for ln in bash_lines if re.match(r"^\s*case\s", ln))
        esac_count = sum(1 for ln in bash_lines if re.match(r"^\s*esac(?:\s|;|$)", ln))
        self.assertEqual(
            case_count, esac_count, f"Unbalanced case ({case_count}) / esac ({esac_count})"
        )
        loop_count = sum(1 for ln in bash_lines if re.match(r"^\s*(?:for|while)\s", ln))
        done_count = sum(1 for ln in bash_lines if re.match(r"^\s*done(?:\s|;|$)", ln))
        self.assertEqual(
            loop_count, done_count, f"Unbalanced loops ({loop_count}) / done ({done_count})"
        )

        # Real `bash -n` syntax validation whenever `bash` is available in PATH
        bash_exe = shutil.which("bash")
        if bash_exe:
            proc = subprocess.run(
                [bash_exe, "-n", str(SOAK_SCRIPT)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(
                proc.returncode,
                0,
                f"bash -n failed:\nstdout={proc.stdout}\nstderr={proc.stderr}",
            )

    def test_embedded_analyzer_uses_only_stdlib_imports(self) -> None:
        source = _extract_embedded_analyzer_source()
        tree = ast.parse(source, filename=str(SOAK_SCRIPT))
        stdlib = set(sys.stdlib_module_names)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    self.assertIn(top, stdlib, f"Non-stdlib import in analyzer: {top}")
            elif isinstance(node, ast.ImportFrom) and node.module:
                top = node.module.split(".")[0]
                self.assertIn(top, stdlib, f"Non-stdlib import in analyzer: {top}")


class TestSoakAnalyzerGates(unittest.TestCase):
    def test_passing_steady_state_soak_with_warmup_ramp(self) -> None:
        # 60s soak: large +40% RSS ramp during initial 20% warmup (0..12s),
        # followed by stable steady-state growth of +1.8% (140000 -> 142520 KiB).
        rows = [
            (0, 4200, 100000, 28, 15, 220, "P0", 45, 1),
            (5, 4200, 125000, 35, 18, 260, "P0", 47, 1),
            (10, 4200, 138000, 40, 14, 285, "P0", 48, 1),
            (15, 4200, 140000, 42, 12, 297, "P0", 49, 1),  # first sample >= 20% (12s)
            (20, 4200, 140500, 42, 10, 295, "P0", 49, 1),
            (30, 4200, 141200, 43, 8, 290, "P0", 48, 1),
            (40, 4200, 141800, 43, 5, 280, "P8", 46, 1),
            (50, 4200, 142100, 43, 2, 275, "P8", 45, 1),
            (60, 4200, 142520, 44, 0, 272, "P8", 44, 1),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            csv_path = _write_csv(Path(tmp) / "samples.csv", rows)
            summary = analyzer.analyze_soak_csv(
                csv_path,
                max_vram_mib=450.0,
                max_rss_drift_pct=5.0,
                expected_duration_secs=60.0,
                sample_interval_secs=5.0,
                compositor_exit_code=0,
                pre_protected_ok=True,
                post_protected_ok=True,
                portal_self_test="passed",
                protected_services=["example-web", "example-db"],
                workloads=["aero7-explorer", "glxgears"],
            )

        self.assertTrue(summary["passed"], summary["failure_reasons"])
        self.assertEqual(summary["status"], "PASS")
        self.assertEqual(summary["failure_reasons"], [])
        self.assertEqual(summary["metrics"]["rss_baseline_elapsed_s"], 15.0)
        self.assertEqual(summary["metrics"]["rss_baseline_kib"], 140000)
        self.assertEqual(summary["metrics"]["rss_final_kib"], 142520)
        self.assertAlmostEqual(summary["metrics"]["rss_drift_pct"], 1.8, places=3)
        self.assertEqual(summary["metrics"]["vram_peak_mib"], 297.0)
        self.assertEqual(summary["metrics"]["compositor_pids"], [4200])
        self.assertEqual(summary["metrics"]["pstates"], ["P0", "P8"])
        self.assertEqual(summary["metrics"]["portal_self_test"], "passed")
        for gate_name in ("rss_drift", "peak_vram", "compositor_alive", "protected_services"):
            self.assertTrue(summary["gates"][gate_name]["passed"], gate_name)

    def test_passing_negative_rss_drift_and_gpu_zero_fallback(self) -> None:
        # 4-hour (14400s) trace with nvidia-smi absent (0 fallback) and RSS release (-3.2%).
        rows = [
            (0, 9001, 130000, 30, 0, 0, "0", 0, 1),
            (2880, 9001, 150000, 44, 0, 0, "0", 0, 1),  # exact 20% warmup mark
            (7200, 9001, 148000, 44, 0, 0, "0", 0, 1),
            (10800, 9001, 146500, 43, 0, 0, "0", 0, 1),
            (14395, 9001, 145200, 43, 0, 0, "0", 0, 1),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            csv_path = _write_csv(Path(tmp) / "samples.csv", rows)
            summary = analyzer.analyze_soak_csv(
                csv_path,
                max_vram_mib=450.0,
                max_rss_drift_pct=5.0,
                expected_duration_secs=14400.0,
                sample_interval_secs=5.0,
            )

        self.assertTrue(summary["passed"], summary["failure_reasons"])
        self.assertAlmostEqual(summary["metrics"]["rss_drift_pct"], -3.2, places=3)
        self.assertEqual(summary["metrics"]["vram_peak_mib"], 0.0)
        self.assertTrue(summary["gates"]["compositor_alive"]["passed"])

    def test_failing_rss_leak_exceeds_drift_limit(self) -> None:
        rows = [
            (0, 5010, 120000, 30, 10, 240, "P0", 46, 1),
            (10, 5010, 140000, 36, 12, 260, "P0", 47, 1),  # 20% mark of 50s
            (20, 5010, 146000, 39, 12, 265, "P0", 47, 1),
            (30, 5010, 151000, 42, 12, 270, "P0", 48, 1),
            (40, 5010, 156000, 45, 11, 275, "P0", 48, 1),
            (50, 5010, 160000, 48, 11, 280, "P0", 48, 1),  # +14.2857% drift
        ]
        with tempfile.TemporaryDirectory() as tmp:
            csv_path = _write_csv(Path(tmp) / "leak.csv", rows)
            summary = analyzer.analyze_soak_csv(
                csv_path,
                max_vram_mib=450.0,
                max_rss_drift_pct=5.0,
                expected_duration_secs=50.0,
            )

        self.assertFalse(summary["passed"])
        self.assertEqual(summary["status"], "FAIL")
        self.assertFalse(summary["gates"]["rss_drift"]["passed"])
        self.assertAlmostEqual(summary["metrics"]["rss_drift_pct"], 14.2857, places=3)
        self.assertTrue(summary["gates"]["peak_vram"]["passed"])
        self.assertTrue(summary["gates"]["compositor_alive"]["passed"])
        self.assertTrue(summary["gates"]["protected_services"]["passed"])
        self.assertTrue(any("RSS drift" in r for r in summary["failure_reasons"]))

    def test_rss_drift_exact_threshold_boundary(self) -> None:
        # Exactly +5.0% (100000 -> 105000) passes; +5.01% (100000 -> 105010) fails.
        rows_exact = [
            (0, 777, 90000, 20, 5, 210, "P8", 40, 1),
            (10, 777, 100000, 25, 5, 220, "P8", 40, 1),
            (50, 777, 105000, 25, 5, 220, "P8", 40, 1),
        ]
        rows_over = [
            (0, 777, 90000, 20, 5, 210, "P8", 40, 1),
            (10, 777, 100000, 25, 5, 220, "P8", 40, 1),
            (50, 777, 105010, 25, 5, 220, "P8", 40, 1),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            exact = analyzer.analyze_soak_csv(
                _write_csv(Path(tmp) / "exact.csv", rows_exact),
                max_rss_drift_pct=5.0,
            )
            over = analyzer.analyze_soak_csv(
                _write_csv(Path(tmp) / "over.csv", rows_over),
                max_rss_drift_pct=5.0,
            )

        self.assertTrue(exact["passed"])
        self.assertEqual(exact["metrics"]["rss_drift_pct"], 5.0)
        self.assertFalse(over["passed"])
        self.assertFalse(over["gates"]["rss_drift"]["passed"])
        self.assertGreater(over["metrics"]["rss_drift_pct"], 5.0)

    def test_failing_peak_vram_exceeds_budget(self) -> None:
        rows = [
            (0, 6100, 140000, 35, 10, 250, "P0", 48, 1),
            (10, 6100, 141000, 36, 20, 340, "P0", 51, 1),
            (20, 6100, 141500, 36, 42, 488, "P0", 56, 1),  # exceeds 450 MiB gate
            (30, 6100, 141800, 36, 12, 310, "P0", 50, 1),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            csv_path = _write_csv(Path(tmp) / "vram.csv", rows)
            summary = analyzer.analyze_soak_csv(
                csv_path,
                max_vram_mib=450.0,
                max_rss_drift_pct=5.0,
                expected_duration_secs=30.0,
            )

        self.assertFalse(summary["passed"])
        self.assertFalse(summary["gates"]["peak_vram"]["passed"])
        self.assertEqual(summary["gates"]["peak_vram"]["actual_mib"], 488.0)
        self.assertTrue(summary["gates"]["rss_drift"]["passed"])
        self.assertTrue(summary["gates"]["compositor_alive"]["passed"])
        self.assertTrue(any("peak VRAM" in r for r in summary["failure_reasons"]))

    def test_failing_compositor_crashes_and_premature_exit(self) -> None:
        healthy_rows = [
            (0, 8001, 140000, 35, 5, 240, "P8", 44, 1),
            (5, 8001, 140200, 35, 5, 242, "P8", 44, 1),
            (10, 8001, 140400, 35, 5, 242, "P8", 44, 1),
            (15, 8001, 140500, 35, 5, 242, "P8", 44, 1),
        ]
        dead_pid_rows = [
            (0, 8001, 140000, 35, 5, 240, "P8", 44, 1),
            (5, 8001, 140200, 35, 5, 242, "P8", 44, 1),
            (10, 0, 0, 0, 0, 200, "P8", 41, 1),
        ]
        restarted_pid_rows = [
            (0, 8001, 140000, 35, 5, 240, "P8", 44, 1),
            (5, 8001, 140200, 35, 5, 242, "P8", 44, 1),
            (10, 8099, 140300, 35, 5, 245, "P8", 44, 1),
        ]

        with tempfile.TemporaryDirectory() as tmp:
            # (a) Non-zero compositor exit code (e.g., SIGSEGV = 139)
            sigsegv = analyzer.analyze_soak_csv(
                _write_csv(Path(tmp) / "sigsegv.csv", healthy_rows),
                expected_duration_secs=15.0,
                compositor_exit_code=139,
            )
            # (b) Premature termination (ended at 15s when 60s was expected)
            premature = analyzer.analyze_soak_csv(
                _write_csv(Path(tmp) / "premature.csv", healthy_rows),
                expected_duration_secs=60.0,
                sample_interval_secs=5.0,
                compositor_exit_code=0,
            )
            # (c) Dead PID sample mid-run
            dead_pid = analyzer.analyze_soak_csv(
                _write_csv(Path(tmp) / "dead.csv", dead_pid_rows),
                expected_duration_secs=10.0,
                compositor_exit_code=0,
            )
            # (d) PID restart mid-run
            restarted = analyzer.analyze_soak_csv(
                _write_csv(Path(tmp) / "restart.csv", restarted_pid_rows),
                expected_duration_secs=10.0,
                compositor_exit_code=0,
            )

        for label, result in (
            ("sigsegv", sigsegv),
            ("premature", premature),
            ("dead_pid", dead_pid),
            ("restarted", restarted),
        ):
            self.assertFalse(result["passed"], f"{label} should fail")
            self.assertFalse(result["gates"]["compositor_alive"]["passed"], f"{label} alive gate")
            self.assertGreaterEqual(
                result["gates"]["compositor_alive"]["crashes_detected"],
                1,
                f"{label} crash count",
            )

    def test_failing_protected_services_mid_run_and_post_check(self) -> None:
        mid_fail_rows = [
            (0, 3001, 140000, 30, 5, 230, "P8", 42, 1),
            (5, 3001, 140100, 30, 5, 232, "P8", 42, 0),  # protected service flap
            (10, 3001, 140200, 30, 5, 232, "P8", 42, 1),
        ]
        all_ok_rows = [
            (0, 3001, 140000, 30, 5, 230, "P8", 42, 1),
            (5, 3001, 140100, 30, 5, 232, "P8", 42, 1),
            (10, 3001, 140200, 30, 5, 232, "P8", 42, 1),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            mid_fail = analyzer.analyze_soak_csv(
                _write_csv(Path(tmp) / "mid.csv", mid_fail_rows),
                protected_services=["svc-alpha"],
            )
            post_fail = analyzer.analyze_soak_csv(
                _write_csv(Path(tmp) / "post.csv", all_ok_rows),
                post_protected_ok=False,
                protected_services=["svc-alpha"],
            )

        self.assertFalse(mid_fail["passed"])
        self.assertFalse(mid_fail["gates"]["protected_services"]["passed"])
        self.assertEqual(mid_fail["metrics"]["protected_samples_failed"], 1)

        self.assertFalse(post_fail["passed"])
        self.assertFalse(post_fail["gates"]["protected_services"]["passed"])
        self.assertFalse(post_fail["gates"]["protected_services"]["post_check_ok"])

    def test_failing_empty_single_row_and_bad_header_csv(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            empty_csv = _write_csv(Path(tmp) / "empty.csv", [])
            single_csv = _write_csv(
                Path(tmp) / "single.csv",
                [(0, 1234, 140000, 30, 5, 220, "P8", 40, 1)],
            )
            bad_header_csv = _write_csv(
                Path(tmp) / "bad_header.csv",
                [(0, 1234)],
                header="elapsed_s,compositor_pid",
            )

            empty_res = analyzer.analyze_soak_csv(empty_csv)
            single_res = analyzer.analyze_soak_csv(single_csv)
            bad_res = analyzer.analyze_soak_csv(bad_header_csv)

        self.assertFalse(empty_res["passed"])
        self.assertEqual(empty_res["metrics"]["sample_count"], 0)
        self.assertFalse(single_res["passed"])
        self.assertFalse(single_res["gates"]["rss_drift"]["passed"])
        self.assertFalse(bad_res["passed"])
        self.assertTrue(any("missing required columns" in r for r in bad_res["failure_reasons"]))

    def test_analyzer_cli_subprocess_writes_summary_json_and_exit_codes(self) -> None:
        source = _extract_embedded_analyzer_source()
        pass_rows = [
            (0, 2200, 120000, 30, 8, 240, "P0", 45, 1),
            (5, 2200, 140000, 36, 10, 280, "P0", 47, 1),
            (10, 2200, 140800, 36, 6, 275, "P8", 45, 1),
            (15, 2200, 141200, 36, 4, 270, "P8", 44, 1),
            (20, 2200, 141500, 36, 2, 265, "P8", 43, 1),
        ]
        fail_rows = [
            (0, 2200, 120000, 30, 8, 240, "P0", 45, 1),
            (5, 2200, 140000, 36, 10, 512, "P0", 58, 1),  # VRAM > 450
            (20, 2200, 175000, 90, 12, 520, "P0", 59, 1),  # RSS +25%
        ]

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            pass_csv = _write_csv(tmp_dir / "pass.csv", pass_rows)
            pass_json = tmp_dir / "pass_summary.json"
            proc_pass = subprocess.run(
                [
                    sys.executable,
                    "-",
                    str(pass_csv),
                    str(pass_json),
                    "450",
                    "5.0",
                    "20",
                    "5",
                    "0",
                    "1",
                    "1",
                    "passed",
                    "svc-a,svc-b",
                    "aero7-explorer,glxgears",
                ],
                input=source,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc_pass.returncode, 0, proc_pass.stderr + proc_pass.stdout)
            self.assertTrue(pass_json.is_file())
            parsed_pass = json.loads(pass_json.read_text(encoding="utf-8"))
            self.assertEqual(parsed_pass["status"], "PASS")
            self.assertEqual(parsed_pass["config"]["protected_services"], ["svc-a", "svc-b"])

            fail_csv = _write_csv(tmp_dir / "fail.csv", fail_rows)
            fail_json = tmp_dir / "fail_summary.json"
            proc_fail = subprocess.run(
                [
                    sys.executable,
                    "-",
                    str(fail_csv),
                    str(fail_json),
                    "450",
                    "5.0",
                    "20",
                    "5",
                    "0",
                    "1",
                    "1",
                    "not_installed",
                    "",
                    "glxgears",
                ],
                input=source,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc_fail.returncode, 1, proc_fail.stderr + proc_fail.stdout)
            parsed_fail = json.loads(fail_json.read_text(encoding="utf-8"))
            self.assertEqual(parsed_fail["status"], "FAIL")
            self.assertFalse(parsed_fail["gates"]["rss_drift"]["passed"])
            self.assertFalse(parsed_fail["gates"]["peak_vram"]["passed"])

            # If bash is available (e.g. on Linux / AlmaLinux 10.3), also verify CLI modes end-to-end
            bash_exe = shutil.which("bash")
            if bash_exe:
                sh_json = tmp_dir / "bash_summary.json"
                sh_proc = subprocess.run(
                    [
                        bash_exe,
                        str(SOAK_SCRIPT),
                        "--analyze-csv",
                        str(pass_csv),
                        "--summary-out",
                        str(sh_json),
                        "--max-vram-mib",
                        "450",
                        "--max-rss-drift-pct",
                        "5.0",
                    ],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(sh_proc.returncode, 0, sh_proc.stderr + sh_proc.stdout)
                self.assertEqual(
                    json.loads(sh_json.read_text(encoding="utf-8"))["status"],
                    "PASS",
                )

                # Dry-run with a dummy executable must exit 0 without switching VTs
                fake_bin = tmp_dir / "fake-aero7-dwm"
                fake_bin.write_text("#!/usr/bin/env bash\nexit 0\n", encoding="utf-8")
                fake_bin.chmod(0o755)
                dry_proc = subprocess.run(
                    [
                        bash_exe,
                        str(SOAK_SCRIPT),
                        "--dry-run",
                        "--dwm-bin",
                        str(fake_bin),
                        "--duration-secs",
                        "30",
                    ],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(dry_proc.returncode, 0, dry_proc.stderr + dry_proc.stdout)
                self.assertIn("Planned KMS launch command", dry_proc.stdout)


if __name__ == "__main__":
    unittest.main()
