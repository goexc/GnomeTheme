"""Structured PotPlayer cascading right-click context menu builder."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

from PySide6.QtWidgets import QMenu

from ..core.constants import (
    ASPECT_RATIOS,
    FRAME_BORDERLESS,
    FRAME_MINIMAL,
    ON_TOP_ALWAYS,
    ON_TOP_NEVER,
    ON_TOP_WHILE_PLAYING,
    REPEAT_ALL,
    REPEAT_ONE,
    REPEAT_SEQUENTIAL,
    REPEAT_SHUFFLE,
    SPEED_PRESETS,
    SPEED_STEP,
)
from ..core.media_types import format_timecode
from ..core.playlist import is_url
from .dialogs import AboutDialog


class ContextMenuBuilder:
    """Builds the authentic 6-category cascading PotPlayer right-click menu."""

    def __init__(self, window: Any) -> None:
        self._win = window

    def build_main_menu(self) -> QMenu:
        win = self._win
        tr = win.tr
        menu = QMenu(win)

        self._add_open_menu(menu)
        self._add_playback_menu(menu)
        self._add_video_menu(menu)
        self._add_audio_menu(menu)

        m_sub = menu.addMenu(tr.t("menu.subtitles"))
        self.populate_subtitle_menu(m_sub)

        self._add_window_menu(menu)

        menu.addSeparator()
        menu.addAction(f"{tr.t('menu.control_panel')}\tF7", win.toggle_control_panel)
        menu.addAction(f"{tr.t('menu.playlist')}\tF6", win.toggle_playlist_panel)
        a_tab = menu.addAction(tr.t("menu.osd_info"), win.toggle_stats_overlay)
        a_tab.setCheckable(True)
        a_tab.setChecked(win._stats_visible)
        menu.addAction(f"{tr.t('menu.media_info')}\tCtrl+F1", win.show_media_info_dialog)
        menu.addSeparator()
        menu.addAction(f"{tr.t('menu.preferences')}\tF5", win.show_preferences_dialog)
        boss_lbl = win._shortcuts.boss_key_label if hasattr(win, "_shortcuts") else str(win.cfg.get("general.boss_key", "F12"))
        menu.addAction(f"{tr.t('menu.boss_key')}\t{boss_lbl}", win.trigger_boss_key)
        menu.addAction(tr.t("menu.about"), lambda: AboutDialog(win.backend.display_name, tr, win).exec())
        menu.addSeparator()
        menu.addAction(f"{tr.t('menu.exit')}\tAlt+F4", win.close)
        return menu

    def _add_open_menu(self, menu: QMenu) -> None:
        win = self._win
        tr = win.tr
        m_open = menu.addMenu(tr.t("menu.open"))
        m_open.addAction(f"{tr.t('menu.open_file')}\tCtrl+O", lambda _=False: win.dialog_open_files(True))
        m_open.addAction(f"{tr.t('menu.open_folder')}\tF2", lambda _=False: win.dialog_open_folder(True))
        m_open.addAction(f"{tr.t('menu.open_url')}\tCtrl+U", lambda _=False: win.dialog_open_url(True))
        m_open.addSeparator()
        m_rec = m_open.addMenu(tr.t("menu.recent"))
        recents = list(win.cfg.get("general.recent_files", []))
        if recents:
            for rpath in recents[:15]:
                lbl = Path(rpath).name if not is_url(rpath) else rpath
                m_rec.addAction(lbl, lambda _=False, p=rpath: win.open_targets([p]))
            m_rec.addSeparator()
            m_rec.addAction(tr.t("menu.recent_clear"), lambda: (win.cfg.clear_recent_files(), win.cfg.save()))
        else:
            a_emp = m_rec.addAction(tr.t("menu.recent_empty"))
            a_emp.setEnabled(False)
        m_open.addSeparator()
        m_open.addAction(f"{tr.t('menu.load_sub')}\tAlt+O", win.dialog_load_subtitle)

    def _add_playback_menu(self, menu: QMenu) -> None:
        win = self._win
        tr = win.tr
        m_play = menu.addMenu(tr.t("menu.playback"))
        m_play.addAction(f"{tr.t('menu.play_pause')}\tSpace", win.toggle_play_pause)
        m_play.addAction(f"{tr.t('menu.stop')}\tF4", win.stop_playback)
        m_play.addAction(f"{tr.t('menu.prev')}\tPgUp", win.play_previous)
        m_play.addAction(f"{tr.t('menu.next')}\tPgDn", win.play_next)
        m_play.addSeparator()
        m_play.addAction(f"{tr.t('menu.jump_to')}\tG", win.dialog_jump_to_time)
        m_play.addAction(f"{tr.t('menu.frame_step')}\tF", win.frame_step_forward)
        m_play.addAction(f"{tr.t('menu.frame_back')}\tD", win.frame_step_backward)
        m_play.addSeparator()

        m_spd = m_play.addMenu(tr.t("menu.speed"))
        m_spd.addAction(f"{tr.t('menu.speed_slower')}\tX", lambda: win.adjust_speed(-SPEED_STEP))
        m_spd.addAction(f"{tr.t('menu.speed_faster')}\tC", lambda: win.adjust_speed(SPEED_STEP))
        m_spd.addAction(tr.t("menu.speed_reset"), win.toggle_speed_reset)
        m_spd.addSeparator()
        for sp in SPEED_PRESETS:
            act = m_spd.addAction(f"{sp:g}x", lambda _=False, v=sp: win.set_speed(v))
            act.setCheckable(True)
            act.setChecked(abs(win._speed - sp) < 0.01)

        m_ab = m_play.addMenu(tr.t("menu.ab_repeat"))
        m_ab.addAction(f"{tr.t('menu.ab_set_a')}\t[", win.set_ab_point_a)
        m_ab.addAction(f"{tr.t('menu.ab_set_b')}\t]", win.set_ab_point_b)
        m_ab.addAction(f"{tr.t('menu.ab_clear')}\t\\", win.clear_ab_loop)

        m_ch = m_play.addMenu(tr.t("menu.chapters"))
        if win._chapters:
            m_ch.addAction(tr.t("menu.prev_chapter"), lambda: win.jump_chapter(-1))
            m_ch.addAction(tr.t("menu.next_chapter"), lambda: win.jump_chapter(1))
            m_ch.addSeparator()
            for ch in win._chapters:
                m_ch.addAction(
                    f"{ch.index + 1:02d}. [{format_timecode(ch.start_time)}] {ch.title}",
                    lambda _=False, t=ch.start_time: win.backend.seek(t, exact=False),
                )
        else:
            a_nc = m_ch.addAction(tr.t("menu.chapters_empty"))
            a_nc.setEnabled(False)

        m_bm = m_play.addMenu(tr.t("menu.bookmarks"))
        m_bm.addAction(f"{tr.t('menu.bookmark_add')}\tP", lambda _=False: win.add_bookmark_now(""))
        m_bm.addAction(f"{tr.t('menu.bookmark_manage')}\tH", win.show_bookmark_manager)
        if win._current_path:
            bms = win.resume_store.get_bookmarks(win._current_path)
            if bms:
                m_bm.addSeparator()
                for bm in bms:
                    m_bm.addAction(
                        f"[{format_timecode(bm.time_sec)}] {bm.label or 'Bookmark'}",
                        lambda _=False, t=bm.time_sec: win.backend.seek(t, exact=False),
                    )

        m_ord = m_play.addMenu(tr.t("menu.order"))
        for mode_id, lbl_key in (
            (REPEAT_SEQUENTIAL, "menu.order_seq"),
            (REPEAT_ONE, "menu.order_one"),
            (REPEAT_ALL, "menu.order_all"),
            (REPEAT_SHUFFLE, "menu.order_shuffle"),
        ):
            act = m_ord.addAction(tr.t(lbl_key), lambda _=False, m=mode_id: win.set_repeat_mode(m))
            act.setCheckable(True)
            act.setChecked(win.playlist.repeat_mode == mode_id)

    def _add_video_menu(self, menu: QMenu) -> None:
        win = self._win
        tr = win.tr
        m_vid = menu.addMenu(tr.t("menu.video"))
        m_vt = m_vid.addMenu(tr.t("menu.video_track"))
        v_tracks = [t for t in win._tracks if t.kind == "video"]
        for t in v_tracks:
            act = m_vt.addAction(t.display_label(), lambda _=False, tid=t.track_id: win.backend.set_video_track(tid))
            act.setCheckable(True)
            act.setChecked(t.selected)
        if not v_tracks:
            m_vt.addAction(tr.t("menu.none_empty")).setEnabled(False)

        m_asp = m_vid.addMenu(tr.t("menu.aspect"))
        for aid, alabel, _ in ASPECT_RATIOS:
            act = m_asp.addAction(
                alabel,
                lambda _=False, a=aid, al=alabel: win._set_aspect_ratio(a, al),
            )
            act.setCheckable(True)
            act.setChecked(win._video_adj.aspect_ratio == aid)

        m_ps = m_vid.addMenu(tr.t("menu.panscan"))
        m_ps.addAction(f"{tr.t('menu.panscan_reset')}\tNumpad 5", win.reset_panscan)
        m_ps.addAction(f"{tr.t('menu.zoom_in')}\tNumpad 9", lambda: win.adjust_panscan(dzoom=0.1))
        m_ps.addAction(f"{tr.t('menu.zoom_out')}\tNumpad 1", lambda: win.adjust_panscan(dzoom=-0.1))

        m_vid.addSeparator()
        m_vid.addAction(f"{tr.t('menu.rotate_cw')}\tAlt+K", win._rotate_video_90)
        for key, cb, checked in (
            ("menu.hflip", win._toggle_hflip, win._video_adj.hflip),
            ("menu.vflip", win._toggle_vflip, win._video_adj.vflip),
            ("menu.deinterlace", win._toggle_deinterlace, win._video_adj.deinterlace),
            ("menu.hwdec_toggle", win.toggle_hwdec, win._hwdec_mode != "no"),
        ):
            act = m_vid.addAction(tr.t(key), cb)
            act.setCheckable(True)
            act.setChecked(checked)

        m_vid.addSeparator()
        m_cap = m_vid.addMenu(tr.t("menu.capture"))
        m_cap.addAction(f"{tr.t('menu.capture_source')}\tCtrl+E", lambda: win.capture_frame(False))
        m_cap.addAction(f"{tr.t('menu.capture_screen')}\tCtrl+Alt+E", lambda: win.capture_frame(True))
        m_cap.addAction(f"{tr.t('menu.capture_copy')}\tCtrl+C", win.copy_frame_to_clipboard)
        m_cap.addAction(f"{tr.t('menu.capture_storyboard')}\tAlt+N", win.create_storyboard)
        rec_key = "menu.capture_record_stop" if win.backend.is_recording() else "menu.capture_record_start"
        m_cap.addAction(tr.t(rec_key), lambda _=False: win.toggle_recording())
        m_cap.addSeparator()
        m_cap.addAction(
            tr.t("menu.capture_open_dir"),
            lambda: subprocess.Popen(
                ["xdg-open", str(win._screenshots_dir())],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            ),
        )

    def _add_audio_menu(self, menu: QMenu) -> None:
        win = self._win
        tr = win.tr
        m_aud = menu.addMenu(tr.t("menu.audio"))
        m_at = m_aud.addMenu(tr.t("menu.audio_track"))
        a_tracks = [t for t in win._tracks if t.kind == "audio"]
        for t in a_tracks:
            act = m_at.addAction(t.display_label(), lambda _=False, tid=t.track_id: win.backend.set_audio_track(tid))
            act.setCheckable(True)
            act.setChecked(t.selected)
        if not a_tracks:
            m_at.addAction(tr.t("menu.none_empty")).setEnabled(False)
        m_aud.addSeparator()
        for label, cb, checked in (
            (f"{tr.t('menu.mute')}\tM", win.toggle_mute, win._audio_state.muted),
            (tr.t("menu.audio_eq"), win._toggle_audio_eq, win._audio_state.eq_enabled),
            (tr.t("menu.normalizer"), win._toggle_normalizer, win._audio_state.normalizer),
            (tr.t("menu.voice_emphasis"), lambda: win._toggle_audio_flag("voice_emphasis"), win._audio_state.voice_emphasis),
            (tr.t("menu.voice_removal"), lambda: win._toggle_audio_flag("voice_removal"), win._audio_state.voice_removal),
            (tr.t("menu.mono"), lambda: win._toggle_audio_flag("mono_downmix"), win._audio_state.mono_downmix),
        ):
            act = m_aud.addAction(label, cb)
            act.setCheckable(True)
            act.setChecked(checked)

        m_async = m_aud.addMenu(tr.t("menu.audio_sync"))
        m_async.addAction(f"{tr.t('menu.audio_sync_plus')}\tShift+.", lambda: win.adjust_audio_sync(50))
        m_async.addAction(f"{tr.t('menu.audio_sync_minus')}\tShift+,", lambda: win.adjust_audio_sync(-50))
        m_async.addAction(f"{tr.t('menu.audio_sync_reset')}\tShift+/", lambda: win.adjust_audio_sync(None))

    def populate_subtitle_menu(self, m_sub: QMenu) -> None:
        win = self._win
        tr = win.tr
        a_vis = m_sub.addAction(f"{tr.t('menu.sub_toggle')}\tAlt+H", win.toggle_subtitles)
        a_vis.setCheckable(True)
        a_vis.setChecked(win._sub_state.visible)
        m_sub.addAction(f"{tr.t('menu.load_sub')}\tAlt+O", win.dialog_load_subtitle)
        m_sub.addSeparator()

        sub_tracks = [t for t in win._tracks if t.kind == "sub"]
        m_pri = m_sub.addMenu(tr.t("menu.sub_primary"))
        a_none1 = m_pri.addAction(tr.t("menu.sub_none"), lambda: win._select_primary_sub(None))
        a_none1.setCheckable(True)
        a_none1.setChecked(not any(t.selected for t in sub_tracks))
        for t in sub_tracks:
            act = m_pri.addAction(t.display_label(), lambda _=False, tid=t.track_id: win._select_primary_sub(tid))
            act.setCheckable(True)
            act.setChecked(t.selected)

        m_sec = m_sub.addMenu(tr.t("menu.sub_secondary"))
        a_none2 = m_sec.addAction(tr.t("menu.sub_none"), lambda: win._select_secondary_sub(None))
        a_none2.setCheckable(True)
        a_none2.setChecked(win._sub_state.secondary_sid is None)
        for t in sub_tracks:
            act = m_sec.addAction(t.display_label(), lambda _=False, tid=t.track_id: win._select_secondary_sub(tid))
            act.setCheckable(True)
            act.setChecked(win._sub_state.secondary_sid == t.track_id)

        m_sub.addSeparator()
        m_ss = m_sub.addMenu(tr.t("menu.sub_sync"))
        m_ss.addAction(f"{tr.t('menu.sub_sync_plus')}\t>", lambda: win.adjust_subtitle_sync(0.5))
        m_ss.addAction(f"{tr.t('menu.sub_sync_minus')}\t<", lambda: win.adjust_subtitle_sync(-0.5))
        m_ss.addAction(f"{tr.t('menu.sub_sync_reset')}\t/", lambda: win.adjust_subtitle_sync(None))
        m_sub.addAction(f"{tr.t('menu.sub_bigger')}\tAlt+PgUp", lambda: win._adjust_sub_scale(0.1))
        m_sub.addAction(f"{tr.t('menu.sub_smaller')}\tAlt+PgDn", lambda: win._adjust_sub_scale(-0.1))
        m_sub.addAction(f"{tr.t('menu.sub_up')}\tAlt+Up", lambda: win._adjust_sub_pos(-2))
        m_sub.addAction(f"{tr.t('menu.sub_down')}\tAlt+Down", lambda: win._adjust_sub_pos(2))

    def _add_window_menu(self, menu: QMenu) -> None:
        win = self._win
        tr = win.tr
        m_win = menu.addMenu(tr.t("menu.window"))
        m_win.addAction(f"{tr.t('menu.fullscreen')}\tEnter", win.toggle_fullscreen)
        m_win.addAction(f"{tr.t('menu.borderless')}\tShift+Enter", win.toggle_borderless_mode)
        m_win.addAction(tr.t("menu.mini_mode"), win.toggle_mini_mode)
        m_win.addSeparator()

        m_fm = m_win.addMenu(tr.t("menu.frame_style"))
        for f_id, f_key in (
            (FRAME_MINIMAL, "menu.frame_minimal"),
            (FRAME_BORDERLESS, "menu.frame_borderless"),
        ):
            act = m_fm.addAction(tr.t(f_key), lambda _=False, fm=f_id: win._set_frame_style(fm))
            act.setCheckable(True)
            act.setChecked(win._frame_mode == f_id)

        m_top = m_win.addMenu(tr.t("menu.on_top"))
        for top_id, top_key in (
            (ON_TOP_NEVER, "menu.on_top_never"),
            (ON_TOP_ALWAYS, "menu.on_top_always"),
            (ON_TOP_WHILE_PLAYING, "menu.on_top_playing"),
        ):
            act = m_top.addAction(tr.t(top_key), lambda _=False, tm=top_id: win.set_always_on_top_mode(tm))
            act.setCheckable(True)
            act.setChecked(win._on_top_mode == top_id)

        m_win.addSeparator()
        m_win.addAction(f"{tr.t('menu.window_half')}\t1", lambda: win.resize_to_video_scale(0.5))
        m_win.addAction(f"{tr.t('menu.window_1x')}\t2", lambda: win.resize_to_video_scale(1.0))
        m_win.addAction(f"{tr.t('menu.window_15x')}\t3", lambda: win.resize_to_video_scale(1.5))
        m_win.addAction(f"{tr.t('menu.window_2x')}\t4", lambda: win.resize_to_video_scale(2.0))
