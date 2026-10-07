"""Function registry and implementations for the chart formula language.

Split from `tremor.charts.formula` so the parser can validate calls without
importing the numeric implementations at module load. Semantics are documented
in the `formula` module docstring; `tests/test_charts_formula.py` pins them and
`tests/test_charts_js_parity.py` forces the JavaScript port to match.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, field

from tremor.charts.formula import FormulaError, Series

#: Exponential smoothing multiplier denominator: alpha = 2 / (window + 1).
_ALPHA_DENOM = 2.0

_Impl = Callable[[list[Series], int], Series]


@dataclass(frozen=True, slots=True)
class FunctionSig:
    name: str
    arity: int
    impl: _Impl
    #: argument positions that must be integer literals (window sizes)
    int_args: tuple[int, ...] = ()
    #: argument positions that must be plain number literals (multipliers)
    float_args: tuple[int, ...] = ()
    #: minimum accepted value per literal argument index
    min_value: dict[int, float] = field(default_factory=dict)


def _rolling(values: Series, window: int, fn: Callable[[list[float]], float]) -> Series:
    out: Series = [None] * len(values)
    for i in range(window - 1, len(values)):
        chunk = values[i - window + 1 : i + 1]
        if any(v is None for v in chunk):
            continue
        out[i] = fn([float(v) for v in chunk])  # type: ignore[arg-type]
    return out


def _sma_values(chunk: list[float]) -> float:
    return sum(chunk) / len(chunk)


def _pstdev_values(chunk: list[float]) -> float:
    mean = sum(chunk) / len(chunk)
    return math.sqrt(sum((v - mean) ** 2 for v in chunk) / len(chunk))


def _window_of(constant: Series, name: str) -> int:
    raw = constant[0]
    if raw is None:  # pragma: no cover - literals broadcast as numbers
        raise FormulaError(f"{name}(): missing window size")
    return int(raw)


def _impl_sma(args: list[Series], _n: int) -> Series:
    values, window_s = args[0], args[1]
    return _rolling(values, _window_of(window_s, "SMA"), _sma_values)


def _impl_stddev(args: list[Series], _n: int) -> Series:
    values, window_s = args[0], args[1]
    return _rolling(values, _window_of(window_s, "STDDEV"), _pstdev_values)


def _impl_bb(args: list[Series], _n: int, sign: float = 1.0) -> Series:
    values, window_s, k_s = args[0], args[1], args[2]
    window = _window_of(window_s, "BB")
    raw_k = k_s[0]
    k = float(raw_k) if raw_k is not None else 0.0  # type: ignore[arg-type]
    out: Series = [None] * len(values)
    for i in range(window - 1, len(values)):
        chunk = values[i - window + 1 : i + 1]
        if any(v is None for v in chunk):
            continue
        floats = [float(v) for v in chunk]  # type: ignore[arg-type]
        out[i] = _sma_values(floats) + sign * k * _pstdev_values(floats)
    return out


def _impl_bb_upper(args: list[Series], n: int) -> Series:
    return _impl_bb(args, n, sign=1.0)


def _impl_bb_lower(args: list[Series], n: int) -> Series:
    return _impl_bb(args, n, sign=-1.0)


def _impl_ema(args: list[Series], _n: int) -> Series:
    values, window_s = args[0], args[1]
    window = _window_of(window_s, "EMA")
    out: Series = [None] * len(values)
    if window > len(values):
        return out
    state: float | None = None
    seeded_at = -1
    for s in range(window - 1, len(values)):
        chunk = values[s - window + 1 : s + 1]
        if any(v is None for v in chunk):
            continue
        state = _sma_values([float(v) for v in chunk])  # type: ignore[arg-type]
        out[s] = state
        seeded_at = s
        break
    if seeded_at < 0:
        return out
    alpha = _ALPHA_DENOM / (window + 1)
    assert state is not None
    for j in range(seeded_at + 1, len(values)):
        v = values[j]
        if v is None:
            out[j] = None  # state carries across missing bars
            continue
        state = float(v) * alpha + state * (1.0 - alpha)
        out[j] = state
    return out


def _impl_rsi(args: list[Series], _n: int) -> Series:
    values, window_s = args[0], args[1]
    window = _window_of(window_s, "RSI")
    out: Series = [None] * len(values)
    if len(values) <= window:
        return out
    deltas: list[float | None] = [None] * len(values)
    for i in range(1, len(values)):
        a, b = values[i - 1], values[i]
        deltas[i] = None if (a is None or b is None) else float(b) - float(a)

    gains = [None if d is None else max(d, 0.0) for d in deltas]
    losses = [None if d is None else max(-d, 0.0) for d in deltas]

    avg_gain: float | None = None
    avg_loss: float | None = None
    for i in range(window, len(values)):
        g, l = gains[i], losses[i]
        if g is None or l is None:
            out[i] = None  # missing change: averages unchanged
            continue
        if avg_gain is None or avg_loss is None:
            chunk_g = gains[i - window + 1 : i + 1]
            chunk_l = losses[i - window + 1 : i + 1]
            if any(v is None for v in chunk_g) or any(v is None for v in chunk_l):
                out[i] = None
                continue
            avg_gain = sum(float(v) for v in chunk_g) / window  # type: ignore[arg-type]
            avg_loss = sum(float(v) for v in chunk_l) / window  # type: ignore[arg-type]
        else:
            avg_gain = (avg_gain * (window - 1) + g) / window
            avg_loss = (avg_loss * (window - 1) + l) / window
        if avg_loss == 0.0:
            out[i] = 100.0
        else:
            rs = avg_gain / avg_loss
            out[i] = 100.0 - 100.0 / (1.0 + rs)
    return out


def _unary_math(fn: Callable[[float], float]) -> _Impl:
    def impl(args: list[Series], _n: int) -> Series:
        out: Series = []
        for v in args[0]:
            if v is None:
                out.append(None)
                continue
            try:
                out.append(fn(float(v)))
            except (ValueError, OverflowError, ZeroDivisionError):
                out.append(None)
        return out

    return impl


def _impl_min(args: list[Series], _n: int) -> Series:
    return [None if (a is None or b is None) else min(a, b) for a, b in zip(args[0], args[1])]


def _impl_max(args: list[Series], _n: int) -> Series:
    return [None if (a is None or b is None) else max(a, b) for a, b in zip(args[0], args[1])]


FUNCTIONS: dict[str, FunctionSig] = {
    s.name: s
    for s in (
        FunctionSig("SMA", 2, _impl_sma, int_args=(1,), min_value={1: 1}),
        FunctionSig("EMA", 2, _impl_ema, int_args=(1,), min_value={1: 1}),
        FunctionSig("RSI", 2, _impl_rsi, int_args=(1,), min_value={1: 1}),
        FunctionSig("STDDEV", 2, _impl_stddev, int_args=(1,), min_value={1: 1}),
        FunctionSig("BB_UPPER", 3, _impl_bb_upper, int_args=(1,), float_args=(2,), min_value={1: 1, 2: 0}),
        FunctionSig("BB_LOWER", 3, _impl_bb_lower, int_args=(1,), float_args=(2,), min_value={1: 1, 2: 0}),
        FunctionSig("ABS", 1, _unary_math(abs)),
        FunctionSig("LOG", 1, _unary_math(math.log)),
        FunctionSig("SQRT", 1, _unary_math(math.sqrt)),
        FunctionSig("MIN", 2, _impl_min),
        FunctionSig("MAX", 2, _impl_max),
    )
}

#: Reference text for the builder page's function list (gated like all labels).
FUNCTION_REFERENCE: tuple[tuple[str, str], ...] = (
    ("SMA(x, n)", "simple moving average over n bars"),
    ("EMA(x, n)", "exponential moving average, seeded with the first SMA"),
    ("RSI(x, n)", "relative strength index, Wilder smoothing, 0 to 100"),
    ("STDDEV(x, n)", "population standard deviation over n bars"),
    ("BB_UPPER(x, n, k)", "moving average plus k standard deviations"),
    ("BB_LOWER(x, n, k)", "moving average minus k standard deviations"),
    ("ABS(x)", "absolute value, bar by bar"),
    ("LOG(x)", "natural logarithm; non-positive bars stay empty"),
    ("SQRT(x)", "square root; negative bars stay empty"),
    ("MIN(a, b)", "smaller of two series, bar by bar"),
    ("MAX(a, b)", "larger of two series, bar by bar"),
)


__all__ = ["FUNCTIONS", "FUNCTION_REFERENCE", "FunctionSig"]
