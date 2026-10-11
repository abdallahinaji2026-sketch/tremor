"""Ledger loader: YAML -> validated Event rows, gated by scope.yaml.

Two jobs:
  1. validate the ledger on its own terms (>=2 sources, sane timing, unique ids);
  2. gate it through scope.yaml, so an out-of-slice subtype or chokepoint is refused
     before anything is written.

The loader returns rows ready for `tremor.db.append.append_rows`. It does not write.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from tremor.config.scope import Scope, get_scope
from tremor.ledger.models import (
    BEACHHEAD_SUBTYPES,
    LedgerEvent,
    load_ledger,
    load_sanity_cases,
)

REPO_ROOT = Path(__file__).resolve().parents[3]
LEDGER_PATH = REPO_ROOT / "ledger_seed" / "events.yaml"
REJECTS_PATH = REPO_ROOT / "data" / "curated" / "event_rejects.json"


class LedgerValidationError(ValueError):
    """A ledger field fails a cross-check against scope.yaml."""


def gate_ledger_event(event: LedgerEvent, scope: Scope | None = None) -> None:
    """Pass one ledger event through the scope gate. Raises OutOfScope on refusal.

    cluster_id must equal a declared campaign id: a cluster is one unfolding
    situation inside a campaign. An unknown cluster_id is a validation
    FAILURE, never silently accepted.
    """
    scope = scope or get_scope()
    scope.check_event_type(event.event_type.value)
    scope.check_subtype(event.subtype)
    scope.check_chokepoint(event.chokepoint_id)
    scope.check_actor_class(event.actor_class.value)
    if event.campaign_id:
        scope.check_campaign(event.campaign_id)
    if event.cluster_id is not None and event.cluster_id not in scope.campaigns:
        raise LedgerValidationError(
            f"{event.id}: cluster_id {event.cluster_id!r} is not a declared campaign "
            f"(declared: {', '.join(sorted(scope.campaigns)) or '(none)'}). "
            "cluster_id must equal a campaign id from config/scope.yaml."
        )


def load_gated_events(
    path: Path | str = LEDGER_PATH,
    scope: Scope | None = None,
    *,
    known_at: datetime | None = None,
) -> list[LedgerEvent]:
    """Load the ledger and gate every event. Refuses the whole file on any failure."""
    scope = scope or get_scope()
    ledger = load_ledger(path)
    gated: list[LedgerEvent] = []
    for event in ledger.events:
        gate_ledger_event(event, scope)
        gated.append(event)
    return gated


def to_event_rows(
    events: Iterable[LedgerEvent],
    *,
    pipeline_run_id: str,
    known_at: datetime | None = None,
    rejects_path: Path | str = REJECTS_PATH,
) -> list[dict[str, Any]]:
    """Convert gated ledger events into `event` table rows.

    Temporal triple:
      valid_from = the event's own first_reported_at (when the fact became true)
      known_at   = ingest time, because the ledger is BACKFILLED. This is the exact
                   reason analog eligibility must not use known_at.

    A row whose `known_at` would precede its `valid_from` (a future-dated fact)
    is REJECTED, not patched: `known_at` is never rewritten. Rejected rows land
    in `rejects_path` with a reason, and are counted in the load summary.
    """
    learned = known_at or datetime.now(UTC)
    rows: list[dict[str, Any]] = []
    rejects: list[dict[str, Any]] = []
    for event in events:
        if event.occurred_at < event.first_reported_at:
            valid_from = event.occurred_at
        else:
            valid_from = event.first_reported_at
        if learned < valid_from:
            # Future-dated fact. See CUT.md: not supported, and known_at is never
            # back-dated to satisfy the invariant.
            rejects.append(
                {
                    "id": event.id,
                    "reason": "future_dated: known_at precedes valid_from",
                    "valid_from": valid_from.isoformat(),
                    "known_at": learned.isoformat(),
                }
            )
            continue
        rows.append(
            {
                "id": event.id,
                "event_type": event.event_type.value,
                "subtype": event.subtype,
                "chokepoint_id": event.chokepoint_id,
                "occurred_at": event.occurred_at,
                "occurred_at_precision": event.occurred_at_precision.value,
                "first_reported_at": event.first_reported_at,
                "first_reported_precision": event.first_reported_precision.value,
                "is_out_of_slice": event.is_out_of_slice,
                "verification_status": event.verification_status.value,
                "campaign_id": event.campaign_id,
                "ledger_ref": "ledger_seed/events.yaml",
                "valid_from": valid_from,
                "valid_to": datetime(9999, 12, 31, tzinfo=UTC),
                "known_at": learned,
                "pipeline_run_id": pipeline_run_id,
                "source_ids": list(event.source_ids),
                "license_class": event.license_class.value,
            }
        )
    _write_rejects(rejects_path, rejects)
    return rows


def _write_rejects(rejects_path: Path | str, rejects: list[dict[str, Any]]) -> None:
    path = Path(rejects_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(rejects, indent=2) + "\n", encoding="utf-8")


def to_source_rows(
    events: Iterable[LedgerEvent],
    *,
    pipeline_run_id: str,
    known_at: datetime | None = None,
) -> list[dict[str, Any]]:
    """Convert ledger sources into `source_document` rows."""
    learned = known_at or datetime.now(UTC)
    rows: list[dict[str, Any]] = []
    for event in events:
        for source in event.sources:
            rows.append(
                {
                    "id": source.id,
                    "title": source.title,
                    "publisher": source.publisher,
                    "url": source.url,
                    "retrieved_at": source.retrieved_at or learned,
                    "license_class": source.license_class.value,
                    "valid_from": event.first_reported_at,
                    "valid_to": datetime(9999, 12, 31, tzinfo=UTC),
                    "known_at": learned,
                    "pipeline_run_id": pipeline_run_id,
                    "source_ids": [source.id],
                }
            )
    return rows


def find_campaign_without_cluster(events: Iterable[LedgerEvent]) -> list[str]:
    """Events that name a campaign but carry no cluster_id.

    A cluster is one unfolding situation inside a campaign (see gate_ledger_event).
    A campaign event with no cluster_id cannot be grouped for independence, and the
    report build hard-fails on a beachhead subtype (vessel_attack/vessel_seizure)
    in that state. cluster_id is explicit, never derived here.
    """
    return [e.id for e in events if e.campaign_id and not e.cluster_id]


def assert_beachhead_has_cluster(events: Iterable[LedgerEvent]) -> list[str]:
    """Return beachhead events that have a campaign but no cluster_id (build-blocks).

    The report pipeline calls this and raises when it returns a non-empty list.
    """
    return [
        e.id
        for e in events
        if e.campaign_id and not e.cluster_id and e.subtype in BEACHHEAD_SUBTYPES
    ]


def ledger_summary(events: list[LedgerEvent], rejects: Sequence[dict[str, Any]] | None = None) -> str:
    """Human-readable ledger state, for the CLI."""
    lines = [f"ledger events: {len(events)}"]
    unverified = [e for e in events if not e.date_verified]
    lines.append(f"  unverified dates : {len(unverified)} of {len(events)}")
    if rejects is not None:
        lines.append(f"  rejected rows    : {len(rejects)} (future-dated, known_at < valid_from)")
    no_cluster = find_campaign_without_cluster(events)
    if no_cluster:
        lines.append(f"  campaign without cluster_id: {', '.join(no_cluster)}")
    for event in events:
        flag = "UNVERIFIED" if not event.date_verified else "verified"
        campaign = f" campaign={event.campaign_id}" if event.campaign_id else ""
        lines.append(
            f"  {event.first_reported_at.date().isoformat()}  {event.id:<34} "
            f"{event.subtype:<28} {event.chokepoint_id:<14} {flag}{campaign}"
        )
    return "\n".join(lines)


__all__ = [
    "BEACHHEAD_SUBTYPES",
    "LEDGER_PATH",
    "REJECTS_PATH",
    "LedgerValidationError",
    "assert_beachhead_has_cluster",
    "find_campaign_without_cluster",
    "gate_ledger_event",
    "ledger_summary",
    "load_gated_events",
    "load_sanity_cases",
    "to_event_rows",
    "to_source_rows",
]
