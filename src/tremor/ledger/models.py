"""Ledger models: the YAML shape of a curated event, before it becomes an Event."""

from __future__ import annotations

from collections.abc import Iterable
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


def source_type_for(url: str | None) -> str | None:
    """Deterministic source type from a source_url's host. None when no url.

    Derived, never curated — the host suffix decides:
      government  (.gov, .mil)
      academic    (.edu)
      open_web    (everything else)
    """
    from urllib.parse import urlparse

    if not url:
        return None
    host = urlparse(url).netloc.lower().removeprefix("www.")
    if not host:
        return None
    if host.endswith((".gov", ".mil")):
        return "government"
    if host.endswith(".edu"):
        return "academic"
    return "open_web"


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
    #: False until the founder has checked the dates. Not decorative.
    date_verified: bool = False
    #: Optional causal-linkage grouping. Events sharing a cluster_id are one
    #: unfolding situation and must not be treated as independent analogs.
    cluster_id: str | None = None
    #: Optional pointer to the ledger event this one is causally linked to.
    causally_linked_to: str | None = None
    #: Required in practice, not optional: a curated event without a note about
    #: what else was happening is not curated.
    confound_notes: str = Field(min_length=1)
    confounded: bool = False
    confound_reason: str | None = None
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

    @property
    def independent_source_count(self) -> int | None:
        """Distinct domains across source urls. None when no urls are stored."""
        from urllib.parse import urlparse

        domains = set()
        for s in self.sources:
            if s.url:
                domain = urlparse(s.url).netloc.lower().removeprefix("www.")
                if domain:
                    domains.add(domain)
        return len(domains) if domains else None

    @property
    def source_type_count(self) -> int | None:
        """Distinct source TYPES across the source_urls. None when no urls are stored.

        The type is derived from the url host, never curated:
        government (.gov/.mil), academic (.edu), open_web (everything else).
        """
        types = {source_type_for(s.url) for s in self.sources}
        types.discard(None)
        return len(types) if types else None

    @property
    def corroboration(self) -> float | None:
        """The corroboration input for event_confidence_v0, or None -> insufficient_data.

        Derived from `independent_source_count` and `source_type_count`, both of
        which come from `source_urls`. Missing urls mean no corroboration: the
        number is never guessed.
        """
        from tremor.scoring.engine import derive_corroboration

        return derive_corroboration(
            source_count=self.independent_source_count,
            source_type_count=self.source_type_count,
        )

    @property
    def time_precision_score(self) -> float | None:
        """Score in [0, 1] for how precisely the event is timed. None if UNKNOWN."""
        mapping = {
            TimePrecision.MINUTE: 1.0,
            TimePrecision.HOUR: 0.9,
            TimePrecision.DAY: 0.7,
            TimePrecision.WEEK: 0.5,
            TimePrecision.MONTH: 0.4,
        }
        return mapping.get(self.first_reported_precision)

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


def date_verified_counts(events: list[LedgerEvent]) -> dict[str, int]:
    counts = {"verified": 0, "unverified": 0}
    for event in events:
        counts["verified" if event.date_verified else "unverified"] += 1
    return counts


CURATION_REQUIRED_FIELDS: tuple[str, ...] = (
    "date",
    "first_reported_at",
    "source_urls",
    "actor_class",
    "chokepoint_id",
    "subtype",
    "date_verified",
    "independence_note",
)

BEACHHEAD_SUBTYPES: frozenset[str] = frozenset({"vessel_attack", "vessel_seizure"})


def validate_curation_row(row: dict[str, Any], *, scope_chokepoints: Iterable[str] | None = None) -> list[str]:
    """Validate one curation-template row. Returns a list of failures (empty = ok)."""
    problems: list[str] = []
    event_id = str(row.get("id", "<unnamed>"))

    for field_name in CURATION_REQUIRED_FIELDS:
        if row.get(field_name) is None or row.get(field_name) == "":
            problems.append(f"{event_id}: missing required field {field_name}")

    urls = row.get("source_urls")
    if not isinstance(urls, list) or len({str(u) for u in urls}) < 2:
        problems.append(f"{event_id}: needs >= 2 distinct source_urls, got {urls!r}")
    else:
        for url in urls:
            if not str(url).startswith(("http://", "https://")):
                problems.append(f"{event_id}: source url is not http(s): {url!r}")

    try:
        ActorClass(str(row.get("actor_class", "")))
    except ValueError:
        problems.append(f"{event_id}: actor_class {row.get('actor_class')!r} not allowed")

    if scope_chokepoints is not None and str(row.get("chokepoint_id", "")) not in set(scope_chokepoints):
        problems.append(f"{event_id}: chokepoint_id {row.get('chokepoint_id')!r} not in scope")

    if str(row.get("subtype", "")) not in BEACHHEAD_SUBTYPES:
        problems.append(f"{event_id}: subtype {row.get('subtype')!r} not a beachhead subtype")

    if not isinstance(row.get("date_verified"), bool):
        problems.append(f"{event_id}: date_verified must be a boolean, not {row.get('date_verified')!r}")

    # date parseable
    try:
        datetime.fromisoformat(str(row.get("date", "")))
    except ValueError:
        problems.append(f"{event_id}: date {row.get('date')!r} is not ISO")

    note = row.get("independence_note")
    if not isinstance(note, str) or len(note.strip()) < 10:
        problems.append(f"{event_id}: independence_note must explain source independence and causal links")

    return problems


def validate_curation_rows(
    rows: Iterable[dict[str, Any]],
    *,
    scope_chokepoints: Iterable[str] | None = None,
) -> dict[str, list[str]]:
    """Validate every row; returns {row_id: [problems]} for the failing ones only."""
    failures: dict[str, list[str]] = {}
    for row in rows:
        problems = validate_curation_row(row, scope_chokepoints=scope_chokepoints)
        if problems:
            failures[str(row.get("id", "<unnamed>"))] = problems
    return failures


def load_curation_template(path: Path | str) -> list[dict[str, Any]]:
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    rows = raw.get("rows", [])
    if not isinstance(rows, list):
        raise LedgerError(f"{path}: 'rows' must be a list")
    return rows


__all__ = [
    "BEACHHEAD_SUBTYPES",
    "CURATION_REQUIRED_FIELDS",
    "LEDGER_MIN_SOURCES",
    "LedgerError",
    "LedgerEvent",
    "LedgerFile",
    "LedgerSource",
    "date_verified_counts",
    "load_curation_template",
    "load_events",
    "load_ledger",
    "load_sanity_cases",
    "source_type_for",
    "validate_curation_row",
    "validate_curation_rows",
]
