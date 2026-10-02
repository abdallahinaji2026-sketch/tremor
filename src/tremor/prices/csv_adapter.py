"""CSV price adapter. Format: one row per (ticker, date), long or wide.

Wide:  ticker,date,close[,open,high,low,volume]
Long:  date,ticker,close[,open,high,low,volume]

This is the import path for whatever a commercial provider exports, so it carries
`license_class` as a constructor argument rather than hardcoding one.
"""

from __future__ import annotations

import csv
from collections.abc import Iterable
from datetime import UTC, date, datetime
from pathlib import Path

from tremor.prices.adapter import (
    BasePriceAdapter,
    PriceBar,
    PriceSeries,
)
from tremor.schemas.common import LicenseClass


def _parse_date(value: str) -> date:
    text = value.strip()
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%d/%m/%Y", "%m/%d/%Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return datetime.fromisoformat(text).date()


def _parse_float(value: str | None) -> float | None:
    if value is None:
        return None
    text = value.strip()
    if not text or text.upper() in {"NA", "N/A", "NAN", "NULL", "-"}:
        return None
    return float(text)


class CsvPriceAdapter(BasePriceAdapter):
    """Daily bars from a CSV file. Idempotent and fully offline."""

    name = "csv"

    def __init__(
        self,
        path: Path | str,
        *,
        license_class: LicenseClass = LicenseClass.RESEARCH_ONLY,
        source: str = "csv-import",
    ) -> None:
        self.path = Path(path)
        self.license_class = license_class
        self.source = source

    def _read_rows(self) -> list[dict[str, str]]:
        if not self.path.exists():
            raise PriceAdapterFileMissing(str(self.path))
        with self.path.open(newline="", encoding="utf-8") as handle:
            return list(csv.DictReader(handle))

    def _fetch_series(self, ticker: str, start: date, end: date) -> PriceSeries:
        rows = [r for r in self._read_rows() if (r.get("ticker") or r.get("symbol") or "").upper() == ticker]
        bars: list[PriceBar] = []
        for row in rows:
            ts = _parse_date(row["date"])
            if not (start <= ts <= end):
                continue
            close = _parse_float(row.get("close") or row.get("adj_close") or row.get("c"))
            if close is None:
                # A row without a close is not a bar. Skip it; never substitute.
                continue
            bars.append(
                PriceBar(
                    ticker=ticker,
                    ts=ts,
                    close=close,
                    open=_parse_float(row.get("open")),
                    high=_parse_float(row.get("high")),
                    low=_parse_float(row.get("low")),
                    volume=_parse_float(row.get("volume")),
                )
            )
        bars.sort(key=lambda b: b.ts)
        return PriceSeries(
            ticker=ticker,
            bars=tuple(bars),
            listing_start=bars[0].ts if bars else None,
            listing_end=bars[-1].ts if bars else None,
            has_gaps=has_calendar_gaps([b.ts for b in bars]),
            license_class=self.license_class,
            source=self.source,
        )

    def tickers(self) -> list[str]:
        rows = self._read_rows()
        found = {(r.get("ticker") or r.get("symbol") or "").upper() for r in rows}
        return sorted(t for t in found if t)


class PriceAdapterFileMissing(RuntimeError):
    """The CSV path does not exist."""


def has_calendar_gaps(days: list[date]) -> bool:
    """Flag a series that skips a weekday (a likely missing-data hole, not a holiday).

    We cannot know the exchange calendar before we have any prices, so this is a
    heuristic on weekday gaps only. The authoritative gap check is M2's calendar
    module, which uses observed sessions.
    """
    if len(days) < 2:
        return False
    ordered = sorted(days)
    for prev, cur in zip(ordered, ordered[1:], strict=False):
        delta = (cur - prev).days
        if delta >= 3 and prev.weekday() < 4 and cur.weekday() >= 0:
            # a Fri->Mon or later gap: check the missing weekday was not a weekend
            missing_weekdays = [(prev.toordinal() + i) % 7 for i in range(1, delta)]
            if any(w < 5 for w in missing_weekdays):
                return True
    return False


def write_csv(path: Path | str, series_map: dict[str, Iterable[PriceBar]]) -> Path:
    """Convenience for tests and manual imports."""
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["ticker", "date", "close", "open", "high", "low", "volume"])
        for ticker, bars in series_map.items():
            for bar in bars:
                writer.writerow(
                    [
                        ticker,
                        bar.ts.isoformat(),
                        bar.close,
                        bar.open,
                        bar.high,
                        bar.low,
                        bar.volume,
                    ]
                )
    return out


def utc_today() -> date:
    return datetime.now(UTC).date()


__all__ = [
    "CsvPriceAdapter",
    "PriceAdapterFileMissing",
    "has_calendar_gaps",
    "utc_today",
    "write_csv",
]
