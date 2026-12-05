"""Operation registry: every matrix and linear algebra action the app offers. No Qt imports."""
from __future__ import annotations

from dataclasses import dataclass, field
from fractions import Fraction
from typing import Callable

import numpy as np

from . import linalg as la
from . import numeric as nm
from .format import fmt, fmt_matrix, fmt_poly
from .linalg import LinAlgError, Matrix


@dataclass
class Block:
    """One titled piece of a result: a matrix, key/value rows, or free text."""
    title: str = ""
    matrix: list[list[object]] | None = None
    pairs: list[tuple[str, object]] = field(default_factory=list)
    text: str = ""


@dataclass(frozen=True)
class Operation:
    key: str
    title: str
    category: str
    signature: str
    run: Callable[[Matrix, "Matrix | None", str], list[Block]]
    needs_b: bool = False
    param: str = ""
    param_default: str = ""


CATEGORIES = ["Arithmetic", "Properties", "Systems", "Decompositions", "Spectral"]
REGISTRY: dict[str, Operation] = {}


def _op(key, title, category, signature, *, needs_b=False, param="", param_default=""):
    def deco(fn):
        REGISTRY[key] = Operation(key, title, category, signature, fn, needs_b, param, param_default)
        return fn
    return deco


def operations_in(category: str) -> list[Operation]:
    return [o for o in REGISTRY.values() if o.category == category]


def _b(b: "Matrix | None") -> Matrix:
    if b is None:
        raise LinAlgError("This operation needs matrix B")
    return b


def _vectors(vs: list[list[Fraction]]) -> list[list[Fraction]]:
    """Vectors as columns of a matrix."""
    return la.transpose(vs)


def _number(text: str, what: str) -> Fraction:
    try:
        return Fraction(text.strip())
    except (ValueError, ZeroDivisionError):
        raise LinAlgError(f"{what} must be a number, got {text!r}") from None


# ------------------------------------------------------------- arithmetic

@_op("add", "Add", "Arithmetic", "A + B", needs_b=True)
def _add(a, b, p):
    return [Block("A + B", la.add(a, _b(b)))]


@_op("sub", "Subtract", "Arithmetic", "A - B", needs_b=True)
def _sub(a, b, p):
    return [Block("A - B", la.sub(a, _b(b)))]


@_op("mul", "Multiply", "Arithmetic", "A x B", needs_b=True)
def _mul(a, b, p):
    return [Block("A x B", la.matmul(a, _b(b)))]


@_op("scale", "Scale", "Arithmetic", "k A", param="Scalar k", param_default="2")
def _scale(a, b, p):
    return [Block(f"{p.strip()} A", la.scale(a, _number(p, "Scalar")))]


@_op("power", "Power", "Arithmetic", "A^n", param="Exponent n", param_default="2")
def _power(a, b, p):
    n = _number(p, "Exponent")
    if n.denominator != 1:
        raise LinAlgError("Exponent must be an integer")
    return [Block(f"A^{n}", la.power(a, int(n)))]


@_op("transpose", "Transpose", "Arithmetic", "A^T")
def _transpose(a, b, p):
    return [Block("A^T", la.transpose(a))]


# ------------------------------------------------------------- properties

@_op("overview", "Overview", "Properties", "Summary of A")
def _overview(a, b, p):
    r, c = la.shape(a)
    pairs: list[tuple[str, object]] = [("Shape", f"{r} x {c}"), ("Rank", la.rank(a))]
    if r == c:
        d = la.det(a)
        pairs += [("Trace", la.trace(a)), ("Determinant", d), ("Invertible", d != 0),
                  ("Symmetric", la.is_symmetric(a)), ("Skew-symmetric", la.is_skew_symmetric(a)),
                  ("Orthogonal", nm.is_orthogonal_numeric(a)),
                  ("Positive definite", la.is_positive_definite(a))]
    pairs += [("Diagonal", la.is_diagonal(a)), ("Upper triangular", la.is_upper_triangular(a)),
              ("Lower triangular", la.is_lower_triangular(a))]
    return [Block("Overview of A", pairs=pairs)]


@_op("det", "Determinant", "Properties", "det(A)")
def _det(a, b, p):
    return [Block("det(A)", pairs=[("Determinant", la.det(a))])]


@_op("rank", "Rank", "Properties", "rank(A)")
def _rank(a, b, p):
    r, c = la.shape(a)
    k = la.rank(a)
    return [Block("rank(A)", pairs=[("Rank", k), ("Nullity", c - k)])]


@_op("trace", "Trace", "Properties", "tr(A)")
def _trace(a, b, p):
    return [Block("tr(A)", pairs=[("Trace", la.trace(a))])]


@_op("norms", "Norms", "Properties", "||A||")
def _norms(a, b, p):
    return [Block("Matrix norms", pairs=nm.norms(a))]


@_op("cond", "Condition", "Properties", "cond(A)")
def _cond(a, b, p):
    return [Block("Condition number (2-norm)", pairs=[("cond(A)", nm.condition_number(a))])]


# ------------------------------------------------------------- systems

@_op("solve", "Solve Ax = b", "Systems", "A x = B (B is a column vector)", needs_b=True)
def _solve(a, b, p):
    sol = la.solve(a, _b(b))
    steps = Block("Row operations", text="\n".join(sol["steps"]) or "None needed")
    if sol["kind"] == "none":
        return [Block("No solution", text="The system is inconsistent."), steps]
    if sol["kind"] == "unique":
        return [Block("Unique solution x", [[v] for v in sol["x"]]), steps]
    blocks = [Block(f"Infinitely many solutions ({sol['free']} free)", text="x = x0 + t1 v1 + t2 v2 + ..."),
              Block("Particular solution x0", [[v] for v in sol["x"]]),
              Block("Direction vectors v (columns)", _vectors(sol["basis"]))]
    return blocks + [steps]


@_op("inverse", "Inverse", "Systems", "A^-1")
def _inverse(a, b, p):
    return [Block("A^-1", la.inverse(a))]


@_op("pinv", "Pseudo-inverse", "Systems", "A^+")
def _pinv(a, b, p):
    return [Block("A^+ (Moore-Penrose)", nm.to_rows(nm.pinv(a)))]


@_op("null", "Null space", "Systems", "N(A)")
def _null(a, b, p):
    basis = la.nullspace(a)
    if not basis:
        return [Block("Null space", text="Only the zero vector (nullity 0).")]
    return [Block(f"Basis of N(A), dimension {len(basis)} (columns)", _vectors(basis))]


@_op("col", "Column space", "Systems", "C(A)")
def _col(a, b, p):
    basis = la.column_space(a)
    if not basis:
        return [Block("Column space", text="Only the zero vector (rank 0).")]
    return [Block(f"Basis of C(A), dimension {len(basis)} (columns)", _vectors(basis))]


@_op("row", "Row space", "Systems", "R(A)")
def _row(a, b, p):
    basis = la.row_space(a)
    if not basis:
        return [Block("Row space", text="Only the zero vector (rank 0).")]
    return [Block(f"Basis of R(A), dimension {len(basis)} (rows)", basis)]


# ------------------------------------------------------------- decompositions

@_op("rref", "RREF", "Decompositions", "Reduced row echelon form")
def _rref(a, b, p):
    r, pivots, steps = la.rref(a)
    return [Block("RREF(A)", r),
            Block("Pivot columns", text=", ".join(str(c + 1) for c in pivots) or "None"),
            Block("Row operations", text="\n".join(steps) or "None needed")]


@_op("lu", "LU", "Decompositions", "P A = L U")
def _lu(a, b, p):
    pm, l, u = la.lu(a)
    return [Block("P", pm), Block("L", l), Block("U", u)]


@_op("qr", "QR", "Decompositions", "A = Q R")
def _qr(a, b, p):
    q, r = nm.qr(a)
    return [Block("Q (orthonormal columns)", nm.to_rows(q)), Block("R (upper triangular)", nm.to_rows(r))]


@_op("chol", "Cholesky", "Decompositions", "A = L L^T")
def _chol(a, b, p):
    return [Block("L (lower triangular)", nm.to_rows(nm.cholesky(a)))]


@_op("svd", "SVD", "Decompositions", "A = U S V^T")
def _svd(a, b, p):
    u, s, vt = nm.svd(a)
    r, c = la.shape(a)
    sigma = np.zeros((r, c))
    sigma[: len(s), : len(s)] = np.diag(s)
    return [Block("U", nm.to_rows(u)), Block("S (singular values)", nm.to_rows(sigma)),
            Block("V^T", nm.to_rows(vt))]


# ------------------------------------------------------------- spectral

@_op("eigen", "Eigen", "Spectral", "A v = lambda v")
def _eigen(a, b, p):
    w, v = nm.eig(a)
    return [Block("Eigenvalues", nm.column(w)), Block("Eigenvectors (unit columns)", nm.to_rows(v))]


@_op("charpoly", "Char. polynomial", "Spectral", "det(A - x I)")
def _charpoly(a, b, p):
    coeffs = la.char_poly(a)
    return [Block("Characteristic polynomial", text=fmt_poly(coeffs)),
            Block("Coefficients (highest degree first)", [[c] for c in coeffs])]


@_op("diag", "Diagonalize", "Spectral", "A = P D P^-1")
def _diag(a, b, p):
    w, v = nm.eig(a)
    pm = np.array(v)
    sv = np.linalg.svd(pm, compute_uv=False)
    if sv[-1] < 1e-8 * max(1.0, sv[0]):
        raise LinAlgError("Matrix is not diagonalizable (eigenvectors are linearly dependent)")
    d = np.diag(w)
    err = float(np.linalg.norm(nm.to_array(a) @ pm - pm @ d))
    return [Block("P (eigenvectors)", nm.to_rows(pm)), Block("D (eigenvalues)", nm.to_rows(d)),
            Block("Check", pairs=[("||A P - P D||", err)])]


@_op("definite", "Definiteness", "Spectral", "Sign of eigenvalues")
def _definite(a, b, p):
    kind, w = nm.definiteness(a)
    return [Block("Classification", pairs=[("Type", kind)]), Block("Eigenvalues", nm.column(w))]


# ------------------------------------------------------------- export

def result_to_text(blocks: list[Block], decimal: bool = False, digits: int = 6) -> str:
    out: list[str] = []
    for blk in blocks:
        if blk.title:
            out.append(blk.title)
        if blk.matrix is not None:
            out.extend("\t".join(r) for r in fmt_matrix(blk.matrix, decimal, digits))
        for k, v in blk.pairs:
            out.append(f"{k}: {fmt(v, decimal, digits)}")
        if blk.text:
            out.append(blk.text)
        out.append("")
    return "\n".join(out).strip()
