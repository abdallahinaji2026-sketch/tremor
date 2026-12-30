"""5-stage Entity Resolution (ER) pipeline for Tremor Ontology objects.

Stages:
1. Standardization & normalization
2. Blocking (token/prefix keys to avoid O(n^2) comparisons)
3. Comparison & feature scoring (exact token overlap + sequence similarity)
4. Classification into AUTO_MATCH, REVIEW_BAND, NON_MATCH
5. Human-in-the-loop review queue (approve/merge or reject)
"""

from __future__ import annotations

from dataclasses import dataclass
from difflib import SequenceMatcher
import re
from typing import Iterable

from pydantic import BaseModel

from .ontology import build_ontology_objects, list_resolutions

_STOP_WORDS = frozenset({
    "inc", "ltd", "llc", "corp", "corporation", "co", "company",
    "shipping", "group", "holdings", "international", "intl", "the", "of", "and",
})


def normalize_label(text: str) -> str:
    """Stage 1: Standardization — lowercase, strip punctuation and corporate suffixes."""
    cleaned = re.sub(r"[^a-z0-9\s]", " ", text.lower())
    tokens = [t for t in cleaned.split() if t and t not in _STOP_WORDS]
    return " ".join(tokens)


def _blocking_keys(norm: str, obj_type: str) -> set[str]:
    """Stage 2: Blocking — generate candidate bucket keys."""
    keys: set[str] = set()
    tokens = norm.split()
    for tok in tokens:
        if len(tok) >= 3:
            keys.add(f"{obj_type}:tok:{tok[:4]}")
    if tokens:
        keys.add(f"{obj_type}:first:{tokens[0][:3]}")
    return keys


def _score_pair(norm_a: str, norm_b: str) -> tuple[float, list[str]]:
    """Stage 3: Comparison & Feature Scoring."""
    if not norm_a or not norm_b:
        return 0.0, []

    tokens_a = set(norm_a.split())
    tokens_b = set(norm_b.split())
    overlap = tokens_a & tokens_b
    union = tokens_a | tokens_b
    jaccard = len(overlap) / len(union) if union else 0.0

    seq_ratio = SequenceMatcher(None, norm_a, norm_b).ratio()
    prefix_boost = 0.1 if norm_a[:4] == norm_b[:4] and len(norm_a) >= 4 else 0.0

    score = min(1.0, round(0.45 * jaccard + 0.55 * seq_ratio + prefix_boost, 3))
    features: list[str] = []
    if overlap:
        features.append(f"shared_tokens:{','.join(sorted(overlap))}")
    features.append(f"seq:{seq_ratio:.2f}")
    if prefix_boost > 0:
        features.append("prefix_match")
    return score, features


class ERCandidate(BaseModel):
    object_a_id: str
    object_a_label: str
    object_b_id: str
    object_b_label: str
    object_type: str
    score: float
    band: str  # AUTO_MATCH | REVIEW_BAND
    features: list[str]


_REJECTED_PAIRS: set[tuple[str, str]] = set()


def reject_candidate_pair(id_a: str, id_b: str) -> None:
    pair = tuple(sorted((id_a, id_b)))
    _REJECTED_PAIRS.add((pair[0], pair[1]))


def scan_er_candidates(min_score: float = 0.55) -> list[ERCandidate]:
    """Run stages 1-4 across current Ontology objects and return reviewable candidates."""
    objects = build_ontology_objects()
    existing_merged: set[str] = set()
    for res in list_resolutions():
        if res.status == "CANONICAL":
            existing_merged.add(res.canonical_object_pk)
            existing_merged.update(res.other_object_pks)

    # Stage 1 & 2: Normalize and build blocking buckets
    buckets: dict[str, list[tuple[str, str, str, str]]] = {}
    for obj in objects:
        if obj.id in existing_merged:
            continue
        norm = normalize_label(obj.label)
        if not norm:
            continue
        entry = (obj.id, obj.label, obj.object_type, norm)
        for key in _blocking_keys(norm, obj.object_type):
            buckets.setdefault(key, []).append(entry)

    # Stage 3 & 4: Score candidate pairs and classify
    seen_pairs: set[tuple[str, str]] = set()
    candidates: list[ERCandidate] = []

    for entries in buckets.values():
        if len(entries) < 2:
            continue
        for i in range(len(entries)):
            for j in range(i + 1, len(entries)):
                id_a, lbl_a, type_a, norm_a = entries[i]
                id_b, lbl_b, _type_b, norm_b = entries[j]
                if id_a == id_b:
                    continue
                pair = tuple(sorted((id_a, id_b)))
                pair_key = (pair[0], pair[1])
                if pair_key in seen_pairs or pair_key in _REJECTED_PAIRS:
                    continue
                seen_pairs.add(pair_key)

                score, features = _score_pair(norm_a, norm_b)
                if score < min_score:
                    continue
                band = "AUTO_MATCH" if score >= 0.88 else "REVIEW_BAND"
                candidates.append(
                    ERCandidate(
                        object_a_id=id_a,
                        object_a_label=lbl_a,
                        object_b_id=id_b,
                        object_b_label=lbl_b,
                        object_type=type_a,
                        score=score,
                        band=band,
                        features=features,
                    )
                )

    candidates.sort(key=lambda c: c.score, reverse=True)
    return candidates
