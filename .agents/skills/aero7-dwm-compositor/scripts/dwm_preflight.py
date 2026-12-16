#!/usr/bin/env python3
"""
Fast local (<1s) pre-flight check for aero7-dwm/ on Windows before uploading to AlmaLinux 10.3.
Validates Cargo.toml, aero_dwm_v1.xml protocol schema, GDM session .desktop LF/keys,
embedded GLSL shader braces/directives, and GTX 750 Ti / NVIDIA 580 hardware guardrails.
"""

from __future__ import annotations

import argparse
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

REPO_ROOT = Path(__file__).resolve().parents[4]
DWM_ROOT = REPO_ROOT / "aero7-dwm"


def check_cargo_toml() -> tuple[int, int]:
    fails = warns = 0
    root_cargo = DWM_ROOT / "Cargo.toml"
    if not root_cargo.is_file():
        print(f"[FAIL] Missing {root_cargo}")
        return 1, 0
    root_txt = root_cargo.read_text(encoding="utf-8")
    crate_cargo = DWM_ROOT / "crates" / "aero7-dwm" / "Cargo.toml"
    proto_cargo = DWM_ROOT / "crates" / "aero7-dwm-protocol" / "Cargo.toml"
    if "[workspace]" in root_txt:
        for req_file in (crate_cargo, proto_cargo):
            if not req_file.is_file():
                fails += 1
                print(f"[FAIL] Workspace missing member Cargo.toml: {req_file}")
        txt = crate_cargo.read_text(encoding="utf-8") if crate_cargo.is_file() else ""
    else:
        txt = root_txt
    for req in ('name = "aero7-dwm"', "smithay", "backend_drm", "backend_gbm", "backend_egl", "backend_winit", "xwayland"):
        if req not in txt:
            fails += 1
            print(f"[FAIL] Cargo.toml missing required entry/feature: {req}")
    if fails == 0:
        mode = "Cargo Workspace (aero7-dwm + aero7-dwm-protocol)" if "[workspace]" in root_txt else "Single Crate"
        print(f"[OK]   {mode} & Smithay dual-backend/XWayland features")
    return fails, warns


def check_protocol_xml() -> tuple[int, int]:
    fails = warns = 0
    proto_dir = DWM_ROOT / "protocols"
    xmls = sorted(proto_dir.glob("*.xml")) if proto_dir.is_dir() else []
    if not xmls:
        print("[FAIL] No Wayland protocol XML files found under aero7-dwm/protocols/")
        return 1, 0

    summary_parts = []
    for xf in xmls:
        try:
            root = ET.parse(xf).getroot()
        except Exception as exc:
            fails += 1
            print(f"[FAIL] Invalid XML in {xf.name}: {exc}")
            continue
        ifaces = root.findall("interface")
        names = [i.attrib.get("name", "?") for i in ifaces]
        reqs = sum(len(i.findall("request")) for i in ifaces)
        evts = sum(len(i.findall("event")) for i in ifaces)
        summary_parts.append(f"{xf.name}({len(ifaces)} ifaces, {reqs} reqs, {evts} evts)")
        if xf.name == "aero_dwm_v1.xml":
            for must in ("aero_dwm_manager_v1", "aero_dwm_surface_v1"):
                if must not in names:
                    fails += 1
                    print(f"[FAIL] aero_dwm_v1.xml missing interface '{must}'")
    if fails == 0:
        print(f"[OK]   Wayland protocols: {', '.join(summary_parts)}")
    return fails, warns


def check_desktop_and_lf() -> tuple[int, int]:
    fails = warns = 0
    desktop = DWM_ROOT / "packaging" / "aero7-dwm.desktop"
    if not desktop.is_file():
        print("[WARN] Missing aero7-dwm/packaging/aero7-dwm.desktop")
        return 0, 1
    raw = desktop.read_bytes()
    if b"\r\n" in raw:
        fails += 1
        print("[FAIL] packaging/aero7-dwm.desktop contains Windows CRLF; must be Unix LF")
    txt = raw.decode("utf-8")
    for req in ("[Desktop Entry]", "Name=", "Exec=", "Type=Application"):
        if req not in txt:
            fails += 1
            print(f"[FAIL] packaging/aero7-dwm.desktop missing '{req}'")
    if fails == 0:
        print("[OK]   packaging/aero7-dwm.desktop (Unix LF + valid session entry)")
    return fails, warns


def check_rust_sources_and_shaders() -> tuple[int, int]:
    fails = warns = 0
    crates_dir = DWM_ROOT / "crates"
    src_dir = crates_dir if crates_dir.is_dir() else (DWM_ROOT / "src")
    rs_files = sorted(p for p in src_dir.rglob("*.rs") if "target" not in p.parts) if src_dir.is_dir() else []
    if not rs_files:
        print(f"[FAIL] No Rust source files found in {src_dir}")
        return 1, 0

    all_text = []
    shader_count = 0
    for rf in rs_files:
        raw = rf.read_bytes()
        rel = rf.relative_to(REPO_ROOT)
        if raw.startswith(b"\xef\xbb\xbf"):
            fails += 1
            print(f"[FAIL] UTF-8 BOM detected in {rel}")
        try:
            txt = raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            fails += 1
            print(f"[FAIL] Invalid UTF-8 in {rel}: {exc}")
            continue
        all_text.append(txt)

        # Check embedded GLSL shaders in raw string constants
        for m in re.finditer(r'const\s+([A-Z0-9_]*(?:SHADER|FRAG|VERT)[A-Z0-9_]*)\s*:\s*&str\s*=\s*r(#+)"(.*?)"\2', txt, re.DOTALL):
            sname, body = m.group(1), m.group(3)
            shader_count += 1
            # Strip GLSL comments before brace balance check
            clean = re.sub(r"//[^\n]*", "", body)
            clean = re.sub(r"/\*.*?\*/", "", clean, flags=re.DOTALL)
            if clean.count("{") != clean.count("}"):
                fails += 1
                print(f"[FAIL] Unbalanced GLSL braces in {rel}::{sname} ({{={clean.count('{')}, }}={clean.count('}')})")
            if "void main" not in clean:
                warns += 1
                print(f"[WARN] GLSL shader {rel}::{sname} has no 'void main'")

    joined = "\n".join(all_text)
    # Hardware guardrails from RFC section 6 (GTX 750 Ti / NVIDIA 580)
    if "drm_syncobj" not in joined and "DrmSyncobj" not in joined:
        warns += 1
        print("[WARN] Explicit Sync (drm_syncobj / DrmSyncobjState) reference not found in aero7-dwm/src/")
    if "GL_TIMESTAMP" in joined or "query_counter" in joined:
        warns += 1
        print("[WARN] GL_TIMESTAMP / query_counter detected — verify NVIDIA 580 driver timestamp memory growth guardrail!")

    if fails == 0:
        print(f"[OK]   Rust sources ({len(rs_files)} files, {shader_count} embedded GLSL shaders checked)")
    return fails, warns


def main() -> int:
    parser = argparse.ArgumentParser(description="Local pre-flight validator for aero7-dwm/")
    parser.parse_args()

    total_fails = total_warns = 0
    for fn in (check_cargo_toml, check_protocol_xml, check_desktop_and_lf, check_rust_sources_and_shaders):
        f, w = fn()
        total_fails += f
        total_warns += w

    status = "PASSED" if total_fails == 0 else "FAILED"
    print(f"--- DWM Preflight {status} (errors={total_fails}, warnings={total_warns}) ---")
    return 1 if total_fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
