"""Chart formulas: a small, side-effect-free expression language.

Used by the custom chart builder (feature `G`). This module is the REFERENCE
implementation: `tests/test_charts_formula.py` pins its semantics and
`tests/test_charts_js_parity.py` runs the JavaScript port against it, so the
browser evaluator cannot drift from what is tested here.

Language:
    expr    := term (('+' | '-') term)*
    term    := unary (('*' | '/') unary)*
    unary   := '-' unary | power
    power   := atom ('^' unary)?            # right-associative
    atom    := NUMBER | FIELD | FUNC '(' args ')' | '(' expr ')'

Fields:   open, high, low, close, volume  (index-aligned series; null = missing)
Functions: sma(x, n), ema(x, n), rsi(x, n), stddev(x, n),
           bb_upper(x, n, k), bb_lower(x, n, k),   # n integer literal, k number literal
           abs(x), log(x), sqrt(x), min(a, b), max(a, b)

Semantics (all series are index-aligned; any null operand yields null):
- division / modulo by zero yields null, never inf or an exception (modulo is
  not part of the language: Python and JavaScript define it differently);
- window functions yield null until the full window exists and whenever the
  window contains a null (missing data is never treated as zero);
- ema seeds at index n-1 with the SMA of the first n values, then recurses;
  a null breaks the chain until a new seed is impossible (no silent restart);
- rsi is Wilder-smoothed: first averages over the first n changes at index n;
  a missing change leaves rsi null for that bar and the averages unchanged;
  when the average loss is 0 the value is 100.0;
- stddev is the population standard deviation over the window.

No eval, no attribute access, no indexing, no assignment: parsing produces a
fixed-shape tuple AST and evaluation only ever reads the provided fields.
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping, Sequence

Number = float | int
Series = list[Number | None]

#: Fields a formula may reference (one series each). Uppercase like the AST.
FIELDS: frozenset[str] = frozenset({"OPEN", "HIGH", "LOW", "CLOSE", "VOLUME"})

#: Example formulas shipped with the builder page (must all parse; gated text).
EXAMPLE_FORMULAS: tuple[str, ...] = (
    "SMA(close, 20)",
    "EMA(close, 50)",
    "BB_UPPER(close, 20, 2) - BB_LOWER(close, 20, 2)",
    "RSI(close, 14)",
    "STDDEV(close, 20) / SMA(close, 20) * 100",
)


class FormulaError(ValueError):
    """A formula that cannot be parsed or evaluated. Message is user-facing."""


# -- tokenizer ----------------------------------------------------------------------------

_TOKEN_RE = re.compile(
    r"(?P<num>\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)"
    r"|(?P<ident>[A-Za-z_][A-Za-z0-9_]*)"
    r"|(?P<op>[+\-*/%^(),])"
    r"|(?P<ws>\s+)"
)


def _tokenize(source: str) -> list[tuple[str, str, int]]:
    tokens: list[tuple[str, str, int]] = []
    pos = 0
    while pos < len(source):
        m = _TOKEN_RE.match(source, pos)
        if not m:
            raise FormulaError(f"unexpected character {source[pos]!r} at position {pos}")
        pos = m.end()
        if m.lastgroup == "ws":
            continue
        assert m.lastgroup is not None
        tokens.append((m.lastgroup, m.group(), m.start()))
    return tokens


# -- parser -------------------------------------------------------------------------------

# AST node shapes (tuples keep this JSON-friendly and trivially portable):
#   ("num", value) | ("field", name) | ("neg", node) |
#   ("bin", op, left, right) | ("func", name, args)

_AST = tuple  # documentary alias


def parse(source: str) -> tuple:
    """Parse a formula into a tuple AST. Raises FormulaError."""
    if not source or not source.strip():
        raise FormulaError("empty formula")
    tokens = _tokenize(source)
    pos = 0

    def peek() -> tuple[str, str, int] | None:
        return tokens[pos] if pos < len(tokens) else None

    def take() -> tuple[str, str, int]:
        nonlocal pos
        if pos >= len(tokens):
            raise FormulaError("unexpected end of formula")
        tok = tokens[pos]
        pos += 1
        return tok

    def expect(value: str) -> None:
        tok = take()
        if tok[1] != value:
            raise FormulaError(f"expected {value!r} but found {tok[1]!r} at position {tok[2]}")

    def parse_expr() -> tuple:
        node = parse_term()
        while peek() and peek()[1] in ("+", "-"):  # type: ignore[union-attr]
            op = take()[1]
            node = ("bin", op, node, parse_term())
        return node

    def parse_term() -> tuple:
        node = parse_unary()
        while peek() and peek()[1] in ("*", "/"):  # type: ignore[union-attr]
            op = take()[1]
            node = ("bin", op, node, parse_unary())
        return node

    def parse_unary() -> tuple:
        if peek() and peek()[1] == "-":  # type: ignore[union-attr]
            take()
            return ("neg", parse_unary())
        return parse_power()

    def parse_power() -> tuple:
        node = parse_atom()
        if peek() and peek()[1] == "^":  # type: ignore[union-attr]
            take()
            node = ("bin", "^", node, parse_unary())  # right-associative
        return node

    def parse_atom() -> tuple:
        tok = take()
        kind, text, at = tok
        if kind == "num":
            return ("num", float(text))
        if kind == "ident":
            upper = text.upper()
            if peek() and peek()[1] == "(":  # type: ignore[union-attr]
                take()
                args: list[tuple] = []
                if peek() and peek()[1] == ")":  # type: ignore[union-attr]
                    take()
                else:
                    args.append(parse_expr())
                    while peek() and peek()[1] == ",":  # type: ignore[union-attr]
                        take()
                        args.append(parse_expr())
                    expect(")")
                return _make_call(upper, args, at)
            if upper in FIELDS:
                return ("field", upper)
            raise FormulaError(f"unknown name {text!r} at position {at}: use a field ({', '.join(sorted(FIELDS))}) or a function")
        if text == "(":
            node = parse_expr()
            expect(")")
            return node
        raise FormulaError(f"unexpected {text!r} at position {at}")

    ast = parse_expr()
    if pos < len(tokens):
        tok = tokens[pos]
        raise FormulaError(f"unexpected {tok[1]!r} at position {tok[2]}")
    return ast


def _make_call(name: str, args: list[tuple], at: int) -> tuple:
    from tremor.charts.formula_eval import FUNCTIONS  # local import: registry lives with impls

    sig = FUNCTIONS.get(name)
    if sig is None:
        raise FormulaError(f"unknown function {name!r} at position {at}")
    if len(args) != sig.arity:
        raise FormulaError(f"{name}() takes {sig.arity} argument(s), got {len(args)}")
    # Window/shape parameters must be literals so a formula cannot reshape itself.
    for idx in sig.int_args:
        node = args[idx]
        if node[0] != "num" or not float(node[1]).is_integer():
            raise FormulaError(f"{name}() argument {idx + 1} must be an integer literal")
        if node[1] < sig.min_value.get(idx, 1.0):
            raise FormulaError(f"{name}() argument {idx + 1} must be >= {sig.min_value.get(idx, 1.0):g}")
    for idx in sig.float_args:
        node = args[idx]
        if node[0] != "num":
            raise FormulaError(f"{name}() argument {idx + 1} must be a number literal")
        if node[1] < sig.min_value.get(idx, 0.0):
            raise FormulaError(f"{name}() argument {idx + 1} must be >= {sig.min_value.get(idx, 0.0):g}")
    return ("func", name, tuple(args))


def parse_all(formulas: Sequence[str]) -> list[tuple]:
    return [parse(f) for f in formulas]


# -- evaluation ---------------------------------------------------------------------------

def _broadcast(value: Number | None, n: int) -> Series:
    return [value] * n


def _field_refs(ast: tuple) -> list[str]:
    if ast[0] == "field":
        return [ast[1].lower()]
    out: list[str] = []
    for child in _children(ast):
        out.extend(_field_refs(child))
    return out


def _series_len(ast: tuple, fields: Mapping[str, Series]) -> int:
    """Length comes from the first data field referenced in the tree;
    constant subexpressions are broadcast to it during evaluation."""
    refs = _field_refs(ast)
    if not refs:
        raise FormulaError("formula references no data field")
    for name in refs:
        values = fields.get(name)
        if values is None:
            raise FormulaError(f"no data for field {name!r}")
        return len(values)
    raise FormulaError("formula references no data field")  # pragma: no cover


def _children(ast: tuple) -> list[tuple]:
    if ast[0] == "bin":
        return [ast[2], ast[3]]
    if ast[0] == "neg":
        return [ast[1]]
    if ast[0] == "func":
        return list(ast[2])
    return []


def evaluate(ast: tuple, fields: Mapping[str, Series]) -> Series:
    """Evaluate a parsed formula against index-aligned series."""
    length = _series_len(ast, fields)
    if length == 0:
        raise FormulaError("no data to draw")
    return _eval(ast, fields, length)


def _eval(ast: tuple, fields: Mapping[str, Series], n: int) -> Series:
    kind = ast[0]
    if kind == "num":
        return _broadcast(ast[1], n)
    if kind == "field":
        values = fields.get(ast[1].lower())
        if values is None:
            raise FormulaError(f"no data for field {ast[1]!r}")
        if len(values) != n:
            raise FormulaError(f"field {ast[1]!r} has {len(values)} bars, expected {n}")
        return list(values)
    if kind == "neg":
        return [None if v is None else -v for v in _eval(ast[1], fields, n)]
    if kind == "bin":
        op, left, right = ast[1], _eval(ast[2], fields, n), _eval(ast[3], fields, n)
        return _binop(op, left, right)
    if kind == "func":
        from tremor.charts.formula_eval import FUNCTIONS

        name = ast[1]
        args = [_eval(a, fields, n) for a in ast[2]]
        return FUNCTIONS[name].impl(args, n)
    raise FormulaError(f"cannot evaluate node {kind!r}")


def _binop(op: str, left: Series, right: Series) -> Series:
    out: Series = []
    for a, b in zip(left, right):
        if a is None or b is None:
            out.append(None)
            continue
        try:
            if op == "+":
                out.append(a + b)
            elif op == "-":
                out.append(a - b)
            elif op == "*":
                out.append(a * b)
            elif op == "/":
                out.append(a / b if b != 0 else None)
            elif op == "^":
                out.append(float(math.pow(a, b)))
            else:  # pragma: no cover - parser cannot produce another op
                raise FormulaError(f"unknown operator {op!r}")
        except (OverflowError, ValueError, ZeroDivisionError):
            out.append(None)
    return out


__all__ = ["EXAMPLE_FORMULAS", "FIELDS", "FormulaError", "evaluate", "parse", "parse_all"]
