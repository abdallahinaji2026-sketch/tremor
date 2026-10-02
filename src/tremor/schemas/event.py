"""Event + entity + instrument schemas. No advisory fields anywhere."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Annotated, Any, Literal

from pydantic import Field, model_validator

from tremor.schemas.common import (
    ActorClass,
    Bitemporal,
    Correction,
    EventType,
    LicenseClass,
    Provenance,
    TimePrecision,
    TremorModel,
    VerificationStatus,
    as_utc,
)


class Chokepoint(TremorModel):
    id: str
    name: str
    bbox: Annotated[tuple[float, float, float, float], Field(min_length=4, max_length=4)]


class Entity(TremorModel):
    """Canonical actor/vessel. Graph nodes are a projection of this, not the truth."""

    id: str
    entity_type: Literal["state_actor", "militia", "vessel", "military_unit"]
    canonical_name: str
    actor_class: ActorClass | None = None
    attributes: dict[str, Any] = Field(default_factory=dict)

    def __post_init__(self) -> None:
        frozen = self.model_copy(deep=True)
        object.__setattr__(self, "attributes", dict(frozen.attributes))


class Event(TremorModel, Bitemporal, Provenance, Correction):
    """A curated maritime chokepoint disruption. The ledger is ground truth."""

    id: str
    event_type: EventType
    subtype: str
    chokepoint_id: str
    occurred_at: datetime | None = None
    occurred_at_precision: TimePrecision = TimePrecision.UNKNOWN
    first_reported_at: datetime
    first_reported_precision: TimePrecision = TimePrecision.MINUTE
    actor_refs: tuple[str, ...] = ()
    vessel_refs: tuple[str, ...] = ()
    is_out_of_slice: bool = False
    verification_status: VerificationStatus = VerificationStatus.PENDING
    #: Optional campaign grouping, e.g. "red_sea_2023_24". Allowlisted in scope.yaml.
    campaign_id: str | None = None
    ledger_ref: str | None = None
    confound_notes: str | None = None

    @model_validator(mode="after")
    def _check_timeline(self) -> Event:
        # Rule 5: day 0 anchors on first_reported_at, so a report cannot precede the event
        # by more than the allowed clock noise. We allow reporting slightly after occurrence.
        if self.occurred_at is not None:
            occurred = as_utc(self.occurred_at)
            reported = as_utc(self.first_reported_at)
            if reported < occurred and (occurred - reported) > _CLOCK_SKEW_TOLERANCE:
                raise ValueError("first_reported_at precedes occurred_at by more than clock skew")
            if occurred > reported and (reported - occurred).total_seconds() > _MAX_REPORT_LAG_SECONDS:
                raise ValueError("first_reported_at is implausibly far after occurred_at")
        return self


#: Reporting may trail occurrence by a long time, but a report cannot predate the event
#: by more than ordinary clock skew between outlets.
_CLOCK_SKEW_TOLERANCE = timedelta(minutes=30)
_MAX_REPORT_LAG_SECONDS = 60 * 60 * 24 * 365


class Instrument(TremorModel, Bitemporal, Provenance, Correction):
    """A listed ETF/equity proxy or FRED series. Listing gaps are flagged, never guessed."""

    id: str
    ticker: str
    name: str
    asset_class: str
    is_benchmark: bool = False
    listing_start: date | None = None
    listing_end: date | None = None
    has_gaps: bool = False
    license_class: LicenseClass

    @property
    def is_tradable(self) -> bool:
        return self.asset_class not in {"benchmark", "fred_series"}
