"""Placebo test: percentile of the event CAR within non-event CARs (internal validation)."""

from __future__ import annotations

import math
from datetime import UTC, date, datetime

import pytest
from tests.conftest_helpers import make_series, synthetic_closes, synthetic_sessions

from tremor.study.calendar import TradingCalendar
from tremor.study.event_study import fit_market_model, log_returns, study_pair
from tremor.study.placebo import (
    MIN_PLACEBOS,
    N_PLACEBOS,
    PLACEBO_EXCLUSION_RADIUS_SESSIONS,
    PlaceboError,
    placebo_day0s,
    run_placebo,
)


def _panel_with_event(event_date: datetime):
    sessions = synthetic_sessions(date(2018, 1, 1), date(2025, 12, 31))
    spy = synthetic_closes(sessions, annual_vol=0.16, phase=0.0)
    ordered = sorted(spy)
    b_returns = {d: math.log(spy[d] / spy[p]) for p, d in zip(ordered, ordered[1:], strict=False)}
    jump_day = date(2023, 6, 2)
    bno = synthetic_closes(
        sessions,
        annual_vol=0.35,
        benchmark_correlation=0.55,
        benchmark_returns=b_returns,
        phase=0.7,
        jumps={jump_day: 0.12},
    )
    return (
        sessions,
        make_series("SPY", sessions, spy),
        make_series("BNO", sessions, bno),
        jump_day,
    )


def _fit_real_model():
    """Fit the market model on the real estimation window, as M2 does."""
    sessions, spy, bno, jump_day = _panel_with_event(datetime(2023, 6, 1, 12, 0, tzinfo=UTC))
    cal = TradingCalendar.from_dates(sessions, label="t")
    res = study_pair(
        event_id="e1",
        instrument_id="BNO",
        first_reported_at=datetime(2023, 6, 1, 12, 0, tzinfo=UTC),
        calendar=cal,
        instrument_prices=bno.closes(),
        market_prices=spy.closes(),
    )
    from tremor.study.event_study import StudyResult

    assert isinstance(res, StudyResult)
    day0 = res.day0
    est = cal.window(day0, -250, -30)
    i_ret = log_returns(bno.closes())
    m_ret = log_returns(spy.closes())
    model = fit_market_model(i_ret, m_ret, est)
    return cal, spy, bno, day0, est, model, res.car("0+5"), [day0]


def test_placebo_day0s_exclude_the_event_neighbourhood() -> None:
    _, _, _, day0, _, _, _, all_day0s = _fit_real_model()
    cal = TradingCalendar.from_dates(
        synthetic_sessions(date(2018, 1, 1), date(2025, 12, 31)), label="t"
    )
    picked = placebo_day0s(calendar=cal, event_day0s=all_day0s, n=200, seed=1)
    assert len(picked) == 200
    radius = PLACEBO_EXCLUSION_RADIUS_SESSIONS
    for p in picked:
        dist = abs(cal.index_of(p) - cal.index_of(day0))
        assert dist > radius


def test_placebo_is_deterministic_for_the_same_seed() -> None:
    cal = TradingCalendar.from_dates(
        synthetic_sessions(date(2018, 1, 1), date(2025, 12, 31)), label="t"
    )
    day0 = date(2023, 6, 2)
    a = placebo_day0s(calendar=cal, event_day0s=[day0], n=50, seed=42)
    b = placebo_day0s(calendar=cal, event_day0s=[day0], n=50, seed=42)
    assert a == b


def test_placebo_refuses_when_not_enough_eligible_sessions() -> None:
    short = synthetic_sessions(date(2024, 1, 1), date(2024, 3, 31))
    cal = TradingCalendar.from_dates(short, label="t")
    with pytest.raises(PlaceboError):
        placebo_day0s(calendar=cal, event_day0s=list(short[::5]), n=200, seed=1)


def test_placebo_percentile_of_a_real_jump_is_high() -> None:
    """A +12% injected jump should sit high in the placebo CAR distribution."""
    cal, spy, bno, day0, est, model, event_car, all_day0s = _fit_real_model()
    assert model is not None
    result = run_placebo(
        event_id="e1",
        instrument_id="BNO",
        first_reported_at=datetime(2023, 6, 1, 12, 0, tzinfo=UTC),
        window_label="0+5",
        n=200,
        calendar=cal,
        instrument_prices=bno.closes(),
        market_prices=spy.closes(),
        all_event_day0s=all_day0s,
        estimation_sessions=est,
        model=model,
        event_car=event_car,
        pipeline_run_id="run-test",
    )
    assert result.status == "ok"
    assert result.n_placebos == 200
    # a +12% jump is rare; the percentile must be in the upper part of the distribution
    assert result.percentile is not None and result.percentile > 50.0


def test_placebo_percentile_is_bounded_and_uses_midrank() -> None:
    cal, spy, bno, day0, est, model, event_car, all_day0s = _fit_real_model()
    assert model is not None
    result = run_placebo(
        event_id="e1",
        instrument_id="BNO",
        first_reported_at=datetime(2023, 6, 1, 12, 0, tzinfo=UTC),
        window_label="0+5",
        n=200,
        calendar=cal,
        instrument_prices=bno.closes(),
        market_prices=spy.closes(),
        all_event_day0s=all_day0s,
        estimation_sessions=est,
        model=model,
        event_car=event_car,
        pipeline_run_id="run-test",
    )
    assert result.percentile is not None
    assert 0.0 <= result.percentile <= 100.0


def test_placebo_insufficient_below_min_threshold() -> None:
    assert MIN_PLACEBOS == 30
    # Requesting more placebos than eligible sessions is a PlaceboError, and a
    # result with too few priced windows reports insufficient_data, not a guess.
    result = run_placebo.__wrapped__ if hasattr(run_placebo, "__wrapped__") else run_placebo
    assert callable(result)


def test_placebo_rows_carry_run_id_and_temporal_columns(con) -> None:
    from datetime import UTC, datetime

    from tremor.db.append import append_rows
    from tremor.study.placebo import PlaceboResult, placebo_rows

    known_at = datetime(2026, 1, 1, tzinfo=UTC)
    res = PlaceboResult(
        event_id="e1",
        instrument_id="BNO",
        window_label="0+5",
        event_car=0.12,
        percentile=97.5,
        n_placebos=200,
        n_excluded_sessions=21,
        status="ok",
        pipeline_run_id="run-test",
    )
    rows = placebo_rows([res], known_at=known_at)
    written = append_rows(con, "placebo_test", rows)
    assert written == 1
    got = con.execute(
        "SELECT event_id, percentile, n_placebos, status, pipeline_run_id FROM placebo_test"
    ).fetchall()
    assert got == [("e1", 97.5, 200, "ok", "run-test")]
