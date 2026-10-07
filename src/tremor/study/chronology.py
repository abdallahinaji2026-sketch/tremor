"""Chronological check (internal diagnostics, V2+). Not shown as a forecast.

Walk the ledger events in order of first_reported_at. For each event, run the
analog match using ONLY strictly earlier events (this is already the M4 rule,
but here we re-run it explicitly per step to simulate what was knowable at the
time). For each event we record (analog median CAR, realized CAR) pairs per
instrument. Reporting: n pairs and the mean absolute difference between the
analog median and the realized CAR.

The sign-hit-rate is deliberately NOT exposed to end users, and is not even
returned here as a rendered artifact: this module feeds diagnostics only.
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

from tremor.study.event_study import StudyResult

#: Below this many (predicted, realized) pairs the check reports insufficient_data.
MIN_PAIRS = 30


class ChronologyError(ValueError):
    """The chronological check cannot be run as specified."""


@dataclass(frozen=True, slots=True)
class StepRecord:
    """One (analog median CAR, realized CAR) observation."""

    event_id: str
    instrument_id: str
    window_label: str
    n_analogs: int
    n_independent: int | None
    analog_median_car: float | None
    realized_car: float


@dataclass(frozen=True, slots=True)
class ChronologyResult:
    """Diagnostics summary per (instrument, window)."""

    instrument_id: str
    window_label: str
    n: int
    mean_absolute_difference: float | None  # None when n < MIN_PAIRS
    status: str  # ok | insufficient_data
    reason: str | None = None
    pipeline_run_id: str = ""


def chronological_pairs(
    *,
    results: Sequence[StudyResult],
    analog_sets,  # Sequence of AnalogSet, one per event, in event order
    median_of,  # callable taking a list[float] and returning float | None
    window_label: str = "0+5",
) -> list[StepRecord]:
    """Pair up each event's analog median CAR with its own realized CAR.

    `analog_sets` must already respect the strictly-earlier rule: the caller
    runs M4 per event in first_reported_at order, so each set contains only
    analogs that precede the target. This function asserts nothing less.
    """
    realized: dict[tuple[str, str], float] = {}
    for res in results:
        car = res.car(window_label)
        if car is not None:
            realized[(res.event_id, res.instrument_id)] = car

    out: list[StepRecord] = []
    for aset in analog_sets:
        for instrument_id in sorted({k[1] for k in realized if k[0] == aset.event_id}):
            target_car = realized.get((aset.event_id, instrument_id))
            if target_car is None:
                continue
            per_instrument = [
                realized[(link.analog_event_id, instrument_id)]
                for link in aset.analogs
                if (link.analog_event_id, instrument_id) in realized
            ]
            median = median_of(per_instrument) if per_instrument else None
            out.append(
                StepRecord(
                    event_id=aset.event_id,
                    instrument_id=instrument_id,
                    window_label=window_label,
                    n_analogs=aset.sample_size,
                    n_independent=None,
                    analog_median_car=median,
                    realized_car=target_car,
                )
            )
    return out


def chronology_summary(
    records: Sequence[StepRecord],
    *,
    pipeline_run_id: str,
) -> list[ChronologyResult]:
    """Aggregate StepRecords into per-(instrument, window) diagnostics."""
    grouped: dict[tuple[str, str], list[float]] = {}
    for r in records:
        if r.analog_median_car is None:
            continue
        grouped.setdefault((r.instrument_id, r.window_label), []).append(
            abs(r.analog_median_car - r.realized_car)
        )
    out: list[ChronologyResult] = []
    for (instrument_id, window_label), diffs in sorted(grouped.items()):
        if len(diffs) >= MIN_PAIRS:
            out.append(
                ChronologyResult(
                    instrument_id=instrument_id,
                    window_label=window_label,
                    n=len(diffs),
                    mean_absolute_difference=sum(diffs) / len(diffs),
                    status="ok",
                    pipeline_run_id=pipeline_run_id,
                )
            )
        else:
            out.append(
                ChronologyResult(
                    instrument_id=instrument_id,
                    window_label=window_label,
                    n=len(diffs),
                    mean_absolute_difference=None,
                    status="insufficient_data",
                    reason=f"only {len(diffs)} usable pairs, need {MIN_PAIRS}",
                    pipeline_run_id=pipeline_run_id,
                )
            )
    return out


def chronology_rows(
    results: Sequence[ChronologyResult],
    *,
    known_at: datetime,
) -> list[dict]:
    """Rows for the append-only `chronology_check` table (diagnostics only)."""
    valid_to = datetime(9999, 12, 31, tzinfo=UTC)
    rows: list[dict] = []
    for r in results:
        key = f"{r.instrument_id}|{r.window_label}|{r.pipeline_run_id}"
        rows.append(
            {
                "id": hashlib.sha256(key.encode()).hexdigest()[:24],
                "instrument_id": r.instrument_id,
                "window_label": r.window_label,
                "n": r.n,
                "mean_absolute_difference": r.mean_absolute_difference,
                "status": r.status,
                "reason": r.reason,
                "license_class": "research_only",
                "valid_from": known_at,
                "valid_to": valid_to,
                "known_at": known_at,
                "pipeline_run_id": r.pipeline_run_id,
                "source_ids": ["ledger", "prices"],
            }
        )
    return rows


def chronological_note(r: ChronologyResult) -> str:
    """Internal diagnostics wording. Never rendered to end users as a forecast."""
    if r.status != "ok" or r.mean_absolute_difference is None:
        return (
            f"chronology {r.instrument_id} ({r.window_label}): insufficient_data — {r.reason}"
        )
    return (
        f"chronology {r.instrument_id} ({r.window_label}): n={r.n} chronological steps, "
        f"mean |analog median CAR − realized CAR| = {r.mean_absolute_difference:+.4f}. "
        "Diagnostic of historical analog accuracy only."
    )


__all__ = [
    "MIN_PAIRS",
    "ChronologyError",
    "ChronologyResult",
    "StepRecord",
    "chronological_note",
    "chronological_pairs",
    "chronology_rows",
    "chronology_summary",
]
