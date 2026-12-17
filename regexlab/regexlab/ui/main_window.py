"""Main window. Matching runs in an isolated process behind a worker thread."""
from __future__ import annotations

import time

from PyQt6.QtCore import QObject, Qt, QThread, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QTextCharFormat, QTextCursor
from PyQt6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QPlainTextEdit,
    QPushButton,
    QSizeGrip,
    QSplitter,
    QTextEdit,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..core.engine import Result, SafeMatcher
from . import style
from .widgets import TitleBar

FLAG_TIPS = {
    "i": "Ignore case",
    "m": "Multiline: ^ and $ match at line boundaries",
    "s": "Dotall: . matches newlines",
    "x": "Verbose: whitespace and comments allowed in the pattern",
    "a": "ASCII: \\w, \\d, \\s match ASCII only",
}
DEBOUNCE_MS = 150
TIMEOUT_S = 2.0


def _utf16_index(text: str):
    """Map Python string indices to Qt (UTF-16) document positions."""
    if max(text, default="\0") <= "\uffff":
        return lambda i: i
    offsets = [0]
    for ch in text:
        offsets.append(offsets[-1] + (2 if ord(ch) > 0xFFFF else 1))
    return offsets.__getitem__


class MatchWorker(QObject):
    request = pyqtSignal(int, str, str, str, object)  # id, pattern, flags, text, repl
    result = pyqtSignal(int, object, float)  # id, Result, elapsed ms

    def __init__(self) -> None:
        super().__init__()
        self.latest = 0  # stale requests are skipped without running
        self._matcher = SafeMatcher(TIMEOUT_S)
        self.request.connect(self._handle)

    def _handle(self, rid: int, pattern: str, flags: str, text: str, repl) -> None:
        if rid != self.latest:
            return
        start = time.perf_counter()
        res = self._matcher.run(pattern, flags, text, repl)
        self.result.emit(rid, res, (time.perf_counter() - start) * 1000)

    def shutdown(self) -> None:
        self._matcher.close()


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint)
        self._rid = 0
        self._sent_text = ""

        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(TitleBar(self, "RegexLab"))
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(16, 16, 16, 8)
        layout.setSpacing(10)
        root.addWidget(body)

        row = QHBoxLayout()
        self.pattern = QLineEdit()
        self.pattern.setObjectName("mono")
        self.pattern.setPlaceholderText("Regular expression")
        row.addWidget(self.pattern, 1)
        self.flag_btns: dict[str, QPushButton] = {}
        for letter, tip in FLAG_TIPS.items():
            btn = QPushButton(letter)
            btn.setObjectName("flag")
            btn.setCheckable(True)
            btn.setFixedWidth(38)
            btn.setToolTip(tip)
            btn.toggled.connect(self._schedule)
            self.flag_btns[letter] = btn
            row.addWidget(btn)
        layout.addLayout(row)

        self.text = QPlainTextEdit()
        self.text.setPlaceholderText("Test text")

        rrow = QHBoxLayout()
        self.replace_btn = QPushButton("Replace")
        self.replace_btn.setCheckable(True)
        self.replace_btn.toggled.connect(self._on_replace_toggled)
        self.repl = QLineEdit()
        self.repl.setObjectName("mono")
        self.repl.setPlaceholderText("Replacement, e.g. \\1-\\g<name>")
        self.repl.setEnabled(False)
        rrow.addWidget(self.replace_btn)
        rrow.addWidget(self.repl, 1)

        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Matches"])
        self.result_view = QPlainTextEdit()
        self.result_view.setReadOnly(True)
        self.result_view.setPlaceholderText("Replacement preview appears here")
        lower = QSplitter(Qt.Orientation.Horizontal)
        lower.addWidget(self.tree)
        lower.addWidget(self.result_view)
        lower.setHandleWidth(8)

        outer = QSplitter(Qt.Orientation.Vertical)
        outer.addWidget(self.text)
        outer.addWidget(lower)
        outer.setHandleWidth(8)
        outer.setSizes([260, 200])
        layout.addWidget(outer, 1)
        layout.addLayout(rrow)

        bottom = QHBoxLayout()
        self.status = QLabel("Type a pattern to begin.")
        self.status.setObjectName("secondaryLabel")
        bottom.addWidget(self.status, 1)
        bottom.addWidget(QSizeGrip(self), 0, Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignRight)
        layout.addLayout(bottom)
        self.setCentralWidget(central)
        self.resize(900, 640)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(DEBOUNCE_MS)
        self._timer.timeout.connect(self._dispatch)
        for edit in (self.pattern, self.repl):
            edit.textChanged.connect(self._schedule)
        self.text.textChanged.connect(self._schedule)

        self._thread = QThread()
        self._worker = MatchWorker()
        self._worker.moveToThread(self._thread)
        self._worker.result.connect(self._on_result)
        self._thread.start()

    # --- request flow -------------------------------------------------------

    def _schedule(self, *_) -> None:
        self._timer.start()

    def _on_replace_toggled(self, on: bool) -> None:
        self.repl.setEnabled(on)
        self._schedule()

    def _dispatch(self) -> None:
        self._rid += 1
        self._worker.latest = self._rid
        pattern = self.pattern.text()
        if not pattern:
            self._show(Result(), "Type a pattern to begin.")
            return
        flags = "".join(k for k, b in self.flag_btns.items() if b.isChecked())
        repl = self.repl.text() if self.replace_btn.isChecked() else None
        self._sent_text = self.text.toPlainText()
        self.status.setText("Matching...")
        self._worker.request.emit(self._rid, pattern, flags, self._sent_text, repl)

    def _on_result(self, rid: int, res: Result, ms: float) -> None:
        if rid != self._rid:
            return  # a newer request superseded this one
        if res.timed_out:
            msg, bad = f"Timed out after {TIMEOUT_S:.0f} s: this pattern likely backtracks catastrophically.", True
        elif res.error:
            msg, bad = f"Error: {res.error}", True
        else:
            n = len(res.matches)
            msg = f"{n} match{'es' if n != 1 else ''} in {ms:.0f} ms"
            msg += f" (showing the first {n})" if res.truncated else ""
            bad = False
        self._show(res, msg, bad)

    # --- rendering ----------------------------------------------------------

    def _show(self, res: Result, message: str, bad: bool = False) -> None:
        self.status.setText(message)
        self.status.setStyleSheet(f"color: {style.DANGER};" if bad else "")
        self._highlight(res)
        self.tree.clear()
        for i, m in enumerate(res.matches, 1):
            found = self._sent_text[m.start:m.end]
            shown = found if len(found) <= 60 else found[:57] + "..."
            top = QTreeWidgetItem([f"#{i}  [{m.start}:{m.end}]  {shown!r}"])
            for g, (name, value) in enumerate(m.groups, 1):
                top.addChild(QTreeWidgetItem([f"{name or g}: {value!r}"]))
            self.tree.addTopLevelItem(top)
        self.result_view.setPlainText(res.replaced if res.replaced is not None else "")

    def _highlight(self, res: Result) -> None:
        to_qt = _utf16_index(self._sent_text)
        doc = self.text.document()
        selections = []
        for i, m in enumerate(res.matches):
            if m.start == m.end:
                continue
            cursor = QTextCursor(doc)
            cursor.setPosition(to_qt(m.start))
            cursor.setPosition(to_qt(m.end), QTextCursor.MoveMode.KeepAnchor)
            fmt = QTextCharFormat()
            fmt.setBackground(QColor(94, 224, 192, 60 if i % 2 == 0 else 120))
            sel = QTextEdit.ExtraSelection()
            sel.cursor, sel.format = cursor, fmt
            selections.append(sel)
        self.text.setExtraSelections(selections)

    def closeEvent(self, event) -> None:
        self._worker.latest = -1
        self._worker.shutdown()
        self._thread.quit()
        self._thread.wait(3000)
        super().closeEvent(event)
