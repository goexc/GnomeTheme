#!/usr/bin/env python3
"""
Aero7 Glass - Authentic Windows 7 ExplorerFrame Navigation Bar Widget (GTK4 + Cairo)

Renders the pixel-faithful Windows 7 fused navigation cluster (70x29 @ 1x / 87x36 @ Win7 125%):
  - Peanut/figure-8 recessed Aero glass capsule + integrated blue crystal history dropdown
    (ExplorerFrame.dll RT_BITMAP 280 @ 1x / 589 @ 1.25x)
  - Four-state glossy sapphire Back & Forward orbs (Normal / Hover / Disabled / Pressed)
    (ExplorerFrame.dll RT_BITMAP 577,578,579,581 @ 1x / 585,586,587,588 @ 1.25x)

Uses real transparent GTK4 Gtk.Button hit targets overlaid onto a single unified Cairo
composite canvas so Gtk.WindowHandle dragging, tooltips, accessibility, sensitivity,
and Gtk.Popover anchoring behave 100% natively without seam gaps or CSS clipping.

Falls back cleanly to refined open-source procedural Cairo rendering when local BYOA
ExplorerFrame sprites are not present.
"""

from __future__ import annotations

import math
import sys
from pathlib import Path
from typing import Any, Callable, Collection

import cairo
import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # noqa: E402

# Authentic Windows 7 ExplorerFrame.dll geometry:
#   - 1x tier (`large=False`): 70x29 full cluster (27px orb slot, 14px history dropdown)
#   - 125% tier (`large=True`, ADR-0003 default for Explorer & Control Panel): 87x36 full
#     cluster (34px orb slot, 17px history dropdown, 1:1 physical pixels on 100% integer scale).
NAV_WIDTH = 70
NAV_WIDTH_COMPACT = 58
NAV_HEIGHT = 29
NAV_BTN_SIZE = 27
DROPDOWN_W = 14
NAV_ROW_HEIGHT = 30
NAV_WIDTH_LARGE = 87
NAV_WIDTH_LARGE_COMPACT = 72
NAV_HEIGHT_LARGE = 36

# Exact Microsoft ExplorerFrame.dll pixel geometry:
#   1x   (96 DPI): frame 280x29 (4x 70x29, peanut 0..57), orbs 54x27 (2x 27x27) at (bx=1, fx=30, oy=0)
#   125x (HiDPI) : frame 348x36 (4x 87x36, peanut 0..71), orbs 68x34 (2x 34x34) at (bx=2, fx=37, oy=0)
_TIER_SPEC: dict[str, dict[str, int | str]] = {
    "1x": {
        "suffix": "1x",
        "fw": 70,
        "fw_compact": 58,
        "fh": 29,
        "ow": 27,
        "oh": 27,
        "bx": 1,
        "fx": 30,
        "oy": 0,
    },
    "125x": {
        "suffix": "125x",
        "fw": 87,
        "fw_compact": 72,
        "fh": 36,
        "ow": 34,
        "oh": 34,
        "bx": 2,
        "fx": 37,
        "oy": 0,
    },
}

_ORB_STATES = ("normal", "hover", "disabled", "pressed")

# Module-level caches:
#   - _SPRITE_CACHE: dir_key -> tier -> {"frame": ImageSurface, "orbs": {state: ImageSurface}, ...}
#   - _BACKDROP_TILE_CACHE: (w, h, stride, raw_bytes) -> cached desaturated ARGB32 ImageSurface
_SPRITE_CACHE: dict[str, dict[str, dict[str, object]]] = {}
_BACKDROP_TILE_CACHE: dict[tuple[int, int, int, bytes], cairo.ImageSurface] = {}
_BACKDROP_TILE_CACHE_MAX = 64


def _widget_scale_factor(widget: Any) -> float:
    """Return exact GTK4 surface scale (including fractional 1.25x/1.5x) with integer fallback."""
    try:
        native = widget.get_native() if hasattr(widget, "get_native") else None
        surface = native.get_surface() if native is not None and hasattr(native, "get_surface") else None
        if surface is not None and hasattr(surface, "get_scale"):
            s = float(surface.get_scale())
            if math.isfinite(s) and s > 0.0:
                return max(1.0, s)
    except Exception:
        pass
    try:
        s = float(widget.get_scale_factor() or 1)
        if math.isfinite(s) and s > 0.0:
            return max(1.0, s)
    except Exception:
        pass
    return 1.0


def _candidate_sprite_dirs(extra_dir: Path | None = None) -> list[Path]:
    here = Path(__file__).resolve()
    cands: list[Path] = []
    if extra_dir is not None:
        cands.append(extra_dir)
    # Installed / sibling asset folders (works for both aero7-explorer & aero7-apps/common)
    cands.append(here.parent / "assets" / "nav-bar")
    cands.append(here.parent.parent / "common" / "assets" / "nav-bar")
    cands.append(Path.home() / ".local" / "share" / "aero7-apps" / "common" / "assets" / "nav-bar")
    cands.append(Path.home() / ".local" / "share" / "aero7-explorer" / "assets" / "nav-bar")
    # Dev checkout fallbacks (src/apps/common or src/explorer -> repo/local-assets/ui/nav-bar)
    for up in (2, 3):
        if len(here.parents) > up:
            cands.append(here.parents[up] / "local-assets" / "ui" / "nav-bar")
    return cands


def _load_png_surface(path: Path, expected_w: int, expected_h: int) -> cairo.ImageSurface | None:
    if not path.is_file():
        return None
    try:
        surf = cairo.ImageSurface.create_from_png(str(path))
        if surf.get_width() == expected_w and surf.get_height() == expected_h:
            return surf
    except Exception:
        return None
    return None


def _extract_subsurface(
    surface: cairo.ImageSurface,
    sx: int,
    sy: int,
    sw: int,
    sh: int,
) -> cairo.ImageSurface:
    """Copy a single sprite tile into an isolated ARGB32 surface to eliminate neighbor bleed."""
    tile = cairo.ImageSurface(cairo.FORMAT_ARGB32, sw, sh)
    tcr = cairo.Context(tile)
    tcr.set_operator(cairo.OPERATOR_SOURCE)
    tcr.set_source_surface(surface, -float(sx), -float(sy))
    tcr.get_source().set_filter(cairo.FILTER_NEAREST)
    tcr.paint()
    tile.flush()
    return tile


def choose_nav_sprite_plan(
    available_tiers: Collection[str],
    width: float,
    height: float,
    scale_factor: float = 1.0,
    *,
    show_history: bool = True,
    large: bool = False,
) -> dict[str, Any] | None:
    """
    Choose the optimal ExplorerFrame sprite tier (1x vs 125x), uniform scale,
    device-pixel-snapped offset, and Cairo filter (FILTER_BEST / FILTER_GOOD)
    for crisp, distortion-free rendering across 1080p@1x, 2K@1.25x, and 4K@2x displays.
    """
    tiers = set(available_tiers)
    if "1x" not in tiers and "125x" not in tiers:
        return None

    sf = max(1.0, float(scale_factor or 1.0))
    w = max(1.0, float(width))
    h = max(1.0, float(height))
    phys_w = w * sf
    phys_h = h * sf

    spec_1x = _TIER_SPEC["1x"]
    spec_125 = _TIER_SPEC["125x"]
    w_1x = int(spec_1x["fw"] if show_history else spec_1x["fw_compact"])
    h_1x = int(spec_1x["fh"])
    w_125 = int(spec_125["fw"] if show_history else spec_125["fw_compact"])
    h_125 = int(spec_125["fh"])
    thresh_w = (w_1x + w_125) * 0.5
    thresh_h = (h_1x + h_125) * 0.5

    if "125x" in tiers and "1x" in tiers:
        prefer_125x = (
            phys_w >= thresh_w
            or phys_h >= thresh_h
            or (large and (w >= thresh_w or h >= thresh_h))
        )
        tier = "125x" if prefer_125x else "1x"
    elif "125x" in tiers:
        tier = "125x"
    else:
        tier = "1x"

    spec = _TIER_SPEC[tier]
    fw = int(spec["fw"])
    fw_draw = fw if show_history else int(spec["fw_compact"])
    fh = int(spec["fh"])

    scale = min(w / float(fw_draw), h / float(fh))
    phys_ratio = scale * sf
    exact_1_to_1 = abs(phys_ratio - 1.0) < 1e-3

    raw_ox = (w - float(fw_draw) * scale) * 0.5
    raw_oy = (h - float(fh) * scale) * 0.5
    offset_x = round(raw_ox * sf) / sf
    offset_y = round(raw_oy * sf) / sf

    filter_name = "good" if exact_1_to_1 else "best"
    return {
        "tier": tier,
        "fw": fw,
        "fw_draw": fw_draw,
        "fh": fh,
        "ow": int(spec["ow"]),
        "oh": int(spec["oh"]),
        "bx": int(spec["bx"]),
        "fx": int(spec["fx"]),
        "oy": int(spec["oy"]),
        "scale_factor": sf,
        "scale": scale,
        "phys_ratio": phys_ratio,
        "offset_x": offset_x,
        "offset_y": offset_y,
        "exact_1_to_1": exact_1_to_1,
        "filter_name": filter_name,
    }


def choose_procedural_transform(
    width: float,
    height: float,
    scale_factor: float = 1.0,
    *,
    show_history: bool = True,
) -> tuple[float, float, float]:
    """Compute uniform scale and device-pixel-snapped (ox, oy) for procedural fallback."""
    sf = max(1.0, float(scale_factor or 1.0))
    w = max(1.0, float(width))
    h = max(1.0, float(height))
    base_w = float(NAV_WIDTH if show_history else NAV_WIDTH_COMPACT)
    base_h = float(NAV_HEIGHT)
    scale = min(w / base_w, h / base_h)
    offset_x = round(((w - base_w * scale) * 0.5) * sf) / sf
    offset_y = round(((h - base_h * scale) * 0.5) * sf) / sf
    return scale, offset_x, offset_y


def _load_nav_sprites(extra_dir: Path | None = None) -> dict[str, dict[str, object]]:
    cache_key = str(extra_dir.resolve()) if extra_dir is not None else "__default__"
    cached = _SPRITE_CACHE.get(cache_key)
    if cached is not None:
        return cached

    loaded: dict[str, dict[str, object]] = {}
    for sdir in _candidate_sprite_dirs(extra_dir):
        if not sdir.is_dir():
            continue
        for tier_key, spec in _TIER_SPEC.items():
            if tier_key in loaded:
                continue
            sfx = str(spec["suffix"])
            fw = int(spec["fw"])
            fw_compact = int(spec["fw_compact"])
            fh = int(spec["fh"])
            ow = int(spec["ow"])
            oh = int(spec["oh"])

            frame_surf = _load_png_surface(sdir / f"nav-frame-{sfx}.png", fw * 4, fh)
            if frame_surf is None:
                continue

            orbs: dict[str, cairo.ImageSurface] = {}
            orb_tiles: dict[str, tuple[cairo.ImageSurface, cairo.ImageSurface]] = {}
            ok = True
            for st in _ORB_STATES:
                orb_surf = _load_png_surface(sdir / f"nav-orbs-{st}-{sfx}.png", ow * 2, oh)
                if orb_surf is None:
                    ok = False
                    break
                orbs[st] = orb_surf
                orb_tiles[st] = (
                    _extract_subsurface(orb_surf, 0, 0, ow, oh),
                    _extract_subsurface(orb_surf, ow, 0, ow, oh),
                )
            if ok:
                frame_tiles = tuple(
                    _extract_subsurface(frame_surf, idx * fw, 0, fw, fh) for idx in range(4)
                )
                frame_compact = _extract_subsurface(frame_surf, 0, 0, fw_compact, fh)
                loaded[tier_key] = {
                    "frame": frame_surf,
                    "frame_tiles": frame_tiles,
                    "frame_compact": frame_compact,
                    "orbs": orbs,
                    "orb_tiles": orb_tiles,
                    "spec": spec,
                }
        if "1x" in loaded and "125x" in loaded:
            break

    _SPRITE_CACHE[cache_key] = loaded
    return loaded


def desaturate_backdrop_rgba(
    r: float,
    g: float,
    b: float,
    a: float = 1.0,
    *,
    sat_scale: float = 0.44,
    veil_mix: float = 0.22,
    alpha_scale: float = 0.92,
) -> tuple[float, float, float, float]:
    """
    Softly desaturate and lower contrast of an RGBA color toward Windows 7 unfocused
    silver-ice glass so backdrop navigation orbs match Win7 ExplorerFrame inactive chrome.
    """
    rc = 0.0 if r < 0.0 else (1.0 if r > 1.0 else float(r))
    gc = 0.0 if g < 0.0 else (1.0 if g > 1.0 else float(g))
    bc = 0.0 if b < 0.0 else (1.0 if b > 1.0 else float(b))
    ac = 0.0 if a < 0.0 else (1.0 if a > 1.0 else float(a))

    lum = 0.2126 * rc + 0.7152 * gc + 0.0722 * bc
    r1 = lum + (rc - lum) * sat_scale
    g1 = lum + (gc - lum) * sat_scale
    b1 = lum + (bc - lum) * sat_scale

    inv = 1.0 - veil_mix
    r2 = r1 * inv + 0.84 * veil_mix
    g2 = g1 * inv + 0.89 * veil_mix
    b2 = b1 * inv + 0.94 * veil_mix
    a2 = ac * alpha_scale
    return (
        0.0 if r2 < 0.0 else (1.0 if r2 > 1.0 else r2),
        0.0 if g2 < 0.0 else (1.0 if g2 > 1.0 else g2),
        0.0 if b2 < 0.0 else (1.0 if b2 > 1.0 else b2),
        0.0 if a2 < 0.0 else (1.0 if a2 > 1.0 else a2),
    )


def _make_backdrop_tile(tile: cairo.ImageSurface) -> cairo.ImageSurface:
    """Create and cache a desaturated, softened-contrast copy of an ARGB32 sprite tile."""
    w = tile.get_width()
    h = tile.get_height()
    src_stride = tile.get_stride()
    try:
        tile.flush()
        src_data = bytes(tile.get_data())
    except Exception:
        src_data = None

    cache_key: tuple[int, int, int, bytes] | None = None
    if src_data is not None:
        cache_key = (w, h, src_stride, src_data)
        cached = _BACKDROP_TILE_CACHE.get(cache_key)
        if cached is not None:
            return cached

    out = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
    try:
        if src_data is None:
            raise RuntimeError("Direct pixel buffer unavailable")
        dst_stride = out.get_stride()
        dst_buf = bytearray(dst_stride * h)

        if sys.byteorder == "little":
            b_idx, g_idx, r_idx, a_idx = 0, 1, 2, 3
        else:
            a_idx, r_idx, g_idx, b_idx = 0, 1, 2, 3

        # Inline desaturate_backdrop_rgba(sat_scale=0.44, veil_mix=0.22, alpha_scale=0.92)
        sat_scale = 0.44
        inv_veil = 0.78
        veil_r = 0.84 * 0.22
        veil_g = 0.89 * 0.22
        veil_b = 0.94 * 0.22
        alpha_scale = 0.92

        for y in range(h):
            srow = y * src_stride
            drow = y * dst_stride
            for x in range(w):
                soff = srow + x * 4
                a_byte = src_data[soff + a_idx]
                if a_byte == 0:
                    continue
                af = a_byte / 255.0
                inv_a = 1.0 / (255.0 * af)
                rf = src_data[soff + r_idx] * inv_a
                if rf > 1.0:
                    rf = 1.0
                gf = src_data[soff + g_idx] * inv_a
                if gf > 1.0:
                    gf = 1.0
                bf = src_data[soff + b_idx] * inv_a
                if bf > 1.0:
                    bf = 1.0

                lum = 0.2126 * rf + 0.7152 * gf + 0.0722 * bf
                r2 = (lum + (rf - lum) * sat_scale) * inv_veil + veil_r
                g2 = (lum + (gf - lum) * sat_scale) * inv_veil + veil_g
                b2 = (lum + (bf - lum) * sat_scale) * inv_veil + veil_b
                if r2 < 0.0:
                    r2 = 0.0
                elif r2 > 1.0:
                    r2 = 1.0
                if g2 < 0.0:
                    g2 = 0.0
                elif g2 > 1.0:
                    g2 = 1.0
                if b2 < 0.0:
                    b2 = 0.0
                elif b2 > 1.0:
                    b2 = 1.0

                a_out = int(round(af * alpha_scale * 255.0))
                if a_out <= 0:
                    continue
                if a_out > 255:
                    a_out = 255
                doff = drow + x * 4
                dst_buf[doff + a_idx] = a_out
                dst_buf[doff + r_idx] = min(a_out, int(round(r2 * a_out)))
                dst_buf[doff + g_idx] = min(a_out, int(round(g2 * a_out)))
                dst_buf[doff + b_idx] = min(a_out, int(round(b2 * a_out)))

        out.get_data()[:] = dst_buf
        out.mark_dirty()
    except Exception:
        # Pure-Cairo fallback if direct pixel buffer access is unavailable
        tcr = cairo.Context(out)
        tcr.set_operator(cairo.OPERATOR_SOURCE)
        tcr.set_source_surface(tile, 0.0, 0.0)
        tcr.paint_with_alpha(0.88)
        tcr.set_operator(cairo.OPERATOR_ATOP)
        tcr.set_source_rgba(0.84, 0.89, 0.94, 0.36)
        tcr.paint()
        out.flush()

    if cache_key is not None:
        if len(_BACKDROP_TILE_CACHE) >= _BACKDROP_TILE_CACHE_MAX:
            _BACKDROP_TILE_CACHE.pop(next(iter(_BACKDROP_TILE_CACHE)))
        _BACKDROP_TILE_CACHE[cache_key] = out
    return out


def _ensure_backdrop_pack(pack: dict[str, Any]) -> None:
    """Lazily build and cache desaturated backdrop sprite tiles for a loaded 1x/125x tier."""
    if "orb_tiles_backdrop" in pack and "frame_tiles_backdrop" in pack:
        return
    frame_tiles = pack.get("frame_tiles")
    if frame_tiles is not None:
        pack["frame_tiles_backdrop"] = tuple(_make_backdrop_tile(t) for t in frame_tiles)
    frame_compact = pack.get("frame_compact")
    if frame_compact is not None:
        pack["frame_compact_backdrop"] = _make_backdrop_tile(frame_compact)
    orb_tiles = pack.get("orb_tiles")
    if orb_tiles is not None:
        pack["orb_tiles_backdrop"] = {
            st: (_make_backdrop_tile(pair[0]), _make_backdrop_tile(pair[1]))
            for st, pair in orb_tiles.items()
        }


def _blit_slice(
    cr: cairo.Context,
    surface: cairo.ImageSurface,
    sx: int,
    sy: int,
    sw: int,
    sh: int,
    dx: float,
    dy: float,
    filt: int,
) -> None:
    cr.save()
    cr.translate(dx, dy)
    cr.rectangle(0.0, 0.0, float(sw), float(sh))
    cr.clip()
    cr.set_source_surface(surface, -float(sx), -float(sy))
    pat = cr.get_source()
    pat.set_filter(filt)
    if hasattr(pat, "set_extend"):
        pat.set_extend(cairo.EXTEND_NONE)
    cr.paint()
    cr.restore()


def _blit_tile(
    cr: cairo.Context,
    tile: cairo.ImageSurface,
    dx: float,
    dy: float,
    filt: int,
) -> None:
    cr.save()
    cr.set_source_surface(tile, dx, dy)
    pat = cr.get_source()
    pat.set_filter(filt)
    if hasattr(pat, "set_extend"):
        pat.set_extend(cairo.EXTEND_NONE)
    cr.paint()
    cr.restore()


class Win7NavBar(Gtk.Overlay):
    """
    Fused Windows 7 Back / Forward / Recent-Pages navigation cluster (70x29 @ 1x / 87x36 @ large=True).

    Exposes `.btn_back`, `.btn_forward`, and `.btn_history` as standard Gtk.Button
    instances so callers can set sensitivity, tooltips, and anchor Gtk.Popovers directly.
    """

    def __init__(
        self,
        on_back: Callable[[], None],
        on_forward: Callable[[], None],
        on_history: Callable[[Gtk.Button], None] | None = None,
        asset_dir: Path | None = None,
        show_history: bool = True,
        large: bool = False,
    ) -> None:
        super().__init__()
        self._show_history = bool(show_history and on_history is not None)
        self._large = bool(large)
        if self._large:
            self._nav_width = NAV_WIDTH_LARGE if self._show_history else NAV_WIDTH_LARGE_COMPACT
            self._nav_height = NAV_HEIGHT_LARGE
        else:
            self._nav_width = NAV_WIDTH if self._show_history else NAV_WIDTH_COMPACT
            self._nav_height = NAV_HEIGHT

        self.add_css_class("aero7-nav-cluster")
        self.set_size_request(self._nav_width, self._nav_height)
        self.set_halign(Gtk.Align.START)
        self.set_valign(Gtk.Align.CENTER)
        self.set_hexpand(False)
        self.set_vexpand(False)

        self._sprites = _load_nav_sprites(asset_dir)
        self._history_open = False
        self._backdrop = False
        self._backdrop_explicit = False

        # Base unified Cairo canvas
        self._canvas = Gtk.DrawingArea()
        self._canvas.set_content_width(self._nav_width)
        self._canvas.set_content_height(self._nav_height)
        self._canvas.set_draw_func(self._on_draw)
        self._canvas.connect("notify::scale-factor", lambda *_a: self._canvas.queue_draw())
        self.connect("notify::scale-factor", lambda *_a: self._canvas.queue_draw())
        self.connect("state-flags-changed", self._on_state_flags_changed)
        self.set_child(self._canvas)

        # Transparent real Gtk.Button hit targets
        hit_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        hit_box.set_size_request(self._nav_width, self._nav_height)
        hit_box.set_halign(Gtk.Align.START)
        hit_box.set_valign(Gtk.Align.CENTER)

        if self._large:
            bw, fw, hw = 36, (34 if self._show_history else 36), 17
        else:
            bw, fw, hw = 29, (27 if self._show_history else 29), DROPDOWN_W

        self.btn_back = self._make_hit_button(bw, lambda _b: on_back())
        self.btn_forward = self._make_hit_button(fw, lambda _b: on_forward())
        self.btn_history = self._make_hit_button(hw, on_history or (lambda _b: None))

        hit_box.append(self.btn_back)
        hit_box.append(self.btn_forward)
        if self._show_history:
            hit_box.append(self.btn_history)
        else:
            self.btn_history.set_visible(False)
        self.add_overlay(hit_box)

    def _make_hit_button(self, width: int, callback: Callable[[Gtk.Button], None]) -> Gtk.Button:
        btn = Gtk.Button()
        btn.add_css_class("aero7-nav-hit")
        btn.set_size_request(width, self._nav_height)
        btn.set_focus_on_click(False)
        btn.connect("clicked", callback)
        btn.connect("state-flags-changed", lambda *_a: self._canvas.queue_draw())
        btn.connect("notify::sensitive", lambda *_a: self._canvas.queue_draw())
        return btn

    def set_history_open(self, opened: bool) -> None:
        if self._history_open != opened:
            self._history_open = opened
            self._canvas.queue_draw()

    def set_backdrop(self, is_backdrop: bool) -> None:
        """Softly desaturate and lower highlight contrast when the host window is unfocused."""
        val = bool(is_backdrop)
        changed = (not self._backdrop_explicit) or (self._backdrop != val)
        self._backdrop_explicit = True
        self._backdrop = val
        if val:
            self.add_css_class("aero7-nav-backdrop")
        else:
            self.remove_css_class("aero7-nav-backdrop")
        if changed:
            self._canvas.queue_draw()

    @property
    def is_backdrop(self) -> bool:
        return self._is_backdrop_active()

    def _is_backdrop_active(self) -> bool:
        if self._backdrop_explicit:
            return self._backdrop
        return bool(self.get_state_flags() & Gtk.StateFlags.BACKDROP)

    def _on_state_flags_changed(self, *_args: Any) -> None:
        if self._backdrop_explicit:
            return
        cur = bool(self.get_state_flags() & Gtk.StateFlags.BACKDROP)
        if cur != self._backdrop:
            self._backdrop = cur
            if cur:
                self.add_css_class("aero7-nav-backdrop")
            else:
                self.remove_css_class("aero7-nav-backdrop")
            self._canvas.queue_draw()

    @staticmethod
    def _button_state(btn: Gtk.Button, force_pressed: bool = False) -> str:
        flags = btn.get_state_flags()
        if not btn.get_sensitive() or bool(flags & Gtk.StateFlags.INSENSITIVE):
            return "disabled"
        if force_pressed or bool(flags & Gtk.StateFlags.ACTIVE):
            return "pressed"
        if bool(flags & Gtk.StateFlags.PRELIGHT):
            return "hover"
        return "normal"

    def _on_draw(self, area: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        if w <= 0 or h <= 0:
            return
        back_st = self._button_state(self.btn_back)
        fwd_st = self._button_state(self.btn_forward)
        hist_st = self._button_state(self.btn_history, force_pressed=self._history_open)
        backdrop = self._is_backdrop_active()

        if self._sprites:
            self._draw_native_sprites(area, cr, w, h, back_st, fwd_st, hist_st, backdrop=backdrop)
        else:
            scale_factor = _widget_scale_factor(area)
            scale, ox, oy = choose_procedural_transform(
                w, h, scale_factor, show_history=self._show_history
            )
            cr.save()
            if hasattr(cr, "set_antialias") and hasattr(cairo, "ANTIALIAS_BEST"):
                cr.set_antialias(cairo.ANTIALIAS_BEST)
            if ox != 0.0 or oy != 0.0:
                cr.translate(ox, oy)
            if abs(scale - 1.0) > 1e-4:
                cr.scale(scale, scale)
            self._draw_procedural_fallback(cr, back_st, fwd_st, hist_st, backdrop=backdrop)
            cr.restore()

    def _draw_native_sprites(
        self,
        area: Gtk.DrawingArea,
        cr: cairo.Context,
        w: int,
        h: int,
        back_st: str,
        fwd_st: str,
        hist_st: str,
        *,
        backdrop: bool = False,
    ) -> None:
        scale_factor = _widget_scale_factor(area)
        plan = choose_nav_sprite_plan(
            self._sprites.keys(),
            w,
            h,
            scale_factor,
            show_history=self._show_history,
            large=self._large,
        )
        if plan is None:
            return

        pack = self._sprites[plan["tier"]]
        if backdrop:
            _ensure_backdrop_pack(pack)
        fw = int(plan["fw"])
        fw_draw = int(plan["fw_draw"])
        fh = int(plan["fh"])
        ow = int(plan["ow"])
        oh = int(plan["oh"])
        bx = float(plan["bx"])
        fx = float(plan["fx"])
        oy = float(plan["oy"])

        frame_idx = (
            {"disabled": 0, "normal": 1, "hover": 2, "pressed": 3}[hist_st]
            if self._show_history
            else 0
        )
        filt = cairo.FILTER_GOOD if plan["filter_name"] == "good" else cairo.FILTER_BEST

        cr.save()
        if hasattr(cr, "set_antialias") and hasattr(cairo, "ANTIALIAS_BEST"):
            cr.set_antialias(cairo.ANTIALIAS_BEST)
        if plan["offset_x"] != 0.0 or plan["offset_y"] != 0.0:
            cr.translate(float(plan["offset_x"]), float(plan["offset_y"]))
        if abs(float(plan["scale"]) - 1.0) > 1e-4:
            sc = float(plan["scale"])
            cr.scale(sc, sc)

        frame_tiles = pack.get("frame_tiles")
        orb_tiles = pack.get("orb_tiles")
        if frame_tiles is not None and orb_tiles is not None:
            # Isolated per-tile surfaces prevent Pixman Lanczos/bilinear neighbor bleed
            use_frame_bd = backdrop and hist_st in ("normal", "disabled")
            use_back_bd = backdrop and back_st in ("normal", "disabled")
            use_fwd_bd = backdrop and fwd_st in ("normal", "disabled")

            bd_frame_tiles = pack.get("frame_tiles_backdrop") if use_frame_bd else None
            bd_frame_compact = pack.get("frame_compact_backdrop") if use_frame_bd else None
            bd_orb_tiles = pack.get("orb_tiles_backdrop")

            if self._show_history:
                frame_tile = (bd_frame_tiles or frame_tiles)[frame_idx]  # type: ignore[index]
            else:
                frame_tile = bd_frame_compact if bd_frame_compact is not None else pack["frame_compact"]

            back_src = bd_orb_tiles if (use_back_bd and bd_orb_tiles is not None) else orb_tiles
            fwd_src = bd_orb_tiles if (use_fwd_bd and bd_orb_tiles is not None) else orb_tiles
            back_tile = back_src[back_st][0]  # type: ignore[index]
            fwd_tile = fwd_src[fwd_st][1]  # type: ignore[index]
            _blit_tile(cr, frame_tile, 0.0, 0.0, filt)  # type: ignore[arg-type]
            _blit_tile(cr, back_tile, bx, oy, filt)
            _blit_tile(cr, fwd_tile, fx, oy, filt)
        else:
            frame_surf: cairo.ImageSurface = pack["frame"]  # type: ignore[assignment]
            orbs: dict[str, cairo.ImageSurface] = pack["orbs"]  # type: ignore[assignment]
            if backdrop:
                cr.push_group()
            _blit_slice(cr, frame_surf, frame_idx * fw, 0, fw_draw, fh, 0.0, 0.0, filt)
            _blit_slice(cr, orbs[back_st], 0, 0, ow, oh, bx, oy, filt)
            _blit_slice(cr, orbs[fwd_st], ow, 0, ow, oh, fx, oy, filt)
            if backdrop:
                cr.set_operator(cairo.OPERATOR_ATOP)
                cr.set_source_rgba(0.84, 0.89, 0.94, 0.34)
                cr.paint()
                cr.pop_group_to_source()
                cr.paint_with_alpha(0.90)
        cr.restore()

    # ------------------------------------------------------------------
    # Pure-Open Procedural Fallback (used only when local-assets absent)
    # ------------------------------------------------------------------

    def _draw_procedural_fallback(
        self,
        cr: cairo.Context,
        back_st: str,
        fwd_st: str,
        hist_st: str,
        *,
        backdrop: bool = False,
    ) -> None:
        # Subtle frosted peanut recess behind both orbs
        cr.save()
        cr.arc(14.5, 14.5, 13.5, math.pi * 0.5, math.pi * 1.5)
        cr.curve_to(24.0, 1.8, 34.0, 1.8, 43.5, 1.0)
        cr.arc(43.5, 14.5, 13.5, -math.pi * 0.5, math.pi * 0.5)
        cr.curve_to(34.0, 27.2, 24.0, 27.2, 14.5, 28.0)
        cr.close_path()
        if backdrop:
            cr.set_source_rgba(0.96, 0.98, 1.0, 0.18)
            cr.fill_preserve()
            cr.set_source_rgba(0.36, 0.44, 0.54, 0.26)
        else:
            cr.set_source_rgba(1.0, 1.0, 1.0, 0.24)
            cr.fill_preserve()
            cr.set_source_rgba(0.16, 0.30, 0.46, 0.34)
        cr.set_line_width(1.0)
        cr.stroke()
        cr.restore()

        # History dropdown plate (hover/pressed) + small chevron (only when enabled)
        if self._show_history:
            if hist_st in ("hover", "pressed"):
                cr.save()
                cr.rectangle(54.0, 5.0, 14.5, 19.0)
                if hist_st == "hover":
                    cr.set_source_rgba(0.92, 0.97, 1.0, 0.72)
                else:
                    cr.set_source_rgba(0.72, 0.84, 0.96, 0.78)
                cr.fill_preserve()
                cr.set_source_rgba(0.24, 0.46, 0.68, 0.68)
                cr.set_line_width(1.0)
                cr.stroke()
                cr.restore()

            cr.save()
            cr.move_to(59.0, 12.5)
            cr.line_to(66.0, 12.5)
            cr.line_to(62.5, 17.0)
            cr.close_path()
            if hist_st == "disabled":
                cr.set_source_rgba(0.92, 0.96, 1.0, 0.34 if backdrop else 0.42)
                cr.fill_preserve()
                cr.set_source_rgba(0.38, 0.48, 0.58, 0.38 if backdrop else 0.48)
            elif backdrop and hist_st == "normal":
                cr.set_source_rgba(*desaturate_backdrop_rgba(0.10, 0.48, 0.84, 0.95))
                cr.fill_preserve()
                cr.set_source_rgba(*desaturate_backdrop_rgba(0.04, 0.20, 0.42, 0.90))
            else:
                cr.set_source_rgba(0.10, 0.48, 0.84, 0.95)
                cr.fill_preserve()
                cr.set_source_rgba(0.04, 0.20, 0.42, 0.90)
            cr.set_line_width(0.9)
            cr.stroke()
            cr.restore()

        self._draw_fallback_orb(cr, 14.5, 14.5, 12.2, "left", back_st, backdrop=backdrop)
        self._draw_fallback_orb(cr, 43.5, 14.5, 12.2, "right", fwd_st, backdrop=backdrop)

    @staticmethod
    def _draw_fallback_orb(
        cr: cairo.Context,
        cx: float,
        cy: float,
        r: float,
        direction: str,
        state: str,
        *,
        backdrop: bool = False,
    ) -> None:
        soft_bd = bool(backdrop and state in ("normal", "disabled"))

        def _rgba(rv: float, gv: float, bv: float, av: float = 1.0) -> tuple[float, float, float, float]:
            if soft_bd:
                return desaturate_backdrop_rgba(rv, gv, bv, av)
            return (rv, gv, bv, av)

        cr.save()
        cr.arc(cx, cy, r, 0.0, math.tau)
        if state == "disabled":
            # Frosted clear glass disc matching Windows 7 disabled orb
            grad = cairo.LinearGradient(cx, cy - r, cx, cy + r)
            grad.add_color_stop_rgba(0.0, *_rgba(0.96, 0.99, 1.0, 0.36 if soft_bd else 0.44))
            grad.add_color_stop_rgba(0.5, *_rgba(0.86, 0.93, 0.99, 0.18 if soft_bd else 0.22))
            grad.add_color_stop_rgba(1.0, *_rgba(0.92, 0.97, 1.0, 0.28 if soft_bd else 0.34))
            cr.set_source(grad)
            cr.fill_preserve()
            cr.set_source_rgba(*_rgba(0.24, 0.34, 0.46, 0.42 if soft_bd else 0.52))
            cr.set_line_width(1.0)
            cr.stroke()
        else:
            # Deep cobalt/sapphire base + radial cyan bottom glow + curved top glass dome
            base = cairo.LinearGradient(cx, cy - r, cx, cy + r)
            if state == "hover":
                base.add_color_stop_rgba(0.0, 0.42, 0.72, 0.98, 1.0)
                base.add_color_stop_rgba(0.48, 0.08, 0.38, 0.80, 1.0)
                base.add_color_stop_rgba(1.0, 0.14, 0.68, 0.96, 1.0)
            elif state == "pressed":
                base.add_color_stop_rgba(0.0, 0.30, 0.46, 0.68, 1.0)
                base.add_color_stop_rgba(0.50, 0.03, 0.16, 0.42, 1.0)
                base.add_color_stop_rgba(1.0, 0.08, 0.44, 0.72, 1.0)
            else:
                base.add_color_stop_rgba(0.0, *_rgba(0.36, 0.60, 0.90, 1.0))
                base.add_color_stop_rgba(0.48, *_rgba(0.04, 0.24, 0.64, 1.0))
                base.add_color_stop_rgba(1.0, *_rgba(0.10, 0.58, 0.90, 1.0))
            cr.set_source(base)
            cr.fill_preserve()
            cr.clip()

            # Bottom cyan subsurface glow (softened contrast in backdrop)
            glow = cairo.RadialGradient(cx, cy + r * 0.78, 0.5, cx, cy + r * 0.70, r * 0.95)
            glow_a = 0.85 if state == "hover" else (0.34 if soft_bd else 0.65)
            glow.add_color_stop_rgba(0.0, *_rgba(0.44, 0.94, 1.0, glow_a))
            glow.add_color_stop_rgba(1.0, *_rgba(0.10, 0.55, 0.95, 0.0))
            cr.set_source(glow)
            cr.paint()

            # Curved top glass specular highlight (reduced contrast in backdrop)
            cr.save()
            cr.translate(cx, cy - r * 0.42)
            cr.scale(1.0, 0.64)
            cr.arc(0.0, 0.0, r * 0.92, 0.0, math.tau)
            dome = cairo.LinearGradient(0.0, -r * 0.9, 0.0, r * 0.8)
            dome.add_color_stop_rgba(0.0, 1.0, 1.0, 1.0, 0.50 if soft_bd else 0.82)
            dome.add_color_stop_rgba(1.0, 1.0, 1.0, 1.0, 0.06 if soft_bd else 0.10)
            cr.set_source(dome)
            cr.fill()
            cr.restore()

            cr.reset_clip()
            cr.arc(cx, cy, r - 0.5, 0.0, math.tau)
            cr.set_source_rgba(*_rgba(0.04, 0.18, 0.42, 0.76 if soft_bd else 0.86))
            cr.set_line_width(1.0)
            cr.stroke()

        # Rounded crisp arrow glyph
        sign = -1.0 if direction == "left" else 1.0
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.set_line_join(cairo.LINE_JOIN_ROUND)
        cr.set_line_width(2.7)
        if state == "disabled":
            cr.set_source_rgba(0.86, 0.91, 0.96, 0.52 if soft_bd else 0.62)
        else:
            # Subtle dark shadow
            cr.save()
            cr.translate(0.0, 0.8)
            cr.move_to(cx - sign * 4.5, cy)
            cr.line_to(cx + sign * 4.8, cy)
            cr.move_to(cx + sign * 0.4, cy - 4.4)
            cr.line_to(cx + sign * 4.8, cy)
            cr.line_to(cx + sign * 0.4, cy + 4.4)
            cr.set_source_rgba(*_rgba(0.02, 0.12, 0.30, 0.42 if soft_bd else 0.62))
            cr.stroke()
            cr.restore()
            cr.set_source_rgba(1.0, 1.0, 1.0, 0.88 if soft_bd else 0.97)

        cr.move_to(cx - sign * 4.5, cy)
        cr.line_to(cx + sign * 4.8, cy)
        cr.move_to(cx + sign * 0.4, cy - 4.4)
        cr.line_to(cx + sign * 4.8, cy)
        cr.line_to(cx + sign * 0.4, cy + 4.4)
        cr.stroke()
        cr.restore()
