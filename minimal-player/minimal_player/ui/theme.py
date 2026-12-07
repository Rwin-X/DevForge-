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
QListWidget#trackList::item {
    padding: 0 10px; border: none; border-left: 2px solid transparent; color: @TEXT_SECONDARY@;
}
QListWidget#trackList::item:hover { background-color: @BG_HOVER@; }
QListWidget#trackList::item:selected { background: transparent; color: @ACCENT@; border-left: 2px solid @ACCENT@; }
QHeaderView { background-color: transparent; }
QHeaderView::section {
    background-color: transparent; color: @TEXT_TERTIARY@; border: none;
    border-bottom: 1px solid @BORDER@; padding: 6px 8px; font-size: 11px;
}
QTableCornerButton::section { background: transparent; border: none; }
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


# ---- named palettes ---------------------------------------------------------
# Every palette is dark and uses exactly one accent. FONT_UI is optional.
_DEFAULT_FONT_UI = FONT_UI

THEMES: dict[str, dict[str, str]] = {
    "mint": {
        "BG_BASE": "#121214", "BG_ELEVATED": "#1a1a1e", "BG_HOVER": "#202024", "BG_SUNKEN": "#0c0c0e",
        "BORDER": "#2a2a2f", "TEXT_PRIMARY": "#e8e8ea", "TEXT_SECONDARY": "#8a8a92",
        "TEXT_TERTIARY": "#5a5a62", "ACCENT": "#5ee0c0", "DANGER": "#c0524a",
    },
    "phosphor": {
        "BG_BASE": "#0d110e", "BG_ELEVATED": "#131a14", "BG_HOVER": "#19221a", "BG_SUNKEN": "#090c0a",
        "BORDER": "#223025", "TEXT_PRIMARY": "#d7e6da", "TEXT_SECONDARY": "#7f9a85",
        "TEXT_TERTIARY": "#4f6455", "ACCENT": "#4fd98a", "DANGER": "#c0524a",
        "FONT_UI": FONT_MONO,
    },
    "mono": {
        "BG_BASE": "#111111", "BG_ELEVATED": "#181818", "BG_HOVER": "#1f1f1f", "BG_SUNKEN": "#0b0b0b",
        "BORDER": "#2c2c2c", "TEXT_PRIMARY": "#ececec", "TEXT_SECONDARY": "#8c8c8c",
        "TEXT_TERTIARY": "#5c5c5c", "ACCENT": "#f2f2f2", "DANGER": "#b5524a",
    },
    "grid": {
        "BG_BASE": "#0a0e14", "BG_ELEVATED": "#0f151d", "BG_HOVER": "#151d28", "BG_SUNKEN": "#070a0f",
        "BORDER": "#1d2938", "TEXT_PRIMARY": "#d9e4ee", "TEXT_SECONDARY": "#7d8fa3",
        "TEXT_TERTIARY": "#4b5a6b", "ACCENT": "#35c7e0", "DANGER": "#c0524a",
        "FONT_UI": FONT_MONO,
    },
    "ember": {
        "BG_BASE": "#131110", "BG_ELEVATED": "#1b1816", "BG_HOVER": "#221e1b", "BG_SUNKEN": "#0d0b0a",
        "BORDER": "#2f2a26", "TEXT_PRIMARY": "#ece4dc", "TEXT_SECONDARY": "#968b80",
        "TEXT_TERTIARY": "#62594f", "ACCENT": "#e0a15a", "DANGER": "#c0524a",
    },
}
THEME_ORDER = list(THEMES)
_current_theme = "mint"


def theme_names() -> list[str]:
    return list(THEME_ORDER)


def current_theme() -> str:
    return _current_theme


def set_theme(name: str) -> None:
    """Switch the palette constants in place. Call apply_theme(app) afterwards to restyle."""
    global _current_theme
    if name not in THEMES:
        raise KeyError(f"unknown theme: {name}")
    values = dict(THEMES[name])
    values.setdefault("FONT_UI", _DEFAULT_FONT_UI)
    module = globals()
    for key, value in values.items():
        module[key] = value
        _TOKENS[key] = value
    _current_theme = name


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
