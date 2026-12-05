"""Floating point decompositions built on numpy. No Qt imports."""
from __future__ import annotations

import numpy as np

from .linalg import LinAlgError, Matrix, is_symmetric, require_square, shape

TOL = 1e-10


def to_array(m: Matrix) -> np.ndarray:
    return np.array([[float(x) for x in row] for row in m], dtype=float)


def to_rows(a: np.ndarray) -> list[list[object]]:
    return [[x.item() if hasattr(x, "item") else x for x in row] for row in np.atleast_2d(a)]


def column(values) -> list[list[object]]:
    return [[v.item() if hasattr(v, "item") else v] for v in values]


def eig(m: Matrix) -> tuple[np.ndarray, np.ndarray]:
    """Eigenvalues (ascending for symmetric input) and unit eigenvectors as columns."""
    require_square(m)
    a = to_array(m)
    if is_symmetric(m):
        return np.linalg.eigh(a)
    return np.linalg.eig(a)


def svd(m: Matrix):
    return np.linalg.svd(to_array(m))


def qr(m: Matrix):
    return np.linalg.qr(to_array(m))


def cholesky(m: Matrix) -> np.ndarray:
    require_square(m)
    if not is_symmetric(m):
        raise LinAlgError("Cholesky needs a symmetric matrix")
    try:
        return np.linalg.cholesky(to_array(m))
    except np.linalg.LinAlgError:
        raise LinAlgError("Matrix is not positive definite") from None


def pinv(m: Matrix) -> np.ndarray:
    return np.linalg.pinv(to_array(m))


def norms(m: Matrix) -> list[tuple[str, float]]:
    a = to_array(m)
    return [
        ("Frobenius", float(np.linalg.norm(a, "fro"))),
        ("1-norm (max column sum)", float(np.linalg.norm(a, 1))),
        ("Infinity-norm (max row sum)", float(np.linalg.norm(a, np.inf))),
        ("2-norm (largest singular value)", float(np.linalg.norm(a, 2))),
        ("Max entry", float(np.max(np.abs(a)))),
    ]


def condition_number(m: Matrix) -> float:
    require_square(m)
    s = np.linalg.svd(to_array(m), compute_uv=False)
    return float("inf") if s[-1] < TOL * max(1.0, s[0]) else float(s[0] / s[-1])


def definiteness(m: Matrix) -> tuple[str, np.ndarray]:
    require_square(m)
    if not is_symmetric(m):
        raise LinAlgError("Definiteness is defined here for symmetric matrices")
    w = np.linalg.eigvalsh(to_array(m))
    scale = max(1.0, float(np.max(np.abs(w))))
    t = TOL * scale
    if np.all(w > t):
        kind = "Positive definite"
    elif np.all(w >= -t):
        kind = "Positive semi-definite"
    elif np.all(w < -t):
        kind = "Negative definite"
    elif np.all(w <= t):
        kind = "Negative semi-definite"
    else:
        kind = "Indefinite"
    return kind, w


def is_orthogonal_numeric(m: Matrix) -> bool:
    r, c = shape(m)
    if r != c:
        return False
    a = to_array(m)
    return bool(np.allclose(a @ a.T, np.eye(r), atol=TOL))
