"""Chronological check: walk the ledger, use only strictly earlier analogs (internal diagnostics)."""

from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta

from tests.test_placebo import _fit_real_model, _panel_with_event  # reuse the fixture helpers

from tremor.analog import features_for, match_analogs
from tremor.schemas.analog import MIN_ANALOGS
from tremor.schemas.common import LicenseClass
from tremor.study.chronology import (
    MIN_PAIRS,
    StepRecord,
    chronological_note,
    chronological_pairs,
    chronology_rows,
    chronology_summary,
)
from tremor.study.calendar import TradingCalendar

NOW = datetime(2026, 1, 1, tzinfo=UTC)


def _synthetic_analog_walk(n_events: int = 8):
    """Build analog sets in strict chronological order; each set has only earlier analogs."""
    features = features_for(subtype="vessel_attack", chokepoint_id="hormuz", actor_class="unknown")
    t0 = datetime(2020, 1, 1, tzinfo=UTC)
    candidates: list[tuple[str, object, datetime, LicenseClass]] = []
    analog_sets = []
    for i in range(n_events):
        event_id = f"e{i}"
        target_t = t0 + timedelta(days=90 * i)
        analog_sets.append(
            match_analogs(
                event_id=event_id,
                target_features=features,
                target_first_reported_at=target_t,
                candidates=candidates,
                pipeline_run_id="run-test",
                source_ids=("s1",),
                now=NOW,
            )
        )
        # this event becomes a candidate for the NEXT event only (strictly earlier)
        candidates.append((event_id, features, target_t, LicenseClass.COMMERCIAL_OK))
    return analog_sets


def test_each_step_uses_only_strictly_earlier_analogs() -> None:
    sets = _synthetic_analog_walk(6)
    for i, aset in enumerate(sets):
        # event i can have at most i analogs (all strictly earlier), and never itself
        assert aset.sample_size == i
        assert all(a.analog_event_id != aset.event_id for a in aset.analogs)
        assert all(a.analog_event_id < aset.event_id for a in aset.analogs)


def test_pairs_record_median_and_realized_car() -> None:
    sets = _synthetic_analog_walk(4)
    # fake realized CARs per (event, instrument)
    realized = {f"e{i}": 0.01 * i for i in range(4)}

    def median(vals: list[float]) -> float | None:
        if not vals:
            return None
        s = sorted(vals)
        return s[len(s) // 2]

    # Build StudyResult stand-ins through a tiny shim: chronological_pairs reads
    # .car(label) and .event_id/.instrument_id.
    class _Res:
        def __init__(self, event_id: str, car: float):
            self.event_id = event_id
            self.instrument_id = "BNO"

        def car(self, label: str) -> float:
            return realized.get(self.event_id, 0.0)

        def t_stat(self, label: str):
            return None

    results = [_Res(f"e{i}", realized[f"e{i}"]) for i in range(4)]
    records = chronological_pairs(
        results=results,
        analog_sets=sets,
        median_of=median,
        window_label="0+5",
    )
    # events 0..3 each get one record; e0 has no analogs -> median None
    assert len(records) == 4
    assert records[0].analog_median_car is None
    assert records[1].analog_median_car == realized["e0"]
    assert records[3].analog_median_car == median([realized["e0"], realized["e1"], realized["e2"]])


def test_summary_reports_mean_absolute_difference_and_n() -> None:
    records = [
        StepRecord(
            event_id=f"e{i}",
            instrument_id="BNO",
            window_label="0+5",
            n_analogs=5,
            n_independent=1,
            analog_median_car=0.02,
            realized_car=0.02 + (0.01 if i % 2 else -0.01),
        )
        for i in range(MIN_PAIRS + 5)
    ]
    summary = chronology_summary(records, pipeline_run_id="run-test")
    assert len(summary) == 1
    row = summary[0]
    assert row.status == "ok"
    assert row.n == MIN_PAIRS + 5
    assert row.mean_absolute_difference == 0.01


def test_summary_emits_insufficient_below_min_pairs() -> None:
    records = [
        StepRecord(
            event_id=f"e{i}",
            instrument_id="BNO",
            window_label="0+5",
            n_analogs=5,
            n_independent=1,
            analog_median_car=0.02,
            realized_car=0.03,
        )
        for i in range(MIN_PAIRS - 1)
    ]
    summary = chronology_summary(records, pipeline_run_id="run-test")
    assert summary[0].status == "insufficient_data"
    assert summary[0].mean_absolute_difference is None
    assert str(MIN_PAIRS - 1) in (summary[0].reason or "")


def test_note_never_contains_sign_hit_rate_language() -> None:
    records = [
        StepRecord(
            event_id=f"e{i}",
            instrument_id="BNO",
            window_label="0+5",
            n_analogs=5,
            n_independent=1,
            analog_median_car=0.02,
            realized_car=0.03,
        )
        for i in range(MIN_PAIRS + 1)
    ]
    note = chronological_note(chronology_summary(records, pipeline_run_id="r")[0])
    assert "hit" not in note.lower()
    assert "correct" not in note.lower()
    assert "n=" in note
    assert "Diagnostic of historical analog accuracy only" in note


def test_chronology_rows_persist_with_run_id(con) -> None:
    from datetime import datetime

    from tremor.db.append import append_rows

    records = [
        StepRecord(
            event_id=f"e{i}",
            instrument_id="BNO",
            window_label="0+5",
            n_analogs=5,
            n_independent=1,
            analog_median_car=0.02,
            realized_car=0.03,
        )
        for i in range(MIN_PAIRS + 1)
    ]
    known_at = datetime(2026, 1, 1, tzinfo=UTC)
    rows = chronology_rows(chronology_summary(records, pipeline_run_id="run-test"), known_at=known_at)
    written = append_rows(con, "chronology_check", rows)
    assert written == 1
    got = con.execute(
        "SELECT instrument_id, n, mean_absolute_difference, status, pipeline_run_id FROM chronology_check"
    ).fetchall()
    assert got[0][0] == "BNO" and got[0][1] == MIN_PAIRS + 1 and got[0][4] == "run-test"
    assert abs(got[0][2] - 0.01) < 1e-9 and got[0][3] == "ok"
