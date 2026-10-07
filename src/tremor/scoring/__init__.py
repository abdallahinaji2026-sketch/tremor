"""Scoring v0 (M5): deterministic, versioned, never LLM-written.

Severity is an ordinal 1-5 magnitude relative to the instrument's OWN
volatility. Two confidences are kept separate at all times:
  * event_confidence    — did it happen as described?
  * exposure_confidence — will this instrument show a material abnormal move?
No directional output exists anywhere in this module.
"""

from tremor.scoring.engine import (
    CORROBORATION_SOURCE_CAP,
    CORROBORATION_TYPE_CAP,
    SeverityParams,
    confidence_params_hash,
    derive_corroboration,
    event_confidence_v0,
    exposure_confidence_v0,
    severity_v0,
)

__all__ = [
    "CORROBORATION_SOURCE_CAP",
    "CORROBORATION_TYPE_CAP",
    "SeverityParams",
    "confidence_params_hash",
    "derive_corroboration",
    "event_confidence_v0",
    "exposure_confidence_v0",
    "severity_v0",
]
