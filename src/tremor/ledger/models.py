"""Ledger models: the YAML shape of a curated event, before it becomes an Event."""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import yaml
from pydantic import Field, model_validator

from tremor.schemas.common import (
    ActorClass,
    EventType,
    LicenseClass,
    TimePrecision,
    TremorModel,
    VerificationStatus,
    most_restrictive,
)

#: A ledger event is only as trustworthy as its weakest source. The event inherits
#: the most restrictive class of its sources, per rule 3.
LEDGER_MIN_SOURCES = 2


class LedgerSource(TremorModel):
    id: str
    title: str
    publisher: str | None = None
    url: str | None = None
    license_class: LicenseClass
    retrieved_at: datetime | None = None

    def as_row(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "publisher": self.publisher,
            "url": self.url,
            "retrieved_at": self.retrieved_at,
            "license_class": self.license_class.value,
        }


class LedgerEvent(TremorModel):
    """One curated event, exactly as the YAML declares it."""

    id: str
    event_type: EventType
    subtype: str
    chokepoint_id: str
    occurred_at: datetime
    occurred_at_precision: TimePrecision = TimePrecision.UNKNOWN
    first_reported_at: datetime
    first_reported_precision: TimePrecision = TimePrecision.MINUTE
    actor_class: ActorClass = ActorClass.UNKNOWN
    title: str
    vessels: tuple[str, ...] = ()
    campaign_id: str | None = None
    is_out_of_slice: bool = False
    verification_status: VerificationStatus = VerificationStatus.PENDING
    #: `unverified` means the founder has not yet checked the dates. Not decorative.
    date_confidence: str = "unverified"
    #: Required in practice, not optional: a curated event without a note about
    #: what else was happening is not curated.
    confound_notes: str = Field(min_length=1)
    sources: tuple[LedgerSource, ...] = Field(min_length=LEDGER_MIN_SOURCES)

    @model_validator(mode="after")
    def _check_sources_and_timing(self) -> LedgerEvent:
        if len(self.sources) < LEDGER_MIN_SOURCES:
            raise ValueError(f"{self.id}: needs >= {LEDGER_MIN_SOURCES} sources, got {len(self.sources)}")
        ids = [s.id for s in self.sources]
        if len(set(ids)) != len(ids):
            raise ValueError(f"{self.id}: duplicate source ids {ids}")
        if self.first_reported_at < self.occurred_at:
            gap = self.occurred_at - self.first_reported_at
            if gap > timedelta(hours=12):
                raise ValueError(f"{self.id}: first_reported_at precedes occurred_at by {gap}")
        return self

    @property
    def license_class(self) -> LicenseClass:
        return most_restrictive([s.license_class for s in self.sources])

    @property
    def source_ids(self) -> tuple[str, ...]:
        return tuple(s.id for s in self.sources)

    def day0_anchor(self) -> datetime:
        return self.first_reported_at


class LedgerFile(TremorModel):
    version: int = 1
    slice: str
    events: tuple[LedgerEvent, ...]
    sanity_cases: tuple[LedgerEvent, ...] = ()


class LedgerError(ValueError):
    """The ledger file is malformed, or fails a curation rule."""


def load_ledger(path: Path | str) -> LedgerFile:
    """Parse and validate the curated ledger. Raises LedgerError on any problem."""
    path = Path(path)
    if not path.exists():
        raise LedgerError(f"ledger not found: {path}")
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    try:
        ledger = LedgerFile.model_validate(raw)
    except Exception as exc:  # pydantic ValidationError
        raise LedgerError(f"{path.name}: {exc}") from exc

    seen: set[str] = set()
    for event in ledger.events:
        if event.id in seen:
            raise LedgerError(f"duplicate ledger event id: {event.id}")
        seen.add(event.id)
        if event.is_out_of_slice:
            raise LedgerError(f"{event.id}: an out-of-slice event must live in `sanity_cases`, not `events`")
    return ledger


def load_events(path: Path | str) -> list[LedgerEvent]:
    return list(load_ledger(path).events)


def load_sanity_cases(path: Path | str) -> list[LedgerEvent]:
    return list(load_ledger(path).sanity_cases)


def date_confidence_counts(events: list[LedgerEvent]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for event in events:
        counts[event.date_confidence] = counts.get(event.date_confidence, 0) + 1
    return counts


__all__ = [
    "LEDGER_MIN_SOURCES",
    "LedgerError",
    "LedgerEvent",
    "LedgerFile",
    "LedgerSource",
    "date_confidence_counts",
    "load_events",
    "load_ledger",
    "load_sanity_cases",
]
