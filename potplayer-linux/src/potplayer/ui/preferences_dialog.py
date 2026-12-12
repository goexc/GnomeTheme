"""Authentic PotPlayer F5 Two-Pane Tree Preferences Window."""

from __future__ import annotations

import shutil
from pathlib import Path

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


class PreferencesDialog(QDialog):
    """PotPlayer F5 Preferences Dialog with category tree & live Apply."""

    settingsApplied = Signal()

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

        self.setWindowTitle(tr.t("pref.title"))
        self.resize(800, 560)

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

        self._load_from_config()

    def _on_category_changed(self, current, _prev) -> None:
        if current is not None:
            idx = current.data(0, Qt.ItemDataRole.UserRole)
            if isinstance(idx, int):
                self.stack.setCurrentIndex(idx)

    # ------------------------------------------------------------------
    # Pages
    # ------------------------------------------------------------------
    def _build_general_page(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        box = QGroupBox(self._tr.t("pref.cat_general"))
        form = QFormLayout(box)

        self.lang_combo = QComboBox()
        for code, name in SUPPORTED_LANGUAGES:
            self.lang_combo.addItem(name, code)

        self.frame_combo = QComboBox()
        self.frame_combo.addItem(self._tr.t("menu.frame_minimal"), FRAME_MINIMAL)
        self.frame_combo.addItem(self._tr.t("menu.frame_borderless"), FRAME_BORDERLESS)

        self.ontop_combo = QComboBox()
        self.ontop_combo.addItem(self._tr.t("menu.on_top_never"), ON_TOP_NEVER)
        self.ontop_combo.addItem(self._tr.t("menu.on_top_always"), ON_TOP_ALWAYS)
        self.ontop_combo.addItem(self._tr.t("menu.on_top_playing"), ON_TOP_WHILE_PLAYING)

        self.accent_combo = QComboBox()
        for name, hex_c in (
            ("PotPlayer Gold (#f0b90b)", "#f0b90b"),
            ("Aero Sky Blue (#38bdf8)", "#38bdf8"),
            ("Emerald (#22c55e)", "#22c55e"),
            ("Coral Red (#f87171)", "#f87171"),
            ("Violet (#a78bfa)", "#a78bfa"),
        ):
            self.accent_combo.addItem(name, hex_c)

        self.multi_inst_chk = QCheckBox("Allow Multiple Instances (uncheck for PotPlayer single-instance IPC)")
        self.remember_geom_chk = QCheckBox("Remember Last Window Position & Size")
        self.tray_chk = QCheckBox("Show System Tray Icon")
        self.min_tray_chk = QCheckBox("Minimize to System Tray")

        form.addRow("Language / 语言:", self.lang_combo)
        form.addRow("Window Style:", self.frame_combo)
        form.addRow("Always on Top:", self.ontop_combo)
        form.addRow("Accent Color:", self.accent_combo)
        form.addRow("", self.multi_inst_chk)
        form.addRow("", self.remember_geom_chk)
        form.addRow("", self.tray_chk)
        form.addRow("", self.min_tray_chk)
        lay.addWidget(box)
        lay.addStretch(1)
        return w

    def _build_playback_page(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        box = QGroupBox(self._tr.t("pref.cat_playback"))
        form = QFormLayout(box)

        self.discover_combo = QComboBox()
        self.discover_combo.addItem("Open similar files in folder (PotPlayer Default)", DISCOVER_SIMILAR)
        self.discover_combo.addItem("Open all media files in folder", DISCOVER_ALL_IN_FOLDER)
        self.discover_combo.addItem("Open selected file only", DISCOVER_SELECTED_ONLY)

        self.eof_combo = QComboBox()
        self.eof_combo.addItem("Stop at end of playlist", EOF_STOP)
        self.eof_combo.addItem("Repeat playlist", EOF_REPEAT_ALL)
        self.eof_combo.addItem("Exit PotPlayer", EOF_CLOSE_APP)

        self.resume_chk = QCheckBox("Remember playback position per file")
        self.autoplay_chk = QCheckBox("Auto-play immediately when opening files")
        self.exact_seek_chk = QCheckBox("Prefer exact frame seek over fast keyframe seek")
        self.osd_chk = QCheckBox("Show top-left PotPlayer OSD messages")

        self.seek_short_spin = QDoubleSpinBox()
        self.seek_short_spin.setRange(1.0, 60.0)
        self.seek_short_spin.setSuffix(" s")
        self.seek_med_spin = QDoubleSpinBox()
        self.seek_med_spin.setRange(5.0, 300.0)
        self.seek_med_spin.setSuffix(" s")
        self.seek_long_spin = QDoubleSpinBox()
        self.seek_long_spin.setRange(10.0, 600.0)
        self.seek_long_spin.setSuffix(" s")

        form.addRow("Auto-open Folder Files:", self.discover_combo)
        form.addRow("End of Playlist:", self.eof_combo)
        form.addRow("Left / Right Seek:", self.seek_short_spin)
        form.addRow("Ctrl+Left / Right Seek:", self.seek_med_spin)
        form.addRow("Shift+Left / Right Seek:", self.seek_long_spin)
        form.addRow("", self.resume_chk)
        form.addRow("", self.autoplay_chk)
        form.addRow("", self.exact_seek_chk)
        form.addRow("", self.osd_chk)
        lay.addWidget(box)
        lay.addStretch(1)
        return w

    def _build_video_page(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        box = QGroupBox(self._tr.t("pref.cat_video"))
        form = QFormLayout(box)

        self.backend_combo = QComboBox()
        self.backend_combo.addItem("Auto (libmpv → GStreamer → QtMultimedia)", "auto")
        self.backend_combo.addItem("libmpv (OpenGL Zero-Copy)", "mpv")
        self.backend_combo.addItem("GStreamer 1.0", "gstreamer")
        self.backend_combo.addItem("QtMultimedia", "qt")

        self.hwdec_combo = QComboBox()
        for m in HWDEC_MODES:
            self.hwdec_combo.addItem(m, m)

        self.quality_combo = QComboBox()
        quality_labels = {
            "high-quality": "High Quality (Spline36 + Linear Downscaling + Sigmoid)",
            "balanced": "Balanced (Bicubic Fast + Mitchell)",
            "fast": "Fast (Low-CPU / VMware 4K-8K Friendly)",
        }
        for q in VIDEO_QUALITY_PROFILES:
            self.quality_combo.addItem(quality_labels.get(q, q), q)

        self.hdr_tm_combo = QComboBox()
        tm_labels = {
            "bt.2446a": "BT.2446a (Recommended HDR→SDR)",
            "auto": "Auto (Engine Default)",
            "hable": "Hable (Filmic Highlight Roll-Off)",
            "reinhard": "Reinhard",
            "mobius": "Mobius (Hue-Preserving)",
            "clip": "Clip (Hard Peak Clip)",
        }
        for tm in HDR_TONE_MAPPING_MODES:
            self.hdr_tm_combo.addItem(tm_labels.get(tm, tm), tm)

        self.cache_mb_spin = QSpinBox()
        self.cache_mb_spin.setRange(64, 1024)
        self.cache_mb_spin.setSingleStep(50)
        self.cache_mb_spin.setSuffix(" MiB")

        self.threads_spin = QSpinBox()
        self.threads_spin.setRange(0, 64)
        self.threads_spin.setSpecialValueText("Auto (All CPU Cores)")

        self.deep10_chk = QCheckBox("10-bit Deep Color Pipeline (16-bit Float FBO + Auto Dither)")
        self.auto_resize_chk = QCheckBox("Auto-fit window size & aspect ratio to playing video")
        self.preview_chk = QCheckBox("Show thumbnail preview when hovering seekbar (requires ffmpeg)")
        self.fs_autohide_chk = QCheckBox("Auto-hide controls & cursor in Fullscreen / Borderless mode")

        self.shot_fmt_combo = QComboBox()
        self.shot_fmt_combo.addItem("PNG (Lossless)", "png")
        self.shot_fmt_combo.addItem("JPEG (Compact)", "jpg")

        dir_row = QHBoxLayout()
        self.shot_dir_edit = QLineEdit()
        self.shot_dir_edit.setPlaceholderText(str(get_default_screenshots_dir()))
        browse_btn = QPushButton("...")
        browse_btn.setFixedWidth(34)
        browse_btn.clicked.connect(self._browse_shot_dir)
        dir_row.addWidget(self.shot_dir_edit, 1)
        dir_row.addWidget(browse_btn)

        form.addRow("Playback Engine (restart):", self.backend_combo)
        form.addRow("Hardware Decoding (H/W):", self.hwdec_combo)
        form.addRow("4K/8K Scaling Profile:", self.quality_combo)
        form.addRow("HDR → SDR Tone Mapping:", self.hdr_tm_combo)
        form.addRow("4K/8K Demuxer Cache:", self.cache_mb_spin)
        form.addRow("Software Decode Threads:", self.threads_spin)
        form.addRow("Screenshot Format:", self.shot_fmt_combo)
        form.addRow("Screenshots Folder:", dir_row)
        form.addRow("", self.deep10_chk)
        form.addRow("", self.auto_resize_chk)
        form.addRow("", self.preview_chk)
        form.addRow("", self.fs_autohide_chk)
        lay.addWidget(box)
        lay.addStretch(1)
        return w

    def _browse_shot_dir(self) -> None:
        chosen = QFileDialog.getExistingDirectory(self, "Select Screenshots Folder", self.shot_dir_edit.text() or str(Path.home()))
        if chosen:
            self.shot_dir_edit.setText(chosen)

    def _build_audio_page(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        box = QGroupBox(self._tr.t("pref.cat_audio"))
        form = QFormLayout(box)

        self.audio_dev_combo = QComboBox()
        for dev_id, dev_lbl in self._audio_devices:
            self.audio_dev_combo.addItem(dev_lbl, dev_id)

        self.vol_max_combo = QComboBox()
        self.vol_max_combo.addItem("200% (PotPlayer Software Amplification)", 200)
        self.vol_max_combo.addItem("150%", 150)
        self.vol_max_combo.addItem("100% (Standard)", 100)

        self.vol_step_spin = QSpinBox()
        self.vol_step_spin.setRange(1, 20)
        self.vol_step_spin.setSuffix("%")

        self.exclusive_chk = QCheckBox("Hi-Fi Exclusive Output (ALSA / Exclusive Audio Access)")
        self.bit_perfect_chk = QCheckBox("Bit-Perfect Mode (Lock 100% Unity Volume & Bypass Software DSP/EQ)")
        self.spdif_chk = QCheckBox("S/PDIF & HDMI Bitstream Passthrough (AC3 / E-AC3 / DTS / TrueHD)")
        self.gapless_chk = QCheckBox("Gapless Lossless Album Playback (FLAC / WAV / CUE)")
        self.pitch_chk = QCheckBox("Preserve audio pitch when changing playback speed")
        self.norm_default_chk = QCheckBox("Enable Dynamic Volume Normalizer (Shift+N)")

        form.addRow("Audio Output Device:", self.audio_dev_combo)
        form.addRow("Max Volume Limit:", self.vol_max_combo)
        form.addRow("Volume Step (Up/Down/Wheel):", self.vol_step_spin)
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
        w = QWidget()
        lay = QVBoxLayout(w)
        box = QGroupBox(self._tr.t("pref.cat_subtitles"))
        form = QFormLayout(box)

        self.sub_auto_chk = QCheckBox("Automatically load matching external subtitles in folder")
        self.sub_font_edit = QLineEdit()
        self.sub_size_spin = QSpinBox()
        self.sub_size_spin.setRange(16, 96)
        self.sub_bold_chk = QCheckBox("Bold subtitle font")
        self.sub_color_edit = QLineEdit()
        self.sub_outline_spin = QDoubleSpinBox()
        self.sub_outline_spin.setRange(0.0, 6.0)
        self.sub_outline_spin.setSingleStep(0.2)

        form.addRow("", self.sub_auto_chk)
        form.addRow("Font Family:", self.sub_font_edit)
        form.addRow("Font Size:", self.sub_size_spin)
        form.addRow("", self.sub_bold_chk)
        form.addRow("Text Color (#RRGGBB):", self.sub_color_edit)
        form.addRow("Outline Thickness:", self.sub_outline_spin)
        lay.addWidget(box)
        lay.addStretch(1)
        return w

    def _build_input_page(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)

        mouse_box = QGroupBox("Mouse Behavior")
        mf = QFormLayout(mouse_box)
        self.left_click_combo = QComboBox()
        self.left_click_combo.addItem("Play / Pause (PotPlayer Default)", "play_pause")
        self.left_click_combo.addItem("Do Nothing", "none")

        self.dbl_click_combo = QComboBox()
        self.dbl_click_combo.addItem("Toggle Fullscreen", "fullscreen")
        self.dbl_click_combo.addItem("Play / Pause", "play_pause")
        self.dbl_click_combo.addItem("Do Nothing", "none")

        self.wheel_combo = QComboBox()
        self.wheel_combo.addItem("Adjust Volume (Ctrl+Wheel to Seek)", "volume")
        self.wheel_combo.addItem("Seek Forward / Backward", "seek")

        self.drag_move_chk = QCheckBox("Drag video viewport to move window")

        mf.addRow("Left Click on Video:", self.left_click_combo)
        mf.addRow("Double Click on Video:", self.dbl_click_combo)
        mf.addRow("Mouse Wheel:", self.wheel_combo)
        mf.addRow("", self.drag_move_chk)
        lay.addWidget(mouse_box)

        kb_box = QGroupBox("PotPlayer Default Hotkey Reference")
        kb_lay = QVBoxLayout(kb_box)
        table = QTableWidget(len(SHORTCUT_CATALOG), 3)
        table.setHorizontalHeaderLabels(["Category", "Shortcut", "Action"])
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
        w = QWidget()
        lay = QVBoxLayout(w)

        box = QGroupBox("Runtime Engine Diagnostics")
        bl = QVBoxLayout(box)
        bl.addWidget(QLabel(f"Active Engine: <b>{self._active_backend_name or 'N/A'}</b>"))

        probes = probe_all_backends()
        tbl = QTableWidget(len(probes) + 1, 3)
        tbl.setHorizontalHeaderLabels(["Component", "Status", "Details"])
        tbl.verticalHeader().setVisible(False)
        tbl.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        for i, pr in enumerate(probes):
            tbl.setItem(i, 0, QTableWidgetItem(pr.name))
            tbl.setItem(i, 1, QTableWidgetItem(f"✓ Available ({pr.version})" if pr.available else "✗ Not Installed"))
            tbl.setItem(i, 2, QTableWidgetItem(pr.detail))
        ff = shutil.which("ffmpeg")
        tbl.setItem(len(probes), 0, QTableWidgetItem("FFmpeg (Preview / Storyboard)"))
        tbl.setItem(len(probes), 1, QTableWidgetItem("✓ Available" if ff else "✗ Not Installed"))
        tbl.setItem(len(probes), 2, QTableWidgetItem(ff or "Install ffmpeg for hover thumbnails & Alt+N storyboard"))
        tbl.resizeColumnsToContents()
        bl.addWidget(tbl)
        lay.addWidget(box, 1)

        hw_box = QGroupBox("4K / 8K Hardware Decode & Hi-Fi Audio Readiness")
        hw_lay = QVBoxLayout(hw_box)
        hw = probe_hardware_capabilities()
        verdict = QLabel(f"<b>Status:</b> {hw.uhd_readiness_summary}")
        verdict.setWordWrap(True)
        hw_lay.addWidget(verdict)

        hw_rows = [
            ("GPU Adapter", ", ".join(hw.gpu_adapters) or "Unknown / Headless"),
            ("VA-API (Intel/AMD)", f"{'✓ Ready' if hw.vaapi_available else '✗ Unavailable'} — {hw.vaapi_detail}"),
            ("NVDEC (NVIDIA)", f"{'✓ Ready' if hw.nvdec_available else '✗ Unavailable'} — {hw.nvdec_detail}"),
            ("Vulkan", f"{'✓ Ready' if hw.vulkan_available else '✗ Unavailable'} — {hw.vulkan_detail}"),
            ("Audio Pipeline", f"{hw.audio_server}  |  ALSA: {'Available' if hw.alsa_available else 'N/A'}"),
        ]
        hw_tbl = QTableWidget(len(hw_rows), 2)
        hw_tbl.setHorizontalHeaderLabels(["Capability", "Detected Hardware / Driver"])
        hw_tbl.verticalHeader().setVisible(False)
        hw_tbl.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        for idx, (k, v) in enumerate(hw_rows):
            hw_tbl.setItem(idx, 0, QTableWidgetItem(k))
            hw_tbl.setItem(idx, 1, QTableWidgetItem(v))
        hw_tbl.resizeColumnsToContents()
        hw_lay.addWidget(hw_tbl)
        lay.addWidget(hw_box, 1)
        return w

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
