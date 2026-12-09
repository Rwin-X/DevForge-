"""Plain-text file loading. No Qt imports."""

from __future__ import annotations

from pathlib import Path

FALLBACK_ENCODING = "latin-1"  # never fails to decode; used as a last resort

UTF16_BOMS = (b"\xff\xfe", b"\xfe\xff")


class LoadError(ValueError):
    """Raised when a file cannot be read as text."""


def load_text_file(path: str | Path) -> str:
    p = Path(path)
    data = p.read_bytes()

    # UTF-16 without a BOM is indistinguishable from other 8-bit encodings by
    # guesswork, so only attempt it when a BOM marks the file as UTF-16.
    if data[:2] in UTF16_BOMS:
        try:
            return data.decode("utf-16")
        except UnicodeDecodeError:
            pass

    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode(FALLBACK_ENCODING)
