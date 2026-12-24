"""Authentic PotPlayer F5 Two-Pane Tree Preferences Window with async hardware probing & full i18n."""

from __future__ import annotations

import shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..core.config import ConfigStore, get_default_screenshots_dir
from ..core.constants import (
    DISCOVER_ALL_IN_FOLDER,
    DISCOVER_SELECTED_ONLY,
    DISCOVER_SIMILAR,
    EOF_CLOSE_APP,
    EOF_REPEAT_ALL,
    EOF_STOP,
    FRAME_BORDERLESS,
    FRAME_MINIMAL,
    HDR_TONE_MAPPING_MODES,
    HWDEC_MODES,
    ON_TOP_ALWAYS,
    ON_TOP_NEVER,
    ON_TOP_WHILE_PLAYING,
    VIDEO_QUALITY_PROFILES,
)
from ..core.i18n import SUPPORTED_LANGUAGES
from ..core.shortcuts import SHORTCUT_CATALOG
from ..engine import probe_all_backends
from ..engine.hw_probe import probe_hardware_capabilities

_SUBTITLE_CODEPAGES: tuple[tuple[str, str], ...] = (
    ("auto", ""),
    ("utf-8", "UTF-8"),
    ("gb18030", "GB18030 / GBK (Simplified Chinese)"),
    ("big5", "Big5 (Traditional Chinese)"),
    ("cp932", "Shift-JIS / CP932 (Japanese)"),
    ("cp949", "CP949 / EUC-KR (Korean)"),
    ("latin1", "ISO-8859-1 / Latin-1"),
)

_BOSS_KEY_PRESETS: tuple[str, ...] = ("F12", "F11", "Ctrl+B", "Alt+F12", "Pause")


def run_diagnostics_probe() -> dict[str, Any]:
    """Run backend + FFmpeg + GPU/VA-API/NVDEC/Audio probes off the GUI thread."""
    return {
        "probes": probe_all_backends(),
        "ffmpeg": shutil.which("ffmpeg") or "",
        "hw": probe_hardware_capabilities(),
    }


class PreferencesDialog(QDialog):
    """PotPlayer F5 Preferences Dialog with category tree, live Apply & non-blocking diagnostics probe."""

    settingsApplied = Signal()
    _diagnosticsReady = Signal(object)

    def __init__(
        self,
        config: ConfigStore,
        tr,
        active_backend_name: str = "",
        audio_devices: list[tuple[str, str]] | None = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._cfg = config
        self._tr = tr
        self._active_backend_name = active_backend_name
        self._audio_devices = audio_devices or [("auto", "Auto (System Default)")]
        self._closing = False
        self._probe_executor: ThreadPoolExecutor | None = None

        self.setWindowTitle(tr.t("pref.title"))
        self.resize(820, 580)

        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(10)

        body = QHBoxLayout()
        body.setSpacing(10)

        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setFixedWidth(185)
        self.tree.currentItemChanged.connect(self._on_category_changed)
        body.addWidget(self.tree)

        self.stack = QStackedWidget()
        body.addWidget(self.stack, 1)
        root.addLayout(body, 1)

        categories = [
            (tr.t("pref.cat_general"), self._build_general_page()),
            (tr.t("pref.cat_playback"), self._build_playback_page()),
            (tr.t("pref.cat_video"), self._build_video_page()),
            (tr.t("pref.cat_audio"), self._build_audio_page()),
            (tr.t("pref.cat_subtitles"), self._build_subtitles_page()),
            (tr.t("pref.cat_input"), self._build_input_page()),
            (tr.t("pref.cat_about"), self._build_diagnostics_page()),
        ]
        for idx, (label, widget) in enumerate(categories):
            item = QTreeWidgetItem([label])
            item.setData(0, Qt.ItemDataRole.UserRole, idx)
            self.tree.addTopLevelItem(item)
            self.stack.addWidget(widget)
        self.tree.setCurrentItem(self.tree.topLevelItem(0))

        # Bottom Action Row
        btns = QHBoxLayout()
        reset_btn = QPushButton(tr.t("pref.reset"))
        reset_btn.clicked.connect(self._reset_defaults)
        btns.addWidget(reset_btn)
        btns.addStretch(1)

        ok_btn = QPushButton(tr.t("pref.ok"))
        ok_btn.setDefault(True)
        ok_btn.clicked.connect(self._ok)
        cancel_btn = QPushButton(tr.t("pref.cancel"))
        cancel_btn.clicked.connect(self.reject)
        apply_btn = QPushButton(tr.t("pref.apply"))
        apply_btn.clicked.connect(self._apply)
        for b in (ok_btn, cancel_btn, apply_btn):
            btns.addWidget(b)
        root.addLayout(btns)

        self._diagnosticsReady.connect(self._on_diagnostics_ready, Qt.ConnectionType.QueuedConnection)
        self._load_from_config()
        self._start_async_diagnostics_probe()

    def _on_category_changed(self, current, _prev) -> None:
        if current is not None:
            idx = current.data(0, Qt.ItemDataRole.UserRole)
            if isinstance(idx, int):
                self.stack.setCurrentIndex(idx)

    # ------------------------------------------------------------------
    # Pages (100% localized via self._tr.t)
    # ------------------------------------------------------------------
    def _build_general_page(self) -> QWidget:
        t = self._tr.t
        w = QWidget()
        lay = QVBoxLayout(w)
        box = QGroupBox(t("pref.cat_general"))
        form = QFormLayout(box)

        self.lang_combo = QComboBox()
        for code, name in SUPPORTED_LANGUAGES:
            self.lang_combo.addItem(name, code)

        self.frame_combo = QComboBox()
        self.frame_combo.addItem(t("menu.frame_minimal"), FRAME_MINIMAL)
        self.frame_combo.addItem(t("menu.frame_borderless"), FRAME_BORDERLESS)

        self.ontop_combo = QComboBox()
        self.ontop_combo.addItem(t("menu.on_top_never"), ON_TOP_NEVER)
        self.ontop_combo.addItem(t("menu.on_top_always"), ON_TOP_ALWAYS)
        self.ontop_combo.addItem(t("menu.on_top_playing"), ON_TOP_WHILE_PLAYING)

        self.accent_combo = QComboBox()
        for key, hex_c in (
            ("pref.accent_gold", "#f0b90b"),
            ("pref.accent_sky", "#38bdf8"),
            ("pref.accent_emerald", "#22c55e"),
            ("pref.accent_coral", "#f87171"),
            ("pref.accent_violet", "#a78bfa"),
        ):
            self.accent_combo.addItem(t(key), hex_c)

        self.boss_key_combo = QComboBox()
        self.boss_key_combo.setEditable(True)
        for preset in _BOSS_KEY_PRESETS:
            self.boss_key_combo.addItem(preset, preset)

        self.multi_inst_chk = QCheckBox(t("pref.gen_multi_inst"))
        self.remember_geom_chk = QCheckBox(t("pref.gen_remember_geom"))
        self.tray_chk = QCheckBox(t("pref.gen_show_tray"))
        self.min_tray_chk = QCheckBox(t("pref.gen_min_tray"))

        form.addRow(t("pref.gen_language"), self.lang_combo)
        form.addRow(t("pref.gen_frame_mode"), self.frame_combo)
        form.addRow(t("pref.gen_on_top"), self.ontop_combo)
        form.addRow(t("pref.gen_accent"), self.accent_combo)
        form.addRow(t("pref.gen_boss_key"), self.boss_key_combo)
        form.addRow("", self.multi_inst_chk)
        form.addRow("", self.remember_geom_chk)
        form.addRow("", self.tray_chk)
        form.addRow("", self.min_tray_chk)
        lay.addWidget(box)
        lay.addStretch(1)
        return w

    def _build_playback_page(self) -> QWidget:
        t = self._tr.t
        w = QWidget()
        lay = QVBoxLayout(w)
        box = QGroupBox(t("pref.cat_playback"))
        form = QFormLayout(box)

        self.discover_combo = QComboBox()
        self.discover_combo.addItem(t("pref.pb_discover_similar"), DISCOVER_SIMILAR)
        self.discover_combo.addItem(t("pref.pb_discover_all"), DISCOVER_ALL_IN_FOLDER)
        self.discover_combo.addItem(t("pref.pb_discover_selected"), DISCOVER_SELECTED_ONLY)

        self.eof_combo = QComboBox()
        self.eof_combo.addItem(t("pref.pb_eof_stop"), EOF_STOP)
        self.eof_combo.addItem(t("pref.pb_eof_repeat"), EOF_REPEAT_ALL)
        self.eof_combo.addItem(t("pref.pb_eof_exit"), EOF_CLOSE_APP)

        self.resume_chk = QCheckBox(t("pref.pb_resume"))
        self.autoplay_chk = QCheckBox(t("pref.pb_autoplay"))
        self.exact_seek_chk = QCheckBox(t("pref.pb_exact_seek"))
        self.osd_chk = QCheckBox(t("pref.pb_osd"))

        self.seek_short_spin = QDoubleSpinBox()
        self.seek_short_spin.setRange(1.0, 60.0)
        self.seek_short_spin.setSuffix(" s")
        self.seek_med_spin = QDoubleSpinBox()
        self.seek_med_spin.setRange(5.0, 300.0)
        self.seek_med_spin.setSuffix(" s")
        self.seek_long_spin = QDoubleSpinBox()
        self.seek_long_spin.setRange(10.0, 600.0)
        self.seek_long_spin.setSuffix(" s")

        form.addRow(t("pref.pb_discover_label"), self.discover_combo)
        form.addRow(t("pref.pb_eof_label"), self.eof_combo)
        form.addRow(t("pref.pb_seek_short"), self.seek_short_spin)
        form.addRow(t("pref.pb_seek_med"), self.seek_med_spin)
        form.addRow(t("pref.pb_seek_long"), self.seek_long_spin)
        form.addRow("", self.resume_chk)
        form.addRow("", self.autoplay_chk)
        form.addRow("", self.exact_seek_chk)
        form.addRow("", self.osd_chk)
        lay.addWidget(box)
        lay.addStretch(1)
        return w

    def _build_video_page(self) -> QWidget:
        t = self._tr.t
        w = QWidget()
        lay = QVBoxLayout(w)
        box = QGroupBox(t("pref.cat_video"))
        form = QFormLayout(box)

        self.backend_combo = QComboBox()
        self.backend_combo.addItem(t("pref.vid_backend_auto"), "auto")
        self.backend_combo.addItem(t("pref.vid_backend_mpv"), "mpv")
        self.backend_combo.addItem(t("pref.vid_backend_gst"), "gstreamer")
        self.backend_combo.addItem(t("pref.vid_backend_qt"), "qt")

        self.hwdec_combo = QComboBox()
        for m in HWDEC_MODES:
            self.hwdec_combo.addItem(m, m)

        self.quality_combo = QComboBox()
        quality_keys = {
            "high-quality": "pref.vid_quality_hq",
            "balanced": "pref.vid_quality_bal",
            "fast": "pref.vid_quality_fast",
        }
        for q in VIDEO_QUALITY_PROFILES:
            self.quality_combo.addItem(t(quality_keys[q]) if q in quality_keys else q, q)

        self.hdr_tm_combo = QComboBox()
        tm_keys = {
            "bt.2446a": "pref.vid_hdr_bt2446a",
            "auto": "pref.vid_hdr_auto",
            "hable": "pref.vid_hdr_hable",
            "reinhard": "pref.vid_hdr_reinhard",
            "mobius": "pref.vid_hdr_mobius",
            "clip": "pref.vid_hdr_clip",
        }
        for tm in HDR_TONE_MAPPING_MODES:
            self.hdr_tm_combo.addItem(t(tm_keys[tm]) if tm in tm_keys else tm, tm)

        self.cache_mb_spin = QSpinBox()
        self.cache_mb_spin.setRange(64, 1024)
        self.cache_mb_spin.setSingleStep(50)
        self.cache_mb_spin.setSuffix(" MiB")

        self.threads_spin = QSpinBox()
        self.threads_spin.setRange(0, 64)
        self.threads_spin.setSpecialValueText(t("pref.vid_threads_auto"))

        self.deep10_chk = QCheckBox(t("pref.vid_deep10"))
        self.fast_sw_chk = QCheckBox(t("pref.vid_fast_sw_decode"))
        self.auto_resize_chk = QCheckBox(t("pref.vid_auto_resize"))
        self.preview_chk = QCheckBox(t("pref.vid_preview"))
        self.fs_autohide_chk = QCheckBox(t("pref.vid_fs_autohide"))

        self.shot_fmt_combo = QComboBox()
        self.shot_fmt_combo.addItem(t("pref.vid_shot_png"), "png")
        self.shot_fmt_combo.addItem(t("pref.vid_shot_jpg"), "jpg")

        dir_row = QHBoxLayout()
        self.shot_dir_edit = QLineEdit()
        self.shot_dir_edit.setPlaceholderText(str(get_default_screenshots_dir()))
        browse_btn = QPushButton("...")
        browse_btn.setFixedWidth(34)
        browse_btn.clicked.connect(self._browse_shot_dir)
        dir_row.addWidget(self.shot_dir_edit, 1)
        dir_row.addWidget(browse_btn)

        form.addRow(t("pref.vid_backend_label"), self.backend_combo)
        form.addRow(t("pref.vid_hwdec_label"), self.hwdec_combo)
        form.addRow(t("pref.vid_quality_label"), self.quality_combo)
        form.addRow(t("pref.vid_hdr_label"), self.hdr_tm_combo)
        form.addRow(t("pref.vid_cache_label"), self.cache_mb_spin)
        form.addRow(t("pref.vid_threads_label"), self.threads_spin)
        form.addRow(t("pref.vid_shot_fmt_label"), self.shot_fmt_combo)
        form.addRow(t("pref.vid_shot_dir_label"), dir_row)
        form.addRow("", self.deep10_chk)
        form.addRow("", self.fast_sw_chk)
        form.addRow("", self.auto_resize_chk)
        form.addRow("", self.preview_chk)
        form.addRow("", self.fs_autohide_chk)
        lay.addWidget(box)
        lay.addStretch(1)
        return w

    def _browse_shot_dir(self) -> None:
        chosen = QFileDialog.getExistingDirectory(
            self,
            self._tr.t("pref.vid_shot_dir_dialog"),
            self.shot_dir_edit.text() or str(Path.home()),
        )
        if chosen:
            self.shot_dir_edit.setText(chosen)

    def _build_audio_page(self) -> QWidget:
        t = self._tr.t
        w = QWidget()
        lay = QVBoxLayout(w)
        box = QGroupBox(t("pref.cat_audio"))
        form = QFormLayout(box)

        self.audio_dev_combo = QComboBox()
        for dev_id, dev_lbl in self._audio_devices:
            self.audio_dev_combo.addItem(dev_lbl, dev_id)

        self.vol_max_combo = QComboBox()
        self.vol_max_combo.addItem(t("pref.aud_vol_200"), 200)
        self.vol_max_combo.addItem(t("pref.aud_vol_150"), 150)
        self.vol_max_combo.addItem(t("pref.aud_vol_100"), 100)

        self.vol_step_spin = QSpinBox()
        self.vol_step_spin.setRange(1, 20)
        self.vol_step_spin.setSuffix("%")

        self.exclusive_chk = QCheckBox(t("pref.aud_exclusive"))
        self.bit_perfect_chk = QCheckBox(t("pref.aud_bit_perfect"))
        self.spdif_chk = QCheckBox(t("pref.aud_spdif"))
        self.gapless_chk = QCheckBox(t("pref.aud_gapless"))
        self.pitch_chk = QCheckBox(t("pref.aud_pitch"))
        self.norm_default_chk = QCheckBox(t("pref.aud_norm"))

        form.addRow(t("pref.aud_device_label"), self.audio_dev_combo)
        form.addRow(t("pref.aud_vol_max_label"), self.vol_max_combo)
        form.addRow(t("pref.aud_vol_step_label"), self.vol_step_spin)
        form.addRow("", self.exclusive_chk)
        form.addRow("", self.bit_perfect_chk)
        form.addRow("", self.spdif_chk)
        form.addRow("", self.gapless_chk)
        form.addRow("", self.pitch_chk)
        form.addRow("", self.norm_default_chk)
        lay.addWidget(box)
        lay.addStretch(1)
        return w

    def _build_subtitles_page(self) -> QWidget:
        t = self._tr.t
        w = QWidget()
        lay = QVBoxLayout(w)
        box = QGroupBox(t("pref.cat_subtitles"))
        form = QFormLayout(box)

        self.sub_auto_chk = QCheckBox(t("pref.sub_auto"))
        self.sub_font_edit = QLineEdit()
        self.sub_size_spin = QSpinBox()
        self.sub_size_spin.setRange(16, 96)
        self.sub_bold_chk = QCheckBox(t("pref.sub_bold"))
        self.sub_color_edit = QLineEdit()
        self.sub_outline_spin = QDoubleSpinBox()
        self.sub_outline_spin.setRange(0.0, 6.0)
        self.sub_outline_spin.setSingleStep(0.2)

        self.sub_codepage_combo = QComboBox()
        for cp_id, cp_lbl in _SUBTITLE_CODEPAGES:
            label = t("pref.sub_codepage_auto") if cp_id == "auto" else cp_lbl
            self.sub_codepage_combo.addItem(label, cp_id)

        form.addRow("", self.sub_auto_chk)
        form.addRow(t("pref.sub_font_label"), self.sub_font_edit)
        form.addRow(t("pref.sub_size_label"), self.sub_size_spin)
        form.addRow("", self.sub_bold_chk)
        form.addRow(t("pref.sub_color_label"), self.sub_color_edit)
        form.addRow(t("pref.sub_outline_label"), self.sub_outline_spin)
        form.addRow(t("pref.sub_codepage_label"), self.sub_codepage_combo)
        lay.addWidget(box)
        lay.addStretch(1)
        return w

    def _build_input_page(self) -> QWidget:
        t = self._tr.t
        w = QWidget()
        lay = QVBoxLayout(w)

        mouse_box = QGroupBox(t("pref.inp_mouse_box"))
        mf = QFormLayout(mouse_box)
        self.left_click_combo = QComboBox()
        self.left_click_combo.addItem(t("pref.inp_act_play_default"), "play_pause")
        self.left_click_combo.addItem(t("pref.inp_act_none"), "none")

        self.dbl_click_combo = QComboBox()
        self.dbl_click_combo.addItem(t("pref.inp_act_fullscreen"), "fullscreen")
        self.dbl_click_combo.addItem(t("pref.inp_act_play"), "play_pause")
        self.dbl_click_combo.addItem(t("pref.inp_act_none"), "none")

        self.wheel_combo = QComboBox()
        self.wheel_combo.addItem(t("pref.inp_wheel_vol"), "volume")
        self.wheel_combo.addItem(t("pref.inp_wheel_seek"), "seek")

        self.drag_move_chk = QCheckBox(t("pref.inp_drag_move"))

        mf.addRow(t("pref.inp_left_click"), self.left_click_combo)
        mf.addRow(t("pref.inp_dbl_click"), self.dbl_click_combo)
        mf.addRow(t("pref.inp_wheel"), self.wheel_combo)
        mf.addRow("", self.drag_move_chk)
        lay.addWidget(mouse_box)

        kb_box = QGroupBox(t("pref.inp_hotkey_box"))
        kb_lay = QVBoxLayout(kb_box)
        table = QTableWidget(len(SHORTCUT_CATALOG), 3)
        table.setHorizontalHeaderLabels([t("pref.inp_col_category"), t("pref.inp_col_shortcut"), t("pref.inp_col_action")])
        table.verticalHeader().setVisible(False)
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        table.setAlternatingRowColors(True)
        is_zh = self._tr.lang.startswith("zh")
        for r, entry in enumerate(SHORTCUT_CATALOG):
            table.setItem(r, 0, QTableWidgetItem(entry.category))
            table.setItem(r, 1, QTableWidgetItem(entry.key))
            table.setItem(r, 2, QTableWidgetItem(entry.label_zh if is_zh else entry.label_en))
        table.resizeColumnsToContents()
        kb_lay.addWidget(table)
        lay.addWidget(kb_box, 1)
        return w

    def _build_diagnostics_page(self) -> QWidget:
        """Build lightweight Diagnostics UI immediately; populate asynchronously from worker thread."""
        t = self._tr.t
        w = QWidget()
        lay = QVBoxLayout(w)

        box = QGroupBox(t("pref.diag_engine_box"))
        bl = QVBoxLayout(box)
        bl.addWidget(QLabel(t("pref.diag_active_engine", name=self._active_backend_name or "N/A")))

        self._diag_engine_tbl = QTableWidget(1, 3)
        self._diag_engine_tbl.setHorizontalHeaderLabels(
            [t("pref.diag_col_component"), t("pref.diag_col_status"), t("pref.diag_col_details")]
        )
        self._diag_engine_tbl.verticalHeader().setVisible(False)
        self._diag_engine_tbl.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._diag_engine_tbl.setItem(0, 0, QTableWidgetItem("..."))
        self._diag_engine_tbl.setItem(0, 1, QTableWidgetItem(t("pref.diag_probing")))
        self._diag_engine_tbl.setItem(0, 2, QTableWidgetItem(""))
        self._diag_engine_tbl.resizeColumnsToContents()
        bl.addWidget(self._diag_engine_tbl)
        lay.addWidget(box, 1)

        hw_box = QGroupBox(t("pref.diag_hw_box"))
        hw_lay = QVBoxLayout(hw_box)
        self._diag_hw_verdict = QLabel(t("pref.diag_probing"))
        self._diag_hw_verdict.setWordWrap(True)
        hw_lay.addWidget(self._diag_hw_verdict)

        self._diag_hw_tbl = QTableWidget(0, 2)
        self._diag_hw_tbl.setHorizontalHeaderLabels([t("pref.diag_col_cap"), t("pref.diag_col_driver")])
        self._diag_hw_tbl.verticalHeader().setVisible(False)
        self._diag_hw_tbl.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        hw_lay.addWidget(self._diag_hw_tbl)
        lay.addWidget(hw_box, 1)
        return w

    def _start_async_diagnostics_probe(self) -> None:
        self._probe_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="pot-hw-probe")

        def _worker() -> None:
            payload = run_diagnostics_probe()
            if self._closing:
                return
            try:
                self._diagnosticsReady.emit(payload)
            except RuntimeError:
                pass

        self._probe_executor.submit(_worker)

    def _on_diagnostics_ready(self, payload: dict[str, Any]) -> None:
        if self._closing:
            return
        t = self._tr.t
        probes = payload.get("probes") or []
        ff = str(payload.get("ffmpeg") or "")
        hw = payload.get("hw")

        tbl = self._diag_engine_tbl
        tbl.setRowCount(len(probes) + 1)
        for i, pr in enumerate(probes):
            status_txt = t("pref.diag_avail_ver", ver=pr.version) if pr.available else t("pref.diag_missing")
            tbl.setItem(i, 0, QTableWidgetItem(pr.name))
            tbl.setItem(i, 1, QTableWidgetItem(status_txt))
            tbl.setItem(i, 2, QTableWidgetItem(pr.detail))
        tbl.setItem(len(probes), 0, QTableWidgetItem(t("pref.diag_ffmpeg_name")))
        tbl.setItem(len(probes), 1, QTableWidgetItem(t("pref.diag_avail") if ff else t("pref.diag_missing")))
        tbl.setItem(len(probes), 2, QTableWidgetItem(ff or t("pref.diag_ffmpeg_hint")))
        tbl.resizeColumnsToContents()

        if hw is not None:
            self._diag_hw_verdict.setText(t("pref.diag_hw_status", summary=hw.uhd_readiness_summary))
            ready_lbl = t("pref.diag_ready")
            unavail_lbl = t("pref.diag_unavail")
            hw_rows = [
                (t("pref.diag_cap_gpu"), ", ".join(hw.gpu_adapters) or t("pref.diag_unknown_gpu")),
                (t("pref.diag_cap_vaapi"), f"{ready_lbl if hw.vaapi_available else unavail_lbl} — {hw.vaapi_detail}"),
                (t("pref.diag_cap_nvdec"), f"{ready_lbl if hw.nvdec_available else unavail_lbl} — {hw.nvdec_detail}"),
                (t("pref.diag_cap_vulkan"), f"{ready_lbl if hw.vulkan_available else unavail_lbl} — {hw.vulkan_detail}"),
                (t("pref.diag_cap_audio"), f"{hw.audio_server}  |  ALSA: {ready_lbl if hw.alsa_available else 'N/A'}"),
            ]
            hw_tbl = self._diag_hw_tbl
            hw_tbl.setRowCount(len(hw_rows))
            for idx, (k, v) in enumerate(hw_rows):
                hw_tbl.setItem(idx, 0, QTableWidgetItem(k))
                hw_tbl.setItem(idx, 1, QTableWidgetItem(v))
            hw_tbl.resizeColumnsToContents()

    def _shutdown_probe_executor(self) -> None:
        self._closing = True
        if self._probe_executor is not None:
            self._probe_executor.shutdown(wait=False, cancel_futures=True)
            self._probe_executor = None

    def done(self, result: int) -> None:
        self._shutdown_probe_executor()
        super().done(result)

    def closeEvent(self, event) -> None:
        self._shutdown_probe_executor()
        super().closeEvent(event)

    # ------------------------------------------------------------------
    # Load / Save Config
    # ------------------------------------------------------------------
    @staticmethod
    def _set_combo_data(combo: QComboBox, val) -> None:
        for i in range(combo.count()):
            if combo.itemData(i) == val:
                combo.setCurrentIndex(i)
                return

    def _load_from_config(self) -> None:
        c = self._cfg
        self._set_combo_data(self.lang_combo, c.get("general.language", "auto"))
        self._set_combo_data(self.frame_combo, c.get("general.frame_mode", FRAME_MINIMAL))
        self._set_combo_data(self.ontop_combo, c.get("general.always_on_top", ON_TOP_NEVER))
        self._set_combo_data(self.accent_combo, c.get("general.accent_color", "#f0b90b"))
        boss_key = str(c.get("general.boss_key", "F12") or "F12")
        if self.boss_key_combo.findText(boss_key) < 0:
            self.boss_key_combo.addItem(boss_key, boss_key)
        self.boss_key_combo.setCurrentText(boss_key)
        self.multi_inst_chk.setChecked(bool(c.get("general.multiple_instances", False)))
        self.remember_geom_chk.setChecked(bool(c.get("general.remember_window_geometry", True)))
        self.tray_chk.setChecked(bool(c.get("general.show_tray_icon", True)))
        self.min_tray_chk.setChecked(bool(c.get("general.minimize_to_tray", False)))

        self._set_combo_data(self.discover_combo, c.get("playback.auto_discover_siblings", DISCOVER_SIMILAR))
        self._set_combo_data(self.eof_combo, c.get("playback.eof_action", EOF_STOP))
        self.resume_chk.setChecked(bool(c.get("playback.remember_position", True)))
        self.autoplay_chk.setChecked(bool(c.get("playback.auto_play_on_open", True)))
        self.exact_seek_chk.setChecked(bool(c.get("playback.exact_seek", False)))
        self.osd_chk.setChecked(bool(c.get("playback.osd_enabled", True)))
        self.seek_short_spin.setValue(float(c.get("playback.seek_short", 5.0)))
        self.seek_med_spin.setValue(float(c.get("playback.seek_medium", 30.0)))
        self.seek_long_spin.setValue(float(c.get("playback.seek_long", 60.0)))

        self._set_combo_data(self.backend_combo, c.get("video.backend", "auto"))
        self._set_combo_data(self.hwdec_combo, c.get("video.hwdec", "auto-safe"))
        self._set_combo_data(self.quality_combo, c.get("video.quality_profile", "high-quality"))
        self._set_combo_data(self.hdr_tm_combo, c.get("video.hdr_tone_mapping", "bt.2446a"))
        self.cache_mb_spin.setValue(int(c.get("video.demuxer_cache_mb", 400)))
        self.threads_spin.setValue(int(c.get("video.vd_lavc_threads", 0)))
        self.deep10_chk.setChecked(bool(c.get("video.deep_color_10bit", True)))
        self.fast_sw_chk.setChecked(bool(c.get("video.fast_sw_decode", False)))
        self._set_combo_data(self.shot_fmt_combo, c.get("video.screenshot_format", "png"))
        self.shot_dir_edit.setText(str(c.get("video.screenshot_dir", "")))
        self.auto_resize_chk.setChecked(bool(c.get("video.auto_resize_window", True)))
        self.preview_chk.setChecked(bool(c.get("video.seekbar_preview", True)))
        self.fs_autohide_chk.setChecked(bool(c.get("video.auto_hide_controls_fs", True)))

        saved_dev = str(c.get("audio.audio_device", "auto"))
        if self.audio_dev_combo.findData(saved_dev) < 0 and saved_dev:
            self.audio_dev_combo.addItem(saved_dev, saved_dev)
        self._set_combo_data(self.audio_dev_combo, saved_dev)
        self._set_combo_data(self.vol_max_combo, int(c.get("audio.volume_max", 200)))
        self.vol_step_spin.setValue(int(c.get("audio.volume_step", 5)))
        self.exclusive_chk.setChecked(bool(c.get("audio.exclusive_mode", False)))
        self.bit_perfect_chk.setChecked(bool(c.get("audio.bit_perfect", False)))
        self.spdif_chk.setChecked(bool(c.get("audio.spdif_passthrough", False)))
        self.gapless_chk.setChecked(bool(c.get("audio.gapless_audio", True)))
        self.pitch_chk.setChecked(bool(c.get("audio.pitch_correction", True)))
        self.norm_default_chk.setChecked(bool(c.get("audio.normalizer", False)))

        self.sub_auto_chk.setChecked(bool(c.get("subtitles.auto_load", True)))
        self.sub_font_edit.setText(str(c.get("subtitles.font_family", "Noto Sans CJK SC")))
        self.sub_size_spin.setValue(int(c.get("subtitles.font_size", 42)))
        self.sub_bold_chk.setChecked(bool(c.get("subtitles.font_bold", False)))
        self.sub_color_edit.setText(str(c.get("subtitles.font_color", "#FFFFFF")))
        self.sub_outline_spin.setValue(float(c.get("subtitles.outline_size", 2.2)))
        saved_cp = str(c.get("subtitles.codepage", "auto") or "auto")
        if self.sub_codepage_combo.findData(saved_cp) < 0:
            self.sub_codepage_combo.addItem(saved_cp, saved_cp)
        self._set_combo_data(self.sub_codepage_combo, saved_cp)

        self._set_combo_data(self.left_click_combo, c.get("input.left_click_action", "play_pause"))
        self._set_combo_data(self.dbl_click_combo, c.get("input.double_click_action", "fullscreen"))
        self._set_combo_data(self.wheel_combo, c.get("input.wheel_action", "volume"))
        self.drag_move_chk.setChecked(bool(c.get("input.drag_video_moves_window", True)))

    def _apply(self) -> None:
        c = self._cfg
        c.set("general.language", self.lang_combo.currentData())
        c.set("general.frame_mode", self.frame_combo.currentData())
        c.set("general.always_on_top", self.ontop_combo.currentData())
        c.set("general.accent_color", self.accent_combo.currentData())
        c.set("general.boss_key", self.boss_key_combo.currentText().strip() or "F12")
        c.set("general.multiple_instances", self.multi_inst_chk.isChecked())
        c.set("general.remember_window_geometry", self.remember_geom_chk.isChecked())
        c.set("general.show_tray_icon", self.tray_chk.isChecked())
        c.set("general.minimize_to_tray", self.min_tray_chk.isChecked())

        c.set("playback.auto_discover_siblings", self.discover_combo.currentData())
        c.set("playback.eof_action", self.eof_combo.currentData())
        c.set("playback.remember_position", self.resume_chk.isChecked())
        c.set("playback.auto_play_on_open", self.autoplay_chk.isChecked())
        c.set("playback.exact_seek", self.exact_seek_chk.isChecked())
        c.set("playback.osd_enabled", self.osd_chk.isChecked())
        c.set("playback.seek_short", float(self.seek_short_spin.value()))
        c.set("playback.seek_medium", float(self.seek_med_spin.value()))
        c.set("playback.seek_long", float(self.seek_long_spin.value()))

        c.set("video.backend", self.backend_combo.currentData())
        c.set("video.hwdec", self.hwdec_combo.currentData())
        c.set("video.quality_profile", self.quality_combo.currentData())
        c.set("video.hdr_tone_mapping", self.hdr_tm_combo.currentData())
        c.set("video.demuxer_cache_mb", int(self.cache_mb_spin.value()))
        c.set("video.vd_lavc_threads", int(self.threads_spin.value()))
        c.set("video.deep_color_10bit", self.deep10_chk.isChecked())
        c.set("video.fast_sw_decode", self.fast_sw_chk.isChecked())
        c.set("video.screenshot_format", self.shot_fmt_combo.currentData())
        c.set("video.screenshot_dir", self.shot_dir_edit.text().strip())
        c.set("video.auto_resize_window", self.auto_resize_chk.isChecked())
        c.set("video.seekbar_preview", self.preview_chk.isChecked())
        c.set("video.auto_hide_controls_fs", self.fs_autohide_chk.isChecked())

        c.set("audio.audio_device", self.audio_dev_combo.currentData() or "auto")
        c.set("audio.volume_max", int(self.vol_max_combo.currentData()))
        c.set("audio.volume_step", int(self.vol_step_spin.value()))
        c.set("audio.exclusive_mode", self.exclusive_chk.isChecked())
        c.set("audio.bit_perfect", self.bit_perfect_chk.isChecked())
        c.set("audio.spdif_passthrough", self.spdif_chk.isChecked())
        c.set("audio.gapless_audio", self.gapless_chk.isChecked())
        c.set("audio.pitch_correction", self.pitch_chk.isChecked())
        c.set("audio.normalizer", self.norm_default_chk.isChecked())

        c.set("subtitles.auto_load", self.sub_auto_chk.isChecked())
        c.set("subtitles.font_family", self.sub_font_edit.text().strip() or "Noto Sans CJK SC")
        c.set("subtitles.font_size", int(self.sub_size_spin.value()))
        c.set("subtitles.font_bold", self.sub_bold_chk.isChecked())
        c.set("subtitles.font_color", self.sub_color_edit.text().strip() or "#FFFFFF")
        c.set("subtitles.outline_size", float(self.sub_outline_spin.value()))
        c.set("subtitles.codepage", self.sub_codepage_combo.currentData() or "auto")

        c.set("input.left_click_action", self.left_click_combo.currentData())
        c.set("input.double_click_action", self.dbl_click_combo.currentData())
        c.set("input.wheel_action", self.wheel_combo.currentData())
        c.set("input.drag_video_moves_window", self.drag_move_chk.isChecked())

        c.save()
        self.settingsApplied.emit()

    def _ok(self) -> None:
        self._apply()
        self.accept()

    def _reset_defaults(self) -> None:
        self._cfg.reset_defaults()
        self._load_from_config()
        self.settingsApplied.emit()
