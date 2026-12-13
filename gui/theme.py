"""Палитра и оригинальные SVG-пиктограммы CryptoLab (пиктограммы CC0 1.0)."""
from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPalette, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication

DARK = dict(bg="#101722", nav="#141E2C", card="#1C293C", border="#2A394C", text="#F1F5F9",
            muted="#94A3B8", accent="#60A5FA", ok="#34D399", warn="#FBBF24", error="#F87171",
            secret="#A78BFA", on_accent="#101722")
LIGHT = dict(bg="#F1F5FB", nav="#E6EDF7", card="#FFFFFF", border="#CEDAEB", text="#14243B",
             muted="#4C607B", accent="#1759AB", ok="#006E54", warn="#825100", error="#A62640",
             secret="#6243A8", on_accent="#FFFFFF")

ICONS = {
    "home": '<path d="M3 11 12 4l9 7v9h-6v-6H9v6H3z"/>',
    "lock": '<rect x="5" y="10" width="14" height="11" rx="2"/><path d="M8 10V7a4 4 0 0 1 8 0v3m-4 4v3"/>',
    "unlock": '<rect x="5" y="10" width="14" height="11" rx="2"/><path d="M8 10V7a4 4 0 0 1 7-2m-3 9v3"/>',
    "round": '<path d="m3 5 18 14M3 19 21 5M3 5h4M3 19h4m10 0h4M17 5h4"/>',
    "chain": '<path d="M10 15l4-6m-5 7-2 2a3 3 0 0 1-4-4l4-4a3 3 0 0 1 4 0m2 4a3 3 0 0 0 4 0l4-4a3 3 0 0 0-4-4l-2 2"/>',
    "key": '<circle cx="8" cy="8" r="4"/><path d="m11 11 9 9m-4-4 3-3m-1 5 2-2"/>',
    "exchange": '<path d="M3 8h17l-4-4m4 12H3l4 4"/>',
    "derive": '<path d="M4 5h16M6 10h12m-9 5h6m-4 5h2"/>',
    "chart": '<path d="M4 4v16h16M8 16v-4m4 4V8m4 8v-6m4 6V5"/>',
    "test": '<path d="M8 3h8v4H8zM8 5H5v16h14V5h-3M8 14l3 3 5-6"/>',
    "play": '<rect x="3" y="4" width="18" height="15" rx="2"/><path d="m10 8 5 4-5 4z"/>',
}


def icon(name, color):
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
           f'stroke="{color}" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">'
           f'{ICONS[name]}</svg>')
    picture = QPixmap(48, 48)
    picture.fill(Qt.GlobalColor.transparent)
    painter = QPainter(picture)
    QSvgRenderer(QByteArray(svg.encode())).render(painter)
    painter.end()
    return QIcon(picture)


def apply(window, colors, size):
    c = colors
    palette = QPalette()
    for role, name in {"Window": "bg", "WindowText": "text", "Base": "card", "AlternateBase": "bg",
                       "Text": "text", "Mid": "muted", "PlaceholderText": "muted",
                       "Button": "card", "ButtonText": "text", "Highlight": "accent",
                       "HighlightedText": "on_accent", "ToolTipBase": "card", "ToolTipText": "text"}.items():
        palette.setColor(getattr(QPalette.ColorRole, role), QColor(c[name]))
    QApplication.setPalette(palette)
    window.setPalette(palette)
    window.setStyleSheet(f"""
        QWidget#shell, QWidget#page {{ background: {c['bg']}; color: {c['text']}; }}
        QFrame#sidebar {{ background: {c['nav']}; border-right: 1px solid {c['border']}; }}
        QLabel {{ color: {c['text']}; }}
        QLabel#brand {{ font-size: {size + 8}pt; font-weight: 750; }}
        QLabel#heading {{ font-size: {size + 10}pt; font-weight: 750; }}
        QLabel#group, QLabel#muted {{ color: {c['muted']}; }}
        QLabel#group {{ font-weight: 700; }}
        QLabel#eyebrow {{ color: {c['accent']}; font-weight: 700; }}
        QLabel[role="secret"] {{ color: {c['secret']}; }}
        QLabel[role="ok"] {{ color: {c['ok']}; }}
        QLabel[role="warn"] {{ color: {c['warn']}; }}
        QLabel[role="error"] {{ color: {c['error']}; }}
        QLabel#byte-cell {{ background: {c['card']}; border: 1px solid {c['border']};
                            border-radius: 4px; padding: 3px; }}
        QLabel#byte-cell[padding="true"] {{ color: {c['secret']}; border-bottom: 3px solid {c['secret']}; }}
        QLabel#presentation-formula {{ color: {c['accent']}; font-size: {size + 1}pt; font-weight: 650; }}
        QCheckBox {{ color: {c['text']}; }}
        QFrame#card, QFrame#node {{ background: {c['card']}; border: 1px solid {c['border']}; border-radius: 12px; }}
        QFrame#node[active="true"] {{ border: 2px solid {c['accent']}; }}
        QFrame#card QLabel, QFrame#node QLabel {{ background: transparent; }}
        QPushButton, QComboBox, QSpinBox, QLineEdit, QPlainTextEdit {{
            background: {c['card']}; color: {c['text']};
            border: 1px solid {c['border']}; border-radius: 7px; padding: 6px 9px;
        }}
        QPushButton {{ font-weight: 500; }}
        QPushButton:hover, QComboBox:hover {{ border-color: {c['accent']}; }}
        QPushButton:disabled {{ color: {c['muted']}; }}
        QPushButton[primary="true"] {{ background: {c['accent']}; color: {c['on_accent']}; font-weight: 700; }}
        QPushButton[primary="true"]:disabled {{ background: {c['nav']}; color: {c['muted']}; }}
        QPushButton#nav {{ text-align: left; background: transparent; border: 1px solid transparent;
                           padding: 5px 8px; }}
        QPushButton#nav:checked, QPushButton#nav:hover {{ background: {c['card']}; border-color: {c['border']}; }}
        QPushButton#nav[defense="true"] {{ color: {c['accent']}; font-weight: 700; }}
        QPushButton:focus, QLineEdit:focus, QComboBox:focus {{ border-color: {c['accent']}; }}
        QTabWidget::pane {{ border: 0; }}
        QTabBar::tab {{ background: {c['card']}; color: {c['muted']}; padding: 7px 12px; }}
        QTabBar::tab:selected {{ border-bottom: 2px solid {c['accent']}; color: {c['text']}; }}
        QSlider::groove:horizontal {{ height: 4px; background: {c['border']}; border-radius: 2px; }}
        QSlider::handle:horizontal {{ background: {c['accent']}; border-radius: 6px; width: 12px; margin: -4px 0; }}
        QSlider::sub-page:horizontal {{ background: {c['accent']}; }}
        QTableWidget {{ background: {c['card']}; color: {c['text']}; border: 1px solid {c['border']};
                        gridline-color: {c['border']}; alternate-background-color: {c['bg']}; }}
        QHeaderView::section {{ background: {c['nav']}; color: {c['text']}; border: 0; padding: 5px; }}
        QScrollArea {{ background: transparent; border: 0; }}
        QProgressBar {{ border: 0; background: {c['border']}; border-radius: 3px; }}
        QProgressBar::chunk {{ background: {c['accent']}; border-radius: 3px; }}
    """)
