"""Event study: market model, CAR, t-stats, skip rules, confounder scan."""

from __future__ import annotations

import math
from datetime import UTC, date, datetime

import pytest
from tests.conftest_helpers import make_series, synthetic_closes, synthetic_sessions

from tremor.study.calendar import TradingCalendar
from tremor.study.event_study import (
    ESTIMATION_END,
    ESTIMATION_START,
    EVENT_WINDOWS,
    MIN_ESTIMATION_OBS,
    ConfoundingScan,
    SkippedPair,
    SkipReason,
    StudyResult,
    fit_market_model,
    log_returns,
    study_pair,
)


def _panel(jump_day: date | None = None, jump_size: float = 0.10):
    sessions = synthetic_sessions(date(2018, 1, 1), date(2025, 12, 31))
    spy = synthetic_closes(sessions, annual_vol=0.16, phase=0.0)
    ordered = sorted(spy)
    b_returns = {d: math.log(spy[d] / spy[p]) for p, d in zip(ordered, ordered[1:], strict=False)}
    jumps = {jump_day: jump_size} if jump_day else None
    bno = synthetic_closes(
        sessions,
        annual_vol=0.35,
        benchmark_correlation=0.55,
        benchmark_returns=b_returns,
        phase=0.7,
        jumps=jumps,
    )
    return (
        sessions,
        make_series("SPY", sessions, spy),
        make_series("BNO", sessions, bno),
    )


# -- log returns -----------------------------------------------------------------------


def test_log_returns_are_log_of_ratio() -> None:
    days = [date(2020, 1, 1), date(2020, 1, 2)]
    out = log_returns({days[0]: 100.0, days[1]: 110.0})
    assert out[days[1]] == pytest.approx(math.log(1.10))


def test_log_returns_keyed_on_the_later_date() -> None:
    out = log_returns({date(2020, 1, 1): 100.0, date(2020, 1, 2): 101.0})
    assert date(2020, 1, 1) not in out
    assert date(2020, 1, 2) in out


def test_log_returns_ignore_non_positive_prices() -> None:
    out = log_returns({date(2020, 1, 1): 0.0, date(2020, 1, 2): 10.0})
    assert out == {}


# -- market model ----------------------------------------------------------------------


def test_market_model_recovers_a_known_beta() -> None:
    """r_i = 0.001 + 1.5 r_m, plus tiny noise. Beta must come back near 1.5."""
    sessions = synthetic_sessions(date(2020, 1, 1), date(2021, 12, 31))
    market: dict[date, float] = {}
    instrument: dict[date, float] = {}
    for i, day in enumerate(sessions[1:], start=1):
        rm = 0.01 * math.sin(i * 1.7)
        market[day] = rm
        instrument[day] = 0.001 + 1.5 * rm + 0.0001 * math.cos(i * 0.3)
    model = fit_market_model(instrument, market, sessions[1:])
    assert model is not None
    assert model.beta == pytest.approx(1.5, abs=1e-3)
    assert model.alpha == pytest.approx(0.001, abs=1e-6)
    assert model.n_obs == len(sessions) - 1


def test_market_model_returns_none_when_degenerate() -> None:
    days = synthetic_sessions(date(2020, 1, 1), date(2020, 3, 1))
    flat = {d: 0.001 for d in days}
    assert fit_market_model(flat, flat, days) is None


# -- the study -------------------------------------------------------------------------


def test_study_produces_three_windows() -> None:
    sessions, spy, bno = _panel()
    cal = TradingCalendar.from_dates(sessions, label="t")
    res = study_pair(
        event_id="e1",
        instrument_id="BNO",
        first_reported_at=datetime(2023, 6, 1, 12, 0, tzinfo=UTC),
        calendar=cal,
        instrument_prices=bno.closes(),
        market_prices=spy.closes(),
    )
    assert isinstance(res, StudyResult)
    assert [w.label for w in res.windows] == ["0+1", "0+5", "0+20"]
    for window in res.windows:
        assert window.car == pytest.approx(sum(window.per_session_ar))
        assert window.t_stat is not None


def test_car_window_lengths_are_session_counts() -> None:
    sessions, spy, bno = _panel()
    cal = TradingCalendar.from_dates(sessions, label="t")
    res = study_pair(
        event_id="e1",
        instrument_id="BNO",
        first_reported_at=datetime(2023, 6, 1, 12, 0, tzinfo=UTC),
        calendar=cal,
        instrument_prices=bno.closes(),
        market_prices=spy.closes(),
    )
    lengths = {w.label: w.n_sessions for w in res.windows}
    assert lengths == {"0+1": 2, "0+5": 6, "0+20": 21}


def test_t_stat_uses_estimation_residual_std_scaled_by_sqrt_length() -> None:
    sessions, spy, bno = _panel()
    cal = TradingCalendar.from_dates(sessions, label="t")
    res = study_pair(
        event_id="e1",
        instrument_id="BNO",
        first_reported_at=datetime(2023, 6, 1, 12, 0, tzinfo=UTC),
        calendar=cal,
        instrument_prices=bno.closes(),
        market_prices=spy.closes(),
    )
    for window in res.windows:
        expected = window.car / (res.residual_std * math.sqrt(window.n_sessions))
        assert window.t_stat == pytest.approx(expected)


def test_injected_jump_shows_up_in_the_car() -> None:
    day0 = date(2023, 6, 2)
    sessions, spy, bno = _panel(jump_day=day0, jump_size=0.12)
    cal = TradingCalendar.from_dates(sessions, label="t")
    res = study_pair(
        event_id="e1",
        instrument_id="BNO",
        first_reported_at=datetime(2023, 6, 1, 12, 0, tzinfo=UTC),
        calendar=cal,
        instrument_prices=bno.closes(),
        market_prices=spy.closes(),
    )
    assert isinstance(res, StudyResult)
    assert res.day0 == day0
    assert res.car("0+1") is not None
    assert res.car("0+1") > 0.10  # the jump survives, net of the market model


# -- skip rules: never fill, never zero -------------------------------------------------


def test_short_history_instrument_is_skipped_with_a_reason() -> None:
    """A late-listing instrument has too few estimation observations. Skip, do not pad.

    The CALENDAR is long (it comes from the full panel); only the instrument is
    short. That distinction matters: it is the instrument, not the market, that
    lacks history.
    """
    sessions = synthetic_sessions(date(2018, 1, 1), date(2025, 12, 31))
    spy = synthetic_closes(sessions, annual_vol=0.16, phase=0.0)
    late_sessions = [d for d in sessions if d >= date(2023, 9, 1)]
    late = synthetic_closes(late_sessions, annual_vol=0.35, phase=0.7)
    cal = TradingCalendar.from_dates(sessions, label="t")

    res = study_pair(
        event_id="e1",
        instrument_id="LATE",
        first_reported_at=datetime(2023, 10, 3, 12, 0, tzinfo=UTC),
        calendar=cal,
        instrument_prices=late,
        market_prices=spy,
    )
    assert isinstance(res, SkippedPair)
    assert res.reason is SkipReason.INSUFFICIENT_ESTIMATION_OBS
    assert res.n_observations is not None
    assert res.n_observations < MIN_ESTIMATION_OBS
    assert not hasattr(res, "car")


def test_calendar_shorter_than_the_estimation_window_is_its_own_skip_reason() -> None:
    """If the whole calendar cannot reach -250, that is a different, named problem."""
    sessions = synthetic_sessions(date(2023, 9, 1), date(2025, 12, 31))
    closes = synthetic_closes(sessions, annual_vol=0.35)
    cal = TradingCalendar.from_dates(sessions, label="t")
    res = study_pair(
        event_id="e1",
        instrument_id="LATE",
        first_reported_at=datetime(2023, 10, 3, 12, 0, tzinfo=UTC),
        calendar=cal,
        instrument_prices=closes,
        market_prices=closes,
    )
    assert isinstance(res, SkippedPair)
    assert res.reason is SkipReason.CALENDAR_OUT_OF_RANGE


def test_min_observation_threshold_is_120() -> None:
    assert MIN_ESTIMATION_OBS == 120


def test_missing_window_price_skips_rather_than_filling() -> None:
    sessions, spy, bno = _panel()
    prices = dict(bno.closes())
    day0 = date(2023, 6, 2)
    # Remove a price inside the +20 window: the study must refuse, not bridge.
    for offset in range(1, 21):
        prices.pop(cal_day(sessions, day0, offset), None)
    cal = TradingCalendar.from_dates(sessions, label="t")
    res = study_pair(
        event_id="e1",
        instrument_id="BNO",
        first_reported_at=datetime(2023, 6, 1, 12, 0, tzinfo=UTC),
        calendar=cal,
        instrument_prices=prices,
        market_prices=spy.closes(),
    )
    assert isinstance(res, SkippedPair)
    assert res.reason is SkipReason.INSUFFICIENT_WINDOW_SESSIONS


def cal_day(sessions: list[date], day0: date, offset: int) -> date:
    return TradingCalendar.from_dates(sessions, label="c").session_offset(day0, offset)


def test_calendar_out_of_range_is_a_skip_not_a_crash() -> None:
    sessions = synthetic_sessions(date(2018, 1, 1), date(2020, 12, 31))
    spy = synthetic_closes(sessions, annual_vol=0.16)
    cal = TradingCalendar.from_dates(sessions, label="t")
    res = study_pair(
        event_id="e1",
        instrument_id="BNO",
        first_reported_at=datetime(2024, 6, 1, tzinfo=UTC),
        calendar=cal,
        instrument_prices=spy,
        market_prices=spy,
    )
    assert isinstance(res, SkippedPair)
    assert res.reason is SkipReason.CALENDAR_OUT_OF_RANGE


def test_estimation_window_offsets_are_fixed() -> None:
    assert (ESTIMATION_START, ESTIMATION_END) == (-250, -30)
    assert [w[0] for w in EVENT_WINDOWS] == ["0+1", "0+5", "0+20"]


# -- confounder scan ----------------------------------------------------------------------


def test_confounder_scan_uses_sessions_not_days() -> None:
    """A Fri event and the following Mon event are 1 SESSION apart: confounded."""
    sessions = synthetic_sessions(date(2019, 5, 1), date(2019, 6, 30))
    cal = TradingCalendar.from_dates(sessions, label="t")
    fri = date(2019, 5, 10)
    mon = date(2019, 5, 13)
    assert (mon - fri).days == 3
    scan = ConfoundingScan(calendar=cal, event_day0=fri, neighbours=(("other", mon),))
    assert scan.is_confounded(fri)
    assert scan.conflicting()[0][2] == 1  # one session apart
    assert "other" in (scan.note(fri) or "")


def test_confounder_scan_ignores_distant_events() -> None:
    sessions = synthetic_sessions(date(2019, 5, 1), date(2019, 6, 30))
    cal = TradingCalendar.from_dates(sessions, label="t")
    scan = ConfoundingScan(
        calendar=cal,
        event_day0=date(2019, 5, 14),
        neighbours=(("far", date(2019, 5, 24)),),  # 6 sessions away
    )
    assert not scan.is_confounded(date(2019, 5, 14))
    assert scan.note(date(2019, 5, 14)) is None


def test_confounder_scan_never_flags_itself() -> None:
    sessions = synthetic_sessions(date(2019, 5, 1), date(2019, 6, 30))
    cal = TradingCalendar.from_dates(sessions, label="t")
    scan = ConfoundingScan(
        calendar=cal,
        event_day0=date(2019, 5, 14),
        neighbours=(("self", date(2019, 5, 14)),),
    )
    assert not scan.is_confounded(date(2019, 5, 14))


def test_study_marks_result_confounded() -> None:
    sessions, spy, bno = _panel()
    cal = TradingCalendar.from_dates(sessions, label="t")
    day0 = cal.first_session_after(datetime(2023, 6, 1, 12, 0, tzinfo=UTC))
    scan = ConfoundingScan(
        calendar=cal,
        event_day0=day0,
        neighbours=(("nearby", cal.session_offset(day0, 1)),),
    )
    res = study_pair(
        event_id="e1",
        instrument_id="BNO",
        first_reported_at=datetime(2023, 6, 1, 12, 0, tzinfo=UTC),
        calendar=cal,
        instrument_prices=bno.closes(),
        market_prices=spy.closes(),
        confounding=scan,
    )
    assert isinstance(res, StudyResult)
    assert res.confounded is True
    assert "nearby" in (res.confound_notes or "")
