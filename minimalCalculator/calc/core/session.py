"""Calculator state: last answer, result carry-over and history."""

from __future__ import annotations

from decimal import Decimal

from .evaluator import evaluate, format_result

HISTORY_LIMIT = 100
_CONTINUATIONS = ("+", "-", "*", "/", "^", "!", "%", "×", "÷", "−", "mod")


class Session:
    def __init__(self) -> None:
        self.ans = Decimal(0)
        self.degrees = True
        self.history: list[str] = []
        self.carry = ""  # result text currently shown in the display
        self._cursor = 0

    def _resolve(self, text: str) -> str:
        """Continue from the exact previous answer, not from its rounded text."""
        if self.carry and text.startswith(self.carry):
            rest = text[len(self.carry):]
            if rest.startswith(_CONTINUATIONS):
                return "(ans)" + rest
        return text

    def preview(self, text: str) -> str:
        return format_result(evaluate(self._resolve(text), self.ans, self.degrees))

    def submit(self, text: str) -> str:
        resolved = self._resolve(text)
        value = evaluate(resolved, self.ans, self.degrees)
        entry = text
        if resolved != text:
            head = f"({self.carry})" if self.carry.startswith("-") else self.carry
            entry = head + text[len(self.carry):]
        if not self.history or self.history[-1] != entry:
            self.history = (self.history + [entry])[-HISTORY_LIMIT:]
        self._cursor = len(self.history)
        self.ans = value
        self.carry = format_result(value)
        return self.carry

    def recall(self, step: int) -> str | None:
        if not self.history:
            return None
        self._cursor = max(0, min(len(self.history), self._cursor + step))
        return self.history[self._cursor] if self._cursor < len(self.history) else ""
