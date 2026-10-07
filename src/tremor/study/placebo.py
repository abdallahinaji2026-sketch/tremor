"""Placebo test (internal validation, V2+).

For one target event's studied instruments, compute CARs (same window and
market-model method as M2) on N random non-event dates, excluding a
+-10-session neighbourhood of every ledger event. The percentile of the real
event CAR within that placebo distribution says how unusual the move is
HISTORICALLY. It is descriptive only: no probability of anything future.

Randomness is seeded from the (event, instrument, run) key, so a rerun of the
same inputs reproduces the same placebo sample. No LLM, no external data.
"""

from __future__ import annotations

import hashlib
import random
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from tremor.study.calendar import TradingCalendar
from tremor.study.event_study import EVENT_WINDOWS, fit_market_model, log_returns

#: Placeholder radius: no placebo day0 within +/- this many SESSIONS of any
#: ledger event day0 (the target's own included).
PLACEBO_EXCLUSION_RADIUS_SESSIONS = 10

#: Default number of placebo dates.
N_PLACEBOS = 200

#: Placebo below this many draws reports insufficient_data.
MIN_PLACEBOS = 30


class PlaceboError(ValueError):
    """The placebo test cannot be run as specified."""


def _seed_for(*parts: str) -> int:
    digest = hashlib.sha256("|".join(parts).encode()).digest()
    return int.from_bytes(digest[:8], "big")


@dataclass(frozen=True, slots=True)
class PlaceboResult:
    """Percentile of the event CAR within the placebo distribution, per instrument."""

    event_id: str
    instrument_id: str
    window_label: str
    event_car: float
    percentile: float | None  # 0..100, None == insufficient_data
    n_placebos: int
    n_excluded_sessions: int
    status: str  # ok | insufficient_data
    reason: str | None = None
    pipeline_run_id: str = ""


def placebo_day0s(
    *,
    calendar: TradingCalendar,
    event_day0s: Sequence[date],
    n: int = N_PLACEBOS,
    radius: int = PLACEBO_EXCLUSION_RADIUS_SESSIONS,
    seed: int = 0,
) -> tuple[date, ...]:
    """N random sessions with no ledger event within +/- `radius` sessions.

    Deterministic given the seed. Raises PlaceboError if fewer than `n`
    eligible sessions exist rather than relaxing the exclusion.
    """
    blocked: set[int] = set()
    index_of = calendar.index_of
    for day0 in event_day0s:
        idx = index_of(day0)
        if idx < 0:
            continue
        for off in range(-radius, radius + 1):
            pos = idx + off
            if 0 <= pos < len(calendar.sessions):
                blocked.add(pos)
    eligible = [calendar.sessions[i] for i in range(len(calendar.sessions)) if i not in blocked]
    if len(eligible) < n:
        raise PlaceboError(
            f"placebo: only {len(eligible)} eligible sessions outside +/-{radius} "
            f"sessions of {len(event_day0s)} ledger event(s); need {n}"
        )
    rng = random.Random(seed)
    return tuple(sorted(rng.sample(eligible, n)))


def _placebo_car(
    day0: date,
    *,
    calendar: TradingCalendar,
    i_returns: dict[date, float],
    m_returns: dict[date, float],
    estimation_sessions: list[date],
    model,
    window_label: str,
) -> float | None:
    """CAR over `window_label` starting at placebo day0, same method as M2."""
    label, start_off, end_off = next(w for w in EVENT_WINDOWS if w[0] == window_label)
    try:
        sessions = calendar.window(day0, start_off, end_off)
    except Exception:
        return None
    for s in sessions:
        if s not in i_returns or s not in m_returns:
            return None  # unpriced session: refuse, do not bridge
    return sum(
        i_returns[s] - (model.alpha + model.beta * m_returns[s]) for s in sessions
    )


def run_placebo(
    *,
    event_id: str,
    instrument_id: str,
    first_reported_at: datetime,
    window_label: str = "0+5",
    n: int = N_PLACEBOS,
    calendar: TradingCalendar,
    instrument_prices: dict[date, float],
    market_prices: dict[date, float],
    all_event_day0s: Sequence[date],
    estimation_sessions: list[date],
    model,  # MarketModel fit on the REAL estimation window
    event_car: float,
    pipeline_run_id: str,
    seed_salt: str = "",
) -> PlaceboResult:
    """Percentile of the real event CAR within the placebo CAR distribution.

    Uses the market model fitted on the REAL estimation window, applied to
    placebo windows — the standard placebo construction.
    """
    seed = _seed_for(event_id, instrument_id, window_label, pipeline_run_id, seed_salt)
    day0s = placebo_day0s(calendar=calendar, event_day0s=all_event_day0s, n=n, seed=seed)
    i_returns = log_returns(instrument_prices)
    m_returns = log_returns(market_prices)

    cars: list[float] = []
    for pd in day0s:
        car = _placebo_car(
            pd,
            calendar=calendar,
            i_returns=i_returns,
            m_returns=m_returns,
            estimation_sessions=estimation_sessions,
            model=model,
            window_label=window_label,
        )
        if car is not None:
            cars.append(car)

    if len(cars) < MIN_PLACEBOS:
        return PlaceboResult(
            event_id=event_id,
            instrument_id=instrument_id,
            window_label=window_label,
            event_car=event_car,
            percentile=None,
            n_placebos=len(cars),
            n_excluded_sessions=len(all_event_day0s) * (2 * PLACEBO_EXCLUSION_RADIUS_SESSIONS + 1),
            status="insufficient_data",
            reason=f"only {len(cars)} of {n} placebo windows fully priced (need {MIN_PLACEBOS})",
            pipeline_run_id=pipeline_run_id,
        )

    below = sum(1 for c in cars if c < event_car)
    at = sum(1 for c in cars if c == event_car)
    percentile = 100.0 * (below + 0.5 * at) / len(cars)
    return PlaceboResult(
        event_id=event_id,
        instrument_id=instrument_id,
        window_label=window_label,
        event_car=event_car,
        percentile=percentile,
        n_placebos=len(cars),
        n_excluded_sessions=len(all_event_day0s) * (2 * PLACEBO_EXCLUSION_RADIUS_SESSIONS + 1),
        status="ok",
        pipeline_run_id=pipeline_run_id,
    )


def placebo_rows(
    results: Sequence[PlaceboResult],
    *,
    known_at: datetime,
) -> list[dict]:
    """Rows for the append-only `placebo_test` table."""
    from datetime import UTC

    valid_to = datetime(9999, 12, 31, tzinfo=UTC)
    rows: list[dict] = []
    for r in results:
        key = f"{r.event_id}|{r.instrument_id}|{r.window_label}|{r.pipeline_run_id}"
        rows.append(
            {
                "id": hashlib.sha256(key.encode()).hexdigest()[:24],
                "event_id": r.event_id,
                "instrument_id": r.instrument_id,
                "window_label": r.window_label,
                "event_car": r.event_car,
                "percentile": r.percentile,
                "n_placebos": r.n_placebos,
                "n_excluded_sessions": r.n_excluded_sessions,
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


def placebo_summary_line(r: PlaceboResult) -> str:
    """Descriptive, historical-only phrasing for the report."""
    if r.status != "ok" or r.percentile is None:
        return (
            f"{r.instrument_id} ({r.window_label}): insufficient data — {r.reason}"
        )
    small = (
        " The placebo sample is small, so this comparison is coarse."
        if r.n_placebos < 30
        else ""
    )
    return (
        f"{r.instrument_id} ({r.window_label}): the event CAR sat at the "
        f"{r.percentile:.0f}th percentile of {r.n_placebos} same-size historical "
        f"non-event windows for this instrument.{small}"
    )


__all__ = [
    "MIN_PLACEBOS",
    "N_PLACEBOS",
    "PLACEBO_EXCLUSION_RADIUS_SESSIONS",
    "PlaceboError",
    "PlaceboResult",
    "placebo_day0s",
    "placebo_rows",
    "placebo_summary_line",
    "run_placebo",
]
