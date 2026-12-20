"""Syntax highlighting for prompt templates: variables and simple markdown cues."""

from __future__ import annotations


from PyQt6.QtCore import QRegularExpression
from PyQt6.QtGui import QColor, QFont, QSyntaxHighlighter, QTextCharFormat, QTextDocument

from ..core.domain.template import VARIABLE_RE
from . import theme


class PromptHighlighter(QSyntaxHighlighter):
    """Highlights {{variables}} (accent), malformed placeholders (warning) and markdown headings."""

    _MALFORMED = QRegularExpression(r"\{\{(?!\s*[A-Za-z_][A-Za-z0-9_]*\s*\}\})[^}\n]*\}\}")
    _HEADING = QRegularExpression(r"^\s{0,3}#{1,6}\s.*$")
    _BULLET = QRegularExpression(r"^\s*([-*]|\d+\.)\s")

    def __init__(self, document: QTextDocument) -> None:
        super().__init__(document)
        self._var = QTextCharFormat()
        self._var.setForeground(QColor(theme.ACCENT))
        self._var.setFontWeight(QFont.Weight.DemiBold)
        self._bad = QTextCharFormat()
        self._bad.setForeground(QColor(theme.WARNING))
        self._bad.setUnderlineStyle(QTextCharFormat.UnderlineStyle.WaveUnderline)
        self._bad.setUnderlineColor(QColor(theme.WARNING))
        self._head = QTextCharFormat()
        self._head.setForeground(QColor(theme.ACCENT_2))
        self._bullet = QTextCharFormat()
        self._bullet.setForeground(QColor(theme.TEXT_SECONDARY))

    def highlightBlock(self, text: str) -> None:  # noqa: N802 - Qt override
        match = self._HEADING.match(text)
        if match.hasMatch():
            self.setFormat(match.capturedStart(), match.capturedLength(), self._head)
        bullet = self._BULLET.match(text)
        if bullet.hasMatch():
            self.setFormat(bullet.capturedStart(1), bullet.capturedLength(1), self._bullet)
        for m in VARIABLE_RE.finditer(text):
            self.setFormat(m.start(), m.end() - m.start(), self._var)
        it = self._MALFORMED.globalMatch(text)
        while it.hasNext():
            m = it.next()
            self.setFormat(m.capturedStart(), m.capturedLength(), self._bad)
