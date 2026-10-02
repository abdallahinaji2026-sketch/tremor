"""yfinance adapter — LOCAL DEVELOPMENT ONLY, license_class=research_only.

Yahoo's terms of service do not grant redistribution rights, so every bar this
adapter returns is tagged `research_only` at the source. Nothing derived from it can
ever be published: the license gate in `tremor.db.license` propagates the class down
to reactions, analogs and scores automatically. That is the point of tagging here
rather than at the call site.

Swap in Tiingo or EODHD for anything you intend to publish.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from tremor.prices.adapter import BasePriceAdapter, PriceBar, PriceSeries
from tremor.schemas.common import LicenseClass


class YFinanceNotInstalled(RuntimeError):
    """yfinance is an optional dev dependency."""


class YFinancePriceAdapter(BasePriceAdapter):
    """Daily bars from Yahoo Finance. Research use only."""

    name = "yfinance"
    license_class = LicenseClass.RESEARCH_ONLY

    def __init__(self, *, source: str = "yfinance") -> None:
        self.source = source
        self._cache: dict[str, Any] = {}

    def _yf(self) -> Any:
        try:
            import yfinance  # noqa: PLC0415
        except ImportError as exc:  # pragma: no cover - optional dep
            raise YFinanceNotInstalled(
                "yfinance is not installed. `uv sync --extra dev --extra prices`, "
                "or use CsvPriceAdapter instead."
            ) from exc
        return yfinance

    def _fetch_series(self, ticker: str, start: date, end: date) -> PriceSeries:
        yf = self._yf()
        # yfinance's end bound is exclusive; add a day so `end` is included.
        end_exclusive = date.fromordinal(end.toordinal() + 1)
        frame = yf.Ticker(ticker).history(start=start.isoformat(), end=end_exclusive.isoformat())
        if frame is None or frame.empty:
            return PriceSeries(
                ticker=ticker,
                bars=(),
                listing_start=None,
                listing_end=None,
                has_gaps=False,
                license_class=self.license_class,
                source=self.source,
            )

        bars: list[PriceBar] = []
        for index, row in frame.iterrows():
            ts = index.date() if hasattr(index, "date") else index
            close = row.get("Close")
            if close is None:
                continue
            bars.append(
                PriceBar(
                    ticker=ticker,
                    ts=ts,
                    close=float(close),
                    open=_opt_float(row.get("Open")),
                    high=_opt_float(row.get("High")),
                    low=_opt_float(row.get("Low")),
                    volume=_opt_float(row.get("Volume")),
                )
            )
        bars.sort(key=lambda b: b.ts)
        return PriceSeries(
            ticker=ticker,
            bars=tuple(bars),
            listing_start=bars[0].ts if bars else None,
            listing_end=bars[-1].ts if bars else None,
            has_gaps=False,
            license_class=self.license_class,
            source=self.source,
        )


def _opt_float(value: Any) -> float | None:
    try:
        if value is None:
            return None
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number == number else None  # drop NaN


__all__ = ["YFinanceNotInstalled", "YFinancePriceAdapter"]
