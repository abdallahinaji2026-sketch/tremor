"""Analog schemas. Rule 5: analogs are drawn from strictly prior events only.

Nothing here may contain a market reaction as a *matching feature*; reactions appear
only in the summary statistics, computed after a match is already fixed.
"""

from __future__ import annotations

from datetime import datetime

from pydantic import Field, model_validator

from tremor.schemas.common import (
    ActorClass,
    Bitemporal,
    Correction,
    LicenseClass,
    Provenance,
    TremorModel,
)

#: Below this many analogs we emit "insufficient data" and no statistics.
MIN_ANALOGS = 5


class IneligibleAnalog(ValueError):
    """Raised when a candidate is not eligible to be an analog of a target."""


def check_analog_eligibility(
    *,
    analog_first_reported_at: datetime,
    target_first_reported_at: datetime,
) -> None:
    """The single source of truth for analog eligibility.

    Eligibility is decided ENTIRELY on `first_reported_at` in world time, and a
    candidate qualifies only if it was reported strictly BEFORE the target.

    `known_at` is deliberately NOT part of this rule. The Curated Event Ledger is
    backfilled by hand long after the fact, so every row's `known_at` sits at
    ingest time. Ranking eligibility on `known_at` would collapse the whole
    history to a single ingestion instant and make the analog set meaningless.
    `known_at` remains in the warehouse for provenance and bitemporal replay, and
    the look-ahead guard in `tremor.db.bitemporal.known_at` still applies to
    market data -- where late knowledge genuinely exists.

    This is a look-ahead guard in world time: a "historical" analog whose report
    arrived after the target cannot inform a study anchored at the target.
    """
    if analog_first_reported_at >= target_first_reported_at:
        raise IneligibleAnalog(
            f"analog reported at {analog_first_reported_at.isoformat()} is not strictly before "
            f"target reported at {target_first_reported_at.isoformat()}"
        )


class AnalogStatus(TremorModel):
    ok: str = "ok"
    insufficient_data: str = "insufficient_data"


class AnalogFeatures(TremorModel):
    """Structured, deterministic features. Extracted features ONLY — never outcomes."""

    subtype: str
    chokepoint_id: str
    actor_class: ActorClass | str
    gpr_regime: str
    oil_vol_regime: str


class SimilarityComponent(TremorModel):
    feature: str
    #: Denylisted as `weight`: a bare "weight" reads as portfolio allocation.
    similarity_weight: float = Field(ge=0.0, le=1.0)
    score: float = Field(ge=0.0, le=1.0)
    note: str | None = None


class SimilarityBreakdown(TremorModel):
    """Per-feature explanation. Required output, not an optional extra."""

    components: tuple[SimilarityComponent, ...] = Field(min_length=1)
    total: float = Field(ge=0.0, le=1.0)

    @model_validator(mode="after")
    def _components_are_normalised(self) -> SimilarityBreakdown:
        total_similarity_weight = sum(c.similarity_weight for c in self.components)
        if total_similarity_weight <= 0:
            raise ValueError("similarity components must carry positive weight")
        return self


class AnalogLink(TremorModel, Bitemporal, Provenance, Correction):
    """A link from a target event to a strictly prior analogous event."""

    id: str
    event_id: str
    analog_event_id: str
    similarity: float = Field(ge=0.0, le=1.0)
    breakdown: SimilarityBreakdown
    target_occurred_at: str
    analog_occurred_at: str
    status: str = "ok"
    license_class: LicenseClass

    @model_validator(mode="after")
    def _no_lookahead(self) -> AnalogLink:
        if self.analog_event_id == self.event_id:
            raise ValueError("an event cannot be its own analog")
        # The single eligibility rule lives in check_analog_eligibility; this is
        # the schema-level assertion that a constructed link obeys it.
        check_analog_eligibility(
            analog_first_reported_at=datetime.fromisoformat(self.analog_occurred_at),
            target_first_reported_at=datetime.fromisoformat(self.target_occurred_at),
        )
        return self


class AnalogSet(TremorModel):
    """Result of matching. Small n => status insufficient_data, statistics are None."""

    event_id: str
    status: str
    analogs: tuple[AnalogLink, ...] = ()
    sample_size: int = 0

    @model_validator(mode="after")
    def _status_matches_size(self) -> AnalogSet:
        if self.sample_size != len(self.analogs):
            raise ValueError("sample_size must match the number of analog links")
        if self.sample_size < MIN_ANALOGS and self.status != "insufficient_data":
            raise ValueError(f"fewer than {MIN_ANALOGS} analogs must report insufficient_data")
        if self.sample_size >= MIN_ANALOGS and self.status != "ok":
            raise ValueError("sufficient analogs must report ok")
        return self

    @property
    def is_usable(self) -> bool:
        return self.status == "ok"
