"""Exact rational linear algebra on lists of Fractions. No Qt imports."""
from __future__ import annotations

from fractions import Fraction

Matrix = list[list[Fraction]]


class LinAlgError(ValueError):
    """Raised for invalid input or mathematically undefined operations."""


# ---------------------------------------------------------------- parsing

def parse_scalar(token: str) -> Fraction:
    token = token.strip()
    if token == "":
        return Fraction(0)
    try:
        return Fraction(token)
    except (ValueError, ZeroDivisionError):
        raise LinAlgError(f"Invalid number: {token!r}") from None


def parse_matrix(text: str) -> Matrix:
    """Parse rows separated by newlines or ';', entries by spaces, tabs or commas."""
    rows: Matrix = []
    for line in text.replace(";", "\n").splitlines():
        line = line.strip()
        if not line:
            continue
        rows.append([parse_scalar(t) for t in line.replace(",", " ").split()])
    if not rows:
        raise LinAlgError("Matrix is empty")
    width = len(rows[0])
    if any(len(r) != width for r in rows):
        raise LinAlgError("Rows have different lengths")
    return rows


# ---------------------------------------------------------------- basics

def shape(m: Matrix) -> tuple[int, int]:
    return len(m), len(m[0]) if m else 0


def zeros(r: int, c: int) -> Matrix:
    return [[Fraction(0)] * c for _ in range(r)]


def identity(n: int) -> Matrix:
    m = zeros(n, n)
    for i in range(n):
        m[i][i] = Fraction(1)
    return m


def copy(m: Matrix) -> Matrix:
    return [row[:] for row in m]


def require_square(m: Matrix) -> int:
    r, c = shape(m)
    if r != c:
        raise LinAlgError(f"Matrix must be square (it is {r}x{c})")
    return r


def transpose(m: Matrix) -> Matrix:
    return [list(col) for col in zip(*m)]


def add(a: Matrix, b: Matrix) -> Matrix:
    if shape(a) != shape(b):
        ra, ca = shape(a)
        rb, cb = shape(b)
        raise LinAlgError(f"Shapes must match (A is {ra}x{ca}, B is {rb}x{cb})")
    return [[x + y for x, y in zip(ra_, rb_)] for ra_, rb_ in zip(a, b)]


def sub(a: Matrix, b: Matrix) -> Matrix:
    return add(a, scale(b, Fraction(-1)))


def scale(m: Matrix, k: Fraction) -> Matrix:
    return [[k * x for x in row] for row in m]


def matmul(a: Matrix, b: Matrix) -> Matrix:
    (ra, ca), (rb, cb) = shape(a), shape(b)
    if ca != rb:
        raise LinAlgError(f"Inner dimensions differ (A is {ra}x{ca}, B is {rb}x{cb})")
    bt = transpose(b)
    return [[sum((x * y for x, y in zip(row, col)), Fraction(0)) for col in bt] for row in a]


def trace(m: Matrix) -> Fraction:
    n = require_square(m)
    return sum((m[i][i] for i in range(n)), Fraction(0))


def power(m: Matrix, n: int) -> Matrix:
    size = require_square(m)
    if n < 0:
        m, n = inverse(m), -n
    result, base = identity(size), copy(m)
    while n:
        if n & 1:
            result = matmul(result, base)
        base = matmul(base, base)
        n >>= 1
    return result


# ---------------------------------------------------------------- elimination

def _coef(f: Fraction) -> str:
    s = str(f)
    return f"({s})" if f < 0 or "/" in s else s


def rref(m: Matrix) -> tuple[Matrix, list[int], list[str]]:
    """Reduced row echelon form, pivot columns and the elementary row operations used."""
    a = copy(m)
    rows, cols = shape(a)
    pivots: list[int] = []
    steps: list[str] = []
    r = 0
    for c in range(cols):
        if r >= rows:
            break
        p = next((i for i in range(r, rows) if a[i][c] != 0), None)
        if p is None:
            continue
        if p != r:
            a[r], a[p] = a[p], a[r]
            steps.append(f"Swap R{r + 1} and R{p + 1}")
        piv = a[r][c]
        if piv != 1:
            a[r] = [x / piv for x in a[r]]
            steps.append(f"R{r + 1} = R{r + 1} / {_coef(piv)}")
        for i in range(rows):
            if i != r and a[i][c] != 0:
                f = a[i][c]
                a[i] = [x - f * y for x, y in zip(a[i], a[r])]
                steps.append(f"R{i + 1} = R{i + 1} - {_coef(f)} R{r + 1}")
        pivots.append(c)
        r += 1
    return a, pivots, steps


def rank(m: Matrix) -> int:
    return len(rref(m)[1])


def det(m: Matrix) -> Fraction:
    n = require_square(m)
    a = copy(m)
    sign, d = 1, Fraction(1)
    for c in range(n):
        p = next((i for i in range(c, n) if a[i][c] != 0), None)
        if p is None:
            return Fraction(0)
        if p != c:
            a[c], a[p] = a[p], a[c]
            sign = -sign
        d *= a[c][c]
        for i in range(c + 1, n):
            if a[i][c] != 0:
                f = a[i][c] / a[c][c]
                a[i] = [x - f * y for x, y in zip(a[i], a[c])]
    return sign * d


def inverse(m: Matrix) -> Matrix:
    n = require_square(m)
    aug = [row + idrow for row, idrow in zip(m, identity(n))]
    r, pivots, _ = rref(aug)
    if pivots[:n] != list(range(n)):
        raise LinAlgError("Matrix is singular (determinant is 0), so it has no inverse")
    return [row[n:] for row in r]


def nullspace(m: Matrix) -> list[list[Fraction]]:
    r, pivots, _ = rref(m)
    cols = shape(m)[1]
    basis = []
    for f in (c for c in range(cols) if c not in pivots):
        v = [Fraction(0)] * cols
        v[f] = Fraction(1)
        for i, pc in enumerate(pivots):
            v[pc] = -r[i][f]
        basis.append(v)
    return basis


def column_space(m: Matrix) -> list[list[Fraction]]:
    pivots = rref(m)[1]
    return [[row[c] for row in m] for c in pivots]


def row_space(m: Matrix) -> list[list[Fraction]]:
    r, pivots, _ = rref(m)
    return [r[i] for i in range(len(pivots))]


def solve(a: Matrix, b: Matrix) -> dict:
    """Solve A x = b. Returns {'kind': 'unique'|'infinite'|'none', ...}."""
    ra, ca = shape(a)
    rb, cb = shape(b)
    if rb != ra or cb != 1:
        raise LinAlgError(f"B must be a column vector with {ra} rows (it is {rb}x{cb})")
    aug = [row + brow for row, brow in zip(a, b)]
    r, pivots, steps = rref(aug)
    if ca in pivots:
        return {"kind": "none", "steps": steps}
    particular = [Fraction(0)] * ca
    for i, pc in enumerate(pivots):
        particular[pc] = r[i][ca]
    if len(pivots) == ca:
        return {"kind": "unique", "x": particular, "steps": steps}
    return {"kind": "infinite", "x": particular, "basis": nullspace(a),
            "steps": steps, "free": ca - len(pivots)}


def lu(m: Matrix) -> tuple[Matrix, Matrix, Matrix]:
    """P A = L U with row pivoting (exact)."""
    n = require_square(m)
    u, l, p = copy(m), zeros(n, n), identity(n)
    for c in range(n):
        piv = next((i for i in range(c, n) if u[i][c] != 0), None)
        if piv is None:
            continue
        if piv != c:
            u[c], u[piv] = u[piv], u[c]
            p[c], p[piv] = p[piv], p[c]
            l[c][:c], l[piv][:c] = l[piv][:c], l[c][:c]
        for i in range(c + 1, n):
            f = u[i][c] / u[c][c]
            l[i][c] = f
            u[i] = [x - f * y for x, y in zip(u[i], u[c])]
    for i in range(n):
        l[i][i] = Fraction(1)
    return p, l, u


def char_poly(m: Matrix) -> list[Fraction]:
    """Characteristic polynomial coefficients, highest degree first (Faddeev-LeVerrier)."""
    n = require_square(m)
    coeffs = [Fraction(1)]
    mk, ident = zeros(n, n), identity(n)
    for k in range(1, n + 1):
        mk = add(matmul(m, mk), scale(ident, coeffs[-1]))
        coeffs.append(-trace(matmul(m, mk)) / k)
    return coeffs


# ---------------------------------------------------------------- predicates

def is_symmetric(m: Matrix) -> bool:
    return shape(m)[0] == shape(m)[1] and m == transpose(m)


def is_skew_symmetric(m: Matrix) -> bool:
    return shape(m)[0] == shape(m)[1] and m == scale(transpose(m), Fraction(-1))


def is_diagonal(m: Matrix) -> bool:
    return all(x == 0 for i, row in enumerate(m) for j, x in enumerate(row) if i != j)


def is_upper_triangular(m: Matrix) -> bool:
    return all(x == 0 for i, row in enumerate(m) for j, x in enumerate(row) if j < i)


def is_lower_triangular(m: Matrix) -> bool:
    return all(x == 0 for i, row in enumerate(m) for j, x in enumerate(row) if j > i)


def is_orthogonal(m: Matrix) -> bool:
    n = shape(m)[0]
    return shape(m)[0] == shape(m)[1] and matmul(m, transpose(m)) == identity(n)


def is_positive_definite(m: Matrix) -> bool:
    """Sylvester's criterion, exact: symmetric with all leading minors positive."""
    if not is_symmetric(m):
        return False
    n = shape(m)[0]
    return all(det([row[:k] for row in m[:k]]) > 0 for k in range(1, n + 1))
