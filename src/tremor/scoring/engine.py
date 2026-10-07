"""Deterministic scoring functions. Versioned; outputs are pure functions of input."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass

from tremor.schemas.score import (
    EVENT_CONFIDENCE_VERSION,
    EventConfidence,
    ExposureConfidence,
    SeverityScore,
)

#: Band edges for |abnormal_return| / instrument_vol, ascending. Five bands -> 1..5.
SEVERITY_BAND_EDGES: tuple[float, ...] = (0.5, 1.0, 1.5, 2.5)


@dataclass(frozen=True, slots=True)
class SeverityParams:
    edges: tuple[float, ...] = SEVERITY_BAND_EDGES
    version: str = "severity_v0"


def _params_hash(payload: dict[str, object]) -> str:
    blob = json.dumps(payload, sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()[:16]


def confidence_params_hash(params: dict[str, object], *, version: str = "confidence_v0") -> str:
    return _params_hash({"confidence_version": version, **params})


def severity_v0(
    *,
    abnormal_return_magnitude: float,
    instrument_vol: float,
    params: SeverityParams | None = None,
) -> SeverityScore:
    """Map |abnormal return| in units of the instrument's own vol onto 1-5."""
    params = params or SeverityParams()
    if abnormal_return_magnitude < 0:
        raise ValueError("abnormal_return_magnitude must be >= 0")
    if instrument_vol <= 0:
        raise ValueError("instrument_vol must be > 0")
    normalized = abnormal_return_magnitude / instrument_vol
    value = 1.0
    for i, edge in enumerate(params.edges):
        if normalized >= edge:
            value = float(i + 2)
    return SeverityScore(
        value=value,
        abnormal_return_magnitude=abnormal_return_magnitude,
        instrument_vol=instrument_vol,
        normalized=normalized,
    )


#: Caps for the corroboration derivation. Past 5 sources, or 5 source types,
#: extra evidence adds nothing a score should reward.
CORROBORATION_SOURCE_CAP = 5
CORROBORATION_TYPE_CAP = 5


def derive_corroboration(
    *,
    source_count: int | None,
    source_type_count: int | None,
) -> float | None:
    """Where `corroboration` comes from: the ledger's `source_urls`, and nothing else.

    Two inputs, both computed from `source_urls`, neither ever defaulted:

      * ``source_count``       — distinct domains across the source urls
                                 (``LedgerEvent.independent_source_count``);
      * ``source_type_count``  — distinct source types across those same urls
                                 (``LedgerEvent.source_type_count``).

    ``corroboration = 0.5 * volume + 0.5 * diversity``

      volume   = min(source_count, 5) / 5        — more sources past 5 add little
      diversity = min(source_type_count - 1, 4) / 4 — one type means no diversity

    Missing either input, or fewer than two independent sources, returns None:
    the caller records ``insufficient_data``. Never a number we made up.
    """
    if source_count is None or source_type_count is None:
        return None
    if source_count < 2:
        # One domain cannot corroborate itself; the ledger rule is >= 2 anyway.
        return None
    volume = min(source_count, CORROBORATION_SOURCE_CAP) / float(CORROBORATION_SOURCE_CAP)
    diversity = min(max(source_type_count - 1, 0), CORROBORATION_TYPE_CAP - 1) / float(
        CORROBORATION_TYPE_CAP - 1
    )
    value = 0.5 * volume + 0.5 * diversity
    return min(max(value, 0.0), 1.0)


def event_confidence_v0(
    *,
    source_count: int,
    corroboration: float,
    time_precision_score: float,
) -> EventConfidence:
    """Weighted evidence score. `source_count` is the INDEPENDENT count (distinct
    domains); `corroboration` is the derived input from :func:`derive_corroboration`.
    Versioned as confidence_v2."""
    if source_count < 2:
        raise ValueError("ledger rule: >= 2 independent sources per event")
    source_component = min(source_count, 5) / 5.0
    value = 0.5 * source_component + 0.3 * corroboration + 0.2 * time_precision_score
    value = min(max(value, 0.0), 1.0)
    return EventConfidence(
        version=EVENT_CONFIDENCE_VERSION,
        value=value,
        source_count=source_count,
        corroboration=corroboration,
        time_precision_score=time_precision_score,
        params_hash=confidence_params_hash(
            {
                "fn": "event_confidence_v0",
                "w_source": 0.5,
                "w_corroboration": 0.3,
                "w_precision": 0.2,
                "independent_source_count_in_input": True,
                "time_precision_from": "first_reported_precision",
                "corroboration_from": "derive_corroboration(source_count, source_type_count)",
                "corroboration_source_cap": CORROBORATION_SOURCE_CAP,
                "corroboration_type_cap": CORROBORATION_TYPE_CAP,
            },
            version=EVENT_CONFIDENCE_VERSION,
        ),
    )


def exposure_confidence_v0(
    *,
    path_strength: float,
    analog_support: float,
    analog_sample_size: int,
) -> ExposureConfidence:
    """Path strength + historical analog support, capped when the sample is thin."""
    value = 0.5 * path_strength + 0.5 * analog_support
    # A tiny analog sample must not read as confident; the schema also enforces this.
    if analog_sample_size < 5:
        value = min(value, 0.5)
    value = min(max(value, 0.0), 1.0)
    return ExposureConfidence(
        value=value,
        path_strength=path_strength,
        analog_support=analog_support,
        analog_sample_size=analog_sample_size,
        params_hash=confidence_params_hash({"fn": "exposure_confidence_v0", "w_path": 0.5, "w_support": 0.5}),
    )


__all__ = [
    "CORROBORATION_SOURCE_CAP",
    "CORROBORATION_TYPE_CAP",
    "SEVERITY_BAND_EDGES",
    "SeverityParams",
    "confidence_params_hash",
    "derive_corroboration",
    "event_confidence_v0",
    "exposure_confidence_v0",
    "severity_v0",
]
