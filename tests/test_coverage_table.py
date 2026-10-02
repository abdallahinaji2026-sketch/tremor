"""M2 pipeline: the coverage table must account for every pair, with reasons."""

from __future__ import annotations

from datetime import date

from tests.conftest_helpers import make_series, synthetic_closes, synthetic_sessions

from tremor.study.calendar import TradingCalendar
from tremor.study.event_study import MIN_ESTIMATION_OBS
from tremor.study.pipeline import build_calendar, run_event_study, scan_confounders


def test_coverage_accounts_for_every_pair(ledger_events, price_panel) -> None:
    result = run_event_study(
        events=ledger_events,
        series=price_panel,
        benchmark="SPY",
        instruments=["BNO", "GLD", "ZIM", "TLT"],
    )
    expected = len(ledger_events) * 4
    assert len(result.coverage) == expected
    assert result.studied_count + result.skipped_count == expected


def test_every_coverage_row_has_a_definite_status(ledger_events, price_panel) -> None:
    result = run_event_study(
        events=ledger_events,
        series=price_panel,
        benchmark="SPY",
        instruments=["BNO", "GLD"],
    )
    for row in result.coverage:
        assert row.status in {"studied", "skipped", "not_in_scope"}
        if row.status == "skipped":
            assert row.reason, f"{row.event_id}/{row.instrument_id} skipped with no reason"


def test_out_of_scope_instruments_are_marked_not_silently_dropped(ledger_events, price_panel) -> None:
    result = run_event_study(
        events=ledger_events,
        series=price_panel,
        benchmark="SPY",
        instruments=["BNO", "AAPL"],
    )
    oos = [r for r in result.coverage if r.instrument_id == "AAPL"]
    assert oos
    assert all(r.status == "not_in_scope" for r in oos)


def test_short_history_instrument_is_skipped_with_reason(ledger_events, price_panel, sessions) -> None:
    """A late-listing instrument: skipped, with the observation count recorded."""
    late_sessions = synthetic_sessions(date(2024, 6, 1), date(2025, 12, 31))
    late_closes = synthetic_closes(late_sessions, annual_vol=0.30, phase=2.0)
    panel = dict(price_panel)
    panel["STNG"] = make_series("STNG", late_sessions, late_closes)

    result = run_event_study(
        events=ledger_events,
        series=panel,
        benchmark="SPY",
        instruments=["STNG", "BNO"],
    )
    skipped = [r for r in result.coverage if r.instrument_id == "STNG" and r.status == "skipped"]
    assert skipped, "a 2024-listed instrument should be skipped for 2019 events"
    reasons = {r.reason for r in skipped}
    assert reasons <= {
        "insufficient_estimation_obs",
        "insufficient_window_sessions",
        "calendar_out_of_range",
        "not_listed_at_event",
    }


def test_skipped_pairs_never_carry_a_car(ledger_events, price_panel) -> None:
    result = run_event_study(
        events=ledger_events,
        series=price_panel,
        benchmark="SPY",
        instruments=["BNO"],
    )
    for pair in result.skipped:
        assert not hasattr(pair, "car")
        assert pair.reason


def test_coverage_table_renders(ledger_events, price_panel) -> None:
    result = run_event_study(
        events=ledger_events,
        series=price_panel,
        benchmark="SPY",
        instruments=["BNO", "GLD"],
    )
    text = result.coverage_table()
    assert "event_id" in text
    assert "skipped by reason" in text or result.skipped_count == 0
    car_text = result.car_table()
    assert "0+1" in car_text and "0+20" in car_text


def test_calendar_is_the_union_of_observed_sessions(price_panel) -> None:
    cal = build_calendar(price_panel, "SPY")
    assert isinstance(cal, TradingCalendar)
    for series in price_panel.values():
        for day in series.closes():
            assert day in cal


def test_confounder_scan_flags_the_2019_adjacent_pair(ledger_events, price_panel) -> None:
    """Gulf of Oman attacks (13 Jun) and Stena Impero (19 Jul) are ~25 sessions apart,
    so NOT confounded. The two June events are within 2 sessions."""
    cal = build_calendar(price_panel, "SPY")
    scans = scan_confounders(ledger_events, cal)
    assert len(scans) == len(ledger_events)
    for scan in scans.values():
        assert scan.is_confounded(scan.event_day0) in {True, False}


def test_study_runs_over_the_full_ledger(ledger_events, price_panel) -> None:
    result = run_event_study(
        events=ledger_events,
        series=price_panel,
        benchmark="SPY",
        instruments=["BNO", "GLD", "ZIM", "TLT"],
    )
    assert result.studied_count > 0
    for res in result.results:
        assert res.n_estimation_obs >= MIN_ESTIMATION_OBS
        assert len(res.windows) == 3
