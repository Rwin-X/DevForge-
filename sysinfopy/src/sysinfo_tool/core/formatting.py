"""Human-readable formatting helpers. Pure Python, no Qt."""

from __future__ import annotations

from datetime import datetime

NA = "Unavailable"

_BINARY_UNITS = ("B", "KiB", "MiB", "GiB", "TiB", "PiB")


def fmt_bytes(value: float | int | None, precision: int = 2) -> str:
    """Format a byte count using binary prefixes (KiB, MiB, ...)."""
    if value is None:
        return NA
    number = float(value)
    sign = "-" if number < 0 else ""
    number = abs(number)
    index = 0
    while number >= 1024 and index < len(_BINARY_UNITS) - 1:
        number /= 1024
        index += 1
    if index == 0:
        return f"{sign}{int(number)} B"
    return f"{sign}{number:.{precision}f} {_BINARY_UNITS[index]}"


def fmt_bytes_exact(value: int | None) -> str:
    """Format a byte count together with its exact value."""
    if value is None:
        return NA
    if abs(value) < 1024:
        return f"{int(value)} B"
    return f"{fmt_bytes(value)} ({int(value):,} bytes)"


def fmt_rate(bytes_per_second: float | None) -> str:
    if bytes_per_second is None:
        return NA
    return f"{fmt_bytes(bytes_per_second)}/s"


def fmt_percent(value: float | None, precision: int = 1) -> str:
    if value is None:
        return NA
    return f"{value:.{precision}f} %"


def fmt_freq(mhz: float | None) -> str:
    if mhz is None or mhz <= 0:
        return NA
    if mhz >= 1000:
        return f"{mhz / 1000:.3f} GHz"
    return f"{mhz:.0f} MHz"


def fmt_temp(celsius: float | None) -> str:
    if celsius is None:
        return NA
    return f"{celsius:.1f} \u00b0C"


def fmt_unit(value: float | None, unit: str, precision: int = 3) -> str:
    if value is None:
        return NA
    return f"{value:.{precision}f} {unit}"


def fmt_duration(seconds: float | None) -> str:
    if seconds is None or seconds < 0:
        return NA
    total = int(round(seconds))
    days, rest = divmod(total, 86400)
    hours, rest = divmod(rest, 3600)
    minutes, secs = divmod(rest, 60)
    parts = []
    if days:
        parts.append(f"{days} d")
    if hours or days:
        parts.append(f"{hours} h")
    if minutes or hours or days:
        parts.append(f"{minutes} min")
    parts.append(f"{secs} s")
    return " ".join(parts)


def fmt_timestamp(epoch: float | None) -> str:
    if epoch is None or epoch <= 0:
        return NA
    return datetime.fromtimestamp(epoch).strftime("%Y-%m-%d %H:%M:%S")


def fmt_bool(value: bool | None, true: str = "Yes", false: str = "No") -> str:
    if value is None:
        return NA
    return true if value else false
