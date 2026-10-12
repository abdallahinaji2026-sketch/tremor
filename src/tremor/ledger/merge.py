"""`tremor curation merge`: fold validated curation rows into ledger_seed/events.yaml.

File to file, fully offline. Nothing here touches the database (`tremor ledger
load` still does that).

Semantics
  * A curation row must carry an `id` slug; that id is the merge key.
  * Curation owns: date, first_reported_at, first_reported_precision,
    source_urls, actor_class, chokepoint_id, subtype, date_verified,
    independence_note, cluster_id, campaign_id (optional), causally_linked_to,
    confounded, confound_reason and vessels. Everything else on an existing
    ledger event is never changed. An omitted `vessels` key leaves the ledger's
    list untouched; an explicit list (even []) is applied when the row updates
    an existing event.
  * title/confound_notes are SEED-ON-CREATE: written only when an event is
    ADDed; on an existing event a difference is an INFO line, never a write.
  * cluster_id: unset->set is an UPDATE, equal is UNCHANGED, set to a
    different value is a CONFLICT and is never written. campaign_id defaults to
    the curation cluster_id.
  * Outcomes: ADD | UNCHANGED | UPDATE | CONFLICT | REJECT | POSSIBLE_DUPLICATE.
  * Atomic: if any row is REJECT/CONFLICT/POSSIBLE_DUPLICATE, nothing is
    written and the exit status is non-zero.
  * Dry-run is the default. --apply writes ADDs; --apply --update-existing also
    writes UPDATEs. No ruamel.yaml dependency, so existing blocks are edited as
    text, line by line, preserving comments and formatting.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import yaml

from tremor.config.scope import OutOfScope
from tremor.ledger.loader import BEACHHEAD_SUBTYPES, LEDGER_PATH, gate_ledger_event, load_ledger
from tremor.ledger.models import LedgerEvent, validate_curation_row
from tremor.ledger.sources import SourceError, build_ledger_sources

class MergeBlocked(ValueError):
    """One or more rows block the write (REJECT/CONFLICT/POSSIBLE_DUPLICATE)."""


class MergeWriteError(ValueError):
    """The ledger file could not be edited safely."""


#: Fields the curation row drives on an existing event (when `--update-existing`).
OWNED_FIELDS = frozenset(
    {
        "occurred_at",
        "occurred_at_precision",
        "first_reported_at",
        "first_reported_precision",
        "actor_class",
        "chokepoint_id",
        "subtype",
        "date_verified",
        "cluster_id",
        "campaign_id",
        "causally_linked_to",
        "confounded",
        "confound_reason",
        "vessels",
    }
)

#: Fields that define which event this is. A mismatch under an id is never an
#: update: the ledger has a different event and the row is refused.
IDENTITY_FIELDS = frozenset({"subtype", "chokepoint_id", "occurred_at"})

#: Written only when an event is ADDed; an existing event's value always wins.
SEED_ON_CREATE_FIELDS = frozenset({"title", "confound_notes"})


class _LedgerDumper(yaml.SafeDumper):
    """PyYAML dumper that matches the ledger's hand-written style.

    Block sequences are indented (not flush) and mappings always render in block
    style, so `sources:` entries look like the rest of the file instead of the
    `- {id: ..., title: ...}` flow form PyYAML picks by default. Shallow scalar
    lists (e.g. `vessels: [Galaxy Leader]`) stay inline, matching the ledger.
    """

    def increase_indent(self, flow: bool = False, indentless: bool = False) -> str:
        return super().increase_indent(flow, False)

    def represent_mapping(self, tag: Any, mapping: Any, flow_style: bool | None = None) -> yaml.MappingNode:
        node = super().represent_mapping(tag, mapping, flow_style)
        if flow_style is None:
            node.flow_style = False
        return node


def _scalar_yaml(value: Any) -> str:
    """Render one ledger scalar the way the ledger writes it."""
    if isinstance(value, datetime):
        return value.isoformat().replace("+00:00", "Z")
    if isinstance(value, bool):
        return "true" if value else "false"
    if value is None:
        return "null"
    if isinstance(value, (list, tuple)):
        # The ledger keeps short lists inline: `vessels: [Rubymar]`, `...: []`.
        return yaml.safe_dump(list(value), default_flow_style=True, allow_unicode=True).strip()
    text = yaml.safe_dump(value, allow_unicode=True).strip()
    # A root-level plain scalar comes back with a `...` document-end marker
    # ("verified\n..."); drop it so the value can be written back on one line.
    if text.endswith("\n..."):
        text = text[: -len("\n...")].rstrip()
    return text


def _parse_iso(value: str) -> datetime:
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


@dataclass(frozen=True, slots=True)
class RowPlan:
    """One curation row's merge outcome."""

    event_id: str
    outcome: str  # ADD | UNCHANGED | UPDATE | CONFLICT | REJECT | POSSIBLE_DUPLICATE
    reasons: tuple[str, ...] = ()
    diffs: tuple[str, ...] = ()
    info: tuple[str, ...] = ()
    new_event: LedgerEvent | None = None
    updates: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class MergePlan:
    rows: tuple[RowPlan, ...]

    @property
    def blocked(self) -> tuple[str, ...]:
        return tuple(r.event_id for r in self.rows if r.outcome in ("REJECT", "CONFLICT", "POSSIBLE_DUPLICATE"))

    @property
    def counts(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for r in self.rows:
            counts[r.outcome] = counts.get(r.outcome, 0) + 1
        return counts


def build_event(
    row: dict[str, Any],
    *,
    registry: Mapping[str, Any] | None = None,
    cache: Mapping[str, Any] | None = None,
) -> LedgerEvent:
    """Map one curation row to a full LedgerEvent (the galaxy_leader convention).

    Raises SourceError or pydantic errors; the caller turns them into REJECTs.
    """
    cluster = str(row["cluster_id"])
    occurred_at = datetime.strptime(str(row["date"]), "%Y-%m-%d").replace(tzinfo=UTC)
    event_dict: dict[str, Any] = {
        "id": str(row["id"]),
        "event_type": "chokepoint_disruption",
        "subtype": row["subtype"],
        "chokepoint_id": row["chokepoint_id"],
        "occurred_at": occurred_at,
        "occurred_at_precision": "day",
        "first_reported_at": _parse_iso(str(row["first_reported_at"])),
        "first_reported_precision": row.get("first_reported_precision", "unknown"),
        "actor_class": row["actor_class"],
        "title": row.get("title", ""),
        "vessels": tuple(row.get("vessels") or ()),
        "campaign_id": row.get("campaign_id") or cluster,
        "verification_status": "verified" if bool(row.get("date_verified", False)) else "pending",
        "date_verified": bool(row.get("date_verified", False)),
        "cluster_id": cluster,
        "causally_linked_to": row.get("causally_linked_to"),
        "confound_notes": row.get("confound_notes", ""),
        "confounded": bool(row.get("confounded", False)),
        "confound_reason": row.get("confound_reason"),
        "sources": build_ledger_sources(row.get("source_urls", []), registry=registry, cache=cache),
    }
    event = LedgerEvent.model_validate(event_dict)
    gate_ledger_event(event)
    return event


def _owned_values(row: dict[str, Any]) -> dict[str, Any]:
    cluster = str(row["cluster_id"])
    return {
        "occurred_at": datetime.strptime(str(row["date"]), "%Y-%m-%d").replace(tzinfo=UTC),
        "occurred_at_precision": "day",
        "first_reported_at": _parse_iso(str(row["first_reported_at"])),
        "first_reported_precision": row.get("first_reported_precision", "unknown"),
        "actor_class": row["actor_class"],
        "chokepoint_id": row["chokepoint_id"],
        "subtype": row["subtype"],
        "date_verified": bool(row.get("date_verified", False)),
        "cluster_id": cluster,
        "campaign_id": row.get("campaign_id") or cluster,
        "causally_linked_to": row.get("causally_linked_to"),
        "confounded": bool(row.get("confounded", False)),
        "confound_reason": row.get("confound_reason"),
        "vessels": tuple(row.get("vessels") or ()),
    }


def _owned_values_event(event: LedgerEvent) -> dict[str, Any]:
    return {
        "occurred_at": event.occurred_at,
        "occurred_at_precision": event.occurred_at_precision.value,
        "first_reported_at": event.first_reported_at,
        "first_reported_precision": event.first_reported_precision.value,
        "actor_class": event.actor_class.value,
        "chokepoint_id": event.chokepoint_id,
        "subtype": event.subtype,
        "date_verified": event.date_verified,
        "cluster_id": event.cluster_id,
        "campaign_id": event.campaign_id,
        "causally_linked_to": event.causally_linked_to,
        "confounded": event.confounded,
        "confound_reason": event.confound_reason,
        "vessels": tuple(event.vessels),
    }


def _validate_row(row: dict[str, Any]) -> list[str]:
    problems = list(validate_curation_row(row))
    event_id = row.get("id")
    if not event_id or not str(event_id).strip():
        problems.append("<no id>: curation row must carry an `id` slug")
    if row.get("confounded") is True:
        if not row.get("confound_reason"):
            problems.append(f"{event_id}: confounded=true requires a confound_reason")
        if not (row.get("confound_notes") or "").strip():
            problems.append(f"{event_id}: confounded=true requires non-empty confound_notes")
    return problems


def _is_possible_duplicate(row: dict[str, Any], events_by_id: dict[str, LedgerEvent], others: list[LedgerEvent]) -> str | None:
    try:
        occurred = datetime.strptime(str(row["date"]), "%Y-%m-%d").replace(tzinfo=UTC)
    except ValueError:
        return None
    for event in others:
        if event.id in events_by_id and event.id == row.get("id"):
            continue
        if event.subtype == row.get("subtype") and event.chokepoint_id == row.get("chokepoint_id"):
            if abs((occurred - event.occurred_at).total_seconds()) <= 86400:
                return event.id
    return None


def plan_merge(
    rows: list[dict[str, Any]],
    ledger_path: Path | str = LEDGER_PATH,
    *,
    registry: Mapping[str, Any] | None = None,
    cache: Mapping[str, Any] | None = None,
) -> MergePlan:
    """Classify every curation row against the current ledger. No writes."""
    ledger = load_ledger(ledger_path)
    events_by_id = {e.id: e for e in ledger.events}
    all_events = list(ledger.events)

    plans: list[RowPlan] = []
    for row in rows:
        problems = _validate_row(row)
        if problems:
            plans.append(RowPlan(event_id=str(row.get("id", "<none>")), outcome="REJECT", reasons=tuple(problems)))
            continue

        event_id = str(row["id"]).strip()
        existing = events_by_id.get(event_id)

        if existing is not None:
            # ---------- existing event: UNCHANGED / UPDATE / CONFLICT ----------
            wanted = _owned_values(row)
            have = _owned_values_event(existing)
            diffs: list[str] = []
            updates: dict[str, Any] = {}
            info: list[str] = []

            for fld in sorted(OWNED_FIELDS):
                if fld == "vessels" and "vessels" not in row:
                    # An omitted `vessels` means "leave the ledger's list alone";
                    # only an explicit list (even an empty one) is applied.
                    continue
                if wanted[fld] != have[fld]:
                    diffs.append(f"{fld}: ledger={have[fld]!r} curation={wanted[fld]!r}")
                    updates[fld] = wanted[fld]

            if existing.cluster_id is not None and existing.cluster_id != wanted["cluster_id"]:
                plans.append(
                    RowPlan(
                        event_id=event_id,
                        outcome="CONFLICT",
                        reasons=("cluster_id is already set to a different value and is never overwritten",),
                        diffs=tuple(diffs),
                    )
                )
                continue
            identity_diff = [d for d in diffs if d.split(":", 1)[0] in IDENTITY_FIELDS]
            if identity_diff:
                plans.append(
                    RowPlan(
                        event_id=event_id,
                        outcome="CONFLICT",
                        reasons=("identity fields differ: the ledger event is a different event than the curation row",),
                        diffs=tuple(identity_diff),
                    )
                )
                continue

            for fld in sorted(SEED_ON_CREATE_FIELDS):
                curation_value = (row.get(fld) or "").strip()
                ledger_value = getattr(existing, fld, "") or ""
                if curation_value and curation_value != ledger_value:
                    info.append(f"'{fld}' differs but is seed-on-create on {event_id}; ledger value kept")

            # `verification_status` is never curated directly: it follows
            # `date_verified`, so an event can never read `date_verified: true`
            # while still being `pending`. A `rejected` status is left alone.
            if "date_verified" in updates and existing.verification_status.value != "rejected":
                desired_status = "verified" if updates["date_verified"] else "pending"
                if desired_status != existing.verification_status.value:
                    diffs.append(
                        f"verification_status: ledger={existing.verification_status.value!r} "
                        f"curation={desired_status!r} (follows date_verified)"
                    )
                    updates["verification_status"] = desired_status

            plans.append(
                RowPlan(
                    event_id=event_id,
                    outcome="UNCHANGED" if not updates else "UPDATE",
                    diffs=tuple(diffs),
                    info=tuple(info),
                    updates=updates,
                )
            )
            continue

        # ---------- new event: POSSIBLE_DUPLICATE / REJECT / ADD ----------
        dup = _is_possible_duplicate(row, events_by_id, all_events)
        if dup is not None:
            plans.append(
                RowPlan(
                    event_id=event_id,
                    outcome="POSSIBLE_DUPLICATE",
                    reasons=(f"same subtype+chokepoint within 1 day of existing {dup}; give the row that event's id or fix the date",),
                )
            )
            continue

        if not (row.get("title") or "").strip():
            plans.append(RowPlan(event_id=event_id, outcome="REJECT", reasons=("ADD requires a non-empty title",)))
            continue
        if not (row.get("confound_notes") or "").strip():
            plans.append(RowPlan(event_id=event_id, outcome="REJECT", reasons=("ADD requires a non-empty confound_notes",)))
            continue

        try:
            event = build_event(row, registry=registry, cache=cache)
        except (SourceError, OutOfScope, ValueError) as exc:
            plans.append(RowPlan(event_id=event_id, outcome="REJECT", reasons=(str(exc),)))
            continue
        plans.append(RowPlan(event_id=event_id, outcome="ADD", new_event=event))

    # Deterministic order: occurred_at, then id. Rows without a parseable date last.
    def _sort_key(p: RowPlan) -> tuple[str, str]:
        for r in rows:
            if str(r.get("id")) == p.event_id:
                date = r.get("date", "")
                if isinstance(date, str):
                    try:
                        return (datetime.strptime(date, "%Y-%m-%d").isoformat(), p.event_id)
                    except ValueError:
                        pass
        return ("9999", p.event_id)

    plans.sort(key=_sort_key)
    return MergePlan(rows=tuple(plans))


def _event_dict(event: LedgerEvent) -> dict[str, Any]:
    """Ledger-style ordered dict for YAML output (omits empty optional fields)."""
    d: dict[str, Any] = {
        "id": event.id,
        "event_type": event.event_type.value,
        "subtype": event.subtype,
        "chokepoint_id": event.chokepoint_id,
        "occurred_at": event.occurred_at.isoformat().replace("+00:00", "Z"),
        "occurred_at_precision": event.occurred_at_precision.value,
        "first_reported_at": event.first_reported_at.isoformat().replace("+00:00", "Z"),
        "first_reported_precision": event.first_reported_precision.value,
        "actor_class": event.actor_class.value,
        "title": event.title,
        "vessels": list(event.vessels),
        "campaign_id": event.campaign_id,
        "verification_status": event.verification_status.value,
        "date_verified": event.date_verified,
        "cluster_id": event.cluster_id,
    }
    if event.causally_linked_to is not None:
        d["causally_linked_to"] = event.causally_linked_to
    d["confound_notes"] = event.confound_notes
    if event.confounded:
        d["confounded"] = True
    if event.confound_reason is not None:
        d["confound_reason"] = event.confound_reason
    d["sources"] = [
        {
            "id": s.id,
            "title": s.title,
            "publisher": s.publisher,
            "url": s.url,
            "license_class": s.license_class.value,
            "retrieved_at": s.retrieved_at.isoformat().replace("+00:00", "Z") if s.retrieved_at else None,
        }
        for s in event.sources
    ]
    return d


def _render_add_block(event: LedgerEvent) -> str:
    """Render one event as a `  - id: ...` block, appended to the events list."""
    d = _event_dict(event)
    text = yaml.dump(d, Dumper=_LedgerDumper, sort_keys=False, default_flow_style=None, allow_unicode=True, width=120).rstrip("\n")
    lines = text.split("\n")
    out = ["  - " + lines[0]]
    out.extend("    " + line for line in lines[1:])
    return "\n".join(out)


def _apply_owned_updates(text: str, updates_by_event: dict[str, dict[str, Any]]) -> str:
    """Line-level edits for curation-owned scalar fields, preserving everything else.

    Multi-line folded values (e.g. confound_reason: >-) are replaced wholesale by
    their single-line form; inserts go just before the `sources:` line.
    """
    lines = text.split("\n")
    for event_id, updates in updates_by_event.items():
        start = next(
            (i for i, ln in enumerate(lines) if ln.strip() == f"- id: {event_id}"),
            None,
        )
        if start is None:
            raise MergeWriteError(f"cannot locate {event_id} in the ledger for in-place update")
        end = len(lines)
        for i in range(start + 1, len(lines)):
            ln = lines[i]
            if ln.startswith("  - ") or (ln and ln[0] not in " \t"):
                end = i
                break
        for fld, value in updates.items():
            match_idx = None
            for m in range(start, end):
                if re.match(rf"^\s*{re.escape(fld)}:\s", lines[m]):
                    match_idx = m
                    break
            if match_idx is None:
                insert_at = end
                for m in range(start, end):
                    if lines[m].lstrip().startswith("sources:"):
                        insert_at = m
                        break
                lines.insert(insert_at, f"    {fld}: {_scalar_yaml(value)}")
                end += 1
                continue
            line = lines[match_idx]
            indent = line[: len(line) - len(line.lstrip())]
            if line.strip().endswith((">-", ">", "|", "|-")):
                cont_end = match_idx + 1
                field_indent = len(indent)
                while cont_end < end and len(lines[cont_end]) - len(lines[cont_end].lstrip()) > field_indent:
                    cont_end += 1
                lines[match_idx:cont_end] = [f"{indent}{fld}: {_scalar_yaml(value)}"]
            else:
                lines[match_idx] = f"{indent}{fld}: {_scalar_yaml(value)}"
    return "\n".join(lines)


def apply_merge(plan: MergePlan, ledger_path: Path | str = LEDGER_PATH, *, update_existing: bool) -> tuple[int, int]:
    """Write ADDs and (with update_existing) UPDATEs. Atomic: refuses blocked rows.

    Returns (n_added, n_updated). Raises MergeBlocked when any row is
    REJECT/CONFLICT/POSSIBLE_DUPLICATE — nothing is written.
    """
    if plan.blocked:
        raise MergeBlocked(
            "merge refused; no write: " + ", ".join(f"{eid}={o}" for eid, o in
                [(r.event_id, r.outcome) for r in plan.rows if r.outcome in ("REJECT", "CONFLICT", "POSSIBLE_DUPLICATE")])
        )
    path = Path(ledger_path)
    text = path.read_text(encoding="utf-8")

    updates_by_event = {r.event_id: r.updates for r in plan.rows if r.outcome == "UPDATE"}
    if update_existing and updates_by_event:
        text = _apply_owned_updates(text, updates_by_event)

    adds = [r for r in plan.rows if r.outcome == "ADD" and r.new_event is not None]
    if adds:
        lines = text.split("\n")
        events_idx = next(i for i, ln in enumerate(lines) if ln.strip() == "events:")
        insert_at = len(lines)
        for i in range(events_idx + 1, len(lines)):
            if lines[i].strip() and lines[i][0] not in " \t":
                insert_at = i
                break
        # Drop the trailing blank line(s) so the inserted block supplies the only
        # separator; otherwise the original blank is left behind as a double gap.
        while insert_at > events_idx and lines[insert_at - 1].strip() == "":
            del lines[insert_at - 1]
            insert_at -= 1
        blocks = "\n\n".join(_render_add_block(r.new_event) for r in adds)  # type: ignore[union-attr]
        lines[insert_at:insert_at] = ["", blocks, ""]
        text = "\n".join(lines)

    path.write_text(text, encoding="utf-8")
    return len(adds), len(updates_by_event)


def describe(plan: MergePlan) -> str:
    """Plain-language dry-run table for the CLI."""
    lines = [f"{'id':<30} {'outcome':<18} note"]
    for r in plan.rows:
        note = "; ".join(r.reasons) or "; ".join(r.diffs) or "; ".join(r.info) or ""
        lines.append(f"{r.event_id:<30} {r.outcome:<18} {note}")
    counts = ", ".join(f"{k}={v}" for k, v in sorted(plan.counts.items()))
    lines.append(f"\n{counts}")
    if plan.blocked:
        lines.append("blocked rows present — nothing would be written (atomic)")
    return "\n".join(lines)


__all__ = [
    "BEACHHEAD_SUBTYPES",
    "LEDGER_PATH",
    "MergeBlocked",
    "MergePlan",
    "MergeWriteError",
    "RowPlan",
    "apply_merge",
    "build_event",
    "describe",
    "plan_merge",
]