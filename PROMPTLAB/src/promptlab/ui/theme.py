"""Palette, stylesheet and theme application. Single source of truth for the look.

Rules baked in: near-black surfaces, one accent, hover = subtle fill change,
selected = accent text or thin indicator (never a filled accent block), square
outer window edge with rounded inner elements, no binary assets.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QPainter, QPalette, QPen, QPixmap
from PyQt6.QtWidgets import QApplication

BG_BASE = "#0b0e11"
BG_ELEVATED = "#161d24"  # panels
BG_HOVER = "#1d2731"
BG_SUNKEN = "#11161b"  # secondary background, inputs
BORDER = "#27313a"
TEXT_PRIMARY = "#e7edf2"
TEXT_SECONDARY = "#85919d"
TEXT_TERTIARY = "#5b6671"
ACCENT = "#64f5b0"  # primary accent; change it here only
ACCENT_2 = "#36bfc2"  # secondary accent, used for second chart series and info text only
WARNING = "#e6b65c"
DANGER = "#e56b73"

RADIUS = 10  # cards and panels
RADIUS_SMALL = 8  # inputs and buttons
TITLE_BAR_HEIGHT = 36

FONT_UI = '"Inter", "Segoe UI", "Helvetica Neue", "DejaVu Sans", sans-serif'
FONT_MONO = '"JetBrains Mono", "Cascadia Mono", "Consolas", "DejaVu Sans Mono", monospace'

# Rules use @TOKEN@ placeholders so CSS braces stay readable.
_QSS = """
QWidget { color: @TEXT_PRIMARY@; font-family: @FONT_UI@; font-size: 13px; }
QMainWindow, QDialog { background-color: @BG_BASE@; }
QToolTip { background-color: @BG_ELEVATED@; color: @TEXT_PRIMARY@; border: 1px solid @BORDER@; padding: 4px 8px; }

QFrame#windowFrame { background-color: @BG_BASE@; border: 1px solid @BORDER@; }
QFrame#windowFrame[maximized="true"] { border: none; }
QWidget#titleBar { background-color: @BG_ELEVATED@; border-bottom: 1px solid @BORDER@; }
QLabel#titleLabel { color: @TEXT_SECONDARY@; font-size: 12px; }

QFrame#card { background-color: @BG_ELEVATED@; border: 1px solid @BORDER@; border-radius: @RADIUS@px; }
QFrame#sunken { background-color: @BG_SUNKEN@; border: 1px solid @BORDER@; border-radius: @RADIUS_SMALL@px; }
QFrame#toast { background-color: @BG_ELEVATED@; border: 1px solid @BORDER@; border-radius: @RADIUS_SMALL@px; }
QFrame#toast[kind="error"] { border: 1px solid @DANGER@; }

QLabel { background: transparent; }
QLabel#heading { font-size: 18px; font-weight: 600; }
QLabel#secondary { color: @TEXT_SECONDARY@; }
QLabel#tertiary { color: @TEXT_TERTIARY@; font-size: 11px; }
QLabel#mono { font-family: @FONT_MONO@; }
QLabel#statValue { font-family: @FONT_MONO@; font-size: 22px; }
QLabel#warning { color: @WARNING@; }
QLabel#danger { color: @DANGER@; }
QLabel#accent { color: @ACCENT@; }
QLabel#info { color: @ACCENT_2@; }

QLineEdit, QPlainTextEdit, QTextEdit, QSpinBox, QDoubleSpinBox, QComboBox {
    background-color: @BG_SUNKEN@; border: 1px solid @BORDER@; border-radius: @RADIUS_SMALL@px;
    padding: 6px 10px; selection-background-color: @ACCENT@; selection-color: @BG_BASE@;
}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus { border: 1px solid @ACCENT@; }
QLineEdit:disabled, QComboBox:disabled { color: @TEXT_TERTIARY@; }

QPushButton {
    background-color: @BG_ELEVATED@; border: 1px solid @BORDER@; border-radius: @RADIUS_SMALL@px;
    padding: 7px 16px; outline: none;
}
QPushButton:hover { background-color: @BG_HOVER@; }
QPushButton:pressed { background-color: @BG_SUNKEN@; }
QPushButton:disabled { color: @TEXT_TERTIARY@; background-color: @BG_ELEVATED@; }
QPushButton#primary { border: 1px solid @ACCENT@; color: @ACCENT@; }
QPushButton#danger { border: 1px solid @DANGER@; color: @DANGER@; }

QComboBox::drop-down { border: none; width: 24px; }
QComboBox::down-arrow { image: url(@CHEVRON@); width: 12px; height: 12px; }
QComboBox QAbstractItemView {
    background-color: @BG_ELEVATED@; border: 1px solid @BORDER@; outline: none; padding: 4px;
    selection-background-color: @BG_HOVER@; selection-color: @ACCENT@;
}

QCheckBox { spacing: 8px; background: transparent; }
QCheckBox::indicator { width: 16px; height: 16px; border: 1px solid @BORDER@; border-radius: 4px; background-color: @BG_SUNKEN@; }
QCheckBox::indicator:hover { border-color: @TEXT_TERTIARY@; }
QCheckBox::indicator:checked { border-color: @ACCENT@; image: url(@CHECK@); }

QScrollBar:vertical { background: transparent; width: 10px; margin: 0; }
QScrollBar::handle:vertical { background: @BORDER@; border-radius: 5px; min-height: 28px; }
QScrollBar::handle:vertical:hover { background: @TEXT_TERTIARY@; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 0; }
QScrollBar::handle:horizontal { background: @BORDER@; border-radius: 5px; min-width: 28px; }
QScrollBar::handle:horizontal:hover { background: @TEXT_TERTIARY@; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: none; }

QMenu { background-color: @BG_ELEVATED@; border: 1px solid @BORDER@; padding: 4px; }
QMenu::item { padding: 6px 20px; border-radius: 4px; }
QMenu::item:selected { background-color: @BG_HOVER@; color: @ACCENT@; }
QMenu::separator { height: 1px; background: @BORDER@; margin: 4px 8px; }

QProgressBar { background-color: @BORDER@; border: none; border-radius: 2px; max-height: 4px; color: transparent; }
QProgressBar::chunk { background-color: @ACCENT@; border-radius: 2px; }

QSlider::groove:horizontal { height: 4px; background: @BORDER@; border-radius: 2px; }
QSlider::sub-page:horizontal { background: @ACCENT@; border-radius: 2px; }
QSlider::handle:horizontal { background: @TEXT_PRIMARY@; width: 12px; height: 12px; margin: -4px 0; border-radius: 6px; }

QAbstractItemView {
    background-color: transparent; border: none; outline: none;
    selection-background-color: @BG_HOVER@; selection-color: @ACCENT@;
}
QTableView, QListView { gridline-color: transparent; }
QTableView::item { padding: 0 8px; border: none; }
QHeaderView { background-color: transparent; }
QHeaderView::section {
    background-color: transparent; color: @TEXT_TERTIARY@; border: none;
    border-bottom: 1px solid @BORDER@; padding: 6px 8px; font-size: 11px;
}
QTableCornerButton::section { background: transparent; border: none; }
QPlainTextEdit#editor, QTextEdit#editor { font-family: @FONT_MONO@; font-size: 12px; }

QTabWidget::pane { border: none; border-top: 1px solid @BORDER@; }
QTabBar { background: transparent; }
QTabBar::tab { background: transparent; color: @TEXT_SECONDARY@; padding: 8px 14px; border: none; border-bottom: 2px solid transparent; }
QTabBar::tab:hover { background-color: @BG_HOVER@; }
QTabBar::tab:selected { color: @ACCENT@; border-bottom: 2px solid @ACCENT@; }

QTreeView::item, QListView::item { padding: 4px 6px; border-radius: 4px; }
QTreeView::item:hover, QListView::item:hover { background-color: @BG_HOVER@; }
QTreeView::branch, QTreeView::branch:selected, QTreeView::branch:hover { background: transparent; }
QListView::indicator { width: 14px; height: 14px; border: 1px solid @BORDER@; border-radius: 3px; background-color: @BG_SUNKEN@; }
QListView::indicator:hover { border-color: @TEXT_SECONDARY@; }
QListView::indicator:checked { background-color: @ACCENT@; border-color: @ACCENT@; }

QGroupBox { border: 1px solid @BORDER@; border-radius: @RADIUS_SMALL@px; margin-top: 10px; padding-top: 10px; }
QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 4px; color: @TEXT_SECONDARY@; }

QFrame#sidebar { background-color: @BG_SUNKEN@; border-right: 1px solid @BORDER@; }
QFrame#toolbar { background-color: @BG_BASE@; border-bottom: 1px solid @BORDER@; }
QFrame#statusBar { background-color: @BG_SUNKEN@; border-top: 1px solid @BORDER@; }
QFrame#statusBar QLabel { font-size: 11px; color: @TEXT_SECONDARY@; }
QFrame#statusBar QLabel#tertiary { color: @TEXT_TERTIARY@; }

QSplitter::handle { background-color: @BORDER@; }
QSplitter::handle:horizontal { width: 1px; }
QSplitter::handle:vertical { height: 1px; }
"""

_TOKENS = {
    "BG_BASE": BG_BASE, "BG_ELEVATED": BG_ELEVATED, "BG_HOVER": BG_HOVER, "BG_SUNKEN": BG_SUNKEN,
    "BORDER": BORDER, "TEXT_PRIMARY": TEXT_PRIMARY, "TEXT_SECONDARY": TEXT_SECONDARY,
    "TEXT_TERTIARY": TEXT_TERTIARY, "ACCENT": ACCENT, "ACCENT_2": ACCENT_2, "WARNING": WARNING, "DANGER": DANGER,
    "RADIUS": str(RADIUS), "RADIUS_SMALL": str(RADIUS_SMALL),
    "FONT_UI": FONT_UI, "FONT_MONO": FONT_MONO,
}


def ensure_assets() -> dict[str, str]:
    """Generate the two tiny glyph images QSS needs (combo arrow, check mark) at runtime."""
    folder = Path(tempfile.gettempdir()) / "qt_theme_assets"
    folder.mkdir(parents=True, exist_ok=True)
    paths = {}
    for name, color in (("chevron", TEXT_SECONDARY), ("check", ACCENT)):
        target = folder / f"{name}_{color.lstrip('#')}.png"
        if not target.exists():
            pix = QPixmap(24, 24)
            pix.fill(Qt.GlobalColor.transparent)
            painter = QPainter(pix)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(QPen(QColor(color), 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            if name == "chevron":
                painter.drawPolyline([_pt(6, 9), _pt(12, 15), _pt(18, 9)])
            else:
                painter.drawPolyline([_pt(5, 12.5), _pt(10, 17), _pt(19, 7)])
            painter.end()
            pix.save(str(target))
        paths[name.upper()] = target.as_posix()
    return paths


def _pt(x: float, y: float):
    from PyQt6.QtCore import QPointF

    return QPointF(x, y)


def build_stylesheet(assets: dict[str, str] | None = None) -> str:
    """Return the full application stylesheet. Needs a QApplication when assets is None."""
    tokens = dict(_TOKENS)
    tokens.update(assets if assets is not None else ensure_assets())
    css = _QSS
    for key, value in tokens.items():
        css = css.replace(f"@{key}@", value)
    return css


def build_palette() -> QPalette:
    """Dark palette so widgets QSS does not reach (native dialogs, tooltips) still match."""
    pal = QPalette()
    roles = {
        QPalette.ColorRole.Window: BG_BASE, QPalette.ColorRole.WindowText: TEXT_PRIMARY,
        QPalette.ColorRole.Base: BG_SUNKEN, QPalette.ColorRole.AlternateBase: BG_ELEVATED,
        QPalette.ColorRole.Text: TEXT_PRIMARY, QPalette.ColorRole.Button: BG_ELEVATED,
        QPalette.ColorRole.ButtonText: TEXT_PRIMARY, QPalette.ColorRole.ToolTipBase: BG_ELEVATED,
        QPalette.ColorRole.ToolTipText: TEXT_PRIMARY, QPalette.ColorRole.Highlight: ACCENT,
        QPalette.ColorRole.HighlightedText: BG_BASE, QPalette.ColorRole.PlaceholderText: TEXT_TERTIARY,
        QPalette.ColorRole.Link: ACCENT, QPalette.ColorRole.BrightText: TEXT_PRIMARY,
    }
    for role, color in roles.items():
        pal.setColor(role, QColor(color))
    for role in (QPalette.ColorRole.Text, QPalette.ColorRole.ButtonText, QPalette.ColorRole.WindowText):
        pal.setColor(QPalette.ColorGroup.Disabled, role, QColor(TEXT_TERTIARY))
    return pal


def apply_theme(app: QApplication) -> None:
    """Apply Fusion + dark palette + stylesheet. Call once, right after creating QApplication."""
    app.setStyle("Fusion")
    app.setPalette(build_palette())
    app.setStyleSheet(build_stylesheet())


ACCENT_PRESETS = {"Phosphor green": "#64f5b0", "Cyan": "#36bfc2", "Amber": "#e6b65c", "Ice": "#9cc9f5"}


def set_accent(color: str) -> None:
    """Change the accent before the stylesheet is built (call before apply_theme)."""
    global ACCENT
    if len(color) == 7 and color.startswith("#"):
        ACCENT = color
        _TOKENS["ACCENT"] = color
