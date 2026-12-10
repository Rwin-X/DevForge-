"""Small helpers shared by the pages."""
from __future__ import annotations

from PyQt6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget


def text(content: str = "", role: str = "", wrap: bool = False) -> QLabel:
    label = QLabel(content)
    if role:
        label.setObjectName(role)
    label.setWordWrap(wrap)
    return label


def page_header(title: str) -> tuple[QHBoxLayout, QLabel]:
    """Heading on the left, caption beneath it; the returned row takes actions on the right."""
    row = QHBoxLayout()
    row.setSpacing(8)
    col = QVBoxLayout()
    col.setSpacing(2)
    col.addWidget(text(title, "heading"))
    caption = text("", "tertiary")
    col.addWidget(caption)
    row.addLayout(col)
    row.addStretch(1)
    return row, caption


def page_layout(page: QWidget) -> QVBoxLayout:
    root = QVBoxLayout(page)
    root.setContentsMargins(28, 24, 28, 22)
    root.setSpacing(16)
    return root
