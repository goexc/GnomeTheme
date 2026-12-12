"""PotPlayerMainWindow: Full runtime controller wiring frameless minimalist UI, dual backend, menus & hotkeys."""

from __future__ import annotations

import datetime
import os
import subprocess
import threading
import time
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QEvent, QPoint, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QImage, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QMenu,
    QMessageBox,
    QSplitter,
    QSystemTrayIcon,
    QVBoxLayout,
)

from ..core.config import ConfigStore, get_config_dir, get_default_screenshots_dir
from ..core.constants import (
    ASPECT_RATIOS,
    DISCOVER_SIMILAR,
    EOF_CLOSE_APP,
    EOF_REPEAT_ALL,
    FRAME_BORDERLESS,
    FRAME_MINIMAL,
    MAX_SPEED,
    MEDIA_EXTENSIONS,
    MIN_SPEED,
    ON_TOP_ALWAYS,
    ON_TOP_NEVER,
    ON_TOP_WHILE_PLAYING,
    PLAYLIST_EXTENSIONS,
    REPEAT_ALL,
    REPEAT_ONE,
    REPEAT_SEQUENTIAL,
    REPEAT_SHUFFLE,
    SPEED_PRESETS,
    SPEED_STEP,
    SUBTITLE_EXTENSIONS,
)
from ..core.i18n import Translator
from ..core.media_types import (
    AudioState,
    ChapterInfo,
    MediaStats,
    SubtitleState,
    TrackInfo,
    VideoAdjustments,
    format_timecode,
)
from ..core.playlist import (
    PlaylistItem,
    PlaylistManager,
    is_url,
    load_playlist_file,
    save_playlist_file,
)
from ..core.resume_store import ResumeStore
from ..core.window_sizing import (
    compute_centered_window_pos,
    compute_usable_screen_size,
    compute_video_window_size,
)
from ..engine import create_backend
from ..engine.thumbnails import ThumbnailPreviewWorker, extract_cover_art_bytes, generate_storyboard
from .frameless_window import FramelessPotWindow
from .control_panel import ControlPanelDialog
from .dialogs import (
    AboutDialog,
    BookmarkManagerDialog,
    JumpToTimeDialog,
    MediaInfoDialog,
    OpenUrlDialog,
)
from .icons import pot_logo_icon
from .playlist_panel import PotPlaylistPanel
from .preferences_dialog import PreferencesDialog
from .seekbar import SeekPreviewPopup
from .theme import build_stylesheet
from .video_area import VideoAreaWidget


def _media_file_filter() -> str:
    media = " ".join(f"*{ext}" for ext in sorted(MEDIA_EXTENSIONS))
    pls = " ".join(f"*{ext}" for ext in sorted(PLAYLIST_EXTENSIONS))
    return f"Media & Playlists ({media} {pls});;All Files (*)"


def _subtitle_file_filter() -> str:
    subs = " ".join(f"*{ext}" for ext in sorted(SUBTITLE_EXTENSIONS))
    return f"Subtitle Files ({subs});;All Files (*)"


class PotPlayerMainWindow(FramelessPotWindow):
    """Complete faithful PotPlayer desktop window with frameless minimalist dark UI."""

    _thumbReady = Signal(str, float, bytes)
    _storyboardDone = Signal(bool, str)
    _coverArtReady = Signal(str, bytes)

    def __init__(
        self,
        config: ConfigStore,
        backend_override: Optional[str] = None,
        frame_override: Optional[str] = None,
    ) -> None:
        super().__init__()

        self.cfg = config
        self.tr = Translator(str(self.cfg.get("general.language", "auto")))
        self.resume_store = ResumeStore()
        self.playlist = PlaylistManager(
            default_album_name=self.tr.t("pl.default_album"),
            storage_path=get_config_dir() / "playlist_state.json",
        )
        self.playlist.load_state()
        self.playlist.repeat_mode = str(self.cfg.get("playback.repeat_mode", REPEAT_SEQUENTIAL))

        # Runtime state
        self._current_path: str = ""
        self._current_item: Optional[PlaylistItem] = None
        self._duration: float = 0.0
        self._position: float = 0.0
        self._video_w: int = 1280
        self._video_h: int = 720
        self._pending_video_fit: bool = False
        self._last_fitted_video_size: tuple[int, int] = (0, 0)
        self._speed: float = float(self.cfg.get("playback.default_speed", 1.0))
        self._last_custom_speed: float = 1.5
        self._ab_a: Optional[float] = None
        self._ab_b: Optional[float] = None
        self._tracks: list[TrackInfo] = []
        self._chapters: list[ChapterInfo] = []
        self._last_stats = MediaStats()
        self._hwdec_mode: str = str(self.cfg.get("video.hwdec", "auto-safe"))
        self._stats_visible: bool = False
        self._menu_open: bool = False
        self._last_hud_hide_ts: float = 0.0
        self._boss_hidden: bool = False
        self._was_playing_before_boss: bool = False
        self._pre_mini_geometry = None
        self._frame_mode: str = str(
            frame_override or self.cfg.get("general.frame_mode", FRAME_MINIMAL)
        )
        self._on_top_mode: str = str(self.cfg.get("general.always_on_top", ON_TOP_NEVER))
        self._currently_on_top: bool = False
        self._detached_pl_dialog: Optional[QDialog] = None
        self._control_panel: Optional[ControlPanelDialog] = None
        self._hover_sec: float = -1.0
        self._hover_global_pt = QPoint()

        self._video_adj = VideoAdjustments(
            aspect_ratio=str(self.cfg.get("video.aspect_ratio", "auto")),
            deinterlace=bool(self.cfg.get("video.deinterlace", False)),
        )
        self._audio_state = AudioState(
            volume=int(self.cfg.get("audio.volume", 85)),
            muted=bool(self.cfg.get("audio.muted", False)),
            eq_enabled=bool(self.cfg.get("audio.eq_enabled", False)),
            eq_preset=str(self.cfg.get("audio.eq_preset", "Flat")),
            eq_gains=list(self.cfg.get("audio.eq_gains", [0.0] * 10)),
            normalizer=bool(self.cfg.get("audio.normalizer", False)),
            pitch_correction=bool(self.cfg.get("audio.pitch_correction", True)),
            exclusive_mode=bool(self.cfg.get("audio.exclusive_mode", False)),
            spdif_passthrough=bool(self.cfg.get("audio.spdif_passthrough", False)),
            bit_perfect=bool(self.cfg.get("audio.bit_perfect", False)),
            audio_device=str(self.cfg.get("audio.audio_device", "auto")),
        )
        self._sub_state = SubtitleState(
            visible=bool(self.cfg.get("subtitles.visible", True)),
            scale=float(self.cfg.get("subtitles.scale", 1.0)),
            pos_y=int(self.cfg.get("subtitles.pos_y", 96)),
        )

        # Window metadata & icon (allow narrow portrait / 4:3 videos with zero black bars)
        self.setWindowTitle("PotPlayer")
        self.setWindowIcon(pot_logo_icon(48))
        self.setMinimumSize(240, 160)

        # Instantiate dual media engine (libmpv -> GStreamer -> QtMultimedia -> Dummy)
        preferred_backend = backend_override or str(self.cfg.get("video.backend", "auto"))
        self.backend = create_backend(
            preferred=preferred_backend,
            parent=self,
            hwdec=self._hwdec_mode,
            volume_max=int(self.cfg.get("audio.volume_max", 200)),
        )

        # Build interior UI
        self._build_interior()
        self._connect_backend()
        self._setup_tray()
        self._setup_autohide_timer()

        # Thumbnail preview worker
        self._preview_popup = SeekPreviewPopup(self)
        self._thumb_worker = ThumbnailPreviewWorker(self._on_thumb_worker_ready)
        self._thumbReady.connect(self._on_thumb_ready_gui)
        self._storyboardDone.connect(self._on_storyboard_done)
        self._coverArtReady.connect(self._on_cover_art_ready)

        # Apply saved theme, geometry & audio/sub defaults
        self._apply_live_preferences(initial=True)
        self._restore_window_geometry()
        self.control_bar.set_repeat_mode(self.playlist.repeat_mode)
        self._update_window_title()
        self.video_area.set_hud_visible(True)

    # ------------------------------------------------------------------
    # Interior Layout & Signal Wiring
    # ------------------------------------------------------------------
    def _build_interior(self) -> None:
        accent = str(self.cfg.get("general.accent_color", "#f0b90b"))
        vol_max = int(self.cfg.get("audio.volume_max", 200))

        self.splitter = QSplitter(Qt.Orientation.Horizontal, self.client_frame)
        self.splitter.setChildrenCollapsible(False)

        self.video_area = VideoAreaWidget(
            self.backend.video_widget(),
            accent=accent,
            max_volume=vol_max,
            parent=self.splitter,
        )
        self.video_area.idle_canvas.set_hint(self.tr.t("app.idle_hint"), self.backend.display_name)
        self.splitter.addWidget(self.video_area)

        self.control_bar = self.video_area.bottom_bar

        self.playlist_panel = PotPlaylistPanel(self.playlist, self.tr, self.splitter)
        self.splitter.addWidget(self.playlist_panel)
        self.splitter.setStretchFactor(0, 1)
        self.splitter.setStretchFactor(1, 0)

        pl_vis = bool(self.cfg.get("general.playlist_visible", False))
        self.playlist_panel.setVisible(pl_vis)

        self.client_layout.addWidget(self.splitter, 1)

        self.control_bar.set_show_remaining(bool(self.cfg.get("playback.show_remaining_time", False)))
        self.control_bar.apply_tooltips(self.tr)

        # Video area interactions & immersive hover hooks (bottom bar only; zero top bar!)
        self.video_area.leftClicked.connect(self._on_video_left_click)
        self.video_area.doubleClicked.connect(self._on_video_double_click)
        self.video_area.middleClicked.connect(self._on_video_middle_click)
        self.video_area.rightClicked.connect(self.show_context_menu)
        self.video_area.wheelScrolled.connect(self._on_video_wheel)
        self.video_area.filesDropped.connect(self.handle_dropped_paths)
        self.video_area.mouseActivity.connect(self._on_video_mouse_move)
        self.video_area.mouseEntered.connect(self._on_video_mouse_enter)
        self.video_area.mouseLeft.connect(self._on_video_mouse_leave)

        # Floating 20%-Height Minimalist Bottom Control Bar hooks
        cb = self.control_bar
        cb.seekbar.seekRequested.connect(self._on_seek_requested)
        cb.seekbar.hoverTimeChanged.connect(self._on_seekbar_hover)
        cb.seekbar.hoverLeft.connect(self._on_seekbar_leave)
        cb.timeDisplayToggled.connect(
            lambda: self.cfg.set("playback.show_remaining_time", cb._show_remaining, autosave=True)
        )
        # Left zone: Fullscreen, Screenshot, Record, Settings, Control Panel
        cb.fullscreenClicked.connect(self.toggle_fullscreen)
        cb.screenshotClicked.connect(lambda: self.capture_frame(False))
        cb.recordClicked.connect(self.toggle_recording)
        cb.preferencesClicked.connect(self.show_preferences_dialog)
        cb.controlPanelClicked.connect(self.toggle_control_panel)
        # Center zone: Loop, Shuffle, Prev, Enlarged Play/Pause, Next, Volume
        cb.loopClicked.connect(self.toggle_loop_mode)
        cb.shuffleClicked.connect(self.toggle_shuffle_mode)
        cb.prevClicked.connect(self.play_previous)
        cb.playPauseClicked.connect(self.toggle_play_pause)
        cb.nextClicked.connect(self.play_next)
        cb.muteClicked.connect(self.toggle_mute)
        cb.volumeChanged.connect(self.set_volume)
        # Right zone: Minimize, Maximize/Restore, Close
        cb.minimizeClicked.connect(self.showMinimized)
        cb.maximizeClicked.connect(self.toggle_maximize_restore)
        cb.closeClicked.connect(self.close)

        # Playlist panel hooks
        pl = self.playlist_panel
        pl.itemActivated.connect(self.play_album_index)
        pl.addFilesRequested.connect(lambda: self.dialog_open_files(replace_album=False))
        pl.addFolderRequested.connect(lambda: self.dialog_open_folder(replace_album=False))
        pl.addUrlRequested.connect(lambda: self.dialog_open_url(replace_album=False))
        pl.loadPlaylistRequested.connect(self.dialog_load_playlist)
        pl.savePlaylistRequested.connect(self.dialog_save_playlist)
        pl.filesDropped.connect(lambda paths: self.handle_dropped_paths(paths, replace_album=False))
        pl.repeatModeChanged.connect(self.set_repeat_mode)
        pl.detachToggled.connect(self.toggle_playlist_detached)
        pl.closeRequested.connect(self.toggle_playlist_panel)
        pl.playlistMutated.connect(self.playlist.save_state)

    def _connect_backend(self) -> None:
        sig = self.backend.signals
        sig.positionChanged.connect(self._on_position_changed)
        sig.durationChanged.connect(self._on_duration_changed)
        sig.pausedChanged.connect(self._on_paused_changed)
        sig.idleChanged.connect(self._on_idle_changed)
        sig.eofReached.connect(self._on_eof_reached)
        sig.fileLoaded.connect(self._on_file_loaded)
        sig.tracksChanged.connect(self._on_tracks_changed)
        sig.chaptersChanged.connect(self._on_chapters_changed)
        sig.statsUpdated.connect(self._on_stats_updated)
        sig.videoSizeChanged.connect(self._on_video_size_changed)
        sig.abLoopChanged.connect(self._on_ab_changed)
        sig.errorOccurred.connect(self._on_backend_error)

    def _setup_tray(self) -> None:
        self.tray_icon: Optional[QSystemTrayIcon] = None
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        tray = QSystemTrayIcon(pot_logo_icon(32), self)
        tray.setToolTip("PotPlayer")
        menu = QMenu(self)
        menu.addAction("Show / Restore", self.restore_from_boss_or_tray)
        menu.addAction(self.tr.t("menu.play_pause"), self.toggle_play_pause)
        menu.addAction(self.tr.t("menu.next"), self.play_next)
        menu.addSeparator()
        menu.addAction(self.tr.t("menu.exit"), self.close)
        tray.setContextMenu(menu)
        tray.activated.connect(self._on_tray_activated)
        if bool(self.cfg.get("general.show_tray_icon", True)):
            tray.show()
        self.tray_icon = tray

    def _on_tray_activated(self, reason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            if self._boss_hidden or not self.isVisible() or self.isMinimized():
                self.restore_from_boss_or_tray()
            else:
                self.activateWindow()
                self.raise_()

    def _setup_autohide_timer(self) -> None:
        self._hud_timer = QTimer(self)
        self._hud_timer.setSingleShot(True)
        self._hud_timer.timeout.connect(self._hide_immersive_hud)

    # ------------------------------------------------------------------
    # Media Opening, Auto-Discovery, IPC & Drag-and-Drop
    # ------------------------------------------------------------------
    def handle_ipc_message(self, payload: dict) -> None:
        """Handle paths forwarded from a second invocation in Single-Instance mode."""
        self.restore_from_boss_or_tray()
        paths = payload.get("paths") or []
        enqueue = bool(payload.get("enqueue", False))
        if paths:
            self.handle_dropped_paths(paths, replace_album=not enqueue)

    def handle_dropped_paths(self, paths: list[str], replace_album: bool = True) -> None:
        if not paths:
            return
        # Dropping subtitle files directly onto playing video loads them immediately!
        sub_paths = [p for p in paths if not is_url(p) and Path(p).suffix.lower() in SUBTITLE_EXTENSIONS]
        media_paths = [p for p in paths if p not in sub_paths]

        if sub_paths and not self.backend.is_idle():
            for sp in sub_paths:
                self.backend.add_external_subtitle(sp)
            self._osd(f"Subtitle loaded: {Path(sub_paths[-1]).name}")

        if media_paths:
            self.open_targets(media_paths, replace_album=replace_album)

    def open_targets(self, targets: list[str], replace_album: bool = True) -> None:
        mode = str(self.cfg.get("playback.auto_discover_siblings", DISCOVER_SIMILAR))
        item = self.playlist.open_targets(targets, discover_mode=mode, replace_album=replace_album)
        self.playlist_panel.refresh()
        self.playlist.save_state()
        if item is not None:
            if not is_url(item.path):
                self.cfg.set("general.last_open_dir", str(Path(item.path).parent))
            self._load_playlist_item(item)

    def play_album_index(self, index: int) -> None:
        album = self.playlist.active_album
        if 0 <= index < len(album.items):
            album.current_index = index
            self.playlist_panel.refresh()
            self._load_playlist_item(album.items[index])

    def _load_playlist_item(self, item: PlaylistItem) -> None:
        # Save outgoing file's resume progress before switching (skip CUE whole-disc slices)
        if (
            self._current_path
            and self._duration > 0
            and not (self._current_item and self._current_item.is_cue_segment)
            and bool(self.cfg.get("playback.remember_position", True))
        ):
            self.resume_store.update_position(self._current_path, self._position, self._duration)
            self.resume_store.save()

        self._current_path = item.path
        self._current_item = item
        self._ab_a = None
        self._ab_b = None
        self._pending_video_fit = True
        self._thumb_worker.clear_cache()

        start_sec = item.start_sec if item.is_cue_segment else 0.0
        end_sec = item.end_sec if item.is_cue_segment else 0.0
        if not item.is_cue_segment and bool(self.cfg.get("playback.remember_position", True)):
            start_sec = self.resume_store.get_resume_position(item.path)

        paused = not bool(self.cfg.get("playback.auto_play_on_open", True))
        self.cfg.add_recent_file(item.path)
        self.video_area.audio_canvas.set_cover_pixmap(None)
        self.video_area.audio_canvas.set_metadata(item.title, item.artist, item.album)
        self.video_area.set_audio_mode(False)

        self.backend.load(item.path, start_time=start_sec, paused=paused, end_time=end_sec)
        self.backend.set_speed(self._speed)
        self.backend.apply_audio_state(self._audio_state)
        self.backend.apply_video_adjustments(self._video_adj)
        self.backend.apply_subtitle_state(self._sub_state, self.cfg.get("subtitles", {}))

        bms = self.resume_store.get_bookmarks(item.path)
        self.control_bar.seekbar.set_bookmarks(bms)
        self.control_bar.seekbar.set_ab_loop(None, None)
        self._update_window_title()

        if not item.is_cue_segment and start_sec > 0:
            self._osd(self.tr.t("osd.resumed", t=format_timecode(start_sec)))

        # Async cover art probe for lossless/audio playback showcase
        if not is_url(item.path):
            media_p = item.path

            def _fetch_art() -> None:
                raw = extract_cover_art_bytes(media_p)
                if raw:
                    self._coverArtReady.emit(media_p, raw)

            threading.Thread(target=_fetch_art, name="pot-cover-art", daemon=True).start()

    def _on_cover_art_ready(self, media_path: str, raw: bytes) -> None:
        if media_path != self._current_path:
            return
        img = QImage.fromData(raw)
        if not img.isNull():
            self.video_area.audio_canvas.set_cover_pixmap(QPixmap.fromImage(img))

    # ------------------------------------------------------------------
    # Backend Event Handlers
    # ------------------------------------------------------------------
    def _on_position_changed(self, pos: float) -> None:
        self._position = pos
        self.control_bar.set_time(self._position, self._duration)

    def _on_duration_changed(self, dur: float) -> None:
        self._duration = dur
        cur = self.playlist.active_album.current_item()
        if cur is not None and dur > 0 and abs(cur.duration - dur) > 1.0:
            cur.duration = dur
            self.playlist_panel.refresh()
        self.control_bar.set_time(self._position, self._duration)

    def _on_paused_changed(self, paused: bool) -> None:
        self.control_bar.set_playing(not paused and not self.backend.is_idle())
        self._update_window_title()
        self._sync_always_on_top()
        if paused:
            self._show_immersive_hud(auto_hide=False)
        elif not self.backend.is_idle():
            if self.underMouse():
                self._show_immersive_hud(auto_hide=True)
            else:
                self._hide_immersive_hud(force=True)

    def _on_idle_changed(self, idle: bool) -> None:
        self.video_area.set_idle(idle)
        self.control_bar.set_playing(not idle and not self.backend.is_paused())
        if idle:
            if self.backend.is_recording():
                self.backend.stop_recording()
                self.control_bar.set_recording(False)
            self.control_bar.seekbar.set_ab_loop(None, None)
            self.control_bar.seekbar.set_chapters([])
            self.control_bar.seekbar.set_bookmarks([])
            self._show_immersive_hud(auto_hide=False)
        self._update_window_title()
        self._sync_always_on_top()

    def _on_file_loaded(self, path: str) -> None:
        self.video_area.set_idle(False)
        playing = not self.backend.is_paused()
        self.control_bar.set_playing(playing)
        self._on_stats_updated(self.backend.get_stats())
        self._update_window_title()
        self._sync_control_panel()
        if playing:
            # Start pure full-window immersive playback cleanly (hide overlays unless hovered)
            if self.underMouse():
                self._show_immersive_hud(auto_hide=True)
            else:
                self._hide_immersive_hud(force=True)

    def _on_eof_reached(self, reason: str) -> None:
        if reason != "eof":
            return
        if self._current_path and self._duration > 0:
            self.resume_store.update_position(self._current_path, self._duration, self._duration)
            self.resume_store.save()

        nxt = self.playlist.active_album.next_index(self.playlist.repeat_mode, manual=False)
        if nxt >= 0:
            self.play_album_index(nxt)
            return

        eof_action = str(self.cfg.get("playback.eof_action", "stop"))
        if eof_action == EOF_REPEAT_ALL and self.playlist.active_album.items:
            self.play_album_index(0)
        elif eof_action == EOF_CLOSE_APP:
            self.close()
        else:
            self.stop_playback()

    def _on_tracks_changed(self, tracks: list[TrackInfo]) -> None:
        self._tracks = tracks
        if self._control_panel is not None:
            self._control_panel.sync_subtitle(self._sub_state, self._tracks)

    def _on_chapters_changed(self, chapters: list[ChapterInfo]) -> None:
        self._chapters = chapters
        self.control_bar.seekbar.set_chapters(chapters)

    def _on_stats_updated(self, stats: MediaStats) -> None:
        self._last_stats = stats
        if not self.backend.is_idle():
            self.video_area.set_audio_mode(stats.is_audio_only)
            if stats.is_audio_only:
                it = self._current_item
                fb_title = it.title if (it and it.is_cue_segment) else ""
                fb_artist = it.artist if it else ""
                fb_album = it.album if it else ""
                self.video_area.audio_canvas.update_from_stats(
                    stats,
                    fallback_title=fb_title,
                    fallback_artist=fb_artist,
                    fallback_album=fb_album,
                )
        if self._stats_visible:
            sub_lbl = "Hidden" if not self._sub_state.visible else (
                next((t.display_label() for t in self._tracks if t.kind == "sub" and t.selected), "None")
            )
            self.video_area.stats_overlay.update_stats(stats, subtitle_label=sub_lbl)

    def _on_video_size_changed(self, w: int, h: int) -> None:
        if w <= 0 or h <= 0:
            return
        self._video_w = w
        self._video_h = h
        if not bool(self.cfg.get("video.auto_resize_window", True)):
            self._pending_video_fit = False
            return
        if self._pending_video_fit or (w, h) != self._last_fitted_video_size:
            self._pending_video_fit = False
            self._last_fitted_video_size = (w, h)
            self.fit_window_to_video(w, h)

    def _on_ab_changed(self, a: Optional[float], b: Optional[float]) -> None:
        self._ab_a = a
        self._ab_b = b
        self.control_bar.seekbar.set_ab_loop(a, b)
        self._sync_control_panel()

    def _on_backend_error(self, message: str) -> None:
        self._osd(f"Error: {message}", duration_ms=3200)

    # ------------------------------------------------------------------
    # Playback Actions
    # ------------------------------------------------------------------
    def toggle_play_pause(self) -> None:
        if self.backend.is_idle():
            cur = self.playlist.active_album.current_item()
            if cur is not None:
                self._load_playlist_item(cur)
            elif self.playlist.active_album.items:
                self.play_album_index(0)
            else:
                self.dialog_open_files()
            return
        self.backend.toggle_pause()
        # Show OSD reflecting target state
        will_pause = not self.backend.is_paused()
        self._osd(self.tr.t("osd.pause" if will_pause else "osd.play"))

    def stop_playback(self) -> None:
        if self._current_path and self._duration > 0 and bool(self.cfg.get("playback.remember_position", True)):
            self.resume_store.update_position(self._current_path, self._position, self._duration)
            self.resume_store.save()
        self.backend.stop()
        self._position = 0.0
        self._duration = 0.0
        self._pending_video_fit = False
        self._last_fitted_video_size = (0, 0)
        self.control_bar.set_time(0.0, 0.0)
        self._osd(self.tr.t("osd.stop"))

    def play_previous(self) -> None:
        idx = self.playlist.active_album.prev_index(self.playlist.repeat_mode)
        if idx >= 0:
            self.play_album_index(idx)

    def play_next(self) -> None:
        idx = self.playlist.active_album.next_index(self.playlist.repeat_mode, manual=True)
        if idx >= 0:
            self.play_album_index(idx)

    def _on_seek_requested(self, sec: float) -> None:
        exact = bool(self.cfg.get("playback.exact_seek", False))
        self.backend.seek(sec, exact=exact)

    def seek_relative(self, delta: float) -> None:
        if self.backend.is_idle():
            return
        exact = bool(self.cfg.get("playback.exact_seek", False))
        self.backend.seek_relative(delta, exact=exact)
        est = max(0.0, min(self._duration or 1e9, self._position + delta))
        sign = "+" if delta >= 0 else ""
        self._osd(f"{format_timecode(est)} / {format_timecode(self._duration)} ({sign}{int(delta)}s)")

    def frame_step_forward(self) -> None:
        if not self.backend.is_idle():
            self.backend.frame_step()
            self._osd(self.tr.t("osd.frame_next"))

    def frame_step_backward(self) -> None:
        if not self.backend.is_idle():
            self.backend.frame_back_step()
            self._osd(self.tr.t("osd.frame_back"))

    def set_speed(self, speed: float) -> None:
        clamped = round(max(MIN_SPEED, min(MAX_SPEED, float(speed))), 2)
        if abs(clamped - 1.0) > 0.01:
            self._last_custom_speed = clamped
        self._speed = clamped
        self.backend.set_speed(clamped)
        self._update_window_title()
        self._sync_control_panel()
        self._osd(self.tr.t("osd.speed", val=clamped))

    def adjust_speed(self, delta: float) -> None:
        self.set_speed(self._speed + delta)

    def toggle_speed_reset(self) -> None:
        """Signature PotPlayer Z key: toggles 1.0x <-> last non-1.0x speed."""
        if abs(self._speed - 1.0) > 0.01:
            self.set_speed(1.0)
        else:
            self.set_speed(self._last_custom_speed)

    def set_ab_point_a(self) -> None:
        if self.backend.is_idle():
            return
        a = self._position
        b = self._ab_b if (self._ab_b is not None and self._ab_b > a) else None
        self.backend.set_ab_loop(a, b)
        self._osd(self.tr.t("osd.ab_a", t=format_timecode(a)))

    def set_ab_point_b(self) -> None:
        if self.backend.is_idle():
            return
        b = self._position
        a = self._ab_a if self._ab_a is not None else 0.0
        if b <= a:
            a, b = b, a
        self.backend.set_ab_loop(a, b)
        self._osd(self.tr.t("osd.ab_b", a=format_timecode(a), b=format_timecode(b)))

    def clear_ab_loop(self) -> None:
        self.backend.set_ab_loop(None, None)
        self._osd(self.tr.t("osd.ab_clear"))

    def jump_chapter(self, delta: int) -> None:
        if not self._chapters:
            if delta < 0:
                self.play_previous()
            else:
                self.play_next()
            return
        cur_idx = 0
        for i, ch in enumerate(self._chapters):
            if ch.start_time <= self._position + 1.0:
                cur_idx = i
        target = max(0, min(len(self._chapters) - 1, cur_idx + delta))
        ch = self._chapters[target]
        self.backend.seek(ch.start_time, exact=False)
        self._osd(f"Chapter {ch.index + 1}: {ch.title}")

    # ------------------------------------------------------------------
    # Audio, Video & Subtitle Controls
    # ------------------------------------------------------------------
    def set_volume(self, vol: int) -> None:
        if self._audio_state.bit_perfect or self._audio_state.spdif_passthrough:
            self._audio_state.volume = 100
            self.control_bar.set_volume_state(100, self._audio_state.muted)
            self._osd("Bit-Perfect / Passthrough: 100% Unity Volume Locked")
            return
        max_v = int(self.cfg.get("audio.volume_max", 200))
        clamped = max(0, min(max_v, int(vol)))
        self._audio_state.volume = clamped
        if clamped > 0 and self._audio_state.muted:
            self._audio_state.muted = False
        self.backend.set_volume(clamped)
        self.backend.set_mute(self._audio_state.muted)
        self.control_bar.set_volume_state(clamped, self._audio_state.muted)
        self.cfg.set("audio.volume", clamped)
        self.cfg.set("audio.muted", self._audio_state.muted)
        self._osd(self.tr.t("osd.volume", val=clamped))

    def adjust_volume(self, delta: int) -> None:
        self.set_volume(self._audio_state.volume + delta)

    def toggle_mute(self) -> None:
        self._audio_state.muted = not self._audio_state.muted
        self.backend.set_mute(self._audio_state.muted)
        self.control_bar.set_volume_state(self._audio_state.volume, self._audio_state.muted)
        self.cfg.set("audio.muted", self._audio_state.muted)
        self._osd(
            self.tr.t("osd.muted")
            if self._audio_state.muted
            else self.tr.t("osd.unmuted", val=self._audio_state.volume)
        )

    def apply_audio_state(self, state: AudioState, osd_msg: str = "") -> None:
        self._audio_state = state
        self.backend.apply_audio_state(state)
        self.control_bar.set_volume_state(state.volume, state.muted)
        self.cfg.set("audio.eq_enabled", state.eq_enabled)
        self.cfg.set("audio.eq_preset", state.eq_preset)
        self.cfg.set("audio.eq_gains", list(state.eq_gains))
        self.cfg.set("audio.normalizer", state.normalizer)
        self._sync_control_panel()
        if osd_msg:
            self._osd(osd_msg)

    def adjust_audio_sync(self, delta_ms: Optional[int]) -> None:
        if delta_ms is None:
            self._audio_state.delay_sec = 0.0
        else:
            self._audio_state.delay_sec = round(self._audio_state.delay_sec + delta_ms / 1000.0, 3)
        self.apply_audio_state(
            self._audio_state,
            osd_msg=self.tr.t("osd.audio_sync", val=int(round(self._audio_state.delay_sec * 1000))),
        )

    def toggle_hwdec(self) -> None:
        if self._hwdec_mode == "no":
            self._hwdec_mode = "auto-safe"
            self.backend.set_hwdec(self._hwdec_mode)
            self._osd(self.tr.t("osd.hwdec_on", mode=self._hwdec_mode))
        else:
            self._hwdec_mode = "no"
            self.backend.set_hwdec("no")
            self._osd(self.tr.t("osd.hwdec_off"))
        self.cfg.set("video.hwdec", self._hwdec_mode, autosave=True)

    def apply_video_adj(self, adj: VideoAdjustments, osd_msg: str = "") -> None:
        self._video_adj = adj
        self.backend.apply_video_adjustments(adj)
        self._sync_control_panel()
        if osd_msg:
            self._osd(osd_msg)

    def adjust_video_color(self, field_name: str, delta: int) -> None:
        cur = int(getattr(self._video_adj, field_name, 0))
        nxt = max(-100, min(100, cur + delta))
        setattr(self._video_adj, field_name, nxt)
        self.apply_video_adj(self._video_adj, osd_msg=f"{field_name.title()}: {nxt:+d}")

    def reset_video_color(self) -> None:
        self._video_adj.brightness = 0
        self._video_adj.contrast = 0
        self._video_adj.saturation = 0
        self._video_adj.hue = 0
        self._video_adj.gamma = 0
        self.apply_video_adj(self._video_adj, osd_msg="Video Color: Reset")

    def reset_panscan(self) -> None:
        self._video_adj.zoom = 0.0
        self._video_adj.scale_x = 1.0
        self._video_adj.scale_y = 1.0
        self._video_adj.pan_x = 0.0
        self._video_adj.pan_y = 0.0
        self.apply_video_adj(self._video_adj, osd_msg="Pan & Scan: Reset (100%)")

    def adjust_panscan(self, dzoom: float = 0.0, dsx: float = 0.0, dsy: float = 0.0, dpx: float = 0.0, dpy: float = 0.0) -> None:
        self._video_adj.zoom = max(-2.0, min(3.0, self._video_adj.zoom + dzoom))
        self._video_adj.scale_x = max(0.3, min(3.0, self._video_adj.scale_x + dsx))
        self._video_adj.scale_y = max(0.3, min(3.0, self._video_adj.scale_y + dsy))
        self._video_adj.pan_x = max(-0.8, min(0.8, self._video_adj.pan_x + dpx))
        self._video_adj.pan_y = max(-0.8, min(0.8, self._video_adj.pan_y + dpy))
        pct = int(round((2.0 ** self._video_adj.zoom) * 100))
        self.apply_video_adj(
            self._video_adj,
            osd_msg=f"Pan & Scan: {pct}% ({self._video_adj.scale_x:.2f}×{self._video_adj.scale_y:.2f})",
        )

    def toggle_subtitles(self) -> None:
        self._sub_state.visible = not self._sub_state.visible
        self.apply_sub_state(
            self._sub_state,
            osd_msg=self.tr.t("osd.sub_on" if self._sub_state.visible else "osd.sub_off"),
        )

    def apply_sub_state(self, state: SubtitleState, osd_msg: str = "") -> None:
        self._sub_state = state
        self.backend.apply_subtitle_state(state, self.cfg.get("subtitles", {}))
        self.cfg.set("subtitles.visible", state.visible)
        self.cfg.set("subtitles.scale", state.scale)
        self.cfg.set("subtitles.pos_y", state.pos_y)
        self._sync_control_panel()
        if osd_msg:
            self._osd(osd_msg)

    def adjust_subtitle_sync(self, delta: Optional[float]) -> None:
        self._sub_state.delay_sec = 0.0 if delta is None else round(self._sub_state.delay_sec + delta, 2)
        self.apply_sub_state(self._sub_state, osd_msg=self.tr.t("osd.sub_sync", val=self._sub_state.delay_sec))

    def cycle_track(self, kind: str) -> None:
        subset = [t for t in self._tracks if t.kind == kind]
        if not subset:
            self._osd(f"No {kind} tracks available")
            return
        cur_idx = next((i for i, t in enumerate(subset) if t.selected), -1)
        nxt = subset[(cur_idx + 1) % len(subset)]
        if kind == "audio":
            self.backend.set_audio_track(nxt.track_id)
        elif kind == "sub":
            self._sub_state.primary_sid = nxt.track_id
            self._sub_state.visible = True
            self.backend.set_subtitle_track(nxt.track_id)
            self.apply_sub_state(self._sub_state)
        elif kind == "video":
            self.backend.set_video_track(nxt.track_id)
        self._osd(f"{kind.title()}: {nxt.display_label()}")

    # ------------------------------------------------------------------
    # Capture & Storyboard
    # ------------------------------------------------------------------
    def _screenshots_dir(self) -> Path:
        raw = str(self.cfg.get("video.screenshot_dir", "")).strip()
        d = Path(raw).expanduser() if raw else get_default_screenshots_dir()
        d.mkdir(parents=True, exist_ok=True)
        return d

    def capture_frame(self, include_subtitles: bool = False) -> None:
        if self.backend.is_idle():
            return
        ext = str(self.cfg.get("video.screenshot_format", "png")).lower()
        stem = Path(self._current_path).stem if self._current_path and not is_url(self._current_path) else "capture"
        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        out = self._screenshots_dir() / f"{stem}_{ts}.{ext}"
        ok = self.backend.capture_frame(str(out), include_subtitles=include_subtitles)
        self._osd(self.tr.t("osd.screenshot", path=out.name) if ok else "Capture failed")

    def toggle_recording(self) -> None:
        """Start or stop lossless playback stream recording via MediaBackend."""
        if self.backend.is_recording():
            saved = self.backend.stop_recording()
            self.control_bar.set_recording(False)
            self._update_window_title()
            name = Path(saved).name if saved else ""
            self._osd(f"录屏已保存: {name}" if self.tr.lang.startswith("zh") else f"Recording saved: {name}", 2600)
            return

        if self.backend.is_idle():
            self._osd("请先播放视频后再开始录屏" if self.tr.lang.startswith("zh") else "Play a video first to record")
            return

        rec_dir = Path.home() / "Videos" / "PotPlayer"
        try:
            rec_dir.mkdir(parents=True, exist_ok=True)
        except OSError:
            rec_dir = self._screenshots_dir()
        stem = Path(self._current_path).stem if self._current_path and not is_url(self._current_path) else "stream"
        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        out = rec_dir / f"{stem}_rec_{ts}.mkv"
        if self.backend.start_recording(str(out)):
            self.control_bar.set_recording(True)
            self._update_window_title()
            self._osd(f"开始录屏: {out.name}" if self.tr.lang.startswith("zh") else f"Recording started: {out.name}")
        else:
            self._osd("当前解码引擎不支持流录制 (需 libmpv)" if self.tr.lang.startswith("zh") else "Recording requires libmpv backend")

    def toggle_loop_mode(self) -> None:
        """Cycle Loop state on center Loop button: Sequential -> Repeat All -> Repeat One -> Sequential."""
        cur = self.playlist.repeat_mode
        if cur == REPEAT_ALL:
            nxt = REPEAT_ONE
            lbl = self.tr.t("menu.order_one")
        elif cur == REPEAT_ONE:
            nxt = REPEAT_SEQUENTIAL
            lbl = self.tr.t("menu.order_seq")
        else:
            nxt = REPEAT_ALL
            lbl = self.tr.t("menu.order_all")
        self.set_repeat_mode(nxt)
        self._osd(f"{self.tr.t('menu.order')}: {lbl}")

    def toggle_shuffle_mode(self) -> None:
        """Toggle Shuffle playback on/off on center Shuffle button."""
        nxt = REPEAT_SEQUENTIAL if self.playlist.repeat_mode == REPEAT_SHUFFLE else REPEAT_SHUFFLE
        self.set_repeat_mode(nxt)
        lbl = self.tr.t("menu.order_shuffle") if nxt == REPEAT_SHUFFLE else self.tr.t("menu.order_seq")
        self._osd(f"{self.tr.t('menu.order')}: {lbl}")

    def copy_frame_to_clipboard(self) -> None:
        img = self.backend.grab_frame_image()
        if img is not None and not img.isNull():
            QApplication.clipboard().setImage(img)
            self._osd(self.tr.t("osd.clipboard"))
        else:
            self._osd("No active video frame to copy")

    def create_storyboard(self) -> None:
        if self.backend.is_idle() or not self._current_path or is_url(self._current_path):
            self._osd("Storyboard requires a local video file")
            return
        stem = Path(self._current_path).stem
        out = self._screenshots_dir() / f"{stem}_storyboard.jpg"
        self._osd("Generating 4×4 storyboard...")

        def _worker() -> None:
            ok = generate_storyboard(self._current_path, self._duration, str(out))
            self._storyboardDone.emit(ok, str(out))

        threading.Thread(target=_worker, daemon=True).start()

    def _on_storyboard_done(self, ok: bool, out_path: str) -> None:
        if ok:
            self._osd(f"Storyboard saved: {Path(out_path).name}", duration_ms=2600)
        else:
            self._osd("Storyboard failed (requires ffmpeg)", duration_ms=2600)

    # ------------------------------------------------------------------
    # Seekbar Hover Thumbnail Preview
    # ------------------------------------------------------------------
    def _on_seekbar_hover(self, sec: float, global_pt: QPoint) -> None:
        self._hover_sec = sec
        self._hover_global_pt = global_pt
        ch = self.control_bar.seekbar.chapter_at(sec)
        pm: Optional[QPixmap] = None
        if bool(self.cfg.get("video.seekbar_preview", True)) and self._current_path and not is_url(self._current_path):
            raw = self._thumb_worker.request(self._current_path, sec)
            if raw:
                img = QImage.fromData(raw)
                if not img.isNull():
                    pm = QPixmap.fromImage(img)
        self._preview_popup.set_preview(sec, ch, pm)
        self._position_preview_popup(global_pt)
        self._preview_popup.show()

    def _on_thumb_worker_ready(self, media_path: str, bucket_sec: float, data: bytes) -> None:
        self._thumbReady.emit(media_path, bucket_sec, data)

    def _on_thumb_ready_gui(self, media_path: str, bucket_sec: float, data: bytes) -> None:
        if not self._preview_popup.isVisible() or media_path != self._current_path:
            return
        if abs(self._hover_sec - bucket_sec) > 4.0:
            return
        img = QImage.fromData(data)
        if not img.isNull():
            ch = self.control_bar.seekbar.chapter_at(self._hover_sec)
            self._preview_popup.set_preview(self._hover_sec, ch, QPixmap.fromImage(img))
            self._position_preview_popup(self._hover_global_pt)

    def _position_preview_popup(self, global_pt: QPoint) -> None:
        w = self._preview_popup.width()
        h = self._preview_popup.height()
        x = global_pt.x() - w // 2
        y = global_pt.y() - h - 8
        # Clamp inside main window horizontally
        win_left = self.mapToGlobal(QPoint(4, 0)).x()
        win_right = self.mapToGlobal(QPoint(self.width() - 4, 0)).x()
        x = max(win_left, min(x, win_right - w))
        self._preview_popup.move(x, y)

    def _on_seekbar_leave(self) -> None:
        self._hover_sec = -1.0
        self._preview_popup.hide()

    # ------------------------------------------------------------------
    # Window Modes & Full-Window Immersive Hover HUD
    # ------------------------------------------------------------------
    def toggle_fullscreen(self) -> None:
        if self._is_mini:
            self.toggle_mini_mode()
        if self.isFullScreen():
            self.showNormal()
            self._is_fullscreen = False
            self.control_bar.set_fullscreen_icon(False)
            self._sync_frame_margins()
        else:
            self._is_fullscreen = True
            self.showFullScreen()
            self.control_bar.set_fullscreen_icon(True)
            self._sync_frame_margins()
        if not self.backend.is_idle() and not self.backend.is_paused():
            self._show_immersive_hud(auto_hide=True)

    def toggle_borderless_mode(self) -> None:
        """Toggle between auto-hide immersive playback and pinned minimal HUD."""
        if self._frame_mode == FRAME_BORDERLESS:
            self._frame_mode = FRAME_MINIMAL
        else:
            self._frame_mode = FRAME_BORDERLESS
        self.cfg.set("general.frame_mode", self._frame_mode, autosave=True)
        if not self.backend.is_idle() and not self.backend.is_paused():
            self._hide_immersive_hud(force=True)

    def toggle_mini_mode(self) -> None:
        if self.isFullScreen():
            self.toggle_fullscreen()
        if self._is_mini:
            self._is_mini = False
            self._sync_frame_margins()
            if self._pre_mini_geometry is not None:
                self.setGeometry(self._pre_mini_geometry)
            self._sync_always_on_top()
        else:
            self._pre_mini_geometry = self.geometry()
            self._is_mini = True
            self.playlist_panel.hide()
            self._sync_frame_margins()
            aspect = self._video_w / float(max(1, self._video_h))
            mw = 440
            mh = max(220, int(round(mw / aspect)))
            self.resize(mw, mh)
            self._apply_window_on_top_flag(True)
        self._update_window_title()

    def _exit_immersive_mode(self) -> None:
        if self.isFullScreen():
            self.toggle_fullscreen()
        elif self._is_mini:
            self.toggle_mini_mode()

    def _on_video_mouse_enter(self) -> None:
        self._show_immersive_hud(auto_hide=True)

    def _on_video_mouse_move(self, pt: QPoint) -> None:
        self._show_immersive_hud(auto_hide=True)

    def _on_video_mouse_leave(self) -> None:
        if self._menu_open or self.backend.is_idle() or self.backend.is_paused():
            return
        if self.underMouse():
            return
        self._hide_immersive_hud(force=True)

    def leaveEvent(self, event) -> None:
        if not self._menu_open and not self.backend.is_idle() and not self.backend.is_paused():
            self._hide_immersive_hud(force=True)
        super().leaveEvent(event)

    def enterEvent(self, event) -> None:
        self._show_immersive_hud(auto_hide=True)
        super().enterEvent(event)

    def _show_immersive_hud(self, auto_hide: bool = True) -> None:
        if auto_hide and (time.monotonic() - self._last_hud_hide_ts) < 0.25:
            return
        self.video_area.unsetCursor()
        self.video_area.set_hud_visible(True)
        if auto_hide and not self.backend.is_paused() and not self.backend.is_idle():
            delay = int(self.cfg.get("video.auto_hide_delay_ms", 2400))
            self._hud_timer.start(max(900, delay))
        else:
            self._hud_timer.stop()

    def _hide_immersive_hud(self, force: bool = False) -> None:
        if self._menu_open or self.backend.is_paused() or self.backend.is_idle():
            return
        if not force and self.video_area.is_pointer_over_hud():
            self._hud_timer.start(1200)
            return
        self._hud_timer.stop()
        self._last_hud_hide_ts = time.monotonic()
        self._preview_popup.hide()
        self.video_area.set_hud_visible(False)
        if self.underMouse():
            self.video_area.setCursor(Qt.CursorShape.BlankCursor)
        else:
            self.video_area.unsetCursor()

    def set_always_on_top_mode(self, mode: str) -> None:
        self._on_top_mode = mode
        self.cfg.set("general.always_on_top", mode, autosave=True)
        self._sync_always_on_top()
        label_map = {
            ON_TOP_NEVER: self.tr.t("menu.on_top_never"),
            ON_TOP_ALWAYS: self.tr.t("menu.on_top_always"),
            ON_TOP_WHILE_PLAYING: self.tr.t("menu.on_top_playing"),
        }
        self._osd(self.tr.t("osd.ontop", val=label_map.get(mode, mode)))

    def cycle_always_on_top(self) -> None:
        order = (ON_TOP_NEVER, ON_TOP_ALWAYS, ON_TOP_WHILE_PLAYING)
        idx = order.index(self._on_top_mode) if self._on_top_mode in order else 0
        self.set_always_on_top_mode(order[(idx + 1) % len(order)])

    def _sync_always_on_top(self) -> None:
        want = self._is_mini or (
            self._on_top_mode == ON_TOP_ALWAYS
            or (
                self._on_top_mode == ON_TOP_WHILE_PLAYING
                and not self.backend.is_idle()
                and not self.backend.is_paused()
            )
        )
        self._apply_window_on_top_flag(want)

    def _apply_window_on_top_flag(self, on_top: bool) -> None:
        if on_top == self._currently_on_top:
            return
        self._currently_on_top = on_top
        was_visible = self.isVisible()
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, on_top)
        if was_visible:
            self.show()

    def fit_window_to_video(
        self,
        video_w: int,
        video_h: int,
        *,
        scale: float = 1.0,
        force_normal: bool = False,
        overflow_ratio: Optional[float] = None,
    ) -> None:
        """Adapt window aspect ratio & exact pixel size to the playing video (scaled down if > screen)."""
        if video_w <= 0 or video_h <= 0:
            return
        if self.isFullScreen() or self.isMaximized():
            if force_normal:
                self.showNormal()
                self._is_fullscreen = False
                self.control_bar.set_fullscreen_icon(False)
                self._sync_frame_margins()
            else:
                return

        screen = self.screen() or QApplication.primaryScreen()
        if screen is not None:
            geom = screen.geometry()
            avail = screen.availableGeometry()
            usable_w, usable_h = compute_usable_screen_size(
                geom.width(), geom.height(), avail.width(), avail.height()
            )
            avail_x, avail_y = avail.x(), avail.y()
        else:
            usable_w, usable_h = 1920, 1036
            avail_x, avail_y = 0, 0

        if self._is_mini:
            mw = max(280, self.width())
            mh = max(160, int(round(mw * video_h / float(video_w))))
            if mh > usable_h - 40:
                mh = max(160, usable_h - 40)
                mw = max(240, int(round(mh * video_w / float(video_h))))
            self.resize(mw, mh)
            return

        margins = self._outer_layout.contentsMargins()
        chrome_w = margins.left() + margins.right()
        chrome_h = margins.top() + margins.bottom()
        pl_docked = self.playlist_panel.isVisible() and self._detached_pl_dialog is None
        pl_w = 0
        if pl_docked:
            pl_w = self.playlist_panel.width() or max(240, int(self.cfg.get("general.playlist_width", 300)))
            chrome_w += pl_w + max(0, self.splitter.handleWidth())

        ratio = (
            float(overflow_ratio)
            if overflow_ratio is not None
            else float(self.cfg.get("video.max_auto_resize_ratio", 0.90))
        )
        fitted = compute_video_window_size(
            video_w,
            video_h,
            usable_w,
            usable_h,
            chrome_w=chrome_w,
            chrome_h=chrome_h,
            scale=scale,
            overflow_fill_ratio=ratio,
        )

        cur_g = self.geometry()
        nx, ny = compute_centered_window_pos(
            cur_g.x(),
            cur_g.y(),
            cur_g.width(),
            cur_g.height(),
            fitted.window_w,
            fitted.window_h,
            avail_x,
            avail_y,
            usable_w,
            usable_h,
            anchor_to_current_center=self.isVisible(),
        )
        self.resize(fitted.window_w, fitted.window_h)
        self.move(nx, ny)
        if pl_docked:
            self.splitter.setSizes([fitted.video_w, pl_w])

    def resize_to_video_scale(self, factor: float) -> None:
        self.fit_window_to_video(
            self._video_w,
            self._video_h,
            scale=factor,
            force_normal=True,
            overflow_ratio=0.96,
        )
        self._osd(f"Window Size: {int(factor * 100)}%")

    def trigger_boss_key(self) -> None:
        """Signature PotPlayer Boss Key (F12): instant pause + mute + hide."""
        if not self._boss_hidden:
            self._boss_hidden = True
            self._was_playing_before_boss = not self.backend.is_idle() and not self.backend.is_paused()
            if self._was_playing_before_boss:
                self.backend.pause()
            self.backend.set_mute(True)
            if self._control_panel and self._control_panel.isVisible():
                self._control_panel.hide()
            if self._detached_pl_dialog and self._detached_pl_dialog.isVisible():
                self._detached_pl_dialog.hide()
            if self.tray_icon is not None and not self.tray_icon.isVisible():
                self.tray_icon.show()
            self.hide()
        else:
            self.restore_from_boss_or_tray()

    def restore_from_boss_or_tray(self) -> None:
        self._boss_hidden = False
        self.backend.set_mute(self._audio_state.muted)
        self.show()
        if self.isMinimized():
            self.showNormal()
        self.activateWindow()
        self.raise_()

    # ------------------------------------------------------------------
    # Panels & Dialogs
    # ------------------------------------------------------------------
    def toggle_playlist_panel(self) -> None:
        if self._detached_pl_dialog is not None:
            vis = not self._detached_pl_dialog.isVisible()
            self._detached_pl_dialog.setVisible(vis)
            return
        vis = not self.playlist_panel.isVisible()
        self.playlist_panel.setVisible(vis)
        if vis:
            pl_w = max(240, int(self.cfg.get("general.playlist_width", 300)))
            self.splitter.setSizes([max(260, self.width() - pl_w), pl_w])
        self.cfg.set("general.playlist_visible", vis, autosave=True)

    def toggle_playlist_detached(self) -> None:
        if self._detached_pl_dialog is None:
            dlg = QDialog(self)
            dlg.setWindowTitle(f"PotPlayer — {self.tr.t('pl.title')} (F6)")
            dlg.setWindowFlags(Qt.WindowType.Tool)
            dlg.resize(340, 520)
            lay = QVBoxLayout(dlg)
            lay.setContentsMargins(0, 0, 0, 0)
            self.playlist_panel.setParent(dlg)
            lay.addWidget(self.playlist_panel)
            self.playlist_panel.show()
            dlg.show()
            self._detached_pl_dialog = dlg
        else:
            dlg = self._detached_pl_dialog
            self._detached_pl_dialog = None
            self.playlist_panel.setParent(self.splitter)
            self.splitter.addWidget(self.playlist_panel)
            self.playlist_panel.show()
            dlg.close()
            dlg.deleteLater()

    def toggle_control_panel(self) -> None:
        if self._control_panel is None:
            cp = ControlPanelDialog(self.tr, self)
            cp.videoAdjusted.connect(lambda adj: self.apply_video_adj(adj))
            cp.audioAdjusted.connect(lambda st: self.apply_audio_state(st))
            cp.subtitleAdjusted.connect(lambda st: self.apply_sub_state(st))
            cp.primarySubSelected.connect(self._select_primary_sub)
            cp.secondarySubSelected.connect(self._select_secondary_sub)
            cp.loadSubRequested.connect(self.dialog_load_subtitle)
            cp.speedRequested.connect(self.set_speed)
            cp.abSetARequested.connect(self.set_ab_point_a)
            cp.abSetBRequested.connect(self.set_ab_point_b)
            cp.abClearRequested.connect(self.clear_ab_loop)
            cp.bookmarkAddRequested.connect(self.add_bookmark_now)
            cp.bookmarkJumpRequested.connect(lambda s: self.backend.seek(s, exact=False))
            cp.bookmarkDeleteRequested.connect(self._delete_bookmark_index)
            cp.finished.connect(lambda _=0: self.control_bar.cp_btn.setChecked(False))
            self._control_panel = cp

        if self._control_panel.isVisible():
            self._control_panel.hide()
            self.control_bar.cp_btn.setChecked(False)
        else:
            self._sync_control_panel()
            self._control_panel.show()
            self._control_panel.raise_()
            self.control_bar.cp_btn.setChecked(True)

    def _sync_control_panel(self) -> None:
        if self._control_panel is None:
            return
        self._control_panel.sync_video(self._video_adj)
        self._control_panel.sync_audio(self._audio_state)
        self._control_panel.sync_subtitle(self._sub_state, self._tracks)
        bms = self.resume_store.get_bookmarks(self._current_path) if self._current_path else []
        self._control_panel.sync_speed_ab_bookmarks(self._speed, self._ab_a, self._ab_b, bms)

    def _select_primary_sub(self, tid: Optional[int]) -> None:
        self._sub_state.primary_sid = tid
        self._sub_state.visible = tid is not None
        self.backend.set_subtitle_track(tid)
        self.apply_sub_state(self._sub_state)

    def _select_secondary_sub(self, tid: Optional[int]) -> None:
        self._sub_state.secondary_sid = tid
        self.backend.set_secondary_subtitle_track(tid)
        self._osd(f"Secondary Subtitle: {'None' if tid is None else f'#{tid}'}")

    def toggle_stats_overlay(self) -> None:
        self._stats_visible = not self._stats_visible
        if self._stats_visible:
            self._on_stats_updated(self.backend.get_stats())
        self.video_area.set_stats_visible(self._stats_visible)

    def show_media_info_dialog(self) -> None:
        dlg = MediaInfoDialog(
            self.backend.get_stats(),
            self.backend.get_tracks(),
            self.backend.get_chapters(),
            self.tr,
            self,
        )
        dlg.exec()

    def show_preferences_dialog(self) -> None:
        dlg = PreferencesDialog(
            self.cfg,
            self.tr,
            active_backend_name=self.backend.display_name,
            audio_devices=self.backend.get_audio_devices(),
            parent=self,
        )
        dlg.settingsApplied.connect(self._apply_live_preferences)
        dlg.exec()

    def dialog_open_files(self, replace_album: bool = True) -> None:
        start_dir = str(self.cfg.get("general.last_open_dir", "") or Path.home())
        files, _ = QFileDialog.getOpenFileNames(self, self.tr.t("menu.open_file"), start_dir, _media_file_filter())
        if files:
            self.open_targets(files, replace_album=replace_album)

    def dialog_open_folder(self, replace_album: bool = True) -> None:
        start_dir = str(self.cfg.get("general.last_open_dir", "") or Path.home())
        folder = QFileDialog.getExistingDirectory(self, self.tr.t("menu.open_folder"), start_dir)
        if folder:
            self.open_targets([folder], replace_album=replace_album)

    def dialog_open_url(self, replace_album: bool = True) -> None:
        dlg = OpenUrlDialog(self.tr, self)
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.url_value:
            self.open_targets([dlg.url_value], replace_album=replace_album)

    def dialog_load_subtitle(self) -> None:
        start_dir = str(Path(self._current_path).parent) if self._current_path and not is_url(self._current_path) else str(Path.home())
        path, _ = QFileDialog.getOpenFileName(self, self.tr.t("menu.load_sub"), start_dir, _subtitle_file_filter())
        if path:
            self.backend.add_external_subtitle(path)
            self._osd(f"Subtitle loaded: {Path(path).name}")

    def dialog_load_playlist(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, self.tr.t("pl.load"), str(Path.home()), "Playlists & CUE Sheets (*.dpl *.m3u8 *.m3u *.pls *.cue);;All Files (*)"
        )
        if path:
            items = load_playlist_file(Path(path))
            if items:
                self.playlist.active_album.add_items(items, deduplicate=True)
                self.playlist_panel.refresh()
                self.playlist.save_state()

    def dialog_save_playlist(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self,
            self.tr.t("pl.save"),
            str(Path.home() / f"{self.playlist.active_album.name}.dpl"),
            "PotPlayer Playlist (*.dpl);;M3U8 Playlist (*.m3u8)",
        )
        if path:
            album = self.playlist.active_album
            save_playlist_file(Path(path), album.items, current_index=album.current_index, playtime_ms=int(self._position * 1000))
            self._osd(f"Playlist saved: {Path(path).name}")

    def dialog_jump_to_time(self) -> None:
        if self.backend.is_idle():
            return
        dlg = JumpToTimeDialog(self._position, self._duration, self.tr, self)
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.target_seconds is not None:
            self.backend.seek(dlg.target_seconds, exact=True)
            self._osd(f"Jump → {format_timecode(dlg.target_seconds)}")

    def add_bookmark_now(self, label: str = "") -> None:
        if not self._current_path or self.backend.is_idle():
            return
        bm = self.resume_store.add_bookmark(self._current_path, self._position, label=label)
        bms = self.resume_store.get_bookmarks(self._current_path)
        self.control_bar.seekbar.set_bookmarks(bms)
        self._sync_control_panel()
        self._osd(self.tr.t("osd.bookmark_added", t=format_timecode(bm.time_sec)))

    def _delete_bookmark_index(self, idx: int) -> None:
        if not self._current_path:
            return
        self.resume_store.remove_bookmark(self._current_path, idx)
        self.control_bar.seekbar.set_bookmarks(self.resume_store.get_bookmarks(self._current_path))
        self._sync_control_panel()

    def show_bookmark_manager(self) -> None:
        if not self._current_path:
            return
        bms = self.resume_store.get_bookmarks(self._current_path)
        dlg = BookmarkManagerDialog(bms, self._position, self.tr, self)
        dlg.jumpRequested.connect(lambda s: self.backend.seek(s, exact=False))

        def _on_add(lbl: str) -> None:
            self.add_bookmark_now(lbl)
            dlg.set_bookmarks(self.resume_store.get_bookmarks(self._current_path))

        def _on_del(idx: int) -> None:
            self._delete_bookmark_index(idx)
            dlg.set_bookmarks(self.resume_store.get_bookmarks(self._current_path))

        def _on_clr() -> None:
            self.resume_store.clear_bookmarks(self._current_path)
            self.control_bar.seekbar.set_bookmarks([])
            dlg.set_bookmarks([])
            self._sync_control_panel()

        dlg.addRequested.connect(_on_add)
        dlg.deleteRequested.connect(_on_del)
        dlg.clearRequested.connect(_on_clr)
        dlg.exec()

    def set_repeat_mode(self, mode: str) -> None:
        self.playlist.repeat_mode = mode
        self.cfg.set("playback.repeat_mode", mode, autosave=True)
        self.control_bar.set_repeat_mode(mode)
        self.playlist_panel.refresh()

    # ------------------------------------------------------------------
    # Authentic Cascading PotPlayer Context Menu
    # ------------------------------------------------------------------
    def show_context_menu(self, global_pos: QPoint) -> None:
        tr = self.tr
        menu = QMenu(self)

        # 1. Open
        m_open = menu.addMenu(tr.t("menu.open"))
        m_open.addAction(f"{tr.t('menu.open_file')}\tCtrl+O", lambda _=False: self.dialog_open_files(True))
        m_open.addAction(f"{tr.t('menu.open_folder')}\tF2", lambda _=False: self.dialog_open_folder(True))
        m_open.addAction(f"{tr.t('menu.open_url')}\tCtrl+U", lambda _=False: self.dialog_open_url(True))
        m_open.addSeparator()
        m_rec = m_open.addMenu(tr.t("menu.recent"))
        recents = list(self.cfg.get("general.recent_files", []))
        if recents:
            for rpath in recents[:15]:
                lbl = Path(rpath).name if not is_url(rpath) else rpath
                m_rec.addAction(lbl, lambda _=False, p=rpath: self.open_targets([p]))
            m_rec.addSeparator()
            m_rec.addAction(tr.t("menu.recent_clear"), lambda: (self.cfg.clear_recent_files(), self.cfg.save()))
        else:
            a_emp = m_rec.addAction(tr.t("menu.recent_empty"))
            a_emp.setEnabled(False)
        m_open.addSeparator()
        m_open.addAction(f"{tr.t('menu.load_sub')}\tAlt+O", self.dialog_load_subtitle)

        # 2. Playback
        m_play = menu.addMenu(tr.t("menu.playback"))
        m_play.addAction(f"{tr.t('menu.play_pause')}\tSpace", self.toggle_play_pause)
        m_play.addAction(f"{tr.t('menu.stop')}\tF4", self.stop_playback)
        m_play.addAction(f"{tr.t('menu.prev')}\tPgUp", self.play_previous)
        m_play.addAction(f"{tr.t('menu.next')}\tPgDn", self.play_next)
        m_play.addSeparator()
        m_play.addAction(f"{tr.t('menu.jump_to')}\tG", self.dialog_jump_to_time)
        m_play.addAction(f"{tr.t('menu.frame_step')}\tF", self.frame_step_forward)
        m_play.addAction(f"{tr.t('menu.frame_back')}\tD", self.frame_step_backward)
        m_play.addSeparator()

        m_spd = m_play.addMenu(tr.t("menu.speed"))
        m_spd.addAction(f"{tr.t('menu.speed_slower')}\tX", lambda: self.adjust_speed(-SPEED_STEP))
        m_spd.addAction(f"{tr.t('menu.speed_faster')}\tC", lambda: self.adjust_speed(SPEED_STEP))
        m_spd.addAction(tr.t("menu.speed_reset"), self.toggle_speed_reset)
        m_spd.addSeparator()
        for sp in SPEED_PRESETS:
            act = m_spd.addAction(f"{sp:g}x", lambda _=False, v=sp: self.set_speed(v))
            act.setCheckable(True)
            act.setChecked(abs(self._speed - sp) < 0.01)

        m_ab = m_play.addMenu(tr.t("menu.ab_repeat"))
        m_ab.addAction(f"{tr.t('menu.ab_set_a')}\t[", self.set_ab_point_a)
        m_ab.addAction(f"{tr.t('menu.ab_set_b')}\t]", self.set_ab_point_b)
        m_ab.addAction(f"{tr.t('menu.ab_clear')}\t\\", self.clear_ab_loop)

        m_ch = m_play.addMenu(tr.t("menu.chapters"))
        if self._chapters:
            m_ch.addAction(tr.t("menu.prev_chapter"), lambda: self.jump_chapter(-1))
            m_ch.addAction(tr.t("menu.next_chapter"), lambda: self.jump_chapter(1))
            m_ch.addSeparator()
            for ch in self._chapters:
                m_ch.addAction(
                    f"{ch.index + 1:02d}. [{format_timecode(ch.start_time)}] {ch.title}",
                    lambda _=False, t=ch.start_time: self.backend.seek(t, exact=False),
                )
        else:
            a_nc = m_ch.addAction(tr.t("menu.chapters_empty"))
            a_nc.setEnabled(False)

        m_bm = m_play.addMenu(tr.t("menu.bookmarks"))
        m_bm.addAction(f"{tr.t('menu.bookmark_add')}\tP", lambda _=False: self.add_bookmark_now(""))
        m_bm.addAction(f"{tr.t('menu.bookmark_manage')}\tH", self.show_bookmark_manager)
        if self._current_path:
            bms = self.resume_store.get_bookmarks(self._current_path)
            if bms:
                m_bm.addSeparator()
                for bm in bms:
                    m_bm.addAction(
                        f"[{format_timecode(bm.time_sec)}] {bm.label or 'Bookmark'}",
                        lambda _=False, t=bm.time_sec: self.backend.seek(t, exact=False),
                    )

        m_ord = m_play.addMenu(tr.t("menu.order"))
        for mode_id, lbl_key in (
            (REPEAT_SEQUENTIAL, "menu.order_seq"),
            (REPEAT_ONE, "menu.order_one"),
            (REPEAT_ALL, "menu.order_all"),
            (REPEAT_SHUFFLE, "menu.order_shuffle"),
        ):
            act = m_ord.addAction(tr.t(lbl_key), lambda _=False, m=mode_id: self.set_repeat_mode(m))
            act.setCheckable(True)
            act.setChecked(self.playlist.repeat_mode == mode_id)

        # 3. Video
        m_vid = menu.addMenu(tr.t("menu.video"))
        m_vt = m_vid.addMenu(tr.t("menu.video_track"))
        v_tracks = [t for t in self._tracks if t.kind == "video"]
        for t in v_tracks:
            act = m_vt.addAction(t.display_label(), lambda _=False, tid=t.track_id: self.backend.set_video_track(tid))
            act.setCheckable(True)
            act.setChecked(t.selected)
        if not v_tracks:
            m_vt.addAction("(None)").setEnabled(False)

        m_asp = m_vid.addMenu(tr.t("menu.aspect"))
        for aid, alabel, _ in ASPECT_RATIOS:
            act = m_asp.addAction(
                alabel,
                lambda _=False, a=aid, al=alabel: self._set_aspect_ratio(a, al),
            )
            act.setCheckable(True)
            act.setChecked(self._video_adj.aspect_ratio == aid)

        m_ps = m_vid.addMenu(tr.t("menu.panscan"))
        m_ps.addAction(f"{tr.t('menu.panscan_reset')}\tNumpad 5", self.reset_panscan)
        m_ps.addAction(f"{tr.t('menu.zoom_in')}\tNumpad 9", lambda: self.adjust_panscan(dzoom=0.1))
        m_ps.addAction(f"{tr.t('menu.zoom_out')}\tNumpad 1", lambda: self.adjust_panscan(dzoom=-0.1))

        m_vid.addSeparator()
        m_vid.addAction(f"{tr.t('menu.rotate_cw')}\tAlt+K", self._rotate_video_90)
        a_hf = m_vid.addAction(tr.t("menu.hflip"), self._toggle_hflip)
        a_hf.setCheckable(True)
        a_hf.setChecked(self._video_adj.hflip)
        a_vf = m_vid.addAction(tr.t("menu.vflip"), self._toggle_vflip)
        a_vf.setCheckable(True)
        a_vf.setChecked(self._video_adj.vflip)
        a_di = m_vid.addAction(tr.t("menu.deinterlace"), self._toggle_deinterlace)
        a_di.setCheckable(True)
        a_di.setChecked(self._video_adj.deinterlace)
        a_hw = m_vid.addAction(tr.t("menu.hwdec_toggle"), self.toggle_hwdec)
        a_hw.setCheckable(True)
        a_hw.setChecked(self._hwdec_mode != "no")

        m_vid.addSeparator()
        m_cap = m_vid.addMenu(tr.t("menu.capture"))
        m_cap.addAction(f"{tr.t('menu.capture_source')}\tCtrl+E", lambda: self.capture_frame(False))
        m_cap.addAction(f"{tr.t('menu.capture_screen')}\tCtrl+Alt+E", lambda: self.capture_frame(True))
        m_cap.addAction(f"{tr.t('menu.capture_copy')}\tCtrl+C", self.copy_frame_to_clipboard)
        m_cap.addAction(f"{tr.t('menu.capture_storyboard')}\tAlt+N", self.create_storyboard)
        rec_label = "停止录屏" if self.backend.is_recording() else "开始录屏 (Record)"
        m_cap.addAction(rec_label, lambda _=False: self.toggle_recording())
        m_cap.addSeparator()
        m_cap.addAction(
            tr.t("menu.capture_open_dir"),
            lambda: subprocess.Popen(["xdg-open", str(self._screenshots_dir())], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL),
        )

        # 4. Audio
        m_aud = menu.addMenu(tr.t("menu.audio"))
        m_at = m_aud.addMenu(tr.t("menu.audio_track"))
        a_tracks = [t for t in self._tracks if t.kind == "audio"]
        for t in a_tracks:
            act = m_at.addAction(t.display_label(), lambda _=False, tid=t.track_id: self.backend.set_audio_track(tid))
            act.setCheckable(True)
            act.setChecked(t.selected)
        if not a_tracks:
            m_at.addAction("(None)").setEnabled(False)
        m_aud.addSeparator()
        a_mute = m_aud.addAction(f"{tr.t('menu.mute')}\tM", self.toggle_mute)
        a_mute.setCheckable(True)
        a_mute.setChecked(self._audio_state.muted)
        a_eq = m_aud.addAction(tr.t("menu.audio_eq"), self._toggle_audio_eq)
        a_eq.setCheckable(True)
        a_eq.setChecked(self._audio_state.eq_enabled)
        a_norm = m_aud.addAction(tr.t("menu.normalizer"), self._toggle_normalizer)
        a_norm.setCheckable(True)
        a_norm.setChecked(self._audio_state.normalizer)
        a_ve = m_aud.addAction(tr.t("menu.voice_emphasis"), lambda: self._toggle_audio_flag("voice_emphasis"))
        a_ve.setCheckable(True)
        a_ve.setChecked(self._audio_state.voice_emphasis)
        a_vr = m_aud.addAction(tr.t("menu.voice_removal"), lambda: self._toggle_audio_flag("voice_removal"))
        a_vr.setCheckable(True)
        a_vr.setChecked(self._audio_state.voice_removal)
        a_mo = m_aud.addAction(tr.t("menu.mono"), lambda: self._toggle_audio_flag("mono_downmix"))
        a_mo.setCheckable(True)
        a_mo.setChecked(self._audio_state.mono_downmix)

        m_async = m_aud.addMenu(tr.t("menu.audio_sync"))
        m_async.addAction(f"{tr.t('menu.audio_sync_plus')}\tShift+.", lambda: self.adjust_audio_sync(50))
        m_async.addAction(f"{tr.t('menu.audio_sync_minus')}\tShift+,", lambda: self.adjust_audio_sync(-50))
        m_async.addAction(f"{tr.t('menu.audio_sync_reset')}\tShift+/", lambda: self.adjust_audio_sync(None))

        # 5. Subtitles (including Dual Subtitles!)
        m_sub = menu.addMenu(tr.t("menu.subtitles"))
        self._populate_subtitle_menu(m_sub)

        # 6. Screen / Window
        m_win = menu.addMenu(tr.t("menu.window"))
        m_win.addAction(f"{tr.t('menu.fullscreen')}\tEnter", self.toggle_fullscreen)
        m_win.addAction(f"{tr.t('menu.borderless')}\tShift+Enter", self.toggle_borderless_mode)
        m_win.addAction(tr.t("menu.mini_mode"), self.toggle_mini_mode)
        m_win.addSeparator()

        m_fm = m_win.addMenu(tr.t("menu.frame_style"))
        for f_id, f_key in (
            (FRAME_MINIMAL, "menu.frame_minimal"),
            (FRAME_BORDERLESS, "menu.frame_borderless"),
        ):
            act = m_fm.addAction(tr.t(f_key), lambda _=False, fm=f_id: self._set_frame_style(fm))
            act.setCheckable(True)
            act.setChecked(self._frame_mode == f_id)

        m_top = m_win.addMenu(tr.t("menu.on_top"))
        for top_id, top_key in (
            (ON_TOP_NEVER, "menu.on_top_never"),
            (ON_TOP_ALWAYS, "menu.on_top_always"),
            (ON_TOP_WHILE_PLAYING, "menu.on_top_playing"),
        ):
            act = m_top.addAction(tr.t(top_key), lambda _=False, tm=top_id: self.set_always_on_top_mode(tm))
            act.setCheckable(True)
            act.setChecked(self._on_top_mode == top_id)

        m_win.addSeparator()
        m_win.addAction(f"{tr.t('menu.window_half')}\t1", lambda: self.resize_to_video_scale(0.5))
        m_win.addAction(f"{tr.t('menu.window_1x')}\t2", lambda: self.resize_to_video_scale(1.0))
        m_win.addAction(f"{tr.t('menu.window_15x')}\t3", lambda: self.resize_to_video_scale(1.5))
        m_win.addAction(f"{tr.t('menu.window_2x')}\t4", lambda: self.resize_to_video_scale(2.0))

        menu.addSeparator()
        menu.addAction(f"{tr.t('menu.control_panel')}\tF7", self.toggle_control_panel)
        menu.addAction(f"{tr.t('menu.playlist')}\tF6", self.toggle_playlist_panel)
        a_tab = menu.addAction(tr.t("menu.osd_info"), self.toggle_stats_overlay)
        a_tab.setCheckable(True)
        a_tab.setChecked(self._stats_visible)
        menu.addAction(f"{tr.t('menu.media_info')}\tCtrl+F1", self.show_media_info_dialog)
        menu.addSeparator()
        menu.addAction(f"{tr.t('menu.preferences')}\tF5", self.show_preferences_dialog)
        menu.addAction(f"{tr.t('menu.boss_key')}\tF12", self.trigger_boss_key)
        menu.addAction(tr.t("menu.about"), lambda: AboutDialog(self.backend.display_name, self.tr, self).exec())
        menu.addSeparator()
        menu.addAction(f"{tr.t('menu.exit')}\tAlt+F4", self.close)

        self._menu_open = True
        try:
            menu.exec(global_pos)
        finally:
            self._menu_open = False
            if not self.backend.is_idle() and not self.backend.is_paused():
                self._show_immersive_hud(auto_hide=True)

    def _populate_subtitle_menu(self, m_sub: QMenu) -> None:
        tr = self.tr
        a_vis = m_sub.addAction(f"{tr.t('menu.sub_toggle')}\tAlt+H", self.toggle_subtitles)
        a_vis.setCheckable(True)
        a_vis.setChecked(self._sub_state.visible)
        m_sub.addAction(f"{tr.t('menu.load_sub')}\tAlt+O", self.dialog_load_subtitle)
        m_sub.addSeparator()

        sub_tracks = [t for t in self._tracks if t.kind == "sub"]
        m_pri = m_sub.addMenu(tr.t("menu.sub_primary"))
        a_none1 = m_pri.addAction(tr.t("menu.sub_none"), lambda: self._select_primary_sub(None))
        a_none1.setCheckable(True)
        a_none1.setChecked(not any(t.selected for t in sub_tracks))
        for t in sub_tracks:
            act = m_pri.addAction(t.display_label(), lambda _=False, tid=t.track_id: self._select_primary_sub(tid))
            act.setCheckable(True)
            act.setChecked(t.selected)

        m_sec = m_sub.addMenu(tr.t("menu.sub_secondary"))
        a_none2 = m_sec.addAction(tr.t("menu.sub_none"), lambda: self._select_secondary_sub(None))
        a_none2.setCheckable(True)
        a_none2.setChecked(self._sub_state.secondary_sid is None)
        for t in sub_tracks:
            act = m_sec.addAction(t.display_label(), lambda _=False, tid=t.track_id: self._select_secondary_sub(tid))
            act.setCheckable(True)
            act.setChecked(self._sub_state.secondary_sid == t.track_id)

        m_sub.addSeparator()
        m_ss = m_sub.addMenu(tr.t("menu.sub_sync"))
        m_ss.addAction(f"{tr.t('menu.sub_sync_plus')}\t>", lambda: self.adjust_subtitle_sync(0.5))
        m_ss.addAction(f"{tr.t('menu.sub_sync_minus')}\t<", lambda: self.adjust_subtitle_sync(-0.5))
        m_ss.addAction(f"{tr.t('menu.sub_sync_reset')}\t/", lambda: self.adjust_subtitle_sync(None))
        m_sub.addAction(f"{tr.t('menu.sub_bigger')}\tAlt+PgUp", lambda: self._adjust_sub_scale(0.1))
        m_sub.addAction(f"{tr.t('menu.sub_smaller')}\tAlt+PgDn", lambda: self._adjust_sub_scale(-0.1))
        m_sub.addAction(f"{tr.t('menu.sub_up')}\tAlt+Up", lambda: self._adjust_sub_pos(-2))
        m_sub.addAction(f"{tr.t('menu.sub_down')}\tAlt+Down", lambda: self._adjust_sub_pos(2))

    def _show_subtitle_quick_menu(self, global_pt: QPoint) -> None:
        m = QMenu(self)
        self._populate_subtitle_menu(m)
        m.exec(global_pt)

    # Small menu helpers
    def _set_aspect_ratio(self, aid: str, label: str) -> None:
        self._video_adj.aspect_ratio = aid
        self.apply_video_adj(self._video_adj, osd_msg=self.tr.t("osd.aspect", val=label))

    def _rotate_video_90(self) -> None:
        self._video_adj.rotate = (self._video_adj.rotate + 90) % 360
        self.apply_video_adj(self._video_adj, osd_msg=self.tr.t("osd.rotate", val=self._video_adj.rotate))

    def _toggle_hflip(self) -> None:
        self._video_adj.hflip = not self._video_adj.hflip
        self.apply_video_adj(self._video_adj, osd_msg=f"Horizontal Flip: {'ON' if self._video_adj.hflip else 'OFF'}")

    def _toggle_vflip(self) -> None:
        self._video_adj.vflip = not self._video_adj.vflip
        self.apply_video_adj(self._video_adj, osd_msg=f"Vertical Flip: {'ON' if self._video_adj.vflip else 'OFF'}")

    def _toggle_deinterlace(self) -> None:
        self._video_adj.deinterlace = not self._video_adj.deinterlace
        self.apply_video_adj(self._video_adj, osd_msg=f"Deinterlace: {'ON' if self._video_adj.deinterlace else 'OFF'}")

    def _toggle_audio_eq(self) -> None:
        self._audio_state.eq_enabled = not self._audio_state.eq_enabled
        self.apply_audio_state(self._audio_state, osd_msg=f"Audio EQ: {'ON' if self._audio_state.eq_enabled else 'OFF'}")

    def _toggle_normalizer(self) -> None:
        self._audio_state.normalizer = not self._audio_state.normalizer
        self.apply_audio_state(
            self._audio_state, osd_msg=f"Normalizer: {'ON' if self._audio_state.normalizer else 'OFF'}"
        )

    def _toggle_audio_flag(self, attr: str) -> None:
        val = not getattr(self._audio_state, attr)
        setattr(self._audio_state, attr, val)
        self.apply_audio_state(self._audio_state, osd_msg=f"{attr.replace('_', ' ').title()}: {'ON' if val else 'OFF'}")

    def _adjust_sub_scale(self, delta: float) -> None:
        self._sub_state.scale = round(max(0.4, min(2.5, self._sub_state.scale + delta)), 2)
        self.apply_sub_state(self._sub_state, osd_msg=f"Subtitle Size: {int(self._sub_state.scale * 100)}%")

    def _adjust_sub_pos(self, delta: int) -> None:
        self._sub_state.pos_y = max(10, min(100, self._sub_state.pos_y + delta))
        self.apply_sub_state(self._sub_state, osd_msg=f"Subtitle Position: {self._sub_state.pos_y}%")

    def _set_frame_style(self, mode: str) -> None:
        self._frame_mode = mode
        self.cfg.set("general.frame_mode", mode, autosave=True)
        self._sync_frame_margins()

    # ------------------------------------------------------------------
    # Mouse & Authentic PotPlayer Keyboard Handling
    # ------------------------------------------------------------------
    def _on_video_left_click(self) -> None:
        if self.cfg.get("input.left_click_action", "play_pause") == "play_pause":
            if not self.backend.is_idle():
                self.toggle_play_pause()

    def _on_video_double_click(self) -> None:
        act = self.cfg.get("input.double_click_action", "fullscreen")
        if act == "fullscreen":
            self.toggle_fullscreen()
        elif act == "play_pause":
            self.toggle_play_pause()

    def _on_video_middle_click(self) -> None:
        act = self.cfg.get("input.middle_click_action", "fullscreen")
        if act == "fullscreen":
            self.toggle_fullscreen()
        elif act == "mini_mode":
            self.toggle_mini_mode()
        elif act == "mute":
            self.toggle_mute()

    def _on_video_wheel(self, delta: int, mods: Qt.KeyboardModifier) -> None:
        up = delta > 0
        wheel_mode = self.cfg.get("input.wheel_action", "volume")
        if (mods & Qt.KeyboardModifier.ControlModifier) or wheel_mode == "seek":
            step = float(self.cfg.get("playback.seek_short", 5.0))
            self.seek_relative(step if up else -step)
        else:
            step = int(self.cfg.get("audio.volume_step", 5))
            self.adjust_volume(step if up else -step)

    def keyPressEvent(self, event) -> None:
        key = event.key()
        mods = event.modifiers()
        ctrl = bool(mods & Qt.KeyboardModifier.ControlModifier)
        shift = bool(mods & Qt.KeyboardModifier.ShiftModifier)
        alt = bool(mods & Qt.KeyboardModifier.AltModifier)
        keypad = bool(mods & Qt.KeyboardModifier.KeypadModifier)

        # Escape exits fullscreen / mini
        if key == Qt.Key.Key_Escape:
            if self.isFullScreen() or self._is_mini:
                self._exit_immersive_mode()
                return

        # Boss Key (F12)
        if key == Qt.Key.Key_F12 and not (ctrl or shift or alt):
            self.trigger_boss_key()
            return

        # Numpad 1-9 Pan & Scan (exact PotPlayer mapping!)
        if keypad:
            if key == Qt.Key.Key_5:
                self.reset_panscan()
                return
            if ctrl:
                if key == Qt.Key.Key_8:
                    self.adjust_panscan(dpy=-0.04)
                    return
                if key == Qt.Key.Key_2:
                    self.adjust_panscan(dpy=0.04)
                    return
                if key == Qt.Key.Key_4:
                    self.adjust_panscan(dpx=-0.04)
                    return
                if key == Qt.Key.Key_6:
                    self.adjust_panscan(dpx=0.04)
                    return
            else:
                if key == Qt.Key.Key_9:
                    self.adjust_panscan(dzoom=0.08)
                    return
                if key == Qt.Key.Key_1:
                    self.adjust_panscan(dzoom=-0.08)
                    return
                if key == Qt.Key.Key_8:
                    self.adjust_panscan(dsy=0.05)
                    return
                if key == Qt.Key.Key_2:
                    self.adjust_panscan(dsy=-0.05)
                    return
                if key == Qt.Key.Key_6:
                    self.adjust_panscan(dsx=0.05)
                    return
                if key == Qt.Key.Key_4:
                    self.adjust_panscan(dsx=-0.05)
                    return

        # Fullscreen / Borderless
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if shift:
                self.toggle_borderless_mode()
            else:
                self.toggle_fullscreen()
            return

        # File / Panels / Info
        if ctrl and key == Qt.Key.Key_O:
            self.dialog_open_files()
            return
        if ctrl and key == Qt.Key.Key_U:
            self.dialog_open_url()
            return
        if key == Qt.Key.Key_F2 and not (ctrl or alt):
            self.dialog_open_folder()
            return
        if key == Qt.Key.Key_F4 and not alt:
            self.stop_playback()
            return
        if key == Qt.Key.Key_F5:
            self.show_preferences_dialog()
            return
        if key == Qt.Key.Key_F6:
            self.toggle_playlist_panel()
            return
        if key == Qt.Key.Key_F7:
            self.toggle_control_panel()
            return
        if key == Qt.Key.Key_Tab and not (ctrl or alt):
            self.toggle_stats_overlay()
            return
        if ctrl and key == Qt.Key.Key_F1:
            self.show_media_info_dialog()
            return

        # Capture
        if ctrl and alt and key == Qt.Key.Key_E:
            self.capture_frame(include_subtitles=True)
            return
        if ctrl and key == Qt.Key.Key_E:
            self.capture_frame(include_subtitles=False)
            return
        if ctrl and key == Qt.Key.Key_C:
            self.copy_frame_to_clipboard()
            return
        if alt and key == Qt.Key.Key_N:
            self.create_storyboard()
            return

        # Transport & Seeking
        if key == Qt.Key.Key_Space and not (ctrl or alt):
            self.toggle_play_pause()
            return
        if key == Qt.Key.Key_Left:
            if alt:
                step = float(self.cfg.get("playback.seek_extra", 300.0))
            elif shift:
                step = float(self.cfg.get("playback.seek_long", 60.0))
            elif ctrl:
                step = float(self.cfg.get("playback.seek_medium", 30.0))
            else:
                step = float(self.cfg.get("playback.seek_short", 5.0))
            self.seek_relative(-step)
            return
        if key == Qt.Key.Key_Right:
            if alt:
                step = float(self.cfg.get("playback.seek_extra", 300.0))
            elif shift:
                step = float(self.cfg.get("playback.seek_long", 60.0))
            elif ctrl:
                step = float(self.cfg.get("playback.seek_medium", 30.0))
            else:
                step = float(self.cfg.get("playback.seek_short", 5.0))
            self.seek_relative(step)
            return

        if key == Qt.Key.Key_PageUp:
            if alt:
                self._adjust_sub_scale(0.1)
            else:
                self.play_previous()
            return
        if key == Qt.Key.Key_PageDown:
            if alt:
                self._adjust_sub_scale(-0.1)
            else:
                self.play_next()
            return

        # Volume & Subtitle Position
        if key == Qt.Key.Key_Up:
            if alt:
                self._adjust_sub_pos(-2)
            else:
                self.adjust_volume(int(self.cfg.get("audio.volume_step", 5)))
            return
        if key == Qt.Key.Key_Down:
            if alt:
                self._adjust_sub_pos(2)
            else:
                self.adjust_volume(-int(self.cfg.get("audio.volume_step", 5)))
            return

        # Alt combinations
        if alt and not ctrl:
            if key == Qt.Key.Key_O:
                self.dialog_load_subtitle()
                return
            if key == Qt.Key.Key_H:
                self.toggle_subtitles()
                return
            if key == Qt.Key.Key_L:
                self.cycle_track("sub")
                return
            if key == Qt.Key.Key_A:
                self.cycle_track("audio")
                return
            if key == Qt.Key.Key_K:
                self._rotate_video_90()
                return

        # Ctrl combinations
        if ctrl and not alt:
            if key == Qt.Key.Key_T:
                self.cycle_always_on_top()
                return

        # Shift combinations
        if shift and not ctrl and not alt:
            if key == Qt.Key.Key_E:
                self._toggle_audio_eq()
                return
            if key == Qt.Key.Key_N:
                self._toggle_normalizer()
                return
            if key in (Qt.Key.Key_Less, Qt.Key.Key_Comma):
                self.adjust_audio_sync(-50)
                return
            if key in (Qt.Key.Key_Greater, Qt.Key.Key_Period):
                self.adjust_audio_sync(50)
                return
            if key in (Qt.Key.Key_Question, Qt.Key.Key_Slash):
                self.adjust_audio_sync(None)
                return

        # Unmodified single-key PotPlayer shortcuts
        if not (ctrl or alt or shift):
            if key == Qt.Key.Key_D:
                self.frame_step_backward()
                return
            if key == Qt.Key.Key_F:
                self.frame_step_forward()
                return
            if key == Qt.Key.Key_G:
                self.dialog_jump_to_time()
                return
            if key == Qt.Key.Key_Z:
                self.toggle_speed_reset()
                return
            if key == Qt.Key.Key_X:
                self.adjust_speed(-SPEED_STEP)
                return
            if key == Qt.Key.Key_C:
                self.adjust_speed(SPEED_STEP)
                return
            if key == Qt.Key.Key_BracketLeft:
                self.set_ab_point_a()
                return
            if key == Qt.Key.Key_BracketRight:
                self.set_ab_point_b()
                return
            if key == Qt.Key.Key_Backslash:
                self.clear_ab_loop()
                return
            if key == Qt.Key.Key_P:
                self.add_bookmark_now()
                return
            if key == Qt.Key.Key_H:
                self.show_bookmark_manager()
                return
            if key == Qt.Key.Key_M:
                self.toggle_mute()
                return
            if key == Qt.Key.Key_Comma:
                self.adjust_subtitle_sync(-0.5)
                return
            if key == Qt.Key.Key_Period:
                self.adjust_subtitle_sync(0.5)
                return
            if key == Qt.Key.Key_Slash:
                self.adjust_subtitle_sync(None)
                return
            # Video color controls (Q/W/E/R/T/Y/U/I/O)
            if key == Qt.Key.Key_Q:
                self.reset_video_color()
                return
            if key == Qt.Key.Key_W:
                self.adjust_video_color("brightness", -3)
                return
            if key == Qt.Key.Key_E:
                self.adjust_video_color("brightness", 3)
                return
            if key == Qt.Key.Key_R:
                self.adjust_video_color("contrast", -3)
                return
            if key == Qt.Key.Key_T:
                self.adjust_video_color("contrast", 3)
                return
            if key == Qt.Key.Key_Y:
                self.adjust_video_color("saturation", -3)
                return
            if key == Qt.Key.Key_U:
                self.adjust_video_color("saturation", 3)
                return
            if key == Qt.Key.Key_I:
                self.adjust_video_color("hue", -3)
                return
            if key == Qt.Key.Key_O:
                self.adjust_video_color("hue", 3)
                return
            # Window size presets 1/2/3/4
            if key == Qt.Key.Key_1:
                self.resize_to_video_scale(0.5)
                return
            if key == Qt.Key.Key_2:
                self.resize_to_video_scale(1.0)
                return
            if key == Qt.Key.Key_3:
                self.resize_to_video_scale(1.5)
                return
            if key == Qt.Key.Key_4:
                self.resize_to_video_scale(2.0)
                return

        super().keyPressEvent(event)

    # ------------------------------------------------------------------
    # Preferences Sync, Title, OSD & Lifecycle
    # ------------------------------------------------------------------
    def _apply_live_preferences(self, initial: bool = False) -> None:
        self.tr.set_language(str(self.cfg.get("general.language", "auto")))
        accent = str(self.cfg.get("general.accent_color", "#f0b90b"))
        app = QApplication.instance()
        if app is not None:
            app.setStyleSheet(build_stylesheet(accent))

        self.control_bar.set_accent(accent)
        self.video_area.audio_canvas.set_accent(accent)
        self.control_bar.vol_slider.set_max_volume(int(self.cfg.get("audio.volume_max", 200)))
        self.control_bar.apply_tooltips(self.tr)
        self.playlist_panel.set_translator(self.tr)
        self.video_area.idle_canvas.set_hint(self.tr.t("app.idle_hint"), self.backend.display_name)
        self.video_area.set_drag_moves_window(bool(self.cfg.get("input.drag_video_moves_window", True)))

        self._hwdec_mode = str(self.cfg.get("video.hwdec", "auto-safe"))
        self.backend.set_hwdec(self._hwdec_mode)
        self.backend.apply_video_quality_settings(self.cfg.get("video", {}))

        self._audio_state.pitch_correction = bool(self.cfg.get("audio.pitch_correction", True))
        self._audio_state.normalizer = bool(self.cfg.get("audio.normalizer", self._audio_state.normalizer))
        self._audio_state.exclusive_mode = bool(self.cfg.get("audio.exclusive_mode", False))
        self._audio_state.spdif_passthrough = bool(self.cfg.get("audio.spdif_passthrough", False))
        self._audio_state.bit_perfect = bool(self.cfg.get("audio.bit_perfect", False))
        self._audio_state.audio_device = str(self.cfg.get("audio.audio_device", "auto"))
        if self._audio_state.bit_perfect or self._audio_state.spdif_passthrough:
            self._audio_state.volume = 100
        self.backend.apply_audio_state(self._audio_state)
        self.control_bar.set_volume_state(self._audio_state.volume, self._audio_state.muted)
        self.backend.apply_subtitle_state(self._sub_state, self.cfg.get("subtitles", {}))

        if not initial:
            fm = str(self.cfg.get("general.frame_mode", FRAME_MINIMAL))
            self._set_frame_style(fm)
            self._on_top_mode = str(self.cfg.get("general.always_on_top", ON_TOP_NEVER))
            self._sync_always_on_top()

        if self.tray_icon is not None:
            self.tray_icon.setVisible(bool(self.cfg.get("general.show_tray_icon", True)))

    def _update_window_title(self) -> None:
        tags: list[str] = []
        if self.backend.is_recording():
            tags.append("[REC ●]")
        if self._is_mini:
            tags.append(self.tr.t("app.mini_tag"))
        if not self.backend.is_idle() and self.backend.is_paused():
            tags.append(self.tr.t("app.paused_tag"))
        if abs(self._speed - 1.0) > 0.01:
            tags.append(f"[{self._speed:g}x]")

        if self._current_item is not None and self._current_item.is_cue_segment:
            name = self._current_item.title
            prefix = (" ".join(tags) + " ") if tags else ""
            full = f"{prefix}{name} - PotPlayer"
        elif self._current_path:
            name = Path(self._current_path).name if not is_url(self._current_path) else self._current_path
            prefix = (" ".join(tags) + " ") if tags else ""
            full = f"{prefix}{name} - PotPlayer"
        else:
            full = "PotPlayer"

        self.setWindowTitle(full)

    def _osd(self, text: str, duration_ms: Optional[int] = None) -> None:
        if not bool(self.cfg.get("playback.osd_enabled", True)):
            return
        ms = duration_ms if duration_ms is not None else int(self.cfg.get("playback.osd_duration_ms", 1800))
        self.video_area.show_osd(text, duration_ms=ms)

    def _restore_window_geometry(self) -> None:
        w = max(480, int(self.cfg.get("general.window_width", 1180)))
        h = max(300, int(self.cfg.get("general.window_height", 680)))
        self.resize(w, h)
        if bool(self.cfg.get("general.remember_window_geometry", True)):
            x = int(self.cfg.get("general.window_x", -1))
            y = int(self.cfg.get("general.window_y", -1))
            if x >= 0 and y >= 0:
                self.move(x, y)
            if bool(self.cfg.get("general.window_maximized", False)):
                self.showMaximized()

    def changeEvent(self, event) -> None:
        et = event.type()
        if et == QEvent.Type.WindowStateChange:
            if hasattr(self, "control_bar"):
                self.control_bar.set_maximized_icon(self.isMaximized())
                self.control_bar.set_fullscreen_icon(self.isFullScreen())
            if (
                self.isMinimized()
                and bool(self.cfg.get("general.minimize_to_tray", False))
                and self.tray_icon is not None
            ):
                QTimer.singleShot(0, self.hide)
        super().changeEvent(event)

    def closeEvent(self, event) -> None:
        # Save resume memory
        if self._current_path and self._duration > 0 and bool(self.cfg.get("playback.remember_position", True)):
            self.resume_store.update_position(self._current_path, self._position, self._duration)
            self.resume_store.save()

        # Save window geometry & layout state
        if bool(self.cfg.get("general.remember_window_geometry", True)) and not self.isFullScreen() and not self._is_mini:
            self.cfg.set("general.window_maximized", self.isMaximized())
            if not self.isMaximized():
                g = self.geometry()
                self.cfg.set("general.window_x", g.x())
                self.cfg.set("general.window_y", g.y())
                self.cfg.set("general.window_width", g.width())
                self.cfg.set("general.window_height", g.height())

        if self.playlist_panel.isVisible() and self._detached_pl_dialog is None:
            self.cfg.set("general.playlist_width", self.playlist_panel.width())
        self.cfg.save()
        self.playlist.save_state()

        if self._control_panel is not None:
            self._control_panel.close()
        if self._detached_pl_dialog is not None:
            self._detached_pl_dialog.close()
        if self.tray_icon is not None:
            self.tray_icon.hide()

        self._preview_popup.hide()
        self._thumb_worker.shutdown()
        self.backend.shutdown()
        super().closeEvent(event)
