"""M4: analog matching engine."""

from __future__ import annotations

from datetime import UTC, datetime

from tremor.analog import features_for, match_analogs, similarity
from tremor.analog import independent_analog_count
from tremor.schemas.analog import MIN_ANALOGS
from tremor.schemas.common import LicenseClass

TARGET_T = datetime(2024, 1, 1, tzinfo=UTC)
NOW = datetime(2026, 1, 1, tzinfo=UTC)


def test_eligibility_is_strictly_prior() -> None:
    from datetime import timedelta

    target_features = features_for(subtype="vessel_attack", chokepoint_id="hormuz", actor_class="unknown")
    candidates = [
        ("prior", target_features, TARGET_T - timedelta(days=10), LicenseClass.COMMERCIAL_OK),
        ("same_instant", target_features, TARGET_T, LicenseClass.COMMERCIAL_OK),
        ("later", target_features, TARGET_T + timedelta(days=1), LicenseClass.COMMERCIAL_OK),
    ]
    result = match_analogs(
        event_id="target",
        target_features=target_features,
        target_first_reported_at=TARGET_T,
        candidates=candidates,
        pipeline_run_id="test",
        source_ids=("s1",),
        now=NOW,
    )
    assert [a.analog_event_id for a in result.analogs] == ["prior"]


def test_insufficient_data_floor() -> None:
    from datetime import timedelta

    target_features = features_for(subtype="vessel_attack", chokepoint_id="hormuz", actor_class="unknown")
    candidates = [
        (f"c{i}", target_features, TARGET_T - timedelta(days=i + 1), LicenseClass.COMMERCIAL_OK)
        for i in range(MIN_ANALOGS - 1)
    ]
    result = match_analogs(
        event_id="target",
        target_features=target_features,
        target_first_reported_at=TARGET_T,
        candidates=candidates,
        pipeline_run_id="test",
        source_ids=("s1",),
        now=NOW,
    )
    assert not result.is_usable
    assert result.status == "insufficient_data"
    assert result.sample_size == MIN_ANALOGS - 1


def test_similarity_uses_only_allowlisted_features() -> None:
    target = features_for(subtype="vessel_attack", chokepoint_id="hormuz", actor_class="unknown")
    same = features_for(subtype="vessel_attack", chokepoint_id="hormuz", actor_class="unknown")
    breakdown = similarity(target, same)
    assert breakdown.total == 1.0
    assert {c.feature for c in breakdown.components} == {
        "subtype", "chokepoint_id", "actor_class", "gpr_regime", "oil_vol_regime"
    }


def test_confounded_candidates_are_excluded_by_default() -> None:
    """A confounded candidate is dropped by default, and only by default."""
    from datetime import timedelta

    target_features = features_for(
        subtype="vessel_attack", chokepoint_id="hormuz", actor_class="unknown"
    )
    candidates = [
        (f"ok{i}", target_features, TARGET_T - timedelta(days=i), LicenseClass.COMMERCIAL_OK, False)
        for i in range(1, MIN_ANALOGS + 1)
    ]
    candidates.append(
        ("confounded", target_features, TARGET_T - timedelta(days=9), LicenseClass.COMMERCIAL_OK, True)
    )
    excluded = match_analogs(
        event_id="target",
        target_features=target_features,
        target_first_reported_at=TARGET_T,
        candidates=candidates,
        pipeline_run_id="test",
        source_ids=("s1",),
        now=NOW,
    )
    excluded_ids = [a.analog_event_id for a in excluded.analogs]
    assert "confounded" not in excluded_ids
    assert excluded.is_usable  # enough clean analogs remain

    included = match_analogs(
        event_id="target",
        target_features=target_features,
        target_first_reported_at=TARGET_T,
        candidates=candidates,
        pipeline_run_id="test",
        source_ids=("s1",),
        now=NOW,
        exclude_confounded=False,
    )
    assert "confounded" in [a.analog_event_id for a in included.analogs]


def test_ranking_is_deterministic() -> None:
    from datetime import timedelta

    target_features = features_for(subtype="vessel_attack", chokepoint_id="hormuz", actor_class="unknown")
    other = features_for(subtype="mining_threat", chokepoint_id="suez", actor_class="state_actor")
    candidates = [
        ("b_exact", target_features, TARGET_T - timedelta(days=3), LicenseClass.COMMERCIAL_OK),
        ("a_exact", target_features, TARGET_T - timedelta(days=2), LicenseClass.COMMERCIAL_OK),
        ("c_different", other, TARGET_T - timedelta(days=1), LicenseClass.COMMERCIAL_OK),
    ]
    result = match_analogs(
        event_id="target",
        target_features=target_features,
        target_first_reported_at=TARGET_T,
        candidates=candidates,
        pipeline_run_id="test",
        source_ids=("s1",),
        now=NOW,
    )
    assert [a.analog_event_id for a in result.analogs] == ["a_exact", "b_exact", "c_different"]


# -- campaign-level independence (independent_analog_count) ------------------------------


def test_all_analogs_in_one_campaign_are_one_independent_group() -> None:
    ids = ["a", "b", "c", "d", "e"]
    cluster_of = {i: "red_sea_2023_24" for i in ids}
    n_independent, n_lacking = independent_analog_count(ids, cluster_of)
    assert n_independent == 1
    assert n_lacking == 0


def test_events_without_cluster_id_count_as_their_own_cluster_but_are_flagged() -> None:
    ids = ["a", "b", "c"]
    cluster_of = {"a": "red_sea_2023_24", "b": None, "c": None}
    n_independent, n_lacking = independent_analog_count(ids, cluster_of)
    assert n_independent == 3
    assert n_lacking == 2


def test_no_cluster_data_anywhere_is_not_recorded() -> None:
    ids = ["a", "b"]
    n_independent, n_lacking = independent_analog_count(ids, {})
    assert n_independent is None
    assert n_lacking == 2
