"""Exposure schemas: curated edge, ≤3-hop path, and the per-event exposure record.

Rule 4: direction is NOT a score and NOT a field. It appears only in historical
statistics (see `tremor.schemas.reaction`). `channel` describes the transmission
mechanism, never which way a price will go.
"""

from __future__ import annotations

from typing import Annotated, Any

from pydantic import Field, model_validator

from tremor.schemas.common import (
    Bitemporal,
    Channel,
    Correction,
    LicenseClass,
    Provenance,
    TremorModel,
)

MAX_HOPS = 3


class ExposureEdge(TremorModel, Bitemporal, Provenance, Correction):
    """A curated, evidence-backed directed edge in the exposure graph."""

    id: str
    from_ref: str
    to_ref: str
    channel: Channel
    hop_count: Annotated[int, Field(ge=1, le=MAX_HOPS)] = 1
    evidence_ref: str
    evidence_strength: Annotated[float, Field(ge=0.0, le=1.0)] = 0.0
    license_class: LicenseClass
    notes: str | None = None

    @model_validator(mode="after")
    def _require_evidence(self) -> ExposureEdge:
        if not self.evidence_ref.strip():
            raise ValueError("exposure edge without evidence is not allowed")
        return self


class ExposureHop(TremorModel):
    """One step in a path. `to_ref` is the far end; path chains on `to_ref` == next `from_ref`."""

    edge_id: str
    channel: Channel
    from_ref: str
    to_ref: str
    evidence_ref: str
    evidence_strength: float


class ExposurePath(TremorModel):
    """An evidence-backed path from a chokepoint to an instrument, ≤3 hops."""

    instrument_id: str
    hops: Annotated[tuple[ExposureHop, ...], Field(min_length=1, max_length=MAX_HOPS)]
    total_strength: float = 0.0

    @model_validator(mode="after")
    def _contiguous(self) -> ExposurePath:
        for left, right in zip(self.hops, self.hops[1:], strict=False):
            if left.to_ref != right.from_ref:
                raise ValueError("exposure path is not contiguous")
        return self

    @property
    def channels(self) -> tuple[Channel, ...]:
        return tuple(h.channel for h in self.hops)

    @property
    def n_hops(self) -> int:
        return len(self.hops)


class EventExposure(TremorModel, Bitemporal, Provenance, Correction):
    """Materialised exposure for one (event, instrument). No direction. No action."""

    id: str
    event_id: str
    instrument_id: str
    channel: Channel
    path: ExposurePath
    edge_ids: tuple[str, ...]
    path_hops: Annotated[int, Field(ge=1, le=MAX_HOPS)]
    license_class: LicenseClass
    path_json: dict[str, Any] = Field(default_factory=dict)
