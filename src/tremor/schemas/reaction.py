"""Reaction schemas: the historical output of the event study engine.

These are the ONLY place direction is permitted to appear — and only as a measured
historical sign, never as an expectation. Fields are named `car_*` and `observed_*`.
"""

from __future__ import annotations

from datetime import date

from pydantic import Field, model_validator

from tremor.schemas.common import (
    Bitemporal,
    Correction,
    LicenseClass,
    Provenance,
    TremorModel,
)

#: Market-model estimation window relative to day 0.
ESTIMATION_START_OFFSET = -250
ESTIMATION_END_OFFSET = -30

#: Post-event windows. Day 0 = first trading session AFTER first_reported_at.
EVENT_WINDOWS: tuple[tuple[str, int, int], ...] = (
    ("0+1", 0, 1),
    ("0+5", 0, 5),
    ("0+20", 0, 20),
)

#: Another major event within this many days of day 0 => confounded.
CONFOUND_RADIUS_DAYS = 2


class Reaction(TremorModel, Bitemporal, Provenance, Correction):
    """Cumulative abnormal return for one (event, instrument, window)."""

    id: str
    event_id: str
    instrument_id: str
    window_label: str
    car: float = Field(description="Cumulative abnormal return over the window")
    car_t_stat: float | None = None
    alpha: float | None = Field(default=None, description="Market model intercept a")
    beta: float | None = Field(default=None, description="Market model slope b")
    estimation_start: date
    estimation_end: date
    n_estimation_obs: int = Field(ge=0)
    confounded: bool = False
    confound_notes: str | None = None
    license_class: LicenseClass

    @model_validator(mode="after")
    def _window_is_known(self) -> Reaction:
        if self.window_label not in {label for label, _, _ in EVENT_WINDOWS}:
            raise ValueError(f"unknown event window label: {self.window_label}")
        if self.estimation_start >= self.estimation_end:
            raise ValueError("estimation window must be non-empty and ordered")
        return self

    @property
    def observed_sign(self) -> int:
        """Historical sign only. Never surfaced as a forecast or recommendation."""
        if self.car > 0:
            return 1
        if self.car < 0:
            return -1
        return 0

    @property
    def is_significant(self) -> bool:
        return self.car_t_stat is not None and abs(self.car_t_stat) >= 1.96


class ReactionStats(TremorModel):
    """Distribution of CARs across an analog set. Direction lives here, historically."""

    instrument_id: str
    window_label: str
    sample_size: int = Field(ge=0)
    car_median: float | None = None
    car_iqr_low: float | None = None
    car_iqr_high: float | None = None
    up_fraction: float | None = None
    down_fraction: float | None = None

    @model_validator(mode="after")
    def _iqr_ordered(self) -> ReactionStats:
        if None in (self.car_median, self.car_iqr_low, self.car_iqr_high):
            return self
        assert self.car_median is not None
        assert self.car_iqr_low is not None
        assert self.car_iqr_high is not None
        if not (self.car_iqr_low <= self.car_median <= self.car_iqr_high):
            raise ValueError("median must lie within the IQR")
        return self
