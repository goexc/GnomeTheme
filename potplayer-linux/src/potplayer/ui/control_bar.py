"""Minimalist 20%-height floating bottom control bar with sharp 3-zone cinema layout."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import QFrame, QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from ..core.constants import REPEAT_ALL, REPEAT_ONE, REPEAT_SEQUENTIAL, REPEAT_SHUFFLE
from ..core.media_types import format_timecode
from .icons import glyph_icon
from .seekbar import PotSeekBar


class PotVolumeSlider(QWidget):
    """Sharp-corner PotPlayer volume bar (0–200% with 100% unity mark, +50% enlarged)."""

    volumeChanged = Signal(int)

    def __init__(self, max_volume: int = 200, accent: str = "#f0b90b", parent=None) -> None:
        super().__init__(parent)
        self.setFixedSize(126, 36)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._max_vol = max(100, max_volume)
        self._vol = 85
        self._muted = False
        self._accent = QColor(accent)
        self._dragging = False

    def set_max_volume(self, max_vol: int) -> None:
        self._max_vol = max(100, int(max_vol))
        self._vol = min(self._vol, self._max_vol)
        self.update()

    def set_volume(self, vol: int, muted: bool = False) -> None:
        self._vol = max(0, min(self._max_vol, int(vol)))
        self._muted = muted
        self.setToolTip(f"{self._vol}%{' (Muted)' if muted else ''}")
        self.update()

    def set_accent(self, color_hex: str) -> None:
        self._accent = QColor(color_hex)
        self.update()

    def _x_to_vol(self, x: float) -> int:
        pad = 6.0
        usable = max(1.0, self.width() - 2 * pad)
        ratio = max(0.0, min(1.0, (x - pad) / usable))
        return int(round(ratio * self._max_vol))

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            v = self._x_to_vol(event.position().x())
            self.set_volume(v, False)
            self.volumeChanged.emit(v)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._dragging:
            v = self._x_to_vol(event.position().x())
            self.set_volume(v, False)
            self.volumeChanged.emit(v)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = False
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def wheelEvent(self, event) -> None:
        delta = 5 if event.angleDelta().y() > 0 else -5
        v = max(0, min(self._max_vol, self._vol + delta))
        self.set_volume(v, False)
        self.volumeChanged.emit(v)
        event.accept()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        pad = 6.0
        w = float(self.width())
        cy = self.height() * 0.5
        track_w = w - 2 * pad

        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 42))
        p.drawRect(QRectF(pad, cy - 2.25, track_w, 4.5))

        # 100% unity marker
        if self._max_vol > 100:
            x100 = pad + (100.0 / self._max_vol) * track_w
            p.setPen(QPen(QColor(255, 255, 255, 130), 1.5))
            p.drawLine(QPointF(x100, cy - 7.5), QPointF(x100, cy + 7.5))

        ratio = self._vol / float(self._max_vol)
        fill_w = ratio * track_w
        if fill_w > 0.5:
            p.setPen(Qt.PenStyle.NoPen)
            if self._muted:
                p.setBrush(QColor(115, 122, 134))
            elif self._vol > 100:
                grad = QLinearGradient(pad, 0, pad + fill_w, 0)
                split = min(1.0, 100.0 / float(self._vol))
                grad.setColorAt(0.0, self._accent)
                grad.setColorAt(split, self._accent)
                grad.setColorAt(1.0, QColor(248, 113, 113))
                p.setBrush(grad)
            else:
                p.setBrush(self._accent)
            p.drawRect(QRectF(pad, cy - 2.25, fill_w, 4.5))

        # Sharp vertical slider bar
        kx = pad + fill_w
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(245, 248, 255) if not self._muted else QColor(140, 146, 158))
        p.drawRect(QRectF(kx - 3.0, cy - 8.0, 6.0, 16.0))
        p.end()


class PotControlBar(QFrame):
    """Immersive 20%-height floating bottom bar:
    - Top: full-width sharp seekbar + timecode
    - Left zone: Fullscreen, Screenshot, Record, Settings (F5), Control Panel (F7)
    - Center zone (strictly centered): Loop, Shuffle, Prev, ENLARGED Play/Pause, Next, Volume
    - Right zone: Minimize, Maximize/Restore, Close
    """

    # Left zone
    fullscreenClicked = Signal()
    screenshotClicked = Signal()
    recordClicked = Signal()
    preferencesClicked = Signal()
    controlPanelClicked = Signal()

    # Center zone
    loopClicked = Signal()
    shuffleClicked = Signal()
    prevClicked = Signal()
    playPauseClicked = Signal()
    nextClicked = Signal()
    muteClicked = Signal()
    volumeChanged = Signal(int)

    # Right zone
    minimizeClicked = Signal()
    maximizeClicked = Signal()
    closeClicked = Signal()

    # Misc
    timeDisplayToggled = Signal()

    def __init__(self, accent: str = "#f0b90b", max_volume: int = 200, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("PotControlDeck")
        self.setAutoFillBackground(False)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setMouseTracking(True)

        self._accent = accent
        self._pos = 0.0
        self._dur = 0.0
        self._show_remaining = False
        self._playing = False
        self._fullscreen = False
        self._maximized = False
        self._recording = False
        self._repeat_mode = REPEAT_SEQUENTIAL
        self._last_layout_dims: tuple[int, int] = (0, 0)

        self._root_lay = QVBoxLayout(self)
        self._root_lay.setContentsMargins(14, 8, 14, 10)
        self._root_lay.setSpacing(4)

        # Tier 1: Full-width sharp precision seekbar + crisp timecode readout
        self.seekbar = PotSeekBar(accent=accent, parent=self)
        self._root_lay.addWidget(self.seekbar)

        time_row = QHBoxLayout()
        time_row.setContentsMargins(0, 0, 0, 0)
        time_row.setSpacing(6)
        self.time_btn = QPushButton("00:00:00 / 00:00:00")
        self.time_btn.setObjectName("PotTimeLabel")
        self.time_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.time_btn.clicked.connect(self._toggle_time_mode)
        time_row.addWidget(self.time_btn, 0, Qt.AlignmentFlag.AlignLeft)
        time_row.addStretch(1)
        self._root_lay.addLayout(time_row)

        # Tier 2: Centered 3-zone minimalist icon row (+50% non-Play controls)
        self._zones_lay = QHBoxLayout()
        self._zones_lay.setContentsMargins(0, 0, 0, 0)
        self._zones_lay.setSpacing(6)

        # --- LEFT ZONE: Fullscreen, Screenshot, Record, Settings, Control Panel ---
        self._left_wrap = QWidget()
        self._left_wrap.setStyleSheet("background: transparent;")
        self._left_lay = QHBoxLayout(self._left_wrap)
        self._left_lay.setContentsMargins(0, 0, 0, 0)
        self._left_lay.setSpacing(3)

        self.fs_btn = self._make_hud_btn("fullscreen", size=26)
        self.shot_btn = self._make_hud_btn("screenshot", size=26)
        self.rec_btn = self._make_hud_btn("record", size=26, obj_name="PotRecordBtn")
        self.pref_btn = self._make_hud_btn("settings", size=26)
        self.cp_btn = self._make_hud_btn("control_panel", size=26, checkable=True)

        self.fs_btn.clicked.connect(self.fullscreenClicked)
        self.shot_btn.clicked.connect(self.screenshotClicked)
        self.rec_btn.clicked.connect(self.recordClicked)
        self.pref_btn.clicked.connect(self.preferencesClicked)
        self.cp_btn.clicked.connect(self.controlPanelClicked)

        for b in (self.fs_btn, self.shot_btn, self.rec_btn, self.pref_btn, self.cp_btn):
            self._left_lay.addWidget(b, 0, Qt.AlignmentFlag.AlignVCenter)

        # --- CENTER ZONE: Loop, Shuffle, Prev, Enlarged Play, Next, Volume ---
        center_wrap = QWidget()
        center_wrap.setStyleSheet("background: transparent;")
        self._center_lay = QHBoxLayout(center_wrap)
        self._center_lay.setContentsMargins(0, 0, 0, 0)
        self._center_lay.setSpacing(5)

        self.loop_btn = self._make_hud_btn("loop_off", size=26, checkable=True)
        self.shuffle_btn = self._make_hud_btn("shuffle", size=26, checkable=True)
        self.prev_btn = self._make_hud_btn("prev", size=27)

        self.play_btn = QPushButton()
        self.play_btn.setObjectName("PotHeroPlayBtn")
        self.play_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.play_btn.setFixedSize(62, 62)
        self.play_btn.setIconSize(QSize(28, 28))
        self.play_btn.setIcon(glyph_icon("play", "#f2f5fa", 28))

        self.next_btn = self._make_hud_btn("next", size=27)
        self.mute_btn = self._make_hud_btn("vol_high", size=26)
        self.vol_slider = PotVolumeSlider(max_volume=max_volume, accent=accent, parent=self)

        self.loop_btn.clicked.connect(self.loopClicked)
        self.shuffle_btn.clicked.connect(self.shuffleClicked)
        self.prev_btn.clicked.connect(self.prevClicked)
        self.play_btn.clicked.connect(self.playPauseClicked)
        self.next_btn.clicked.connect(self.nextClicked)
        self.mute_btn.clicked.connect(self.muteClicked)
        self.vol_slider.volumeChanged.connect(self.volumeChanged)

        for w in (
            self.loop_btn,
            self.shuffle_btn,
            self.prev_btn,
            self.play_btn,
            self.next_btn,
            self.mute_btn,
            self.vol_slider,
        ):
            self._center_lay.addWidget(w, 0, Qt.AlignmentFlag.AlignVCenter)

        # --- RIGHT ZONE: Minimize, Maximize/Restore, Close ---
        self._right_wrap = QWidget()
        self._right_wrap.setStyleSheet("background: transparent;")
        self._right_lay = QHBoxLayout(self._right_wrap)
        self._right_lay.setContentsMargins(0, 0, 0, 0)
        self._right_lay.setSpacing(3)
        self._right_lay.addStretch(1)

        self.min_btn = self._make_win_btn("win_min", size=23)
        self.max_btn = self._make_win_btn("win_max", size=23)
        self.close_btn = QPushButton()
        self.close_btn.setObjectName("PotWinCloseBtn")
        self.close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_btn.setFixedSize(57, 54)
        self.close_btn.setIconSize(QSize(23, 23))
        self.close_btn.setIcon(glyph_icon("win_close", "#d8dfe9", 23))

        self.min_btn.clicked.connect(self.minimizeClicked)
        self.max_btn.clicked.connect(self.maximizeClicked)
        self.close_btn.clicked.connect(self.closeClicked)

        for b in (self.min_btn, self.max_btn, self.close_btn):
            self._right_lay.addWidget(b, 0, Qt.AlignmentFlag.AlignVCenter)

        self._hud_btns_26 = (
            self.fs_btn,
            self.shot_btn,
            self.rec_btn,
            self.pref_btn,
            self.cp_btn,
            self.loop_btn,
            self.shuffle_btn,
            self.mute_btn,
        )
        self._hud_btns_27 = (self.prev_btn, self.next_btn)
        self._win_btns = (self.min_btn, self.max_btn)

        self._zones_lay.addWidget(self._left_wrap, 0)
        self._zones_lay.addStretch(1)
        self._zones_lay.addWidget(center_wrap, 0)
        self._zones_lay.addStretch(1)
        self._zones_lay.addWidget(self._right_wrap, 0)
        self._root_lay.addLayout(self._zones_lay, 1)

    def _make_hud_btn(self, glyph: str, size: int = 17, obj_name: str = "", checkable: bool = False) -> QPushButton:
        btn = QPushButton()
        if obj_name:
            btn.setObjectName(obj_name)
        btn.setProperty("class", "pot-hud-btn")
        btn.setCheckable(checkable)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setFixedSize(54, 54)
        btn.setIconSize(QSize(size, size))
        btn.setIcon(glyph_icon(glyph, "#d5dce6", size))
        return btn

    def _make_win_btn(self, glyph: str, size: int = 15) -> QPushButton:
        btn = QPushButton()
        btn.setProperty("class", "pot-win-ctrl")
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setFixedSize(54, 54)
        btn.setIconSize(QSize(size, size))
        btn.setIcon(glyph_icon(glyph, "#d5dce6", size))
        return btn

    def update_scale_for_height(self, bar_height: int) -> None:
        """Keep full +50% enlarged controls at normal widths and scale cleanly for narrow portrait/4:3 videos."""
        bar_w = max(240, self.width())
        dims = (bar_w, bar_height)
        if dims == self._last_layout_dims:
            return
        self._last_layout_dims = dims
        show_vol_slider = bar_w >= 500
        self.vol_slider.setVisible(show_vol_slider)

        if bar_w >= 990:
            scale = 1.0
        else:
            ref_w = 960.0 if show_vol_slider else 828.0
            pad_reserve = 24.0 if show_vol_slider else 16.0
            scale = max(0.34, min(1.0, (bar_w - pad_reserve) / ref_w))

        # Respect vertical budget too when bar_height shrinks on very short ultrawide videos
        max_row_h = max(24, bar_height - 46)
        btn_sz = min(max_row_h, max(18, int(round(54 * scale))))
        close_w = max(btn_sz, int(round(57 * scale)))
        hero_base = max(60, min(68, int(round(bar_height * 0.46))))
        hero_sz = min(max_row_h, max(btn_sz + 4, int(round(hero_base * scale))))

        icon_26 = max(11, int(round(26 * scale)))
        icon_27 = max(12, int(round(27 * scale)))
        icon_23 = max(10, int(round(23 * scale)))
        hero_icon = max(14, min(32, int(round(hero_sz * 0.47))))

        pad_x = max(6, int(round(14 * scale)))
        pad_top = max(4, int(round(8 * scale)))
        pad_bot = max(4, int(round(10 * scale)))
        self._root_lay.setContentsMargins(pad_x, pad_top, pad_x, pad_bot)
        self._root_lay.setSpacing(max(2, int(round(4 * scale))))
        self._zones_lay.setSpacing(max(2, int(round(6 * scale))))
        self._left_lay.setSpacing(max(1, int(round(3 * scale))))
        self._center_lay.setSpacing(max(1, int(round(5 * scale))))
        self._right_lay.setSpacing(max(1, int(round(3 * scale))))

        for b in self._hud_btns_26:
            b.setFixedSize(btn_sz, btn_sz)
            b.setIconSize(QSize(icon_26, icon_26))
        for b in self._hud_btns_27:
            b.setFixedSize(btn_sz, btn_sz)
            b.setIconSize(QSize(icon_27, icon_27))
        for b in self._win_btns:
            b.setFixedSize(btn_sz, btn_sz)
            b.setIconSize(QSize(icon_23, icon_23))
        self.close_btn.setFixedSize(close_w, btn_sz)
        self.close_btn.setIconSize(QSize(icon_23, icon_23))

        self.play_btn.setFixedSize(hero_sz, hero_sz)
        self.play_btn.setIconSize(QSize(hero_icon, hero_icon))
        self.set_playing(self._playing)

        if show_vol_slider:
            vol_w = max(44, int(round(126 * scale)))
            vol_h = max(20, int(round(36 * scale)))
            self.vol_slider.setFixedSize(vol_w, vol_h)

        # Keep Center cluster dead-center whenever window width comfortably fits symmetrical side wings
        left_w = self._left_wrap.sizeHint().width()
        self._right_wrap.setMinimumWidth(left_w if bar_w >= 1110 else 0)

    def _toggle_time_mode(self) -> None:
        self._show_remaining = not self._show_remaining
        self._refresh_time_label()
        self.timeDisplayToggled.emit()

    def set_show_remaining(self, remaining: bool) -> None:
        self._show_remaining = remaining
        self._refresh_time_label()

    def set_time(self, pos: float, dur: float) -> None:
        self._pos = max(0.0, pos)
        self._dur = max(0.0, dur)
        self.seekbar.set_duration(self._dur)
        self.seekbar.set_position(self._pos)
        self._refresh_time_label()

    def _refresh_time_label(self) -> None:
        if self._show_remaining and self._dur > 0:
            rem = max(0.0, self._dur - self._pos)
            self.time_btn.setText(f"{format_timecode(self._pos)} / -{format_timecode(rem)}")
        else:
            self.time_btn.setText(f"{format_timecode(self._pos)} / {format_timecode(self._dur)}")

    def set_playing(self, playing: bool) -> None:
        self._playing = playing
        glyph = "pause" if playing else "play"
        color = self._accent if playing else "#f4f7fc"
        px = max(24, self.play_btn.iconSize().width())
        self.play_btn.setIcon(glyph_icon(glyph, color, px))

    def set_volume_state(self, volume: int, muted: bool) -> None:
        self.vol_slider.set_volume(volume, muted)
        if muted or volume == 0:
            g = "vol_mute"
        elif volume < 50:
            g = "vol_low"
        else:
            g = "vol_high"
        self.mute_btn.setIcon(glyph_icon(g, "#d5dce6", 26))

    def set_repeat_mode(self, mode: str) -> None:
        self._repeat_mode = mode
        if mode == REPEAT_ONE:
            self.loop_btn.setChecked(True)
            self.loop_btn.setIcon(glyph_icon("repeat_one", self._accent, 26))
            self.shuffle_btn.setChecked(False)
            self.shuffle_btn.setIcon(glyph_icon("shuffle", "#aeb7c6", 26))
        elif mode == REPEAT_ALL:
            self.loop_btn.setChecked(True)
            self.loop_btn.setIcon(glyph_icon("repeat_all", self._accent, 26))
            self.shuffle_btn.setChecked(False)
            self.shuffle_btn.setIcon(glyph_icon("shuffle", "#aeb7c6", 26))
        elif mode == REPEAT_SHUFFLE:
            self.loop_btn.setChecked(False)
            self.loop_btn.setIcon(glyph_icon("loop_off", "#aeb7c6", 26))
            self.shuffle_btn.setChecked(True)
            self.shuffle_btn.setIcon(glyph_icon("shuffle", self._accent, 26))
        else:
            self.loop_btn.setChecked(False)
            self.loop_btn.setIcon(glyph_icon("loop_off", "#aeb7c6", 26))
            self.shuffle_btn.setChecked(False)
            self.shuffle_btn.setIcon(glyph_icon("shuffle", "#aeb7c6", 26))

    def set_recording(self, active: bool) -> None:
        self._recording = active
        self.rec_btn.setProperty("recording", "true" if active else "false")
        self.rec_btn.setIcon(glyph_icon("record_active" if active else "record", "#d5dce6", 26))
        self.rec_btn.style().unpolish(self.rec_btn)
        self.rec_btn.style().polish(self.rec_btn)
        self.rec_btn.update()

    def set_fullscreen_icon(self, is_fs: bool) -> None:
        self._fullscreen = is_fs
        self.fs_btn.setIcon(glyph_icon("fullscreen_exit" if is_fs else "fullscreen", "#d5dce6", 26))

    def set_maximized_icon(self, maximized: bool) -> None:
        self._maximized = maximized
        self.max_btn.setIcon(glyph_icon("win_restore" if maximized else "win_max", "#d5dce6", 23))

    def set_accent(self, color_hex: str) -> None:
        self._accent = color_hex
        self.seekbar.set_accent(color_hex)
        self.vol_slider.set_accent(color_hex)
        self.set_playing(self._playing)
        self.set_repeat_mode(self._repeat_mode)

    def apply_tooltips(self, tr) -> None:
        self.fs_btn.setToolTip(tr.t("tip.fullscreen"))
        self.shot_btn.setToolTip(f"{tr.t('menu.capture_source')} (Ctrl+E)")
        self.rec_btn.setToolTip("录屏 / 停止录屏 (Record)" if tr.lang.startswith("zh") else "Record / Stop Recording")
        self.pref_btn.setToolTip(f"{tr.t('menu.preferences')} (F5)")
        self.cp_btn.setToolTip(tr.t("tip.control_panel"))
        self.loop_btn.setToolTip("循环播放开关 (列表循环 / 单曲循环 / 关闭)" if tr.lang.startswith("zh") else "Toggle Loop (Repeat All / Repeat One / Off)")
        self.shuffle_btn.setToolTip("随机播放开关" if tr.lang.startswith("zh") else "Toggle Shuffle Playback")
        self.prev_btn.setToolTip(tr.t("tip.prev"))
        self.play_btn.setToolTip(tr.t("tip.play_pause"))
        self.next_btn.setToolTip(tr.t("tip.next"))
        self.mute_btn.setToolTip(tr.t("tip.mute"))
        self.vol_slider.setToolTip(tr.t("tip.volume"))
        self.min_btn.setToolTip(tr.t("tip.minimize"))
        self.max_btn.setToolTip(tr.t("tip.maximize"))
        self.close_btn.setToolTip(tr.t("tip.close"))
        self.time_btn.setToolTip(tr.t("tip.timecode"))

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self.height() > 0:
            self.update_scale_for_height(self.height())

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            win = self.window()
            if not win.isFullScreen():
                handle = win.windowHandle()
                if handle is not None:
                    handle.startSystemMove()
            event.accept()
            return
        super().mousePressEvent(event)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        grad = QLinearGradient(0, 0, 0, self.height())
        grad.setColorAt(0.0, QColor(10, 12, 16, 86))
        grad.setColorAt(0.35, QColor(10, 12, 16, 126))
        grad.setColorAt(1.0, QColor(8, 10, 14, 154))
        p.fillRect(self.rect(), grad)
        # Razor-sharp subtle translucent top 1px hairline
        p.setPen(QPen(QColor(255, 255, 255, 42), 1.0))
        p.drawLine(0, 0, self.width(), 0)
        p.end()
