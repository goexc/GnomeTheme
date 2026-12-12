"""Authentic PotPlayer F6 Dockable / Detachable Multi-Album Playlist Panel."""

from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPushButton,
    QTabBar,
    QVBoxLayout,
)

from ..core.constants import REPEAT_ALL, REPEAT_MODES, REPEAT_ONE, REPEAT_SEQUENTIAL, REPEAT_SHUFFLE
from ..core.media_types import format_timecode
from ..core.playlist import PlaylistManager
from .icons import glyph_icon


class PotPlaylistPanel(QFrame):
    """Right-hand dockable (or detachable) PotPlayer playlist drawer with multi-tab albums & search."""

    itemActivated = Signal(int)
    addFilesRequested = Signal()
    addFolderRequested = Signal()
    addUrlRequested = Signal()
    loadPlaylistRequested = Signal()
    savePlaylistRequested = Signal()
    filesDropped = Signal(list)
    repeatModeChanged = Signal(str)
    detachToggled = Signal()
    closeRequested = Signal()
    playlistMutated = Signal()

    def __init__(self, manager: PlaylistManager, tr, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("PotPlaylistPanel")
        self.setAcceptDrops(True)
        self.setMinimumWidth(240)
        self._manager = manager
        self._tr = tr
        self._filter_text = ""

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Header strip
        header = QFrame()
        header.setStyleSheet("background: #22252c; border-bottom: 1px solid #2e323c;")
        header.setFixedHeight(30)
        h_lay = QHBoxLayout(header)
        h_lay.setContentsMargins(8, 0, 4, 0)
        h_lay.setSpacing(4)

        self.title_lbl = QLabel(tr.t("pl.title"))
        self.title_lbl.setStyleSheet("color: #f0b90b; font-weight: 700; font-size: 9pt; border: none;")
        h_lay.addWidget(self.title_lbl)

        self.count_lbl = QLabel("")
        self.count_lbl.setStyleSheet("color: #8b94a5; font-size: 8.2pt; border: none;")
        h_lay.addWidget(self.count_lbl)
        h_lay.addStretch(1)

        self.new_album_btn = self._icon_btn("add", tr.t("pl.new_album"), 13)
        self.new_album_btn.clicked.connect(self._create_album)
        h_lay.addWidget(self.new_album_btn)

        self.detach_btn = self._icon_btn("detach", tr.t("pl.detach"), 13)
        self.detach_btn.clicked.connect(self.detachToggled)
        h_lay.addWidget(self.detach_btn)

        self.close_btn = self._icon_btn("win_close", tr.t("tip.close"), 12)
        self.close_btn.clicked.connect(self.closeRequested)
        h_lay.addWidget(self.close_btn)
        root.addWidget(header)

        # Multi-Album Tab Bar
        self.album_tabs = QTabBar()
        self.album_tabs.setExpanding(False)
        self.album_tabs.setDrawBase(False)
        self.album_tabs.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.album_tabs.customContextMenuRequested.connect(self._show_tab_menu)
        self.album_tabs.currentChanged.connect(self._on_album_changed)
        root.addWidget(self.album_tabs)

        # Filter / Search Box
        search_wrap = QHBoxLayout()
        search_wrap.setContentsMargins(6, 5, 6, 5)
        self.search_edit = QLineEdit()
        self.search_edit.setObjectName("PotSearchEdit")
        self.search_edit.setPlaceholderText(tr.t("pl.search_placeholder"))
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.textChanged.connect(self._on_filter_changed)
        search_wrap.addWidget(self.search_edit)
        root.addLayout(search_wrap)

        # Track List
        self.list_widget = QListWidget()
        self.list_widget.setObjectName("PotPlaylistView")
        self.list_widget.setAlternatingRowColors(True)
        self.list_widget.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.list_widget.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.list_widget.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.list_widget.itemDoubleClicked.connect(self._on_item_double_clicked)
        self.list_widget.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list_widget.customContextMenuRequested.connect(self._show_item_menu)
        self.list_widget.model().rowsMoved.connect(self._on_rows_reordered)
        root.addWidget(self.list_widget, 1)

        # Bottom PotPlayer Playlist Toolbar
        toolbar = QFrame()
        toolbar.setStyleSheet("background: #202329; border-top: 1px solid #2e323c;")
        toolbar.setFixedHeight(34)
        tb_lay = QHBoxLayout(toolbar)
        tb_lay.setContentsMargins(6, 2, 6, 2)
        tb_lay.setSpacing(4)

        self.add_btn = self._icon_btn("add", tr.t("pl.add"), 14)
        self.add_btn.clicked.connect(self._show_add_menu)
        self.rem_btn = self._icon_btn("remove", tr.t("pl.remove"), 14)
        self.rem_btn.clicked.connect(self._show_remove_menu)
        self.sort_btn = self._icon_btn("sort", tr.t("pl.sort"), 14)
        self.sort_btn.clicked.connect(self._show_sort_menu)
        self.repeat_btn = self._icon_btn("repeat_seq", tr.t("menu.order"), 14)
        self.repeat_btn.clicked.connect(self._cycle_repeat_mode)
        self.save_btn = self._icon_btn("save", tr.t("pl.save"), 14)
        self.save_btn.clicked.connect(self.savePlaylistRequested)

        for b in (self.add_btn, self.rem_btn, self.sort_btn):
            tb_lay.addWidget(b)
        tb_lay.addStretch(1)
        tb_lay.addWidget(self.repeat_btn)
        tb_lay.addWidget(self.save_btn)
        root.addWidget(toolbar)

        self.refresh()

    def _icon_btn(self, glyph: str, tip: str, size: int = 14) -> QPushButton:
        btn = QPushButton()
        btn.setProperty("class", "pot-transport-btn")
        btn.setFixedSize(26, 24)
        btn.setToolTip(tip)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setIcon(glyph_icon(glyph, "#cfd6e3", size))
        return btn

    def set_translator(self, tr) -> None:
        self._tr = tr
        self.title_lbl.setText(tr.t("pl.title"))
        self.search_edit.setPlaceholderText(tr.t("pl.search_placeholder"))
        self.new_album_btn.setToolTip(tr.t("pl.new_album"))
        self.detach_btn.setToolTip(tr.t("pl.detach"))
        self.add_btn.setToolTip(tr.t("pl.add"))
        self.rem_btn.setToolTip(tr.t("pl.remove"))
        self.sort_btn.setToolTip(tr.t("pl.sort"))
        self.save_btn.setToolTip(tr.t("pl.save"))
        self.refresh()

    def refresh(self) -> None:
        # Sync Album Tabs
        self.album_tabs.blockSignals(True)
        while self.album_tabs.count() > 0:
            self.album_tabs.removeTab(0)
        for alb in self._manager.albums:
            self.album_tabs.addTab(alb.name)
        self.album_tabs.setCurrentIndex(self._manager.active_album_index)
        self.album_tabs.blockSignals(False)

        # Sync Tracks
        album = self._manager.active_album
        self.list_widget.clear()
        needle = self._filter_text.strip().lower()

        bold_font = QFont(self.list_widget.font())
        bold_font.setBold(True)

        for idx, item in enumerate(album.items):
            if needle and needle not in item.title.lower() and needle not in item.path.lower():
                continue
            is_cur = idx == album.current_index
            prefix = "▶ " if is_cur else f"{idx + 1:02d}. "
            dur_str = f"   [{format_timecode(item.duration, always_hours=False)}]" if item.duration > 0 else ""
            row = QListWidgetItem(f"{prefix}{item.title}{dur_str}")
            row.setData(Qt.ItemDataRole.UserRole, idx)
            row.setToolTip(item.path)
            if is_cur:
                row.setForeground(QColor("#f0b90b"))
                row.setFont(bold_font)
            self.list_widget.addItem(row)
            if is_cur:
                self.list_widget.scrollToItem(row)

        self.count_lbl.setText(self._tr.t("pl.count", count=len(album.items)))
        self._update_repeat_icon()

    def _update_repeat_icon(self) -> None:
        mode = self._manager.repeat_mode
        icon_map = {
            REPEAT_SEQUENTIAL: ("repeat_seq", self._tr.t("menu.order_seq"), "#cfd6e3"),
            REPEAT_ONE: ("repeat_one", self._tr.t("menu.order_one"), "#f0b90b"),
            REPEAT_ALL: ("repeat_all", self._tr.t("menu.order_all"), "#f0b90b"),
            REPEAT_SHUFFLE: ("shuffle", self._tr.t("menu.order_shuffle"), "#38bdf8"),
        }
        glyph, tip, col = icon_map.get(mode, ("repeat_seq", "", "#cfd6e3"))
        self.repeat_btn.setIcon(glyph_icon(glyph, col, 14))
        self.repeat_btn.setToolTip(f"{self._tr.t('menu.order')}: {tip}")

    def _on_album_changed(self, idx: int) -> None:
        if 0 <= idx < len(self._manager.albums):
            self._manager.active_album_index = idx
            self.refresh()

    def _on_filter_changed(self, text: str) -> None:
        self._filter_text = text
        self.list_widget.setDragEnabled(not bool(text.strip()))
        self.refresh()

    def _on_item_double_clicked(self, item: QListWidgetItem) -> None:
        idx = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(idx, int):
            self.itemActivated.emit(idx)

    def _on_rows_reordered(self, *args) -> None:
        if self._filter_text.strip():
            return
        album = self._manager.active_album
        cur_item = album.current_item()
        reordered = []
        for row in range(self.list_widget.count()):
            old_idx = self.list_widget.item(row).data(Qt.ItemDataRole.UserRole)
            if isinstance(old_idx, int) and 0 <= old_idx < len(album.items):
                reordered.append(album.items[old_idx])
        if len(reordered) == len(album.items):
            album.items = reordered
            if cur_item in album.items:
                album.current_index = album.items.index(cur_item)
            self.refresh()
            self.playlistMutated.emit()

    def _create_album(self) -> None:
        name, ok = QInputDialog.getText(
            self, self._tr.t("pl.new_album"), self._tr.t("pl.new_album"), text=f"Album {len(self._manager.albums) + 1}"
        )
        if ok and name.strip():
            self._manager.add_album(name.strip())
            self.refresh()
            self.playlistMutated.emit()

    def _show_tab_menu(self, pos: QPoint) -> None:
        tab_idx = self.album_tabs.tabAt(pos)
        if tab_idx < 0:
            return
        menu = QMenu(self)
        act_new = menu.addAction(self._tr.t("pl.new_album"))
        act_ren = menu.addAction(self._tr.t("pl.rename_album"))
        act_close = menu.addAction(self._tr.t("pl.close_album"))
        act_close.setEnabled(len(self._manager.albums) > 1)
        chosen = menu.exec(self.album_tabs.mapToGlobal(pos))
        if chosen == act_new:
            self._create_album()
        elif chosen == act_ren:
            old = self._manager.albums[tab_idx].name
            new_name, ok = QInputDialog.getText(self, self._tr.t("pl.rename_album"), self._tr.t("pl.rename_album"), text=old)
            if ok and new_name.strip():
                self._manager.albums[tab_idx].name = new_name.strip()
                self.refresh()
                self.playlistMutated.emit()
        elif chosen == act_close:
            if self._manager.close_album(tab_idx):
                self.refresh()
                self.playlistMutated.emit()

    def _show_item_menu(self, pos: QPoint) -> None:
        clicked = self.list_widget.itemAt(pos)
        menu = QMenu(self)
        if clicked is not None:
            idx = clicked.data(Qt.ItemDataRole.UserRole)
            act_play = menu.addAction(self._tr.t("menu.play_pause"))
            act_copy = menu.addAction("Copy Path")
            act_folder = menu.addAction("Open Folder")
            menu.addSeparator()
            act_rem = menu.addAction(self._tr.t("pl.remove_selected"))
            chosen = menu.exec(self.list_widget.mapToGlobal(pos))
            if chosen == act_play and isinstance(idx, int):
                self.itemActivated.emit(idx)
            elif chosen == act_copy and isinstance(idx, int):
                QApplication.clipboard().setText(self._manager.active_album.items[idx].path)
            elif chosen == act_folder and isinstance(idx, int):
                p = Path(self._manager.active_album.items[idx].path)
                if p.parent.is_dir():
                    import subprocess

                    subprocess.Popen(["xdg-open", str(p.parent)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            elif chosen == act_rem:
                self._remove_selected()
        else:
            self._show_add_menu()

    def _remove_selected(self) -> None:
        indices = [
            it.data(Qt.ItemDataRole.UserRole)
            for it in self.list_widget.selectedItems()
            if isinstance(it.data(Qt.ItemDataRole.UserRole), int)
        ]
        if indices:
            self._manager.active_album.remove_indices(indices)
            self.refresh()
            self.playlistMutated.emit()

    def _show_add_menu(self) -> None:
        menu = QMenu(self)
        a_files = menu.addAction(self._tr.t("pl.add_files"))
        a_dir = menu.addAction(self._tr.t("pl.add_folder"))
        a_url = menu.addAction(self._tr.t("pl.add_url"))
        menu.addSeparator()
        a_load = menu.addAction(self._tr.t("pl.load"))
        chosen = menu.exec(self.add_btn.mapToGlobal(QPoint(0, -100)))
        if chosen == a_files:
            self.addFilesRequested.emit()
        elif chosen == a_dir:
            self.addFolderRequested.emit()
        elif chosen == a_url:
            self.addUrlRequested.emit()
        elif chosen == a_load:
            self.loadPlaylistRequested.emit()

    def _show_remove_menu(self) -> None:
        menu = QMenu(self)
        a_sel = menu.addAction(self._tr.t("pl.remove_selected"))
        a_dead = menu.addAction(self._tr.t("pl.remove_dead"))
        menu.addSeparator()
        a_clr = menu.addAction(self._tr.t("pl.clear"))
        chosen = menu.exec(self.rem_btn.mapToGlobal(QPoint(0, -90)))
        if chosen == a_sel:
            self._remove_selected()
        elif chosen == a_dead:
            self._manager.active_album.remove_dead()
            self.refresh()
            self.playlistMutated.emit()
        elif chosen == a_clr:
            self._manager.active_album.clear()
            self.refresh()
            self.playlistMutated.emit()

    def _show_sort_menu(self) -> None:
        menu = QMenu(self)
        mapping = [
            (menu.addAction(self._tr.t("pl.sort_natural")), "natural"),
            (menu.addAction(self._tr.t("pl.sort_name")), "name"),
            (menu.addAction(self._tr.t("pl.sort_path")), "path"),
            (menu.addAction(self._tr.t("pl.sort_duration")), "duration"),
            (menu.addAction(self._tr.t("pl.sort_reverse")), "reverse"),
            (menu.addAction(self._tr.t("pl.sort_shuffle")), "shuffle"),
        ]
        chosen = menu.exec(self.sort_btn.mapToGlobal(QPoint(0, -140)))
        for act, mode in mapping:
            if chosen == act:
                self._manager.active_album.sort_by(mode)
                self.refresh()
                self.playlistMutated.emit()
                break

    def _cycle_repeat_mode(self) -> None:
        idx = REPEAT_MODES.index(self._manager.repeat_mode) if self._manager.repeat_mode in REPEAT_MODES else 0
        nxt = REPEAT_MODES[(idx + 1) % len(REPEAT_MODES)]
        self._manager.repeat_mode = nxt
        self._update_repeat_icon()
        self.repeatModeChanged.emit(nxt)

    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dropEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            paths = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
            if paths:
                self.filesDropped.emit(paths)
                event.acceptProposedAction()
                return
        super().dropEvent(event)
