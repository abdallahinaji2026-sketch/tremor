"""Unit tests for the scope-gated chart payload loader."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tremor.charts import ChartDataError, load_chart_payload
from tremor.charts.data import FIELDS, PRICES_CSV
from tremor.config.scope import get_scope


def test_all_curated_tickers_are_in_scope_and_present() -> None:
    payload = load_chart_payload()
    scope = get_scope()
    assert set(payload.tickers) <= set(scope.instruments)
    assert len(payload.tickers) == len(scope.instruments)  # CSV covers every in-scope instrument
    assert len(payload.tickers) == 15


def test_payload_is_index_aligned() -> None:
    payload = load_chart_payload()
    n = len(payload.dates)
    assert n > 2000
    assert payload.dates == tuple(sorted(payload.dates))
    for ticker in payload.tickers:
        series = payload.series[ticker]
        for field in FIELDS:
            assert len(series[field]) == n, f"{ticker}.{field}"


def test_missing_bars_stay_null_never_zero() -> None:
    payload = load_chart_payload()
    zim = payload.series["ZIM"]
    # ZIM listed 2021-01-28: every earlier bar must be null, never a fabricated value.
    assert zim["close"][0] is None
    first_idx = next(i for i, v in enumerate(zim["close"]) if v is not None)
    assert payload.dates[first_idx] >= "2021-01-28"
    with_zero = [v for v in zim["close"] if v == 0]
    assert with_zero == []


def test_license_inherits_most_restrictive() -> None:
    payload = load_chart_payload()
    scope = get_scope()
    assert payload.license_class.value == "research_only"
    assert payload.license_class == max((scope.instruments[t].license_class for t in payload.tickers))


def test_values_are_rounded_and_volume_is_integer() -> None:
    payload = load_chart_payload()
    for ticker in payload.tickers:
        series = payload.series[ticker]
        for field in ("open", "high", "low", "close"):
            for v in series[field]:
                if v is None:
                    continue
                assert round(v, 4) == v
                assert v > 0
        for v in series["volume"]:
            assert v is None or isinstance(v, int)


def test_snapshot_rows_match_csv() -> None:
    import csv

    payload = load_chart_payload()
    by_ticker: dict[str, int] = {}
    with PRICES_CSV.open(newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            ticker = row["ticker"].strip().upper()
            by_ticker[ticker] = by_ticker.get(ticker, 0) + 1
    for ticker, count in by_ticker.items():
        series = payload.series[ticker]
        non_null = sum(1 for v in series["close"] if v is not None)
        assert non_null == count, ticker


def test_out_of_scope_ticker_is_refused(tmp_path: Path) -> None:
    csv_file = tmp_path / "prices.csv"
    csv_file.write_text("ticker,date,close,open,high,low,volume\nFAKE,2024-01-02,10,10,11,9,1\n", encoding="utf-8")
    with pytest.raises(ChartDataError, match="out-of-scope"):
        load_chart_payload(csv_file)


def test_missing_snapshot_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ChartDataError, match="not found"):
        load_chart_payload(tmp_path / "nope.csv")


def test_empty_snapshot_is_refused(tmp_path: Path) -> None:
    csv_file = tmp_path / "prices.csv"
    csv_file.write_text("ticker,date,close\n", encoding="utf-8")
    with pytest.raises(ChartDataError, match="no price rows"):
        load_chart_payload(csv_file)


def test_missing_required_column_is_refused(tmp_path: Path) -> None:
    csv_file = tmp_path / "prices.csv"
    csv_file.write_text("ticker,date,open\nBNO,2024-01-02,10\n", encoding="utf-8")
    with pytest.raises(ChartDataError, match="missing column"):
        load_chart_payload(csv_file)


def test_to_js_emits_a_script_assignable_json_payload() -> None:
    payload = load_chart_payload()
    js = payload.to_js()
    assert js.startswith("window.TREMOR_PRICES = ")
    data = json.loads(js[len("window.TREMOR_PRICES = ") :].rstrip().rstrip(";"))
    assert data["tickers"] == list(payload.tickers)
    assert data["license_class"] == "research_only"
    assert data["source"].startswith("data/curated/prices.csv")