"""Number formatting for exact and numeric results. No Qt imports."""
from __future__ import annotations

import numbers
from fractions import Fraction

_ZERO = 1e-12


def _float(v: float, digits: int) -> str:
    if v != v:
        return "nan"
    if v in (float("inf"), float("-inf")):
        return "inf" if v > 0 else "-inf"
    if abs(v) < _ZERO:
        return "0"
    return f"{v:.{digits}g}"


def fmt(x: object, decimal: bool = False, digits: int = 6) -> str:
    if isinstance(x, bool):
        return "yes" if x else "no"
    if isinstance(x, str):
        return x
    if isinstance(x, Fraction):
        if decimal:
            return _float(float(x), digits)
        return str(x.numerator) if x.denominator == 1 else f"{x.numerator}/{x.denominator}"
    if isinstance(x, numbers.Integral):
        return str(int(x))
    if isinstance(x, numbers.Real):
        return _float(float(x), digits)
    if isinstance(x, numbers.Complex):
        re, im = float(x.real), float(x.imag)
        if abs(im) <= _ZERO * max(1.0, abs(re)):
            return _float(re, digits)
        mag = _float(abs(im), digits)
        imag = ("" if mag == "1" else mag) + "i"
        if abs(re) < _ZERO:
            return ("-" if im < 0 else "") + imag
        return f"{_float(re, digits)}{'-' if im < 0 else '+'}{imag}"
    return str(x)


def fmt_matrix(m, decimal: bool = False, digits: int = 6) -> list[list[str]]:
    return [[fmt(x, decimal, digits) for x in row] for row in m]


def fmt_poly(coeffs: list[Fraction], var: str = "x") -> str:
    """Format coefficients (highest degree first) as a polynomial string."""
    n = len(coeffs) - 1
    parts: list[str] = []
    for i, c in enumerate(coeffs):
        if c == 0:
            continue
        power = n - i
        mag = abs(c)
        body = "" if (mag == 1 and power > 0) else fmt(mag)
        if "/" in body and power > 0:
            body = f"({body})"
        term = body + (var if power >= 1 else "") + (f"^{power}" if power > 1 else "")
        if power == 0 and not term:
            term = "1"
        parts.append(("- " if c < 0 else "+ ") + term)
    if not parts:
        return "0"
    text = " ".join(parts)
    return text[2:] if text.startswith("+ ") else "-" + text[2:]
