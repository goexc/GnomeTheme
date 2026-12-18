#!/usr/bin/env python3
"""Windows 7 Aero Glass UI 90% Coverage Matrix validator & quantitative scorer.

Pure Python 3 stdlib (zero third-party dependencies).
Reads docs/win7_aero_matrix.json, validates schema invariants, computes:
  - Per-domain weighted coverage (%)
  - Suite-wide weighted coverage (%) across effective (in-scope) items
  - Transparent total coverage (%) including out_of_scope platform-boundary items
  - Cumulative milestone projection (Current -> M19 -> M20 -> M21 -> M22 -> M23)
  - Ranked high-ROI gap backlog sorted by weighted coverage lift
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

VALID_STATUSES = {"implemented", "partial", "missing", "out_of_scope"}
VALID_CAPTURE_MODES = {
    "static",
    "dynamic_filmstrip",
    "api_uxtheme",
    "optical_calibration",
    "interactive_test",
    "none",
}


def load_matrix(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def validate_matrix(data: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    domains = data.get("domains", [])
    items = data.get("items", [])
    milestones = data.get("milestones", [])

    if not domains:
        errors.append("domains must be non-empty")
    if not items:
        errors.append("items must be non-empty")

    domain_ids: set[str] = set()
    weight_sum = 0.0
    for d in domains:
        did = d.get("id")
        if not did or did in domain_ids:
            errors.append(f"invalid or duplicate domain id: {did!r}")
        domain_ids.add(str(did))
        weight_sum += float(d.get("weight_pct", 0.0))

    if abs(weight_sum - 100.0) > 1e-6:
        errors.append(f"domain weight_pct sum must equal 100.0, got {weight_sum:.2f}")

    milestone_ids = {m["id"] for m in milestones} | {"done", "platform_boundary"}
    seen_ids: set[str] = set()
    for it in items:
        iid = it.get("id")
        if not iid or iid in seen_ids:
            errors.append(f"invalid or duplicate item id: {iid!r}")
        seen_ids.add(str(iid))

        if it.get("domain") not in domain_ids:
            errors.append(f"{iid}: unknown domain {it.get('domain')!r}")

        status = it.get("status")
        if status not in VALID_STATUSES:
            errors.append(f"{iid}: invalid status {status!r}")

        score = float(it.get("score", -1.0))
        if not (0.0 <= score <= 1.0):
            errors.append(f"{iid}: score must be in [0.0, 1.0], got {score}")
        if "reality_score" in it and it["reality_score"] is not None:
            r_score = float(it["reality_score"])
            if not (0.0 <= r_score <= 1.0):
                errors.append(f"{iid}: reality_score must be in [0.0, 1.0], got {r_score}")
        if status == "implemented" and score < 0.9:
            errors.append(f"{iid}: implemented item has low score {score}")
        if status in ("missing", "out_of_scope") and score != 0.0:
            errors.append(f"{iid}: {status} item must have score 0.0, got {score}")
        if status == "partial" and not (0.0 < score < 1.0):
            errors.append(f"{iid}: partial item must have 0 < score < 1, got {score}")

        w = float(it.get("weight", 0))
        if w <= 0:
            errors.append(f"{iid}: weight must be > 0, got {w}")

        if it.get("capture_mode") not in VALID_CAPTURE_MODES:
            errors.append(f"{iid}: invalid capture_mode {it.get('capture_mode')!r}")

        tm = it.get("target_milestone")
        if tm not in milestone_ids:
            errors.append(f"{iid}: unknown target_milestone {tm!r}")

    return errors


def compute_summary(data: dict[str, Any]) -> dict[str, Any]:
    domains = data["domains"]
    items = data["items"]
    milestones = data["milestones"]

    by_domain: dict[str, list[dict[str, Any]]] = {d["id"]: [] for d in domains}
    for it in items:
        by_domain[it["domain"]].append(it)

    domain_stats: list[dict[str, Any]] = []
    effective_total_pct = 0.0
    inclusive_total_pct = 0.0

    # Map each item to its weighted contribution percentage points to suite total
    item_lift_rows: list[dict[str, Any]] = []

    for d in domains:
        did = d["id"]
        d_weight_pct = float(d["weight_pct"])
        d_items = by_domain[did]
        in_scope = [x for x in d_items if x["status"] != "out_of_scope"]
        oos = [x for x in d_items if x["status"] == "out_of_scope"]

        eff_w = sum(float(x["weight"]) for x in in_scope)
        eff_earned = sum(float(x["weight"]) * float(x["score"]) for x in in_scope)
        eff_pct = (eff_earned / eff_w * 100.0) if eff_w > 0 else 0.0

        all_w = eff_w + sum(float(x["weight"]) for x in oos)
        all_pct = (eff_earned / all_w * 100.0) if all_w > 0 else 0.0

        effective_total_pct += d_weight_pct * (eff_pct / 100.0)
        inclusive_total_pct += d_weight_pct * (all_pct / 100.0)

        counts = {
            s: sum(1 for x in d_items if x["status"] == s)
            for s in ("implemented", "partial", "missing", "out_of_scope")
        }

        domain_stats.append(
            {
                "id": did,
                "name": d["name"],
                "weight_pct": d_weight_pct,
                "in_scope_count": len(in_scope),
                "oos_count": len(oos),
                "counts": counts,
                "coverage_pct": round(eff_pct, 2),
                "inclusive_coverage_pct": round(all_pct, 2),
                "contribution_pct": round(d_weight_pct * (eff_pct / 100.0), 2),
            }
        )

        for x in in_scope:
            rem = 1.0 - float(x["score"])
            if rem > 1e-6 and eff_w > 0:
                lift_pct = d_weight_pct * (float(x["weight"]) * rem / eff_w)
                item_lift_rows.append(
                    {
                        "id": x["id"],
                        "domain": did,
                        "title": x["title"],
                        "status": x["status"],
                        "score": float(x["score"]),
                        "weight": float(x["weight"]),
                        "lift_pct": round(lift_pct, 2),
                        "target_milestone": x["target_milestone"],
                        "capture_mode": x["capture_mode"],
                    }
                )

    item_lift_rows.sort(key=lambda r: (-r["lift_pct"], r["target_milestone"], r["id"]))

    # Cumulative milestone projection (assuming each scheduled item reaches 0.95 realistic target score)
    def project_coverage(completed_ms: set[str], target_item_score: float = 0.95) -> float:
        total = 0.0
        for d in domains:
            did = d["id"]
            d_weight_pct = float(d["weight_pct"])
            in_scope = [x for x in by_domain[did] if x["status"] != "out_of_scope"]
            eff_w = sum(float(x["weight"]) for x in in_scope)
            if eff_w <= 0:
                continue
            earned = 0.0
            for x in in_scope:
                s = float(x["score"])
                if x["target_milestone"] in completed_ms:
                    s = max(s, target_item_score)
                earned += float(x["weight"]) * s
            total += d_weight_pct * (earned / eff_w)
        return round(total, 2)

    projections: list[dict[str, Any]] = []
    done_set: set[str] = set()
    prev_pct = round(effective_total_pct, 2)
    for m in milestones:
        mid = m["id"]
        done_set.add(mid)
        ms_items = [x for x in items if x["target_milestone"] == mid and x["status"] != "out_of_scope"]
        proj_95 = project_coverage(done_set, 0.95)
        proj_100 = project_coverage(done_set, 1.00)
        projections.append(
            {
                "id": mid,
                "title": m["title"],
                "item_count": len(ms_items),
                "item_ids": [x["id"] for x in ms_items],
                "delta_realistic_pct": round(proj_95 - prev_pct, 2),
                "cumulative_realistic_pct": proj_95,
                "cumulative_ideal_pct": proj_100,
            }
        )
        prev_pct = proj_95

    in_scope_all = [x for x in items if x["status"] != "out_of_scope"]
    oos_all = [x for x in items if x["status"] == "out_of_scope"]

    # Dual-dimension accounting (docs/EVALUATION_STANDARD.md):
    # Traditional matrix `score` tracks Mechanism (M); optional `reality_score` tracks real-device verification (R).
    reality_verified_items = [x for x in in_scope_all if x.get("reality_score") is not None]
    if reality_verified_items:
        r_total_pct = 0.0
        for d in domains:
            did = d["id"]
            d_w = float(d["weight_pct"])
            in_sc = [x for x in by_domain[did] if x["status"] != "out_of_scope"]
            eff_w = sum(float(x["weight"]) for x in in_sc)
            if eff_w > 0:
                r_earned = sum(float(x["weight"]) * float(x.get("reality_score") or 0.0) for x in in_sc)
                r_total_pct += d_w * (r_earned / eff_w)
        reality_cov_pct: float | None = round(r_total_pct, 2)
        effective_dual_pct: float | None = round(min(effective_total_pct, r_total_pct), 2)
    else:
        reality_cov_pct = None
        effective_dual_pct = None

    return {
        "baseline_version": data["baseline_version"],
        "target_coverage_pct": float(data["target_coverage_pct"]),
        "total_items": len(items),
        "in_scope_items": len(in_scope_all),
        "oos_items": len(oos_all),
        "counts": {
            s: sum(1 for x in items if x["status"] == s)
            for s in ("implemented", "partial", "missing", "out_of_scope")
        },
        "effective_coverage_pct": round(effective_total_pct, 2),
        "inclusive_coverage_pct": round(inclusive_total_pct, 2),
        "gap_to_target_pct": round(max(0.0, float(data["target_coverage_pct"]) - effective_total_pct), 2),
        "dual_dimension": {
            "standard": "docs/EVALUATION_STANDARD.md",
            "mechanism_coverage_pct": round(effective_total_pct, 2),
            "reality_verified_items": len(reality_verified_items),
            "reality_coverage_pct": reality_cov_pct,
            "effective_dual_pct": effective_dual_pct,
            "warning": (
                None
                if len(reality_verified_items) == len(in_scope_all)
                else "Matrix `score` measures Mechanism (M) only; pair with bare-metal optical-audit Reality (R) per session."
            ),
        },
        "domains": domain_stats,
        "milestones": projections,
        "top_gaps": item_lift_rows[:15],
    }


def print_text_report(summary: dict[str, Any]) -> None:
    print(f"=== Aero7 Win7 Coverage Matrix ({summary['baseline_version']}) ===")
    print(
        f"In-scope weighted coverage : {summary['effective_coverage_pct']:.2f}% "
        f"(Target: {summary['target_coverage_pct']:.1f}%, Gap: {summary['gap_to_target_pct']:.2f}%)"
    )
    print(
        f"Inclusive (w/ OOS boundary): {summary['inclusive_coverage_pct']:.2f}% "
        f"(Items: {summary['in_scope_items']} in-scope + {summary['oos_items']} OOS)"
    )
    c = summary["counts"]
    print(
        f"Status breakdown           : implemented={c['implemented']}, "
        f"partial={c['partial']}, missing={c['missing']}, out_of_scope={c['out_of_scope']}"
    )
    dd = summary.get("dual_dimension") or {}
    if dd:
        r_str = (
            f"{dd['reality_coverage_pct']:.2f}% (Effective min(M,R)={dd['effective_dual_pct']:.2f}%)"
            if dd.get("reality_coverage_pct") is not None
            else "UNVERIFIED in matrix -> pair with bare-metal optical-audit"
        )
        print(
            f"Dual-Dimension (M x R)     : Mechanism M={dd.get('mechanism_coverage_pct', summary['effective_coverage_pct']):.2f}% "
            f"| Reality R={r_str}"
        )
    print("\n--- Domain Breakdown ---")
    for d in summary["domains"]:
        dc = d["counts"]
        print(
            f"  {d['id']:15s} | weight={d['weight_pct']:4.0f}% | "
            f"cov={d['coverage_pct']:6.2f}% | contrib={d['contribution_pct']:5.2f}pt | "
            f"impl={dc['implemented']} part={dc['partial']} miss={dc['missing']} oos={dc['out_of_scope']}"
        )
    print("\n--- Milestone Trajectory (Realistic 95% / Ideal 100% per completed item) ---")
    for m in summary["milestones"]:
        print(
            f"  {m['id']} ({m['item_count']:2d} items): "
            f"+{m['delta_realistic_pct']:5.2f}pt -> {m['cumulative_realistic_pct']:6.2f}% "
            f"(ideal {m['cumulative_ideal_pct']:6.2f}%) | {', '.join(m['item_ids'])}"
        )
    print("\n--- Top 12 Highest-ROI Gaps ---")
    for r in summary["top_gaps"][:12]:
        print(
            f"  {r['id']:6s} [{r['target_milestone']}] +{r['lift_pct']:4.2f}pt "
            f"(now {int(r['score']*100):3d}%, w={int(r['weight'])}, {r['capture_mode']:19s}) {r['title']}"
        )


def main(argv: list[str] | None = None) -> int:
    repo_root = Path(__file__).resolve().parents[4]
    default_matrix = repo_root / "docs" / "win7_aero_matrix.json"
    v2_matrix = repo_root / "docs" / "win7_aero_matrix_v2.json"

    parser = argparse.ArgumentParser(description="Validate and score Win7 Aero Glass coverage matrix.")
    parser.add_argument("--matrix", type=Path, default=None, help="Path to win7_aero_matrix*.json")
    parser.add_argument("--v2", action="store_true", help="Use the 150-item 99.99%% fidelity matrix (docs/win7_aero_matrix_v2.json)")
    parser.add_argument("--json", action="store_true", help="Output summary as JSON")
    parser.add_argument("--strict", action="store_true", help="Exit non-zero on any schema validation error")
    args = parser.parse_args(argv)

    matrix_path = args.matrix if args.matrix is not None else (v2_matrix if args.v2 else default_matrix)
    data = load_matrix(matrix_path)
    errors = validate_matrix(data)
    if errors:
        for e in errors:
            print(f"[ERROR] {e}", file=sys.stderr)
        if args.strict:
            return 1

    summary = compute_summary(data)
    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        print_text_report(summary)
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
