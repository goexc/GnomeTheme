"""Crisp programmatic SVG icon renderer for minimalist PotPlayer UI controls."""

from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

POTPLAYER_LOGO_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
  <defs>
    <linearGradient id="goldBg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#ffd84d"/>
      <stop offset="100%" stop-color="#e5a000"/>
    </linearGradient>
  </defs>
  <rect x="4" y="4" width="56" height="56" fill="url(#goldBg)"/>
  <path d="M25 19 L47 32 L25 45 Z" fill="#111216"/>
</svg>"""

_GLYPH_TEMPLATES: dict[str, str] = {
    "play": '<path d="M6.5 4.5 L19 12 L6.5 19.5 Z" fill="{c}"/>',
    "pause": '<rect x="6" y="4.8" width="4" height="14.4" rx="1.1" fill="{c}"/><rect x="14" y="4.8" width="4" height="14.4" rx="1.1" fill="{c}"/>',
    "stop": '<rect x="6" y="6" width="12" height="12" rx="1.6" fill="{c}"/>',
    "prev": '<rect x="5" y="5.8" width="2.2" height="12.4" rx="0.8" fill="{c}"/><path d="M18.5 5.8 L8.8 12 L18.5 18.2 Z" fill="{c}"/>',
    "next": '<path d="M5.5 5.8 L15.2 12 L5.5 18.2 Z" fill="{c}"/><rect x="16.8" y="5.8" width="2.2" height="12.4" rx="0.8" fill="{c}"/>',
    "open": '<path d="M12 5.2 L5 13 H19 Z" fill="{c}"/><rect x="5" y="15.8" width="14" height="2.4" rx="1" fill="{c}"/>',
    "vol_high": '<path d="M3.5 9.2 H7.4 L12.5 5 V19 L7.4 14.8 H3.5 Z" fill="{c}"/><path d="M15.4 8.6 A4.6 4.6 0 0 1 15.4 15.4" fill="none" stroke="{c}" stroke-width="1.7" stroke-linecap="round"/><path d="M18.1 6.0 A8.0 8.0 0 0 1 18.1 18.0" fill="none" stroke="{c}" stroke-width="1.7" stroke-linecap="round"/>',
    "vol_low": '<path d="M3.5 9.2 H7.4 L12.5 5 V19 L7.4 14.8 H3.5 Z" fill="{c}"/><path d="M15.4 8.6 A4.6 4.6 0 0 1 15.4 15.4" fill="none" stroke="{c}" stroke-width="1.7" stroke-linecap="round"/>',
    "vol_mute": '<path d="M3.5 9.2 H7.4 L12.5 5 V19 L7.4 14.8 H3.5 Z" fill="{c}"/><path d="M15.2 9.2 L20.4 14.4 M20.4 9.2 L15.2 14.4" stroke="#ef4444" stroke-width="1.9" stroke-linecap="round"/>',
    "control_panel": '<path d="M4.5 7 H19.5 M4.5 12 H19.5 M4.5 17 H19.5" stroke="{c}" stroke-width="1.6" stroke-linecap="round"/><circle cx="9" cy="7" r="2.1" fill="#131418" stroke="{c}" stroke-width="1.6"/><circle cx="15" cy="12" r="2.1" fill="#131418" stroke="{c}" stroke-width="1.6"/><circle cx="10" cy="17" r="2.1" fill="#131418" stroke="{c}" stroke-width="1.6"/>',
    "playlist": '<path d="M4.5 6.8 H18.5 M4.5 11.8 H18.5 M4.5 16.8 H13" stroke="{c}" stroke-width="1.7" stroke-linecap="round"/><path d="M15.8 14.2 L20 16.8 L15.8 19.4 Z" fill="{c}"/>',
    "fullscreen": '<path d="M4.8 9.2 V4.8 H9.2 M14.8 4.8 H19.2 V9.2 M19.2 14.8 V19.2 H14.8 M9.2 19.2 H4.8 V14.8" fill="none" stroke="{c}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>',
    "fullscreen_exit": '<path d="M9.2 4.8 V9.2 H4.8 M14.8 4.8 V9.2 H19.2 M19.2 14.8 H14.8 V19.2 M4.8 14.8 H9.2 V19.2" fill="none" stroke="{c}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>',
    "pin": '<path d="M9.5 4.5 H14.5 L13.8 10 L16.5 12.8 V14.2 H12.7 V19.8 L12 20.8 L11.3 19.8 V14.2 H7.5 V12.8 L10.2 10 Z" fill="{c}"/>',
    "borderless": '<rect x="4" y="5.5" width="16" height="13" rx="1.8" fill="none" stroke="{c}" stroke-width="1.6"/><path d="M7.5 9.2 H16.5 M7.5 14.8 H16.5" stroke="{c}" stroke-width="1.3" stroke-dasharray="2.4 2"/>',
    "chevron_down": '<path d="M6.5 9 L12 14.8 L17.5 9" fill="none" stroke="{c}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>',
    "add": '<path d="M12 5.5 V18.5 M5.5 12 H18.5" stroke="{c}" stroke-width="2" stroke-linecap="round"/>',
    "remove": '<path d="M5.5 12 H18.5" stroke="{c}" stroke-width="2" stroke-linecap="round"/>',
    "sort": '<path d="M7 5.5 V18.5 M4.2 15.2 L7 18.5 L9.8 15.2 M14 7.5 H19.8 M14 12 H18.2 M14 16.5 H16.8" fill="none" stroke="{c}" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/>',
    "save": '<path d="M5.2 4.8 H16.2 L19.2 7.8 V19.2 H5.2 V4.8 Z" fill="none" stroke="{c}" stroke-width="1.6" stroke-linejoin="round"/><rect x="8.2" y="4.8" width="6.5" height="4.8" fill="none" stroke="{c}" stroke-width="1.4"/><rect x="7.8" y="13.6" width="8.4" height="5.6" fill="none" stroke="{c}" stroke-width="1.4"/>',
    "detach": '<rect x="4.5" y="8.2" width="10.5" height="10.5" rx="1.5" fill="none" stroke="{c}" stroke-width="1.6"/><path d="M10.5 4.8 H19.2 V13.5 M19.2 4.8 L12 12" fill="none" stroke="{c}" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/>',
    "repeat_seq": '<path d="M4.5 9 H18.2 M15.4 6.2 L18.6 9 L15.4 11.8 M4.5 15 H18.2 M15.4 12.2 L18.6 15 L15.4 17.8" fill="none" stroke="{c}" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/>',
    "repeat_all": '<path d="M5.2 10 V7.5 H17.8 M15.4 5.2 L18.2 7.5 L15.4 9.8 M18.8 14 V16.5 H6.2 M8.6 14.2 L5.8 16.5 L8.6 18.8" fill="none" stroke="{c}" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/>',
    "repeat_one": '<path d="M5.2 10 V7.5 H17.8 M15.4 5.2 L18.2 7.5 L15.4 9.8 M18.8 14 V16.5 H6.2 M8.6 14.2 L5.8 16.5 L8.6 18.8" fill="none" stroke="{c}" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/><text x="12" y="14.2" text-anchor="middle" font-size="7.4" font-weight="bold" fill="{c}">1</text>',
    "shuffle": '<path d="M4.5 7.2 H8.5 L15.5 16.8 H19.2 M16.8 14.4 L19.5 16.8 L16.8 19.2 M4.5 16.8 H8.5 L10.8 13.8 M13.4 10.2 L15.5 7.2 H19.2 M16.8 4.8 L19.5 7.2 L16.8 9.6" fill="none" stroke="{c}" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/>',
    "screenshot": '<rect x="3.5" y="6" width="17" height="12.5" fill="none" stroke="{c}" stroke-width="1.6"/><path d="M8 6 L9.6 3.8 H14.4 L16 6" fill="none" stroke="{c}" stroke-width="1.5"/><circle cx="12" cy="12.2" r="3.1" fill="none" stroke="{c}" stroke-width="1.6"/>',
    "record": '<rect x="4" y="4" width="16" height="16" fill="none" stroke="{c}" stroke-width="1.5"/><circle cx="12" cy="12" r="4.2" fill="{c}"/>',
    "record_active": '<rect x="4" y="4" width="16" height="16" fill="none" stroke="#ef4444" stroke-width="1.6"/><rect x="8.5" y="8.5" width="7" height="7" fill="#ef4444"/>',
    "settings": '<circle cx="12" cy="12" r="3.2" fill="none" stroke="{c}" stroke-width="1.6"/><path d="M12 3.5 V6 M12 18 V20.5 M3.5 12 H6 M18 12 H20.5 M5.9 5.9 L7.7 7.7 M16.3 16.3 L18.1 18.1 M18.1 5.9 L16.3 7.7 M7.7 16.3 L5.9 18.1" stroke="{c}" stroke-width="1.6" stroke-linecap="square"/>',
    "loop_off": '<path d="M4.5 9.5 V6.8 H18.5 M15.8 4.4 L18.8 6.8 L15.8 9.2 M19.5 14.5 V17.2 H5.5 M8.2 14.8 L5.2 17.2 L8.2 19.6" fill="none" stroke="{c}" stroke-width="1.6" stroke-linecap="square" stroke-linejoin="miter"/>',
    # Minimalist sharp flat window control glyphs
    "win_min": '<line x1="6" y1="12" x2="18" y2="12" stroke="{c}" stroke-width="1.6" stroke-linecap="square"/>',
    "win_max": '<rect x="6" y="6" width="12" height="12" fill="none" stroke="{c}" stroke-width="1.6"/>',
    "win_restore": '<path d="M8.5 6 H18 V15.5" fill="none" stroke="{c}" stroke-width="1.5" stroke-linecap="square"/><rect x="6" y="8.5" width="9.5" height="9.5" fill="none" stroke="{c}" stroke-width="1.5"/>',
    "win_close": '<path d="M6.8 6.8 L17.2 17.2 M17.2 6.8 L6.8 17.2" stroke="{c}" stroke-width="1.7" stroke-linecap="square"/>',
}


@lru_cache(maxsize=256)
def render_svg_pixmap(svg_xml: str, size: int = 20, dpr: float = 2.0) -> QPixmap:
    px_size = max(1, int(round(size * dpr)))
    pm = QPixmap(px_size, px_size)
    pm.fill(Qt.GlobalColor.transparent)
    renderer = QSvgRenderer(QByteArray(svg_xml.encode("utf-8")))
    painter = QPainter(pm)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    renderer.render(painter)
    painter.end()
    pm.setDevicePixelRatio(dpr)
    return pm


def pot_logo_pixmap(size: int = 18) -> QPixmap:
    return render_svg_pixmap(POTPLAYER_LOGO_SVG, size=size, dpr=2.0)


def pot_logo_icon(size: int = 32) -> QIcon:
    icon = QIcon()
    for s in (16, 24, 32, 48, 64):
        icon.addPixmap(render_svg_pixmap(POTPLAYER_LOGO_SVG, size=s, dpr=2.0))
    return icon


def glyph_icon(name: str, color: str = "#d8dde6", size: int = 18) -> QIcon:
    body = _GLYPH_TEMPLATES.get(name, "")
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">{body.format(c=color)}</svg>'
    return QIcon(render_svg_pixmap(svg, size=size, dpr=2.0))


def glyph_pixmap(name: str, color: str = "#d8dde6", size: int = 18) -> QPixmap:
    body = _GLYPH_TEMPLATES.get(name, "")
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">{body.format(c=color)}</svg>'
    return render_svg_pixmap(svg, size=size, dpr=2.0)
