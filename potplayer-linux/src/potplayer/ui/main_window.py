"""PotPlayerMainWindow: Slimmed runtime coordinator delegating menus, shortcuts & session lifecycle."""

from __future__ import annotations

import datetime
import os
import threading
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QEvent, QPoint, Qt, QTimer, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QMenu,
    QSplitter,
    QSystemTrayIcon,
)

from ..core.config import ConfigStore, get_config_dir, get_default_screenshots_dir
from ..core.constants import (
    FRAME_MINIMAL,
    MAX_SPEED,
    MEDIA_EXTENSIONS,
    MIN_SPEED,
    ON_TOP_ALWAYS,
    ON_TOP_NEVER,
    ON_TOP_WHILE_PLAYING,
    PLAYLIST_EXTENSIONS,
    REPEAT_SEQUENTIAL,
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
from ..core.mpris_service import MprisService
from ..core.playlist import (
    PlaylistItem,
    PlaylistManager,
    is_url,
    load_playlist_file,
    save_playlist_file,
)
from ..core.resume_store import ResumeStore
from ..engine import create_backend
from ..engine.thumbnails import (
    ThumbnailPreviewWorker,
    compose_storyboard_image,
    extract_storyboard_frames,
)
from .context_menu_builder import ContextMenuBuilder
from .control_panel import ControlPanelDialog
from .dialogs import JumpToTimeDialog, MediaInfoDialog, OpenUrlDialog
from .frameless_window import FramelessPotWindow
from .icons import pot_logo_icon
from .playlist_panel import PotPlaylistPanel
from .preferences_dialog import PreferencesDialog
from .seekbar import SeekPreviewPopup
from .session_controller import SessionController
from .shortcut_dispatcher import ShortcutDispatcher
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
    _storyboardFramesReady = Signal(object)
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
            gapless_audio=bool(self.cfg.get("audio.gapless_audio", True)),
        )
        self._sub_state = SubtitleState(
            visible=bool(self.cfg.get("subtitles.visible", True)),
            scale=float(self.cfg.get("subtitles.scale", 1.0)),
            pos_y=int(self.cfg.get("subtitles.pos_y", 96)),
        )

        # Focused collaborators
        self._shortcuts = ShortcutDispatcher(
            self,
            boss_key=str(self.cfg.get("general.boss_key", "F12") or "F12"),
        )
        self._menu_builder = ContextMenuBuilder(self)
        self._session = SessionController(self)

        # Window metadata & icon
        self.setWindowTitle("PotPlayer")
        self.setWindowIcon(pot_logo_icon(48))
        self.setMinimumSize(240, 160)

        # Instantiate media engine (libmpv -> GStreamer -> QtMultimedia -> Dummy)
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

        # Wayland-safe thumbnail preview overlay + worker
        self._preview_popup = SeekPreviewPopup(self)
        self._thumb_worker = ThumbnailPreviewWorker(self._on_thumb_worker_ready)
        self._thumbReady.connect(self._on_thumb_ready_gui)
        self._storyboardFramesReady.connect(self._on_storyboard_frames_ready, Qt.ConnectionType.QueuedConnection)
        self._coverArtReady.connect(self._on_cover_art_ready)

        # Optional standard Freedesktop MPRIS2 D-Bus media integration
        self._mpris = MprisService(
            on_play=self._mpris_play,
            on_pause=self._mpris_pause,
            on_play_pause=self.toggle_play_pause,
            on_stop=self.stop_playback,
            on_next=self.play_next,
            on_previous=self.play_previous,
            on_seek_us=lambda offset_us: self.seek_relative(float(offset_us) / 1_000_000.0),
            on_raise=self.restore_from_boss_or_tray,
            on_quit=self.close,
            on_set_volume=lambda vol: self.set_volume(int(round(vol * 100.0))),
        )
        self._mpris.start()

        # Apply saved theme, geometry & audio/sub defaults
        self._apply_live_preferences(initial=True)
        self._restore_window_geometry()
        self.control_bar.set_repeat_mode(self.playlist.repeat_mode)
        self._update_window_title()
        self._sync_mpris_state()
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

        # Video area interactions & immersive hover hooks (bottom bar only; zero top bar)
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
        cb.fullscreenClicked.connect(self.toggle_fullscreen)
        cb.screenshotClicked.connect(lambda: self.capture_frame(False))
        cb.recordClicked.connect(self.toggle_recording)
        cb.preferencesClicked.connect(self.show_preferences_dialog)
        cb.controlPanelClicked.connect(self.toggle_control_panel)
        cb.loopClicked.connect(self.toggle_loop_mode)
        cb.shuffleClicked.connect(self.toggle_shuffle_mode)
        cb.prevClicked.connect(self.play_previous)
        cb.playPauseClicked.connect(self.toggle_play_pause)
        cb.nextClicked.connect(self.play_next)
        cb.muteClicked.connect(self.toggle_mute)
        cb.volumeChanged.connect(self.set_volume)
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
        menu.addAction(self.tr.t("tray.show_restore"), self.restore_from_boss_or_tray)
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
    # Media Opening, Auto-Discovery, IPC & Drag-and-Drop (delegated)
    # ------------------------------------------------------------------
    def handle_ipc_message(self, payload: dict) -> None:
        self._session.handle_ipc_message(payload)

    def handle_dropped_paths(self, paths: list[str], replace_album: bool = True) -> None:
        self._session.handle_dropped_paths(paths, replace_album=replace_album)

    def open_targets(self, targets: list[str], replace_album: bool = True) -> None:
        self._session.open_targets(targets, replace_album=replace_album)

    def play_album_index(self, index: int) -> None:
        self._session.play_album_index(index)

    def _load_playlist_item(self, item: PlaylistItem) -> None:
        self._session.load_playlist_item(item)

    def _on_cover_art_ready(self, media_path: str, raw: bytes) -> None:
        if media_path != self._current_path:
            return
        img = QImage.fromData(raw)
        if not img.isNull():
            self.video_area.audio_canvas.set_cover_pixmap(QPixmap.fromImage(img))

    # ------------------------------------------------------------------
    # Backend Event Handlers
    # ------------------------------------------------------------------
    def _mpris_play(self) -> None:
        if self.backend.is_idle():
            self.toggle_play_pause()
        elif self.backend.is_paused():
            self.backend.play()

    def _mpris_pause(self) -> None:
        if not self.backend.is_idle() and not self.backend.is_paused():
            self.backend.pause()

    def _sync_mpris_state(self) -> None:
        if not hasattr(self, "_mpris"):
            return
        if self.backend.is_idle():
            status = "Stopped"
        elif self.backend.is_paused():
            status = "Paused"
        else:
            status = "Playing"
        item = self._current_item
        title = item.title if item is not None else (
            Path(self._current_path).stem if self._current_path else ""
        )
        artist = item.artist if item is not None else ""
        album = item.album if item is not None else ""
        pl = self.playlist.active_album
        has_many = len(pl.items) > 1
        self._mpris.update_state(
            playback_status=status,
            title=title,
            artist=artist,
            album=album,
            media_path=self._current_path,
            duration_sec=self._duration,
            position_sec=self._position,
            volume=(0.0 if self._audio_state.muted else self._audio_state.volume / 100.0),
            can_go_next=has_many,
            can_go_previous=has_many,
        )

    def _on_position_changed(self, pos: float) -> None:
        self._position = pos
        self.control_bar.set_time(self._position, self._duration)
        if hasattr(self, "_mpris"):
            self._mpris.update_state(position_sec=pos)

    def _on_duration_changed(self, dur: float) -> None:
        self._duration = dur
        cur = self.playlist.active_album.current_item()
        if cur is not None and dur > 0 and abs(cur.duration - dur) > 1.0:
            cur.duration = dur
            self.playlist_panel.refresh()
        self.control_bar.set_time(self._position, self._duration)
        self._sync_mpris_state()

    def _on_paused_changed(self, paused: bool) -> None:
        self._session.on_paused_changed(paused)
        self._sync_mpris_state()

    def _on_idle_changed(self, idle: bool) -> None:
        self._session.on_idle_changed(idle)
        self._sync_mpris_state()

    def _on_file_loaded(self, path: str) -> None:
        self._session.on_file_loaded(path)
        self._sync_mpris_state()

    def _on_eof_reached(self, reason: str) -> None:
        self._session.handle_eof_reached(reason)

    def _on_tracks_changed(self, tracks: list[TrackInfo]) -> None:
        self._tracks = tracks
        if self._control_panel is not None:
            self._control_panel.sync_subtitle(self._sub_state, self._tracks)

    def _on_chapters_changed(self, chapters: list[ChapterInfo]) -> None:
        self._chapters = chapters
        self.control_bar.seekbar.set_chapters(chapters)

    def _on_stats_updated(self, stats: MediaStats) -> None:
        self._session.on_stats_updated(stats)

    def _on_video_size_changed(self, w: int, h: int) -> None:
        self._session.on_video_size_changed(w, h)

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
        self._session.toggle_play_pause()

    def stop_playback(self) -> None:
        self._session.stop_playback()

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
        self._session.set_volume(vol)
        self._sync_mpris_state()

    def adjust_volume(self, delta: int) -> None:
        self.set_volume(self._audio_state.volume + delta)

    def toggle_mute(self) -> None:
        self._session.toggle_mute()
        self._sync_mpris_state()

    def apply_audio_state(self, state: AudioState, osd_msg: str = "") -> None:
        self._session.apply_audio_state(state, osd_msg=osd_msg)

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
        self._session.apply_video_adj(adj, osd_msg=osd_msg)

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

    def adjust_panscan(
        self,
        dzoom: float = 0.0,
        dsx: float = 0.0,
        dsy: float = 0.0,
        dpx: float = 0.0,
        dpy: float = 0.0,
    ) -> None:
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
        self._session.apply_sub_state(state, osd_msg=osd_msg)

    def adjust_subtitle_sync(self, delta: Optional[float]) -> None:
        self._sub_state.delay_sec = 0.0 if delta is None else round(self._sub_state.delay_sec + delta, 2)
        self.apply_sub_state(self._sub_state, osd_msg=self.tr.t("osd.sub_sync", val=self._sub_state.delay_sec))

    def cycle_track(self, kind: str) -> None:
        self._session.cycle_track(kind)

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
        self._session.toggle_recording()

    def toggle_loop_mode(self) -> None:
        self._session.toggle_loop_mode()

    def toggle_shuffle_mode(self) -> None:
        self._session.toggle_shuffle_mode()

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
        media_path = self._current_path
        duration = self._duration
        stem = Path(media_path).stem
        out = self._screenshots_dir() / f"{stem}_storyboard.png"
        self._osd("Generating 4×4 storyboard...")

        def _worker() -> None:
            frames = extract_storyboard_frames(media_path, duration, cols=4, rows=4)
            try:
                file_size = os.path.getsize(media_path)
            except OSError:
                file_size = 0
            try:
                self._storyboardFramesReady.emit(
                    {
                        "media_path": media_path,
                        "duration": duration,
                        "out_path": str(out),
                        "cols": 4,
                        "rows": 4,
                        "file_size": file_size,
                        "frames": frames,
                    }
                )
            except RuntimeError:
                pass

        threading.Thread(target=_worker, name="pot-storyboard-worker", daemon=True).start()

    def _on_storyboard_frames_ready(self, payload: dict) -> None:
        out_path = str(payload.get("out_path", ""))
        frames = payload.get("frames") or []
        ok = False
        if frames:
            ok = compose_storyboard_image(
                media_path=str(payload.get("media_path", "")),
                duration=float(payload.get("duration", 0.0)),
                frames=frames,
                out_path=out_path,
                cols=int(payload.get("cols", 4)),
                rows=int(payload.get("rows", 4)),
                file_size=int(payload.get("file_size", 0)),
            )
        self._on_storyboard_done(ok, out_path)

    def _on_storyboard_done(self, ok: bool, out_path: str) -> None:
        if ok:
            self._osd(f"Storyboard saved: {Path(out_path).name}", duration_ms=2600)
        else:
            self._osd("Storyboard failed (requires ffmpeg)", duration_ms=2600)

    # ------------------------------------------------------------------
    # Seekbar Hover Thumbnail Preview (Wayland-safe docked overlay + X11 popup)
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
        self._preview_popup.position_for_anchor(self, global_pt)

    def _on_seekbar_leave(self) -> None:
        self._hover_sec = -1.0
        self._preview_popup.hide()

    # ------------------------------------------------------------------
    # Window Modes & Full-Window Immersive Hover HUD
    # ------------------------------------------------------------------
    def toggle_fullscreen(self) -> None:
        self._session.toggle_fullscreen()

    def toggle_borderless_mode(self) -> None:
        self._session.toggle_borderless_mode()

    def toggle_mini_mode(self) -> None:
        self._session.toggle_mini_mode()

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
        if self.underMouse() or not self._session.should_auto_hide_hud():
            return
        self._hide_immersive_hud(force=True)

    def leaveEvent(self, event) -> None:
        if (
            not self._menu_open
            and not self.backend.is_idle()
            and not self.backend.is_paused()
            and self._session.should_auto_hide_hud()
        ):
            self._hide_immersive_hud(force=True)
        super().leaveEvent(event)

    def enterEvent(self, event) -> None:
        self._show_immersive_hud(auto_hide=True)
        super().enterEvent(event)

    def _show_immersive_hud(self, auto_hide: bool = True) -> None:
        self._session.show_immersive_hud(auto_hide=auto_hide)

    def _hide_immersive_hud(self, force: bool = False) -> None:
        self._session.hide_immersive_hud(force=force)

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
        self._session.sync_always_on_top()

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
        self._session.fit_window_to_video(
            video_w,
            video_h,
            scale=scale,
            force_normal=force_normal,
            overflow_ratio=overflow_ratio,
        )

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
        self._session.trigger_boss_key()

    def restore_from_boss_or_tray(self) -> None:
        self._session.restore_from_boss_or_tray()

    # ------------------------------------------------------------------
    # Panels & Dialogs
    # ------------------------------------------------------------------
    def toggle_playlist_panel(self) -> None:
        self._session.toggle_playlist_panel()

    def toggle_playlist_detached(self) -> None:
        self._session.toggle_playlist_detached()

    def toggle_control_panel(self) -> None:
        self._session.toggle_control_panel()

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
        self._session.set_stats_visible(not self._stats_visible)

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
        self._session.show_bookmark_manager()

    def set_repeat_mode(self, mode: str) -> None:
        self.playlist.repeat_mode = mode
        self.cfg.set("playback.repeat_mode", mode, autosave=True)
        self.control_bar.set_repeat_mode(mode)
        self.playlist_panel.refresh()

    # ------------------------------------------------------------------
    # Context Menu & Small Action Helpers (delegated to ContextMenuBuilder)
    # ------------------------------------------------------------------
    def show_context_menu(self, global_pos: QPoint) -> None:
        menu = self._menu_builder.build_main_menu()
        self._menu_open = True
        try:
            menu.exec(global_pos)
        finally:
            self._menu_open = False
            if not self.backend.is_idle() and not self.backend.is_paused():
                self._show_immersive_hud(auto_hide=True)

    def _populate_subtitle_menu(self, m_sub: QMenu) -> None:
        self._menu_builder.populate_subtitle_menu(m_sub)

    def _show_subtitle_quick_menu(self, global_pt: QPoint) -> None:
        m = QMenu(self)
        self._populate_subtitle_menu(m)
        m.exec(global_pt)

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
        self._session.set_frame_style(mode)

    # ------------------------------------------------------------------
    # Mouse & Keyboard Handling (delegated to ShortcutDispatcher)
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
        if self._shortcuts.dispatch(event):
            return
        super().keyPressEvent(event)

    # ------------------------------------------------------------------
    # Preferences Sync, Title, OSD & Lifecycle
    # ------------------------------------------------------------------
    def _apply_live_preferences(self, initial: bool = False) -> None:
        self._session.apply_live_preferences(initial=initial)

    def _update_window_title(self) -> None:
        self._session.update_window_title()

    def _osd(self, text: str, duration_ms: Optional[int] = None) -> None:
        if not bool(self.cfg.get("playback.osd_enabled", True)):
            return
        ms = duration_ms if duration_ms is not None else int(self.cfg.get("playback.osd_duration_ms", 1800))
        self.video_area.show_osd(text, duration_ms=ms)

    def _restore_window_geometry(self) -> None:
        self._session.restore_window_geometry()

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
        self._session.save_session_on_close()

        if self._control_panel is not None:
            self._control_panel.close()
        if self._detached_pl_dialog is not None:
            self._detached_pl_dialog.close()
        if self.tray_icon is not None:
            self.tray_icon.hide()

        if hasattr(self, "_mpris"):
            self._mpris.stop()
        self._preview_popup.hide()
        self._thumb_worker.shutdown()
        self.backend.shutdown()
        super().closeEvent(event)
