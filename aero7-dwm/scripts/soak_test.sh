#!/usr/bin/env bash
# Aero7 DWM — Bare-Metal Endurance / Soak Test Harness (Track C3 / RC v0.6.0)
#
# Launches `aero7-dwm --kms` on a spare virtual terminal via PID-1 `systemd-run`,
# samples compositor RSS/FDs, GPU/VRAM/pstate/temp (`nvidia-smi`), and optional
# user-specified read-only systemd service health into `$OUT_DIR/samples.csv`,
# triggers an optional mid-run `xdg-desktop-portal-aero7 --self-test-screenshot`
# check when installed, and evaluates pass/fail gates via an embedded Python 3
# analyzer writing `$OUT_DIR/summary.json`.
#
# Safety invariants:
#   - Always installs `trap cleanup EXIT INT TERM` to stop the transient unit,
#     reset failed state, and restore `chvt $RETURN_VT` (default 2).
#   - Protected services (`--protect-services` / `AERO7_PROTECTED_SERVICES`) are
#     ONLY inspected read-only via `systemctl is-active` — never stopped/restarted.

set -uo pipefail

# ---------------------------------------------------------------------------
# Defaults
# ---------------------------------------------------------------------------
DURATION_SECS=14400
DURATION_EXPLICIT=0
SAMPLE_INTERVAL_SECS=5
VT=3
RETURN_VT=2
TARGET_USER="d"
DWM_BIN="/usr/local/bin/aero7-dwm"
OUT_DIR="/tmp/aero7-dwm-soak"
MAX_VRAM_MIB="450"
MAX_RSS_DRIFT_PCT="5.0"
PROTECT_SERVICES="${AERO7_PROTECTED_SERVICES:-}"
WORKLOADS="aero7-explorer,aero7-control-panel,aero7-notepad,glxgears"
DRY_RUN=0
ANALYZE_CSV=""
SUMMARY_OUT=""
ANALYZE_EXIT_CODE=0
EXTRA_ARGS=""
SKIP_PORTAL_CHECK=0

# Runtime state guarded by cleanup trap
UNIT=""
LIVE_SESSION_ACTIVE=0
CLEANUP_DONE=0
SCRIPT_FINISHED=0

# ---------------------------------------------------------------------------
# Usage & logging helpers
# ---------------------------------------------------------------------------
usage() {
    cat <<'EOF'
Usage: soak_test.sh [OPTIONS]

Options:
  --duration-secs <N>         Total soak duration in seconds (default: 14400 = 4h)
  --sample-interval-secs <N>  Sampling period in seconds (default: 5)
  --vt <N>                    Spare VT number for KMS compositor (default: 3)
  --return-vt <N>             Primary VT to restore on exit (default: 2)
  --user <name>               Desktop user running compositor (default: d)
  --dwm-bin <path>            Path to aero7-dwm binary (default: /usr/local/bin/aero7-dwm)
  --out-dir <dir>             Output directory for logs/CSV/JSON (default: /tmp/aero7-dwm-soak)
  --max-vram-mib <N>          Peak VRAM pass gate in MiB (default: 450)
  --max-rss-drift-pct <F>     Max steady-state RSS drift % after 20% warmup (default: 5.0)
  --protect-services <csv>    Comma-separated systemd services to audit read-only as active
                              (also reads AERO7_PROTECTED_SERVICES env var)
  --workloads <csv>           Comma-separated workloads launched via --cmd
                              (default: aero7-explorer,aero7-control-panel,aero7-notepad,glxgears)
  --extra-args <str>          Extra flags appended to aero7-dwm command line
  --skip-portal-check         Skip optional mid-run xdg-desktop-portal-aero7 self-test
  --dry-run                   Validate binaries & print planned command without switching VT
  --analyze-csv <path>        Evaluate an existing samples.csv without running KMS
  --summary-out <path>        Override summary.json output path (default: <out-dir>/summary.json)
  --compositor-exit-code <N>  Exit code passed to --analyze-csv evaluator (default: 0)
  -h, --help                  Show this help and exit
EOF
}

log_info() {
    printf '[soak %s] %s\n' "$(date -u +%H:%M:%S)" "$*"
}

log_warn() {
    printf '[soak %s] WARN: %s\n' "$(date -u +%H:%M:%S)" "$*" >&2
}

log_err() {
    printf '[soak %s] ERROR: %s\n' "$(date -u +%H:%M:%S)" "$*" >&2
}

die() {
    log_err "$*"
    SCRIPT_FINISHED=1
    exit 2
}

trim_ws() {
    local s="$1"
    s="${s#"${s%%[![:space:]]*}"}"
    s="${s%"${s##*[![:space:]]}"}"
    printf '%s' "$s"
}

sanitize_num() {
    local v
    v="$(trim_ws "$1")"
    if [[ "$v" =~ ^[0-9]+(\.[0-9]+)?$ ]]; then
        printf '%s' "$v"
    else
        printf '0'
    fi
}

sanitize_pstate() {
    local v
    v="$(trim_ws "$1")"
    if [[ -z "$v" || "$v" == "[N/A]" || "$v" == "N/A" || "$v" == "[Not Supported]" ]]; then
        printf '0'
    else
        printf '%s' "${v//[ ,]/}"
    fi
}

shell_quote() {
    local s="$1"
    local out="'"
    local i ch
    for (( i = 0; i < ${#s}; i++ )); do
        ch="${s:i:1}"
        if [[ "$ch" == "'" ]]; then
            out+="'\\''"
        else
            out+="$ch"
        fi
    done
    out+="'"
    printf '%s' "$out"
}

is_pos_int() {
    [[ "$1" =~ ^[1-9][0-9]*$ ]]
}

is_nonneg_num() {
    [[ "$1" =~ ^[0-9]+(\.[0-9]+)?$ ]]
}

# ---------------------------------------------------------------------------
# Guaranteed VT & transient unit cleanup trap
# ---------------------------------------------------------------------------
cleanup() {
    local rc=$?
    if [[ "$CLEANUP_DONE" -eq 1 ]]; then
        return "$rc"
    fi
    CLEANUP_DONE=1
    trap - EXIT INT TERM

    if [[ "$LIVE_SESSION_ACTIVE" -eq 1 ]]; then
        if [[ -n "$UNIT" ]]; then
            systemctl stop "${UNIT}.service" >/dev/null 2>&1 || true
            systemctl reset-failed "${UNIT}.service" >/dev/null 2>&1 || true
        fi
        if command -v chvt >/dev/null 2>&1; then
            chvt "$RETURN_VT" >/dev/null 2>&1 || true
        fi
        LIVE_SESSION_ACTIVE=0
    fi

    if [[ "$SCRIPT_FINISHED" -eq 0 && "$rc" -eq 0 ]]; then
        rc=130
    fi
    exit "$rc"
}
trap cleanup EXIT INT TERM

# ---------------------------------------------------------------------------
# Argument parsing
# ---------------------------------------------------------------------------
require_arg() {
    if [[ $# -lt 2 || -z "$2" ]]; then
        die "Option $1 requires a value"
    fi
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --duration-secs)
            require_arg "$1" "${2:-}"
            DURATION_SECS="$2"
            DURATION_EXPLICIT=1
            shift 2
            ;;
        --sample-interval-secs)
            require_arg "$1" "${2:-}"
            SAMPLE_INTERVAL_SECS="$2"
            shift 2
            ;;
        --vt)
            require_arg "$1" "${2:-}"
            VT="$2"
            shift 2
            ;;
        --return-vt)
            require_arg "$1" "${2:-}"
            RETURN_VT="$2"
            shift 2
            ;;
        --user)
            require_arg "$1" "${2:-}"
            TARGET_USER="$2"
            shift 2
            ;;
        --dwm-bin)
            require_arg "$1" "${2:-}"
            DWM_BIN="$2"
            shift 2
            ;;
        --out-dir)
            require_arg "$1" "${2:-}"
            OUT_DIR="$2"
            shift 2
            ;;
        --max-vram-mib)
            require_arg "$1" "${2:-}"
            MAX_VRAM_MIB="$2"
            shift 2
            ;;
        --max-rss-drift-pct)
            require_arg "$1" "${2:-}"
            MAX_RSS_DRIFT_PCT="$2"
            shift 2
            ;;
        --protect-services)
            if [[ $# -lt 2 ]]; then
                die "Option $1 requires a value (may be empty string)"
            fi
            PROTECT_SERVICES="$2"
            shift 2
            ;;
        --workloads)
            if [[ $# -lt 2 ]]; then
                die "Option $1 requires a value (may be empty string)"
            fi
            WORKLOADS="$2"
            shift 2
            ;;
        --extra-args)
            if [[ $# -lt 2 ]]; then
                die "Option $1 requires a value"
            fi
            EXTRA_ARGS="$2"
            shift 2
            ;;
        --skip-portal-check)
            SKIP_PORTAL_CHECK=1
            shift
            ;;
        --dry-run)
            DRY_RUN=1
            shift
            ;;
        --analyze-csv)
            require_arg "$1" "${2:-}"
            ANALYZE_CSV="$2"
            shift 2
            ;;
        --summary-out)
            require_arg "$1" "${2:-}"
            SUMMARY_OUT="$2"
            shift 2
            ;;
        --compositor-exit-code)
            require_arg "$1" "${2:-}"
            ANALYZE_EXIT_CODE="$2"
            shift 2
            ;;
        -h|--help)
            usage
            SCRIPT_FINISHED=1
            exit 0
            ;;
        *)
            die "Unknown argument: $1 (use --help for usage)"
            ;;
    esac
done

# Validate numeric parameters
is_pos_int "$DURATION_SECS" || die "--duration-secs must be a positive integer (got: $DURATION_SECS)"
is_pos_int "$SAMPLE_INTERVAL_SECS" || die "--sample-interval-secs must be a positive integer (got: $SAMPLE_INTERVAL_SECS)"
is_pos_int "$VT" && [[ "$VT" -le 63 ]] || die "--vt must be an integer between 1 and 63 (got: $VT)"
is_pos_int "$RETURN_VT" && [[ "$RETURN_VT" -le 63 ]] || die "--return-vt must be an integer between 1 and 63 (got: $RETURN_VT)"
is_nonneg_num "$MAX_VRAM_MIB" || die "--max-vram-mib must be a non-negative number (got: $MAX_VRAM_MIB)"
is_nonneg_num "$MAX_RSS_DRIFT_PCT" || die "--max-rss-drift-pct must be a non-negative number (got: $MAX_RSS_DRIFT_PCT)"
[[ "$ANALYZE_EXIT_CODE" =~ ^-?[0-9]+$ ]] || die "--compositor-exit-code must be an integer (got: $ANALYZE_EXIT_CODE)"

# ---------------------------------------------------------------------------
# Embedded Python 3 Soak Analyzer
# ---------------------------------------------------------------------------
run_analyzer() {
    local csv_path="$1"
    local summary_path="$2"
    local expected_duration="$3"
    local comp_exit_code="$4"
    local pre_prot_ok="$5"
    local post_prot_ok="$6"
    local portal_status="$7"

    local py_bin=""
    if command -v python3 >/dev/null 2>&1; then
        py_bin="python3"
    elif command -v python >/dev/null 2>&1; then
        py_bin="python"
    else
        die "python3 is required to analyze soak telemetry"
    fi

    "$py_bin" - \
        "$csv_path" \
        "$summary_path" \
        "$MAX_VRAM_MIB" \
        "$MAX_RSS_DRIFT_PCT" \
        "$expected_duration" \
        "$SAMPLE_INTERVAL_SECS" \
        "$comp_exit_code" \
        "$pre_prot_ok" \
        "$post_prot_ok" \
        "$portal_status" \
        "$PROTECT_SERVICES" \
        "$WORKLOADS" <<'__AERO7_SOAK_ANALYZER_PY__'
# --- BEGIN AERO7 SOAK ANALYZER ---
from __future__ import annotations

import csv
import datetime
import json
import math
import sys
from pathlib import Path
from typing import Any

REQUIRED_COLUMNS = (
    "elapsed_s",
    "compositor_pid",
    "rss_kib",
    "fd_count",
    "gpu_util_pct",
    "vram_mib",
    "pstate",
    "temp_c",
    "protected_ok",
)


def _split_csv_list(raw: str) -> list[str]:
    return [item.strip() for item in raw.split(",") if item.strip()]


def _parse_float(value: Any, default: float = 0.0) -> float:
    try:
        parsed = float(str(value).strip())
        if math.isnan(parsed) or math.isinf(parsed):
            return default
        return parsed
    except (TypeError, ValueError):
        return default


def _parse_int(value: Any, default: int = 0) -> int:
    try:
        return int(round(_parse_float(value, float(default))))
    except (TypeError, ValueError):
        return default


def analyze_soak_csv(
    csv_path: str | Path,
    *,
    max_vram_mib: float = 450.0,
    max_rss_drift_pct: float = 5.0,
    expected_duration_secs: float = 0.0,
    sample_interval_secs: float = 5.0,
    compositor_exit_code: int = 0,
    pre_protected_ok: bool = True,
    post_protected_ok: bool = True,
    portal_self_test: str = "not_run",
    protected_services: list[str] | None = None,
    workloads: list[str] | None = None,
) -> dict[str, Any]:
    path = Path(csv_path)
    rows: list[dict[str, Any]] = []
    failure_reasons: list[str] = []

    if not path.is_file():
        failure_reasons.append(f"samples CSV not found: {path}")
    else:
        with path.open("r", encoding="utf-8", newline="") as fh:
            reader = csv.DictReader(fh)
            fieldnames = list(reader.fieldnames or [])
            missing_cols = [c for c in REQUIRED_COLUMNS if c not in fieldnames]
            if missing_cols:
                failure_reasons.append(
                    f"samples CSV missing required columns: {', '.join(missing_cols)}"
                )
            else:
                for raw_row in reader:
                    if not any((v or "").strip() for v in raw_row.values()):
                        continue
                    rows.append(
                        {
                            "elapsed_s": _parse_float(raw_row.get("elapsed_s"), 0.0),
                            "compositor_pid": _parse_int(raw_row.get("compositor_pid"), 0),
                            "rss_kib": _parse_int(raw_row.get("rss_kib"), 0),
                            "fd_count": _parse_int(raw_row.get("fd_count"), 0),
                            "gpu_util_pct": _parse_float(raw_row.get("gpu_util_pct"), 0.0),
                            "vram_mib": _parse_float(raw_row.get("vram_mib"), 0.0),
                            "pstate": str(raw_row.get("pstate", "0")).strip() or "0",
                            "temp_c": _parse_float(raw_row.get("temp_c"), 0.0),
                            "protected_ok": _parse_int(raw_row.get("protected_ok"), 0),
                        }
                    )

    sample_count = len(rows)
    if sample_count == 0 and not failure_reasons:
        failure_reasons.append("samples CSV contains 0 telemetry rows")

    # Alive rows for RSS steady-state computation
    valid_rss_rows = [r for r in rows if r["compositor_pid"] > 0 and r["rss_kib"] > 0]
    distinct_pids = sorted({r["compositor_pid"] for r in rows if r["compositor_pid"] > 0})
    dead_samples = sum(1 for r in rows if r["compositor_pid"] <= 0 or r["rss_kib"] <= 0)
    pid_restarts = max(0, len(distinct_pids) - 1)
    elapsed_max_s = max((r["elapsed_s"] for r in rows), default=0.0)

    # Gate 1: Steady-state RSS drift (baseline after initial 20% warmup vs final sample)
    rss_warmup_cutoff_s: float | None = None
    rss_baseline_elapsed_s: float | None = None
    rss_baseline_kib: int | None = None
    rss_final_elapsed_s: float | None = None
    rss_final_kib: int | None = None
    rss_peak_kib: int | None = None
    rss_drift_pct: float | None = None
    rss_gate_ok = False

    if len(valid_rss_rows) >= 2:
        span_s = valid_rss_rows[-1]["elapsed_s"] - valid_rss_rows[0]["elapsed_s"]
        if span_s > 0.0:
            rss_warmup_cutoff_s = round(valid_rss_rows[0]["elapsed_s"] + span_s * 0.20, 3)
            baseline_idx = next(
                (i for i, r in enumerate(valid_rss_rows) if r["elapsed_s"] >= rss_warmup_cutoff_s),
                len(valid_rss_rows) - 2,
            )
            baseline_idx = min(baseline_idx, len(valid_rss_rows) - 2)
        else:
            rss_warmup_cutoff_s = valid_rss_rows[0]["elapsed_s"]
            baseline_idx = min(int(len(valid_rss_rows) * 0.20), len(valid_rss_rows) - 2)

        baseline_row = valid_rss_rows[baseline_idx]
        final_row = valid_rss_rows[-1]
        rss_baseline_elapsed_s = baseline_row["elapsed_s"]
        rss_baseline_kib = baseline_row["rss_kib"]
        rss_final_elapsed_s = final_row["elapsed_s"]
        rss_final_kib = final_row["rss_kib"]
        rss_peak_kib = max(r["rss_kib"] for r in valid_rss_rows)
        rss_drift_pct = round(
            ((rss_final_kib - rss_baseline_kib) / float(rss_baseline_kib)) * 100.0,
            4,
        )
        rss_gate_ok = rss_drift_pct <= max_rss_drift_pct
        if not rss_gate_ok:
            failure_reasons.append(
                f"steady-state RSS drift {rss_drift_pct:.2f}% exceeds limit {max_rss_drift_pct:.2f}% "
                f"(baseline={rss_baseline_kib} KiB @ t={rss_baseline_elapsed_s}s, "
                f"final={rss_final_kib} KiB @ t={rss_final_elapsed_s}s)"
            )
    else:
        if valid_rss_rows:
            rss_peak_kib = valid_rss_rows[0]["rss_kib"]
        failure_reasons.append(
            f"insufficient valid RSS samples ({len(valid_rss_rows)} < 2) for drift calculation"
        )

    # Gate 2: Peak VRAM <= MAX_VRAM_MIB
    vram_peak_mib = max((r["vram_mib"] for r in rows), default=None)
    vram_mean_mib = (
        round(sum(r["vram_mib"] for r in rows) / sample_count, 2) if sample_count else None
    )
    vram_gate_ok = (vram_peak_mib is not None) and (vram_peak_mib <= max_vram_mib)
    if vram_peak_mib is not None and not vram_gate_ok:
        failure_reasons.append(
            f"peak VRAM {vram_peak_mib:.1f} MiB exceeds limit {max_vram_mib:.1f} MiB"
        )

    # Gate 3: Compositor alive for full duration (0 crashes / non-zero exit)
    min_required_elapsed_s = 0.0
    duration_ok = True
    if expected_duration_secs > 0.0:
        tolerance_s = max(sample_interval_secs * 1.5, 5.0)
        min_required_elapsed_s = max(0.0, round(expected_duration_secs - tolerance_s, 3))
        duration_ok = elapsed_max_s >= min_required_elapsed_s

    crashes_detected = (
        dead_samples
        + pid_restarts
        + (1 if compositor_exit_code != 0 else 0)
        + (0 if duration_ok else 1)
    )
    alive_gate_ok = (
        sample_count > 0
        and compositor_exit_code == 0
        and dead_samples == 0
        and pid_restarts == 0
        and duration_ok
    )
    if compositor_exit_code != 0:
        failure_reasons.append(f"compositor exited with non-zero status {compositor_exit_code}")
    if dead_samples > 0:
        failure_reasons.append(f"compositor dead/missing in {dead_samples} telemetry sample(s)")
    if pid_restarts > 0:
        failure_reasons.append(
            f"compositor PID changed mid-soak ({pid_restarts} restart(s): {distinct_pids})"
        )
    if not duration_ok:
        failure_reasons.append(
            f"compositor ended prematurely at t={elapsed_max_s:.1f}s "
            f"(required >= {min_required_elapsed_s:.1f}s for duration={expected_duration_secs:.1f}s)"
        )

    # Gate 4: All protected services remained active
    protected_samples_ok = sum(1 for r in rows if r["protected_ok"] == 1)
    protected_samples_failed = sum(1 for r in rows if r["protected_ok"] != 1)
    protected_gate_ok = (
        sample_count > 0
        and protected_samples_failed == 0
        and bool(pre_protected_ok)
        and bool(post_protected_ok)
    )
    if not pre_protected_ok:
        failure_reasons.append("one or more protected services were inactive before soak start")
    if protected_samples_failed > 0:
        failure_reasons.append(
            f"protected service audit failed in {protected_samples_failed} sample(s)"
        )
    if not post_protected_ok:
        failure_reasons.append("one or more protected services were inactive after soak end")

    passed = (
        len(failure_reasons) == 0
        and rss_gate_ok
        and vram_gate_ok
        and alive_gate_ok
        and protected_gate_ok
    )

    fd_initial = valid_rss_rows[0]["fd_count"] if valid_rss_rows else None
    fd_final = valid_rss_rows[-1]["fd_count"] if valid_rss_rows else None
    fd_peak = max((r["fd_count"] for r in rows), default=None)
    gpu_util_peak = max((r["gpu_util_pct"] for r in rows), default=None)
    gpu_util_mean = (
        round(sum(r["gpu_util_pct"] for r in rows) / sample_count, 2) if sample_count else None
    )
    temp_peak = max((r["temp_c"] for r in rows), default=None)
    pstates = sorted({r["pstate"] for r in rows if r["pstate"]})

    return {
        "schema_version": 1,
        "status": "PASS" if passed else "FAIL",
        "passed": passed,
        "timestamp_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "config": {
            "duration_secs": expected_duration_secs,
            "sample_interval_secs": sample_interval_secs,
            "max_vram_mib": max_vram_mib,
            "max_rss_drift_pct": max_rss_drift_pct,
            "protected_services": list(protected_services or []),
            "workloads": list(workloads or []),
        },
        "metrics": {
            "sample_count": sample_count,
            "elapsed_max_s": elapsed_max_s,
            "compositor_pids": distinct_pids,
            "compositor_exit_code": compositor_exit_code,
            "rss_warmup_cutoff_s": rss_warmup_cutoff_s,
            "rss_baseline_elapsed_s": rss_baseline_elapsed_s,
            "rss_baseline_kib": rss_baseline_kib,
            "rss_final_elapsed_s": rss_final_elapsed_s,
            "rss_final_kib": rss_final_kib,
            "rss_peak_kib": rss_peak_kib,
            "rss_drift_pct": rss_drift_pct,
            "fd_initial": fd_initial,
            "fd_final": fd_final,
            "fd_peak": fd_peak,
            "vram_peak_mib": vram_peak_mib,
            "vram_mean_mib": vram_mean_mib,
            "gpu_util_peak_pct": gpu_util_peak,
            "gpu_util_mean_pct": gpu_util_mean,
            "temp_peak_c": temp_peak,
            "pstates": pstates,
            "protected_samples_ok": protected_samples_ok,
            "protected_samples_failed": protected_samples_failed,
            "portal_self_test": portal_self_test,
        },
        "gates": {
            "rss_drift": {
                "passed": rss_gate_ok,
                "actual_pct": rss_drift_pct,
                "limit_pct": max_rss_drift_pct,
            },
            "peak_vram": {
                "passed": vram_gate_ok,
                "actual_mib": vram_peak_mib,
                "limit_mib": max_vram_mib,
            },
            "compositor_alive": {
                "passed": alive_gate_ok,
                "exit_code": compositor_exit_code,
                "crashes_detected": crashes_detected,
                "elapsed_max_s": elapsed_max_s,
                "min_required_elapsed_s": min_required_elapsed_s,
            },
            "protected_services": {
                "passed": protected_gate_ok,
                "pre_check_ok": bool(pre_protected_ok),
                "failed_samples": protected_samples_failed,
                "post_check_ok": bool(post_protected_ok),
            },
        },
        "failure_reasons": failure_reasons,
    }


def main(argv: list[str]) -> int:
    if len(argv) < 12:
        sys.stderr.write(
            "usage: analyzer <csv_path> <summary_json> <max_vram_mib> <max_rss_drift_pct> "
            "<expected_duration_secs> <sample_interval_secs> <compositor_exit_code> "
            "<pre_protected_ok> <post_protected_ok> <portal_status> <protected_csv> <workloads_csv>\n"
        )
        return 2

    csv_path = argv[0]
    summary_path = Path(argv[1])
    max_vram_mib = _parse_float(argv[2], 450.0)
    max_rss_drift_pct = _parse_float(argv[3], 5.0)
    expected_duration_secs = _parse_float(argv[4], 0.0)
    sample_interval_secs = _parse_float(argv[5], 5.0)
    compositor_exit_code = _parse_int(argv[6], 0)
    pre_protected_ok = _parse_int(argv[7], 1) == 1
    post_protected_ok = _parse_int(argv[8], 1) == 1
    portal_status = argv[9]
    protected_services = _split_csv_list(argv[10])
    workloads = _split_csv_list(argv[11])

    summary = analyze_soak_csv(
        csv_path,
        max_vram_mib=max_vram_mib,
        max_rss_drift_pct=max_rss_drift_pct,
        expected_duration_secs=expected_duration_secs,
        sample_interval_secs=sample_interval_secs,
        compositor_exit_code=compositor_exit_code,
        pre_protected_ok=pre_protected_ok,
        post_protected_ok=post_protected_ok,
        portal_self_test=portal_status,
        protected_services=protected_services,
        workloads=workloads,
    )

    summary_path.parent.mkdir(parents=True, exist_ok=True)
    summary_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")

    m = summary["metrics"]
    print(f"=== Aero7 DWM Soak Test Summary: {summary['status']} ===")
    print(f"  Samples      : {m['sample_count']} (max elapsed={m['elapsed_max_s']}s)")
    print(
        f"  RSS Drift    : {m['rss_drift_pct']}% (limit <= {max_rss_drift_pct}%, "
        f"baseline={m['rss_baseline_kib']} KiB -> final={m['rss_final_kib']} KiB, peak={m['rss_peak_kib']} KiB)"
    )
    print(
        f"  VRAM Peak    : {m['vram_peak_mib']} MiB (limit <= {max_vram_mib} MiB, mean={m['vram_mean_mib']} MiB)"
    )
    print(
        f"  Compositor   : pids={m['compositor_pids']} exit_code={m['compositor_exit_code']} "
        f"fds={m['fd_initial']}->{m['fd_final']} (peak={m['fd_peak']})"
    )
    print(
        f"  Protected    : ok={m['protected_samples_ok']} failed={m['protected_samples_failed']} "
        f"portal_self_test={m['portal_self_test']}"
    )
    if summary["failure_reasons"]:
        print("  Failures:")
        for reason in summary["failure_reasons"]:
            print(f"    - {reason}")
    print(f"  Summary JSON : {summary_path}")
    return 0 if summary["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
# --- END AERO7 SOAK ANALYZER ---
__AERO7_SOAK_ANALYZER_PY__
}

# ---------------------------------------------------------------------------
# Standalone CSV analysis mode (--analyze-csv)
# ---------------------------------------------------------------------------
if [[ -n "$ANALYZE_CSV" ]]; then
    if [[ -z "$SUMMARY_OUT" ]]; then
        SUMMARY_OUT="${OUT_DIR}/summary.json"
    fi
    EXPECTED_FOR_ANALYZE="0"
    if [[ "$DURATION_EXPLICIT" -eq 1 ]]; then
        EXPECTED_FOR_ANALYZE="$DURATION_SECS"
    fi
    run_analyzer "$ANALYZE_CSV" "$SUMMARY_OUT" "$EXPECTED_FOR_ANALYZE" "$ANALYZE_EXIT_CODE" "1" "1" "not_run"
    rc=$?
    SCRIPT_FINISHED=1
    exit "$rc"
fi

# ---------------------------------------------------------------------------
# Helpers for live / dry-run KMS execution
# ---------------------------------------------------------------------------
audit_protected_services() {
    if [[ -z "$(trim_ws "$PROTECT_SERVICES")" ]]; then
        printf '1\n'
        return 0
    fi
    if ! command -v systemctl >/dev/null 2>&1; then
        log_warn "systemctl not found; cannot audit protected services"
        printf '0\n'
        return 1
    fi

    local all_ok=1
    local -a _svcs=()
    local svc
    IFS=',' read -r -a _svcs <<< "$PROTECT_SERVICES"
    for svc in "${_svcs[@]}"; do
        svc="$(trim_ws "$svc")"
        [[ -n "$svc" ]] || continue
        # Read-only health probe — NEVER stop/restart protected services.
        if ! systemctl is-active --quiet "$svc" 2>/dev/null; then
            all_ok=0
            log_warn "Protected service not active: $svc"
        fi
    done
    printf '%s\n' "$all_ok"
    [[ "$all_ok" -eq 1 ]]
}

resolve_workload_binary() {
    local wl="$1"
    local bin_tok="${wl%%[[:space:]]*}"
    local user_home=""
    if command -v getent >/dev/null 2>&1; then
        user_home="$(getent passwd "$TARGET_USER" 2>/dev/null | cut -d: -f6 || true)"
    fi
    if [[ -z "$user_home" ]]; then
        user_home="/home/${TARGET_USER}"
    fi

    if [[ "$bin_tok" == */* ]]; then
        [[ -x "$bin_tok" ]] && return 0
        return 1
    fi
    if command -v "$bin_tok" >/dev/null 2>&1; then
        return 0
    fi
    if [[ -x "/usr/local/bin/${bin_tok}" || -x "/usr/bin/${bin_tok}" || -x "${user_home}/.local/bin/${bin_tok}" ]]; then
        return 0
    fi
    return 1
}

find_portal_binary() {
    local candidate=""
    local script_dir=""
    script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" 2>/dev/null && pwd || true)"
    candidate="$(command -v xdg-desktop-portal-aero7 2>/dev/null || true)"
    if [[ -n "$candidate" && -x "$candidate" ]]; then
        printf '%s\n' "$candidate"
        return 0
    fi
    for candidate in \
        /usr/libexec/xdg-desktop-portal-aero7 \
        /usr/local/libexec/xdg-desktop-portal-aero7 \
        /usr/local/bin/xdg-desktop-portal-aero7 \
        "${script_dir}/xdg-desktop-portal-aero7.py"; do
        if [[ -n "$candidate" && -x "$candidate" ]]; then
            printf '%s\n' "$candidate"
            return 0
        fi
    done
    return 1
}

find_compositor_pid() {
    local unit="$1"
    local bin_path="$2"
    local bin_base
    bin_base="$(basename "$bin_path")"
    local cgroup=""
    cgroup="$(systemctl show -p ControlGroup --value "${unit}.service" 2>/dev/null || true)"
    if [[ -n "$cgroup" && -r "/sys/fs/cgroup${cgroup}/cgroup.procs" ]]; then
        local p argv0 argv0_base comm
        while read -r p; do
            [[ -n "$p" && -r "/proc/${p}/cmdline" ]] || continue
            argv0=""
            argv0_base=""
            IFS= read -r -d '' argv0 < "/proc/${p}/cmdline" 2>/dev/null || true
            if [[ -n "$argv0" ]]; then
                argv0_base="${argv0##*/}"
            fi
            comm="$(cat "/proc/${p}/comm" 2>/dev/null || true)"
            if [[ "$argv0" == "$bin_path" || "$argv0_base" == "$bin_base" || "$comm" == "${bin_base:0:15}" ]]; then
                printf '%s\n' "$p"
                return 0
            fi
        done < "/sys/fs/cgroup${cgroup}/cgroup.procs"
    fi
    if command -v pgrep >/dev/null 2>&1; then
        pgrep -u "$TARGET_USER" -x "${bin_base:0:15}" 2>/dev/null | tail -n 1 || true
    fi
}

sample_proc_metrics() {
    local pid="$1"
    local rss="0"
    local fds="0"
    if [[ -n "$pid" && "$pid" -gt 0 && -r "/proc/${pid}/status" ]]; then
        rss="$(awk '/^VmRSS:/ {print $2; exit}' "/proc/${pid}/status" 2>/dev/null || true)"
        rss="$(sanitize_num "$rss")"
    fi
    if [[ -n "$pid" && "$pid" -gt 0 && -d "/proc/${pid}/fd" ]]; then
        fds="$(ls -1 "/proc/${pid}/fd" 2>/dev/null | wc -l || true)"
        fds="$(sanitize_num "$fds")"
    fi
    printf '%s %s\n' "$rss" "$fds"
}

sample_gpu_metrics() {
    if ! command -v nvidia-smi >/dev/null 2>&1; then
        printf '0 0 0 0\n'
        return 0
    fi
    local line=""
    IFS= read -r line < <(
        nvidia-smi \
            --query-gpu=utilization.gpu,memory.used,pstate,temperature.gpu \
            --format=csv,noheader,nounits 2>/dev/null || true
    ) || true
    if [[ -z "$line" ]]; then
        printf '0 0 0 0\n'
        return 0
    fi
    local raw_util="" raw_vram="" raw_pstate="" raw_temp=""
    IFS=',' read -r raw_util raw_vram raw_pstate raw_temp <<< "$line"
    local util vram pstate temp
    util="$(sanitize_num "$raw_util")"
    vram="$(sanitize_num "$raw_vram")"
    pstate="$(sanitize_pstate "$raw_pstate")"
    temp="$(sanitize_num "$raw_temp")"
    printf '%s %s %s %s\n' "$util" "$vram" "$pstate" "$temp"
}

discover_wayland_display() {
    local uid="$1"
    local runtime_dir="/run/user/${uid}"
    local sock=""
    if [[ -d "$runtime_dir" ]]; then
        sock="$(ls -1t "${runtime_dir}"/wayland-* 2>/dev/null | grep -v '\.lock$' | head -n 1 || true)"
        if [[ -n "$sock" ]]; then
            basename "$sock"
            return 0
        fi
    fi
    printf 'wayland-1\n'
}

# ---------------------------------------------------------------------------
# Build workload --cmd arguments and inner command
# ---------------------------------------------------------------------------
DURATION_MS=$(( DURATION_SECS * 1000 ))
SAMPLES_CSV="${OUT_DIR}/samples.csv"
COMPOSITOR_LOG="${OUT_DIR}/compositor.log"
EXITCODE_FILE="${OUT_DIR}/compositor.exitcode"
PORTAL_LOG="${OUT_DIR}/portal_selftest.log"
PORTAL_DIR="${OUT_DIR}/portal"
PORTAL_PNG="${PORTAL_DIR}/selftest.png"
if [[ -z "$SUMMARY_OUT" ]]; then
    SUMMARY_OUT="${OUT_DIR}/summary.json"
fi

RESOLVED_WORKLOADS=()
MISSING_WORKLOADS=()
if [[ -n "$(trim_ws "$WORKLOADS")" ]]; then
    IFS=',' read -r -a _RAW_WL <<< "$WORKLOADS"
    for _wl in "${_RAW_WL[@]}"; do
        _wl="$(trim_ws "$_wl")"
        [[ -n "$_wl" ]] || continue
        if resolve_workload_binary "$_wl"; then
            RESOLVED_WORKLOADS+=("$_wl")
        else
            MISSING_WORKLOADS+=("$_wl")
        fi
    done
fi

CMD_PARTS="$(shell_quote "$DWM_BIN") --kms --exit-after-ms ${DURATION_MS}"
for _wl in "${RESOLVED_WORKLOADS[@]}"; do
    CMD_PARTS+=" --cmd $(shell_quote "$_wl")"
done
if [[ -n "$EXTRA_ARGS" ]]; then
    CMD_PARTS+=" ${EXTRA_ARGS}"
fi

INNER_CMD="export XDG_CURRENT_DESKTOP=Aero7DWM XDG_SESSION_TYPE=wayland GDK_BACKEND=wayland QT_QPA_PLATFORM=wayland AERO7_DWM_SESSION=1; ${CMD_PARTS} >$(shell_quote "$COMPOSITOR_LOG") 2>&1; rc=\$?; printf '%s\n' \"\$rc\" >$(shell_quote "$EXITCODE_FILE"); exit \"\$rc\""

UNIT="aero7-dwm-soak-$(date +%s)-$$"

# ---------------------------------------------------------------------------
# Dry-run validation mode (--dry-run)
# ---------------------------------------------------------------------------
if [[ "$DRY_RUN" -eq 1 ]]; then
    dry_errors=0
    printf '=== Aero7 DWM Soak Test Dry-Run ===\n'
    if [[ -x "$DWM_BIN" ]]; then
        printf '[OK]   dwm binary    : %s\n' "$DWM_BIN"
    else
        printf '[FAIL] dwm binary    : %s (missing or not executable)\n' "$DWM_BIN"
        dry_errors=$((dry_errors + 1))
    fi

    for req_tool in systemd-run systemctl chvt python3; do
        if command -v "$req_tool" >/dev/null 2>&1; then
            printf '[OK]   tool          : %s (%s)\n' "$req_tool" "$(command -v "$req_tool")"
        else
            printf '[WARN] tool          : %s not in PATH\n' "$req_tool"
        fi
    done
    if [[ -x /usr/sbin/runuser ]]; then
        printf '[OK]   tool          : /usr/sbin/runuser\n'
    else
        printf '[WARN] tool          : /usr/sbin/runuser not found\n'
    fi
    if command -v nvidia-smi >/dev/null 2>&1; then
        printf '[OK]   gpu telemetry : nvidia-smi available\n'
    else
        printf '[INFO] gpu telemetry : nvidia-smi absent (will use graceful 0 fallback)\n'
    fi
    if portal_path="$(find_portal_binary)"; then
        printf '[OK]   portal check  : %s --self-test-screenshot\n' "$portal_path"
    else
        printf '[INFO] portal check  : xdg-desktop-portal-aero7 not installed (optional)\n'
    fi

    if [[ "${#RESOLVED_WORKLOADS[@]}" -gt 0 ]]; then
        printf '[OK]   workloads     : %s\n' "${RESOLVED_WORKLOADS[*]}"
    else
        printf '[INFO] workloads     : none resolved (compositor will run standalone)\n'
    fi
    if [[ "${#MISSING_WORKLOADS[@]}" -gt 0 ]]; then
        printf '[WARN] missing wl    : %s (will be skipped)\n' "${MISSING_WORKLOADS[*]}"
    fi

    if [[ -n "$(trim_ws "$PROTECT_SERVICES")" ]]; then
        prot_state="$(audit_protected_services || true)"
        printf '[INFO] protected svc : %s (pre-check active=%s)\n' "$PROTECT_SERVICES" "$prot_state"
    else
        printf '[INFO] protected svc : (none configured)\n'
    fi

    printf '\nPlanned KMS launch command (no VT switch executed in --dry-run):\n'
    printf '  chvt %s\n' "$VT"
    printf '  systemd-run --unit=%s --quiet \\\n' "$UNIT"
    printf '    --property=TTYPath=/dev/tty%s \\\n' "$VT"
    printf '    --property=StandardInput=tty-force \\\n'
    printf '    --setenv=XDG_SEAT=seat0 \\\n'
    printf '    --setenv=XDG_VTNR=%s \\\n' "$VT"
    printf '    /usr/sbin/runuser -l %s -c %s\n' "$(shell_quote "$TARGET_USER")" "$(shell_quote "$INNER_CMD")"
    printf '  # Always restores: chvt %s\n' "$RETURN_VT"
    printf '\nOutputs & Gates:\n'
    printf '  CSV      : %s\n' "$SAMPLES_CSV"
    printf '  Summary  : %s\n' "$SUMMARY_OUT"
    printf '  Duration : %ss (interval %ss)\n' "$DURATION_SECS" "$SAMPLE_INTERVAL_SECS"
    printf '  Gates    : RSS drift <= %s%% (post 20%% warmup), Peak VRAM <= %s MiB, 0 crashes, protected active\n' \
        "$MAX_RSS_DRIFT_PCT" "$MAX_VRAM_MIB"

    SCRIPT_FINISHED=1
    [[ "$dry_errors" -eq 0 ]] && exit 0 || exit 1
fi

# ---------------------------------------------------------------------------
# Live Bare-Metal KMS Pre-flight
# ---------------------------------------------------------------------------
if [[ "${EUID:-$(id -u)}" -ne 0 ]]; then
    die "Live KMS soak requires root privileges for systemd-run / chvt (use --dry-run or --analyze-csv without root)"
fi
[[ -x "$DWM_BIN" ]] || die "Compositor binary not found or not executable: $DWM_BIN"
command -v systemd-run >/dev/null 2>&1 || die "systemd-run not found"
command -v systemctl >/dev/null 2>&1 || die "systemctl not found"
command -v chvt >/dev/null 2>&1 || die "chvt not found"
[[ -x /usr/sbin/runuser ]] || die "/usr/sbin/runuser not found"

TARGET_UID="$(id -u "$TARGET_USER" 2>/dev/null || true)"
[[ -n "$TARGET_UID" ]] || die "Desktop user not found: $TARGET_USER"

if [[ "$VT" -eq "$RETURN_VT" ]]; then
    log_warn "--vt ($VT) equals --return-vt ($RETURN_VT); ensure you are not replacing an active desktop VT"
fi

if [[ "${#MISSING_WORKLOADS[@]}" -gt 0 ]]; then
    log_warn "Skipping unavailable workload(s): ${MISSING_WORKLOADS[*]}"
fi

# Audit protected services BEFORE touching VT or starting compositor
PRE_PROTECTED_OK="$(audit_protected_services || true)"
if [[ "$PRE_PROTECTED_OK" != "1" ]]; then
    die "Protected service pre-flight check failed; aborting before VT switch"
fi

# Prepare output directory & log files writable by desktop user
mkdir -p "$OUT_DIR" "$PORTAL_DIR"
chmod 0755 "$OUT_DIR"
: > "$COMPOSITOR_LOG"
: > "$EXITCODE_FILE"
chown "$TARGET_USER" "$COMPOSITOR_LOG" "$EXITCODE_FILE" "$PORTAL_DIR" 2>/dev/null || chmod 0777 "$PORTAL_DIR"
chmod 0666 "$COMPOSITOR_LOG" "$EXITCODE_FILE" 2>/dev/null || true
printf 'elapsed_s,compositor_pid,rss_kib,fd_count,gpu_util_pct,vram_mib,pstate,temp_c,protected_ok\n' > "$SAMPLES_CSV"

log_info "Starting Aero7 DWM bare-metal soak: duration=${DURATION_SECS}s interval=${SAMPLE_INTERVAL_SECS}s vt=tty${VT}->tty${RETURN_VT}"
log_info "Workloads (${#RESOLVED_WORKLOADS[@]}): ${RESOLVED_WORKLOADS[*]:-(standalone)}"
log_info "Output dir: $OUT_DIR"

# Arm cleanup trap BEFORE switching VT so VT restoration is guaranteed on any failure
LIVE_SESSION_ACTIVE=1

chvt "$VT"
sleep 0.4

if ! systemd-run \
    --unit="$UNIT" \
    --quiet \
    --property="TTYPath=/dev/tty${VT}" \
    --property="StandardInput=tty-force" \
    --setenv="XDG_SEAT=seat0" \
    --setenv="XDG_VTNR=${VT}" \
    /usr/sbin/runuser -l "$TARGET_USER" -c "$INNER_CMD"; then
    die "Failed to launch transient systemd-run unit ${UNIT}.service"
fi

# Wait up to 10s for compositor process to appear inside the unit cgroup
COMP_PID=""
for _attempt in $(seq 1 20); do
    COMP_PID="$(find_compositor_pid "$UNIT" "$DWM_BIN")"
    if [[ -n "$COMP_PID" ]]; then
        break
    fi
    if ! systemctl is-active --quiet "${UNIT}.service" 2>/dev/null; then
        break
    fi
    sleep 0.5
done

if [[ -n "$COMP_PID" ]]; then
    log_info "Compositor active: pid=${COMP_PID} unit=${UNIT}.service"
else
    log_warn "Compositor PID not detected after startup grace window"
fi

# ---------------------------------------------------------------------------
# Live Telemetry Sampling Loop
# ---------------------------------------------------------------------------
START_EPOCH="$(date +%s)"
HARD_DEADLINE_SECS=$(( DURATION_SECS + 60 ))
WARMUP_PORTAL_SECS=$(( DURATION_SECS / 10 ))
MIDPOINT_SECS=$(( DURATION_SECS / 2 ))
WATCHDOG_TIMEOUT=0
PORTAL_WARMUP_DONE=0
PORTAL_CHECK_DONE=0
PORTAL_SELFTEST_STATUS="skipped"
if [[ "$SKIP_PORTAL_CHECK" -eq 0 ]]; then
    PORTAL_SELFTEST_STATUS="not_installed"
fi

run_portal_selftest_once() {
    local phase_label="$1"
    local out_png="$2"
    local portal_bin wl_disp portal_rc
    if portal_bin="$(find_portal_binary)"; then
        wl_disp="$(discover_wayland_display "$TARGET_UID")"
        log_info "Running ${phase_label} portal self-test: ${portal_bin} --self-test-screenshot ${out_png} (WAYLAND_DISPLAY=${wl_disp})"
        if command -v timeout >/dev/null 2>&1; then
            /usr/sbin/runuser -u "$TARGET_USER" -- env \
                XDG_RUNTIME_DIR="/run/user/${TARGET_UID}" \
                DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/${TARGET_UID}/bus" \
                WAYLAND_DISPLAY="$wl_disp" \
                XDG_CURRENT_DESKTOP=Aero7DWM \
                timeout 15 "$portal_bin" --self-test-screenshot "$out_png" >"$PORTAL_LOG" 2>&1
            portal_rc=$?
        else
            /usr/sbin/runuser -u "$TARGET_USER" -- env \
                XDG_RUNTIME_DIR="/run/user/${TARGET_UID}" \
                DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/${TARGET_UID}/bus" \
                WAYLAND_DISPLAY="$wl_disp" \
                XDG_CURRENT_DESKTOP=Aero7DWM \
                "$portal_bin" --self-test-screenshot "$out_png" >"$PORTAL_LOG" 2>&1
            portal_rc=$?
        fi
        if [[ "$portal_rc" -eq 0 ]]; then
            PORTAL_SELFTEST_STATUS="passed"
            log_info "${phase_label} portal screenshot self-test PASSED"
        else
            PORTAL_SELFTEST_STATUS="failed(rc=${portal_rc})"
            log_warn "${phase_label} portal screenshot self-test exited with rc=${portal_rc} (see ${PORTAL_LOG})"
        fi
    else
        PORTAL_SELFTEST_STATUS="not_installed"
    fi
}

while systemctl is-active --quiet "${UNIT}.service" 2>/dev/null; do
    NOW_EPOCH="$(date +%s)"
    ELAPSED_S=$(( NOW_EPOCH - START_EPOCH ))

    # Refresh compositor PID if needed
    if [[ -z "$COMP_PID" || ! -d "/proc/${COMP_PID}" ]]; then
        COMP_PID="$(find_compositor_pid "$UNIT" "$DWM_BIN")"
    fi
    PID_VAL="${COMP_PID:-0}"
    [[ "$PID_VAL" =~ ^[0-9]+$ ]] || PID_VAL=0

    read -r RSS_KIB FD_COUNT <<< "$(sample_proc_metrics "$PID_VAL")"
    read -r GPU_UTIL VRAM_MIB PSTATE TEMP_C <<< "$(sample_gpu_metrics)"
    PROT_OK="$(audit_protected_services || true)"
    [[ "$PROT_OK" == "1" ]] || PROT_OK="0"

    printf '%s,%s,%s,%s,%s,%s,%s,%s,%s\n' \
        "$ELAPSED_S" "$PID_VAL" "$RSS_KIB" "$FD_COUNT" \
        "$GPU_UTIL" "$VRAM_MIB" "$PSTATE" "$TEMP_C" "$PROT_OK" >> "$SAMPLES_CSV"

    # Warmup portal capture (<= 10% elapsed) initializes one-time GPU readback staging buffers
    # before the 20% steady-state RSS baseline; midpoint capture then verifies zero per-capture leak.
    if [[ "$SKIP_PORTAL_CHECK" -eq 0 && "$PORTAL_WARMUP_DONE" -eq 0 && "$ELAPSED_S" -ge "$WARMUP_PORTAL_SECS" ]]; then
        PORTAL_WARMUP_DONE=1
        run_portal_selftest_once "warmup" "${PORTAL_DIR}/warmup.png"
    fi

    # Mid-run steady-state portal screenshot self-test (>= 50% elapsed)
    if [[ "$SKIP_PORTAL_CHECK" -eq 0 && "$PORTAL_CHECK_DONE" -eq 0 && "$ELAPSED_S" -ge "$MIDPOINT_SECS" ]]; then
        PORTAL_CHECK_DONE=1
        run_portal_selftest_once "mid-run" "$PORTAL_PNG"
    fi

    # Hard watchdog ceiling so a hung compositor cannot hold tty$VT indefinitely
    if [[ "$ELAPSED_S" -ge "$HARD_DEADLINE_SECS" ]]; then
        log_err "Hard watchdog ceiling (${HARD_DEADLINE_SECS}s) exceeded; stopping ${UNIT}.service"
        WATCHDOG_TIMEOUT=1
        systemctl stop "${UNIT}.service" >/dev/null 2>&1 || true
        break
    fi

    # Sleep in 1s slices so early exits / crashes are observed promptly
    for (( _tick = 0; _tick < SAMPLE_INTERVAL_SECS; _tick++ )); do
        systemctl is-active --quiet "${UNIT}.service" 2>/dev/null || break
        sleep 1
    done
done

# Give unit teardown a brief moment to flush exit code
sleep 0.5

# Determine compositor exit status before cleanup resets failed unit state
COMPOSITOR_EXIT_CODE=0
if [[ "$WATCHDOG_TIMEOUT" -eq 1 ]]; then
    COMPOSITOR_EXIT_CODE=124
elif [[ -s "$EXITCODE_FILE" ]]; then
    RAW_RC="$(trim_ws "$(cat "$EXITCODE_FILE" 2>/dev/null || true)")"
    if [[ "$RAW_RC" =~ ^-?[0-9]+$ ]]; then
        COMPOSITOR_EXIT_CODE="$RAW_RC"
    else
        COMPOSITOR_EXIT_CODE=1
    fi
else
    UNIT_RESULT="$(systemctl show -p Result --value "${UNIT}.service" 2>/dev/null || true)"
    UNIT_STATUS="$(systemctl show -p ExecMainStatus --value "${UNIT}.service" 2>/dev/null || true)"
    if [[ "$UNIT_RESULT" != "success" && -n "$UNIT_RESULT" ]]; then
        if [[ "$UNIT_STATUS" =~ ^[1-9][0-9]*$ ]]; then
            COMPOSITOR_EXIT_CODE="$UNIT_STATUS"
        else
            COMPOSITOR_EXIT_CODE=1
        fi
    elif [[ "$UNIT_STATUS" =~ ^[0-9]+$ ]]; then
        COMPOSITOR_EXIT_CODE="$UNIT_STATUS"
    fi
fi

# Stop transient unit and restore primary VT before final analysis output
systemctl stop "${UNIT}.service" >/dev/null 2>&1 || true
systemctl reset-failed "${UNIT}.service" >/dev/null 2>&1 || true
chvt "$RETURN_VT" >/dev/null 2>&1 || true
LIVE_SESSION_ACTIVE=0

# Final read-only protected services audit
POST_PROTECTED_OK="$(audit_protected_services || true)"
[[ "$POST_PROTECTED_OK" == "1" ]] || POST_PROTECTED_OK="0"

# Run embedded Python 3 analyzer & propagate PASS (0) / FAIL (1)
run_analyzer \
    "$SAMPLES_CSV" \
    "$SUMMARY_OUT" \
    "$DURATION_SECS" \
    "$COMPOSITOR_EXIT_CODE" \
    "$PRE_PROTECTED_OK" \
    "$POST_PROTECTED_OK" \
    "$PORTAL_SELFTEST_STATUS"
ANALYZE_RC=$?

SCRIPT_FINISHED=1
exit "$ANALYZE_RC"
