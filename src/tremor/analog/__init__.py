"""Analog matching (M4). Schemas in `tremor.schemas.analog`; engine here."""

from tremor.analog.matching import (
    FEATURE_WEIGHTS,
    features_for,
    independent_analog_count,
    match_analogs,
    similarity,
)

__all__ = [
    "FEATURE_WEIGHTS",
    "features_for",
    "independent_analog_count",
    "match_analogs",
    "similarity",
]
