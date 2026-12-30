from __future__ import annotations

from typing import Literal
from pydantic import BaseModel


FeedStatus = Literal["LIVE", "DELAYED", "STALE"]
EventStatus = Literal["PROPOSED", "APPROVED", "ACTIVE", "REJECTED"]


class MacroMover(BaseModel):
    symbol: str
    name: str
    asset_class: Literal["EQUITY", "FX", "COMMODITY", "RATES", "CREDIT"]
    price: float
    change_pct: float
    unit: str
    sparkline: list[float]
    feed_status: FeedStatus
    updated_at: str


class GeoPoint(BaseModel):
    lat: float
    lon: float
    label: str


class OperationalEvent(BaseModel):
    id: str
    title: str
    region: str
    chokepoint: str
    severity: int  # 1-5
    event_confidence: float  # 0.0-1.0
    status: EventStatus
    occurred_at: str
    updated_at: str
    location: GeoPoint
    affected_instruments: list[str]
    summary: str
    sources: list[str]


class EventStatusUpdate(BaseModel):
    status: EventStatus


class GraphNode(BaseModel):
    id: str
    label: str
    type: Literal["EVENT", "CHOKEPOINT", "ENTITY", "INSTRUMENT"]
    risk_score: float


class GraphEdge(BaseModel):
    source: str
    target: str
    relation: str
    weight: float


class ExposureGraph(BaseModel):
    nodes: list[GraphNode]
    edges: list[GraphEdge]


class PriceBar(BaseModel):
    time: str
    open: float
    high: float
    low: float
    close: float
    volume: int


class MarketDetail(BaseModel):
    symbol: str
    name: str
    asset_class: str
    price: float
    change_pct: float
    volatility_30d: float
    exposure_confidence: float
    feed_status: FeedStatus
    updated_at: str
    bars: list[PriceBar]


class AssistantRequest(BaseModel):
    query: str
    selected_symbol: str | None = None
    selected_event_id: str | None = None


class AssistantResponse(BaseModel):
    answer: str
    citations: list[str]
    generated_at: str


# --- Gotham / Ontology Layer Models ---

OntologyObjectType = Literal["EVENT", "CHOKEPOINT", "ENTITY", "INSTRUMENT", "SOURCE_DOCUMENT"]
ResolutionStatus = Literal["CANONICAL", "AMBIGUOUS", "UNRESOLVED"]


class OntologyObject(BaseModel):
    id: str
    object_type: OntologyObjectType
    label: str
    properties: dict[str, object]
    markings: list[str] = ["UNCLASSIFIED"]
    source_system: str = "TREMOR_CORE"
    lineage_parents: list[str] = []
    valid_from: str
    recorded_at: str


class OntologyLink(BaseModel):
    id: str
    source_id: str
    target_id: str
    link_type: str
    weight: float = 1.0
    confidence: float = 1.0
    markings: list[str] = ["UNCLASSIFIED"]


class EntityResolutionRecord(BaseModel):
    canonical_object_pk: str
    winner_object_pk: str
    other_object_pks: list[str]
    label: str
    confidence: float
    status: ResolutionStatus
    updated_at: str


class ResolveEntityRequest(BaseModel):
    canonical_object_pk: str
    other_object_pks: list[str]
    label: str
    confidence: float = 0.9
    actor: str = "analyst"


class ActionLogEntry(BaseModel):
    id: str
    actor: str
    action_type: str
    target_id: str
    detail: str
    created_at: str


KineticActionType = Literal["ESCALATE_EVENT", "APPROVE_EVENT", "REJECT_EVENT", "EDIT_OBJECT"]


class ActionExecuteRequest(BaseModel):
    action_type: KineticActionType
    target_id: str
    actor: str = "analyst"
    reason: str = ""
    properties: dict[str, object] = {}
    conflict_strategy: Literal["APPLY_USER_EDITS", "MOST_RECENT"] = "APPLY_USER_EDITS"


class ActionExecuteResponse(BaseModel):
    status: str
    action_type: KineticActionType
    target_id: str
    detail: str
    executed_at: str
