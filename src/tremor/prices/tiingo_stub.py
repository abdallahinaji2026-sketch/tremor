"""Commercial price provider STUB — Tiingo and EODHD.

Deliberately not implemented. You fill these in when you have a key and a plan.

`license_class` is already declared `commercial_ok` on the class, because that is
what a paid commercial feed grants. Do NOT change it to make a test pass: if a
provider's terms are not actually commercial, the class is wrong and the gate should
refuse publication.

The stubs raise rather than returning empty, so nothing silently proceeds with no
data and reports a clean coverage table.
"""

from __future__ import annotations

import os
from datetime import date

from tremor.prices.adapter import BasePriceAdapter, PriceSeries
from tremor.schemas.common import LicenseClass


class CommercialProviderNotConfigured(RuntimeError):
    """The stub was called. Implement it, or use a research_only adapter."""


class _CommercialStub(BasePriceAdapter):
    license_class = LicenseClass.COMMERCIAL_OK

    def __init__(self, *, api_key_env: str, source: str) -> None:
        self.api_key_env = api_key_env
        self.source = source

    def _fetch_series(self, ticker: str, start: date, end: date) -> PriceSeries:
        raise CommercialProviderNotConfigured(
            f"{self.source} is a stub. Set {self.api_key_env} and implement "
            f"{type(self).__name__}._fetch_series. "
            "Until then, no publication is possible from this source."
        )

    def api_key(self) -> str | None:
        return os.environ.get(self.api_key_env)


class TiingoPriceAdapter(_CommercialStub):
    name = "tiingo"

    def __init__(self) -> None:
        super().__init__(api_key_env="TIINGO_API_KEY", source="tiingo")


class EodhdPriceAdapter(_CommercialStub):
    name = "eodhd"

    def __init__(self) -> None:
        super().__init__(api_key_env="EODHD_API_KEY", source="eodhd")


__all__ = [
    "CommercialProviderNotConfigured",
    "EodhdPriceAdapter",
    "TiingoPriceAdapter",
]
