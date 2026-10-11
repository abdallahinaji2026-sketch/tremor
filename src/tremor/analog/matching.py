"""Analog matching engine (M4).

Schemas live in `tremor.schemas.analog`; this module does the matching.

Rules (from CLAUDE.md / CUT.md):
  * eligibility is `analog.first_reported_at < target.first_reported_at`, strictly,
    in world time — never `known_at`;
  * features only: subtype, chokepoint, actor_class (and regime tags when the
    caller has them). Reactions are outputs, never matching features;
  * fewer than MIN_ANALOGS matches => status insufficient_data, no statistics.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import datetime

from tremor.schemas.analog import (
    MIN_ANALOGS,
    AnalogFeatures,
    AnalogLink,
    AnalogSet,
    SimilarityBreakdown,
    SimilarityComponent,
    check_analog_eligibility,
)
from tremor.schemas.common import LicenseClass

#: Fixed, versioned feature weights. A change here is a params change, and the
#: caller is expected to bump the analog-matching params hash.
FEATURE_WEIGHTS: dict[str, float] = {
    "subtype": 0.4,
    "chokepoint_id": 0.3,
    "actor_class": 0.2,
    "gpr_regime": 0.05,
    "oil_vol_regime": 0.05,
}


def features_for(
    *,
    subtype: str,
    chokepoint_id: str,
    actor_class: str,
    gpr_regime: str = "unknown",
    oil_vol_regime: str = "unknown",
) -> AnalogFeatures:
    return AnalogFeatures(
        subtype=subtype,
        chokepoint_id=chokepoint_id,
        actor_class=actor_class,
        gpr_regime=gpr_regime,
        oil_vol_regime=oil_vol_regime,
    )


def similarity(target: AnalogFeatures, candidate: AnalogFeatures) -> SimilarityBreakdown:
    """Exact-match, weighted similarity over allowlisted features only."""
    components: list[SimilarityComponent] = []
    for feature, weight in FEATURE_WEIGHTS.items():
        t_val = getattr(target, feature)
        c_val = getattr(candidate, feature)
        score = 1.0 if t_val == c_val else 0.0
        components.append(
            SimilarityComponent(
                feature=feature,
                similarity_weight=weight,
                score=score,
                note=f"{feature}: {t_val!r} vs {c_val!r}",
            )
        )
    total = sum(c.similarity_weight * c.score for c in components)
    return SimilarityBreakdown(components=tuple(components), total=total)


def match_analogs(
    *,
    event_id: str,
    target_features: AnalogFeatures,
    target_first_reported_at: datetime,
    candidates: Iterable[tuple[str, AnalogFeatures, datetime, LicenseClass] | tuple[str, AnalogFeatures, datetime, LicenseClass, bool]],
    pipeline_run_id: str,
    source_ids: Sequence[str],
    now: datetime,
    min_analogs: int = MIN_ANALOGS,
    target_cluster_id: str | None = None,
    cluster_of: dict[str, str | None] | None = None,
    exclude_same_cluster: bool = True,
    exclude_confounded: bool = True,
) -> AnalogSet:
    """Rank strictly-prior candidates by similarity; enforce the n>=5 floor.

    Cluster rule: when `exclude_same_cluster` is true (the DEFAULT), a candidate
    whose cluster equals the target's cluster is excluded — linked events are not
    independent evidence. A candidate with no cluster is never excluded by this
    rule; such pairs are reported as "not recorded" via `independent_analogs`.
    """
    cluster_of = cluster_of or {}
    links: list[AnalogLink] = []
    for c in candidates:
        if len(c) >= 5:
            analog_id, features, first_reported_at, license_class, confounded_cand = c
        else:
            analog_id, features, first_reported_at, license_class = c  # type: ignore[misc]
            confounded_cand = False
        if analog_id == event_id:
            continue
        if exclude_confounded and confounded_cand:
            continue
        try:
            check_analog_eligibility(
                analog_first_reported_at=first_reported_at,
                target_first_reported_at=target_first_reported_at,
            )
        except ValueError:
            continue  # ineligible: not strictly prior. Not an error, just excluded.
        if exclude_same_cluster and target_cluster_id is not None:
            analog_cluster = cluster_of.get(analog_id)
            if analog_cluster is not None and analog_cluster == target_cluster_id:
                continue
        breakdown = similarity(target_features, features)
        links.append(
            AnalogLink(
                id=f"{event_id}__{analog_id}",
                event_id=event_id,
                analog_event_id=analog_id,
                similarity=breakdown.total,
                breakdown=breakdown,
                target_occurred_at=target_first_reported_at.isoformat(),
                analog_occurred_at=first_reported_at.isoformat(),
                status="ok",
                license_class=license_class,
                source_ids=tuple(source_ids) or (analog_id,),
                pipeline_run_id=pipeline_run_id,
                valid_from=first_reported_at,
                known_at=now,
            )
        )
    # Deterministic rank: similarity desc, then analog_event_id asc.
    links.sort(key=lambda link: (-link.similarity, link.analog_event_id))
    status = "ok" if len(links) >= min_analogs else "insufficient_data"
    return AnalogSet(event_id=event_id, status=status, analogs=tuple(links), sample_size=len(links))


def independent_analog_count(
    analog_event_ids: Iterable[str],
    cluster_of: dict[str, str | None],
) -> tuple[int | None, int]:
    """Campaign-level independence: distinct cluster_ids among the analogs.

    Returns (n_independent, n_lacking_cluster).

      * n_independent is the number of DISTINCT cluster_ids. Events inside one
        campaign are one unfolding situation, so they are one cluster, not N.
      * An event with no cluster_id is its own singleton cluster (it may be
        independent), but it is counted in n_lacking_cluster so the Limits box
        can say "N events lack cluster_id" instead of implying confidence we
        do not have.
      * n_independent is None ("not recorded") when NO analog has a cluster
        assignment — independence is then unknown, never guessed.
    """
    ids = list(analog_event_ids)
    clusters = [cluster_of.get(i) for i in ids]
    if not any(c is not None for c in clusters):
        return None, len(ids)
    keys = {c if c is not None else f"__singleton__{i}" for i, c in zip(ids, clusters, strict=True)}
    n_lacking = sum(1 for c in clusters if c is None)
    return len(keys), n_lacking


__all__ = ["FEATURE_WEIGHTS", "features_for", "independent_analog_count", "match_analogs", "similarity"]
