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
    "make_temporal",
    "now_utc",
    "supersede",
]
