"""Score schemas. Rule 4 + 6: deterministic, versioned, and non-advisory.

Two confidences are kept deliberately separate:
  * event_confidence    — did it happen as described?
  * exposure_confidence — will this instrument show a material abnormal move?

Severity is an ORDINAL 1-5 magnitude relative to the instrument's own volatility.
Direction is not represented here at all.
"""

from __future__ import annotations

from typing import Annotated, Any

from pydantic import Field, model_validator

from tremor.schemas.common import (
    Bitemporal,
    Correction,
    LicenseClass,
    Provenance,
    Split,
    TremorModel,
)

SEVERITY_VERSION = "severity_v0"
CONFIDENCE_VERSION = "confidence_v0"
#: Event confidence is bumped: `corroboration` is now DERIVED from the ledger's
#: source_urls (independent_source_count x source-type diversity) instead of being
#: an unexplained input. Params hash changes with it; never silently mix versions.
EVENT_CONFIDENCE_VERSION = "confidence_v2"

MIN_SEVERITY = 1.0
MAX_SEVERITY = 5.0


class SeverityScore(TremorModel):
    """Ordinal 1-5. Whole numbers only: 3.7 is not a severity, it is a rounding mistake."""

    version: str = SEVERITY_VERSION
    value: Annotated[float, Field(ge=MIN_SEVERITY, le=MAX_SEVERITY)]
    abnormal_return_magnitude: float = Field(ge=0.0)
    instrument_vol: float = Field(gt=0.0, description="The instrument's own volatility, not the market's")
    normalized: float = Field(ge=0.0, description="|abnormal_return| / instrument_vol")

    @model_validator(mode="after")
    def _ordinal(self) -> SeverityScore:
        if self.value != round(self.value):
            raise ValueError("severity must be an ordinal 1-5 integer")
        return self


class ConfidenceScore(TremorModel):
    """A calibrated probability in [0, 1] from a versioned deterministic function."""

    version: str = CONFIDENCE_VERSION
    value: Annotated[float, Field(ge=0.0, le=1.0)]
    components: dict[str, float] = Field(default_factory=dict)
    params_hash: str


class EventConfidence(TremorModel):
    """Did the event happen as described? Inputs: independent source domains, precision."""

    version: str = EVENT_CONFIDENCE_VERSION
    value: Annotated[float, Field(ge=0.0, le=1.0)]
    source_count: int = Field(ge=2, description="Ledger rule: >=2 sources per event")
    corroboration: float = Field(ge=0.0, le=1.0)
    time_precision_score: float = Field(ge=0.0, le=1.0)
    params_hash: str


class ExposureConfidence(TremorModel):
    """Will this instrument show a MATERIAL abnormal move? Never a directional claim."""

    version: str = CONFIDENCE_VERSION
    value: Annotated[float, Field(ge=0.0, le=1.0)]
    path_strength: float = Field(ge=0.0, le=1.0)
    analog_support: float = Field(ge=0.0, le=1.0)
    analog_sample_size: int = Field(ge=0)
    params_hash: str

    @model_validator(mode="after")
    def _low_sample_caps_confidence(self) -> ExposureConfidence:
        # An estimate with a tiny analog sample must not read as confident.
        if self.analog_sample_size < 5 and self.value > 0.5:
            raise ValueError("exposure_confidence above 0.5 requires at least 5 analogs")
        return self


class ScoreRun(TremorModel, Bitemporal, Provenance, Correction):
    """One deterministic scoring run. `inputs_json` is the full auditable input set."""

    id: str
    score_run_group_id: str
    event_id: str
    instrument_id: str
    severity: SeverityScore
    event_confidence: EventConfidence
    exposure_confidence: ExposureConfidence
    split: Split
    license_class: LicenseClass
    inputs: dict[str, Any] = Field(default_factory=dict)
    params_hash: str
