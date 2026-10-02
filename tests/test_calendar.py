"""Trading calendar tests: day 0 must be a real session, never weekday arithmetic."""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest
from tests.conftest_helpers import synthetic_sessions

from tremor.study.calendar import CalendarError, TradingCalendar


def test_first_session_after_skips_a_weekend() -> None:
    cal = TradingCalendar.from_dates(synthetic_sessions(date(2019, 5, 1), date(2019, 6, 30)))
    # Friday 2019-05-10 reported intraday -> Monday 2019-05-13
    got = cal.first_session_after(datetime(2019, 5, 10, 14, 0, tzinfo=UTC))
    assert got == date(2019, 5, 13)


def test_first_session_after_skips_a_holiday() -> None:
    cal = TradingCalendar.from_dates(synthetic_sessions(date(2019, 11, 20), date(2019, 12, 10)))
    # Wed 2019-11-27 reported -> Thu 2019-11-28 reported -> Fri 2019-11-29
    got = cal.first_session_after(datetime(2019, 11, 27, 9, 0, tzinfo=UTC))
    assert got == date(2019, 11, 29)
    assert got not in {date(2019, 11, 27), date(2019, 11, 28)}


def test_first_session_after_is_strictly_after() -> None:
    cal = TradingCalendar.from_dates(synthetic_sessions(date(2019, 5, 1), date(2019, 6, 30)))
    # Reported before the open on a trading day -> that same day is NOT day 0.
    before_open = cal.first_session_after(datetime(2019, 5, 14, 8, 0, tzinfo=UTC))
    assert before_open == date(2019, 5, 15)


def test_first_session_after_never_returns_the_report_day() -> None:
    cal = TradingCalendar.from_dates(synthetic_sessions(date(2019, 5, 1), date(2019, 6, 30)))
    for day in synthetic_sessions(date(2019, 5, 1), date(2019, 6, 15)):
        reported = datetime(day.year, day.month, day.day, 23, 59, tzinfo=UTC)
        assert cal.first_session_after(reported) > day


def test_naive_datetime_is_refused() -> None:
    cal = TradingCalendar.from_dates(synthetic_sessions(date(2019, 5, 1), date(2019, 6, 30)))
    with pytest.raises(CalendarError):
        cal.first_session_after(datetime(2019, 5, 14, 12, 0))


def test_no_session_after_calendar_end_raises() -> None:
    cal = TradingCalendar.from_dates(synthetic_sessions(date(2019, 5, 1), date(2019, 6, 30)))
    with pytest.raises(CalendarError):
        cal.first_session_after(datetime(2020, 1, 1, tzinfo=UTC))


def test_window_offsets_count_sessions_not_days() -> None:
    cal = TradingCalendar.from_dates(synthetic_sessions(date(2019, 5, 1), date(2019, 6, 30)))
    day0 = date(2019, 5, 14)
    # +5 sessions from Tue 14 May 2019 (15,16,17,20,21) is Tue 21 May, not 22.
    assert cal.session_offset(day0, 5) == date(2019, 5, 21)
    assert cal.window(day0, 0, 5) == [date(2019, 5, d) for d in (14, 15, 16, 17, 20, 21)]


def test_calendar_rejects_unsorted_sessions() -> None:
    with pytest.raises(CalendarError):
        TradingCalendar(tuple([date(2019, 5, 15), date(2019, 5, 14)]))


def test_calendar_rejects_duplicates() -> None:
    with pytest.raises(CalendarError):
        TradingCalendar(tuple([date(2019, 5, 14), date(2019, 5, 14)]))


def test_calendar_rejects_empty() -> None:
    with pytest.raises(CalendarError):
        TradingCalendar(())


def test_union_uses_any_instrument_that_traded() -> None:
    spy = TradingCalendar.from_dates(synthetic_sessions(date(2019, 5, 1), date(2019, 5, 10)))
    thin = TradingCalendar.from_dates([date(2019, 5, 2), date(2019, 5, 9)])
    union = TradingCalendar.union([spy, thin])
    assert len(union) == len(spy)  # the thin one adds nothing


def test_index_of_reports_closure() -> None:
    cal = TradingCalendar.from_dates(synthetic_sessions(date(2019, 5, 1), date(2019, 6, 30)))
    assert cal.index_of(date(2019, 5, 18)) == -1  # Saturday
    assert cal.index_of(date(2019, 5, 14)) >= 0


def test_n_sessions_in_window() -> None:
    cal = TradingCalendar.from_dates(synthetic_sessions(date(2019, 5, 1), date(2019, 6, 30)))
    assert cal.n_sessions_in(date(2019, 5, 13), date(2019, 5, 17)) == 5
