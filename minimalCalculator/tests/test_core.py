from decimal import Decimal

import pytest

from calc.core.evaluator import CalcError, evaluate, format_result
from calc.core.session import Session


@pytest.mark.parametrize("text, expected", [
    ("0.1+0.2", "0.3"), ("2+3×4", "14"), ("-2^2", "-4"), ("2^3^2", "512"), ("2^-1", "0.5"),
    ("200+10%", "220"), ("200-10%", "180"), ("200×10%", "20"), ("5!", "120"),
    ("2(3+1)", "8"), ("(1+2)(3)", "9"), ("sqrt(16", "4"), ("√9+1", "4"), ("10 mod 3", "1"),
    ("sin(30)", "0.5"), ("cos(90)", "0"), ("sin(180)", "0"), ("log(1000)", "3"), ("asin(1)", "90"),
    ("۱۲+۳٫۵", "15.5"), ("1,000+1", "1001"), ("1/3*3", "1"), ("20!", "2432902008176640000"),
    ("1.5E+40", "1.5E+40"), ("0^0", "1"),
])
def test_values(text, expected):
    assert format_result(evaluate(text)) == expected


@pytest.mark.parametrize("text", [
    "1/0", "0/0", "0^-1", "sqrt(-1)", "ln(0)", "tan(90)", "asin(2)", "1001!", "1.5!", "2+",
    "1..2", "foo(1)", "__import__('os')", "9^9^9", "(" * 400, "-" * 400 + "1", "1" * 501, "2 3",
])
def test_errors(text):
    with pytest.raises(CalcError):
        evaluate(text)


def test_radians():
    assert format_result(evaluate("sin(pi/2)", degrees=False)) == "1"


def test_session_keeps_precision_and_sign():
    session = Session()
    assert session.submit("1/3") == "0.3333333333333333"
    assert session.submit(session.carry + "×3") == "1"
    session.submit("-4")
    assert session.submit("-4^2") == "16"
    assert session.history[-1] == "(-4)^2"
    assert session.recall(-1) == "(-4)^2"
    assert session.ans == Decimal(16)
