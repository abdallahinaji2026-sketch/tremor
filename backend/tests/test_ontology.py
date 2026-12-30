from fastapi.testclient import TestClient

from backend.app.main import app

client = TestClient(app)


def test_ontology_objects_and_links() -> None:
    objs = client.get("/api/ontology/objects")
    assert objs.status_code == 200
    assert len(objs.json()) > 0

    links = client.get("/api/ontology/links")
    assert links.status_code == 200
    assert len(links.json()) > 0


def test_ontology_lineage() -> None:
    res = client.get("/api/ontology/lineage/EVT-HORMUZ-01")
    assert res.status_code == 200
    data = res.json()
    assert data["found"] is True
    assert "MARITIME_INTEL" in data["markings"]


def test_reversible_entity_resolution() -> None:
    res = client.post(
        "/api/ontology/resolve",
        json={
            "canonical_object_pk": "ENT-TEST-ZIM",
            "other_object_pks": ["ZIM-ALT-1"],
            "label": "ZIM Test",
            "confidence": 0.95,
        },
    )
    assert res.status_code == 200
    assert res.json()["status"] == "CANONICAL"

    unres = client.post("/api/ontology/unresolve/ENT-TEST-ZIM")
    assert unres.status_code == 200
    assert unres.json()["status"] == "UNRESOLVED"


def test_governed_action_and_signals() -> None:
    sig = client.get("/api/ontology/signals")
    assert sig.status_code == 200
    assert len(sig.json()) > 0

    act = client.post(
        "/api/ontology/actions/execute",
        json={"action_type": "ESCALATE_EVENT", "target_id": "EVT-HORMUZ-01", "actor": "pytest"},
    )
    assert act.status_code == 200
    assert act.json()["status"] == "EXECUTED"

    logs = client.get("/api/actions/logs?limit=10")
    assert logs.status_code == 200
    assert any(l["actor"] == "pytest" for l in logs.json())


def test_er_candidates_and_reject():
    res = client.get("/api/ontology/er/candidates?min_score=0.4")
    assert res.status_code == 200
    assert isinstance(res.json(), list)

    rej = client.post("/api/ontology/er/reject?object_a_id=A1&object_b_id=B1")
    assert rej.status_code == 200
    assert rej.json()["status"] == "REJECTED"


def test_ontology_edit_persistence():
    objs = client.get("/api/ontology/objects?object_type=EVENT").json()
    target_id = objs[0]["id"]

    res = client.post(
        "/api/ontology/actions/execute",
        json={
            "action_type": "EDIT_OBJECT",
            "target_id": target_id,
            "actor": "pytest",
            "properties": {"analyst_note": "Verified AIS dark period"},
            "conflict_strategy": "APPLY_USER_EDITS",
        },
    )
    assert res.status_code == 200
    assert res.json()["status"] == "EXECUTED"

    updated_objs = client.get("/api/ontology/objects?object_type=EVENT").json()
    updated = next(o for o in updated_objs if o["id"] == target_id)
    assert updated["properties"]["analyst_note"] == "Verified AIS dark period"


def test_cbac_marking_enforcement():
    # User with only UNCLASSIFIED cannot see MARITIME_INTEL events
    restricted = client.get("/api/ontology/objects?object_type=EVENT&user_markings=UNCLASSIFIED")
    assert restricted.status_code == 200
    assert len(restricted.json()) == 0

    # User with UNCLASSIFIED,MARITIME_INTEL can see them
    cleared = client.get("/api/ontology/objects?object_type=EVENT&user_markings=UNCLASSIFIED,MARITIME_INTEL")
    assert cleared.status_code == 200
    assert len(cleared.json()) > 0

    # Direct object access without clearance returns 403
    ev_id = cleared.json()[0]["id"]
    denied = client.get(f"/api/ontology/objects/{ev_id}?user_markings=UNCLASSIFIED")
    assert denied.status_code == 403


def test_automation_circuit_breakers():
    pause = client.post("/api/ontology/automations/AUTO-HIGH-RISK-EVENT/state?state=PAUSED")
    assert pause.status_code == 200
    assert pause.json()["state"] == "PAUSED"

    sigs = client.get("/api/ontology/signals").json()
    assert not any(s["rule_id"] == "AUTO-HIGH-RISK-EVENT" for s in sigs)

    resume = client.post("/api/ontology/automations/AUTO-HIGH-RISK-EVENT/state?state=ACTIVE")
    assert resume.status_code == 200
    sigs_after = client.get("/api/ontology/signals").json()
    assert any(s["rule_id"] == "AUTO-HIGH-RISK-EVENT" for s in sigs_after)


def test_bitemporal_and_aladdin_stress_test():
    past = client.get("/api/ontology/objects?as_of_valid=1990-01-01T00:00:00Z")
    assert past.status_code == 200
    assert len(past.json()) == 0

    stress = client.post("/api/aladdin/stress-test?event_id=EVT-HORMUZ-01&horizon_days=5")
    assert stress.status_code == 200
    body = stress.json()
    assert body["event_id"] == "EVT-HORMUZ-01"
    assert body["estimated_car_pct"] < 0


def test_portfolio_stress_test():
    res = client.post("/api/portfolio/stress-test?symbols=BZ=F,ZIM,CL=F,GC=F&horizon_days=5")
    assert res.status_code == 200
    data = res.json()
    assert data["horizon_days"] == 5
    assert len(data["holdings"]) == 4
