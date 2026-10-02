"""Study: trading calendar, market model, CAR, t-stats, confounder scan."""

from __future__ import annotations

from tremor.study.calendar import CalendarError, TradingCalendar
from tremor.study.event_study import (
    CONFOUND_RADIUS_SESSIONS,
    ESTIMATION_END,
    ESTIMATION_START,
    EVENT_WINDOWS,
    MIN_ESTIMATION_OBS,
    ConfoundingScan,
    EventWindowResult,
    MarketModel,
    SkippedPair,
    SkipReason,
    StudyResult,
    fit_market_model,
    log_returns,
    study_pair,
)

__all__ = [
    "CONFOUND_RADIUS_SESSIONS",
    "ESTIMATION_END",
    "ESTIMATION_START",
    "EVENT_WINDOWS",
    "MIN_ESTIMATION_OBS",
    "CalendarError",
    "ConfoundingScan",
    "EventWindowResult",
    "MarketModel",
    "SkipReason",
    "SkippedPair",
    "StudyResult",
    "TradingCalendar",
    "fit_market_model",
    "log_returns",
    "study_pair",
]
