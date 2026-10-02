"""Tremor v1 output schemas.

Non-advisory by construction: `tests/test_schema_forbidden_fields.py` walks every
Pydantic model in this package and fails CI if a field name matches
`tremor.schemas.forbidden`.
"""

from __future__ import annotations

from tremor.schemas.analog import (
    AnalogFeatures,
    AnalogLink,
    AnalogSet,
    AnalogStatus,
    SimilarityBreakdown,
    SimilarityComponent,
)
from tremor.schemas.common import (
    ActorClass,
    Channel,
    EventType,
    LicenseClass,
    Split,
    TimePrecision,
    VerificationStatus,
    is_publishable,
    most_restrictive,
)
from tremor.schemas.event import Chokepoint, Entity, Event, Instrument
from tremor.schemas.exposure import (
    MAX_HOPS,
    EventExposure,
    ExposureEdge,
    ExposureHop,
    ExposurePath,
)
from tremor.schemas.reaction import (
    CONFOUND_RADIUS_DAYS,
    ESTIMATION_END_OFFSET,
    ESTIMATION_START_OFFSET,
    EVENT_WINDOWS,
    Reaction,
    ReactionStats,
)
from tremor.schemas.score import (
    CONFIDENCE_VERSION,
    MAX_SEVERITY,
    MIN_SEVERITY,
    SEVERITY_VERSION,
    EventConfidence,
    ExposureConfidence,
    ScoreRun,
    SeverityScore,
)

__all__ = [
    "ActorClass",
    "AnalogFeatures",
    "AnalogLink",
    "AnalogSet",
    "AnalogStatus",
    "CONFIDENCE_VERSION",
    "CONFOUND_RADIUS_DAYS",
    "Channel",
    "Chokepoint",
    "ESTIMATION_END_OFFSET",
    "ESTIMATION_START_OFFSET",
    "EVENT_WINDOWS",
    "Entity",
    "Event",
    "EventConfidence",
    "EventExposure",
    "EventType",
    "ExposureConfidence",
    "ExposureEdge",
    "ExposureHop",
    "ExposurePath",
    "Instrument",
    "LicenseClass",
    "MAX_HOPS",
    "MAX_SEVERITY",
    "MIN_SEVERITY",
    "Reaction",
    "ReactionStats",
    "SEVERITY_VERSION",
    "ScoreRun",
    "SeverityScore",
    "SimilarityBreakdown",
    "SimilarityComponent",
    "Split",
    "TimePrecision",
    "VerificationStatus",
    "is_publishable",
    "most_restrictive",
]
