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

BG_BASE = "#121214"
BG_ELEVATED = "#1a1a1e"
BG_HOVER = "#202024"
BG_SUNKEN = "#0c0c0e"
BORDER = "#2a2a2f"
TEXT_PRIMARY = "#e8e8ea"
TEXT_SECONDARY = "#8a8a92"
TEXT_TERTIARY = "#5a5a62"
ACCENT = "#5ee0c0"  # exactly one accent per project; change it here only
DANGER = "#c0524a"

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

QLineEdit, QPlainTextEdit, QTextEdit, QSpinBox, QComboBox {
    background-color: @BG_SUNKEN@; border: 1px solid @BORDER@; border-radius: @RADIUS_SMALL@px;
    padding: 6px 10px; selection-background-color: @ACCENT@; selection-color: @BG_BASE@;
}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QSpinBox:focus, QComboBox:focus { border: 1px solid @ACCENT@; }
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
QPushButton#segment {
    background: transparent; border: none; border-bottom: 2px solid transparent; border-radius: 0;
    color: @TEXT_SECONDARY@; padding: 6px 12px;
}
QPushButton#segment:hover { color: @TEXT_PRIMARY@; }
QPushButton#segment:checked { color: @ACCENT@; border-bottom: 2px solid @ACCENT@; }
QPushButton#link { background: transparent; border: none; text-align: left; padding: 4px 0; color: @TEXT_PRIMARY@; }
QPushButton#link:hover { color: @ACCENT@; background: transparent; }
QLabel#clock { font-size: 46px; font-weight: 300; }
QLabel#columnTitle { color: @TEXT_SECONDARY@; font-size: 11px; font-weight: 600; }
QLabel#todayTitle { color: @ACCENT@; font-weight: 600; }
QLabel#editorTitle { font-size: 22px; font-weight: 600; }
QLineEdit#titleEdit { font-size: 20px; font-weight: 600; border: none; background: transparent; padding: 4px 0; }
QLineEdit#titleEdit:focus { border: none; border-bottom: 1px solid @ACCENT@; border-radius: 0; }
QLineEdit#capture { font-size: 15px; padding: 10px 14px; }
QPlainTextEdit#noteEditor { border: none; background: transparent; padding: 4px 2px; font-size: 14px; }
QPlainTextEdit#noteEditor:focus { border: none; }
QSplitter::handle { background-color: @BORDER@; }
QSplitter::handle:horizontal { width: 1px; }
QSplitter::handle:vertical { height: 1px; }
"""

_TOKENS = {
    "BG_BASE": BG_BASE, "BG_ELEVATED": BG_ELEVATED, "BG_HOVER": BG_HOVER, "BG_SUNKEN": BG_SUNKEN,
    "BORDER": BORDER, "TEXT_PRIMARY": TEXT_PRIMARY, "TEXT_SECONDARY": TEXT_SECONDARY,
    "TEXT_TERTIARY": TEXT_TERTIARY, "ACCENT": ACCENT, "DANGER": DANGER,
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
