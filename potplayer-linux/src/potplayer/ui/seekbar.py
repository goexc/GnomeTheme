"""Sharp-corner PotPlayer precision seekbar with chapters, A-B loop, bookmarks & live hover preview."""

from __future__ import annotations

import os
from typing import Optional

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import QFrame, QLabel, QVBoxLayout, QWidget

from ..core.media_types import BookmarkItem, ChapterInfo, format_timecode


def is_wayland_platform() -> bool:
    """Return True when Qt is running on a Wayland display server (where global popup move() is rejected)."""
    try:
        pname = (QGuiApplication.platformName() or "").lower()
        if pname:
            return "wayland" in pname
    except Exception:
        pass
    if os.environ.get("XDG_SESSION_TYPE", "").lower() == "wayland":
        return True
    return bool(os.environ.get("WAYLAND_DISPLAY"))


class SeekPreviewPopup(QFrame):
    """Sharp-corner PotPlayer hover preview card (Wayland-safe docked overlay with X11 floating fallback)."""

    def __init__(self, parent=None, docked: Optional[bool] = None) -> None:
        use_docked = is_wayland_platform() if docked is None else bool(docked)
        self._docked_overlay = use_docked and (parent is not None)
        if self._docked_overlay:
            super().__init__(parent)
            self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            self.hide()
        else:
            super().__init__(parent, Qt.WindowType.ToolTip | Qt.WindowType.FramelessWindowHint)
            self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setStyleSheet(
            """
            QFrame {
                background-color: #111318;
                border: 1px solid #3c4250;
                border-radius: 0px;
            }
            QLabel#PreviewTime {
                color: #f0b90b;
                font-family: "Liberation Mono", "DejaVu Sans Mono", monospace;
                font-size: 8.8pt;
                font-weight: 700;
                background: transparent;
                border: none;
            }
            QLabel#PreviewChapter {
                color: #cfd6e4;
                font-size: 8pt;
                background: transparent;
                border: none;
            }
            """
        )
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(3)

        self.thumb_label = QLabel()
        self.thumb_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.thumb_label.setStyleSheet("background: #08090c; border: 1px solid #262a33;")
        self.thumb_label.hide()
        layout.addWidget(self.thumb_label)

        self.time_label = QLabel("00:00:00")
        self.time_label.setObjectName("PreviewTime")
        self.time_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.time_label)

        self.chapter_label = QLabel("")
        self.chapter_label.setObjectName("PreviewChapter")
        self.chapter_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.chapter_label.hide()
        layout.addWidget(self.chapter_label)

    def set_preview(self, time_sec: float, chapter: str = "", pixmap: Optional[QPixmap] = None) -> None:
        self.time_label.setText(format_timecode(time_sec))
        if chapter:
            self.chapter_label.setText(chapter[:36])
            self.chapter_label.show()
        else:
            self.chapter_label.hide()

        if pixmap is not None and not pixmap.isNull():
            self.thumb_label.setPixmap(pixmap)
            self.thumb_label.setFixedSize(pixmap.size())
            self.thumb_label.show()
        else:
            self.thumb_label.hide()
        self.adjustSize()

    @property
    def is_docked_overlay(self) -> bool:
        return self._docked_overlay

    def position_for_anchor(self, container: QWidget, global_pt: QPoint, margin: int = 8) -> QPoint:
        """Position preview safely inside container (parent-local on Wayland, global popup on X11)."""
        w = max(1, self.width())
        h = max(1, self.height())
        if self._docked_overlay:
            local_pt = container.mapFromGlobal(global_pt)
            x = local_pt.x() - w // 2
            y = local_pt.y() - h - margin
            x = max(4, min(x, max(4, container.width() - w - 4)))
            y = max(4, min(y, max(4, container.height() - h - 4)))
            self.move(x, y)
            self.raise_()
            return QPoint(x, y)

        x = global_pt.x() - w // 2
        y = global_pt.y() - h - margin
        win_left = container.mapToGlobal(QPoint(4, 0)).x()
        win_right = container.mapToGlobal(QPoint(container.width() - 4, 0)).x()
        x = max(win_left, min(x, win_right - w))
        self.move(x, y)
        return QPoint(x, y)


class PotSeekBar(QWidget):
    """Full-width sharp-corner PotPlayer seekbar with chapters, A-B loop, bookmarks & hover preview."""

    seekRequested = Signal(float)
    hoverTimeChanged = Signal(float, QPoint)
    hoverLeft = Signal()

    def __init__(self, accent: str = "#f0b90b", parent=None) -> None:
        super().__init__(parent)
        self.setFixedHeight(16)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        self._accent = QColor(accent)
        self._duration: float = 0.0
        self._position: float = 0.0
        self._hover_ratio: Optional[float] = None
        self._dragging: bool = False
        self._chapters: list[ChapterInfo] = []
        self._bookmarks: list[BookmarkItem] = []
        self._ab_a: Optional[float] = None
        self._ab_b: Optional[float] = None

    def set_accent(self, color_hex: str) -> None:
        self._accent = QColor(color_hex)
        self.update()

    def set_duration(self, duration: float) -> None:
        self._duration = max(0.0, float(duration))
        self.update()

    def set_position(self, position: float) -> None:
        if not self._dragging:
            self._position = max(0.0, float(position))
            self.update()

    def set_chapters(self, chapters: list[ChapterInfo]) -> None:
        self._chapters = list(chapters)
        self.update()

    def set_bookmarks(self, bookmarks: list[BookmarkItem]) -> None:
        self._bookmarks = list(bookmarks)
        self.update()

    def set_ab_loop(self, point_a: Optional[float], point_b: Optional[float]) -> None:
        self._ab_a = point_a
        self._ab_b = point_b
        self.update()

    def chapter_at(self, sec: float) -> str:
        found = ""
        for ch in self._chapters:
            if ch.start_time <= sec:
                found = ch.title
            else:
                break
        return found

    def _x_to_time(self, x: float) -> float:
        if self._duration <= 0:
            return 0.0
        usable = max(1.0, float(self.width()))
        ratio = max(0.0, min(1.0, x / usable))
        return ratio * self._duration

    def _time_to_x(self, sec: float) -> float:
        usable = max(1.0, float(self.width()))
        if self._duration <= 0:
            return 0.0
        ratio = max(0.0, min(1.0, sec / self._duration))
        return ratio * usable

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._duration > 0:
            self._dragging = True
            t = self._x_to_time(event.position().x())
            self._position = t
            self.seekRequested.emit(t)
            self.update()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        x = event.position().x()
        usable = max(1.0, float(self.width()))
        self._hover_ratio = max(0.0, min(1.0, x / usable))
        if self._duration > 0:
            t = self._hover_ratio * self._duration
            if self._dragging:
                self._position = t
                self.seekRequested.emit(t)
            global_pt = self.mapToGlobal(QPoint(int(x), 0))
            self.hoverTimeChanged.emit(t, global_pt)
        self.update()
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._dragging:
            self._dragging = False
            if self._duration > 0:
                t = self._x_to_time(event.position().x())
                self._position = t
                self.seekRequested.emit(t)
            self.update()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def leaveEvent(self, event) -> None:
        self._hover_ratio = None
        self.hoverLeft.emit()
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        w = float(self.width())
        h = float(self.height())
        hovered = self._hover_ratio is not None or self._dragging
        track_h = 5.0 if hovered else 3.0
        cy = h * 0.5
        track_rect = QRectF(0.0, cy - track_h * 0.5, w, track_h)

        # Sharp 0px rectangular groove (crisp over translucent video)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 76))
        p.drawRect(track_rect)

        # Hover preview fill
        if self._hover_ratio is not None and self._duration > 0:
            hx = self._hover_ratio * w
            p.setBrush(QColor(255, 255, 255, 52))
            p.drawRect(QRectF(0.0, track_rect.top(), hx, track_h))

        # Sharp gold active progress fill
        if self._duration > 0 and self._position > 0:
            px = self._time_to_x(self._position)
            p.setBrush(self._accent)
            p.drawRect(QRectF(0.0, track_rect.top(), px, track_h))

        # A-B loop segment
        if self._duration > 0 and self._ab_a is not None:
            ax = self._time_to_x(self._ab_a)
            if self._ab_b is not None and self._ab_b > self._ab_a:
                bx = self._time_to_x(self._ab_b)
                p.setBrush(QColor(56, 189, 248, 185))
                p.drawRect(QRectF(ax, track_rect.top() - 1.0, max(2.0, bx - ax), track_h + 2.0))
                p.setPen(QPen(QColor(125, 211, 252), 2.0))
                p.drawLine(QPointF(bx, cy - 6.0), QPointF(bx, cy + 6.0))
            p.setPen(QPen(QColor(125, 211, 252), 2.0))
            p.drawLine(QPointF(ax, cy - 6.0), QPointF(ax, cy + 6.0))

        # Chapter tick notches
        if self._duration > 0 and self._chapters:
            p.setPen(QPen(QColor(240, 244, 252, 170), 1.2))
            for ch in self._chapters:
                if ch.start_time <= 0.5:
                    continue
                cx_pos = self._time_to_x(ch.start_time)
                p.drawLine(QPointF(cx_pos, cy - 4.5), QPointF(cx_pos, cy + 4.5))

        # Bookmark markers
        if self._duration > 0 and self._bookmarks:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(74, 222, 128))
            for bm in self._bookmarks:
                bx = self._time_to_x(bm.time_sec)
                dia = QPolygonF(
                    [
                        QPointF(bx, cy - 6.0),
                        QPointF(bx + 3.0, cy - 3.0),
                        QPointF(bx, cy),
                        QPointF(bx - 3.0, cy - 3.0),
                    ]
                )
                p.drawPolygon(dia)

        # Sharp vertical bar thumb knob on hover/drag
        if self._duration > 0 and hovered:
            kx = self._time_to_x(self._position)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 255, 255) if not self._dragging else self._accent)
            p.drawRect(QRectF(kx - 2.0, cy - 6.0, 4.0, 12.0))

        p.end()
