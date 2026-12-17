"""Palette constants and the single application stylesheet."""

BG_BASE = "#121214"
BG_ELEVATED = "#1a1a1e"
BG_SUNKEN = "#0c0c0e"
BG_HOVER = "#202024"
BORDER = "#2a2a2f"
TEXT_PRIMARY = "#e8e8ea"
TEXT_SECONDARY = "#8a8a92"
TEXT_TERTIARY = "#5a5a62"
ACCENT = "#5ee0c0"
DANGER = "#c0524a"

FONT_UI = "Inter, -apple-system, Segoe UI, sans-serif"
FONT_MONO = "JetBrains Mono, Consolas, monospace"


def build_stylesheet() -> str:
    return f"""
    QWidget {{
        background-color: {BG_BASE};
        color: {TEXT_PRIMARY};
        font-family: {FONT_UI};
        font-size: 13px;
    }}
    QLabel {{ background: transparent; }}
    QWidget#titleBar {{
        background-color: {BG_ELEVATED};
        border-bottom: 1px solid {BORDER};
    }}
    QWidget#titleBar QLabel {{ color: {TEXT_SECONDARY}; }}
    QLineEdit {{
        background-color: {BG_SUNKEN};
        border: 1px solid {BORDER};
        border-radius: 8px;
        padding: 6px 10px;
    }}
    QLineEdit:focus {{ border: 1px solid {ACCENT}; }}
    QPushButton {{
        background-color: {BG_ELEVATED};
        border: 1px solid {BORDER};
        border-radius: 8px;
        padding: 8px 16px;
    }}
    QPushButton:hover {{ background-color: {BG_HOVER}; }}
    QPushButton:pressed {{ background-color: {BG_SUNKEN}; }}
    QPushButton:disabled {{ color: {TEXT_TERTIARY}; }}
    QPushButton#primaryAction {{ border: 1px solid {ACCENT}; color: {ACCENT}; }}
    QPushButton#destructiveAction {{ border: 1px solid {DANGER}; color: {DANGER}; }}
    QPushButton#destructiveAction:disabled {{ border: 1px solid {BORDER}; color: {TEXT_TERTIARY}; }}
    QLabel#secondaryLabel {{ color: {TEXT_SECONDARY}; }}
    QTreeWidget {{
        background-color: {BG_SUNKEN};
        border: 1px solid {BORDER};
        border-radius: 8px;
        outline: none;
    }}
    QTreeWidget::item {{ padding: 3px 0; }}
    QTreeWidget::item:selected {{ background-color: {BG_HOVER}; color: {ACCENT}; }}
    QHeaderView::section {{
        background-color: {BG_ELEVATED};
        color: {TEXT_SECONDARY};
        border: none;
        border-bottom: 1px solid {BORDER};
        padding: 6px 10px;
    }}
    QPushButton:checked {{ border: 1px solid {ACCENT}; color: {ACCENT}; }}
    QTableWidget {{
        background-color: {BG_SUNKEN};
        border: 1px solid {BORDER};
        border-radius: 8px;
        outline: none;
    }}
    QTableWidget::item {{ padding: 2px 8px; border: none; }}
    QTableWidget::item:selected {{ background-color: {BG_HOVER}; }}
    QPushButton#flag {{ padding: 8px 0; }}
    QPlainTextEdit {{
        background-color: {BG_SUNKEN};
        border: 1px solid {BORDER};
        border-radius: 8px;
        padding: 6px;
        font-family: {FONT_MONO};
    }}
    QPlainTextEdit:focus {{ border: 1px solid {ACCENT}; }}
    QLineEdit#mono {{ font-family: {FONT_MONO}; }}
    QListWidget {{
        background-color: {BG_SUNKEN};
        border: 1px solid {BORDER};
        border-radius: 8px;
        outline: none;
    }}
    QListWidget::item {{ padding: 8px 10px; border-bottom: 1px solid {BG_ELEVATED}; }}
    QListWidget::item:selected {{ background-color: {BG_HOVER}; color: {ACCENT}; }}
    QSplitter::handle {{ background: transparent; }}
    QProgressBar {{ background-color: {BG_SUNKEN}; border: none; border-radius: 2px; }}
    QProgressBar::chunk {{ background-color: {ACCENT}; border-radius: 2px; }}
    QScrollBar:vertical {{ background-color: {BG_SUNKEN}; width: 10px; border: none; }}
    QScrollBar::handle:vertical {{ background-color: {BORDER}; border-radius: 5px; min-height: 24px; }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0px; }}
    """
