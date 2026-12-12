"""Authentic PotPlayer F7 Floating 4-Tab Control Panel (Video EQ, 10-Band Audio EQ, Subtitles, Playback)."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QPushButton,
    QSlider,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..core.constants import ASPECT_RATIOS, EQ_BAND_LABELS, EQ_PRESETS, SPEED_PRESETS
from ..core.media_types import (
    AudioState,
    BookmarkItem,
    SubtitleState,
    TrackInfo,
    VideoAdjustments,
    format_timecode,
)


class ControlPanelDialog(QDialog):
    """Compact dark floating PotPlayer F7 Control Panel."""

    videoAdjusted = Signal(object)       # VideoAdjustments
    audioAdjusted = Signal(object)       # AudioState
    subtitleAdjusted = Signal(object)    # SubtitleState
    primarySubSelected = Signal(object)  # int | None
    secondarySubSelected = Signal(object)
    loadSubRequested = Signal()
    speedRequested = Signal(float)
    abSetARequested = Signal()
    abSetBRequested = Signal()
    abClearRequested = Signal()
    bookmarkAddRequested = Signal()
    bookmarkJumpRequested = Signal(float)
    bookmarkDeleteRequested = Signal(int)

    def __init__(self, tr, parent=None) -> None:
        super().__init__(parent)
        self._tr = tr
        self.setWindowTitle(f"PotPlayer — {tr.t('cp.title')} (F7)")
        self.setWindowFlags(Qt.WindowType.Tool | Qt.WindowType.WindowStaysOnTopHint)
        self.resize(450, 390)

        self._video = VideoAdjustments()
        self._audio = AudioState()
        self._sub = SubtitleState()
        self._syncing = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)

        self.tabs = QTabWidget()
        layout.addWidget(self.tabs, 1)

        self._build_video_tab()
        self._build_audio_tab()
        self._build_subtitle_tab()
        self._build_playback_tab()

    # ------------------------------------------------------------------
    # Tab 1: Video Color & Geometry
    # ------------------------------------------------------------------
    def _build_video_tab(self) -> None:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setSpacing(8)

        eq_box = QGroupBox("Color Controls (Q Reset)")
        grid = QGridLayout(eq_box)
        self._v_sliders: dict[str, tuple[QSlider, QLabel]] = {}

        specs = [
            ("brightness", self._tr.t("cp.brightness")),
            ("contrast", self._tr.t("cp.contrast")),
            ("saturation", self._tr.t("cp.saturation")),
            ("hue", self._tr.t("cp.hue")),
            ("gamma", self._tr.t("cp.gamma")),
        ]
        for row, (key, label) in enumerate(specs):
            lbl = QLabel(label)
            sl = QSlider(Qt.Orientation.Horizontal)
            sl.setRange(-100, 100)
            sl.setValue(0)
            val_lbl = QLabel("0")
            val_lbl.setFixedWidth(36)
            val_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            sl.valueChanged.connect(lambda v, k=key, vl=val_lbl: self._on_video_slider(k, v, vl))
            grid.addWidget(lbl, row, 0)
            grid.addWidget(sl, row, 1)
            grid.addWidget(val_lbl, row, 2)
            self._v_sliders[key] = (sl, val_lbl)
        lay.addWidget(eq_box)

        geom_box = QGroupBox("Aspect Ratio & Transform")
        g_lay = QGridLayout(geom_box)
        self.aspect_combo = QComboBox()
        for aid, alabel, _ in ASPECT_RATIOS:
            self.aspect_combo.addItem(alabel, aid)
        self.aspect_combo.currentIndexChanged.connect(self._on_video_misc)

        self.deint_chk = QCheckBox(self._tr.t("menu.deinterlace"))
        self.hflip_chk = QCheckBox(self._tr.t("menu.hflip"))
        self.vflip_chk = QCheckBox(self._tr.t("menu.vflip"))
        for chk in (self.deint_chk, self.hflip_chk, self.vflip_chk):
            chk.toggled.connect(self._on_video_misc)

        rot_btn = QPushButton(self._tr.t("menu.rotate_cw"))
        rot_btn.clicked.connect(self._rotate_90)
        reset_btn = QPushButton(self._tr.t("cp.reset_all"))
        reset_btn.clicked.connect(self._reset_video)

        g_lay.addWidget(QLabel(self._tr.t("menu.aspect") + ":"), 0, 0)
        g_lay.addWidget(self.aspect_combo, 0, 1, 1, 2)
        g_lay.addWidget(self.deint_chk, 1, 0)
        g_lay.addWidget(self.hflip_chk, 1, 1)
        g_lay.addWidget(self.vflip_chk, 1, 2)
        g_lay.addWidget(rot_btn, 2, 0, 1, 2)
        g_lay.addWidget(reset_btn, 2, 2)
        lay.addWidget(geom_box)
        lay.addStretch(1)

        self.tabs.addTab(page, self._tr.t("cp.tab_video"))

    def _on_video_slider(self, key: str, val: int, lbl: QLabel) -> None:
        lbl.setText(str(val))
        if self._syncing:
            return
        setattr(self._video, key, val)
        self.videoAdjusted.emit(self._video)

    def _on_video_misc(self) -> None:
        if self._syncing:
            return
        self._video.aspect_ratio = str(self.aspect_combo.currentData() or "auto")
        self._video.deinterlace = self.deint_chk.isChecked()
        self._video.hflip = self.hflip_chk.isChecked()
        self._video.vflip = self.vflip_chk.isChecked()
        self.videoAdjusted.emit(self._video)

    def _rotate_90(self) -> None:
        self._video.rotate = (self._video.rotate + 90) % 360
        self.videoAdjusted.emit(self._video)

    def _reset_video(self) -> None:
        self._video = VideoAdjustments()
        self.sync_video(self._video)
        self.videoAdjusted.emit(self._video)

    # ------------------------------------------------------------------
    # Tab 2: 10-Band Audio Equalizer & DSP
    # ------------------------------------------------------------------
    def _build_audio_tab(self) -> None:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setSpacing(8)

        top = QHBoxLayout()
        self.eq_enable_chk = QCheckBox(self._tr.t("cp.eq_enable"))
        self.eq_enable_chk.toggled.connect(self._on_audio_changed)
        top.addWidget(self.eq_enable_chk)
        top.addStretch(1)
        top.addWidget(QLabel(self._tr.t("cp.eq_preset")))
        self.eq_preset_combo = QComboBox()
        for name in EQ_PRESETS:
            self.eq_preset_combo.addItem(name)
        self.eq_preset_combo.currentTextChanged.connect(self._apply_eq_preset)
        top.addWidget(self.eq_preset_combo)
        lay.addLayout(top)

        # 10 Vertical EQ Sliders
        eq_frame = QGroupBox("10-Band Graphic Equalizer (-12dB .. +12dB)")
        eq_grid = QGridLayout(eq_frame)
        eq_grid.setSpacing(4)
        self._eq_sliders: list[QSlider] = []
        self._eq_val_labels: list[QLabel] = []
        for idx, band_lbl in enumerate(EQ_BAND_LABELS):
            v_lbl = QLabel("0")
            v_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            v_lbl.setStyleSheet("font-size: 7.5pt; color: #9aa5b8;")
            sl = QSlider(Qt.Orientation.Vertical)
            sl.setRange(-120, 120)  # tenths of a dB
            sl.setValue(0)
            sl.setFixedHeight(115)
            sl.valueChanged.connect(lambda val, i=idx, vl=v_lbl: self._on_eq_band_moved(i, val, vl))
            f_lbl = QLabel(band_lbl)
            f_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            f_lbl.setStyleSheet("font-size: 7.6pt; color: #d6dce6;")
            eq_grid.addWidget(v_lbl, 0, idx, Qt.AlignmentFlag.AlignHCenter)
            eq_grid.addWidget(sl, 1, idx, Qt.AlignmentFlag.AlignHCenter)
            eq_grid.addWidget(f_lbl, 2, idx, Qt.AlignmentFlag.AlignHCenter)
            self._eq_sliders.append(sl)
            self._eq_val_labels.append(v_lbl)
        lay.addWidget(eq_frame)

        dsp_row = QGridLayout()
        self.norm_chk = QCheckBox(self._tr.t("menu.normalizer"))
        self.voice_emph_chk = QCheckBox(self._tr.t("menu.voice_emphasis"))
        self.voice_rem_chk = QCheckBox(self._tr.t("menu.voice_removal"))
        self.mono_chk = QCheckBox(self._tr.t("menu.mono"))
        self.swap_chk = QCheckBox(self._tr.t("menu.channel_swap"))
        for chk in (self.norm_chk, self.voice_emph_chk, self.voice_rem_chk, self.mono_chk, self.swap_chk):
            chk.toggled.connect(self._on_audio_changed)
        dsp_row.addWidget(self.norm_chk, 0, 0)
        dsp_row.addWidget(self.voice_emph_chk, 0, 1)
        dsp_row.addWidget(self.voice_rem_chk, 1, 0)
        dsp_row.addWidget(self.mono_chk, 1, 1)
        dsp_row.addWidget(self.swap_chk, 2, 0)

        delay_wrap = QHBoxLayout()
        delay_wrap.addWidget(QLabel(self._tr.t("cp.audio_delay") + ":"))
        self.audio_delay_spin = QSpinBox()
        self.audio_delay_spin.setRange(-10000, 10000)
        self.audio_delay_spin.setSingleStep(50)
        self.audio_delay_spin.setSuffix(" ms")
        self.audio_delay_spin.valueChanged.connect(self._on_audio_changed)
        delay_wrap.addWidget(self.audio_delay_spin)
        dsp_row.addLayout(delay_wrap, 2, 1)
        lay.addLayout(dsp_row)

        self.tabs.addTab(page, self._tr.t("cp.tab_audio"))

    def _apply_eq_preset(self, preset_name: str) -> None:
        if self._syncing or preset_name not in EQ_PRESETS:
            return
        self._syncing = True
        gains = list(EQ_PRESETS[preset_name])
        self._audio.eq_preset = preset_name
        self._audio.eq_gains = gains
        for idx, g in enumerate(gains):
            self._eq_sliders[idx].setValue(int(round(g * 10)))
            self._eq_val_labels[idx].setText(f"{g:+.0f}" if abs(g) >= 0.5 else "0")
        if preset_name != "Flat":
            self.eq_enable_chk.setChecked(True)
            self._audio.eq_enabled = True
        self._syncing = False
        self.audioAdjusted.emit(self._audio)

    def _on_eq_band_moved(self, idx: int, raw: int, lbl: QLabel) -> None:
        db = raw / 10.0
        lbl.setText(f"{db:+.1f}" if abs(db) >= 0.05 else "0")
        if self._syncing:
            return
        self._audio.eq_gains[idx] = db
        if not self._audio.eq_enabled:
            self._syncing = True
            self.eq_enable_chk.setChecked(True)
            self._audio.eq_enabled = True
            self._syncing = False
        self.audioAdjusted.emit(self._audio)

    def _on_audio_changed(self) -> None:
        if self._syncing:
            return
        self._audio.eq_enabled = self.eq_enable_chk.isChecked()
        self._audio.normalizer = self.norm_chk.isChecked()
        self._audio.voice_emphasis = self.voice_emph_chk.isChecked()
        self._audio.voice_removal = self.voice_rem_chk.isChecked()
        self._audio.mono_downmix = self.mono_chk.isChecked()
        self._audio.channel_swap = self.swap_chk.isChecked()
        self._audio.delay_sec = self.audio_delay_spin.value() / 1000.0
        self.audioAdjusted.emit(self._audio)

    # ------------------------------------------------------------------
    # Tab 3: Subtitle Tracks (Dual Subtitles!) & Timing/Position
    # ------------------------------------------------------------------
    def _build_subtitle_tab(self) -> None:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setSpacing(8)

        top = QHBoxLayout()
        self.sub_vis_chk = QCheckBox(self._tr.t("menu.sub_toggle"))
        self.sub_vis_chk.setChecked(True)
        self.sub_vis_chk.toggled.connect(self._on_sub_changed)
        load_btn = QPushButton(self._tr.t("menu.load_sub"))
        load_btn.clicked.connect(self.loadSubRequested)
        top.addWidget(self.sub_vis_chk)
        top.addStretch(1)
        top.addWidget(load_btn)
        lay.addLayout(top)

        tracks_box = QGroupBox("Dual Subtitle Streams")
        tg = QGridLayout(tracks_box)
        self.pri_sub_combo = QComboBox()
        self.sec_sub_combo = QComboBox()
        self.pri_sub_combo.currentIndexChanged.connect(
            lambda _idx=0: None if self._syncing else self.primarySubSelected.emit(self.pri_sub_combo.currentData())
        )
        self.sec_sub_combo.currentIndexChanged.connect(
            lambda _idx=0: None if self._syncing else self.secondarySubSelected.emit(self.sec_sub_combo.currentData())
        )
        tg.addWidget(QLabel(self._tr.t("menu.sub_primary") + ":"), 0, 0)
        tg.addWidget(self.pri_sub_combo, 0, 1)
        tg.addWidget(QLabel(self._tr.t("menu.sub_secondary") + ":"), 1, 0)
        tg.addWidget(self.sec_sub_combo, 1, 1)
        lay.addWidget(tracks_box)

        tune_box = QGroupBox("Sync & Layout")
        g = QGridLayout(tune_box)
        self.sub_delay_spin = QDoubleSpinBox()
        self.sub_delay_spin.setRange(-60.0, 60.0)
        self.sub_delay_spin.setSingleStep(0.5)
        self.sub_delay_spin.setSuffix(" s")
        self.sub_delay_spin.valueChanged.connect(self._on_sub_changed)

        self.sub_scale_sl = QSlider(Qt.Orientation.Horizontal)
        self.sub_scale_sl.setRange(40, 250)
        self.sub_scale_sl.setValue(100)
        self.sub_scale_lbl = QLabel("100%")
        self.sub_scale_sl.valueChanged.connect(self._on_sub_changed)

        self.sub_pos_sl = QSlider(Qt.Orientation.Horizontal)
        self.sub_pos_sl.setRange(10, 100)
        self.sub_pos_sl.setValue(96)
        self.sub_pos_lbl = QLabel("96%")
        self.sub_pos_sl.valueChanged.connect(self._on_sub_changed)

        sub_reset = QPushButton(self._tr.t("cp.reset_all"))
        sub_reset.clicked.connect(self._reset_sub)

        g.addWidget(QLabel(self._tr.t("cp.sub_delay") + ":"), 0, 0)
        g.addWidget(self.sub_delay_spin, 0, 1, 1, 2)
        g.addWidget(QLabel(self._tr.t("cp.sub_scale") + ":"), 1, 0)
        g.addWidget(self.sub_scale_sl, 1, 1)
        g.addWidget(self.sub_scale_lbl, 1, 2)
        g.addWidget(QLabel(self._tr.t("cp.sub_pos") + ":"), 2, 0)
        g.addWidget(self.sub_pos_sl, 2, 1)
        g.addWidget(self.sub_pos_lbl, 2, 2)
        g.addWidget(sub_reset, 3, 2)
        lay.addWidget(tune_box)
        lay.addStretch(1)

        self.tabs.addTab(page, self._tr.t("cp.tab_sub"))

    def _on_sub_changed(self) -> None:
        self.sub_scale_lbl.setText(f"{self.sub_scale_sl.value()}%")
        self.sub_pos_lbl.setText(f"{self.sub_pos_sl.value()}%")
        if self._syncing:
            return
        self._sub.visible = self.sub_vis_chk.isChecked()
        self._sub.delay_sec = float(self.sub_delay_spin.value())
        self._sub.scale = self.sub_scale_sl.value() / 100.0
        self._sub.pos_y = int(self.sub_pos_sl.value())
        self.subtitleAdjusted.emit(self._sub)

    def _reset_sub(self) -> None:
        self._sub.delay_sec = 0.0
        self._sub.scale = 1.0
        self._sub.pos_y = 96
        self.sync_subtitle(self._sub)
        self.subtitleAdjusted.emit(self._sub)

    # ------------------------------------------------------------------
    # Tab 4: Playback Speed, A-B Repeat, Bookmarks
    # ------------------------------------------------------------------
    def _build_playback_tab(self) -> None:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setSpacing(8)

        spd_box = QGroupBox(self._tr.t("cp.speed_label"))
        s_lay = QVBoxLayout(spd_box)
        row1 = QHBoxLayout()
        self.speed_sl = QSlider(Qt.Orientation.Horizontal)
        self.speed_sl.setRange(20, 400)
        self.speed_sl.setValue(100)
        self.speed_lbl = QLabel("1.00x")
        self.speed_lbl.setFixedWidth(48)
        self.speed_sl.valueChanged.connect(self._on_speed_slider)
        row1.addWidget(self.speed_sl, 1)
        row1.addWidget(self.speed_lbl)
        s_lay.addLayout(row1)

        row2 = QHBoxLayout()
        for sp in (0.5, 0.75, 1.0, 1.25, 1.5, 2.0):
            b = QPushButton(f"{sp:g}x")
            b.clicked.connect(lambda _=False, v=sp: self.speedRequested.emit(v))
            row2.addWidget(b)
        s_lay.addLayout(row2)
        lay.addWidget(spd_box)

        ab_box = QGroupBox(self._tr.t("menu.ab_repeat"))
        ab_lay = QHBoxLayout(ab_box)
        btn_a = QPushButton("Set A ([)")
        btn_b = QPushButton("Set B (])")
        btn_c = QPushButton("Clear (\\)")
        self.ab_status_lbl = QLabel("A: --:--  |  B: --:--")
        self.ab_status_lbl.setStyleSheet("color: #7dd3fc;")
        btn_a.clicked.connect(self.abSetARequested)
        btn_b.clicked.connect(self.abSetBRequested)
        btn_c.clicked.connect(self.abClearRequested)
        ab_lay.addWidget(btn_a)
        ab_lay.addWidget(btn_b)
        ab_lay.addWidget(btn_c)
        ab_lay.addWidget(self.ab_status_lbl, 1)
        lay.addWidget(ab_box)

        bm_box = QGroupBox(self._tr.t("menu.bookmarks"))
        bm_lay = QVBoxLayout(bm_box)
        self.bm_list = QListWidget()
        self.bm_list.setMaximumHeight(95)
        self.bm_list.itemDoubleClicked.connect(self._jump_selected_bm)
        bm_lay.addWidget(self.bm_list)
        bm_btns = QHBoxLayout()
        b_add = QPushButton(self._tr.t("menu.bookmark_add"))
        b_del = QPushButton(self._tr.t("pl.remove_selected"))
        b_add.clicked.connect(self.bookmarkAddRequested)
        b_del.clicked.connect(self._del_selected_bm)
        bm_btns.addWidget(b_add)
        bm_btns.addWidget(b_del)
        bm_lay.addLayout(bm_btns)
        lay.addWidget(bm_box)

        self.tabs.addTab(page, self._tr.t("cp.tab_playback"))

    def _on_speed_slider(self, raw: int) -> None:
        val = raw / 100.0
        self.speed_lbl.setText(f"{val:.2f}x")
        if not self._syncing:
            self.speedRequested.emit(val)

    def _jump_selected_bm(self, item) -> None:
        sec = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(sec, (int, float)):
            self.bookmarkJumpRequested.emit(float(sec))

    def _del_selected_bm(self) -> None:
        row = self.bm_list.currentRow()
        if row >= 0:
            self.bookmarkDeleteRequested.emit(row)

    # ------------------------------------------------------------------
    # State Synchronizers from MainWindow
    # ------------------------------------------------------------------
    def sync_video(self, adj: VideoAdjustments) -> None:
        self._syncing = True
        self._video = adj
        for key, (sl, lbl) in self._v_sliders.items():
            v = int(getattr(adj, key, 0))
            sl.setValue(v)
            lbl.setText(str(v))
        for i in range(self.aspect_combo.count()):
            if self.aspect_combo.itemData(i) == adj.aspect_ratio:
                self.aspect_combo.setCurrentIndex(i)
                break
        self.deint_chk.setChecked(adj.deinterlace)
        self.hflip_chk.setChecked(adj.hflip)
        self.vflip_chk.setChecked(adj.vflip)
        self._syncing = False

    def sync_audio(self, state: AudioState) -> None:
        self._syncing = True
        self._audio = state
        self.eq_enable_chk.setChecked(state.eq_enabled)
        self.eq_preset_combo.setCurrentText(state.eq_preset)
        for i, g in enumerate(state.eq_gains[:10]):
            self._eq_sliders[i].setValue(int(round(g * 10)))
            self._eq_val_labels[i].setText(f"{g:+.1f}" if abs(g) >= 0.05 else "0")
        self.norm_chk.setChecked(state.normalizer)
        self.voice_emph_chk.setChecked(state.voice_emphasis)
        self.voice_rem_chk.setChecked(state.voice_removal)
        self.mono_chk.setChecked(state.mono_downmix)
        self.swap_chk.setChecked(state.channel_swap)
        self.audio_delay_spin.setValue(int(round(state.delay_sec * 1000)))
        self._syncing = False

    def sync_subtitle(self, state: SubtitleState, tracks: Optional[list[TrackInfo]] = None) -> None:
        self._syncing = True
        self._sub = state
        self.sub_vis_chk.setChecked(state.visible)
        self.sub_delay_spin.setValue(state.delay_sec)
        self.sub_scale_sl.setValue(int(round(state.scale * 100)))
        self.sub_scale_lbl.setText(f"{int(round(state.scale * 100))}%")
        self.sub_pos_sl.setValue(int(state.pos_y))
        self.sub_pos_lbl.setText(f"{int(state.pos_y)}%")
        if tracks is not None:
            sub_tracks = [t for t in tracks if t.kind == "sub"]
            for combo, selected_id in ((self.pri_sub_combo, state.primary_sid), (self.sec_sub_combo, state.secondary_sid)):
                combo.clear()
                combo.addItem(self._tr.t("menu.sub_none"), None)
                sel_idx = 0
                for idx, trk in enumerate(sub_tracks, start=1):
                    combo.addItem(trk.display_label(), trk.track_id)
                    if selected_id is not None and trk.track_id == selected_id:
                        sel_idx = idx
                    elif selected_id is None and combo is self.pri_sub_combo and trk.selected:
                        sel_idx = idx
                combo.setCurrentIndex(sel_idx)
        self._syncing = False

    def sync_speed_ab_bookmarks(
        self, speed: float, ab_a: Optional[float], ab_b: Optional[float], bookmarks: list[BookmarkItem]
    ) -> None:
        self._syncing = True
        self.speed_sl.setValue(max(20, min(400, int(round(speed * 100)))))
        self.speed_lbl.setText(f"{speed:.2f}x")
        a_str = format_timecode(ab_a) if ab_a is not None else "--:--"
        b_str = format_timecode(ab_b) if ab_b is not None else "--:--"
        self.ab_status_lbl.setText(f"A: {a_str}  |  B: {b_str}")
        self.bm_list.clear()
        for bm in bookmarks:
            lbl = f"{format_timecode(bm.time_sec)}  {bm.label}".strip()
            from PySide6.QtWidgets import QListWidgetItem

            it = QListWidgetItem(lbl)
            it.setData(Qt.ItemDataRole.UserRole, bm.time_sec)
            self.bm_list.addItem(it)
        self._syncing = False
