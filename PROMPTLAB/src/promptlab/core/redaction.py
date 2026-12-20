"""Secret redaction for logs, error messages and persisted text."""

from __future__ import annotations

import logging
import re
import traceback
from logging.handlers import RotatingFileHandler
from pathlib import Path

_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (
        re.compile(
            r"(?i)(api[_-]?key|x-api-key|x-goog-api-key|authorization|access[_-]?token|secret|password)"
            r"([\"']?\s*[:=]\s*[\"']?)(bearer\s+)?[^\s\"',;&}]+"
        ),
        r"\1\2[REDACTED]",
    ),
    (re.compile(r"(?i)bearer\s+[A-Za-z0-9._\-~+/=]{8,}"), "Bearer [REDACTED]"),
    (re.compile(r"\bsk-[A-Za-z0-9_\-]{8,}"), "[REDACTED]"),
    (re.compile(r"\bAIza[0-9A-Za-z_\-]{20,}"), "[REDACTED]"),
    (re.compile(r"([?&](?:key|api_key|apikey|token)=)[^&\s]+", re.IGNORECASE), r"\1[REDACTED]"),
]


def redact(text: object) -> str:
    """Return text with likely credentials replaced. Safe on any input."""
    value = str(text)
    for pattern, replacement in _PATTERNS:
        value = pattern.sub(replacement, value)
    return value


class RedactingFilter(logging.Filter):
    """Redacts message, arguments and traceback text of every record."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = redact(record.getMessage())
        record.args = None
        if record.exc_info:
            record.exc_text = redact("".join(traceback.format_exception(*record.exc_info)))
        return True


def configure_logging(log_dir: Path, level: str = "INFO") -> logging.Logger:
    """One rotating file handler on the root 'promptlab' logger, redacting filter attached."""
    log_dir.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("promptlab")
    logger.setLevel(getattr(logging, level.upper(), logging.INFO))
    for handler in list(logger.handlers):
        if getattr(handler, "_promptlab", False):
            logger.removeHandler(handler)
            handler.close()
    handler = RotatingFileHandler(log_dir / "promptlab.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    handler._promptlab = True  # type: ignore[attr-defined]
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    handler.addFilter(RedactingFilter())
    logger.addHandler(handler)
    logger.propagate = False
    return logger


def set_log_level(level: str) -> None:
    logging.getLogger("promptlab").setLevel(getattr(logging, level.upper(), logging.INFO))
