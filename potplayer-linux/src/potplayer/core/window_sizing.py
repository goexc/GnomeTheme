"""Pure aspect-ratio & display-aware window sizing math for zero-black-bar playback."""

from __future__ import annotations

import math
from dataclasses import dataclass

DEFAULT_MIN_VIDEO_W = 240
DEFAULT_MIN_VIDEO_H = 160
DEFAULT_OVERFLOW_FILL_RATIO = 0.90
WAYLAND_PANEL_RESERVE_PX = 44


@dataclass(frozen=True)
class FittedWindowSize:
    """Computed target video viewport and outer window dimensions (in logical pixels)."""

    video_w: int
    video_h: int
    window_w: int
    window_h: int
    scaled_down: bool
    scaled_up: bool


def compute_usable_screen_size(
    screen_w: int,
    screen_h: int,
    avail_w: int,
    avail_h: int,
    panel_reserve_h: int = WAYLAND_PANEL_RESERVE_PX,
) -> tuple[int, int]:
    """Return usable desktop work-area size, adding a conservative taskbar reserve on Wayland.

    On X11/Windows/macOS, QScreen.availableGeometry() already excludes desktop panels
    (avail < screen). On Wayland compositors like GNOME Mutter, wl_output does not expose
    panel struts so availableGeometry() equals geometry(); reserving a modest vertical margin
    prevents auto-sized windows from colliding with the taskbar and getting squished into
    black bars.
    """
    uw = max(320, int(avail_w if avail_w > 0 else screen_w))
    uh = max(240, int(avail_h if avail_h > 0 else screen_h))
    if (
        screen_w > 0
        and screen_h > 0
        and uw >= screen_w
        and uh >= screen_h
        and panel_reserve_h > 0
        and uh > 400
    ):
        uh = max(240, uh - int(panel_reserve_h))
    return uw, uh


def _round_preserving_aspect(
    raw_w: float,
    raw_h: float,
    aspect: float,
    max_w: int,
    max_h: int,
) -> tuple[int, int]:
    """Round floating target dimensions to integers within [1..max] minimizing aspect error."""
    w = max(1, min(max_w, int(round(raw_w))))
    h = max(1, min(max_h, int(round(raw_h))))

    # Check both width-anchored and height-anchored integer candidates and choose the closest DAR
    candidates: list[tuple[int, int]] = [(w, h)]
    h_from_w = int(round(w / aspect))
    if 1 <= h_from_w <= max_h:
        candidates.append((w, h_from_w))
    w_from_h = int(round(h * aspect))
    if 1 <= w_from_h <= max_w:
        candidates.append((w_from_h, h))

    best = min(
        candidates,
        key=lambda pair: (
            abs((pair[0] / float(pair[1])) - aspect),
            abs(pair[0] - raw_w) + abs(pair[1] - raw_h),
        ),
    )
    return best


def compute_video_window_size(
    video_w: int,
    video_h: int,
    usable_w: int,
    usable_h: int,
    *,
    chrome_w: int = 2,
    chrome_h: int = 2,
    scale: float = 1.0,
    overflow_fill_ratio: float = DEFAULT_OVERFLOW_FILL_RATIO,
    min_video_w: int = DEFAULT_MIN_VIDEO_W,
    min_video_h: int = DEFAULT_MIN_VIDEO_H,
) -> FittedWindowSize:
    """Compute exact zero-black-bar video viewport and outer window dimensions.

    Rules:
    1. When video pixels (at requested scale) fit within the usable screen area,
       use the exact real pixel dimensions (1:1 when scale == 1.0).
    2. When the video resolution exceeds the usable display area, compress proportionally
       preserving the exact video aspect ratio so it fits cleanly within
       ``overflow_fill_ratio`` of the usable display (default 90%).
    3. For very tiny videos smaller than (min_video_w, min_video_h), scale up proportionally
       within usable display bounds so the window stays usable without adding black bars.
    """
    vw = max(1, int(video_w))
    vh = max(1, int(video_h))
    cw = max(0, int(chrome_w))
    ch = max(0, int(chrome_h))
    uw = max(cw + 160, int(usable_w))
    uh = max(ch + 120, int(usable_h))

    aspect = vw / float(vh)
    eff_scale = max(0.1, float(scale))
    desired_w = max(1.0, vw * eff_scale)
    desired_h = max(1.0, vh * eff_scale)

    max_avail_vw = max(160, uw - cw)
    max_avail_vh = max(120, uh - ch)

    scaled_down = False
    scaled_up = False

    if desired_w > max_avail_vw or desired_h > max_avail_vh:
        ratio = max(0.50, min(1.0, float(overflow_fill_ratio)))
        if desired_w <= uw and desired_h <= uh:
            # Video pixels fit within screen; only window chrome/playlist pushed it slightly over.
            bound_w = max_avail_vw
            bound_h = max_avail_vh
        else:
            bound_w = max(160, min(max_avail_vw, int(math.floor(uw * ratio)) - cw))
            bound_h = max(120, min(max_avail_vh, int(math.floor(uh * ratio)) - ch))

        fit_scale = min(bound_w / desired_w, bound_h / desired_h)
        target_w, target_h = _round_preserving_aspect(
            desired_w * fit_scale,
            desired_h * fit_scale,
            aspect,
            bound_w,
            bound_h,
        )
        scaled_down = True
    else:
        target_w = int(round(desired_w))
        target_h = int(round(desired_h))

        if target_w < min_video_w or target_h < min_video_h:
            up_scale = max(
                min_video_w / float(max(1, target_w)),
                min_video_h / float(max(1, target_h)),
            )
            max_up = min(
                max_avail_vw / float(max(1, target_w)),
                max_avail_vh / float(max(1, target_h)),
            )
            clamped_up = min(up_scale, max_up)
            if clamped_up > 1.0:
                target_w, target_h = _round_preserving_aspect(
                    target_w * clamped_up,
                    target_h * clamped_up,
                    aspect,
                    max_avail_vw,
                    max_avail_vh,
                )
                scaled_up = True

    target_w = max(1, min(max_avail_vw, target_w))
    target_h = max(1, min(max_avail_vh, target_h))
    return FittedWindowSize(
        video_w=target_w,
        video_h=target_h,
        window_w=target_w + cw,
        window_h=target_h + ch,
        scaled_down=scaled_down,
        scaled_up=scaled_up,
    )


def compute_centered_window_pos(
    cur_x: int,
    cur_y: int,
    cur_w: int,
    cur_h: int,
    new_w: int,
    new_h: int,
    avail_x: int,
    avail_y: int,
    avail_w: int,
    avail_h: int,
    *,
    anchor_to_current_center: bool = True,
) -> tuple[int, int]:
    """Compute top-left (x, y) keeping the window centered and clamped inside the screen."""
    if anchor_to_current_center and cur_w > 0 and cur_h > 0:
        cx = cur_x + cur_w / 2.0
        cy = cur_y + cur_h / 2.0
    else:
        cx = avail_x + avail_w / 2.0
        cy = avail_y + avail_h / 2.0

    nx = int(round(cx - new_w / 2.0))
    ny = int(round(cy - new_h / 2.0))

    max_x = max(avail_x, avail_x + avail_w - new_w)
    max_y = max(avail_y, avail_y + avail_h - new_h)
    nx = max(avail_x, min(nx, max_x))
    ny = max(avail_y, min(ny, max_y))
    return nx, ny
