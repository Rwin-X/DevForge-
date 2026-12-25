"""Safe, high-precision expression evaluator. No eval(), no third-party code."""

from __future__ import annotations

import math
import re
from decimal import (Context, Decimal, DivisionByZero, InvalidOperation, Overflow,
                     localcontext)

MAX_LENGTH = 500
MAX_DEPTH = 100
MAX_FACTORIAL = 1000

PI = Decimal("3.141592653589793238462643383279503")
E = Decimal("2.718281828459045235360287471352662")

_CONTEXT = Context(prec=34, traps=[InvalidOperation, DivisionByZero, Overflow])

_CHARS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩×÷−–٫٪π", "01234567890123456789*/--.%π", "٬")
_TOKEN = re.compile(
    r"\s*(?:(?P<num>(?:\d+(?:\.\d*)?|\.\d+)(?:E[+-]?\d+)?)"
    r"|(?P<name>[A-Za-z]+|π)"
    r"|(?P<op>[-+*/^!%()√]))"
)
_GROUPING = re.compile(r"(?<=\d),(?=\d{3}(?!\d))")

FUNCTIONS = ("sin", "cos", "tan", "asin", "acos", "atan", "sqrt", "ln", "log", "abs")


class CalcError(ValueError):
    """An error with a short message that is safe to show to the user."""


def tokenize(text: str) -> list[tuple[str, str]]:
    if len(text) > MAX_LENGTH:
        raise CalcError("Expression too long")
    text = _GROUPING.sub("", text.translate(_CHARS)).rstrip()
    tokens, position = [], 0
    while position < len(text):
        match = _TOKEN.match(text, position)
        if not match:
            raise CalcError("Invalid character")
        kind = match.lastgroup
        tokens.append((kind, match.group(kind)))
        position = match.end()
    return tokens


class _Parser:
    """Recursive descent. Every value travels with an 'is a bare percent' flag."""

    def __init__(self, tokens, ans: Decimal, degrees: bool):
        self.tokens = tokens
        self.index = 0
        self.depth = 0
        self.ans = ans
        self.degrees = degrees

    def peek(self) -> str | None:
        return self.tokens[self.index][1] if self.index < len(self.tokens) else None

    def take(self) -> tuple[str, str]:
        if self.index >= len(self.tokens):
            raise CalcError("Incomplete expression")
        self.index += 1
        return self.tokens[self.index - 1]

    def expression(self) -> Decimal:
        value, _ = self.term()
        while self.peek() in ("+", "-"):
            sign = 1 if self.take()[1] == "+" else -1
            right, percent = self.term()
            if percent:  # 200 + 10% means 10% of 200
                right = value * right
            value = value + sign * right
        return value

    def term(self) -> tuple[Decimal, bool]:
        value, percent = self.unary()
        while True:
            token = self.peek()
            if token in ("*", "/", "mod"):
                self.take()
                right, _ = self.unary()
                if token == "*":
                    value = value * right
                elif right == 0:
                    raise CalcError("Cannot divide by zero")
                elif token == "/":
                    value = value / right
                else:
                    value = value % right
            elif token is not None and (token in ("(", "√") or self.tokens[self.index][0] == "name"):
                value = value * self.unary()[0]  # implicit: 2pi, 3(4+1)
            else:
                return value, percent
            percent = False

    def unary(self) -> tuple[Decimal, bool]:
        self.depth += 1
        if self.depth > MAX_DEPTH:
            raise CalcError("Expression too deeply nested")
        if self.peek() in ("+", "-"):
            sign = self.take()[1]
            value, percent = self.unary()
            result = (-value if sign == "-" else value), percent
        else:
            result = self.power()
        self.depth -= 1
        return result

    def power(self) -> tuple[Decimal, bool]:
        value, percent = self.postfix()
        if self.peek() != "^":
            return value, percent
        self.take()
        exponent, _ = self.unary()  # right associative, allows 2^-3
        if value == 0 and exponent == 0:
            return Decimal(1), False
        if value == 0 and exponent < 0:
            raise CalcError("Cannot divide by zero")
        return value ** exponent, False

    def postfix(self) -> tuple[Decimal, bool]:
        value, percent = self.atom(), False
        while self.peek() in ("!", "%"):
            if self.take()[1] == "!":
                value, percent = _factorial(value), False
            else:
                value, percent = value / 100, True
        return value, percent

    def atom(self) -> Decimal:
        kind, token = self.take()
        if kind == "num":
            return +Decimal(token)
        if token == "(":
            return self.group()
        if token == "√":
            return _apply("sqrt", self.unary()[0], self.degrees)
        if token in ("pi", "π"):
            return PI
        if token == "e":
            return E
        if token == "ans":
            return self.ans
        if token in FUNCTIONS:
            if self.take()[1] != "(":
                raise CalcError(f"Use {token}(...)")
            return _apply(token, self.group(), self.degrees)
        if kind == "name":
            raise CalcError(f"Unknown name: {token}")
        raise CalcError("Syntax error")

    def group(self) -> Decimal:
        value = self.expression()
        if self.peek() is not None and self.take()[1] != ")":
            raise CalcError("Syntax error")
        return value  # a missing ")" at the very end is forgiven


def _factorial(value: Decimal) -> Decimal:
    if value < 0 or value != value.to_integral_value():
        raise CalcError("Factorial needs a whole number >= 0")
    if value > MAX_FACTORIAL:
        raise CalcError(f"Factorial limit is {MAX_FACTORIAL}")
    return +Decimal(math.factorial(int(value)))


def _apply(name: str, x: Decimal, degrees: bool) -> Decimal:
    if name == "abs":
        return abs(x)
    if name == "sqrt":
        if x < 0:
            raise CalcError("Square root of a negative number")
        return x.sqrt()
    if name in ("ln", "log"):
        if x <= 0:
            raise CalcError("Logarithm needs a positive number")
        return x.ln() if name == "ln" else x.log10()

    if name in ("sin", "cos", "tan"):
        if degrees:
            x = x % 360  # exact reduction before going to float
            if name == "tan" and abs(x) % 180 == 90:
                raise CalcError("tan is undefined here")
        angle = math.radians(float(x)) if degrees else float(x)
        result = getattr(math, name)(angle)
        if abs(result) < 1e-15 and abs(angle) > 1e-9:
            result = 0.0
    else:
        if name != "atan" and abs(x) > 1:
            raise CalcError(f"{name} needs a value from -1 to 1")
        result = getattr(math, name)(float(x))
        if degrees:
            result = math.degrees(result)
    return Decimal(format(result, ".15g"))


def evaluate(text: str, ans: Decimal = Decimal(0), degrees: bool = True) -> Decimal:
    tokens = tokenize(text)
    if not tokens:
        raise CalcError("Empty expression")
    try:
        with localcontext(_CONTEXT):
            parser = _Parser(tokens, ans, degrees)
            value = parser.expression()
            if parser.peek() is not None:
                raise CalcError("Syntax error")
            return +value
    except Overflow:
        raise CalcError("Number too large") from None
    except DivisionByZero:
        raise CalcError("Cannot divide by zero") from None
    except (InvalidOperation, OverflowError, ValueError) as error:
        if isinstance(error, CalcError):
            raise
        raise CalcError("Math error") from None


def format_result(value: Decimal) -> str:
    with localcontext(_CONTEXT) as context:
        context.prec = 28
        value = +value
        if value == 0:
            return "0"
        if value == value.to_integral_value() and value.adjusted() < 30:
            return format(value.to_integral_value(), "f")
        context.prec = 16
        value = (+value).normalize()
        if -10 <= value.adjusted() < 16:
            return format(value, "f")
        return format(value, "E")
