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

TARGET_EVENT_ID = "red_sea_carrier_suspension_2023_12"


def validate_exposure_edge_rows(
    rows: list[dict[str, Any]],
    *,
    required_event_id: str = TARGET_EVENT_ID,
) -> dict[str, list[str]]:
    """Validate curated edge rows for the Red Sea carrier-suspension event.

    Each row is checked against the ExposureEdge schema (evidence mandatory,
    hop_count 1..3, valid channel/license), must reference `required_event_id`,
    and the set must form at least one contiguous chain. Returns
    {row_id: [problems]} for failing rows, plus a "_set" key for set-level
    problems.
    """
    failures: dict[str, list[str]] = {}
    parsed: list[ExposureEdge] = []
    for row in rows:
        rid = str(row.get("id", "<unnamed>"))
        problems: list[str] = []
        if str(row.get("event_id", "")) != required_event_id:
            problems.append(f"edge belongs to {row.get('event_id')!r}, expected {required_event_id!r}")
        try:
            edge = ExposureEdge.model_validate({k: v for k, v in row.items() if k != "event_id"})
        except ValueError as exc:
            problems.append(str(exc))
            edge = None
        if not problems and edge is not None:
            parsed.append(edge)
        if problems:
            failures[rid] = problems
    # set-level: every hop chain must be contiguous somewhere, and total path <= MAX_HOPS
    if parsed:
        by_from: dict[str, list[ExposureEdge]] = {}
        for edge in parsed:
            by_from.setdefault(edge.from_ref, []).append(edge)
        chains = 0
        for edge in parsed:
            depth = 1
            frontier = [edge.to_ref]
            while frontier and depth < MAX_HOPS:
                nxt = frontier.pop()
                if nxt in by_from:
                    depth += 1
                    frontier.extend(e.to_ref for e in by_from[nxt])
                else:
                    chains += 1
        if chains == 0:
            failures.setdefault("_set", []).append("edges do not form a contiguous chain ending at an instrument")

    # evidence notes: every ref must resolve and carry the required fields
    from pathlib import Path as _Path

    import yaml as _yaml

    for row in rows:
        rid = str(row.get("id", "<unnamed>"))
        ref = str(row.get("evidence_ref", ""))
        if not ref:
            failures.setdefault(rid, []).append("missing evidence_ref")
            continue
        p = _Path(ref)
        if not p.exists():
            failures.setdefault(rid, []).append(f"evidence_ref does not resolve: {ref}")
            continue
        try:
            note = _yaml.safe_load(p.read_text(encoding="utf-8")) or {}
        except Exception as exc:
            failures.setdefault(rid, []).append(f"evidence note unreadable: {exc}")
            continue
        for f in ("url", "source_type", "publication_date", "license_class", "fetched_at", "page_title", "claim", "event_id", "known_at"):
            if note.get(f) in (None, ""):
                failures.setdefault(rid, []).append(f"evidence note missing {f}")
        claim = str(note.get("claim", ""))
        if claim.count(".") > 2 or '"' in claim:
            failures.setdefault(rid, []).append("claim must be <=2 sentences and contain no double quotes")
        if not note.get("license_class"):
            failures.setdefault(rid, []).append("license_class unset")
        try:
            from datetime import datetime as _dt

            pub = _dt.fromisoformat(str(note["publication_date"])).replace(tzinfo=__import__("datetime").UTC) if "T" not in str(note["publication_date"]) else _dt.fromisoformat(str(note["publication_date"]))
            known = _dt.fromisoformat(str(note["known_at"]).replace("Z", "+00:00"))
            if known < pub:
                failures.setdefault(rid, []).append("known_at must be >= publication_date")
        except (KeyError, ValueError) as exc:
            failures.setdefault(rid, []).append(f"bad date handling: {exc}")
    return failures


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
