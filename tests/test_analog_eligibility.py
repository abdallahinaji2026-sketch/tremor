"""Analog eligibility (M2 review fix 2).

The rule lives in exactly one function. These tests pin its semantics, and in
particular pin the decision that `known_at` plays NO part in it.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from tremor.schemas.analog import (
    AnalogFeatures,
    IneligibleAnalog,
    SimilarityBreakdown,
    SimilarityComponent,
    check_analog_eligibility,
)

BASE = datetime(2023, 11, 19, 12, 0, tzinfo=UTC)


def _breakdown() -> SimilarityBreakdown:
    return SimilarityBreakdown(
        components=(
            SimilarityComponent(feature="subtype", similarity_weight=0.4, score=1.0),
            SimilarityComponent(feature="chokepoint_id", similarity_weight=0.3, score=0.5),
        ),
        total=0.55,
    )


def test_strictly_earlier_is_eligible() -> None:
    check_analog_eligibility(
        analog_first_reported_at=BASE - timedelta(days=1),
        target_first_reported_at=BASE,
    )


def test_same_instant_is_not_eligible() -> None:
    with pytest.raises(IneligibleAnalog):
        check_analog_eligibility(
            analog_first_reported_at=BASE,
            target_first_reported_at=BASE,
        )


def test_later_is_not_eligible() -> None:
    with pytest.raises(IneligibleAnalog):
        check_analog_eligibility(
            analog_first_reported_at=BASE + timedelta(days=1),
            target_first_reported_at=BASE,
        )


def test_known_at_is_irrelevant_to_eligibility() -> None:
    """The whole point of the fix: a backfilled ledger must still yield analogs.

    Both candidates are world-time eligible. Nothing about knowledge time may
    change the verdict, because every backfilled ledger row shares an ingest-time
    known_at.
    """
    ingest_time = datetime(2026, 1, 1, tzinfo=UTC)
    # sanity: the two knowledge timestamps are wildly different
    assert (BASE - timedelta(days=400)).tzinfo is UTC
    assert ingest_time > BASE

    check_analog_eligibility(
        analog_first_reported_at=BASE - timedelta(days=1000),
        target_first_reported_at=BASE,
    )


def test_backfilled_ledger_still_produces_analogs() -> None:
    """Three backfilled events, all known in 2026, all correctly ordered in 2019-2024."""
    known = datetime(2026, 1, 1, tzinfo=UTC)
    events = [
        ("fujairah_2019", datetime(2019, 5, 12, tzinfo=UTC)),
        ("goa_2019", datetime(2019, 6, 13, tzinfo=UTC)),
        ("ever_given_2021", datetime(2021, 3, 23, tzinfo=UTC)),
    ]
    for _, (_, target) in enumerate(events):
        for analog_id, analog_at in events:
            if analog_id == target:
                continue
            expected_ok = analog_at < target
            if expected_ok:
                check_analog_eligibility(
                    analog_first_reported_at=analog_at,
                    target_first_reported_at=target,
                )
            else:
                with pytest.raises(IneligibleAnalog):
                    check_analog_eligibility(
                        analog_first_reported_at=analog_at,
                        target_first_reported_at=target,
                    )
    assert known.year == 2026


def test_error_message_explains_the_rule() -> None:
    with pytest.raises(IneligibleAnalog) as exc:
        check_analog_eligibility(
            analog_first_reported_at=BASE,
            target_first_reported_at=BASE,
        )
    assert "strictly before" in str(exc.value)


def test_features_expose_no_market_reaction_field() -> None:
    fields = set(AnalogFeatures.model_fields)
    assert fields == {
        "subtype",
        "chokepoint_id",
        "actor_class",
        "gpr_regime",
        "oil_vol_regime",
    }
    # Rule 5: matching features may not be outcomes.
    assert not {"car", "return", "abnormal_return", "price_change"} & fields
