"""Application error types shared across layers."""

from __future__ import annotations


class PromptLabError(Exception):
    """Base class. Messages are safe to show to the user."""


class NotFoundError(PromptLabError):
    pass


class ValidationFailure(PromptLabError):
    """Invalid user input. `issues` holds individual messages when there are several."""

    def __init__(self, message: str, issues: list[str] | None = None) -> None:
        super().__init__(message)
        self.issues = issues or [message]


class InUseError(PromptLabError):
    """Deleting the object would also remove dependent history."""

    def __init__(self, message: str, dependents: int) -> None:
        super().__init__(message)
        self.dependents = dependents
