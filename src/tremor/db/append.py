"""Append-only writer (rule 1).

There is no `update()` and no `delete()` here, by design. A correction is a NEW row
carrying `supersedes_id`; the previous row is never rewritten or removed.

Idempotency: re-running a step must not duplicate rows, so every append goes through
:func:`append_rows`, which skips a row whose natural key + temporal triple already
exists. DuckDB has no `INSERT OR IGNORE` on composite keys, so we check first.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import duckdb

from tremor.db.bitemporal import (
    REQUIRED_PROVENANCE_COLUMNS,
    REQUIRED_TEMPORAL_COLUMNS,
    TemporalStamp,
    require_provenance_columns,
    require_temporal_columns,
    stamp,
)
from tremor.schemas.common import LicenseClass

#: Tables that must never be updated or deleted.
APPEND_ONLY_TABLES: frozenset[str] = frozenset(
    {
        "source_document",
        "pipeline_run",
        "entity",
        "event",
        "instrument",
        "price_bar",
        "claim",
        "exposure_edge",
        "event_exposure",
        "reaction",
        "analog_link",
        "analog_stats",
        "placebo_test",
        "chronology_check",
        "score_run",
        "publication_log",
    }
)

#: Natural key per table, used for idempotency checks.
NATURAL_KEYS: dict[str, tuple[str, ...]] = {
    "source_document": ("id",),
    "pipeline_run": ("id",),
    "entity": ("id",),
    "event": ("id",),
    "instrument": ("id",),
    "price_bar": ("instrument_id", "ts"),
    "claim": ("id",),
    "exposure_edge": ("id",),
    "event_exposure": ("id",),
    "reaction": ("id",),
    "analog_link": ("id",),
    "analog_stats": ("event_id", "instrument_id", "window_label", "pipeline_run_id"),
    "placebo_test": ("event_id", "instrument_id", "window_label", "pipeline_run_id"),
    "chronology_check": ("instrument_id", "window_label", "pipeline_run_id"),
    "score_run": ("id",),
    "publication_log": ("id",),
}


class AppendOnlyViolation(RuntimeError):
    """Raised on any attempt to mutate an existing fact in place."""


@dataclass(frozen=True, slots=True)
class NewFact:
    """A row about to be appended. Immutable by construction."""

    table: str
    values: Mapping[str, Any]
    supersedes_id: str | None = None

    @property
    def id(self) -> str:
        return str(self.values.get("id", ""))


def _jsonable(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.astimezone(UTC).isoformat()
    if isinstance(value, (dict, list, tuple)):
        return json.dumps(value, default=str)
    if hasattr(value, "value") and isinstance(value, LicenseClass):
        return value.value
    return value


def _encode(values: Mapping[str, Any], columns: Sequence[str]) -> list[Any]:
    encoded: list[Any] = []
    for col in columns:
        val = values.get(col)
        if val is None:
            encoded.append(None)
        elif isinstance(val, (list, tuple)):
            encoded.append([str(v) for v in val])
        elif isinstance(val, tuple):
            encoded.append(list(val))
        else:
            encoded.append(_jsonable(val))
    return encoded


def append_rows(
    con: duckdb.DuckDBPyConnection,
    table: str,
    rows: Iterable[Mapping[str, Any]],
    *,
    stamp_values: TemporalStamp | None = None,
    allow_resupersede: bool = False,
) -> int:
    """Append rows idempotently. Returns the number of rows actually written.

    `allow_resupersede` must be set when appending a row with `supersedes_id` set,
    so a deliberate correction is distinguishable from an accidental replay.
    """
    if table not in APPEND_ONLY_TABLES:
        raise AppendOnlyViolation(f"{table} is not a known append-only table")

    materialised = [dict(r) for r in rows]
    if not materialised:
        return 0

    existing_cols = _columns(con, table)
    if require_temporal_columns(existing_cols):
        raise AppendOnlyViolation(f"{table} is missing bitemporal columns")
    if require_provenance_columns(existing_cols):
        raise AppendOnlyViolation(f"{table} is missing provenance columns")
    temporal_cols = REQUIRED_TEMPORAL_COLUMNS
    provenance_cols = REQUIRED_PROVENANCE_COLUMNS
    key_cols = NATURAL_KEYS[table]

    prepared: list[dict[str, Any]] = []
    for row in materialised:
        if stamp_values is not None:
            row.update(stamp_values.as_dict())
        temporal_missing = [c for c in temporal_cols if row.get(c) is None]
        if temporal_missing:
            raise AppendOnlyViolation(f"row missing temporal columns: {temporal_missing}")
        for col in provenance_cols:
            if col not in row or row[col] is None:
                raise AppendOnlyViolation(f"row missing provenance column: {col}")
        supersedes = row.get("supersedes_id")
        if supersedes and not allow_resupersede:
            raise AppendOnlyViolation(
                f"row {row.get('id')} supersedes {supersedes}: pass allow_resupersede=True"
            )
        prepared.append(row)

    to_write: list[dict[str, Any]] = []
    for row in prepared:
        if not _exists(con, table, key_cols, row):
            to_write.append(row)

    if not to_write:
        return 0

    columns = [c for c in existing_cols if c in to_write[0]]
    placeholders = ", ".join("?" for _ in columns)
    column_sql = ", ".join(f'"{c}"' for c in columns)
    for row in to_write:
        con.execute(
            f'INSERT INTO "{table}" ({column_sql}) VALUES ({placeholders})',
            _encode(row, columns),
        )
    return len(to_write)


def _columns(con: duckdb.DuckDBPyConnection, table: str) -> list[str]:
    rows = con.execute(
        "SELECT column_name FROM information_schema.columns WHERE table_name = ? ORDER BY ordinal_position",
        [table],
    ).fetchall()
    return [r[0] for r in rows]


def _exists(
    con: duckdb.DuckDBPyConnection,
    table: str,
    key_cols: tuple[str, ...],
    row: Mapping[str, Any],
) -> bool:
    where = " AND ".join(f'"{c}" IS NOT DISTINCT FROM ?' for c in key_cols)
    params = [row.get(c) for c in key_cols]
    found = con.execute(f'SELECT 1 FROM "{table}" WHERE {where} LIMIT 1', params).fetchone()
    return found is not None


def supersede(
    con: duckdb.DuckDBPyConnection,
    table: str,
    *,
    old_id: str,
    new_row: Mapping[str, Any],
    temporal: TemporalStamp,
) -> int:
    """Correct a fact: append the replacement, close the old row's world-time validity.

    Note the old row is not deleted and its `valid_to` is closed only by inserting a
    NEW row that carries the same natural key with a new `valid_from`. In practice we
    keep both and let `supersedes_id` express the ordering, which is the safer default.
    """
    payload = dict(new_row)
    payload["supersedes_id"] = old_id
    return append_rows(con, table, [payload], stamp_values=temporal, allow_resupersede=True)


def build_analog_stats_rows(
    *,
    target_event_id: str,
    analog_event_ids: list[str],
    n_independent_analogs: int | None,
    results,  # StudyResult sequence for the candidate analog events
    window_label: str = "0+5",
    pipeline_run_id: str,
    known_at: datetime,
    license_class: str = "research_only",
) -> list[dict[str, Any]]:
    """Materialize analog stats per instrument: median/IQR of CAR over the analog set.

    Missing inputs -> status insufficient_data with NULLs, never a default.
    """
    import hashlib
    from datetime import UTC

    by_instrument: dict[str, list[float]] = {}
    for res in results:
        if res.event_id not in analog_event_ids:
            continue
        car = res.car(window_label)
        if car is not None:
            by_instrument.setdefault(res.instrument_id, []).append(car)
    rows: list[dict[str, Any]] = []
    valid_from = known_at
    for instrument_id in sorted({r.instrument_id for r in results if r.event_id in analog_event_ids} | set(by_instrument)):
        cars = sorted(by_instrument.get(instrument_id, []))
        key = f"{target_event_id}|{instrument_id}|{window_label}|{pipeline_run_id}"
        row_id = hashlib.sha256(key.encode()).hexdigest()[:24]
        if len(cars) >= 2:
            mid = len(cars) // 2
            # Standard median: average the two middle values for an even sample.
            # `multi_horizon_medians` uses the same rule, so the stored median and
            # the side-by-side 0+5 column can never disagree in one report row.
            median = cars[mid] if len(cars) % 2 else (cars[mid - 1] + cars[mid]) / 2.0
            low = cars[len(cars) // 4]
            high = cars[(3 * len(cars)) // 4]
            rows.append(
                {
                    "id": row_id,
                    "event_id": target_event_id,
                    "instrument_id": instrument_id,
                    "window_label": window_label,
                    "n": len(cars),
                    "n_independent": n_independent_analogs,
                    "car_median": median,
                    "car_iqr_low": low,
                    "car_iqr_high": high,
                    "status": "ok",
                    "license_class": license_class,
                    "valid_from": valid_from,
                    "valid_to": datetime(9999, 12, 31, tzinfo=UTC),
                    "known_at": known_at,
                    "pipeline_run_id": pipeline_run_id,
                    "source_ids": ["ledger", "prices"],
                }
            )
        else:
            rows.append(
                {
                    "id": row_id,
                    "event_id": target_event_id,
                    "instrument_id": instrument_id,
                    "window_label": window_label,
                    "n": len(cars),
                    "n_independent": n_independent_analogs,
                    "car_median": None,
                    "car_iqr_low": None,
                    "car_iqr_high": None,
                    "status": "insufficient_data",
                    "license_class": license_class,
                    "valid_from": valid_from,
                    "valid_to": datetime(9999, 12, 31, tzinfo=UTC),
                    "known_at": known_at,
                    "pipeline_run_id": pipeline_run_id,
                    "source_ids": ["ledger", "prices"],
                }
            )
    return rows


def make_temporal(
    valid_from: datetime,
    known_at: datetime,
    valid_to: datetime | None = None,
) -> TemporalStamp:
    return stamp(valid_from=valid_from, known_at=known_at, valid_to=valid_to)


def now_utc() -> datetime:
    return datetime.now(UTC)


__all__ = [
    "APPEND_ONLY_TABLES",
    "NATURAL_KEYS",
    "AppendOnlyViolation",
    "NewFact",
    "append_rows",
    "build_analog_stats_rows",
    "make_temporal",
    "now_utc",
    "supersede",
]
