"""Authentic PotPlayer OSD notifications & Tab real-time technical playback telemetry HUD."""

from __future__ import annotations

import datetime

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QWidget

from ..core.media_types import MediaStats, format_filesize, format_timecode


class PotOsdOverlay(QWidget):
    """Top-left classic PotPlayer translucent action OSD (crisp white text with dark drop shadow)."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._text: str = ""
        self._opacity: float = 0.0
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.hide()

        self._hold_timer = QTimer(self)
        self._hold_timer.setSingleShot(True)
        self._hold_timer.timeout.connect(self._begin_fade)

        self._fade_timer = QTimer(self)
        self._fade_timer.setInterval(25)
        self._fade_timer.timeout.connect(self._step_fade)

    def show_message(self, text: str, duration_ms: int = 1800) -> None:
        if not text:
            return
        self._text = text
        self._opacity = 1.0
        self._fade_timer.stop()
        self._hold_timer.start(max(400, int(duration_ms)))
        self.adjust_to_content()
        self.show()
        self.raise_()
        self.update()

    def adjust_to_content(self) -> None:
        font = QFont("Noto Sans CJK SC", 13, QFont.Weight.DemiBold)
        self.setFont(font)
        fm = self.fontMetrics()
        w = fm.horizontalAdvance(self._text) + 28
        h = fm.height() + 14
        self.resize(max(120, min(w, 680)), h)

    def _begin_fade(self) -> None:
        self._fade_timer.start()

    def _step_fade(self) -> None:
        self._opacity -= 0.12
        if self._opacity <= 0.0:
            self._opacity = 0.0
            self._fade_timer.stop()
            self.hide()
        self.update()

    def paintEvent(self, event) -> None:
        if not self._text or self._opacity <= 0.0:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        p.setOpacity(self._opacity)

        # Sharp dark backdrop for crisp legibility on bright video frames
        p.setPen(QPen(QColor(255, 255, 255, 32), 1.0))
        p.setBrush(QColor(10, 12, 16, 175))
        p.drawRect(self.rect().adjusted(1, 1, -1, -1))

        p.setFont(self.font())
        rect = self.rect().adjusted(12, 0, -10, 0)
        flags = int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
        p.setPen(QColor(0, 0, 0, 220))
        p.drawText(rect.translated(1, 1), flags, self._text)
        p.setPen(QColor(248, 250, 255))
        p.drawText(rect, flags, self._text)
        p.end()


class PotStatsOverlay(QWidget):
    """Authentic PotPlayer Tab-key real-time technical playback information HUD."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._lines: list[tuple[str, str]] = []
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedWidth(445)
        self.hide()

    def update_stats(self, stats: MediaStats, subtitle_label: str = "None") -> None:
        now_str = datetime.datetime.now().strftime("%H:%M:%S")
        hw = stats.hwdec_current.upper() if stats.is_hwdec_active else "SW (CPU)"
        v_res = f"{stats.width}×{stats.height}" if stats.width and stats.height else "-"
        if stats.display_width and (stats.display_width != stats.width or stats.display_height != stats.height):
            v_res += f" → {stats.display_width}×{stats.display_height}"
        v_fps = f"{stats.fps:.2f} fps" if stats.fps > 0 else (f"{stats.container_fps:.2f} fps" if stats.container_fps > 0 else "-")
        v_br = f"{stats.video_bitrate / 1000.0:.0f} kbps" if stats.video_bitrate > 0 else "-"
        hdr_tag = f"  •  {stats.hdr_badge}" if stats.hdr_badge else ""
        a_br = f"{stats.audio_bitrate / 1000.0:.0f} kbps" if stats.audio_bitrate > 0 else "-"
        a_sr = f"{stats.audio_sample_rate / 1000.0:g} kHz" if stats.audio_sample_rate else "-"
        a_bits = f"{stats.audio_bit_depth}-bit" if stats.audio_bit_depth > 0 else ""
        a_ch = stats.audio_channel_layout or (f"{stats.audio_channels}ch" if stats.audio_channels else "-")
        a_flags = []
        if stats.is_hires_audio:
            a_flags.append("Hi-Res")
        elif stats.is_lossless_audio:
            a_flags.append("Lossless")
        if stats.audio_exclusive:
            a_flags.append("Exclusive")
        if stats.audio_passthrough:
            a_flags.append("Passthrough")
        a_mode = f" [{', '.join(a_flags)}]" if a_flags else ""

        pct = (stats.position / stats.duration * 100.0) if stats.duration > 0 else 0.0
        time_line = f"{format_timecode(stats.position)} / {format_timecode(stats.duration)} ({pct:.1f}%)"

        if stats.audio_codec:
            a_parts = [stats.audio_codec.upper(), a_bits, a_sr, a_ch, a_br]
            a_line = "  •  ".join(p for p in a_parts if p and p != "-") + a_mode
        else:
            a_line = "None"

        self._lines = [
            ("File", stats.filename or "(Idle)"),
            ("Engine", f"{stats.backend_name}  |  {stats.container_format or '-'}"),
            ("Video", f"{stats.video_codec.upper() or '-'}  •  {v_res}  •  {v_fps}{hdr_tag}"),
            ("Decode", f"H/W: {hw}  •  PixFmt: {stats.pixel_format or '-'}  •  {v_br}"),
            ("Sync/Drop", f"A-V: {stats.av_sync * 1000:+.1f} ms  •  Dropped: {stats.dropped_frames}"),
            ("Audio", a_line),
            ("Subtitle", subtitle_label),
            ("Playback", f"{time_line}  •  {stats.speed:.2f}x  •  Vol {int(stats.volume)}%"),
            ("File/Clock", f"{format_filesize(stats.file_size_bytes)}  •  Cache: {stats.cache_duration:.1f}s  •  {now_str}"),
        ]
        line_h = 19
        self.setFixedHeight(26 + len(self._lines) * line_h + 10)
        if self.isVisible():
            self.update()

    def paintEvent(self, event) -> None:
        if not self._lines:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

        r = self.rect().adjusted(1, 1, -1, -1)
        p.setBrush(QColor(12, 14, 18, 218))
        p.setPen(QPen(QColor(240, 185, 11, 145), 1.0))
        p.drawRect(r)

        header_font = QFont("Noto Sans CJK SC", 8.8, QFont.Weight.Bold)
        p.setFont(header_font)
        p.setPen(QColor(240, 185, 11))
        p.drawText(12, 18, "PotPlayer Playback Info [Tab]")

        p.setPen(QPen(QColor(255, 255, 255, 28), 1.0))
        p.drawLine(10, 24, self.width() - 10, 24)

        key_font = QFont("Liberation Mono", 8.3, QFont.Weight.Bold)
        val_font = QFont("Liberation Mono", 8.3)
        y = 40
        for label, value in self._lines:
            p.setFont(key_font)
            p.setPen(QColor(148, 168, 198))
            p.drawText(12, y, f"{label:<10}")
            p.setFont(val_font)
            p.setPen(QColor(235, 240, 248))
            elided = p.fontMetrics().elidedText(value, Qt.TextElideMode.ElideRight, self.width() - 106)
            p.drawText(94, y, elided)
            y += 19

        p.end()
