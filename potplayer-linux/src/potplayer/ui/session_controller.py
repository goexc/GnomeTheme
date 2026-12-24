"""Playback, playlist, window mode, boss-key, and live preferences session controller."""

from __future__ import annotations

import datetime
import threading
import time
from pathlib import Path
from typing import Any, Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QDialog, QVBoxLayout

from ..core.constants import (
    AUDIO_EXTENSIONS,
    DISCOVER_SIMILAR,
    EOF_CLOSE_APP,
    EOF_REPEAT_ALL,
    FRAME_BORDERLESS,
    FRAME_MINIMAL,
    ON_TOP_ALWAYS,
    ON_TOP_NEVER,
    ON_TOP_WHILE_PLAYING,
    REPEAT_ALL,
    REPEAT_ONE,
    REPEAT_SEQUENTIAL,
    REPEAT_SHUFFLE,
    SUBTITLE_EXTENSIONS,
)
from ..core.media_types import AudioState, MediaStats, SubtitleState, VideoAdjustments, format_timecode
from ..core.playlist import PlaylistItem, is_url
from ..core.window_sizing import (
    compute_centered_window_pos,
    compute_usable_screen_size,
    compute_video_window_size,
)
from ..engine.thumbnails import extract_cover_art_bytes
from .control_panel import ControlPanelDialog
from .dialogs import BookmarkManagerDialog
from .theme import build_stylesheet


class SessionController:
    """Coordinates media loading, EOF flow, window/HUD modes, boss key, and live preferences."""

    def __init__(self, window: Any) -> None:
        self._win = window

    # ------------------------------------------------------------------
    # Media Opening, IPC & Playlist Loading
    # ------------------------------------------------------------------
    def handle_ipc_message(self, payload: dict) -> None:
        self.restore_from_boss_or_tray()
        paths = payload.get("paths") or []
        enqueue = bool(payload.get("enqueue", False))
        if paths:
            self.handle_dropped_paths(paths, replace_album=not enqueue)

    def handle_dropped_paths(self, paths: list[str], replace_album: bool = True) -> None:
        win = self._win
        if not paths:
            return
        sub_paths = [p for p in paths if not is_url(p) and Path(p).suffix.lower() in SUBTITLE_EXTENSIONS]
        media_paths = [p for p in paths if p not in sub_paths]

        if sub_paths and not win.backend.is_idle():
            for sp in sub_paths:
                win.backend.add_external_subtitle(sp)
            win._osd(f"Subtitle loaded: {Path(sub_paths[-1]).name}")

        if media_paths:
            self.open_targets(media_paths, replace_album=replace_album)

    def open_targets(self, targets: list[str], replace_album: bool = True) -> None:
        win = self._win
        mode = str(win.cfg.get("playback.auto_discover_siblings", DISCOVER_SIMILAR))
        item = win.playlist.open_targets(targets, discover_mode=mode, replace_album=replace_album)
        win.playlist_panel.refresh()
        win.playlist.save_state()
        if item is not None:
            if not is_url(item.path):
                win.cfg.set("general.last_open_dir", str(Path(item.path).parent))
            self.load_playlist_item(item)

    def play_album_index(self, index: int) -> None:
        win = self._win
        album = win.playlist.active_album
        if 0 <= index < len(album.items):
            album.current_index = index
            win.playlist_panel.refresh()
            self.load_playlist_item(album.items[index])

    def load_playlist_item(self, item: PlaylistItem) -> None:
        win = self._win
        # Save outgoing file's resume progress before switching (skip CUE whole-disc slices)
        if (
            win._current_path
            and win._duration > 0
            and not (win._current_item and win._current_item.is_cue_segment)
            and bool(win.cfg.get("playback.remember_position", True))
        ):
            win.resume_store.update_position(win._current_path, win._position, win._duration)
            win.resume_store.save()

        win._current_path = item.path
        win._current_item = item
        win._cover_art_requested_path = ""
        win._ab_a = None
        win._ab_b = None
        win._pending_video_fit = True
        win._thumb_worker.clear_cache()

        start_sec = item.start_sec if item.is_cue_segment else 0.0
        end_sec = item.end_sec if item.is_cue_segment else 0.0
        if not item.is_cue_segment and bool(win.cfg.get("playback.remember_position", True)):
            start_sec = win.resume_store.get_resume_position(item.path)

        paused = not bool(win.cfg.get("playback.auto_play_on_open", True))
        win.cfg.add_recent_file(item.path)
        win.video_area.audio_canvas.set_cover_pixmap(None)
        win.video_area.audio_canvas.set_metadata(item.title, item.artist, item.album)
        win.video_area.set_audio_mode(False)

        win.backend.load(item.path, start_time=start_sec, paused=paused, end_time=end_sec)
        win.backend.set_speed(win._speed)
        win.backend.apply_audio_state(win._audio_state)
        win.backend.apply_video_adjustments(win._video_adj)
        win.backend.apply_subtitle_state(win._sub_state, win.cfg.get("subtitles", {}))

        bms = win.resume_store.get_bookmarks(item.path)
        win.control_bar.seekbar.set_bookmarks(bms)
        win.control_bar.seekbar.set_ab_loop(None, None)
        win._update_window_title()

        if not item.is_cue_segment and start_sec > 0:
            win._osd(win.tr.t("osd.resumed", t=format_timecode(start_sec)))

        # Avoid spawning an extra ffmpeg process on video files (prevents CPU contention on 4K/8K open).
        # Eagerly extract cover art only for known audio files/CUE slices; extensionless audio files are
        # fetched lazily in on_stats_updated() once the backend confirms stats.is_audio_only.
        if not is_url(item.path) and (
            item.is_cue_segment or Path(item.path).suffix.lower() in AUDIO_EXTENSIONS
        ):
            self._request_cover_art_async(item.path)

    def _request_cover_art_async(self, media_path: str) -> None:
        win = self._win
        if not media_path or is_url(media_path):
            return
        if getattr(win, "_cover_art_requested_path", "") == media_path:
            return
        win._cover_art_requested_path = media_path

        def _fetch_art() -> None:
            raw = extract_cover_art_bytes(media_path)
            if raw:
                win._coverArtReady.emit(media_path, raw)

        threading.Thread(target=_fetch_art, name="pot-cover-art", daemon=True).start()

    def handle_eof_reached(self, reason: str) -> None:
        win = self._win
        if reason != "eof":
            return
        if win._current_path and win._duration > 0:
            win.resume_store.update_position(win._current_path, win._duration, win._duration)
            win.resume_store.save()

        nxt = win.playlist.active_album.next_index(win.playlist.repeat_mode, manual=False)
        if nxt >= 0:
            self.play_album_index(nxt)
            return

        eof_action = str(win.cfg.get("playback.eof_action", "stop"))
        if eof_action == EOF_REPEAT_ALL and win.playlist.active_album.items:
            self.play_album_index(0)
        elif eof_action == EOF_CLOSE_APP:
            win.close()
        else:
            win.stop_playback()

    # ------------------------------------------------------------------
    # Frame Mode, Immersive HUD, Boss Key & Always-on-Top
    # ------------------------------------------------------------------
    def should_auto_hide_hud(self) -> bool:
        win = self._win
        if win._frame_mode == FRAME_BORDERLESS:
            return True
        if win.isFullScreen():
            return bool(win.cfg.get("video.auto_hide_controls_fs", True))
        return bool(win.cfg.get("video.auto_hide_controls_fs", True))

    def set_frame_style(self, mode: str) -> None:
        win = self._win
        normalized = FRAME_BORDERLESS if mode == FRAME_BORDERLESS else FRAME_MINIMAL
        win._frame_mode = normalized
        win.cfg.set("general.frame_mode", normalized, autosave=True)
        win.set_borderless_frame(normalized == FRAME_BORDERLESS)
        if not win.backend.is_idle() and not win.backend.is_paused():
            if normalized == FRAME_BORDERLESS:
                self.hide_immersive_hud(force=True)
            else:
                self.show_immersive_hud(auto_hide=self.should_auto_hide_hud())

    def toggle_borderless_mode(self) -> None:
        win = self._win
        nxt = FRAME_MINIMAL if win._frame_mode == FRAME_BORDERLESS else FRAME_BORDERLESS
        self.set_frame_style(nxt)

    def show_immersive_hud(self, auto_hide: bool = True) -> None:
        win = self._win
        if auto_hide and (time.monotonic() - win._last_hud_hide_ts) < 0.25:
            return
        win.video_area.unsetCursor()
        win.video_area.set_hud_visible(True)
        if auto_hide and self.should_auto_hide_hud() and not win.backend.is_paused() and not win.backend.is_idle():
            delay = int(win.cfg.get("video.auto_hide_delay_ms", 2400))
            win._hud_timer.start(max(900, delay))
        else:
            win._hud_timer.stop()

    def hide_immersive_hud(self, force: bool = False) -> None:
        win = self._win
        if win._menu_open or win.backend.is_paused() or win.backend.is_idle():
            return
        if not force and not self.should_auto_hide_hud():
            return
        if not force and win.video_area.is_pointer_over_hud():
            win._hud_timer.start(1200)
            return
        win._hud_timer.stop()
        win._last_hud_hide_ts = time.monotonic()
        win._preview_popup.hide()
        win.video_area.set_hud_visible(False)
        if win.underMouse():
            win.video_area.setCursor(Qt.CursorShape.BlankCursor)
        else:
            win.video_area.unsetCursor()

    def trigger_boss_key(self) -> None:
        win = self._win
        if not win._boss_hidden:
            win._boss_hidden = True
            win._was_playing_before_boss = not win.backend.is_idle() and not win.backend.is_paused()
            if win._was_playing_before_boss:
                win.backend.pause()
            win.backend.set_mute(True)
            if win._control_panel and win._control_panel.isVisible():
                win._control_panel.hide()
            if win._detached_pl_dialog and win._detached_pl_dialog.isVisible():
                win._detached_pl_dialog.hide()
            if win.tray_icon is not None and not win.tray_icon.isVisible():
                win.tray_icon.show()
            win.hide()
        else:
            self.restore_from_boss_or_tray()

    def restore_from_boss_or_tray(self) -> None:
        win = self._win
        win._boss_hidden = False
        win.backend.set_mute(win._audio_state.muted)
        win.show()
        if win.isMinimized():
            win.showNormal()
        win.activateWindow()
        win.raise_()

    def sync_always_on_top(self) -> None:
        win = self._win
        want = win._is_mini or (
            win._on_top_mode == ON_TOP_ALWAYS
            or (
                win._on_top_mode == ON_TOP_WHILE_PLAYING
                and not win.backend.is_idle()
                and not win.backend.is_paused()
            )
        )
        win._apply_window_on_top_flag(want)

    # ------------------------------------------------------------------
    # Window Sizing, Stats Polling Throttle & Live Preferences Sync
    # ------------------------------------------------------------------
    def set_stats_visible(self, visible: bool) -> None:
        win = self._win
        win._stats_visible = bool(visible)
        win.backend.set_stats_polling_enabled(win._stats_visible)
        if win._stats_visible:
            win._on_stats_updated(win.backend.get_stats())
        win.video_area.set_stats_visible(win._stats_visible)

    def fit_window_to_video(
        self,
        video_w: int,
        video_h: int,
        *,
        scale: float = 1.0,
        force_normal: bool = False,
        overflow_ratio: Optional[float] = None,
    ) -> None:
        win = self._win
        if video_w <= 0 or video_h <= 0:
            return
        if win.isFullScreen() or win.isMaximized():
            if force_normal:
                win.showNormal()
                win._is_fullscreen = False
                win.control_bar.set_fullscreen_icon(False)
                win._sync_frame_margins()
            else:
                return

        screen = win.screen() or QApplication.primaryScreen()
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

        if win._is_mini:
            mw = max(280, win.width())
            mh = max(160, int(round(mw * video_h / float(video_w))))
            if mh > usable_h - 40:
                mh = max(160, usable_h - 40)
                mw = max(240, int(round(mh * video_w / float(video_h))))
            win.resize(mw, mh)
            return

        margins = win._outer_layout.contentsMargins()
        chrome_w = margins.left() + margins.right()
        chrome_h = margins.top() + margins.bottom()
        pl_docked = win.playlist_panel.isVisible() and win._detached_pl_dialog is None
        pl_w = 0
        if pl_docked:
            pl_w = win.playlist_panel.width() or max(240, int(win.cfg.get("general.playlist_width", 300)))
            chrome_w += pl_w + max(0, win.splitter.handleWidth())

        ratio = (
            float(overflow_ratio)
            if overflow_ratio is not None
            else float(win.cfg.get("video.max_auto_resize_ratio", 0.90))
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

        cur_g = win.geometry()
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
            anchor_to_current_center=win.isVisible(),
        )
        win.resize(fitted.window_w, fitted.window_h)
        win.move(nx, ny)
        if pl_docked:
            win.splitter.setSizes([fitted.video_w, pl_w])

    def apply_live_preferences(self, initial: bool = False) -> None:
        win = self._win
        win.tr.set_language(str(win.cfg.get("general.language", "auto")))
        accent = str(win.cfg.get("general.accent_color", "#f0b90b"))
        app = QApplication.instance()
        if app is not None:
            app.setStyleSheet(build_stylesheet(accent))

        win.control_bar.set_accent(accent)
        win.video_area.audio_canvas.set_accent(accent)
        win.control_bar.vol_slider.set_max_volume(int(win.cfg.get("audio.volume_max", 200)))
        win.control_bar.apply_tooltips(win.tr)
        win.playlist_panel.set_translator(win.tr)
        win.video_area.idle_canvas.set_hint(win.tr.t("app.idle_hint"), win.backend.display_name)
        win.video_area.set_drag_moves_window(bool(win.cfg.get("input.drag_video_moves_window", True)))

        # Wire Boss Key live from general.boss_key
        boss_key = str(win.cfg.get("general.boss_key", "F12") or "F12")
        if hasattr(win, "_shortcuts"):
            win._shortcuts.set_boss_key(boss_key)

        # Wire Video & H/W settings
        win._hwdec_mode = str(win.cfg.get("video.hwdec", "auto-safe"))
        win.backend.set_hwdec(win._hwdec_mode)
        win.backend.apply_video_quality_settings(win.cfg.get("video", {}))

        # Wire Audio settings including gapless_audio
        win._audio_state.pitch_correction = bool(win.cfg.get("audio.pitch_correction", True))
        win._audio_state.normalizer = bool(win.cfg.get("audio.normalizer", win._audio_state.normalizer))
        win._audio_state.exclusive_mode = bool(win.cfg.get("audio.exclusive_mode", False))
        win._audio_state.spdif_passthrough = bool(win.cfg.get("audio.spdif_passthrough", False))
        win._audio_state.bit_perfect = bool(win.cfg.get("audio.bit_perfect", False))
        win._audio_state.audio_device = str(win.cfg.get("audio.audio_device", "auto"))
        win._audio_state.gapless_audio = bool(win.cfg.get("audio.gapless_audio", True))
        if win._audio_state.bit_perfect or win._audio_state.spdif_passthrough:
            win._audio_state.volume = 100
        win.backend.apply_audio_state(win._audio_state)
        win.backend.set_gapless_audio(win._audio_state.gapless_audio)
        win.control_bar.set_volume_state(win._audio_state.volume, win._audio_state.muted)

        # Wire Subtitle style, codepage & auto_load
        win.backend.apply_subtitle_state(win._sub_state, win.cfg.get("subtitles", {}))

        # Wire frame_mode & always_on_top
        fm = win._frame_mode if initial else str(win.cfg.get("general.frame_mode", FRAME_MINIMAL))
        win.set_borderless_frame(fm == FRAME_BORDERLESS)
        if not initial:
            self.set_frame_style(fm)
            win._on_top_mode = str(win.cfg.get("general.always_on_top", ON_TOP_NEVER))
            self.sync_always_on_top()

        if win.tray_icon is not None:
            win.tray_icon.setVisible(bool(win.cfg.get("general.show_tray_icon", True)))

    def restore_window_geometry(self) -> None:
        win = self._win
        w = max(480, int(win.cfg.get("general.window_width", 1180)))
        h = max(300, int(win.cfg.get("general.window_height", 680)))
        win.resize(w, h)
        if bool(win.cfg.get("general.remember_window_geometry", True)):
            x = int(win.cfg.get("general.window_x", -1))
            y = int(win.cfg.get("general.window_y", -1))
            if x >= 0 and y >= 0:
                win.move(x, y)
            if bool(win.cfg.get("general.window_maximized", False)):
                win.showMaximized()

    def save_session_on_close(self) -> None:
        win = self._win
        if win._current_path and win._duration > 0 and bool(win.cfg.get("playback.remember_position", True)):
            win.resume_store.update_position(win._current_path, win._position, win._duration)
            win.resume_store.save()

        if bool(win.cfg.get("general.remember_window_geometry", True)) and not win.isFullScreen() and not win._is_mini:
            win.cfg.set("general.window_maximized", win.isMaximized())
            if not win.isMaximized():
                g = win.geometry()
                win.cfg.set("general.window_x", g.x())
                win.cfg.set("general.window_y", g.y())
                win.cfg.set("general.window_width", g.width())
                win.cfg.set("general.window_height", g.height())

        if win.playlist_panel.isVisible() and win._detached_pl_dialog is None:
            win.cfg.set("general.playlist_width", win.playlist_panel.width())
        win.cfg.save()
        win.playlist.save_state()

    # ------------------------------------------------------------------
    # Backend State Events, Playback/Stream State & Panel Wiring
    # ------------------------------------------------------------------
    def on_paused_changed(self, paused: bool) -> None:
        win = self._win
        win.control_bar.set_playing(not paused and not win.backend.is_idle())
        self.update_window_title()
        self.sync_always_on_top()
        if paused:
            self.show_immersive_hud(auto_hide=False)
        elif not win.backend.is_idle():
            if win.underMouse() or not self.should_auto_hide_hud():
                self.show_immersive_hud(auto_hide=True)
            else:
                self.hide_immersive_hud(force=True)

    def on_idle_changed(self, idle: bool) -> None:
        win = self._win
        win.video_area.set_idle(idle)
        win.control_bar.set_playing(not idle and not win.backend.is_paused())
        if idle:
            if win.backend.is_recording():
                win.backend.stop_recording()
                win.control_bar.set_recording(False)
            win.control_bar.seekbar.set_ab_loop(None, None)
            win.control_bar.seekbar.set_chapters([])
            win.control_bar.seekbar.set_bookmarks([])
            self.show_immersive_hud(auto_hide=False)
        self.update_window_title()
        self.sync_always_on_top()

    def on_file_loaded(self, _path: str) -> None:
        win = self._win
        win.video_area.set_idle(False)
        playing = not win.backend.is_paused()
        win.control_bar.set_playing(playing)
        self.on_stats_updated(win.backend.get_stats())
        self.update_window_title()
        win._sync_control_panel()
        if playing:
            if win.underMouse() or not self.should_auto_hide_hud():
                self.show_immersive_hud(auto_hide=True)
            else:
                self.hide_immersive_hud(force=True)

    def on_stats_updated(self, stats: MediaStats) -> None:
        win = self._win
        win._last_stats = stats
        if not win.backend.is_idle():
            win.video_area.set_audio_mode(stats.is_audio_only)
            if stats.is_audio_only:
                if win._current_path and not is_url(win._current_path):
                    self._request_cover_art_async(win._current_path)
                it = win._current_item
                fb_title = it.title if (it and it.is_cue_segment) else ""
                fb_artist = it.artist if it else ""
                fb_album = it.album if it else ""
                win.video_area.audio_canvas.update_from_stats(
                    stats,
                    fallback_title=fb_title,
                    fallback_artist=fb_artist,
                    fallback_album=fb_album,
                )
        if win._stats_visible:
            sub_lbl = "Hidden" if not win._sub_state.visible else (
                next((t.display_label() for t in win._tracks if t.kind == "sub" and t.selected), "None")
            )
            win.video_area.stats_overlay.update_stats(stats, subtitle_label=sub_lbl)

    def on_video_size_changed(self, w: int, h: int) -> None:
        win = self._win
        if w <= 0 or h <= 0:
            return
        win._video_w = w
        win._video_h = h
        if not bool(win.cfg.get("video.auto_resize_window", True)):
            win._pending_video_fit = False
            return
        if win._pending_video_fit or (w, h) != win._last_fitted_video_size:
            win._pending_video_fit = False
            win._last_fitted_video_size = (w, h)
            self.fit_window_to_video(w, h)

    def toggle_play_pause(self) -> None:
        win = self._win
        if win.backend.is_idle():
            cur = win.playlist.active_album.current_item()
            if cur is not None:
                self.load_playlist_item(cur)
            elif win.playlist.active_album.items:
                self.play_album_index(0)
            else:
                win.dialog_open_files()
            return
        win.backend.toggle_pause()
        will_pause = not win.backend.is_paused()
        win._osd(win.tr.t("osd.pause" if will_pause else "osd.play"))

    def stop_playback(self) -> None:
        win = self._win
        if win._current_path and win._duration > 0 and bool(win.cfg.get("playback.remember_position", True)):
            win.resume_store.update_position(win._current_path, win._position, win._duration)
            win.resume_store.save()
        win.backend.stop()
        win._position = 0.0
        win._duration = 0.0
        win._pending_video_fit = False
        win._last_fitted_video_size = (0, 0)
        win.control_bar.set_time(0.0, 0.0)
        win._osd(win.tr.t("osd.stop"))

    def set_volume(self, vol: int) -> None:
        win = self._win
        if win._audio_state.bit_perfect or win._audio_state.spdif_passthrough:
            win._audio_state.volume = 100
            win.control_bar.set_volume_state(100, win._audio_state.muted)
            win._osd("Bit-Perfect / Passthrough: 100% Unity Volume Locked")
            return
        max_v = int(win.cfg.get("audio.volume_max", 200))
        clamped = max(0, min(max_v, int(vol)))
        win._audio_state.volume = clamped
        if clamped > 0 and win._audio_state.muted:
            win._audio_state.muted = False
        win.backend.set_volume(clamped)
        win.backend.set_mute(win._audio_state.muted)
        win.control_bar.set_volume_state(clamped, win._audio_state.muted)
        win.cfg.set("audio.volume", clamped)
        win.cfg.set("audio.muted", win._audio_state.muted)
        win._osd(win.tr.t("osd.volume", val=clamped))

    def toggle_mute(self) -> None:
        win = self._win
        win._audio_state.muted = not win._audio_state.muted
        win.backend.set_mute(win._audio_state.muted)
        win.control_bar.set_volume_state(win._audio_state.volume, win._audio_state.muted)
        win.cfg.set("audio.muted", win._audio_state.muted)
        win._osd(
            win.tr.t("osd.muted")
            if win._audio_state.muted
            else win.tr.t("osd.unmuted", val=win._audio_state.volume)
        )

    def apply_audio_state(self, state: AudioState, osd_msg: str = "") -> None:
        win = self._win
        win._audio_state = state
        win.backend.apply_audio_state(state)
        win.control_bar.set_volume_state(state.volume, state.muted)
        win.cfg.set("audio.eq_enabled", state.eq_enabled)
        win.cfg.set("audio.eq_preset", state.eq_preset)
        win.cfg.set("audio.eq_gains", list(state.eq_gains))
        win.cfg.set("audio.normalizer", state.normalizer)
        win._sync_control_panel()
        if osd_msg:
            win._osd(osd_msg)

    def apply_video_adj(self, adj: VideoAdjustments, osd_msg: str = "") -> None:
        win = self._win
        win._video_adj = adj
        win.backend.apply_video_adjustments(adj)
        win._sync_control_panel()
        if osd_msg:
            win._osd(osd_msg)

    def apply_sub_state(self, state: SubtitleState, osd_msg: str = "") -> None:
        win = self._win
        win._sub_state = state
        win.backend.apply_subtitle_state(state, win.cfg.get("subtitles", {}))
        win.cfg.set("subtitles.visible", state.visible)
        win.cfg.set("subtitles.scale", state.scale)
        win.cfg.set("subtitles.pos_y", state.pos_y)
        win._sync_control_panel()
        if osd_msg:
            win._osd(osd_msg)

    def cycle_track(self, kind: str) -> None:
        win = self._win
        subset = [t for t in win._tracks if t.kind == kind]
        if not subset:
            win._osd(f"No {kind} tracks available")
            return
        cur_idx = next((i for i, t in enumerate(subset) if t.selected), -1)
        nxt = subset[(cur_idx + 1) % len(subset)]
        if kind == "audio":
            win.backend.set_audio_track(nxt.track_id)
        elif kind == "sub":
            win._sub_state.primary_sid = nxt.track_id
            win._sub_state.visible = True
            win.backend.set_subtitle_track(nxt.track_id)
            self.apply_sub_state(win._sub_state)
        elif kind == "video":
            win.backend.set_video_track(nxt.track_id)
        win._osd(f"{kind.title()}: {nxt.display_label()}")

    def toggle_recording(self) -> None:
        win = self._win
        if win.backend.is_recording():
            saved = win.backend.stop_recording()
            win.control_bar.set_recording(False)
            self.update_window_title()
            name = Path(saved).name if saved else ""
            win._osd(win.tr.t("osd.record_saved", path=name), 2600)
            return
        if win.backend.is_idle():
            win._osd(win.tr.t("osd.record_need_video"))
            return
        rec_dir = Path.home() / "Videos" / "PotPlayer"
        try:
            rec_dir.mkdir(parents=True, exist_ok=True)
        except OSError:
            rec_dir = win._screenshots_dir()
        stem = Path(win._current_path).stem if win._current_path and not is_url(win._current_path) else "stream"
        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        out = rec_dir / f"{stem}_rec_{ts}.mkv"
        if win.backend.start_recording(str(out)):
            win.control_bar.set_recording(True)
            self.update_window_title()
            win._osd(win.tr.t("osd.record_started", path=out.name))
        else:
            win._osd(win.tr.t("osd.record_unsupported"))

    def toggle_loop_mode(self) -> None:
        win = self._win
        cur = win.playlist.repeat_mode
        if cur == REPEAT_ALL:
            nxt, lbl = REPEAT_ONE, win.tr.t("menu.order_one")
        elif cur == REPEAT_ONE:
            nxt, lbl = REPEAT_SEQUENTIAL, win.tr.t("menu.order_seq")
        else:
            nxt, lbl = REPEAT_ALL, win.tr.t("menu.order_all")
        win.set_repeat_mode(nxt)
        win._osd(f"{win.tr.t('menu.order')}: {lbl}")

    def toggle_shuffle_mode(self) -> None:
        win = self._win
        nxt = REPEAT_SEQUENTIAL if win.playlist.repeat_mode == REPEAT_SHUFFLE else REPEAT_SHUFFLE
        win.set_repeat_mode(nxt)
        lbl = win.tr.t("menu.order_shuffle") if nxt == REPEAT_SHUFFLE else win.tr.t("menu.order_seq")
        win._osd(f"{win.tr.t('menu.order')}: {lbl}")

    def toggle_fullscreen(self) -> None:
        win = self._win
        if win._is_mini:
            self.toggle_mini_mode()
        if win.isFullScreen():
            win.showNormal()
            win._is_fullscreen = False
            win.control_bar.set_fullscreen_icon(False)
            win._sync_frame_margins()
        else:
            win._is_fullscreen = True
            win.showFullScreen()
            win.control_bar.set_fullscreen_icon(True)
            win._sync_frame_margins()
        if not win.backend.is_idle() and not win.backend.is_paused():
            self.show_immersive_hud(auto_hide=True)

    def toggle_mini_mode(self) -> None:
        win = self._win
        if win.isFullScreen():
            self.toggle_fullscreen()
        if win._is_mini:
            win._is_mini = False
            win._sync_frame_margins()
            if win._pre_mini_geometry is not None:
                win.setGeometry(win._pre_mini_geometry)
            self.sync_always_on_top()
        else:
            win._pre_mini_geometry = win.geometry()
            win._is_mini = True
            win.playlist_panel.hide()
            win._sync_frame_margins()
            aspect = win._video_w / float(max(1, win._video_h))
            mw = 440
            mh = max(220, int(round(mw / aspect)))
            win.resize(mw, mh)
            win._apply_window_on_top_flag(True)
        self.update_window_title()

    def toggle_playlist_panel(self) -> None:
        win = self._win
        if win._detached_pl_dialog is not None:
            vis = not win._detached_pl_dialog.isVisible()
            win._detached_pl_dialog.setVisible(vis)
            return
        vis = not win.playlist_panel.isVisible()
        win.playlist_panel.setVisible(vis)
        if vis:
            pl_w = max(240, int(win.cfg.get("general.playlist_width", 300)))
            win.splitter.setSizes([max(260, win.width() - pl_w), pl_w])
        win.cfg.set("general.playlist_visible", vis, autosave=True)

    def toggle_playlist_detached(self) -> None:
        win = self._win
        if win._detached_pl_dialog is None:
            dlg = QDialog(win)
            dlg.setWindowTitle(f"PotPlayer — {win.tr.t('pl.title')} (F6)")
            dlg.setWindowFlags(Qt.WindowType.Tool)
            dlg.resize(340, 520)
            lay = QVBoxLayout(dlg)
            lay.setContentsMargins(0, 0, 0, 0)
            win.playlist_panel.setParent(dlg)
            lay.addWidget(win.playlist_panel)
            win.playlist_panel.show()
            dlg.show()
            win._detached_pl_dialog = dlg
        else:
            dlg = win._detached_pl_dialog
            win._detached_pl_dialog = None
            win.playlist_panel.setParent(win.splitter)
            win.splitter.addWidget(win.playlist_panel)
            win.playlist_panel.show()
            dlg.close()
            dlg.deleteLater()

    def toggle_control_panel(self) -> None:
        win = self._win
        if win._control_panel is None:
            cp = ControlPanelDialog(win.tr, win)
            cp.videoAdjusted.connect(lambda adj: win.apply_video_adj(adj))
            cp.audioAdjusted.connect(lambda st: win.apply_audio_state(st))
            cp.subtitleAdjusted.connect(lambda st: win.apply_sub_state(st))
            cp.primarySubSelected.connect(win._select_primary_sub)
            cp.secondarySubSelected.connect(win._select_secondary_sub)
            cp.loadSubRequested.connect(win.dialog_load_subtitle)
            cp.speedRequested.connect(win.set_speed)
            cp.abSetARequested.connect(win.set_ab_point_a)
            cp.abSetBRequested.connect(win.set_ab_point_b)
            cp.abClearRequested.connect(win.clear_ab_loop)
            cp.bookmarkAddRequested.connect(win.add_bookmark_now)
            cp.bookmarkJumpRequested.connect(lambda s: win.backend.seek(s, exact=False))
            cp.bookmarkDeleteRequested.connect(win._delete_bookmark_index)
            cp.finished.connect(lambda _=0: win.control_bar.cp_btn.setChecked(False))
            win._control_panel = cp

        if win._control_panel.isVisible():
            win._control_panel.hide()
            win.control_bar.cp_btn.setChecked(False)
        else:
            win._sync_control_panel()
            win._control_panel.show()
            win._control_panel.raise_()
            win.control_bar.cp_btn.setChecked(True)

    def show_bookmark_manager(self) -> None:
        win = self._win
        if not win._current_path:
            return
        bms = win.resume_store.get_bookmarks(win._current_path)
        dlg = BookmarkManagerDialog(bms, win._position, win.tr, win)
        dlg.jumpRequested.connect(lambda s: win.backend.seek(s, exact=False))

        def _on_add(lbl: str) -> None:
            win.add_bookmark_now(lbl)
            dlg.set_bookmarks(win.resume_store.get_bookmarks(win._current_path))

        def _on_del(idx: int) -> None:
            win._delete_bookmark_index(idx)
            dlg.set_bookmarks(win.resume_store.get_bookmarks(win._current_path))

        def _on_clr() -> None:
            win.resume_store.clear_bookmarks(win._current_path)
            win.control_bar.seekbar.set_bookmarks([])
            dlg.set_bookmarks([])
            win._sync_control_panel()

        dlg.addRequested.connect(_on_add)
        dlg.deleteRequested.connect(_on_del)
        dlg.clearRequested.connect(_on_clr)
        dlg.exec()

    def update_window_title(self) -> None:
        win = self._win
        tags: list[str] = []
        if win.backend.is_recording():
            tags.append("[REC ●]")
        if win._is_mini:
            tags.append(win.tr.t("app.mini_tag"))
        if not win.backend.is_idle() and win.backend.is_paused():
            tags.append(win.tr.t("app.paused_tag"))
        if abs(win._speed - 1.0) > 0.01:
            tags.append(f"[{win._speed:g}x]")

        if win._current_item is not None and win._current_item.is_cue_segment:
            name = win._current_item.title
            prefix = (" ".join(tags) + " ") if tags else ""
            full = f"{prefix}{name} - PotPlayer"
        elif win._current_path:
            name = Path(win._current_path).name if not is_url(win._current_path) else win._current_path
            prefix = (" ".join(tags) + " ") if tags else ""
            full = f"{prefix}{name} - PotPlayer"
        else:
            full = "PotPlayer"
        win.setWindowTitle(full)
