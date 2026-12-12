"""Stylesheet generator: Frameless Sharp-Corner Minimalist Cinema PotPlayer UI."""

from __future__ import annotations


def build_stylesheet(accent: str = "#f0b90b") -> str:
    """Return strict sharp-corner (0px radius) minimalist dark cinema QSS stylesheet."""
    return f"""
/* ==========================================================================
   Global Typography & Sharp-Edge Minimalist Obsidian Palette
   ========================================================================== */
QWidget {{
    font-family: "Noto Sans CJK SC", "Inter", "Noto Sans", "DejaVu Sans", sans-serif;
    font-size: 9.4pt;
    color: #dde3ed;
}}

/* ==========================================================================
   Client Surface & Immersive 20%-Height Bottom Minimalist Control Deck
   ========================================================================== */
QFrame#PotClientFrame {{
    background-color: #08090b;
    border: none;
    border-radius: 0px;
}}

QFrame#PotControlDeck {{
    background: transparent;
    border: none;
    border-radius: 0px;
}}

/* Left / Center / Right sharp-edged minimalist icon controls (sized dynamically: 54x54 normal) */
QPushButton.pot-hud-btn {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 0px;
    padding: 0;
}}
QPushButton.pot-hud-btn:hover {{
    background: rgba(255, 255, 255, 24);
    border: 1px solid rgba(255, 255, 255, 26);
}}
QPushButton.pot-hud-btn:pressed {{
    background: rgba(255, 255, 255, 36);
}}
QPushButton.pot-hud-btn:checked {{
    background: rgba(240, 185, 11, 34);
    border: 1px solid rgba(240, 185, 11, 140);
}}

QPushButton#PotRecordBtn[recording="true"] {{
    background: rgba(239, 68, 68, 42);
    border: 1px solid #ef4444;
}}

/* Enlarged Hero Play / Pause Button in Center Cluster (sharp square, translucent) */
QPushButton#PotHeroPlayBtn {{
    background: rgba(16, 18, 24, 96);
    border: 1px solid rgba(255, 255, 255, 68);
    border-radius: 0px;
    padding: 0;
}}
QPushButton#PotHeroPlayBtn:hover {{
    background: rgba(240, 185, 11, 64);
    border: 1px solid {accent};
}}
QPushButton#PotHeroPlayBtn:pressed {{
    background: rgba(240, 185, 11, 96);
    border: 1px solid {accent};
}}

/* Right-zone Window Control Buttons (sized dynamically: 54x54 / 57x54 normal, sharp 0px) */
QPushButton.pot-win-ctrl {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 0px;
    padding: 0;
}}
QPushButton.pot-win-ctrl:hover {{
    background: rgba(255, 255, 255, 24);
    border: 1px solid rgba(255, 255, 255, 22);
}}
QPushButton.pot-win-ctrl:pressed {{
    background: rgba(255, 255, 255, 36);
}}

QPushButton#PotWinCloseBtn {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 0px;
    padding: 0;
}}
QPushButton#PotWinCloseBtn:hover {{
    background: #c82828;
    border: 1px solid #e03a3a;
}}
QPushButton#PotWinCloseBtn:pressed {{
    background: #9f1e1e;
}}

QPushButton#PotTimeLabel {{
    background: transparent;
    border: none;
    border-radius: 0px;
    color: #eef2f8;
    font-family: "Liberation Mono", "DejaVu Sans Mono", "Consolas", monospace;
    font-size: 9.4pt;
    padding: 0px 4px;
}}
QPushButton#PotTimeLabel:hover {{
    color: {accent};
}}

/* Sharp Status Badges inside Top Title Bar (H/W, Codec, SUB, A-B, Speed) */
QPushButton.pot-badge {{
    background: rgba(255, 255, 255, 12);
    border: 1px solid rgba(255, 255, 255, 24);
    border-radius: 0px;
    color: #aeb7c6;
    font-size: 7.6pt;
    font-weight: 600;
    padding: 0px 6px;
    min-height: 20px;
    max-height: 20px;
}}
QPushButton.pot-badge:hover {{
    background: rgba(255, 255, 255, 26);
    border-color: rgba(255, 255, 255, 48);
    color: #ffffff;
}}
QPushButton.pot-badge[active="true"] {{
    background: rgba(240, 185, 11, 30);
    border: 1px solid {accent};
    color: {accent};
}}
QPushButton.pot-badge[accentKind="cyan"] {{
    background: rgba(56, 189, 248, 28);
    border: 1px solid #38bdf8;
    color: #7dd3fc;
}}

/* ==========================================================================
   Sharp-Corner Playlist Drawer (F6)
   ========================================================================== */
QFrame#PotPlaylistPanel {{
    background-color: #111216;
    border-left: 1px solid #22252d;
    border-radius: 0px;
}}
QLineEdit#PotSearchEdit {{
    background-color: #0b0c0f;
    border: 1px solid #262a34;
    border-radius: 0px;
    color: #e2e7f0;
    padding: 4px 8px;
    font-size: 8.7pt;
    selection-background-color: {accent};
    selection-color: #111317;
}}
QLineEdit#PotSearchEdit:focus {{
    border: 1px solid {accent};
}}

QTabBar::tab {{
    background: transparent;
    color: #848e9f;
    border: none;
    border-bottom: 2px solid transparent;
    border-radius: 0px;
    padding: 5px 11px;
    margin-right: 2px;
    font-size: 8.6pt;
}}
QTabBar::tab:selected {{
    color: {accent};
    border-bottom: 2px solid {accent};
    font-weight: 600;
}}
QTabBar::tab:hover:!selected {{
    color: #dce2ec;
}}

QListWidget#PotPlaylistView {{
    background-color: #0d0e12;
    border: none;
    border-radius: 0px;
    outline: none;
    color: #c9d0dc;
    font-size: 8.8pt;
    alternate-background-color: #101217;
}}
QListWidget#PotPlaylistView::item {{
    padding: 6px 10px;
    border-bottom: 1px solid rgba(255, 255, 255, 6);
}}
QListWidget#PotPlaylistView::item:hover {{
    background-color: #1c1f27;
}}
QListWidget#PotPlaylistView::item:selected {{
    background-color: rgba(240, 185, 11, 34);
    color: #ffffff;
    border-left: 2px solid {accent};
}}

QPushButton.pot-transport-btn {{
    background: transparent;
    border: none;
    border-radius: 0px;
    min-width: 26px;
    max-width: 26px;
    min-height: 24px;
    max-height: 24px;
    padding: 0;
}}
QPushButton.pot-transport-btn:hover {{
    background: #232731;
}}

/* ==========================================================================
   Sharp-Corner Context Menus, Dialogs, Preferences (F5), Control Panel (F7)
   ========================================================================== */
QMenu {{
    background-color: #14161b;
    border: 1px solid #2d313d;
    border-radius: 0px;
    padding: 4px 2px;
    color: #e4e8f0;
}}
QMenu::item {{
    padding: 6px 26px 6px 24px;
    border-radius: 0px;
    margin: 1px 2px;
}}
QMenu::item:selected {{
    background-color: #242934;
    color: {accent};
}}
QMenu::item:disabled {{
    color: #5e6675;
}}
QMenu::separator {{
    height: 1px;
    background: #252933;
    margin: 4px 8px;
}}
QMenu::indicator:checked {{
    background: {accent};
    border-radius: 0px;
    width: 7px;
    height: 7px;
    margin-left: 8px;
}}

QDialog {{
    background-color: #121419;
    color: #e2e7f0;
    border-radius: 0px;
}}
QTabWidget::pane {{
    border: 1px solid #242832;
    border-radius: 0px;
    background: #121419;
    top: -1px;
}}
QGroupBox {{
    border: 1px solid #252934;
    border-radius: 0px;
    margin-top: 10px;
    padding-top: 8px;
    font-weight: 600;
    color: #cfd6e3;
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    left: 10px;
    padding: 0 5px;
    color: {accent};
}}

QPushButton {{
    background: #1d2028;
    border: 1px solid #2e3340;
    border-radius: 0px;
    color: #e2e7f0;
    padding: 4px 12px;
    min-height: 22px;
}}
QPushButton:hover {{
    background: #282d38;
    border-color: #444b5e;
}}
QPushButton:pressed {{
    background: #15171e;
}}
QPushButton:default {{
    border-color: {accent};
    color: {accent};
}}

QComboBox, QSpinBox, QDoubleSpinBox, QLineEdit, QTextEdit, QPlainTextEdit {{
    background-color: #0b0c10;
    border: 1px solid #272b36;
    border-radius: 0px;
    color: #e4e8f0;
    padding: 4px 7px;
    selection-background-color: {accent};
    selection-color: #111317;
}}
QComboBox:hover, QSpinBox:hover, QDoubleSpinBox:hover, QLineEdit:hover {{
    border-color: #42495b;
}}
QComboBox::drop-down {{
    border: none;
    width: 20px;
}}
QComboBox QAbstractItemView {{
    background-color: #14161b;
    border: 1px solid #2e3340;
    border-radius: 0px;
    selection-background-color: #252a35;
    selection-color: {accent};
}}

QTreeWidget, QTableWidget {{
    background-color: #0d0e12;
    border: 1px solid #232731;
    border-radius: 0px;
    color: #d8dee9;
    alternate-background-color: #111318;
}}
QTreeWidget::item {{
    padding: 6px 8px;
}}
QTreeWidget::item:selected, QTableWidget::item:selected {{
    background-color: rgba(240, 185, 11, 36);
    color: {accent};
}}
QHeaderView::section {{
    background-color: #181b22;
    color: #aeb8c8;
    border: none;
    border-right: 1px solid #252933;
    border-bottom: 1px solid #252933;
    padding: 5px 8px;
    font-weight: 600;
}}

QSlider::groove:horizontal {{
    height: 3px;
    background: #282c36;
    border-radius: 0px;
}}
QSlider::sub-page:horizontal {{
    background: {accent};
    border-radius: 0px;
}}
QSlider::handle:horizontal {{
    width: 10px;
    height: 12px;
    margin: -4px 0;
    border-radius: 0px;
    background: #eef2f8;
    border: none;
}}
QSlider::handle:horizontal:hover {{
    background: {accent};
}}

QSlider::groove:vertical {{
    width: 3px;
    background: #282c36;
    border-radius: 0px;
}}
QSlider::add-page:vertical {{
    background: {accent};
    border-radius: 0px;
}}
QSlider::handle:vertical {{
    height: 10px;
    width: 14px;
    margin: 0 -5px;
    border-radius: 0px;
    background: #dce2ec;
    border: none;
}}
QSlider::handle:vertical:hover {{
    background: {accent};
}}

QCheckBox {{
    spacing: 7px;
    color: #dce2ec;
}}
QCheckBox::indicator {{
    width: 14px;
    height: 14px;
    border-radius: 0px;
    border: 1px solid #3f4656;
    background: #0b0c10;
}}
QCheckBox::indicator:checked {{
    background: {accent};
    border-color: {accent};
}}

QScrollBar:vertical {{
    background: transparent;
    width: 6px;
    margin: 0;
}}
QScrollBar::handle:vertical {{
    background: #2f3442;
    min-height: 28px;
    border-radius: 0px;
    margin: 0;
}}
QScrollBar::handle:vertical:hover {{
    background: #495266;
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
    background: none;
    height: 0px;
}}

QSplitter::handle {{
    background: #20232b;
    width: 1px;
}}
QSplitter::handle:hover {{
    background: {accent};
}}

QToolTip {{
    background-color: #14161b;
    color: #f0f3f8;
    border: 1px solid #353b4a;
    border-radius: 0px;
    padding: 4px 8px;
    font-size: 8.5pt;
}}
"""
