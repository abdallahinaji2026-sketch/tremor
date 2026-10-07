"""Chart data: scope-gated daily OHLCV bars for the static chart pages.

Rules enforced here:
- Scope gate: every ticker must be listed in `config/scope.yaml`; an unknown
  ticker is a refusal, never a silent drop.
- No live fetch at runtime: charts read the curated snapshot
  `data/curated/prices.csv` only.
- Derived-data license inheritance: the payload's license class is the MOST
  RESTRICTIVE class of the instruments it was built from. With the current
  feed that is `research_only`, which is why chart pages are excluded from
  `shareable` site builds (see `tremor.site.build`).
- No fabricated bars: a value missing from the CSV stays `null` in the
  payload; arrays are index-aligned to the union of trading dates.
"""

from __future__ import annotations

import csv
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from tremor.config.scope import Scope, get_scope
from tremor.schemas.common import LicenseClass, most_restrictive

#: Curated snapshot produced by `tremor prices fetch` (M2 adapter pipeline).
PRICES_CSV = Path(__file__).resolve().parents[3] / "data" / "curated" / "prices.csv"

#: Decimal places kept for price fields (source values carry float artifacts).
PRICE_DECIMALS = 4

#: Every field a chart page can draw or a formula can reference.
FIELDS: tuple[str, ...] = ("open", "high", "low", "close", "volume")

_REQUIRED_FIELDS = ("close",)


class ChartDataError(RuntimeError):
    """Raised when the curated snapshot cannot back a chart payload."""


@dataclass(frozen=True, slots=True)
class ChartPayload:
    """Index-aligned OHLCV arrays for every in-scope ticker with data."""

    dates: tuple[str, ...]
    tickers: tuple[str, ...]
    series: dict[str, dict[str, Any]]
    license_class: LicenseClass
    source: str

    @property
    def as_dict(self) -> dict[str, Any]:
        return {
            "dates": list(self.dates),
            "tickers": list(self.tickers),
            "series": self.series,
            "license_class": self.license_class.value,
            "source": self.source,
        }

    def to_js(self, var: str = "TREMOR_PRICES") -> str:
        """Serialize as a script-tag assignment (works under file:// too)."""
        body = json.dumps(self.as_dict, separators=(",", ":"), allow_nan=False)
        return f"window.{var} = {body};\n"


def load_chart_payload(
    path: Path | str = PRICES_CSV,
    scope: Scope | None = None,
) -> ChartPayload:
    """Load the curated CSV into an index-aligned, scope-gated payload."""
    scope = scope or get_scope()
    csv_path = Path(path)
    if not csv_path.exists():
        raise ChartDataError(f"price snapshot not found: {csv_path}")

    rows_by_ticker: dict[str, list[dict[str, str]]] = {}
    with csv_path.open(newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        header = reader.fieldnames or ()
        missing = [f for f in ("ticker", "date", "close") if f not in header]
        if missing:
            raise ChartDataError(f"{csv_path}: missing column(s): {', '.join(missing)}")
        for row in reader:
            ticker = (row.get("ticker") or "").strip().upper()
            if not ticker:
                continue
            rows_by_ticker.setdefault(ticker, []).append(row)

    if not rows_by_ticker:
        raise ChartDataError(f"{csv_path}: no price rows")

    # Scope gate: an out-of-scope ticker is a refusal, not a drop.
    for ticker in rows_by_ticker:
        try:
            scope.check_instrument(ticker)
        except Exception as exc:  # OutOfScope carries reason+detail
            raise ChartDataError(f"{csv_path}: out-of-scope ticker {ticker!r}: {exc}") from exc

    # Union of trading dates, sorted; scope order decides ticker order.
    all_dates = sorted({row["date"].strip() for rows in rows_by_ticker.values() for row in rows})
    if not all_dates:
        raise ChartDataError(f"{csv_path}: no dates")
    date_index = {d: i for i, d in enumerate(all_dates)}
    n = len(all_dates)

    tickers = tuple(t for t in scope.instruments if t in rows_by_ticker)
    series: dict[str, dict[str, Any]] = {}
    for ticker in tickers:
        spec = scope.instruments[ticker]
        arrays: dict[str, list[float | int | None]] = {f: [None] * n for f in FIELDS}
        for row in rows_by_ticker[ticker]:
            date = row["date"].strip()
            i = date_index[date]
            for field in FIELDS:
                raw = (row.get(field) or "").strip()
                if raw == "":
                    continue
                try:
                    value = float(raw)
                except ValueError as exc:
                    raise ChartDataError(f"{csv_path}: {ticker} {date} bad {field} value {raw!r}") from exc
                if field == "volume":
                    arrays[field][i] = int(value)
                else:
                    arrays[field][i] = round(value, PRICE_DECIMALS)
        series[ticker] = {
            "name": spec.name,
            "asset_class": spec.asset_class,
            **arrays,
        }

    license_class = most_restrictive(scope.instruments[t].license_class for t in tickers)
    return ChartPayload(
        dates=tuple(all_dates),
        tickers=tickers,
        series=series,
        license_class=license_class,
        source="data/curated/prices.csv (daily bars via tremor.prices adapter)",
    )


__all__ = ["FIELDS", "PRICE_DECIMALS", "PRICES_CSV", "ChartDataError", "ChartPayload", "load_chart_payload"]
