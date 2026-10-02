"""Shared primitives: license class, time precision, bitemporal + provenance mixins."""

from __future__ import annotations

from datetime import UTC, date, datetime
from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

FAR_FUTURE = datetime(9999, 12, 31, 0, 0, 0, tzinfo=UTC)


class LicenseClass(StrEnum):
    """Ranked most-restrictive-last. Order matters: derived data inherits the max."""

    COMMERCIAL_OK = "commercial_ok"
    RESEARCH_ONLY = "research_only"
    ACADEMIC_NONCOMMERCIAL = "academic_noncommercial"


#: Lower index = more permissive. Derivation takes the MAX of its inputs.
RESTRICTIVENESS: dict[LicenseClass, int] = {
    LicenseClass.COMMERCIAL_OK: 0,
    LicenseClass.RESEARCH_ONLY: 1,
    LicenseClass.ACADEMIC_NONCOMMERCIAL: 2,
}

PUBLISHABLE: frozenset[LicenseClass] = frozenset({LicenseClass.COMMERCIAL_OK})


def most_restrictive(
    classes: list[LicenseClass] | set[LicenseClass] | tuple[LicenseClass, ...],
) -> LicenseClass:
    """Derived data inherits the MOST restrictive class of its inputs."""
    if not classes:
        raise ValueError("cannot derive a license class from zero inputs")
    return max(classes, key=lambda c: RESTRICTIVENESS[c])


def is_publishable(license_class: LicenseClass) -> bool:
    """The publish step refuses anything not commercial_ok."""
    return license_class in PUBLISHABLE


class TimePrecision(StrEnum):
    """How precisely we know a timestamp. Never silently upgrade precision."""

    MINUTE = "minute"
    HOUR = "hour"
    DAY = "day"
    #: The event spans roughly a week (e.g. staggered carrier suspensions).
    WEEK = "week"
    MONTH = "month"
    UNKNOWN = "unknown"


class EventType(StrEnum):
    CHOKEPOINT_DISRUPTION = "chokepoint_disruption"


class ActorClass(StrEnum):
    STATE_ACTOR = "state_actor"
    NON_STATE_ACTOR_MILITIA = "non_state_actor_militia"
    UNKNOWN = "unknown"


class Channel(StrEnum):
    """Transmission channel. NOT a direction: a channel says how, never which way."""

    ROUTE_DISRUPTION = "route_disruption"
    SUPPLY_OUTAGE = "supply_outage"
    FREIGHT_RATE = "freight_rate"
    SAFE_HAVEN = "safe_haven"
    INPUT_COST = "input_cost"


class VerificationStatus(StrEnum):
    PENDING = "pending"
    VERIFIED = "verified"
    REJECTED = "rejected"


class Split(StrEnum):
    TRAIN = "train"
    VALIDATE = "validate"
    TEST = "test"


class TremorModel(BaseModel):
    """Base config for every Tremor schema."""

    model_config = ConfigDict(
        extra="forbid",  # typos in field names are bugs, not data
        frozen=True,
        validate_assignment=True,
        use_enum_values=False,
    )


class Provenance(BaseModel):
    """Rule 3: every row carries source_ids, pipeline_run_id, license_class."""

    source_ids: Annotated[tuple[str, ...], Field(min_length=1)]
    pipeline_run_id: str
    license_class: LicenseClass


class Bitemporal(BaseModel):
    """Mixin. Inherit it AFTER TremorModel: Bitemporal itself is not a TremorModel."""

    """Rule 2: world time (valid_from/valid_to) + knowledge time (known_at)."""

    valid_from: datetime
    valid_to: datetime = FAR_FUTURE
    known_at: datetime

    def is_current(self, as_of: datetime | None = None) -> bool:
        now = as_of or datetime.now(UTC)
        return self.valid_from <= now < self.valid_to

    def knew_at(self, when: datetime) -> bool:
        """True if we already knew this fact at `when` (look-ahead guard)."""
        return self.known_at <= when


class Correction(BaseModel):
    """Rule 1: corrections are new rows carrying supersedes_id."""

    supersedes_id: str | None = None


def as_utc(value: datetime) -> datetime:
    """Normalise to timezone-aware UTC so bitemporal comparisons never blow up."""
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def coerce_day_precision(value: datetime, precision: TimePrecision) -> datetime:
    """Assumption: a day-precision timestamp is 00:00 UTC of that day. Never finer."""
    if precision is TimePrecision.UNKNOWN:
        raise ValueError("cannot place an UNKNOWN-precision timestamp on the timeline")
    return as_utc(value)


def to_paris_like(value: datetime) -> date:  # pragma: no cover - tiny helper
    return value.date()
