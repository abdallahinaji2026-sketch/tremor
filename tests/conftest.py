"""Shared fixtures. Every test gets a fresh in-memory DuckDB with migrations applied."""

from __future__ import annotations

import math
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import duckdb
import pytest
import yaml

from tremor.config.scope import Scope, load_scope
from tremor.db.append import make_temporal
from tremor.db.connection import apply_migrations
from tremor.prices.adapter import PriceBar, PriceSeries
from tremor.schemas.common import LicenseClass
from tremor.study.calendar import TradingCalendar

REPO_ROOT = Path(__file__).resolve().parents[1]

T0 = datetime(2019, 6, 14, 12, 0, tzinfo=UTC)
KNOWN = datetime(2019, 6, 14, 18, 0, tzinfo=UTC)


@pytest.fixture
def con() -> duckdb.DuckDBPyConnection:
    connection = duckdb.connect(":memory:")
    apply_migrations(connection)
    yield connection
    connection.close()


@pytest.fixture(scope="session")
def scope() -> Scope:
    return load_scope(REPO_ROOT / "config" / "scope.yaml")


@pytest.fixture
def temporal():
    return make_temporal(valid_from=T0, known_at=KNOWN)


@pytest.fixture
def scope_yaml() -> dict:
    return yaml.safe_load((REPO_ROOT / "config" / "scope.yaml").read_text(encoding="utf-8"))


@pytest.fixture
def now() -> datetime:
    return datetime.now(UTC)


# ---------------------------------------------------------------------------
# Synthetic market data
#
# Tests must not depend on a live market feed: a data outage would look like a code
# failure. The calendar below is weekdays minus a hardcoded US holiday set, which is
# a defensible stand-in for NYSE sessions. In production the calendar comes from
# observed price data (see study/calendar.py), never from a hardcoded table.
# ---------------------------------------------------------------------------

US_HOLIDAYS: frozenset[date] = frozenset(
    {
        date(2019, 1, 1),
        date(2019, 4, 19),
        date(2019, 5, 27),
        date(2019, 7, 4),
        date(2019, 9, 2),
        date(2019, 11, 11),
        date(2019, 11, 28),
        date(2019, 12, 25),
        date(2020, 1, 1),
        date(2020, 4, 10),
        date(2020, 5, 25),
        date(2020, 7, 3),
        date(2020, 9, 7),
        date(2020, 11, 11),
        date(2020, 11, 26),
        date(2020, 12, 25),
        date(2021, 1, 1),
        date(2021, 4, 2),
        date(2021, 5, 31),
        date(2021, 7, 5),
        date(2021, 9, 6),
        date(2021, 11, 11),
        date(2021, 11, 25),
        date(2021, 12, 24),
        date(2022, 1, 1),
        date(2022, 4, 15),
        date(2022, 5, 30),
        date(2022, 7, 4),
        date(2022, 9, 5),
        date(2022, 11, 11),
        date(2022, 11, 24),
        date(2022, 12, 26),
        date(2023, 1, 1),
        date(2023, 4, 7),
        date(2023, 5, 29),
        date(2023, 7, 4),
        date(2023, 9, 4),
        date(2023, 11, 11),
        date(2023, 11, 23),
        date(2023, 12, 25),
        date(2024, 1, 1),
        date(2024, 4, 19),
        date(2024, 5, 27),
        date(2024, 7, 4),
        date(2024, 9, 2),
        date(2024, 11, 11),
        date(2024, 11, 28),
        date(2024, 12, 25),
        date(2025, 1, 1),
        date(2025, 4, 18),
        date(2025, 5, 26),
        date(2025, 7, 4),
        date(2025, 9, 1),
        date(2025, 11, 11),
        date(2025, 11, 27),
        date(2025, 12, 25),
    }
)


def synthetic_sessions(start: date, end: date) -> list[date]:
    """Weekdays minus holidays."""
    out: list[date] = []
    day = start
    while day <= end:
        if day.weekday() < 5 and day not in US_HOLIDAYS:
            out.append(day)
        day += timedelta(days=1)
    return out


def synthetic_closes(
    sessions: list[date],
    *,
    annual_vol: float,
    annual_drift: float = 0.05,
    benchmark_correlation: float = 0.0,
    benchmark_returns: dict[date, float] | None = None,
    jumps: dict[date, float] | None = None,
    phase: float = 0.0,
) -> dict[date, float]:
    """A deterministic price path: no RNG, so failures are reproducible everywhere."""
    rho = max(0.0, min(0.95, benchmark_correlation))
    price = 100.0
    out: dict[date, float] = {}
    for i, day in enumerate(sessions):
        if i == 0:
            out[day] = price
            continue
        # deterministic quasi-shock sequence, decorrelated by phase offset
        shock = math.sin((i + phase) * 2.399963229728653)
        idio = (annual_vol / math.sqrt(252)) * shock
        if benchmark_returns is not None:
            ret = rho * benchmark_returns.get(day, 0.0) + math.sqrt(1 - rho * rho) * idio
        else:
            ret = annual_vol / math.sqrt(252) * shock
        ret += annual_drift / 252
        if jumps and day in jumps:
            ret += jumps[day]
        price *= math.exp(ret)
        out[day] = price
    return out


def make_series(
    ticker: str,
    sessions: list[date],
    closes: dict[date, float],
    *,
    license_class: LicenseClass = LicenseClass.RESEARCH_ONLY,
) -> PriceSeries:
    bars = tuple(PriceBar(ticker=ticker, ts=day, close=closes[day]) for day in sessions if day in closes)
    return PriceSeries(
        ticker=ticker,
        bars=bars,
        listing_start=bars[0].ts if bars else None,
        listing_end=bars[-1].ts if bars else None,
        has_gaps=False,
        license_class=license_class,
        source="synthetic",
    )


@pytest.fixture
def sessions() -> list[date]:
    return synthetic_sessions(date(2018, 1, 1), date(2025, 12, 31))


@pytest.fixture
def calendar(sessions: list[date]) -> TradingCalendar:
    return TradingCalendar.from_dates(sessions, label="synthetic")


@pytest.fixture
def benchmark_series(sessions: list[date]) -> PriceSeries:
    closes = synthetic_closes(sessions, annual_vol=0.16, benchmark_correlation=0.0, phase=0.0)
    return make_series("SPY", sessions, closes)


@pytest.fixture
def price_panel(sessions: list[date], benchmark_series: PriceSeries) -> dict[str, PriceSeries]:
    """SPY plus four differently-behaved proxies, with varied market correlation."""
    closes_spy = benchmark_series.closes()
    ordered = sorted(closes_spy)
    b_returns = {
        day: math.log(closes_spy[day] / closes_spy[prev])
        for prev, day in zip(ordered, ordered[1:], strict=False)
    }
    panel: dict[str, PriceSeries] = {"SPY": benchmark_series}
    specs: dict[str, tuple[float, float, float]] = {
        # ticker: (annual_vol, correlation_with_spy, phase)
        "BNO": (0.35, 0.55, 0.7),
        "GLD": (0.13, 0.05, 1.3),
        "ZIM": (0.45, 0.25, 2.1),
        "TLT": (0.08, -0.30, 3.4),
    }
    for ticker, (vol, corr, phase) in specs.items():
        closes = synthetic_closes(
            sessions,
            annual_vol=vol,
            annual_drift=0.04,
            benchmark_correlation=corr,
            benchmark_returns=b_returns,
            phase=phase,
        )
        panel[ticker] = make_series(ticker, sessions, closes)
    return panel


@pytest.fixture
def ledger_events():
    from tremor.ledger.loader import load_gated_events

    return load_gated_events()
