"""Frameless sharp-corner PotPlayer window shell with guaranteed 4-edge & 4-corner resize and body drag."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QEvent, QObject, QPoint, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QApplication, QFrame, QVBoxLayout, QWidget

RESIZE_MARGIN = 8
CORNER_MARGIN = 14


def compute_resize_edges(x: int, y: int, width: int, height: int) -> Qt.Edge:
    """Compute Qt.Edge bitmask for 4 borders (8px) and 4 corners (14px)."""
    if width <= 0 or height <= 0:
        return Qt.Edge(0)

    # Check 4 corners first with generous 14px grab targets
    in_left_corner = x <= CORNER_MARGIN
    in_right_corner = x >= width - CORNER_MARGIN
    in_top_corner = y <= CORNER_MARGIN
    in_bottom_corner = y >= height - CORNER_MARGIN

    if in_top_corner and in_left_corner:
        return Qt.Edge.TopEdge | Qt.Edge.LeftEdge
    if in_top_corner and in_right_corner:
        return Qt.Edge.TopEdge | Qt.Edge.RightEdge
    if in_bottom_corner and in_left_corner:
        return Qt.Edge.BottomEdge | Qt.Edge.LeftEdge
    if in_bottom_corner and in_right_corner:
        return Qt.Edge.BottomEdge | Qt.Edge.RightEdge

    # Otherwise check the 4 edges (8px band)
    edges = Qt.Edge(0)
    if x <= RESIZE_MARGIN:
        edges |= Qt.Edge.LeftEdge
    elif x >= width - RESIZE_MARGIN:
        edges |= Qt.Edge.RightEdge
    if y <= RESIZE_MARGIN:
        edges |= Qt.Edge.TopEdge
    elif y >= height - RESIZE_MARGIN:
        edges |= Qt.Edge.BottomEdge
    return edges


class _EdgeResizeEventFilter(QObject):
    """App-scoped event filter guaranteeing 4-edge & 4-corner resize works across all child widgets."""

    def __init__(self, target_window: "FramelessPotWindow") -> None:
        super().__init__(target_window)
        self._win = target_window
        self._active_cursor: Optional[Qt.CursorShape] = None

    def clear_cursor(self) -> None:
        if self._active_cursor is not None:
            self._active_cursor = None
            QApplication.restoreOverrideCursor()

    def _set_edge_cursor(self, edges: Qt.Edge) -> None:
        if edges in (Qt.Edge.LeftEdge | Qt.Edge.TopEdge, Qt.Edge.RightEdge | Qt.Edge.BottomEdge):
            shape: Optional[Qt.CursorShape] = Qt.CursorShape.SizeFDiagCursor
        elif edges in (Qt.Edge.RightEdge | Qt.Edge.TopEdge, Qt.Edge.LeftEdge | Qt.Edge.BottomEdge):
            shape = Qt.CursorShape.SizeBDiagCursor
        elif edges in (Qt.Edge.LeftEdge, Qt.Edge.RightEdge):
            shape = Qt.CursorShape.SizeHorCursor
        elif edges in (Qt.Edge.TopEdge, Qt.Edge.BottomEdge):
            shape = Qt.CursorShape.SizeVerCursor
        else:
            shape = None

        if shape is None:
            self.clear_cursor()
            return
        if self._active_cursor is None:
            QApplication.setOverrideCursor(shape)
            self._active_cursor = shape
        elif self._active_cursor != shape:
            QApplication.changeOverrideCursor(shape)
            self._active_cursor = shape

    def eventFilter(self, watched, event) -> bool:
        if not isinstance(watched, QWidget) or watched.window() is not self._win:
            return False

        et = event.type()
        if et in (QEvent.Type.WindowDeactivate, QEvent.Type.Hide):
            self.clear_cursor()
            return False
        if et == QEvent.Type.Leave and watched is self._win:
            self.clear_cursor()
            return False

        if self._win.isMaximized() or self._win.isFullScreen():
            self.clear_cursor()
            return False

        if et == QEvent.Type.MouseMove:
            # Do not override cursor while actively dragging a button/slider
            if event.buttons() == Qt.MouseButton.NoButton:
                pos = self._win.mapFromGlobal(event.globalPosition().toPoint())
                edges = compute_resize_edges(pos.x(), pos.y(), self._win.width(), self._win.height())
                self._set_edge_cursor(edges)
            return False

        if et == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
            pos = self._win.mapFromGlobal(event.globalPosition().toPoint())
            edges = compute_resize_edges(pos.x(), pos.y(), self._win.width(), self._win.height())
            if edges:
                self.clear_cursor()
                handle = self._win.windowHandle()
                if handle is not None:
                    handle.startSystemResize(edges)
                    return True
            return False

        if et == QEvent.Type.MouseButtonRelease:
            pos = self._win.mapFromGlobal(event.globalPosition().toPoint())
            edges = compute_resize_edges(pos.x(), pos.y(), self._win.width(), self._win.height())
            self._set_edge_cursor(edges)
            return False

        return False


class FramelessPotWindow(QWidget):
    """Full-window immersive frameless sharp-corner window with 4-edge & 4-corner resize."""

    def __init__(self) -> None:
        super().__init__()
        self._window_active: bool = True
        self._is_fullscreen: bool = False
        self._is_mini: bool = False
        self._borderless_frame: bool = False

        self.setWindowFlags(
            Qt.WindowType.Window
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowSystemMenuHint
            | Qt.WindowType.WindowMinMaxButtonsHint
        )
        self.setMouseTracking(True)

        self._outer_layout = QVBoxLayout(self)
        self._outer_layout.setContentsMargins(1, 1, 1, 1)
        self._outer_layout.setSpacing(0)

        self.client_frame = QFrame(self)
        self.client_frame.setObjectName("PotClientFrame")
        self.client_layout = QVBoxLayout(self.client_frame)
        self.client_layout.setContentsMargins(0, 0, 0, 0)
        self.client_layout.setSpacing(0)
        self._outer_layout.addWidget(self.client_frame, 1)

        self._edge_filter = _EdgeResizeEventFilter(self)
        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self._edge_filter)

    def set_borderless_frame(self, borderless: bool) -> None:
        self._borderless_frame = bool(borderless)
        self._sync_frame_margins()
        self.update()

    def _sync_frame_margins(self) -> None:
        if self._is_fullscreen or self.isMaximized() or self._is_mini or self._borderless_frame:
            self._outer_layout.setContentsMargins(0, 0, 0, 0)
        else:
            self._outer_layout.setContentsMargins(1, 1, 1, 1)

    def toggle_maximize_restore(self) -> None:
        if self._is_fullscreen:
            return
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()

    def changeEvent(self, event) -> None:
        etype = event.type()
        if etype == QEvent.Type.WindowStateChange:
            self._is_fullscreen = self.isFullScreen()
            self._sync_frame_margins()
            self.update()
        elif etype in (QEvent.Type.ActivationChange, QEvent.Type.WindowActivate, QEvent.Type.WindowDeactivate):
            self._window_active = self.isActiveWindow()
            self.update()
        super().changeEvent(event)

    def closeEvent(self, event) -> None:
        self._edge_filter.clear_cursor()
        app = QApplication.instance()
        if app is not None:
            app.removeEventFilter(self._edge_filter)
        super().closeEvent(event)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(8, 9, 11))
        if not (self._is_fullscreen or self.isMaximized() or self._is_mini or self._borderless_frame):
            border_col = QColor(42, 46, 56) if self._window_active else QColor(26, 29, 36)
            painter.setPen(QPen(border_col, 1.0))
            painter.drawRect(0, 0, self.width() - 1, self.height() - 1)
        painter.end()
