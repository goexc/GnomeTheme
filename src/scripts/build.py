#!/usr/bin/env python3
"""
Aero7 Glass Suite Build Script
Compiles token-driven CSS templates (with {{INCLUDE:...}} partial support) and GTK 4.16
color tokens, copies GNOME 49 extension and modular GDM logon files, generates procedural
SVG/XCursor/Wallpaper/Sound/Avatar assets (skipping redundant cursor/sound synthesis when
BYOA overrides already cover them), and prepares LF-clean scripts in dist/.
"""

from __future__ import annotations

import argparse
import inspect
import json
import os
import re
import shutil
import stat
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "src" / "assets"))
sys.path.insert(0, str(REPO_ROOT / "src" / "tools"))
import generate_assets as generate_assets_mod  # noqa: E402
from generate_assets import generate_all_assets  # noqa: E402
from byoa_local_override import (  # noqa: E402
    apply_local_atlas_overrides,
    apply_local_media_overrides,
    apply_local_overrides,
)

TOKEN_PATTERN = re.compile(r"\{\{([a-zA-Z0-9_]+)\.([a-zA-Z0-9_]+)\}\}")
INCLUDE_PATTERN = re.compile(r"\{\{INCLUDE:([^{}\r\n]+?)\}\}")

_IDENT_RE = re.compile(r"^[a-zA-Z0-9_]+$")
_HEX_COLOR_RE = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$")
_RGB_COLOR_RE = re.compile(r"^rgb\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})\s*\)$")
_RGBA_COLOR_RE = re.compile(
    r"^rgba\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d+(?:\.\d+)?|\.\d+)\s*\)$"
)

_DEFAULT_SOUND_SCHEMES: tuple[str, ...] = (
    "Aero7-Sounds",
    "Aero7-Sounds-Cityscape",
    "Aero7-Sounds-Characters",
    "Aero7-Sounds-Landscape",
    "Aero7-Sounds-Garden",
    "Aero7-Sounds-Afternoon",
    "Aero7-Sounds-Calligraphy",
)

_LOGON_EXCLUDED_SHARED_JS = frozenset({"extension.js", "prefs.js"})


def _rmtree_force(path: Path) -> None:
    """Remove a directory tree cleanly on Python 3.10+ (handling read-only files on Windows)."""
    if not path.exists():
        return

    def _handle_rm_err(func, fpath, _exc) -> None:
        try:
            os.chmod(fpath, stat.S_IWRITE | stat.S_IREAD)
        except OSError:
            pass
        func(fpath)

    if sys.version_info >= (3, 12):
        shutil.rmtree(path, onexc=_handle_rm_err)
    else:
        shutil.rmtree(path, onerror=_handle_rm_err)


def _resolve_include_path(rel_spec: str, source_name: str, base_dir: Path | None) -> Path:
    """Resolve a {{INCLUDE:relative/path}} target against the template directory or src/."""
    spec = rel_spec.strip()
    if not spec:
        raise ValueError(f"Empty {{{{INCLUDE:...}}}} path in {source_name}")
    rel_path = Path(spec)
    if rel_path.is_absolute() or spec.startswith(("/", "\\")):
        raise ValueError(f"Absolute include path '{spec}' is not allowed in {source_name}")

    candidates: list[Path] = []
    src_path = Path(source_name)
    if src_path.parent.is_dir():
        candidates.append(src_path.parent / rel_path)
    if base_dir is not None:
        candidates.append(base_dir / rel_path)
    if src_path.exists():
        for ancestor in src_path.resolve().parents:
            if ancestor.name == "src":
                candidates.append(ancestor / rel_path)
                break
    candidates.append(REPO_ROOT / "src" / rel_path)

    seen_candidates: set[Path] = set()
    for cand in candidates:
        resolved = cand.resolve()
        if resolved in seen_candidates:
            continue
        seen_candidates.add(resolved)
        if resolved.is_file():
            return resolved

    raise FileNotFoundError(
        f"Included template '{spec}' not found (referenced from {source_name})"
    )


def render_template(
    template_text: str,
    tokens: dict,
    source_name: str,
    *,
    base_dir: Path | None = None,
    _include_stack: tuple[Path, ...] | None = None,
) -> str:
    """Render {{INCLUDE:...}} partials and {{section.key}} tokens with fail-fast validation."""
    if _include_stack is None:
        src_path = Path(source_name)
        stack: tuple[Path, ...] = (src_path.resolve(),) if src_path.is_file() else ()
    else:
        stack = _include_stack

    def _replace_include(match: re.Match) -> str:
        rel_spec = match.group(1)
        inc_path = _resolve_include_path(rel_spec, source_name, base_dir)
        if inc_path in stack:
            chain = " -> ".join(str(p) for p in (*stack, inc_path))
            raise ValueError(f"Circular template include detected: {chain}")
        inc_raw = inc_path.read_text(encoding="utf-8")
        inc_rendered = render_template(
            inc_raw,
            tokens,
            str(inc_path),
            base_dir=base_dir,
            _include_stack=(*stack, inc_path),
        )
        return inc_rendered.rstrip("\r\n")

    expanded = INCLUDE_PATTERN.sub(_replace_include, template_text)

    def _replace_token(match: re.Match) -> str:
        section, key = match.group(1), match.group(2)
        if section not in tokens or key not in tokens[section]:
            raise KeyError(f"Unresolved token '{{{{{section}.{key}}}}}' in {source_name}")
        return str(tokens[section][key])

    rendered = TOKEN_PATTERN.sub(_replace_token, expanded)
    if "{{" in rendered or "}}" in rendered:
        raise ValueError(f"Leftover template markers detected in {source_name}")
    return rendered


def _is_valid_gtk_color(value: object) -> bool:
    """Return True iff value is a strictly valid GTK 4.16 @define-color color literal."""
    if not isinstance(value, str):
        return False
    s = value.strip()
    if not s:
        return False
    if s == "transparent":
        return True
    if _HEX_COLOR_RE.match(s):
        return True
    m_rgb = _RGB_COLOR_RE.match(s)
    if m_rgb:
        return all(0 <= int(g) <= 255 for g in m_rgb.groups())
    m_rgba = _RGBA_COLOR_RE.match(s)
    if m_rgba:
        r, g, b = (int(x) for x in m_rgba.groups()[:3])
        alpha = float(m_rgba.group(4))
        return 0 <= r <= 255 and 0 <= g <= 255 and 0 <= b <= 255 and 0.0 <= alpha <= 1.0
    return False


def compile_gtk_tokens_css(tokens: dict) -> str:
    """Compile valid color tokens from aero7-tokens.json into GTK 4.16 @define-color declarations."""
    meta = tokens.get("meta", {}) if isinstance(tokens.get("meta"), dict) else {}
    display_name = meta.get("display_name", "Aero7 Glass Suite")
    version = meta.get("version", "1.8.0")
    lines = [
        f"/* {display_name} v{version} - Auto-generated GTK 4.16 Color Tokens */",
        "/* Source of truth: tokens/aero7-tokens.json (compiled by src/scripts/build.py) */",
        "/* Strictly valid GTK4 @define-color values only (#hex, rgb(), rgba(), transparent). */",
    ]
    for section, mapping in tokens.items():
        if not isinstance(mapping, dict) or not _IDENT_RE.match(section):
            continue
        sec_lines: list[str] = []
        for key, val in mapping.items():
            if not _IDENT_RE.match(key):
                continue
            if _is_valid_gtk_color(val):
                sec_lines.append(f"@define-color aero7_{section}_{key} {val.strip()};")
        if sec_lines:
            lines.append("")
            lines.append(f"/* Section: {section} */")
            lines.extend(sec_lines)
    return "\n".join(lines) + "\n"


def write_lf(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.replace("\r\n", "\n").encode("utf-8"))


_DEFAULT_CURSOR_THEMES = (
    "Aero7-Cursors",
    "Aero7-Cursors-Large",
    "Aero7-Cursors-XL",
)


def _has_local_byoa_cursors(repo_root: Path) -> bool:
    expected = getattr(generate_assets_mod, "AERO7_CURSOR_THEME_IDS", _DEFAULT_CURSOR_THEMES)
    for theme_id in expected:
        cur_dir = repo_root / "local-assets" / "cursors" / theme_id / "cursors"
        if not (cur_dir.is_dir() and any(p.is_file() for p in cur_dir.iterdir())):
            return False
    return True


def _has_all_local_byoa_sounds(repo_root: Path) -> bool:
    sounds_root = repo_root / "local-assets" / "sounds"
    if not sounds_root.is_dir():
        return False
    expected_schemes = getattr(generate_assets_mod, "ALL_SOUND_SCHEMES", _DEFAULT_SOUND_SCHEMES)
    for scheme in expected_schemes:
        scheme_dir = sounds_root / scheme
        stereo_dir = scheme_dir / "stereo"
        if not (
            (scheme_dir / "index.theme").is_file()
            and stereo_dir.is_dir()
            and any(stereo_dir.glob("*.wav"))
        ):
            return False
    return True


def apply_local_cursor_theme(dist: Path) -> int:
    """Apply converted local Windows cursor themes (Standard / Large / Extra Large) from gitignored local-assets/cursors/."""
    expected = getattr(generate_assets_mod, "AERO7_CURSOR_THEME_IDS", _DEFAULT_CURSOR_THEMES)
    count = 0
    for theme_id in expected:
        local_cur = REPO_ROOT / "local-assets" / "cursors" / theme_id
        if not (local_cur / "cursors").is_dir():
            continue
        dist_cur = dist / "cursors" / theme_id
        _rmtree_force(dist_cur)
        dist_cur.mkdir(parents=True, exist_ok=True)
        for item in local_cur.rglob("*"):
            if item.is_dir():
                continue
            rel = item.relative_to(local_cur)
            target = dist_cur / rel
            if item.suffix in (".theme", ".txt", ".json"):
                write_lf(target, item.read_text(encoding="utf-8"))
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(item, target)
                if rel.parts[0] == "cursors":
                    count += 1
    return count


def build(
    use_local_cursors: bool = True,
    out_dir: Path | None = None,
    rasterize_wallpapers: bool = True,
    use_byoa: bool | None = None,
) -> None:
    # Maintain clean-room compatibility: passing either --no-byoa or --no-local-cursors disables local-assets overlays
    allow_byoa = use_local_cursors if use_byoa is None else (use_byoa and use_local_cursors)
    tokens_path = REPO_ROOT / "tokens" / "aero7-tokens.json"
    tokens = json.loads(tokens_path.read_text(encoding="utf-8"))
    dist = out_dir.resolve() if out_dir is not None else (REPO_ROOT / "dist")

    _rmtree_force(dist)
    dist.mkdir(parents=True, exist_ok=True)

    # 1. Compile token-driven themes
    theme_out = dist / "themes" / "Aero7-Glass"
    template_map = [
        (REPO_ROOT / "src" / "themes" / "index.theme.tmpl", theme_out / "index.theme"),
        (REPO_ROOT / "src" / "themes" / "gtk-4.0" / "gtk.css.tmpl", theme_out / "gtk-4.0" / "gtk.css"),
        (REPO_ROOT / "src" / "themes" / "gtk-3.0" / "gtk.css.tmpl", theme_out / "gtk-3.0" / "gtk.css"),
        (REPO_ROOT / "src" / "themes" / "gnome-shell" / "gnome-shell.css.tmpl", theme_out / "gnome-shell" / "gnome-shell.css"),
        (REPO_ROOT / "src" / "gdm" / "gdm-overlay.css.tmpl", dist / "gdm" / "gdm-overlay.css"),
    ]
    for src_path, dst_path in template_map:
        raw = src_path.read_text(encoding="utf-8")
        rendered = render_template(raw, tokens, str(src_path), base_dir=REPO_ROOT / "src")
        write_lf(dst_path, rendered)

    # 1b. Copy clean-room Fontconfig crisp hinting & Segoe UI + Microsoft YaHei fallback profile
    fc_src_dir = REPO_ROOT / "src" / "themes" / "fontconfig"
    if fc_src_dir.is_dir():
        for fc_file in sorted(fc_src_dir.glob("*.conf")):
            write_lf(dist / "fontconfig" / fc_file.name, fc_file.read_text(encoding="utf-8"))

    # 2. Copy GNOME Shell extension (normalizing text files to Unix LF)
    ext_src = REPO_ROOT / "src" / "extension"
    ext_dst = dist / "extension" / "aero7-glass@aero7-theme"
    for item in ext_src.rglob("*"):
        if item.is_dir():
            continue
        rel = item.relative_to(ext_src)
        target = ext_dst / rel
        if item.suffix in (".js", ".json", ".css", ".xml"):
            write_lf(target, item.read_text(encoding="utf-8"))
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(item, target)

    # Compile GSettings schema if glib-compile-schemas is present locally
    schema_compiler = shutil.which("glib-compile-schemas")
    if schema_compiler:
        subprocess.run([schema_compiler, str(ext_dst / "schemas")], check=True)

    # 2b. Build zero-privilege system GDM extension (aero7-logon@aero7-theme) if src/logon/ exists
    #     and synchronize ALL shared JS modules (every *.js except extension.js / prefs.js) into
    #     the desktop extension's modules/ directory.
    logon_src = REPO_ROOT / "src" / "logon"
    if logon_src.is_dir():
        logon_ext_dst = dist / "logon-extension" / "aero7-logon@aero7-theme"
        logon_text_exts = (".js", ".json", ".css", ".xml", ".svg", ".txt")
        for item in sorted(logon_src.rglob("*")):
            if item.is_dir() or "__pycache__" in item.parts:
                continue
            rel = item.relative_to(logon_src)
            target = logon_ext_dst / rel
            if item.suffix.lower() in logon_text_exts:
                write_lf(target, item.read_text(encoding="utf-8"))
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(item, target)
        if schema_compiler and (logon_ext_dst / "schemas").is_dir():
            subprocess.run([schema_compiler, str(logon_ext_dst / "schemas")], check=True)
        for js_item in sorted(logon_src.rglob("*.js")):
            if "__pycache__" in js_item.parts:
                continue
            rel_js = js_item.relative_to(logon_src)
            if len(rel_js.parts) == 1 and rel_js.name in _LOGON_EXCLUDED_SHARED_JS:
                continue
            write_lf(ext_dst / "modules" / rel_js, js_item.read_text(encoding="utf-8"))
        print(f"[Aero7-Glass] Built GDM logon extension -> {logon_ext_dst}")

    # 3. Generate procedural SVG icons, Start Orbs, Wallpapers, XCursor pack, Crystal Sounds, and Fallback Avatars
    #    When BYOA is enabled and local cursors / all sound schemes already exist, skip redundant synthesis.
    gen_kwargs: dict[str, object] = {"rasterize_wallpapers": rasterize_wallpapers}
    if allow_byoa:
        skip_cursors = _has_local_byoa_cursors(REPO_ROOT)
        skip_sounds = _has_all_local_byoa_sounds(REPO_ROOT)
        gen_params = inspect.signature(generate_all_assets).parameters
        if "skip_cursors" in gen_params:
            gen_kwargs["skip_cursors"] = skip_cursors
        if "skip_sounds" in gen_params:
            gen_kwargs["skip_sounds"] = skip_sounds

    generate_all_assets(
        dist,
        REPO_ROOT / "src" / "assets" / "icon-manifest.json",
        **gen_kwargs,
    )

    # 3a. Overlay converted local Windows cursor theme, 7 theme wallpaper groups, 7 sound schemes & logon watermark
    # from gitignored local-assets/ when BYOA is enabled
    if allow_byoa:
        local_cur_count = apply_local_cursor_theme(dist)
        if local_cur_count > 0:
            print(f"[Aero7-Glass] Applied local cursor theme -> {dist / 'cursors' / 'Aero7-Cursors'} ({local_cur_count} XCursor files)")
        local_assets_root = REPO_ROOT / "local-assets"
        if local_assets_root.is_dir():
            media_stats = apply_local_media_overrides(local_assets_root, dist)
            logon_copied = media_stats.get("logon_sprites_copied") or media_stats.get("logon_copied") or 0
            if (
                media_stats.get("wallpapers_copied")
                or media_stats.get("sounds_copied")
                or logon_copied
            ):
                logon_extra = (
                    f", {logon_copied} logon sprite(s)"
                    if logon_copied
                    else ""
                )
                print(
                    f"[Aero7-Glass] Applied local BYOA media -> "
                    f"{media_stats.get('wallpapers_copied', 0)} wallpaper/brand file(s) "
                    f"({media_stats.get('theme_groups_overridden', 0)} theme group(s)), "
                    f"{media_stats.get('sounds_copied', 0)} sound file(s) "
                    f"({media_stats.get('sound_schemes_overridden', 0)} scheme(s))"
                    f"{logon_extra}"
                )
            atlas_copied = apply_local_atlas_overrides(local_assets_root, dist)
            if atlas_copied:
                print(f"[Aero7-Glass] Applied local BYOA AeroThemeAtlas -> {dist / 'atlas'} ({atlas_copied} sprite(s))")

    # 3a2. Copy clean-room Qt6/Qt5 Aero7 QSS stylesheet (CTL2-21; strictly opt-in, exempting potplayer-linux)
    qt_src = REPO_ROOT / "src" / "themes" / "qt" / "aero7-qt.qss"
    if qt_src.is_file():
        write_lf(dist / "qt" / "aero7-qt.qss", qt_src.read_text(encoding="utf-8"))

    # 3b. Copy native GTK4 Aero7 File Explorer & Aero7 Core Utility Suite (single canonical apps/common/, LF-normalized)
    for subdir in ("explorer", "apps"):
        app_src = REPO_ROOT / "src" / subdir
        app_dst = dist / subdir
        if app_src.is_dir():
            for item in app_src.rglob("*"):
                if item.is_dir() or "__pycache__" in item.parts:
                    continue
                rel = item.relative_to(app_src)
                target = app_dst / rel
                if item.suffix in (".py", ".css", ".tmpl", ".desktop", ".sh"):
                    write_lf(target, item.read_text(encoding="utf-8"))
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(item, target)

    # Compile single-source GTK 4.16 @define-color stylesheet into canonical dist/apps/common/aero7_tokens.css
    # (and keep src/apps/common/aero7_tokens.css synced on standard repo builds so direct src/ runs work cleanly)
    gtk_tokens_css = compile_gtk_tokens_css(tokens)
    write_lf(dist / "apps" / "common" / "aero7_tokens.css", gtk_tokens_css)
    if out_dir is None:
        src_tokens_css = REPO_ROOT / "src" / "apps" / "common" / "aero7_tokens.css"
        try:
            desired_bytes = gtk_tokens_css.replace("\r\n", "\n").encode("utf-8")
            if not src_tokens_css.is_file() or src_tokens_css.read_bytes() != desired_bytes:
                write_lf(src_tokens_css, gtk_tokens_css)
        except OSError:
            pass

    # 3c. Copy native GTK4 Aero7 Win10 Task Manager (LF-normalized)
    taskmgr_src = REPO_ROOT / "src" / "taskmgr"
    taskmgr_dst = dist / "taskmgr"
    if taskmgr_src.is_dir():
        for item in taskmgr_src.rglob("*"):
            if item.is_dir() or "__pycache__" in item.parts:
                continue
            rel = item.relative_to(taskmgr_src)
            target = taskmgr_dst / rel
            if item.suffix in (".py", ".css", ".tmpl", ".desktop", ".sh"):
                write_lf(target, item.read_text(encoding="utf-8"))
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(item, target)

    # 4. Copy LF-normalized install, uninstall & interactive setup scripts into dist/
    for script_name in ("install.sh", "uninstall.sh"):
        src_script = REPO_ROOT / "src" / "scripts" / script_name
        if src_script.exists():
            write_lf(dist / script_name, src_script.read_text(encoding="utf-8"))
    root_setup_script = REPO_ROOT / "setup.sh"
    if root_setup_script.exists():
        write_lf(dist / "setup.sh", root_setup_script.read_text(encoding="utf-8"))

    # 4b. ADR-0005 L17: Under default local builds (not --no-byoa), merge the complete
    #     gitignored local-assets/ Win7 original UI asset pack (icons, nav-bar, photoviewer,
    #     snipping, shellstyle, branding, calc, gadgets, controlpanel, msstyles 9-slice,
    #     tray states, fonts, avatars, dwm skins & atlas) into dist/ in a single pass.
    if allow_byoa:
        local_assets_root = REPO_ROOT / "local-assets"
        if local_assets_root.is_dir():
            apply_local_overrides(local_assets=local_assets_root, dist=dist)

    print(f"[Aero7-Glass] Build complete -> {dist}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Build Aero7 Glass Suite into dist/")
    parser.add_argument(
        "--no-local-cursors",
        action="store_true",
        help="Skip overlaying local-assets/cursors/Aero7-Cursors (and other local BYOA media) and keep procedural fallbacks",
    )
    parser.add_argument(
        "--no-byoa",
        action="store_true",
        help="Skip all gitignored local-assets/ BYOA overlays for a pure open-source clean-room build",
    )
    parser.add_argument(
        "--no-raster-wallpapers",
        action="store_true",
        help="Skip rsvg-convert PNG wallpaper rasterization (keep pure SVG wallpapers; install.sh rasterizes on target)",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Optional output directory (default: dist/)",
    )
    args = parser.parse_args()
    build(
        use_local_cursors=not args.no_local_cursors,
        out_dir=args.out,
        rasterize_wallpapers=not args.no_raster_wallpapers,
        use_byoa=not args.no_byoa,
    )
