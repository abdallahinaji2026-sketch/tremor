"""PriceAdapter: interface contract, CSV import, yfinance tagging, commercial stubs."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from tremor.prices.adapter import (
    BasePriceAdapter,
    PriceAdapter,
    PriceAdapterError,
    PriceBar,
    PriceSeries,
)
from tremor.prices.csv_adapter import CsvPriceAdapter, PriceAdapterFileMissing, write_csv
from tremor.prices.tiingo_stub import (
    CommercialProviderNotConfigured,
    EodhdPriceAdapter,
    TiingoPriceAdapter,
)
from tremor.schemas.common import LicenseClass


def test_price_adapter_protocol_is_satisfied_by_base() -> None:
    class Dummy(BasePriceAdapter):
        name = "dummy"

        def _fetch_series(self, ticker, start, end):
            return PriceSeries(ticker, (), None, None, False, LicenseClass.RESEARCH_ONLY, "dummy")

    assert isinstance(Dummy(), PriceAdapter)


def test_price_bar_rejects_non_positive_close() -> None:
    with pytest.raises(PriceAdapterError):
        PriceBar(ticker="BNO", ts=date(2020, 1, 1), close=0.0)


def test_price_bar_rejects_negative_close() -> None:
    with pytest.raises(PriceAdapterError):
        PriceBar(ticker="BNO", ts=date(2020, 1, 1), close=-1.0)


def test_empty_series_is_returned_not_faked() -> None:
    """A ticker with no data comes back empty; downstream turns that into a skip."""
    series = PriceSeries(
        ticker="NOPE",
        bars=(),
        listing_start=None,
        listing_end=None,
        has_gaps=False,
        license_class=LicenseClass.RESEARCH_ONLY,
        source="x",
    )
    assert series.is_empty
    assert series.closes() == {}


def test_fetch_rejects_reversed_date_range() -> None:
    class Dummy(BasePriceAdapter):
        def _fetch_series(self, ticker, start, end):
            return PriceSeries(ticker, (), None, None, False, LicenseClass.RESEARCH_ONLY, "d")

    with pytest.raises(PriceAdapterError):
        Dummy().fetch(["BNO"], date(2020, 1, 2), date(2020, 1, 1))


# -- CSV adapter -------------------------------------------------------------------------


@pytest.fixture
def csv_path(tmp_path: Path) -> Path:
    bars = [
        PriceBar("BNO", date(2020, 1, 2), 50.0, 49.0, 51.0, 48.0, 1000.0),
        PriceBar("BNO", date(2020, 1, 3), 51.0),
        PriceBar("SPY", date(2020, 1, 2), 300.0),
        PriceBar("SPY", date(2020, 1, 3), 301.0),
    ]
    return write_csv(tmp_path / "prices.csv", {"BNO": bars[:2], "SPY": bars[2:]})


def test_csv_adapter_reads_closes(csv_path: Path) -> None:
    series = CsvPriceAdapter(csv_path).fetch(["BNO"], date(2020, 1, 1), date(2020, 12, 31))
    assert series["BNO"].closes() == {date(2020, 1, 2): 50.0, date(2020, 1, 3): 51.0}


def test_csv_adapter_respects_date_bounds(csv_path: Path) -> None:
    series = CsvPriceAdapter(csv_path).fetch(["BNO"], date(2020, 1, 3), date(2020, 12, 31))
    assert list(series["BNO"].closes()) == [date(2020, 1, 3)]


def test_csv_adapter_lists_tickers(csv_path: Path) -> None:
    assert CsvPriceAdapter(csv_path).tickers() == ["BNO", "SPY"]


def test_csv_adapter_defaults_to_research_only(csv_path: Path) -> None:
    series = CsvPriceAdapter(csv_path).fetch(["BNO"], date(2020, 1, 1), date(2020, 12, 31))
    assert series["BNO"].license_class is LicenseClass.RESEARCH_ONLY


def test_csv_adapter_license_is_configurable(csv_path: Path) -> None:
    adapter = CsvPriceAdapter(csv_path, license_class=LicenseClass.COMMERCIAL_OK)
    series = adapter.fetch(["BNO"], date(2020, 1, 1), date(2020, 12, 31))
    assert series["BNO"].license_class is LicenseClass.COMMERCIAL_OK


def test_csv_adapter_returns_empty_for_unknown_ticker(csv_path: Path) -> None:
    series = CsvPriceAdapter(csv_path).fetch(["ZZZZ"], date(2020, 1, 1), date(2020, 12, 31))
    assert series["ZZZZ"].is_empty


def test_csv_adapter_missing_file_raises(tmp_path: Path) -> None:
    with pytest.raises(PriceAdapterFileMissing):
        CsvPriceAdapter(tmp_path / "nope.csv").fetch(["BNO"], date(2020, 1, 1), date(2020, 1, 2))


def test_csv_adapter_skips_rows_without_a_close(tmp_path: Path) -> None:
    path = tmp_path / "gaps.csv"
    path.write_text(
        "ticker,date,close\nBNO,2020-01-02,50.0\nBNO,2020-01-03,\nBNO,2020-01-06,52.0\n",
        encoding="utf-8",
    )
    series = CsvPriceAdapter(path).fetch(["BNO"], date(2020, 1, 1), date(2020, 12, 31))
    assert list(series["BNO"].closes()) == [date(2020, 1, 2), date(2020, 1, 6)]


def test_csv_adapter_parses_alternative_date_formats(tmp_path: Path) -> None:
    path = tmp_path / "fmt.csv"
    path.write_text("ticker,date,close\nBNO,2020/01/02,50.0\nBNO,01/03/2020,51.0\n", encoding="utf-8")
    series = CsvPriceAdapter(path).fetch(["BNO"], date(2020, 1, 1), date(2020, 12, 31))
    assert len(series["BNO"].bars) == 2


# -- yfinance ----------------------------------------------------------------------------


def test_yfinance_adapter_declares_research_only() -> None:
    from tremor.prices.yfinance_adapter import YFinancePriceAdapter

    adapter = YFinancePriceAdapter()
    assert adapter.license_class is LicenseClass.RESEARCH_ONLY
    assert adapter.name == "yfinance"


def test_yfinance_data_can_never_be_published() -> None:
    from tremor.db.license import PublishRefused, assert_publishable, derive_license
    from tremor.prices.yfinance_adapter import YFinancePriceAdapter

    prices = derive_license("price_bar", [YFinancePriceAdapter.license_class])
    reaction = derive_license("reaction", [prices.license_class, LicenseClass.COMMERCIAL_OK])
    with pytest.raises(PublishRefused):
        assert_publishable([{"id": "r1", "license_class": reaction.license_class.value}])


# -- commercial stubs --------------------------------------------------------------------


@pytest.mark.parametrize("cls", [TiingoPriceAdapter, EodhdPriceAdapter])
def test_commercial_stubs_raise_rather_than_return_empty(cls) -> None:
    """An unimplemented commercial source must not look like clean, empty data."""
    adapter = cls()
    with pytest.raises(CommercialProviderNotConfigured):
        adapter.fetch(["BNO"], date(2020, 1, 1), date(2020, 12, 31))


@pytest.mark.parametrize("cls", [TiingoPriceAdapter, EodhdPriceAdapter])
def test_commercial_stubs_declare_commercial_ok(cls) -> None:
    assert cls().license_class is LicenseClass.COMMERCIAL_OK
