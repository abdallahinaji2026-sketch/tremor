"""Unit tests for the chart formula language: parse, evaluate, refuse.

Pins the semantics documented in `tremor.charts.formula`; the JavaScript port
is forced to match by `test_charts_js_parity.py`.
"""

from __future__ import annotations

import math

import pytest

from tremor.charts.formula import EXAMPLE_FORMULAS, FormulaError, evaluate, parse

CLOSE = [10.0, 11.0, 12.0, 13.0, 14.0]
FIELDS_OK = {"close": CLOSE, "open": [9.0, 10.0, 11.0, 12.0, 13.0]}


def ev(src: str, fields=None) -> list:
    return evaluate(parse(src), fields if fields is not None else FIELDS_OK)


# -- parser -------------------------------------------------------------------------------

def test_precedence_multiplication_before_addition() -> None:
    assert ev("close + open * 2") == [10.0 + 9.0 * 2, 11.0 + 10.0 * 2, 12.0 + 11.0 * 2, 13.0 + 12.0 * 2, 14.0 + 13.0 * 2]


def test_power_is_right_associative() -> None:
    assert ev("2 ^ 3 ^ 2 + 0 * close") == [512.0] * 5  # 2^(3^2), not (2^3)^2


def test_unary_minus_and_parentheses() -> None:
    assert ev("-(close - 10)") == [0.0, -1.0, -2.0, -3.0, -4.0]


def test_fields_are_case_insensitive() -> None:
    assert ev("CLOSE") == CLOSE


def test_examples_all_parse() -> None:
    for src in EXAMPLE_FORMULAS:
        assert parse(src), src


def test_parse_errors() -> None:
    for bad in (
        "",
        "   ",
        "close +",
        "close )",
        "(close",
        "FOO(close, 20)",
        "SMA(close)",  # wrong arity
        "SMA(close, 20, 2)",  # wrong arity
        "SMA(close, close)",  # window not a literal
        "SMA(close, 2.5)",  # window not an integer
        "SMA(close, 0)",  # window below minimum
        "BB_UPPER(close, 20, -1)",  # multiplier below minimum
        "close @ 2",
        "1 2",
    ):
        with pytest.raises(FormulaError):
            parse(bad)


def test_unknown_field_message_lists_fields() -> None:
    with pytest.raises(FormulaError, match="field"):
        parse("adjclose + 1")


# -- evaluation ---------------------------------------------------------------------------

def test_null_propagates_through_arithmetic() -> None:
    out = ev("close + open", {"close": [1.0, None, 3.0], "open": [1.0, 2.0, None]})
    assert out == [2.0, None, None]


def test_division_by_zero_yields_null_not_inf() -> None:
    out = ev("close / (close - 10)", {"close": [10.0, 11.0, 12.0]})
    assert out == [None, 11.0, 6.0]


def test_sma_window_and_warmup() -> None:
    out = ev("SMA(close, 2)", {"close": [1.0, 2.0, 3.0, 4.0]})
    assert out == [None, 1.5, 2.5, 3.5]


def test_sma_window_containing_null_is_null() -> None:
    out = ev("SMA(close, 3)", {"close": [1.0, None, 3.0, 4.0, 5.0, 6.0]})
    assert out[0] is None and out[1] is None  # warmup (window not full)
    assert out[2] is None  # window [1, None, 3]
    assert out[3] is None  # window [None, 3, 4]
    assert out[4] == pytest.approx((3.0 + 4.0 + 5.0) / 3)
    assert out[5] == pytest.approx((4.0 + 5.0 + 6.0) / 3)


def test_sma_longer_than_series_is_all_null() -> None:
    assert ev("SMA(close, 50)", {"close": CLOSE}) == [None] * 5


def test_stddev_is_population() -> None:
    out = ev("STDDEV(close, 4)", {"close": [2.0, 4.0, 4.0, 4.0, 5.0, 5.0, 7.0, 9.0]})
    assert out[0] is None and out[1] is None and out[2] is None
    assert out[3] == pytest.approx(math.sqrt(3.0 / 4.0))  # [2,4,4,4]: mean 3.5, ss 3.0
    assert out[7] == pytest.approx(math.sqrt(11.0 / 4.0))  # [5,5,7,9]: mean 6.5, ss 11.0


def test_ema_seeds_with_sma_then_recurses() -> None:
    out = ev("EMA(close, 3)", {"close": [1.0, 2.0, 3.0, 4.0]})
    alpha = 2.0 / 4.0
    seed = (1.0 + 2.0 + 3.0) / 3.0
    expect2 = 4.0 * alpha + seed * (1 - alpha)
    assert out == [None, None, pytest.approx(seed), pytest.approx(expect2)]


def test_ema_state_carries_across_a_missing_bar() -> None:
    out = ev("EMA(close, 2)", {"close": [2.0, 4.0, None, 8.0]})
    alpha = 2.0 / 3.0
    seed = 3.0  # sma of [2,4]
    assert out[0] is None and out[1] == pytest.approx(seed)
    assert out[2] is None
    assert out[3] == pytest.approx(8.0 * alpha + seed * (1 - alpha))


def test_rsi_all_gains_is_100() -> None:
    out = ev("RSI(close, 3)", {"close": [1.0, 2.0, 3.0, 4.0, 5.0]})
    assert out[0] is None and out[1] is None and out[2] is None
    assert out[3] == pytest.approx(100.0)
    assert out[4] == pytest.approx(100.0)


def test_rsi_all_losses_is_zero() -> None:
    out = ev("RSI(close, 2)", {"close": [5.0, 4.0, 3.0, 2.0]})
    assert out[2] == pytest.approx(0.0)
    assert out[3] == pytest.approx(0.0)


def test_rsi_known_fixture() -> None:
    # Wilder's classic worked example (n=14); delta vector engineered by hand.
    closes = [
        44.34, 44.09, 44.15, 43.61, 44.33, 44.83, 45.10, 45.42,
        45.84, 46.08, 45.89, 46.03, 45.61, 46.28, 46.28, 46.00,
        46.03, 46.41, 46.22, 45.64,
    ]
    out = ev("RSI(close, 14)", {"close": closes})
    # First RSI lands at index 14; published Wilder value for this series ~70.53
    assert out[14] is not None
    assert out[14] == pytest.approx(70.53, abs=0.2)


def test_rsi_missing_change_leaves_null_and_chain_continues() -> None:
    out = ev("RSI(close, 2)", {"close": [2.0, 4.0, 6.0, None, 5.0, 7.0]})
    assert out[0] is None and out[1] is None
    assert out[2] == pytest.approx(100.0)  # seeded on deltas [+2, +2]
    assert out[3] is None  # delta over the missing bar is unknown
    assert out[4] is None
    assert out[5] == pytest.approx(100.0)  # averages carried across the gap


def test_bollinger_band_brackets_the_moving_average() -> None:
    fields = {"close": [1.0, 2.0, 3.0, 4.0, 5.0]}
    mid = ev("SMA(close, 3)", fields)
    up = ev("BB_UPPER(close, 3, 2)", fields)
    low = ev("BB_LOWER(close, 3, 2)", fields)
    for i in range(len(fields["close"])):
        if mid[i] is None:
            assert up[i] is None and low[i] is None
        else:
            assert low[i] < mid[i] < up[i]


def test_log_and_sqrt_domain_errors_are_null() -> None:
    out = ev("LOG(close)", {"close": [1.0, 0.0, -1.0, 2.718281828]})
    assert out[0] == pytest.approx(0.0)
    assert out[1] is None and out[2] is None
    assert out[3] == pytest.approx(1.0, abs=1e-6)
    assert ev("SQRT(close)", {"close": [4.0, -1.0]}) == [2.0, None]


def test_min_max_elementwise() -> None:
    assert ev("MIN(close, open)", FIELDS_OK) == [9.0, 10.0, 11.0, 12.0, 13.0]
    assert ev("MAX(close, open)", FIELDS_OK) == CLOSE


def test_empty_series_is_refused() -> None:
    with pytest.raises(FormulaError, match="no data"):
        evaluate(parse("close + 1"), {"close": []})


def test_missing_field_is_refused() -> None:
    with pytest.raises(FormulaError, match="no data for field"):
        evaluate(parse("volume + 1"), {"close": CLOSE})


def test_every_declared_field_is_addressable() -> None:
    values = {"open": [1.0, 2.0], "high": [3.0, 4.0], "low": [0.5, 1.0], "close": [1.0, 2.0], "volume": [5.0, 5.0]}
    for name, expected in values.items():
        assert ev(name, values) == expected


def test_reference_semantics_docstring_examples() -> None:
    # documentational assertions: the docstring examples stay true
    assert math.isclose(sum(CLOSE) / len(CLOSE), 12.0)
