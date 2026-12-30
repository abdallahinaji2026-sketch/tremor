from __future__ import annotations

from datetime import datetime, timezone
import json
import uuid

from .data_store import EVENTS, GRAPH_DATA, MACRO_MOVERS
from .db import get_conn, log_action
from .models import (
    ActionExecuteRequest,
    ActionExecuteResponse,
    EntityResolutionRecord,
    OntologyLink,
    OntologyObject,
    OntologyObjectType,
    ResolveEntityRequest,
)


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def build_ontology_objects(object_type: OntologyObjectType | None = None) -> list[OntologyObject]:
    """Assemble Ontology objects from events, graph nodes, macro instruments, and news."""
    now = _now_iso()
    objects: dict[str, OntologyObject] = {}

    for ev in EVENTS.values():
        objects[ev.id] = OntologyObject(
            id=ev.id,
            object_type="EVENT",
            label=ev.title,
            properties={
                "region": ev.region,
                "chokepoint": ev.chokepoint,
                "severity": ev.severity,
                "event_confidence": ev.event_confidence,
                "status": ev.status,
                "lat": ev.location.lat,
                "lon": ev.location.lon,
                "affected_instruments": ev.affected_instruments,
            },
            markings=["UNCLASSIFIED", "MARITIME_INTEL"],
            source_system="TREMOR_EVENTS",
            lineage_parents=ev.sources,
            valid_from=ev.occurred_at,
            recorded_at=ev.updated_at,
        )

    for mover in MACRO_MOVERS:
        objects[mover.symbol] = OntologyObject(
            id=mover.symbol,
            object_type="INSTRUMENT",
            label=f"{mover.symbol} ({mover.name})",
            properties={
                "asset_class": mover.asset_class,
                "price": mover.price,
                "change_pct": mover.change_pct,
                "unit": mover.unit,
                "feed_status": mover.feed_status,
            },
            markings=["UNCLASSIFIED", "MARKET_FEED"],
            source_system="TREMOR_MARKET_DATA",
            lineage_parents=["yfinance"],
            valid_from=mover.updated_at,
            recorded_at=mover.updated_at,
        )

    for node in GRAPH_DATA.nodes:
        if node.id in objects:
            continue
        ntype: OntologyObjectType = (
            node.type if node.type in ("EVENT", "CHOKEPOINT", "ENTITY", "INSTRUMENT") else "ENTITY"
        )
        objects[node.id] = OntologyObject(
            id=node.id,
            object_type=ntype,
            label=node.label,
            properties={"risk_score": node.risk_score},
            markings=["UNCLASSIFIED"],
            source_system="TREMOR_GRAPH",
            lineage_parents=[],
            valid_from=now,
            recorded_at=now,
        )

    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT id, title, source, link, published_at FROM news_items LIMIT 20"
        ).fetchall()
        for r in rows:
            objects[r[0]] = OntologyObject(
                id=r[0],
                object_type="SOURCE_DOCUMENT",
                label=r[1],
                properties={"source": r[2], "link": r[3]},
                markings=["UNCLASSIFIED", "OSINT"],
                source_system=r[2],
                lineage_parents=[r[3]] if r[3] else [],
                valid_from=r[4],
                recorded_at=now,
            )

        edit_rows = conn.execute(
            "SELECT object_id, property_key, value_json, conflict_strategy, updated_at FROM ontology_edits"
        ).fetchall()
        for obj_id, prop_key, val_json, strategy, edit_ts in edit_rows:
            obj = objects.get(obj_id)
            if not obj:
                continue
            if strategy == "APPLY_USER_EDITS" or edit_ts >= obj.recorded_at:
                obj.properties[prop_key] = json.loads(val_json)
    finally:
        conn.close()

    result = list(objects.values())
    if object_type:
        result = [o for o in result if o.object_type == object_type]
    return result


def build_ontology_links() -> list[OntologyLink]:
    """Assemble typed Ontology links from the exposure graph."""
    links: list[OntologyLink] = []
    for idx, edge in enumerate(GRAPH_DATA.edges):
        links.append(
            OntologyLink(
                id=f"LNK-{idx + 1:03d}",
                source_id=edge.source,
                target_id=edge.target,
                link_type=edge.relation,
                weight=edge.weight,
                confidence=min(1.0, max(0.1, edge.weight)),
                markings=["UNCLASSIFIED"],
            )
        )
    return links


def get_object_lineage(object_id: str) -> dict[str, object]:
    """Return upstream parents and downstream links for an Ontology object."""
    objs = {o.id: o for o in build_ontology_objects()}
    obj = objs.get(object_id)
    if not obj:
        return {"object_id": object_id, "found": False, "upstream": [], "downstream": []}

    links = build_ontology_links()
    upstream = [
        {"link_type": l.link_type, "source_id": l.source_id, "confidence": l.confidence}
        for l in links
        if l.target_id == object_id
    ]
    downstream = [
        {"link_type": l.link_type, "target_id": l.target_id, "confidence": l.confidence}
        for l in links
        if l.source_id == object_id
    ]
    return {
        "object_id": object_id,
        "found": True,
        "source_system": obj.source_system,
        "lineage_parents": obj.lineage_parents,
        "markings": obj.markings,
        "upstream": upstream,
        "downstream": downstream,
    }


def list_resolutions() -> list[EntityResolutionRecord]:
    conn = get_conn()
    try:
        rows = conn.execute(
            """
            SELECT canonical_object_pk, winner_object_pk, other_object_pks_json,
                   label, confidence, status, updated_at
            FROM entity_resolutions
            ORDER BY updated_at DESC
            """
        ).fetchall()
        return [
            EntityResolutionRecord(
                canonical_object_pk=r[0],
                winner_object_pk=r[1],
                other_object_pks=json.loads(r[2]),
                label=r[3],
                confidence=r[4],
                status=r[5],
                updated_at=r[6],
            )
            for r in rows
        ]
    finally:
        conn.close()


def resolve_entities(req: ResolveEntityRequest) -> EntityResolutionRecord:
    """Create or update a reversible RevDB-style entity resolution record."""
    now = _now_iso()
    winner_pk = f"WIN-{uuid.uuid4().hex[:8].upper()}"
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT OR REPLACE INTO entity_resolutions
            (canonical_object_pk, winner_object_pk, other_object_pks_json, label, confidence, status, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            [
                req.canonical_object_pk,
                winner_pk,
                json.dumps(req.other_object_pks),
                req.label,
                req.confidence,
                "CANONICAL",
                now,
            ],
        )
    finally:
        conn.close()

    log_action(
        actor=req.actor,
        action_type="RESOLVE_ENTITY",
        target_id=req.canonical_object_pk,
        detail=f"Merged {req.other_object_pks} into {req.canonical_object_pk} (winner={winner_pk})",
    )
    return EntityResolutionRecord(
        canonical_object_pk=req.canonical_object_pk,
        winner_object_pk=winner_pk,
        other_object_pks=req.other_object_pks,
        label=req.label,
        confidence=req.confidence,
        status="CANONICAL",
        updated_at=now,
    )


def unresolve_entity(canonical_object_pk: str, actor: str = "analyst") -> bool:
    """Reverse an entity resolution merge."""
    conn = get_conn()
    try:
        existing = conn.execute(
            "SELECT canonical_object_pk FROM entity_resolutions WHERE canonical_object_pk = ?",
            [canonical_object_pk],
        ).fetchone()
        if not existing:
            return False
        conn.execute(
            "UPDATE entity_resolutions SET status = 'UNRESOLVED', updated_at = ? WHERE canonical_object_pk = ?",
            [_now_iso(), canonical_object_pk],
        )
    finally:
        conn.close()

    log_action(
        actor=actor,
        action_type="UNRESOLVE_ENTITY",
        target_id=canonical_object_pk,
        detail=f"Unresolved canonical entity {canonical_object_pk}",
    )
    return True


def execute_governed_action(req: ActionExecuteRequest) -> ActionExecuteResponse:
    """Validate submission criteria, mutate Ontology state, and record an action log."""
    now = _now_iso()
    if req.action_type == "EDIT_OBJECT":
        if not req.properties:
            raise ValueError("Submission criteria failed: properties dict is required for EDIT_OBJECT")
        conn = get_conn()
        try:
            for k, v in req.properties.items():
                conn.execute(
                    """
                    INSERT OR REPLACE INTO ontology_edits
                    (object_id, property_key, value_json, conflict_strategy, updated_by, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    [req.target_id, k, json.dumps(v), req.conflict_strategy, req.actor, now],
                )
        finally:
            conn.close()
        detail = f"Edited properties {list(req.properties.keys())} (strategy={req.conflict_strategy})"
        log_action(actor=req.actor, action_type=req.action_type, target_id=req.target_id, detail=detail)
        return ActionExecuteResponse(
            status="EXECUTED",
            action_type=req.action_type,
            target_id=req.target_id,
            detail=detail,
            executed_at=now,
        )

    ev = EVENTS.get(req.target_id)
    if not ev:
        raise ValueError(f"Target event '{req.target_id}' not found")
    if req.action_type == "ESCALATE_EVENT":
        if ev.severity >= 5:
            raise ValueError("Submission criteria failed: severity is already at maximum (5)")
        new_sev = ev.severity + 1
        EVENTS[req.target_id] = ev.model_copy(update={"severity": new_sev, "updated_at": now})
        detail = f"Escalated severity {ev.severity} -> {new_sev}"
    elif req.action_type in ("APPROVE_EVENT", "REJECT_EVENT"):
        new_status = "APPROVED" if req.action_type == "APPROVE_EVENT" else "REJECTED"
        if ev.status == "ACTIVE" and not req.reason.strip():
            raise ValueError("Submission criteria failed: reason required to modify ACTIVE event")
        conn = get_conn()
        try:
            conn.execute(
                "INSERT OR REPLACE INTO event_status_overrides (event_id, status, updated_at) VALUES (?, ?, ?)",
                [req.target_id, new_status, now],
            )
        finally:
            conn.close()
        EVENTS[req.target_id] = ev.model_copy(update={"status": new_status, "updated_at": now})
        detail = f"Status {ev.status} -> {new_status}" + (f" ({req.reason.strip()})" if req.reason.strip() else "")
    else:
        raise ValueError(f"Unsupported action_type: {req.action_type}")

    log_action(actor=req.actor, action_type=req.action_type, target_id=req.target_id, detail=detail)
    return ActionExecuteResponse(
        status="EXECUTED",
        action_type=req.action_type,
        target_id=req.target_id,
        detail=detail,
        executed_at=now,
    )


_AUTOMATION_STATES: dict[str, str] = {}  # rule_id -> ACTIVE | MUTED | PAUSED


def set_automation_state(rule_id: str, state: str, actor: str = "analyst") -> dict[str, str]:
    normalized = state.upper()
    if normalized not in ("ACTIVE", "MUTED", "PAUSED"):
        raise ValueError(f"Invalid automation state: {state}")
    _AUTOMATION_STATES[rule_id] = normalized
    log_action(actor=actor, action_type="AUTOMATION_STATE", target_id=rule_id, detail=f"State -> {normalized}")
    return {"rule_id": rule_id, "state": normalized}


def evaluate_automations() -> list[dict[str, object]]:
    """Evaluate Foundry Automate-style condition rules over Ontology objects."""
    signals: list[dict[str, object]] = []
    now = _now_iso()
    if _AUTOMATION_STATES.get("AUTO-HIGH-RISK-EVENT", "ACTIVE") != "PAUSED":
        for ev in EVENTS.values():
            if ev.severity >= 4 or ev.event_confidence >= 0.85:
                signals.append(
                    {
                        "rule_id": "AUTO-HIGH-RISK-EVENT",
                        "state": _AUTOMATION_STATES.get("AUTO-HIGH-RISK-EVENT", "ACTIVE"),
                        "object_id": ev.id,
                        "object_type": "EVENT",
                        "label": ev.title,
                        "condition": f"severity={ev.severity} (>=4) or confidence={ev.event_confidence}",
                        "severity": ev.severity,
                        "evaluated_at": now,
                    }
                )
    if _AUTOMATION_STATES.get("AUTO-MACRO-VOLATILITY", "ACTIVE") != "PAUSED":
        for mover in MACRO_MOVERS:
            if abs(mover.change_pct) >= 2.5:
                signals.append(
                    {
                        "rule_id": "AUTO-MACRO-VOLATILITY",
                        "state": _AUTOMATION_STATES.get("AUTO-MACRO-VOLATILITY", "ACTIVE"),
                        "object_id": mover.symbol,
                        "object_type": "INSTRUMENT",
                        "label": f"{mover.symbol} ({mover.change_pct:+.2f}%)",
                        "condition": f"|change_pct|={abs(mover.change_pct):.2f}% (>=2.5%)",
                        "severity": 3,
                        "evaluated_at": now,
                    }
                )
    return signals
