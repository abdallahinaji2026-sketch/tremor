"""M5: deterministic scoring v0. Severity stays ordinal; confidences stay separate."""

from __future__ import annotations

import pytest

from tremor.scoring import (
    confidence_params_hash,
    event_confidence_v0,
    exposure_confidence_v0,
    severity_v0,
)


def test_severity_is_ordinal_band() -> None:
    s = severity_v0(abnormal_return_magnitude=0.30, instrument_vol=0.20)
    # normalized = 1.5 -> edge at 1.5 -> band 3
    assert s.value == 3.0
    assert s.value == round(s.value)


def test_severity_extreme_bands() -> None:
    assert severity_v0(abnormal_return_magnitude=0.0, instrument_vol=0.2).value == 1.0
    assert severity_v0(abnormal_return_magnitude=10.0, instrument_vol=0.2).value == 5.0


def test_severity_rejects_bad_inputs() -> None:
    with pytest.raises(ValueError):
        severity_v0(abnormal_return_magnitude=-0.1, instrument_vol=0.2)
    with pytest.raises(ValueError):
        severity_v0(abnormal_return_magnitude=0.1, instrument_vol=0.0)


def test_event_confidence_requires_two_sources() -> None:
    with pytest.raises(ValueError):
        event_confidence_v0(source_count=1, corroboration=1.0, time_precision_score=1.0)


def test_confidences_are_separate_and_capped() -> None:
    ec = event_confidence_v0(source_count=4, corroboration=0.8, time_precision_score=0.9)
    xc = exposure_confidence_v0(path_strength=0.9, analog_support=0.9, analog_sample_size=3)
    assert 0.0 <= ec.value <= 1.0
    # thin analog sample must not read as confident (schema also enforces this)
    assert xc.value <= 0.5
    assert ec.version == "confidence_v2"
    assert ec.params_hash == confidence_params_hash(
        {
            "fn": "event_confidence_v0",
            "w_source": 0.5,
            "w_corroboration": 0.3,
            "w_precision": 0.2,
            "independent_source_count_in_input": True,
            "time_precision_from": "first_reported_precision",
            "corroboration_from": "derive_corroboration(source_count, source_type_count)",
            "corroboration_source_cap": 5,
            "corroboration_type_cap": 5,
        },
        version="confidence_v2",
    )
    assert xc.params_hash != ec.params_hash
    # event confidence moved on; exposure confidence stays at confidence_v0
    assert xc.version == "confidence_v0"


def test_insufficient_source_time_inputs() -> None:
    """An event with no usable source urls or unknown precision yields None."""
    from tremor.ledger.models import LedgerEvent

    event = LedgerEvent.model_validate(
        {
            "id": "x",
            "event_type": "chokepoint_disruption",
            "subtype": "vessel_seizure",
            "chokepoint_id": "hormuz",
            "occurred_at": "2019-06-13T00:00:00Z",
            "first_reported_at": "2019-06-13T00:00:00Z",
            "first_reported_precision": "unknown",
            "title": "t",
            "confound_notes": "n",
            "sources": [
                {"id": "a", "title": "A", "license_class": "research_only", "url": None},
                {"id": "b", "title": "B", "license_class": "research_only", "url": None},
            ],
        }
    )
    assert event.independent_source_count is None
    assert event.time_precision_score is None


def test_exposure_confidence_full_sample() -> None:
    xc = exposure_confidence_v0(path_strength=0.8, analog_support=0.8, analog_sample_size=12)
    assert xc.value == pytest.approx(0.8)


def test_corroboration_is_derived_from_source_urls() -> None:
    """corroboration comes from independent domains x source-type diversity."""
    from tremor.scoring import derive_corroboration

    # volume = 2/5, diversity = (2-1)/4 -> 0.5*0.4 + 0.5*0.25
    assert derive_corroboration(source_count=2, source_type_count=2) == pytest.approx(0.325)
    # one source type means zero diversity, not a free pass
    assert derive_corroboration(source_count=5, source_type_count=1) == pytest.approx(0.5)
    # caps: past 5 sources / 5 types adds nothing
    assert derive_corroboration(source_count=9, source_type_count=9) == pytest.approx(1.0)
    # missing input -> None, never a default
    assert derive_corroboration(source_count=None, source_type_count=2) is None
    assert derive_corroboration(source_count=3, source_type_count=None) is None
    # one domain cannot corroborate itself
    assert derive_corroboration(source_count=1, source_type_count=1) is None


def test_event_confidence_version_and_hash_move_together() -> None:
    from tremor.schemas.score import EVENT_CONFIDENCE_VERSION

    ec = event_confidence_v0(source_count=3, corroboration=0.5, time_precision_score=0.7)
    assert EVENT_CONFIDENCE_VERSION == "confidence_v2"
    assert ec.version == "confidence_v2"
    # the hash covers the version, so v1 and v2 hashes can never be confused
    assert ec.params_hash != confidence_params_hash({"fn": "event_confidence_v0"}, version="confidence_v1")


def test_ledger_corroboration_never_defaults() -> None:
    from tremor.ledger.models import LedgerEvent

    with_urls = LedgerEvent.model_validate(
        {
            "id": "x",
            "event_type": "chokepoint_disruption",
            "subtype": "vessel_seizure",
            "chokepoint_id": "hormuz",
            "occurred_at": "2019-06-13T00:00:00Z",
            "first_reported_at": "2019-06-13T00:00:00Z",
            "title": "t",
            "confound_notes": "n",
            "sources": [
                {"id": "a", "title": "A", "license_class": "research_only", "url": "https://reuters.com/a"},
                {"id": "b", "title": "B", "license_class": "research_only", "url": "https://www.bbc.co.uk/b"},
                {"id": "c", "title": "C", "license_class": "research_only", "url": "https://www.uscg.mil/x"},
            ],
        }
    )
    assert with_urls.independent_source_count == 3
    assert with_urls.source_type_count == 2  # open_web + government
    assert with_urls.corroboration == pytest.approx(0.5 * (3 / 5) + 0.5 * 0.25)

    no_urls = LedgerEvent.model_validate(
        {
            "id": "y",
            "event_type": "chokepoint_disruption",
            "subtype": "vessel_seizure",
            "chokepoint_id": "hormuz",
            "occurred_at": "2019-06-13T00:00:00Z",
            "first_reported_at": "2019-06-13T00:00:00Z",
            "title": "t",
            "confound_notes": "n",
            "sources": [
                {"id": "a", "title": "A", "license_class": "research_only", "url": None},
                {"id": "b", "title": "B", "license_class": "research_only", "url": None},
            ],
        }
    )
    assert no_urls.source_type_count is None
    assert no_urls.corroboration is None
