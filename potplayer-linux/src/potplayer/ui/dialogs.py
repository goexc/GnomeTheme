"""PotPlayer modal dialogs: Ctrl+F1 Media Info, G Jump To Time, Ctrl+U Open URL, H Bookmarks, About."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .. import __version__
from ..core.media_types import (
    BookmarkItem,
    ChapterInfo,
    MediaStats,
    TrackInfo,
    format_filesize,
    format_timecode,
    parse_timecode as parse_time_input,
)
from .icons import pot_logo_pixmap


class MediaInfoDialog(QDialog):
    """Authentic PotPlayer Ctrl+F1 File & Playback Properties Dialog."""

    def __init__(
        self,
        stats: MediaStats,
        tracks: list[TrackInfo],
        chapters: list[ChapterInfo],
        tr,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"PotPlayer — {tr.t('dlg.info_title')} (Ctrl+F1)")
        self.resize(560, 440)

        lay = QVBoxLayout(self)
        tabs = QTabWidget()
        lay.addWidget(tabs, 1)

        summary = self._build_summary_text(stats, tracks, chapters)
        self._report_edit = QPlainTextEdit(summary)
        self._report_edit.setReadOnly(True)
        self._report_edit.setStyleSheet('font-family: "Liberation Mono", "DejaVu Sans Mono", monospace; font-size: 9pt;')
        tabs.addTab(self._report_edit, "Playback & File Info")

        # Streams tab
        streams_lines = []
        for kind in ("video", "audio", "sub"):
            subset = [t for t in tracks if t.kind == kind]
            streams_lines.append(f"[{kind.upper()} STREAMS: {len(subset)}]")
            for t in subset:
                mark = "* " if t.selected else "  "
                streams_lines.append(f"{mark}{t.display_label()}")
            streams_lines.append("")
        streams_edit = QPlainTextEdit("\n".join(streams_lines).strip() or "(No streams)")
        streams_edit.setReadOnly(True)
        streams_edit.setStyleSheet('font-family: "Liberation Mono", monospace; font-size: 9pt;')
        tabs.addTab(streams_edit, f"Streams ({len(tracks)})")

        # Chapters tab
        ch_lines = [
            f"{c.index + 1:02d}. [{format_timecode(c.start_time)}] {c.title}" for c in chapters
        ] or ["(No chapters)"]
        ch_edit = QPlainTextEdit("\n".join(ch_lines))
        ch_edit.setReadOnly(True)
        ch_edit.setStyleSheet('font-family: "Liberation Mono", monospace; font-size: 9pt;')
        tabs.addTab(ch_edit, f"Chapters ({len(chapters)})")

        row = QHBoxLayout()
        copy_btn = QPushButton("Copy to Clipboard")
        copy_btn.clicked.connect(lambda _=False: QApplication.clipboard().setText(summary))
        close_btn = QPushButton(tr.t("pref.ok"))
        close_btn.setDefault(True)
        close_btn.clicked.connect(self.accept)
        row.addWidget(copy_btn)
        row.addStretch(1)
        row.addWidget(close_btn)
        lay.addLayout(row)

    @staticmethod
    def _build_summary_text(stats: MediaStats, tracks: list[TrackInfo], chapters: list[ChapterInfo]) -> str:
        hw = stats.hwdec_current.upper() if stats.is_hwdec_active else "Software (CPU)"
        v_br = f"{stats.video_bitrate / 1000.0:.1f} kbps" if stats.video_bitrate > 0 else "-"
        a_br = f"{stats.audio_bitrate / 1000.0:.1f} kbps" if stats.audio_bitrate > 0 else "-"
        hdr_str = stats.hdr_badge or "SDR"
        prim_gamma = " / ".join(x for x in (stats.video_primaries, stats.video_gamma) if x)
        if prim_gamma:
            hdr_str = f"{hdr_str} ({prim_gamma})"
        bit_str = f"{stats.audio_bit_depth}-bit" if stats.audio_bit_depth > 0 else "-"
        if stats.audio_format:
            bit_str = f"{bit_str} ({stats.audio_format})"
        out_modes = []
        if stats.audio_exclusive:
            out_modes.append("Exclusive")
        if stats.audio_passthrough:
            out_modes.append("S/PDIF Passthrough")
        out_mode_str = ", ".join(out_modes) if out_modes else "Standard Mix (PipeWire / System)"
        return "\n".join(
            [
                "=== General ===",
                f"Complete Name    : {stats.path or '(Idle)'}",
                f"Title            : {stats.media_title or stats.filename or '-'}",
                f"Artist / Album   : {' / '.join(x for x in (stats.media_artist, stats.media_album) if x) or '-'}",
                f"Container Format : {stats.container_format or '-'}",
                f"File Size        : {format_filesize(stats.file_size_bytes)}",
                f"Duration         : {format_timecode(stats.duration)}",
                f"Playback Engine  : {stats.backend_name}",
                "",
                "=== Video ===",
                f"Codec            : {stats.video_codec_desc or stats.video_codec or '-'}",
                f"Resolution       : {stats.width} x {stats.height} (Display: {stats.display_width} x {stats.display_height})",
                f"Frame Rate       : {stats.fps:.3f} fps (Container: {stats.container_fps:.3f} fps)",
                f"Hardware Decoder : {hw}",
                f"Pixel Format     : {stats.pixel_format or '-'}",
                f"Color Space      : {stats.color_space or '-'}",
                f"Dynamic Range    : {hdr_str}",
                f"Bitrate          : {v_br}",
                f"Dropped Frames   : {stats.dropped_frames}",
                "",
                "=== Audio ===",
                f"Codec            : {stats.audio_codec_desc or stats.audio_codec or '-'}",
                f"Bit Depth / Fmt  : {bit_str}",
                f"Channels         : {stats.audio_channel_layout or stats.audio_channels or '-'}",
                f"Sample Rate      : {stats.audio_sample_rate} Hz" if stats.audio_sample_rate else "Sample Rate      : -",
                f"Bitrate          : {a_br}",
                f"Output Mode      : {out_mode_str}",
                "",
                f"Tracks: {len(tracks)}  |  Chapters: {len(chapters)}",
            ]
        )


class JumpToTimeDialog(QDialog):
    """PotPlayer G shortcut Jump-To-Time dialog."""

    def __init__(self, current_sec: float, duration_sec: float, tr, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr.t("dlg.jump_title"))
        self.setFixedWidth(340)
        self.target_seconds: Optional[float] = None

        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(tr.t("dlg.jump_prompt")))
        lay.addWidget(QLabel(f"Range: 00:00:00 — {format_timecode(duration_sec)}"))

        self.edit = QLineEdit(format_timecode(current_sec))
        self.edit.selectAll()
        lay.addWidget(self.edit)

        self.err_lbl = QLabel("")
        self.err_lbl.setStyleSheet("color: #f87171; font-size: 8.5pt;")
        lay.addWidget(self.err_lbl)

        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        btns.accepted.connect(self._validate)
        btns.rejected.connect(self.reject)
        lay.addWidget(btns)

    def _validate(self) -> None:
        val = parse_time_input(self.edit.text())
        if val is None:
            self.err_lbl.setText("Invalid format. Try HH:MM:SS, MM:SS, or seconds.")
            return
        self.target_seconds = val
        self.accept()


class OpenUrlDialog(QDialog):
    """PotPlayer Ctrl+U Open URL / Network Stream dialog."""

    def __init__(self, tr, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr.t("dlg.url_title"))
        self.resize(460, 140)
        self.url_value: str = ""

        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(tr.t("dlg.url_prompt")))
        self.edit = QLineEdit()
        self.edit.setPlaceholderText("https://example.com/stream.m3u8")
        clip = QApplication.clipboard().text().strip()
        if clip.startswith(("http://", "https://", "rtsp://", "rtmp://")):
            self.edit.setText(clip)
            self.edit.selectAll()
        lay.addWidget(self.edit)

        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        btns.accepted.connect(self._accept)
        btns.rejected.connect(self.reject)
        lay.addWidget(btns)

    def _accept(self) -> None:
        txt = self.edit.text().strip()
        if txt:
            self.url_value = txt
            self.accept()


class BookmarkManagerDialog(QDialog):
    """PotPlayer H shortcut Bookmark Manager for the active media file."""

    jumpRequested = Signal(float)
    addRequested = Signal(str)
    deleteRequested = Signal(int)
    clearRequested = Signal()

    def __init__(self, bookmarks: list[BookmarkItem], current_sec: float, tr, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr.t("dlg.bm_title"))
        self.resize(420, 320)
        self._current_sec = current_sec

        lay = QVBoxLayout(self)
        self.list_w = QListWidget()
        self.list_w.itemDoubleClicked.connect(self._on_jump)
        lay.addWidget(self.list_w, 1)

        add_row = QHBoxLayout()
        self.label_edit = QLineEdit()
        self.label_edit.setPlaceholderText(f"Label for {format_timecode(current_sec)}...")
        add_btn = QPushButton(tr.t("menu.bookmark_add"))
        add_btn.clicked.connect(self._on_add)
        add_row.addWidget(self.label_edit, 1)
        add_row.addWidget(add_btn)
        lay.addLayout(add_row)

        btn_row = QHBoxLayout()
        j_btn = QPushButton("Jump")
        d_btn = QPushButton(tr.t("pl.remove_selected"))
        c_btn = QPushButton("Clear All")
        ok_btn = QPushButton(tr.t("pref.ok"))
        j_btn.clicked.connect(self._on_jump_btn)
        d_btn.clicked.connect(self._on_del)
        c_btn.clicked.connect(self._on_clear)
        ok_btn.clicked.connect(self.accept)
        for b in (j_btn, d_btn, c_btn):
            btn_row.addWidget(b)
        btn_row.addStretch(1)
        btn_row.addWidget(ok_btn)
        lay.addLayout(btn_row)

        self.set_bookmarks(bookmarks)

    def set_bookmarks(self, bookmarks: list[BookmarkItem]) -> None:
        self.list_w.clear()
        for bm in bookmarks:
            it = QListWidgetItem(f"[{format_timecode(bm.time_sec)}]  {bm.label or 'Bookmark'}")
            it.setData(Qt.ItemDataRole.UserRole, bm.time_sec)
            self.list_w.addItem(it)

    def _on_jump(self, item: QListWidgetItem) -> None:
        sec = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(sec, (int, float)):
            self.jumpRequested.emit(float(sec))

    def _on_jump_btn(self) -> None:
        it = self.list_w.currentItem()
        if it is not None:
            self._on_jump(it)

    def _on_add(self) -> None:
        self.addRequested.emit(self.label_edit.text().strip())
        self.label_edit.clear()

    def _on_del(self) -> None:
        row = self.list_w.currentRow()
        if row >= 0:
            self.deleteRequested.emit(row)

    def _on_clear(self) -> None:
        self.clearRequested.emit()


class AboutDialog(QDialog):
    """Crisp About PotPlayer Linux dialog."""

    def __init__(self, backend_name: str, tr, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr.t("dlg.about_title"))
        self.setFixedWidth(430)

        lay = QVBoxLayout(self)
        lay.setSpacing(12)

        top = QHBoxLayout()
        icon_lbl = QLabel()
        icon_lbl.setPixmap(pot_logo_pixmap(54))
        top.addWidget(icon_lbl)

        info = QVBoxLayout()
        title = QLabel(f"<b style='font-size:14pt; color:#f0b90b;'>PotPlayer for Linux</b>  v{__version__}")
        sub = QLabel(
            "Standalone PySide6 Media Player — Frameless Minimalist UI\n"
            f"Active Engine: {backend_name}"
        )
        sub.setStyleSheet("color: #aeb8c8;")
        info.addWidget(title)
        info.addWidget(sub)
        top.addLayout(info, 1)
        lay.addLayout(top)

        desc = QLabel(
            "Key features replicated from PotPlayer:\n"
            "• Dual-engine backend: libmpv OpenGL zero-copy + GStreamer fallback\n"
            "• Frame-by-frame stepping (D/F), A-B Repeat ([ ] \\), Speed toggle (Z/X/C)\n"
            "• Dual subtitles, live video color EQ, 10-band graphic audio EQ & normalizer\n"
            "• Seekbar chapter ticks, bookmarks & FFmpeg hover thumbnail preview\n"
            "• Multi-album playlist with native .dpl / .m3u8 support & sibling auto-open\n"
            "• Single-instance IPC, playback position resume, Boss Key & Tab stats HUD"
        )
        desc.setWordWrap(True)
        desc.setStyleSheet("background: #14161a; border: 1px solid #2b303a; border-radius: 0px; padding: 10px; color: #cfd6e3;")
        lay.addWidget(desc)

        ok_btn = QPushButton(tr.t("pref.ok"))
        ok_btn.setDefault(True)
        ok_btn.clicked.connect(self.accept)
        lay.addWidget(ok_btn, 0, Qt.AlignmentFlag.AlignRight)
