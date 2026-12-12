"""Full-window immersive video viewport hosting only the 20%-height floating bottom deck and OSD."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QEvent, QPoint, QRect, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QVBoxLayout, QWidget

from ..core.media_types import MediaStats
from .control_bar import PotControlBar
from .icons import pot_logo_pixmap
from .osd import PotOsdOverlay, PotStatsOverlay

MIN_BOTTOM_BAR_HEIGHT = 118
MAX_BOTTOM_BAR_HEIGHT = 152


def compute_bottom_bar_height(viewport_height: int) -> int:
    """Compute bottom control bar height (~20% of window height, clamped to [118, 152] px normally)."""
    if viewport_height < 420:
        return max(76, min(MIN_BOTTOM_BAR_HEIGHT, int(round(viewport_height * 0.28))))
    return max(MIN_BOTTOM_BAR_HEIGHT, min(MAX_BOTTOM_BAR_HEIGHT, int(round(viewport_height * 0.20))))


class IdleWatermarkCanvas(QWidget):
    """Sharp-corner minimalist obsidian startup canvas."""

    def __init__(self, hint_text: str = "", parent=None) -> None:
        super().__init__(parent)
        self._hint = hint_text
        self._backend_label = ""
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)

    def set_hint(self, hint_text: str, backend_label: str = "") -> None:
        self._hint = hint_text
        if backend_label:
            self._backend_label = backend_label
        self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        p.fillRect(self.rect(), QColor(9, 10, 13))

        cx = self.width() // 2
        cy = int(self.height() * 0.42)

        # Sharp 90-degree minimal architectural logo frame
        p.setPen(QPen(QColor(255, 255, 255, 20), 1.0))
        p.setBrush(QColor(18, 20, 25))
        p.drawRect(cx - 44, cy - 44, 88, 88)

        pm = pot_logo_pixmap(48)
        p.drawPixmap(cx - 24, cy - 24, pm)

        title_font = QFont("Noto Sans", 14, QFont.Weight.DemiBold)
        p.setFont(title_font)
        p.setPen(QColor(196, 204, 218, 210))
        p.drawText(QRect(0, cy + 54, self.width(), 26), Qt.AlignmentFlag.AlignCenter, "PotPlayer")

        hint_font = QFont("Noto Sans CJK SC", 8.8)
        p.setFont(hint_font)
        p.setPen(QColor(105, 114, 130, 200))
        p.drawText(QRect(16, cy + 82, self.width() - 32, 22), Qt.AlignmentFlag.AlignCenter, self._hint)

        if self._backend_label:
            eng_font = QFont("Liberation Mono", 7.8)
            p.setFont(eng_font)
            p.setPen(QColor(82, 90, 105, 170))
            p.drawText(
                QRect(16, cy + 108, self.width() - 32, 18),
                Qt.AlignmentFlag.AlignCenter,
                f"Engine: {self._backend_label}",
            )
        p.end()


class AudioShowcaseCanvas(QWidget):
    """Sharp-corner (0px) minimalist Hi-Res / Lossless audio showcase overlay with cover art & specs."""

    def __init__(self, accent: str = "#f0b90b", parent=None) -> None:
        super().__init__(parent)
        self._accent = QColor(accent)
        self._cover: Optional[QPixmap] = None
        self._title: str = ""
        self._subtitle: str = ""
        self._tier_label: str = "AUDIO"
        self._is_hires: bool = False
        self._is_lossless: bool = False
        self._spec_pills: list[str] = []
        self._mode_pills: list[str] = []
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)
        self.hide()

    def set_accent(self, color_hex: str) -> None:
        self._accent = QColor(color_hex)
        self.update()

    def set_cover_pixmap(self, pm: Optional[QPixmap]) -> None:
        self._cover = pm if (pm is not None and not pm.isNull()) else None
        self.update()

    def set_metadata(self, title: str, artist: str = "", album: str = "") -> None:
        self._title = title or ""
        parts = [p for p in (artist.strip(), album.strip()) if p]
        self._subtitle = "  ·  ".join(parts)
        self.update()

    def update_from_stats(self, stats: MediaStats, fallback_title: str = "", fallback_artist: str = "", fallback_album: str = "") -> None:
        title = fallback_title or stats.media_title or stats.filename
        artist = fallback_artist or stats.media_artist
        album = fallback_album or stats.media_album
        self._title = title
        parts = [p for p in (artist.strip(), album.strip()) if p]
        self._subtitle = "  ·  ".join(parts)

        self._is_lossless = stats.is_lossless_audio
        self._is_hires = stats.is_hires_audio
        if self._is_hires:
            self._tier_label = "HI-RES LOSSLESS"
        elif self._is_lossless:
            self._tier_label = "LOSSLESS"
        else:
            self._tier_label = "AUDIO"

        pills: list[str] = []
        if stats.audio_codec:
            c = stats.audio_codec.upper()
            if c.startswith("PCM_"):
                c = "PCM"
            elif c.startswith("DSD_"):
                c = "DSD"
            pills.append(c)
        if stats.audio_bit_depth > 0:
            pills.append(f"{stats.audio_bit_depth}-bit")
        if stats.audio_sample_rate > 0:
            pills.append(f"{stats.audio_sample_rate / 1000.0:g} kHz")
        if stats.audio_channels > 0:
            ch_map = {1: "1.0ch", 2: "2.0ch", 6: "5.1ch", 8: "7.1ch"}
            pills.append(ch_map.get(stats.audio_channels, f"{stats.audio_channels}ch"))
        if stats.audio_bitrate > 0:
            pills.append(f"{stats.audio_bitrate / 1000.0:.0f} kbps")
        self._spec_pills = pills

        modes: list[str] = []
        if stats.audio_exclusive:
            modes.append("EXCLUSIVE")
        if stats.audio_passthrough:
            modes.append("S/PDIF PASSTHROUGH")
        self._mode_pills = modes
        self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        p.fillRect(self.rect(), QColor(9, 10, 13))

        w = self.width()
        h = self.height()
        cx = w // 2
        # Reserve lower ~22% so translucent bottom control bar never collides with badges
        usable_h = max(180, int(h * 0.78))
        art_sz = max(116, min(240, int(min(w * 0.32, usable_h * 0.44))))
        art_x = cx - art_sz // 2
        art_y = max(24, int((usable_h - (art_sz + 116)) * 0.48))

        # Sharp 0px outer architectural cover frame
        p.setPen(QPen(QColor(255, 255, 255, 34), 1.0))
        p.setBrush(QColor(17, 19, 24))
        p.drawRect(art_x - 1, art_y - 1, art_sz + 1, art_sz + 1)

        if self._cover is not None and not self._cover.isNull():
            scaled = self._cover.scaled(
                art_sz,
                art_sz,
                Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation,
            )
            sx = max(0, (scaled.width() - art_sz) // 2)
            sy = max(0, (scaled.height() - art_sz) // 2)
            p.drawPixmap(art_x, art_y, scaled, sx, sy, art_sz, art_sz)
        else:
            # Minimalist sharp Hi-Res geometric emblem
            inner = art_sz - 28
            ix = art_x + 14
            iy = art_y + 14
            p.setPen(QPen(QColor(self._accent.red(), self._accent.green(), self._accent.blue(), 90), 1.0))
            p.setBrush(QColor(13, 15, 20))
            p.drawRect(ix, iy, inner, inner)
            pm = pot_logo_pixmap(max(44, min(72, art_sz // 3)))
            p.drawPixmap(cx - pm.width() // 2, art_y + (art_sz - pm.height()) // 2 - 8, pm)
            badge_font = QFont("Liberation Mono", 8.0, QFont.Weight.Bold)
            p.setFont(badge_font)
            p.setPen(self._accent if (self._is_hires or self._is_lossless) else QColor(145, 154, 170))
            p.drawText(QRect(art_x, art_y + art_sz - 34, art_sz, 20), Qt.AlignmentFlag.AlignCenter, self._tier_label)

        # Track title
        title_y = art_y + art_sz + 18
        title_font = QFont("Noto Sans CJK SC", 13, QFont.Weight.DemiBold)
        p.setFont(title_font)
        p.setPen(QColor(238, 242, 248))
        elided_title = p.fontMetrics().elidedText(self._title or "PotPlayer Audio", Qt.TextElideMode.ElideRight, max(120, w - 64))
        p.drawText(QRect(32, title_y, max(120, w - 64), 26), Qt.AlignmentFlag.AlignCenter, elided_title)

        # Artist · Album
        sub_y = title_y + 28
        if self._subtitle:
            sub_font = QFont("Noto Sans CJK SC", 9.4)
            p.setFont(sub_font)
            p.setPen(QColor(148, 158, 176))
            elided_sub = p.fontMetrics().elidedText(self._subtitle, Qt.TextElideMode.ElideRight, max(120, w - 64))
            p.drawText(QRect(32, sub_y, max(120, w - 64), 22), Qt.AlignmentFlag.AlignCenter, elided_sub)
            pill_y = sub_y + 30
        else:
            pill_y = sub_y + 10

        # Sharp 0px Hi-Res / Lossless spec pills row
        pill_font = QFont("Liberation Mono", 8.2, QFont.Weight.Bold)
        p.setFont(pill_font)
        fm = p.fontMetrics()
        chips: list[tuple[str, QColor, QColor, QColor]] = []
        if self._is_hires:
            chips.append((self._tier_label, QColor(240, 185, 11, 36), QColor(240, 185, 11, 180), QColor(248, 206, 70)))
        elif self._is_lossless:
            chips.append((self._tier_label, QColor(56, 189, 248, 30), QColor(56, 189, 248, 160), QColor(125, 211, 252)))
        for spec in self._spec_pills:
            chips.append((spec, QColor(255, 255, 255, 12), QColor(255, 255, 255, 36), QColor(218, 226, 238)))
        for mode in self._mode_pills:
            chips.append((mode, QColor(34, 197, 94, 28), QColor(34, 197, 94, 160), QColor(134, 239, 172)))

        if chips:
            gap = 6
            widths = [fm.horizontalAdvance(text) + 16 for text, _, _, _ in chips]
            total_w = sum(widths) + gap * (len(chips) - 1)
            x = cx - total_w // 2
            for (text, bg, border, fg), cw in zip(chips, widths):
                if x + cw > w - 16:
                    break
                p.setPen(QPen(border, 1.0))
                p.setBrush(bg)
                p.drawRect(x, pill_y, cw, 22)
                p.setPen(fg)
                p.drawText(QRect(x, pill_y, cw, 22), Qt.AlignmentFlag.AlignCenter, text)
                x += cw + gap
        p.end()


class VideoAreaWidget(QWidget):
    """Full-window video viewport with ZERO top chrome and a 20%-height floating bottom control deck."""

    leftClicked = Signal()
    doubleClicked = Signal()
    middleClicked = Signal()
    rightClicked = Signal(QPoint)
    wheelScrolled = Signal(int, Qt.KeyboardModifier)
    filesDropped = Signal(list)
    mouseActivity = Signal(QPoint)
    mouseEntered = Signal()
    mouseLeft = Signal()

    def __init__(
        self,
        video_widget: QWidget,
        accent: str = "#f0b90b",
        max_volume: int = 200,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setAcceptDrops(True)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        self._video_widget = video_widget
        self._video_widget.setParent(self)
        self._video_widget.setMouseTracking(True)

        # Keep video_widget permanently visible in the base layout so QOpenGLWidget
        # initializes its GL/EGL context immediately on window show (never deferred).
        base_lay = QVBoxLayout(self)
        base_lay.setContentsMargins(0, 0, 0, 0)
        base_lay.setSpacing(0)
        base_lay.addWidget(self._video_widget)

        # Overlay idle canvas on top of video_widget when idle (hidden during playback)
        self.idle_canvas = IdleWatermarkCanvas(parent=self)
        self.idle_canvas.setMouseTracking(True)
        self.idle_canvas.show()

        # Overlay lossless/Hi-Res audio showcase when playing audio-only media
        self.audio_canvas = AudioShowcaseCanvas(accent=accent, parent=self)
        self.audio_canvas.setMouseTracking(True)
        self.audio_canvas.hide()

        # Only bottom 20% control bar + action OSD/stats (ZERO top titlebar or top controls!)
        self.bottom_bar = PotControlBar(accent=accent, max_volume=max_volume, parent=self)
        self.osd = PotOsdOverlay(self)
        self.stats_overlay = PotStatsOverlay(self)

        self._video_widget.installEventFilter(self)
        self.idle_canvas.installEventFilter(self)
        self.audio_canvas.installEventFilter(self)
        self.bottom_bar.installEventFilter(self)

        self._single_click_timer = QTimer(self)
        self._single_click_timer.setSingleShot(True)
        self._single_click_timer.setInterval(210)
        self._single_click_timer.timeout.connect(self.leftClicked.emit)

        self._press_pos: Optional[QPoint] = None
        self._last_global_mouse: Optional[QPoint] = None
        self._drag_started = False
        self._drag_moves_window = True

    def set_drag_moves_window(self, enabled: bool) -> None:
        self._drag_moves_window = enabled

    def set_idle(self, idle: bool) -> None:
        self.idle_canvas.setVisible(idle)
        if idle:
            self.audio_canvas.hide()
        self.layout_overlays()

    def set_audio_mode(self, active: bool) -> None:
        self.audio_canvas.setVisible(bool(active) and not self.idle_canvas.isVisible())
        self.layout_overlays()

    def set_hud_visible(self, visible: bool) -> None:
        self.bottom_bar.setVisible(visible)
        self.layout_overlays()

    def is_pointer_over_hud(self) -> bool:
        return self.bottom_bar.isVisible() and self.bottom_bar.underMouse()

    def layout_overlays(self) -> None:
        w = max(1, self.width())
        h = max(1, self.height())

        self.idle_canvas.setGeometry(0, 0, w, h)
        self.audio_canvas.setGeometry(0, 0, w, h)

        # Bottom minimalist control bar: 20% of window height, capped at MAX_BOTTOM_BAR_HEIGHT (152px)
        bar_h = compute_bottom_bar_height(h)
        self.bottom_bar.setGeometry(0, h - bar_h, w, bar_h)
        self.bottom_bar.update_scale_for_height(bar_h)

        self.osd.move(14, 14)
        stats_y = 14 + (self.osd.height() + 6 if self.osd.isVisible() else 0)
        self.stats_overlay.move(14, stats_y)

        if self.audio_canvas.isVisible():
            self.audio_canvas.raise_()
        if self.idle_canvas.isVisible():
            self.idle_canvas.raise_()
        self.bottom_bar.raise_()
        self.osd.raise_()
        self.stats_overlay.raise_()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.layout_overlays()

    def enterEvent(self, event) -> None:
        self.mouseEntered.emit()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self.mouseLeft.emit()
        super().leaveEvent(event)

    def show_osd(self, text: str, duration_ms: int = 1800) -> None:
        self.osd.show_message(text, duration_ms)
        self.layout_overlays()

    def set_stats_visible(self, visible: bool) -> None:
        self.stats_overlay.setVisible(visible)
        self.layout_overlays()

    def eventFilter(self, watched, event) -> bool:
        et = event.type()
        if watched is self.bottom_bar:
            if et == QEvent.Type.MouseMove:
                gpos = event.globalPosition().toPoint()
                if gpos != self._last_global_mouse:
                    self._last_global_mouse = gpos
                    self.mouseActivity.emit(gpos)
            return False

        if watched in (self._video_widget, self.idle_canvas, self.audio_canvas):
            if et == QEvent.Type.MouseMove:
                pt = event.position().toPoint()
                gpos = event.globalPosition().toPoint()
                if gpos != self._last_global_mouse:
                    self._last_global_mouse = gpos
                    self.mouseActivity.emit(pt)
                if (
                    self._press_pos is not None
                    and self._drag_moves_window
                    and not self._drag_started
                    and (pt - self._press_pos).manhattanLength() >= 4
                ):
                    self._single_click_timer.stop()
                    self._drag_started = True
                    win = self.window()
                    if not win.isFullScreen():
                        handle = win.windowHandle()
                        if handle is not None:
                            handle.startSystemMove()
                return False
            if et == QEvent.Type.MouseButtonPress:
                btn = event.button()
                if btn == Qt.MouseButton.LeftButton:
                    self._press_pos = event.position().toPoint()
                    self._drag_started = False
                elif btn == Qt.MouseButton.RightButton:
                    self.rightClicked.emit(event.globalPosition().toPoint())
                    return True
                elif btn == Qt.MouseButton.MiddleButton:
                    self.middleClicked.emit()
                    return True
                return False
            if et == QEvent.Type.MouseButtonRelease:
                if event.button() == Qt.MouseButton.LeftButton:
                    if not self._drag_started:
                        self._single_click_timer.start()
                    self._press_pos = None
                    self._drag_started = False
                return False
            if et == QEvent.Type.MouseButtonDblClick:
                if event.button() == Qt.MouseButton.LeftButton:
                    self._single_click_timer.stop()
                    self._press_pos = None
                    self.doubleClicked.emit()
                    return True
            if et == QEvent.Type.Wheel:
                delta = event.angleDelta().y()
                if delta != 0:
                    self.wheelScrolled.emit(delta, event.modifiers())
                    return True
        return super().eventFilter(watched, event)

    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasUrls() or event.mimeData().hasText():
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event) -> None:
        paths: list[str] = []
        md = event.mimeData()
        if md.hasUrls():
            for url in md.urls():
                if url.isLocalFile():
                    paths.append(url.toLocalFile())
                elif url.scheme() in ("http", "https", "rtsp", "rtmp"):
                    paths.append(url.toString())
        elif md.hasText():
            txt = md.text().strip()
            if txt.startswith(("http://", "https://", "rtsp://", "rtmp://")):
                paths.append(txt)
        if paths:
            self.filesDropped.emit(paths)
            event.acceptProposedAction()
