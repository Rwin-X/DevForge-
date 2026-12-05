from fractions import Fraction as F

import pytest

from matrixlab.core import linalg as la
from matrixlab.core.format import fmt, fmt_poly
from matrixlab.core.linalg import LinAlgError
from matrixlab.core.operations import CATEGORIES, REGISTRY, operations_in, result_to_text

A = la.parse_matrix("2 1 1; 4 3 3; 8 7 9")


def test_parse_accepts_fractions_decimals_and_separators():
    assert la.parse_matrix("1/2, 0.25\n3\t-4") == [[F(1, 2), F(1, 4)], [F(3), F(-4)]]


@pytest.mark.parametrize("text", ["", "1 2; 3", "1 x", "1/0"])
def test_parse_rejects_bad_input(text):
    with pytest.raises(LinAlgError):
        la.parse_matrix(text)


def test_det_rank_trace_inverse():
    assert la.det(A) == 4 and la.rank(A) == 3 and la.trace(A) == 14
    assert la.matmul(A, la.inverse(A)) == la.identity(3)


def test_singular_inverse_raises():
    with pytest.raises(LinAlgError):
        la.inverse(la.parse_matrix("1 2; 2 4"))


def test_lu_reconstructs_permuted_matrix():
    m = la.parse_matrix("0 1 2; 1 0 3; 4 -3 8")
    p, l, u = la.lu(m)
    assert la.matmul(p, m) == la.matmul(l, u)


def test_char_poly_and_cayley_hamilton():
    c = la.char_poly(A)
    assert c == [1, -14, 18, -4]
    total = la.zeros(3, 3)
    for k, coeff in enumerate(c):
        total = la.add(total, la.scale(la.power(A, 3 - k), coeff))
    assert total == la.zeros(3, 3)


def test_solve_all_three_outcomes():
    assert la.solve(A, la.parse_matrix("1;2;3"))["kind"] == "unique"
    singular = la.parse_matrix("1 2; 2 4")
    assert la.solve(singular, la.parse_matrix("1;2"))["kind"] == "infinite"
    assert la.solve(singular, la.parse_matrix("1;3"))["kind"] == "none"


def test_nullspace_is_annihilated():
    m = la.parse_matrix("1 2 3; 2 4 6")
    for v in la.nullspace(m):
        assert la.matmul(m, [[x] for x in v]) == la.zeros(2, 1)
    assert len(la.nullspace(m)) == 2


def test_negative_power_uses_inverse():
    assert la.matmul(la.power(A, -1), A) == la.identity(3)


def test_positive_definite_exact():
    assert la.is_positive_definite(la.parse_matrix("2 1; 1 2"))
    assert not la.is_positive_definite(la.parse_matrix("1 2; 2 1"))


def test_formatting():
    assert fmt(F(3, 2)) == "3/2" and fmt(F(3, 2), True, 3) == "1.5" and fmt(True) == "yes"
    assert fmt(1j) == "i" and fmt(-1j) == "-i" and fmt(1 + 2j) == "1+2i"
    assert fmt_poly([F(1), F(-14), F(18), F(-4)]) == "x^3 - 14x^2 + 18x - 4"


def test_every_operation_runs_and_is_listed():
    spd = la.parse_matrix("4 1; 1 3")
    vec = la.parse_matrix("1;2;3")
    assert sum(len(operations_in(c)) for c in CATEGORIES) == len(REGISTRY)
    for key, op in REGISTRY.items():
        a = spd if key in ("chol", "definite") else A
        b = vec if key == "solve" else (A if op.needs_b else None)
        blocks = op.run(a, b, op.param_default)
        assert blocks and result_to_text(blocks)


def test_dimension_errors_are_reported():
    with pytest.raises(LinAlgError):
        REGISTRY["add"].run(A, la.parse_matrix("1 2"), "")
    with pytest.raises(LinAlgError):
        REGISTRY["det"].run(la.parse_matrix("1 2 3"), None, "")
    with pytest.raises(LinAlgError):
        REGISTRY["power"].run(A, None, "1/2")
