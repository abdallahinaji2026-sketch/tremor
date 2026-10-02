"""Exchange trading calendars.

Day 0 is the first trading session STRICTLY AFTER `first_reported_at`. Getting this
right is not a detail: using weekday arithmetic puts an event reported on a Saturday
or a market holiday on the wrong session, which silently shifts the whole CAR.

The session set is derived from the price data we actually hold (an instrument's own
trading days, unioned with the benchmark's), which is the honest definition of "the
market was open". We do not embed a hardcoded holiday table that would drift.

Weekends, US market holidays and half-days all come out of this automatically,
because none of them appear in the observed session index.
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from datetime import UTC, date, datetime, time

#: Date (UTC) after which US equity/FUTURE markets were not yet trading.
US_EQUITY_EPOCH = date(1952, 9, 29)


class CalendarError(ValueError):
    """Raised when a session index is too sparse to anchor an event study."""


@dataclass(frozen=True, slots=True)
class TradingCalendar:
    """An ordered, gapless-by-construction list of observed trading sessions."""

    sessions: tuple[date, ...]
    label: str = "union"

    def __post_init__(self) -> None:
        if not self.sessions:
            raise CalendarError(f"{self.label}: empty session index")
        if list(self.sessions) != sorted(self.sessions):
            raise CalendarError(f"{self.label}: sessions must be sorted ascending")
        if len(set(self.sessions)) != len(self.sessions):
            raise CalendarError(f"{self.label}: duplicate sessions in index")

    # -- construction --------------------------------------------------------------------

    @classmethod
    def from_dates(cls, dates: list[date], label: str = "index") -> TradingCalendar:
        return cls(tuple(sorted(set(dates))), label=label)

    @classmethod
    def union(cls, calendars: list[TradingCalendar]) -> TradingCalendar:
        """A session counts if ANY instrument traded that day.

        Using the union rather than the intersection is deliberate: a thin or
        late-starting instrument must not shrink the benchmark's calendar and
        re-anchor a day 0 that the rest of the market observed.
        """
        pooled: set[date] = set()
        for cal in calendars:
            pooled.update(cal.sessions)
        return cls.from_dates(sorted(pooled), label="union")

    # -- queries ------------------------------------------------------------------------

    def __len__(self) -> int:
        return len(self.sessions)

    def __contains__(self, day: date) -> bool:
        idx = bisect_left(self.sessions, day)
        return idx < len(self.sessions) and self.sessions[idx] == day

    def index_of(self, day: date) -> int:
        """Position of an exact session, or -1 if the market was closed."""
        idx = bisect_left(self.sessions, day)
        if idx < len(self.sessions) and self.sessions[idx] == day:
            return idx
        return -1

    def first_session_after(self, moment: datetime) -> date:
        """Day 0: the first session strictly after `moment`.

        Strictly, not inclusively. An event reported before the close on a trading
        day is treated as known at that session, so it anchors to the NEXT session.
        """
        if moment.tzinfo is None:
            raise CalendarError("first_reported_at must be timezone-aware")
        day = moment.astimezone(UTC).date()
        idx = bisect_right(self.sessions, day)
        if idx >= len(self.sessions):
            raise CalendarError(
                f"{self.label}: no trading session after {day.isoformat()} "
                f"(calendar ends {self.sessions[-1].isoformat()})"
            )
        return self.sessions[idx]

    def session_offset(self, day0: date, offset: int) -> date:
        """The session `offset` sessions away from day 0 (0 = day 0 itself)."""
        idx = self.index_of(day0)
        if idx < 0:
            raise CalendarError(f"{self.label}: {day0.isoformat()} is not a trading session")
        target = idx + offset
        if target < 0:
            raise CalendarError(f"{self.label}: offset {offset} runs off the start of the calendar")
        if target >= len(self.sessions):
            raise CalendarError(
                f"{self.label}: offset {offset} runs past the end of the calendar "
                f"({self.sessions[-1].isoformat()})"
            )
        return self.sessions[target]

    def window(self, day0: date, start: int, end: int) -> list[date]:
        """Inclusive session-offset window [start, end] relative to day 0."""
        return [self.session_offset(day0, o) for o in range(start, end + 1)]

    def n_sessions_in(self, start: date, end: date) -> int:
        """Number of sessions in the inclusive date range [start, end]."""
        return bisect_right(self.sessions, end) - bisect_left(self.sessions, start)

    def sessions_between(self, day0: date, radius: int) -> list[date]:
        """Sessions within +/- `radius` sessions of day 0, day 0 included."""
        return self.window(day0, -radius, radius)

    @property
    def first(self) -> date:
        return self.sessions[0]

    @property
    def last(self) -> date:
        return self.sessions[-1]

    def covers(self, day: date) -> bool:
        return self.first <= day <= self.last

    def to_datetime(self, day: date) -> datetime:
        return datetime.combine(day, time.min, tzinfo=UTC)


def sessions_to_calendar(price_index: dict[date, list[float]], label: str) -> TradingCalendar:
    """Build a calendar from a price panel: sessions are days on which anything traded."""
    return TradingCalendar.from_dates(sorted(price_index), label=label)


def assert_us_equity_epoch(day: date) -> None:
    if day < US_EQUITY_EPOCH:
        raise CalendarError(
            f"{day.isoformat()} precedes the US equity market epoch {US_EQUITY_EPOCH.isoformat()}"
        )


__all__ = [
    "US_EQUITY_EPOCH",
    "CalendarError",
    "TradingCalendar",
    "assert_us_equity_epoch",
    "sessions_to_calendar",
]
