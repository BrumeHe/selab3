from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import QApplication

PRIMARY = "#0E7A66"
PRIMARY_DARK = "#095346"
PRIMARY_SOFT = "#E4F3EE"
ACCENT = "#D9822B"
ACCENT_SOFT = "#FFF1DF"
BACKGROUND = "#F5F7F6"
CARD = "#FFFFFF"
TEXT = "#1F2A27"
MUTED = "#74817C"
BORDER = "#DDE5E1"
DANGER = "#C94F55"

STYLE_SHEET = f"""
QMainWindow, QDialog, QWidget#loginRoot {{
    background: {BACKGROUND};
    color: {TEXT};
}}
QWidget {{
    color: {TEXT};
    font-size: 13px;
}}
QLabel {{
    background: transparent;
}}
QLabel#pageTitle {{
    font-size: 22px;
    font-weight: 700;
}}
QLabel#sectionTitle {{
    font-size: 17px;
    font-weight: 700;
}}
QLabel#muted {{
    color: {MUTED};
}}
QFrame#card {{
    background: {CARD};
    border: 1px solid {BORDER};
    border-radius: 12px;
}}
QFrame#sidebar {{
    background: {CARD};
    border-right: 1px solid {BORDER};
}}
QFrame#topbar {{
    background: {CARD};
    border-bottom: 1px solid {BORDER};
}}
QLabel#sidebarBrand {{
    color: {PRIMARY};
    font-size: 24px;
    font-weight: 800;
}}
QLabel#sidebarSubtitle {{
    color: {MUTED};
    font-size: 12px;
}}
QListWidget#navigation {{
    background: transparent;
    border: 0;
    outline: 0;
    padding: 8px;
}}
QListWidget#navigation::item {{
    color: #5D6B66;
    border: 0;
    border-radius: 8px;
    padding: 12px 14px;
    margin: 2px 0;
}}
QListWidget#navigation::item:hover {{
    background: #F0F6F3;
    color: {PRIMARY};
}}
QListWidget#navigation::item:selected {{
    background: {PRIMARY_SOFT};
    color: {PRIMARY};
    font-weight: 700;
    border-left: 3px solid {PRIMARY};
}}
QPushButton {{
    background: {CARD};
    border: 1px solid {BORDER};
    border-radius: 8px;
    color: {TEXT};
    min-height: 22px;
    padding: 7px 15px;
}}
QPushButton:hover {{
    border-color: {PRIMARY};
    color: {PRIMARY};
    background: #F5FAF8;
}}
QPushButton:pressed {{
    background: {PRIMARY_SOFT};
}}
QPushButton[variant="primary"] {{
    background: {PRIMARY};
    border: 1px solid {PRIMARY};
    color: white;
    font-weight: 700;
}}
QPushButton[variant="primary"]:hover {{
    background: {PRIMARY_DARK};
    color: white;
}}
QPushButton[variant="accent"] {{
    background: {ACCENT};
    border-color: {ACCENT};
    color: white;
    font-weight: 700;
}}
QPushButton[variant="danger"] {{
    color: {DANGER};
    border-color: #E9B9BC;
    background: #FFF8F8;
}}
QLineEdit, QPlainTextEdit, QDateTimeEdit, QComboBox, QSpinBox {{
    background: {CARD};
    border: 1px solid {BORDER};
    border-radius: 8px;
    min-height: 24px;
    padding: 5px 9px;
    selection-background-color: {PRIMARY};
}}
QLineEdit:focus, QPlainTextEdit:focus, QDateTimeEdit:focus,
QComboBox:focus, QSpinBox:focus {{
    border: 2px solid {PRIMARY};
}}
QLineEdit:disabled, QPlainTextEdit:disabled, QDateTimeEdit:disabled,
QComboBox:disabled, QSpinBox:disabled {{
    background: #F1F3F2;
    color: {MUTED};
}}
QTabWidget::pane {{
    border: 0;
    background: transparent;
}}
QTabBar::tab {{
    color: {MUTED};
    padding: 10px 18px;
    border: 0;
    border-bottom: 2px solid transparent;
}}
QTabBar::tab:selected {{
    color: {PRIMARY};
    border-bottom: 2px solid {PRIMARY};
    font-weight: 700;
}}
QTableWidget {{
    background: {CARD};
    alternate-background-color: #F8FAF9;
    border: 1px solid {BORDER};
    border-radius: 10px;
    gridline-color: transparent;
    selection-background-color: {PRIMARY_SOFT};
    selection-color: {TEXT};
    outline: 0;
}}
QTableWidget::item {{
    padding: 8px;
    border-bottom: 1px solid #EDF1EF;
}}
QHeaderView::section {{
    background: {CARD};
    color: {MUTED};
    border: 0;
    border-bottom: 1px solid {BORDER};
    padding: 9px;
    font-weight: 600;
}}
QScrollArea {{
    border: 0;
    background: transparent;
}}
QLabel#statusBadge {{
    border-radius: 10px;
    padding: 4px 10px;
    font-size: 12px;
    font-weight: 600;
}}
QLabel#statusBadge[tone="success"] {{
    color: {PRIMARY};
    background: {PRIMARY_SOFT};
}}
QLabel#statusBadge[tone="warning"] {{
    color: #B76816;
    background: {ACCENT_SOFT};
}}
QLabel#statusBadge[tone="danger"] {{
    color: {DANGER};
    background: #FDECEE;
}}
QLabel#statusBadge[tone="neutral"] {{
    color: {MUTED};
    background: #EDF1EF;
}}
QFrame#loginBrand {{
    background: {PRIMARY_DARK};
}}
QLabel#loginBrandName {{
    color: white;
    font-size: 36px;
    font-weight: 800;
}}
QLabel#loginBrandTitle {{
    color: white;
    font-size: 24px;
    font-weight: 700;
}}
QLabel#loginBrandText {{
    color: #C6DDD6;
    font-size: 14px;
}}
QFrame#loginForm {{
    background: {CARD};
}}
QLabel#loginEyebrow {{
    color: {PRIMARY};
    font-size: 13px;
    font-weight: 700;
    letter-spacing: 2px;
}}
QLabel#loginTitle {{
    font-size: 28px;
    font-weight: 800;
}}
QLabel#cardTitle {{
    font-size: 18px;
    font-weight: 700;
}}
QDialog#ticketDialog {{
    background: {PRIMARY_DARK};
}}
QLabel#ticketDialogTitle {{
    color: white;
    font-size: 24px;
    font-weight: 700;
}}
QLabel#ticketDialogText {{
    color: #C6DDD6;
}}
QPushButton[variant="ghost"] {{
    background: transparent;
    color: white;
    border-color: #6E998E;
}}
QPushButton[variant="ghost"]:hover {{
    background: #126452;
    color: white;
    border-color: white;
}}
QProgressBar {{
    background: #EDF1EF;
    border: 0;
    border-radius: 6px;
    min-height: 12px;
    text-align: center;
    color: {TEXT};
}}
QProgressBar::chunk {{
    background: {PRIMARY};
    border-radius: 6px;
}}
QSplitter::handle {{
    background: transparent;
    width: 12px;
}}
QFrame#staffHero {{
    background: {PRIMARY_DARK};
    border-radius: 12px;
}}
QLabel#staffHeroTitle {{
    color: white;
    font-size: 22px;
    font-weight: 700;
}}
QLabel#staffHeroText {{
    color: #C6DDD6;
}}
QToolTip {{
    color: {TEXT};
    background: {CARD};
    border: 1px solid {BORDER};
    padding: 6px;
}}
"""


def apply_theme(app: QApplication) -> None:
    font = QFontDatabase.systemFont(QFontDatabase.SystemFont.GeneralFont)
    font.setPointSize(10)
    app.setFont(font)
    app.setStyleSheet(STYLE_SHEET)
