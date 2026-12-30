from __future__ import annotations

from datetime import datetime, timezone
import json
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from .data_store import EVENTS, GRAPH_DATA, MACRO_MOVERS, get_market_detail
from .db import get_action_logs, get_conn, log_action
from .equities import get_equity_module
from .ingest import refresh_market_data, refresh_news_feeds, refresh_news_feeds
from .models import (
    ActionExecuteRequest,
    ActionExecuteResponse,
    ActionLogEntry,
    AssistantRequest,
    AssistantResponse,
    EntityResolutionRecord,
    EventStatusUpdate,
    ExposureGraph,
    MacroMover,
    MarketDetail,
    OntologyLink,
    OntologyObject,
    OntologyObjectType,
    OperationalEvent,
    ResolveEntityRequest,
)
from .entity_resolution import (
    ERCandidate,
    reject_candidate_pair,
    scan_er_candidates,
)
from .ontology import (
    build_ontology_links,
    build_ontology_objects,
    evaluate_automations,
    execute_governed_action,
    get_object_lineage,
    list_resolutions,
    resolve_entities,
    set_automation_state,
    unresolve_entity,
)

app = FastAPI(
    title="Tremor Intelligence Terminal API",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}


@app.get("/api/macro", response_model=list[MacroMover])
def list_macro() -> list[MacroMover]:
    conn = get_conn()
    rows = conn.execute(
        "SELECT symbol, name, asset_class, price, change_pct, unit, sparkline_json, feed_status, updated_at FROM market_snapshots"
    ).fetchall()
    conn.close()
    if not rows:
        return MACRO_MOVERS
    return [
        MacroMover(
            symbol=r[0],
            name=r[1],
            asset_class=r[2],
            price=r[3],
            change_pct=r[4],
            unit=r[5],
            sparkline=json.loads(r[6]),
            feed_status=r[7],
            updated_at=r[8],
        )
        for r in rows
    ]


@app.get("/api/events", response_model=list[OperationalEvent])
def list_events() -> list[OperationalEvent]:
    conn = get_conn()
    overrides = dict(
        conn.execute("SELECT event_id, status FROM event_status_overrides").fetchall()
    )
    conn.close()
    result = []
    for ev in EVENTS.values():
        if ev.id in overrides:
            result.append(ev.model_copy(update={"status": overrides[ev.id]}))
        else:
            result.append(ev)
    return result


@app.post("/api/events", response_model=OperationalEvent)
def create_event(payload: dict) -> OperationalEvent:
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    eid = f"EVT-CUSTOM-{len(EVENTS) + 1:02d}"
    chokepoint = str(payload.get("chokepoint") or "Strait of Hormuz")
    coords = {
        "Strait of Hormuz": (26.5667, 56.2500),
        "Bab el-Mandeb": (12.5833, 43.3333),
        "Suez Canal": (30.5852, 32.2654),
    }.get(chokepoint, (26.5667, 56.2500))
    ev = OperationalEvent(
        id=eid,
        title=str(payload.get("title") or "Custom Operational Alert"),
        region="Custom",
        chokepoint=chokepoint,
        severity=int(payload.get("severity") or 3),
        event_confidence=0.80,
        status="PROPOSED",
        occurred_at=now,
        updated_at=now,
        location={"lat": coords[0], "lon": coords[1], "label": chokepoint},
        affected_instruments=[
            s.strip().upper()
            for s in str(payload.get("instruments") or "BZ=F,ZIM").split(",")
            if s.strip()
        ],
        summary=str(payload.get("summary") or "Analyst-submitted operational situation."),
        sources=["Analyst Manual Entry"],
    )
    EVENTS[eid] = ev
    log_action("analyst", "CREATE_EVENT", eid, f"Created event '{ev.title}' ({ev.chokepoint})")
    return ev


@app.post("/api/events/{event_id}/status", response_model=OperationalEvent)
def update_event_status(event_id: str, payload: EventStatusUpdate) -> OperationalEvent:
    event = EVENTS.get(event_id)
    if not event:
        raise HTTPException(status_code=404, detail="Event not found")
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    conn = get_conn()
    conn.execute(
        "INSERT OR REPLACE INTO event_status_overrides (event_id, status, updated_at) VALUES (?, ?, ?)",
        [event_id, payload.status, now],
    )
    conn.close()
    updated = event.model_copy(update={"status": payload.status, "updated_at": now})
    EVENTS[event_id] = updated
    log_action("analyst", "UPDATE_EVENT_STATUS", event_id, f"Status changed to {payload.status}")
    return updated


@app.get("/api/news")
def list_news() -> list[dict[str, str]]:
    conn = get_conn()
    rows = conn.execute(
        "SELECT id, title, source, link, published_at FROM news_items LIMIT 20"
    ).fetchall()
    conn.close()
    return [
        {"id": r[0], "title": r[1], "source": r[2], "link": r[3], "published_at": r[4]}
        for r in rows
    ]


@app.post("/api/ingest/refresh")
def trigger_ingest() -> dict[str, int | str]:
    markets = refresh_market_data()
    news = refresh_news_feeds()
    log_action("system", "INGEST_REFRESH", "ALL", f"markets={markets}, news={news}")
    return {
        "markets_updated": markets,
        "news_ingested": news,
        "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }


@app.get("/api/graph", response_model=ExposureGraph)
def get_graph() -> ExposureGraph:
    return GRAPH_DATA


@app.get("/api/market/{symbol}", response_model=MarketDetail)
def market_detail(symbol: str) -> MarketDetail:
    return get_market_detail(symbol)


@app.post("/api/assistant", response_model=AssistantResponse)
def ask_assistant(req: AssistantRequest) -> AssistantResponse:
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    citations: list[str] = []
    parts: list[str] = []

    if req.selected_event_id and req.selected_event_id in EVENTS:
        ev = EVENTS[req.selected_event_id]
        parts.append(
            f"Situation [{ev.id}] ({ev.status}, Severity {ev.severity}/5, Confidence {int(ev.event_confidence * 100)}%): "
            f"{ev.summary} Primary exposure: {', '.join(ev.affected_instruments)}."
        )
        citations.extend(ev.sources)

    if req.selected_symbol:
        detail = get_market_detail(req.selected_symbol)
        direction = "+" if detail.change_pct >= 0 else ""
        parts.append(
            f"Instrument [{detail.symbol}] {detail.name}: {detail.price} ({direction}{detail.change_pct}%), "
            f"30D Vol {detail.volatility_30d}%, Exposure Confidence {int(detail.exposure_confidence * 100)}% [{detail.feed_status}]."
        )
        citations.append(f"Tremor Market Feed ({detail.symbol})")

    if not parts:
        parts.append(
            "Monitoring 3 active maritime chokepoint situations (Strait of Hormuz, Bab el-Mandeb, Suez Canal) "
            "linked to 12 macro instruments. Select any event or ticker to inspect exposure paths."
        )
        citations.append("Tremor Ontology Graph v0.1")

    if req.query.strip():
        parts.append(f"Query context: \"{req.query.strip()}\"")

    return AssistantResponse(
        answer=" ".join(parts),
        citations=list(dict.fromkeys(citations)),
        generated_at=now,
    )


# --- Gotham / Ontology Endpoints ---


def _has_clearance(obj: OntologyObject, user_markings: str | None) -> bool:
    if not user_markings:
        return True
    clearance = {m.strip().upper() for m in user_markings.split(",") if m.strip()}
    return set(m.upper() for m in obj.markings).issubset(clearance)


@app.get("/api/ontology/objects", response_model=list[OntologyObject])
def list_ontology_objects(
    object_type: OntologyObjectType | None = None,
    user_markings: str | None = None,
    as_of_valid: str | None = None,
    as_of_recorded: str | None = None,
) -> list[OntologyObject]:
    objs = build_ontology_objects(object_type=object_type)
    filtered = [o for o in objs if _has_clearance(o, user_markings)]
    if as_of_valid:
        filtered = [o for o in filtered if o.valid_from <= as_of_valid]
    if as_of_recorded:
        filtered = [o for o in filtered if o.recorded_at <= as_of_recorded]
    return filtered


@app.get("/api/ontology/objects/{object_id}", response_model=OntologyObject)
def get_ontology_object(object_id: str, user_markings: str | None = None) -> OntologyObject:
    for obj in build_ontology_objects():
        if obj.id == object_id:
            if not _has_clearance(obj, user_markings):
                raise HTTPException(status_code=403, detail="CBAC clearance denied")
            return obj
    raise HTTPException(status_code=404, detail="Ontology object not found")


@app.get("/api/ontology/links", response_model=list[OntologyLink])
def list_ontology_links() -> list[OntologyLink]:
    return build_ontology_links()


@app.get("/api/ontology/lineage/{object_id}")
def get_lineage(object_id: str) -> dict[str, object]:
    return get_object_lineage(object_id)


@app.get("/api/ontology/resolutions", response_model=list[EntityResolutionRecord])
def get_resolutions() -> list[EntityResolutionRecord]:
    return list_resolutions()


@app.post("/api/ontology/resolve", response_model=EntityResolutionRecord)
def post_resolve_entity(req: ResolveEntityRequest) -> EntityResolutionRecord:
    return resolve_entities(req)


@app.post("/api/ontology/unresolve/{canonical_object_pk}")
def post_unresolve_entity(canonical_object_pk: str) -> dict[str, str]:
    ok = unresolve_entity(canonical_object_pk)
    if not ok:
        raise HTTPException(status_code=404, detail="Resolution record not found")
    return {"status": "UNRESOLVED", "canonical_object_pk": canonical_object_pk}


@app.get("/api/ontology/er/candidates", response_model=list[ERCandidate])
def get_er_candidates(min_score: float = 0.55) -> list[ERCandidate]:
    return scan_er_candidates(min_score=min_score)


@app.post("/api/ontology/er/reject")
def post_er_reject(object_a_id: str, object_b_id: str) -> dict[str, str]:
    reject_candidate_pair(object_a_id, object_b_id)
    return {"status": "REJECTED", "object_a_id": object_a_id, "object_b_id": object_b_id}


@app.post("/api/ontology/automations/{rule_id}/state")
def post_automation_state(rule_id: str, state: str) -> dict[str, str]:
    try:
        return set_automation_state(rule_id, state)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/aladdin/stress-test")
def run_aladdin_stress_test(event_id: str, horizon_days: int = 5) -> dict[str, object]:
    """Simulate Aladdin-style portfolio stress-test impact for an Ontology event."""
    objs = build_ontology_objects(object_type="EVENT")
    ev = next((o for o in objs if o.id == event_id), None)
    if not ev:
        raise HTTPException(status_code=404, detail=f"Event {event_id} not found")
    severity = float(ev.properties.get("severity", 3))
    instruments = ev.properties.get("affected_instruments", [])
    shock_pct = round(-0.8 * severity * (horizon_days / 5.0), 2)
    return {
        "event_id": event_id,
        "horizon_days": horizon_days,
        "severity": severity,
        "affected_instruments": instruments,
        "estimated_car_pct": shock_pct,
    }


@app.post("/api/ingest/run")
def run_ingestion_pipeline() -> dict[str, int]:
    """Trigger market data and OSINT news ingestion pipelines."""
    market_count = refresh_market_data()
    news_count = refresh_news_feeds()
    return {"market_updated": market_count, "news_updated": news_count}


@app.get("/api/equities/{symbol}/{module}")
def get_equity_analytics(symbol: str, module: str) -> dict[str, object]:
    try:
        return get_equity_module(symbol, module)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/portfolio/stress-test")
def run_portfolio_stress_test(
    symbols: str = "BZ=F,ZIM,CL=F,GC=F",
    horizon_days: int = 5,
) -> dict[str, object]:
    """Simulate multi-event portfolio CAR shock across a comma-separated list of symbols."""
    sym_list = [s.strip() for s in symbols.split(",") if s.strip()]
    events = build_ontology_objects(object_type="EVENT")
    holdings: list[dict[str, object]] = []
    total_shock = 0.0
    weight = 1.0 / len(sym_list) if sym_list else 0.0

    for sym in sym_list:
        matching_events = [
            ev for ev in events if sym in (ev.properties.get("affected_instruments") or [])
        ]
        sym_shock = sum(
            -0.8 * float(ev.properties.get("severity", 3)) * (horizon_days / 5.0)
            for ev in matching_events
        )
        sym_shock = round(sym_shock, 2)
        total_shock += sym_shock * weight
        holdings.append(
            {
                "symbol": sym,
                "weight": round(weight, 3),
                "matched_events": [ev.id for ev in matching_events],
                "estimated_car_pct": sym_shock,
            }
        )

    return {
        "horizon_days": horizon_days,
        "portfolio_car_pct": round(total_shock, 2),
        "holdings": holdings,
    }


@app.get("/api/actions/logs", response_model=list[ActionLogEntry])
def list_action_logs(limit: int = 50) -> list[ActionLogEntry]:
    return [ActionLogEntry(**entry) for entry in get_action_logs(limit=limit)]


@app.post("/api/ontology/actions/execute", response_model=ActionExecuteResponse)
def post_execute_action(req: ActionExecuteRequest) -> ActionExecuteResponse:
    try:
        return execute_governed_action(req)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/ontology/signals")
def get_ontology_signals() -> list[dict[str, object]]:
    return evaluate_automations()
