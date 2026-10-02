"""Price adapters: one interface, a CSV importer, yfinance (research only), and
commercial stubs."""

from __future__ import annotations

from tremor.prices.adapter import (
    BasePriceAdapter,
    ListingNotVerified,
    PriceAdapter,
    PriceAdapterError,
    PriceBar,
    PriceSeries,
)
from tremor.prices.csv_adapter import CsvPriceAdapter
from tremor.prices.tiingo_stub import (
    CommercialProviderNotConfigured,
    EodhdPriceAdapter,
    TiingoPriceAdapter,
)

__all__ = [
    "BasePriceAdapter",
    "CommercialProviderNotConfigured",
    "CsvPriceAdapter",
    "EodhdPriceAdapter",
    "ListingNotVerified",
    "PriceAdapter",
    "PriceAdapterError",
    "PriceBar",
    "PriceSeries",
    "TiingoPriceAdapter",
]


def yfinance_adapter():
    """Lazily import so yfinance stays an optional dependency."""
    from tremor.prices.yfinance_adapter import YFinancePriceAdapter

    return YFinancePriceAdapter()
