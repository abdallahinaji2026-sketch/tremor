"""PriceAdapter: the interface every price source implements.

An adapter's job is narrow: given a set of tickers, return daily bars and declare
its own license class. Nothing downstream may know which adapter produced a series,
except through the license class, which is the only thing that matters legally.

License classes are declared by the adapter, not by the caller, so that a
commercial source cannot be accidentally tagged research_only downstream and a dev
source cannot be accidentally published.
"""

from __future__ import annotations

import abc
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from typing import Protocol, runtime_checkable

from tremor.schemas.common import LicenseClass


class PriceAdapterError(RuntimeError):
    """Raised when an adapter cannot serve a request."""


class ListingNotVerified(PriceAdapterError):
    """Raised when an instrument's listing history has not been checked yet."""


@dataclass(frozen=True, slots=True)
class PriceBar:
    """One daily bar. `close` is required; the rest are optional by source."""

    ticker: str
    ts: date
    close: float
    open: float | None = None
    high: float | None = None
    low: float | None = None
    volume: float | None = None

    def __post_init__(self) -> None:
        if self.close <= 0:
            raise PriceAdapterError(f"{self.ticker} {self.ts}: non-positive close {self.close}")

    @property
    def adjusted_close(self) -> float:
        """v1: adjusted_close == close. Kept as a named field so a future split/dividend
        correction is a data change, not a schema change."""
        return self.close


@dataclass(frozen=True, slots=True)
class PriceSeries:
    """Bars for one ticker, plus the listing facts we are willing to assert."""

    ticker: str
    bars: tuple[PriceBar, ...]
    listing_start: date | None
    listing_end: date | None
    has_gaps: bool
    license_class: LicenseClass
    source: str

    def closes(self) -> dict[date, float]:
        return {bar.ts: bar.close for bar in self.bars}

    def __len__(self) -> int:
        return len(self.bars)

    @property
    def is_empty(self) -> bool:
        return not self.bars


@runtime_checkable
class PriceAdapter(Protocol):
    """The interface. Duck-typed, but documented as a Protocol so it is checkable."""

    name: str
    license_class: LicenseClass

    def fetch(
        self,
        tickers: Iterable[str],
        start: date,
        end: date,
    ) -> dict[str, PriceSeries]:
        """Return one PriceSeries per requested ticker, keyed by ticker.

        Implementations must NOT fabricate bars. A ticker with no data comes back
        as an empty PriceSeries, which downstream code treats as a skip reason.
        """
        ...


class BasePriceAdapter(abc.ABC):
    """Shared plumbing: a common ABC that also satisfies the PriceAdapter protocol."""

    name: str = "base"
    license_class: LicenseClass = LicenseClass.RESEARCH_ONLY

    @abc.abstractmethod
    def _fetch_series(self, ticker: str, start: date, end: date) -> PriceSeries:
        """Source-specific fetch. Must return an empty series rather than guessing."""

    def fetch(
        self,
        tickers: Iterable[str],
        start: date,
        end: date,
    ) -> dict[str, PriceSeries]:
        if end < start:
            raise PriceAdapterError(f"end {end} precedes start {start}")
        out: dict[str, PriceSeries] = {}
        for ticker in tickers:
            out[ticker.upper()] = self._fetch_series(ticker.upper(), start, end)
        return out

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<{type(self).__name__} name={self.name!r} license={self.license_class.value}>"


__all__ = [
    "BasePriceAdapter",
    "ListingNotVerified",
    "PriceAdapter",
    "PriceAdapterError",
    "PriceBar",
    "PriceSeries",
]
