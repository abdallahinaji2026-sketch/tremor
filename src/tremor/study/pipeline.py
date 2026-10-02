"""M2 pipeline: ledger -> prices -> event study, with a full coverage table.

The coverage table is the deliverable, not a debug print. Every (event, instrument)
pair lands in exactly one of three buckets:

  studied  -> has a StudyResult
  skipped  -> SkippedPair with a machine-readable SkipReason
  not_in_scope -> the instrument is not in the scope allowlist

Nothing is silently dropped, and a skipped pair is never zero-filled.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime

from tremor.config.scope import OutOfScope, Scope, get_scope
from tremor.ledger.loader import load_gated_events
from tremor.ledger.models import LedgerEvent
from tremor.prices.adapter import PriceSeries
from tremor.study.calendar import TradingCalendar
from tremor.study.event_study import (
    EVENT_WINDOWS,
    ConfoundingScan,
    SkippedPair,
    SkipReason,
    StudyResult,
    study_pair,
)


@dataclass(frozen=True, slots=True)
class CoverageRow:
    event_id: str
    instrument_id: str
    status: str  # studied | skipped | not_in_scope
    reason: str = ""
    detail: str = ""
    n_observations: int | None = None


@dataclass(frozen=True, slots=True)
class M2Result:
    results: tuple[StudyResult, ...]
    skipped: tuple[SkippedPair, ...]
    coverage: tuple[CoverageRow, ...]
    calendar: TradingCalendar

    @property
    def studied_count(self) -> int:
        return len(self.results)

    @property
    def skipped_count(self) -> int:
        return len(self.skipped)

    def coverage_table(self, *, show_studied: bool = False) -> str:
        """Fixed-width table so it diffs cleanly between runs."""
        header = f"{'event_id':<34} {'instrument':<8} {'status':<12} {'reason':<32} detail"
        lines = [header, "-" * len(header)]
        for row in self.coverage:
            if row.status == "studied" and not show_studied:
                continue
            lines.append(
                f"{row.event_id:<34} {row.instrument_id:<8} {row.status:<12} {row.reason:<32} {row.detail}"
            )
        studied = [r for r in self.coverage if r.status == "studied"]
        if studied and not show_studied:
            lines.append("-" * len(header))
            lines.append(f"{'(' + str(len(studied)) + ' studied pairs omitted; pass show_studied=True)':<87}")
        skipped = [r for r in self.coverage if r.status == "skipped"]
        if skipped:
            reasons: dict[str, int] = {}
            for row in skipped:
                reasons[row.reason] = reasons.get(row.reason, 0) + 1
            lines.append("")
            lines.append("skipped by reason:")
            for reason, count in sorted(reasons.items(), key=lambda kv: -kv[1]):
                lines.append(f"  {reason:<34} {count}")
        return "\n".join(lines)

    def car_table(self, event_ids: Sequence[str] | None = None) -> str:
        """CARs per window, for the requested events (or all)."""
        wanted = set(event_ids) if event_ids else None
        header = (
            f"{'event_id':<34} {'instr':<7} {'day0':<11} {'alpha':>9} {'beta':>6} "
            f"{'n_est':>5} {'conf':<5} " + " ".join(f"{lab:>20}" for lab, _, _ in EVENT_WINDOWS)
        )
        lines = [header, "-" * len(header)]
        for res in self.results:
            if wanted is not None and res.event_id not in wanted:
                continue
            cells: list[str] = []
            for label, _, _ in EVENT_WINDOWS:
                car = res.car(label)
                t = res.t_stat(label)
                cells.append(
                    f"{car * 100:>9.2f}% ({t:>5.2f})" if car is not None and t is not None else " " * 20
                )
            lines.append(
                f"{res.event_id:<34} {res.instrument_id:<7} {res.day0.isoformat():<11} "
                f"{res.alpha:>9.5f} {res.beta:>6.3f} {res.n_estimation_obs:>5} "
                f"{('YES' if res.confounded else 'no'):<5} " + " ".join(cells)
            )
        return "\n".join(lines)


def build_calendar(
    series: dict[str, PriceSeries],
    benchmark: str,
) -> TradingCalendar:
    """Union of observed sessions across the universe, as discussed in calendar.py."""
    calendars = [
        TradingCalendar.from_dates(sorted(s.closes()), label=ticker)
        for ticker, s in series.items()
        if s.closes()
    ]
    if not calendars:
        raise ValueError("no price series available: cannot build a trading calendar")
    return TradingCalendar.union(calendars)


def _day0_for(event: LedgerEvent, calendar: TradingCalendar) -> date | None:
    try:
        return calendar.first_session_after(event.first_reported_at)
    except Exception:
        return None


def scan_confounders(
    events: Iterable[LedgerEvent],
    calendar: TradingCalendar,
) -> dict[str, ConfoundingScan]:
    """Build one ConfoundingScan per event, against every other ledger event."""
    events = list(events)
    out: dict[str, ConfoundingScan] = {}
    for event in events:
        day0 = _day0_for(event, calendar)
        if day0 is None:
            continue
        neighbours = tuple(
            (other.id, d0)
            for other in events
            if other.id != event.id
            for d0 in [_day0_for(other, calendar)]
            if d0 is not None
        )
        out[event.id] = ConfoundingScan(
            calendar=calendar,
            event_day0=day0,
            neighbours=neighbours,
        )
    return out


def run_event_study(
    *,
    events: Sequence[LedgerEvent],
    series: dict[str, PriceSeries],
    benchmark: str,
    scope: Scope | None = None,
    instruments: Sequence[str] | None = None,
) -> M2Result:
    """Run the full study and produce the coverage table."""
    scope = scope or get_scope()
    calendar = build_calendar(series, benchmark)
    scans = scan_confounders(events, calendar)
    market_prices = series[benchmark].closes()

    universe = list(instruments) if instruments is not None else [t for t in series if t != benchmark]

    results: list[StudyResult] = []
    skipped: list[SkippedPair] = []
    coverage: list[CoverageRow] = []

    for event in events:
        for ticker in universe:
            try:
                scope.check_instrument(ticker)
            except OutOfScope as exc:
                coverage.append(CoverageRow(event.id, ticker, "not_in_scope", exc.reason, exc.detail))
                continue

            outcome = study_pair(
                event_id=event.id,
                instrument_id=ticker,
                first_reported_at=event.first_reported_at,
                calendar=calendar,
                instrument_prices=series[ticker].closes(),
                market_prices=market_prices,
                confounding=scans.get(event.id),
            )
            if isinstance(outcome, SkippedPair):
                skipped.append(outcome)
                coverage.append(
                    CoverageRow(
                        outcome.event_id,
                        outcome.instrument_id,
                        "skipped",
                        outcome.reason.value,
                        outcome.detail,
                        outcome.n_observations,
                    )
                )
            else:
                results.append(outcome)
                coverage.append(
                    CoverageRow(
                        outcome.event_id,
                        outcome.instrument_id,
                        "studied",
                        "",
                        f"day0={outcome.day0.isoformat()} confounded={outcome.confounded}",
                        outcome.n_estimation_obs,
                    )
                )

    return M2Result(
        results=tuple(results),
        skipped=tuple(skipped),
        coverage=tuple(coverage),
        calendar=calendar,
    )


def run_m2(
    *,
    price_csv: str,
    scope: Scope | None = None,
    instruments: Sequence[str] | None = None,
) -> M2Result:
    """M2 end to end: load and gate the ledger, import prices, run the study."""
    from tremor.prices.csv_adapter import CsvPriceAdapter

    scope = scope or get_scope()
    events = load_gated_events(scope=scope)
    adapter = CsvPriceAdapter(price_csv)
    series = adapter.fetch(
        tickers=list(scope.instruments) + [scope.benchmark],
        start=date(2010, 1, 1),
        end=datetime.now(UTC).date(),
    )
    series = {t: s for t, s in series.items() if s.bars}
    return run_event_study(
        events=events,
        series=series,
        benchmark=scope.benchmark,
        scope=scope,
        instruments=instruments,
    )


__all__ = [
    "CoverageRow",
    "M2Result",
    "SkipReason",
    "build_calendar",
    "run_event_study",
    "run_m2",
    "scan_confounders",
]
