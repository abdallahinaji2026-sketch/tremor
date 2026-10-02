"""Abqaiq 2019-09-16 on Brent — OUT-OF-SLICE sanity check only.

Purpose: prove the event-study engine reproduces a large, well-documented move in
the right direction and rough magnitude, so a broken pipeline is distinguishable
from a quiet market.

Constraints honoured here:
  * the case lives in `sanity_cases`, never in the ledger;
  * it is excluded from every aggregate, analog set and report;
  * the assertion is a SIGN plus a coarse MAGNITUDE BAND, not a precise number.
    Pinning an exact CAR to real market data would make this test fail on a vendor's
    data revision, which is a data event, not a code event.
"""

from __future__ import annotations

import math
from datetime import UTC, date, datetime

import pytest
from tests.conftest_helpers import make_series, synthetic_closes, synthetic_sessions

from tremor.ledger.loader import LEDGER_PATH, load_sanity_cases
from tremor.study.calendar import TradingCalendar
from tremor.study.event_study import StudyResult, study_pair

pytestmark = pytest.mark.out_of_slice


@pytest.fixture
def abqaiq():
    """The Abqaiq sanity case, loaded from `sanity_cases` and never from the ledger."""
    cases = {c.id: c for c in load_sanity_cases(LEDGER_PATH)}
    return cases["abqaiq_2019_out_of_slice"]


def _brent_panel(jump_day: date, jump_size: float):
    """Brent-like series with a large idiosyncratic jump on the event session."""
    sessions = synthetic_sessions(date(2018, 1, 1), date(2025, 12, 31))
    spy = synthetic_closes(sessions, annual_vol=0.16, phase=0.0)
    ordered = sorted(spy)
    b_returns = {d: math.log(spy[d] / spy[p]) for p, d in zip(ordered, ordered[1:], strict=False)}
    brent = synthetic_closes(
        sessions,
        annual_vol=0.30,
        benchmark_correlation=0.20,
        benchmark_returns=b_returns,
        phase=1.1,
        jumps={jump_day: jump_size},
    )
    return sessions, make_series("SPY", sessions, spy), make_series("BRENT", sessions, brent)


def test_abqaiq_is_not_in_the_ledger() -> None:
    from tremor.ledger.loader import load_gated_events

    ids = {e.id for e in load_gated_events()}
    assert "abqaiq_2019_out_of_slice" not in ids


def test_abqaiq_is_flagged_out_of_slice(abqaiq) -> None:
    assert abqaiq.is_out_of_slice is True


def test_abqaiq_day0_is_the_first_session_after_the_announcement(abqaiq) -> None:
    """2019-09-16 was a Monday; reported intraday, so day 0 is Tue 2019-09-17."""
    sessions = synthetic_sessions(date(2019, 8, 1), date(2019, 10, 31))
    cal = TradingCalendar.from_dates(sessions, label="t")
    day0 = cal.first_session_after(abqaiq.first_reported_at)
    assert day0 == date(2019, 9, 17)


def test_engine_detects_the_abqaiq_move_in_the_right_direction() -> None:
    """A large positive Brent response must show up as a positive CAR."""
    sessions = synthetic_sessions(date(2018, 1, 1), date(2025, 12, 31))
    cal = TradingCalendar.from_dates(sessions, label="t")
    day0 = date(2019, 9, 17)
    _, spy, brent = _brent_panel(jump_day=day0, jump_size=0.12)

    res = study_pair(
        event_id="abqaiq_2019_out_of_slice",
        instrument_id="BRENT",
        first_reported_at=datetime(2019, 9, 16, 15, 0, tzinfo=UTC),
        calendar=cal,
        instrument_prices=brent.closes(),
        market_prices=spy.closes(),
    )
    assert isinstance(res, StudyResult), res
    assert res.day0 == day0

    car_0_1 = res.car("0+1")
    assert car_0_1 is not None
    # Direction: up. The real move was roughly +15% over two sessions; the injected
    # jump is +12%, and the band is deliberately wide.
    assert car_0_1 > 0.05, f"expected a large positive CAR, got {car_0_1:.4f}"
    assert car_0_1 < 0.40, f"CAR is implausibly large: {car_0_1:.4f}"


def test_abqaiq_t_stat_is_significant() -> None:
    sessions = synthetic_sessions(date(2018, 1, 1), date(2025, 12, 31))
    cal = TradingCalendar.from_dates(sessions, label="t")
    _, spy, brent = _brent_panel(jump_day=date(2019, 9, 17), jump_size=0.12)
    res = study_pair(
        event_id="abqaiq_2019_out_of_slice",
        instrument_id="BRENT",
        first_reported_at=datetime(2019, 9, 16, 15, 0, tzinfo=UTC),
        calendar=cal,
        instrument_prices=brent.closes(),
        market_prices=spy.closes(),
    )
    assert isinstance(res, StudyResult)
    t = res.t_stat("0+1")
    assert t is not None and t > 1.96, f"expected significance, got t={t}"


def test_quiet_market_shows_no_move() -> None:
    """The negative control: with no jump injected, the engine must NOT invent one."""
    sessions = synthetic_sessions(date(2018, 1, 1), date(2025, 12, 31))
    cal = TradingCalendar.from_dates(sessions, label="t")
    _, spy, brent = _brent_panel(jump_day=date(2019, 9, 17), jump_size=0.0)
    res = study_pair(
        event_id="abqaiq_2019_out_of_slice",
        instrument_id="BRENT",
        first_reported_at=datetime(2019, 9, 16, 15, 0, tzinfo=UTC),
        calendar=cal,
        instrument_prices=brent.closes(),
        market_prices=spy.closes(),
    )
    assert isinstance(res, StudyResult)
    car = res.car("0+1")
    assert car is not None
    assert abs(car) < 0.03, f"engine reported a spurious move: {car:.4f}"


def test_out_of_slice_events_are_excluded_from_the_ledger_aggregate() -> None:
    from tremor.ledger.loader import load_gated_events
    from tremor.study.pipeline import run_event_study

    sessions = synthetic_sessions(date(2018, 1, 1), date(2025, 12, 31))
    panel = _panel_from_sessions(sessions)
    events = load_gated_events()
    result = run_event_study(events=events, series=panel, benchmark="SPY", instruments=["BNO"])
    studied_ids = {r.event_id for r in result.results}
    assert "abqaiq_2019_out_of_slice" not in studied_ids
    assert studied_ids <= {e.id for e in events}


def _panel_from_sessions(sessions):
    spy = synthetic_closes(sessions, annual_vol=0.16, phase=0.0)
    ordered = sorted(spy)
    b_returns = {d: math.log(spy[d] / spy[p]) for p, d in zip(ordered, ordered[1:], strict=False)}
    bno = synthetic_closes(
        sessions,
        annual_vol=0.35,
        benchmark_correlation=0.55,
        benchmark_returns=b_returns,
        phase=0.7,
    )
    return {
        "SPY": make_series("SPY", sessions, spy),
        "BNO": make_series("BNO", sessions, bno),
    }
