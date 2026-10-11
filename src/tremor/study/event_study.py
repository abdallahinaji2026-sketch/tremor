"""Event study: windows, market model, CAR, t-stats, confounder scan.

Method (fixed by the brief, do not reopen):
  * log returns: r_t = ln(P_t / P_{t-1})
  * market model over the estimation window: r_i,t = a + b * r_m,t + e_t
  * estimation window: sessions [-250, -30] relative to day 0
  * day 0: first trading session STRICTLY AFTER first_reported_at (see calendar.py)
  * event windows: [0,+1], [0,+5], [0,+20]
  * CAR = sum of (r_i,t - (a + b*r_m,t)) over the window
  * t-stat = CAR / (sigma_e * sqrt(L)), sigma_e from the ESTIMATION window only
  * an instrument with < 120 estimation observations is SKIPPED, never filled

Direction is not modelled, predicted, or scored here. CAR is a measured historical
quantity; the report may describe its sign, and nothing more.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date
from enum import StrEnum

from tremor.study.calendar import TradingCalendar

#: Estimation window, as inclusive session offsets relative to day 0.
ESTIMATION_START = -250
ESTIMATION_END = -30

#: Event windows, as (label, start_offset, end_offset).
EVENT_WINDOWS: tuple[tuple[str, int, int], ...] = (
    ("0+1", 0, 1),
    ("0+5", 0, 5),
    ("0+20", 0, 20),
)

#: Below this many estimation observations, skip the pair. Never pad, never zero.
MIN_ESTIMATION_OBS = 120

#: Another ledger event within this many SESSIONS of day 0 confounds the study.
CONFOUND_RADIUS_SESSIONS = 2


class SkipReason(StrEnum):
    INSUFFICIENT_ESTIMATION_OBS = "insufficient_estimation_obs"
    INSUFFICIENT_WINDOW_SESSIONS = "insufficient_window_sessions"
    NO_ESTIMATION_DATA = "no_estimation_data"
    NOT_LISTED_AT_EVENT = "not_listed_at_event"
    CALENDAR_OUT_OF_RANGE = "calendar_out_of_range"
    NO_OVERLAP_WITH_BENCHMARK = "no_overlap_with_benchmark"


@dataclass(frozen=True, slots=True)
class SkippedPair:
    """A pair we refused to study, and why. Never silently dropped."""

    event_id: str
    instrument_id: str
    reason: SkipReason
    detail: str
    n_observations: int | None = None


@dataclass(frozen=True, slots=True)
class MarketModel:
    """OLS fit of r_i on r_m over the estimation window."""

    alpha: float
    beta: float
    residual_std: float
    n_obs: int
    r_squared: float


@dataclass(frozen=True, slots=True)
class EventWindowResult:
    label: str
    start: date
    end: date
    n_sessions: int
    car: float
    t_stat: float | None
    per_session_ar: tuple[float, ...]


def log_returns(prices: dict[date, float]) -> dict[date, float]:
    """Log returns keyed by the LATER date of each pair.

    A missing price on any session breaks the chain: we do not bridge a gap, because
    a multi-day return attributed to one session is a fabricated observation.
    """
    ordered = sorted(prices)
    out: dict[date, float] = {}
    for prev, cur in zip(ordered, ordered[1:], strict=False):
        p0, p1 = prices[prev], prices[cur]
        if p0 <= 0 or p1 <= 0:
            continue
        out[cur] = math.log(p1 / p0)
    return out


def fit_market_model(
    instrument_returns: dict[date, float],
    market_returns: dict[date, float],
    sessions: list[date],
) -> MarketModel | None:
    """OLS r_i = a + b r_m on the given sessions. None if degenerate."""
    xs: list[float] = []
    ys: list[float] = []
    for session in sessions:
        if session in instrument_returns and session in market_returns:
            xs.append(market_returns[session])
            ys.append(instrument_returns[session])
    n = len(xs)
    if n < 3:
        return None
    mean_x = sum(xs) / n
    mean_y = sum(ys) / n
    sxx = sum((x - mean_x) ** 2 for x in xs)
    if sxx <= 0:
        return None
    sxy = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys, strict=True))
    beta = sxy / sxx
    alpha = mean_y - beta * mean_x
    residuals = [y - (alpha + beta * x) for x, y in zip(xs, ys, strict=True)]
    dof = n - 2
    if dof <= 0:
        return None
    residual_var = sum(r * r for r in residuals) / dof
    residual_std = math.sqrt(residual_var)
    syy = sum((y - mean_y) ** 2 for y in ys)
    r_squared = 1 - (sum(r * r for r in residuals) / syy) if syy > 0 else 0.0
    return MarketModel(
        alpha=alpha,
        beta=beta,
        residual_std=residual_std,
        n_obs=n,
        r_squared=r_squared,
    )


@dataclass(frozen=True, slots=True)
class StudyResult:
    event_id: str
    instrument_id: str
    day0: date
    estimation_start: date
    estimation_end: date
    alpha: float
    beta: float
    residual_std: float
    r_squared: float
    n_estimation_obs: int
    windows: tuple[EventWindowResult, ...]
    confounded: bool
    confound_notes: str | None = None
    confound_reason: str | None = None

    def car(self, label: str) -> float | None:
        for window in self.windows:
            if window.label == label:
                return window.car
        return None

    def t_stat(self, label: str) -> float | None:
        for window in self.windows:
            if window.label == label:
                return window.t_stat
        return None


def study_pair(
    *,
    event_id: str,
    instrument_id: str,
    first_reported_at,
    calendar: TradingCalendar,
    instrument_prices: dict[date, float],
    market_prices: dict[date, float],
    confounding: ConfoundingScan | None = None,
) -> StudyResult | SkippedPair:
    """Run the market-model event study for one (event, instrument) pair.

    Returns a :class:`SkippedPair` with a reason instead of a result whenever the
    data cannot support the study. It never fills, interpolates, or substitutes.
    """
    # --- day 0 ------------------------------------------------------------------------
    try:
        day0 = calendar.first_session_after(first_reported_at)
    except Exception as exc:  # calendar out of range
        return SkippedPair(event_id, instrument_id, SkipReason.CALENDAR_OUT_OF_RANGE, str(exc))

    if not calendar.covers(day0):
        return SkippedPair(
            event_id, instrument_id, SkipReason.NOT_LISTED_AT_EVENT, f"day 0 {day0} outside index"
        )

    # --- estimation window --------------------------------------------------------------
    try:
        est_sessions = calendar.window(day0, ESTIMATION_START, ESTIMATION_END)
    except Exception as exc:
        return SkippedPair(event_id, instrument_id, SkipReason.CALENDAR_OUT_OF_RANGE, str(exc))

    present = [s for s in est_sessions if s in instrument_prices and s in market_prices]
    if len(present) < MIN_ESTIMATION_OBS:
        return SkippedPair(
            event_id,
            instrument_id,
            SkipReason.INSUFFICIENT_ESTIMATION_OBS,
            f"{len(present)} observations in [{ESTIMATION_START},{ESTIMATION_END}], "
            f"need {MIN_ESTIMATION_OBS}",
            n_observations=len(present),
        )

    i_returns = log_returns(instrument_prices)
    m_returns = log_returns(market_prices)

    model = fit_market_model(i_returns, m_returns, present)
    if model is None:
        return SkippedPair(
            event_id,
            instrument_id,
            SkipReason.NO_OVERLAP_WITH_BENCHMARK,
            "market model could not be fit (degenerate returns)",
            n_observations=len(present),
        )
    if model.residual_std <= 0:
        return SkippedPair(
            event_id,
            instrument_id,
            SkipReason.NO_ESTIMATION_DATA,
            "zero residual variance: the series is a deterministic function of SPY",
            n_observations=model.n_obs,
        )

    # --- event windows ------------------------------------------------------------------
    results: list[EventWindowResult] = []
    for label, start_off, end_off in EVENT_WINDOWS:
        try:
            window_sessions = calendar.window(day0, start_off, end_off)
        except Exception as exc:
            return SkippedPair(event_id, instrument_id, SkipReason.CALENDAR_OUT_OF_RANGE, str(exc))

        # A window is only usable if every session in it is actually priced.
        missing = [s for s in window_sessions if s not in instrument_prices or s not in market_prices]
        if missing:
            return SkippedPair(
                event_id,
                instrument_id,
                SkipReason.INSUFFICIENT_WINDOW_SESSIONS,
                f"window {label} has {len(missing)} unpriced session(s), first {missing[0].isoformat()}",
            )

        ars: list[float] = []
        for session in window_sessions:
            ri = i_returns[session]
            rm = m_returns[session]
            ars.append(ri - (model.alpha + model.beta * rm))
        car = sum(ars)
        length = len(ars)
        t_stat = car / (model.residual_std * math.sqrt(length)) if model.residual_std > 0 else None
        results.append(
            EventWindowResult(
                label=label,
                start=window_sessions[0],
                end=window_sessions[-1],
                n_sessions=length,
                car=car,
                t_stat=t_stat,
                per_session_ar=tuple(ars),
            )
        )

    confounded = bool(confounding and confounding.is_confounded(day0))
    return StudyResult(
        event_id=event_id,
        instrument_id=instrument_id,
        day0=day0,
        estimation_start=est_sessions[0],
        estimation_end=est_sessions[-1],
        alpha=model.alpha,
        beta=model.beta,
        residual_std=model.residual_std,
        r_squared=model.r_squared,
        n_estimation_obs=model.n_obs,
        windows=tuple(results),
        confounded=confounded,
        confound_reason=confounding.note(day0) if confounding else None,
        confound_notes=confounding.note(day0) if confounding else None,
    )


@dataclass(frozen=True, slots=True)
class ConfoundingScan:
    """Flags an event as confounded if another ledger event falls within +/-2 SESSIONS.

    The comparison is on the event-study calendar, not on wall-clock days: a
    neighbouring event two sessions away is a confound even when four calendar
    days apart across a long weekend, and two events one calendar day apart can be
    three sessions apart if a market was shut.
    """

    calendar: TradingCalendar
    event_day0: date
    #: (event_id, day0) for every OTHER ledger event, in this same calendar.
    neighbours: tuple[tuple[str, date], ...]
    radius: int = CONFOUND_RADIUS_SESSIONS

    def session_distance(self, other_day0: date) -> int | None:
        """Signed session distance, or None if `other_day0` is not in the calendar."""
        base = self.calendar.index_of(self.event_day0)
        other = self.calendar.index_of(other_day0)
        if base < 0 or other < 0:
            return None
        return other - base

    def conflicting(self) -> tuple[tuple[str, date, int], ...]:
        hits: list[tuple[str, date, int]] = []
        for eid, day in self.neighbours:
            distance = self.session_distance(day)
            if distance is not None and 0 < abs(distance) <= self.radius:
                hits.append((eid, day, distance))
        return tuple(hits)

    def is_confounded(self, day0: date) -> bool:
        if day0 != self.event_day0:
            return False
        return bool(self.conflicting())

    def note(self, day0: date) -> str | None:
        if day0 != self.event_day0:
            return None
        hits = self.conflicting()
        if not hits:
            return None
        listed = ", ".join(f"{eid}@{day.isoformat()}({dist:+d}s)" for eid, day, dist in hits)
        return f"another ledger event within +-{self.radius} sessions: {listed}"


__all__ = [
    "CONFOUND_RADIUS_SESSIONS",
    "ESTIMATION_END",
    "ESTIMATION_START",
    "EVENT_WINDOWS",
    "MIN_ESTIMATION_OBS",
    "ConfoundingScan",
    "EventWindowResult",
    "MarketModel",
    "SkipReason",
    "SkippedPair",
    "StudyResult",
    "fit_market_model",
    "log_returns",
    "study_pair",
]
