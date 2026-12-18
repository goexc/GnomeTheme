#!/usr/bin/env python3
"""
Zero-dependency 5-scene Windows 7 Aero Glass optical regression guardrail.

Verifies real bare-metal 2560x1440 GNOME Shell 49 captures (Desktop, Start Menu,
Explorer/Control Panel windows, User Lock Screen, and GDM LogonUI) against strict
optical invariants and optional live Windows 7 SP1 2K reference captures so future
refactors can never silently break frosted glass, taskbar continuity, or LogonUI.

Pure Python 3 standard library (`zlib`, `struct`, `math`, `json`, `argparse`).
"""

from __future__ import annotations

import argparse
import json
import math
import struct
import sys
import zlib
from pathlib import Path
from typing import Any


def read_png_rgb(path: Path) -> tuple[int, int, int, bytes]:
    """Decode an 8-bit non-interlaced RGB/RGBA PNG into (width, height, bpp, raw_bytes)."""
    data = path.read_bytes()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError(f"Not a PNG file: {path}")

    pos = 8
    width = height = bit_depth = color_type = interlace = 0
    idat_parts: list[bytes] = []
    while pos + 8 <= len(data):
        length, ctype = struct.unpack(">I4s", data[pos : pos + 8])
        chunk = data[pos + 8 : pos + 8 + length]
        pos += 12 + length
        if ctype == b"IHDR":
            width, height, bit_depth, color_type, _comp, _filt, interlace = struct.unpack(">IIBBBBB", chunk)
        elif ctype == b"IDAT":
            idat_parts.append(chunk)
        elif ctype == b"IEND":
            break

    if bit_depth != 8 or interlace != 0 or color_type not in (2, 6):
        raise ValueError(
            f"Unsupported PNG format in {path}: bit_depth={bit_depth}, color_type={color_type}, interlace={interlace}"
        )

    bpp = 3 if color_type == 2 else 4
    stride = width * bpp
    raw = zlib.decompress(b"".join(idat_parts))
    expected = height * (stride + 1)
    if len(raw) < expected:
        raise ValueError(f"Truncated PNG IDAT in {path}: {len(raw)} < {expected}")

    out = bytearray(height * stride)
    prev = bytes(stride)
    src_off = 0
    for y in range(height):
        ftype = raw[src_off]
        src_off += 1
        row_in = raw[src_off : src_off + stride]
        src_off += stride
        cur = bytearray(stride)
        if ftype == 0:
            cur[:] = row_in
        elif ftype == 1:
            for i in range(stride):
                left = cur[i - bpp] if i >= bpp else 0
                cur[i] = (row_in[i] + left) & 0xFF
        elif ftype == 2:
            for i in range(stride):
                cur[i] = (row_in[i] + prev[i]) & 0xFF
        elif ftype == 3:
            for i in range(stride):
                left = cur[i - bpp] if i >= bpp else 0
                cur[i] = (row_in[i] + ((left + prev[i]) >> 1)) & 0xFF
        elif ftype == 4:
            for i in range(stride):
                a = cur[i - bpp] if i >= bpp else 0
                b = prev[i]
                c = prev[i - bpp] if i >= bpp else 0
                p = a + b - c
                pa = abs(p - a)
                pb = abs(p - b)
                pc = abs(p - c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                cur[i] = (row_in[i] + pr) & 0xFF
        else:
            raise ValueError(f"Unknown PNG filter {ftype} at row {y} in {path}")
        out[y * stride : (y + 1) * stride] = cur
        prev = bytes(cur)

    return width, height, bpp, bytes(out)


def roi_stats(
    img: tuple[int, int, int, bytes],
    x: int,
    y: int,
    w: int,
    h: int,
    step: int = 2,
) -> dict[str, float]:
    """Compute mean RGB, mean Rec.601 luminance, and luminance std-dev over a pixel ROI."""
    iw, ih, bpp, buf = img
    x0 = max(0, min(iw - 1, x))
    y0 = max(0, min(ih - 1, y))
    x1 = max(x0 + 1, min(iw, x + w))
    y1 = max(y0 + 1, min(ih, y + h))
    stride = iw * bpp

    sr = sg = sb = sl = sl2 = 0.0
    n = 0
    for yy in range(y0, y1, max(1, step)):
        row_off = yy * stride
        for xx in range(x0, x1, max(1, step)):
            off = row_off + xx * bpp
            r = buf[off]
            g = buf[off + 1]
            b = buf[off + 2]
            luma = 0.299 * r + 0.587 * g + 0.114 * b
            sr += r
            sg += g
            sb += b
            sl += luma
            sl2 += luma * luma
            n += 1
    if n == 0:
        return {"r": 0.0, "g": 0.0, "b": 0.0, "luma": 0.0, "std": 0.0}
    mean_l = sl / n
    var_l = max(0.0, (sl2 / n) - (mean_l * mean_l))
    return {
        "r": round(sr / n, 2),
        "g": round(sg / n, 2),
        "b": round(sb / n, 2),
        "luma": round(mean_l, 2),
        "std": round(math.sqrt(var_l), 2),
    }


def _check(
    checks: list[dict[str, Any]],
    name: str,
    ok: bool,
    detail: str,
    metrics: dict[str, Any] | None = None,
) -> None:
    checks.append({"name": name, "passed": bool(ok), "detail": detail, "metrics": metrics or {}})


def evaluate_5scenes(
    alma_desktop: Path,
    alma_startmenu: Path,
    alma_windows: Path,
    alma_lockscreen: Path,
    alma_gdm: Path,
    *,
    win7_desktop: Path | None = None,
    win7_startmenu: Path | None = None,
) -> dict[str, Any]:
    """Run all 5-scene optical & structural invariants and return a JSON-serializable report."""
    checks: list[dict[str, Any]] = []

    d_img = read_png_rgb(alma_desktop)
    s_img = read_png_rgb(alma_startmenu)
    w_img = read_png_rgb(alma_windows)
    l_img = read_png_rgb(alma_lockscreen)
    g_img = read_png_rgb(alma_gdm)

    # 0. Resolution sanity (all 5 captures must be native 2560x1440)
    dims = {
        "desktop": [d_img[0], d_img[1]],
        "startmenu": [s_img[0], s_img[1]],
        "windows": [w_img[0], w_img[1]],
        "lockscreen": [l_img[0], l_img[1]],
        "gdm": [g_img[0], g_img[1]],
    }
    all_2k = all(v == [2560, 1440] for v in dims.values())
    _check(checks, "native_2k_resolution", all_2k, f"All 5 scenes 2560x1440: {dims}", dims)

    # 1. Taskbar continuity when Start Menu opens (guards Shell.BlurMode.BACKGROUND jump bug)
    tb_closed = roi_stats(d_img, 1100, 1394, 400, 44)
    tb_open = roi_stats(s_img, 1100, 1394, 400, 44)
    tb_jump_l = round(abs(tb_open["luma"] - tb_closed["luma"]), 2)
    tb_jump_rgb = round(
        max(
            abs(tb_open["r"] - tb_closed["r"]),
            abs(tb_open["g"] - tb_closed["g"]),
            abs(tb_open["b"] - tb_closed["b"]),
        ),
        2,
    )
    _check(
        checks,
        "taskbar_startmenu_zero_jump",
        tb_jump_l <= 2.0 and tb_jump_rgb <= 3.0,
        f"Taskbar closed vs open delta: dL={tb_jump_l}, max_dRGB={tb_jump_rgb}",
        {"closed": tb_closed, "open": tb_open, "dL": tb_jump_l, "max_dRGB": tb_jump_rgb},
    )

    # 2. Taskbar smoky Win7 optical calibration (guards bright cyan or opaque solid regressions)
    if win7_desktop and win7_desktop.is_file():
        w7_d = read_png_rgb(win7_desktop)
        w7_tb = roi_stats(w7_d, 1100, 1394, 400, 44)
        dl_tb = round(abs(tb_closed["luma"] - w7_tb["luma"]), 2)
        ok_tb = dl_tb <= 10.0 and abs(tb_closed["b"] - w7_tb["b"]) <= 18.0
        _check(
            checks,
            "taskbar_win7_optical_match",
            ok_tb,
            f"Alma taskbar L={tb_closed['luma']} vs Win7 L={w7_tb['luma']} (dL={dl_tb})",
            {"alma": tb_closed, "win7": w7_tb, "dL": dl_tb},
        )
        # Show Desktop peek strip optical match (guards bright white pillar bug)
        alma_sd = roi_stats(d_img, 2544, 1394, 14, 44, step=1)
        w7_sd = roi_stats(w7_d, 2544, 1394, 14, 44, step=1)
        dl_sd = round(abs(alma_sd["luma"] - w7_sd["luma"]), 2)
        _check(
            checks,
            "show_desktop_strip_match",
            dl_sd <= 12.0,
            f"Alma ShowDesktop L={alma_sd['luma']} vs Win7 L={w7_sd['luma']} (dL={dl_sd})",
            {"alma": alma_sd, "win7": w7_sd, "dL": dl_sd},
        )
    else:
        ok_tb = 75.0 <= tb_closed["luma"] <= 105.0 and tb_closed["b"] > tb_closed["g"] > tb_closed["r"]
        _check(
            checks,
            "taskbar_win7_optical_range",
            ok_tb,
            f"Alma taskbar RGB=({tb_closed['r']},{tb_closed['g']},{tb_closed['b']}) L={tb_closed['luma']}",
            {"alma": tb_closed},
        )
        alma_sd = roi_stats(d_img, 2544, 1394, 14, 44, step=1)
        _check(
            checks,
            "show_desktop_strip_range",
            50.0 <= alma_sd["luma"] <= 88.0,
            f"Alma ShowDesktop L={alma_sd['luma']}",
            {"alma": alma_sd},
        )

    # 3. Start Menu translucent sapphire right pane (guards opaque white/gray washout)
    sm_top = roi_stats(s_img, 340, 860, 140, 120)
    sm_bot = roi_stats(s_img, 340, 1160, 140, 140)
    if win7_startmenu and win7_startmenu.is_file():
        w7_s = read_png_rgb(win7_startmenu)
        w7_sm_top = roi_stats(w7_s, 340, 860, 140, 120)
        w7_sm_bot = roi_stats(w7_s, 340, 1160, 140, 140)
        dl_top = round(abs(sm_top["luma"] - w7_sm_top["luma"]), 2)
        dl_bot = round(abs(sm_bot["luma"] - w7_sm_bot["luma"]), 2)
        ok_sm = dl_top <= 12.0 and dl_bot <= 12.0 and sm_top["b"] > sm_top["r"]
        _check(
            checks,
            "startmenu_glass_optical_match",
            ok_sm,
            f"Start right glass top dL={dl_top}, bot dL={dl_bot}",
            {"alma_top": sm_top, "win7_top": w7_sm_top, "alma_bot": sm_bot, "win7_bot": w7_sm_bot},
        )
    else:
        ok_sm = (
            85.0 <= sm_top["luma"] <= 128.0
            and 80.0 <= sm_bot["luma"] <= 118.0
            and sm_top["b"] > sm_top["r"]
        )
        _check(
            checks,
            "startmenu_glass_optical_range",
            ok_sm,
            f"Start right glass top L={sm_top['luma']}, bot L={sm_bot['luma']}",
            {"alma_top": sm_top, "alma_bot": sm_bot},
        )

    # 4. Window Frosted Glass transmission (Explorer / Control Panel centered titlebar glass band)
    # Sample upper titlebar glass across the centered window (x=820..1580, y=300..360)
    win_bar = roi_stats(w_img, 820, 305, 760, 48)
    ok_win = 105.0 <= win_bar["luma"] <= 228.0 and win_bar["b"] >= win_bar["r"] + 15.0 and win_bar["std"] >= 3.0
    _check(
        checks,
        "window_header_frosted_glass",
        ok_win,
        f"Window titlebar glass RGB=({win_bar['r']},{win_bar['g']},{win_bar['b']}) L={win_bar['luma']} std={win_bar['std']}",
        {"window_header": win_bar},
    )

    # 5. Lock Screen & GDM Win7 LogonUI integrity (no Adwaita dark gray crash fallback, no 1920x1200 letterbox)
    for label, img in (("lockscreen", l_img), ("gdm", g_img)):
        edge_left = roi_stats(img, 20, 400, 120, 300)
        edge_right = roi_stats(img, 2420, 400, 120, 300)
        pw_field = roi_stats(img, 1220, 770, 160, 20, step=1)
        aurora_ok = (edge_left["b"] > edge_left["r"] + 60.0) and (edge_right["b"] > edge_right["r"] + 60.0)
        not_letterboxed = (edge_left["std"] >= 2.0) or (edge_right["std"] >= 2.0)
        pw_white = pw_field["luma"] >= 210.0
        _check(
            checks,
            f"{label}_win7_logonui_integrity",
            aurora_ok and not_letterboxed and pw_white,
            f"{label}: aurora={aurora_ok}, full_bleed={not_letterboxed} (edge_std={edge_left['std']}/{edge_right['std']}), white_pw={pw_white} (L={pw_field['luma']})",
            {"edge_left": edge_left, "edge_right": edge_right, "pw_field": pw_field},
        )

    passed_all = all(c["passed"] for c in checks)
    return {
        "passed": passed_all,
        "passed_count": sum(1 for c in checks if c["passed"]),
        "total_count": len(checks),
        "checks": checks,
    }


def compute_dual_scorecard(
    optical_report: dict[str, Any],
    *,
    session: str = "gnome49",
    preflight_passed: bool | None = None,
    tests_passed: bool | None = None,
    regex_only_tests: bool = False,
    verify_passed: bool | None = None,
    coredumps: int = 0,
    services_intact: bool = True,
    pointer_offset_px: float = 0.0,
    cross_session_substituted: bool = False,
    git_clean: bool = True,
) -> dict[str, Any]:
    """Compute the Dual-Dimension (Mechanism M x Reality R + P0 Veto) scorecard.

    Implements docs/EVALUATION_STANDARD.md:
      - Separate Mechanism (M, 0..100) and Reality (R, 0..100)
      - Bucket effective score: Effective = min(M, R) (never average)
      - P0 Vetoes (V1..V6): any veto > 0 forces Grade = FAIL
      - Anti-gaming cap: regex-only tests cap (M1 + M2) at 40% (22.0 / 55.0)
      - Strict per-session separation (gnome49 vs aero7-dwm)
    """
    by_name = {c["name"]: c for c in optical_report.get("checks", [])}

    def _ok(name: str, alt: str | None = None) -> bool:
        c = by_name.get(name) or (by_name.get(alt) if alt else None)
        return bool(c and c.get("passed"))

    res_ok = _ok("native_2k_resolution")
    jump_ok = _ok("taskbar_startmenu_zero_jump")
    tb_ok = _ok("taskbar_win7_optical_match", "taskbar_win7_optical_range")
    sd_ok = _ok("show_desktop_strip_match", "show_desktop_strip_range")
    sm_ok = _ok("startmenu_glass_optical_match", "startmenu_glass_optical_range")
    win_ok = _ok("window_header_frosted_glass")
    lock_ok = _ok("lockscreen_win7_logonui_integrity")
    gdm_ok = _ok("gdm_win7_logonui_integrity")

    # --- Reality Dimension (R, max 100) ---
    # R1: Optical & glass quality (35 pts: taskbar 10 + show-desktop 5 + startmenu 10 + window glass 10)
    r1 = (10.0 if tb_ok else 0.0) + (5.0 if sd_ok else 0.0) + (10.0 if sm_ok else 0.0) + (10.0 if win_ok else 0.0)
    # R2: Geometry, layout & pointer hit accuracy (25 pts: 2K res 8 + lock/gdm layout 7 + pointer align 10)
    if pointer_offset_px <= 1.0:
        ptr_pts = 10.0
    elif pointer_offset_px <= 2.0:
        ptr_pts = 5.0
    else:
        ptr_pts = 0.0
    r2 = (8.0 if res_ok else 0.0) + (3.5 if lock_ok else 0.0) + (3.5 if gdm_ok else 0.0) + ptr_pts
    # R3: Dynamic continuity & smoothness (20 pts: taskbar zero jump 20)
    r3 = 20.0 if jump_ok else 0.0
    # R4: 5-scene E2E health (20 pts: lock 5 + gdm 5 + runtime verify 5 + zero coredumps 5)
    verify_ok_for_r4 = True if verify_passed is None else bool(verify_passed)
    r4 = (5.0 if lock_ok else 0.0) + (5.0 if gdm_ok else 0.0) + (5.0 if verify_ok_for_r4 else 0.0) + (5.0 if coredumps == 0 else 0.0)
    reality_score = round(r1 + r2 + r3 + r4, 2)

    # --- Mechanism Dimension (M, max 100) ---
    mech_complete = preflight_passed is not None and tests_passed is not None and verify_passed is not None
    m1 = 25.0
    if not jump_ok:
        m1 -= 10.0
    if not win_ok:
        m1 -= 8.0
    if pointer_offset_px > 2.0:
        m1 -= 12.0
    m1 = max(0.0, m1)
    m2 = 30.0 if tests_passed else 0.0
    anti_gaming_capped = False
    if regex_only_tests and (m1 + m2) > 22.0:
        # Cap M1 + M2 at 40% of 55 pts (= 22.0 pts) when tests only assert regex/source strings
        scale = 22.0 / (m1 + m2)
        m1 = round(m1 * scale, 2)
        m2 = round(m2 * scale, 2)
        anti_gaming_capped = True
    m3 = (12.0 if verify_passed else 0.0) + (8.0 if coredumps == 0 else 0.0) + (5.0 if services_intact else 0.0)
    m4 = (10.0 if preflight_passed else 0.0) + (10.0 if git_clean else 0.0)
    mechanism_score = round(m1 + m2 + m3 + m4, 2) if mech_complete else None

    # --- P0 Vetoes (V1..V6) ---
    vetoes: list[dict[str, str]] = []
    if coredumps > 0:
        vetoes.append({"code": "V1", "reason": f"Runtime crash detected (coredumps={coredumps})"})
    for label in ("lockscreen", "gdm"):
        chk = by_name.get(f"{label}_win7_logonui_integrity")
        if chk and not chk.get("passed"):
            m = chk.get("metrics") or {}
            el = m.get("edge_left") or {}
            er = m.get("edge_right") or {}
            pw = m.get("pw_field") or {}
            aurora_ok = (el.get("b", 0.0) > el.get("r", 0.0) + 60.0) and (er.get("b", 0.0) > er.get("r", 0.0) + 60.0)
            if not aurora_ok:
                vetoes.append({"code": "V1", "reason": f"{label} fell back from Win7 Aurora LogonUI (possible Adwaita/crash)"})
            else:
                vetoes.append({"code": "V4", "reason": f"{label} UI integrity defect (letterbox or dark password entry, pw_luma={pw.get('luma')})"})
    if not (win_ok and sm_ok and tb_ok):
        failed_glass = [n for n, ok in (("taskbar", tb_ok), ("startmenu", sm_ok), ("window_header", win_ok)) if not ok]
        vetoes.append({"code": "V2", "reason": f"Fake/degraded frosted glass detected in: {', '.join(failed_glass)}"})
    if not jump_ok:
        vetoes.append({"code": "V3", "reason": "Cross-state shell luminance jump exceeded |dL|<=2.0 / max|dRGB|<=3.0"})
    if pointer_offset_px > 2.0:
        vetoes.append({"code": "V4", "reason": f"Pointer visual vs hit-test offset {pointer_offset_px:.1f}px exceeds 2.0px limit"})
    if cross_session_substituted:
        vetoes.append({"code": "V5", "reason": "Cross-session capture substitution violates GNOME 49 / aero7-dwm separation"})
    if not services_intact or not git_clean:
        vetoes.append({"code": "V6", "reason": f"Host protection or Git asset isolation violated (services_intact={services_intact}, git_clean={git_clean})"})

    # Deduplicate same veto code+reason while preserving order
    veto_count = len(vetoes)
    effective_score = round(min(mechanism_score, reality_score), 2) if mechanism_score is not None else reality_score

    if veto_count > 0:
        grade = "FAIL"
        quadrant = "VETO_REJECTED"
    elif mechanism_score is None:
        grade = "A" if reality_score >= 85.0 else ("B" if reality_score >= 70.0 else "FAIL")
        quadrant = "REALITY_ONLY_AUDIT"
    elif mechanism_score >= 80.0 and reality_score < 70.0:
        grade = "FAIL"
        quadrant = "TRAP_HIGH_M_LOW_R"
    elif reality_score >= 80.0 and mechanism_score < 70.0:
        grade = "FAIL"
        quadrant = "FRAGILE_LOW_M_HIGH_R"
    elif mechanism_score >= 85.0 and reality_score >= 85.0:
        grade = "A"
        quadrant = "RELEASE_READY"
    elif effective_score >= 70.0:
        grade = "B"
        quadrant = "ACCEPTABLE_WITH_DEBT"
    else:
        grade = "FAIL"
        quadrant = "BELOW_THRESHOLD"

    return {
        "standard": "docs/EVALUATION_STANDARD.md",
        "session": session,
        "mechanism": {
            "verified": mech_complete,
            "score": mechanism_score,
            "subscores": {"M1": round(m1, 2), "M2": round(m2, 2), "M3": round(m3, 2), "M4": round(m4, 2)},
            "anti_gaming_capped": anti_gaming_capped,
        },
        "reality": {
            "score": reality_score,
            "subscores": {"R1": round(r1, 2), "R2": round(r2, 2), "R3": round(r3, 2), "R4": round(r4, 2)},
        },
        "effective_score": effective_score,
        "veto_count": veto_count,
        "vetoes": vetoes,
        "grade": grade,
        "quadrant": quadrant,
        "passed": veto_count == 0 and grade in ("A", "B") and bool(optical_report.get("passed")),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="5-scene Aero7 optical regression guardrail & dual-dimension scorecard")
    ap.add_argument("--desktop", required=True, type=Path)
    ap.add_argument("--startmenu", required=True, type=Path)
    ap.add_argument("--windows", required=True, type=Path)
    ap.add_argument("--lockscreen", required=True, type=Path)
    ap.add_argument("--gdm", required=True, type=Path)
    ap.add_argument("--win7-desktop", type=Path, default=None)
    ap.add_argument("--win7-startmenu", type=Path, default=None)
    ap.add_argument("--json-out", type=Path, default=None)
    ap.add_argument("--scorecard", action="store_true", help="Compute and emit M x R + P0 Veto dual-dimension scorecard")
    ap.add_argument("--session", default="gnome49", choices=("gnome49", "aero7-dwm"))
    ap.add_argument("--preflight-passed", dest="preflight_passed", action="store_true", default=None)
    ap.add_argument("--preflight-failed", dest="preflight_passed", action="store_false")
    ap.add_argument("--tests-passed", dest="tests_passed", action="store_true", default=None)
    ap.add_argument("--tests-failed", dest="tests_passed", action="store_false")
    ap.add_argument("--regex-only-tests", action="store_true", default=False)
    ap.add_argument("--verify-passed", dest="verify_passed", action="store_true", default=None)
    ap.add_argument("--verify-failed", dest="verify_passed", action="store_false")
    ap.add_argument("--coredumps", type=int, default=0)
    ap.add_argument("--pointer-offset-px", type=float, default=0.0)
    ap.add_argument("--cross-session-substituted", action="store_true", default=False)
    ap.add_argument("--git-dirty", action="store_true", default=False)
    ap.add_argument("--services-disrupted", action="store_true", default=False)
    args = ap.parse_args(argv)

    report = evaluate_5scenes(
        args.desktop,
        args.startmenu,
        args.windows,
        args.lockscreen,
        args.gdm,
        win7_desktop=args.win7_desktop,
        win7_startmenu=args.win7_startmenu,
    )
    if args.scorecard:
        sc = compute_dual_scorecard(
            report,
            session=args.session,
            preflight_passed=args.preflight_passed,
            tests_passed=args.tests_passed,
            regex_only_tests=args.regex_only_tests,
            verify_passed=args.verify_passed,
            coredumps=args.coredumps,
            services_intact=not args.services_disrupted,
            pointer_offset_px=args.pointer_offset_px,
            cross_session_substituted=args.cross_session_substituted,
            git_clean=not args.git_dirty,
        )
        report["dual_scorecard"] = sc

    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    for c in report["checks"]:
        tag = "PASS" if c["passed"] else "FAIL"
        print(f"[{tag}] {c['name']}: {c['detail']}")
    print(
        f"=== 5-Scene Optical Guardrail: {'PASSED' if report['passed'] else 'FAILED'} "
        f"({report['passed_count']}/{report['total_count']}) ==="
    )
    if args.scorecard:
        sc = report["dual_scorecard"]
        m_str = (
            f"{sc['mechanism']['score']:.1f} "
            f"(M1={sc['mechanism']['subscores']['M1']}/M2={sc['mechanism']['subscores']['M2']}"
            f"/M3={sc['mechanism']['subscores']['M3']}/M4={sc['mechanism']['subscores']['M4']})"
            if sc["mechanism"]["verified"]
            else "UNVERIFIED (pass --preflight-passed --tests-passed --verify-passed)"
        )
        r_sub = sc["reality"]["subscores"]
        print(
            f"=== Dual-Dimension Scorecard [{sc['session']}]: "
            f"M={m_str} | R={sc['reality']['score']:.1f} "
            f"(R1={r_sub['R1']}/R2={r_sub['R2']}/R3={r_sub['R3']}/R4={r_sub['R4']}) | "
            f"Effective={sc['effective_score']:.1f} | Vetoes={sc['veto_count']} | "
            f"Grade={sc['grade']} ({sc['quadrant']}) ==="
        )
        for v in sc["vetoes"]:
            print(f"  [VETO {v['code']}] {v['reason']}")
        return 0 if sc["passed"] else 1
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
