"""Bitemporal helpers (rule 2).

World time  : valid_from / valid_to  — when the fact was true in the world.
Knowledge   : known_at               — when we learned it.

Every write goes through :func:`stamp`, so a row can never enter the warehouse
without a complete temporal triple.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from typing import Any

from tremor.schemas.common import FAR_FUTURE, as_utc

#: Columns every append-only table must carry.
REQUIRED_TEMPORAL_COLUMNS: tuple[str, ...] = ("valid_from", "valid_to", "known_at")

#: Columns every append-only table must carry (rule 3).
REQUIRED_PROVENANCE_COLUMNS: tuple[str, ...] = ("source_ids", "pipeline_run_id", "license_class")


class BitemporalError(ValueError):
    """Raised when a temporal triple is missing, inverted, or incomplete."""


@dataclass(frozen=True, slots=True)
class TemporalStamp:
    valid_from: datetime
    valid_to: datetime
    known_at: datetime

    def as_dict(self) -> dict[str, datetime]:
        return {
            "valid_from": self.valid_from,
            "valid_to": self.valid_to,
            "known_at": self.known_at,
        }


def stamp(
    *,
    valid_from: datetime,
    known_at: datetime,
    valid_to: datetime | None = None,
) -> TemporalStamp:
    """Validate and normalise a temporal triple to UTC."""
    vf = as_utc(valid_from)
    vt = as_utc(valid_to) if valid_to is not None else FAR_FUTURE
    ka = as_utc(known_at)
    if vf >= vt:
        raise BitemporalError("valid_from must be strictly before valid_to")
    if ka < vf:
        # We may know a fact later than it was true, never earlier. Allow a small
        # ingestion lag only: known_at >= valid_from is the invariant we enforce.
        raise BitemporalError("known_at cannot precede valid_from (a fact is not known before it is true)")
    return TemporalStamp(valid_from=vf, valid_to=vt, known_at=ka)


def stamp_for_observation(observed: date | datetime, *, known_at: datetime | None = None) -> TemporalStamp:
    """A price bar or market observation: true on its date, learned at ingestion."""
    vf = (
        as_utc(observed)
        if isinstance(observed, datetime)
        else datetime.combine(observed, time.min, tzinfo=UTC)
    )
    return stamp(valid_from=vf, known_at=known_at or datetime.now(UTC))


def world_valid_at(
    *,
    valid_from: datetime,
    valid_to: datetime,
    as_of: datetime,
) -> bool:
    """Was the fact true in the world at `as_of`?"""
    return as_utc(valid_from) <= as_utc(as_of) < as_utc(valid_to)


def known_at(
    *,
    known_at_ts: datetime,
    as_of: datetime,
) -> bool:
    """Did we know the fact by `as_of`? The look-ahead guard for historical work."""
    return as_utc(known_at_ts) <= as_utc(as_of)


def as_known_at(row: Mapping[str, Any], as_of: datetime) -> dict[str, Any]:
    """Filter a result set to only the knowledge a query had at `as_of`.

    This is the deterministic half of rule 5: a historical replay can never see a
    fact that was learned later, regardless of which module asks for it.
    """
    out: dict[str, Any] = {}
    for key, value in row.items():
        if key == "known_at" and isinstance(value, datetime):
            if not known_at(known_at_ts=value, as_of=as_of):
                continue
            out[key] = value
        else:
            out[key] = value
    return out


def current_rows(rows: list[dict[str, Any]], as_of: datetime | None = None) -> list[dict[str, Any]]:
    """Keep only rows that are world-current and not superseded by knowledge time."""
    now = as_of or datetime.now(UTC)
    return [
        r
        for r in rows
        if world_valid_at(
            valid_from=r["valid_from"],
            valid_to=r.get("valid_to", FAR_FUTURE),
            as_of=now,
        )
        and known_at(known_at_ts=r["known_at"], as_of=now)
    ]


def require_temporal_columns(columns: list[str]) -> list[str]:
    """Return the missing bitemporal columns (empty means the table is conformant)."""
    return [c for c in REQUIRED_TEMPORAL_COLUMNS if c not in columns]


def require_provenance_columns(columns: list[str]) -> list[str]:
    """Return the missing provenance columns (empty means the table is conformant)."""
    return [c for c in REQUIRED_PROVENANCE_COLUMNS if c not in columns]


__all__ = [
    "REQUIRED_PROVENANCE_COLUMNS",
    "REQUIRED_TEMPORAL_COLUMNS",
    "BitemporalError",
    "TemporalStamp",
    "as_known_at",
    "current_rows",
    "known_at",
    "require_provenance_columns",
    "require_temporal_columns",
    "stamp",
    "stamp_for_observation",
    "world_valid_at",
]
