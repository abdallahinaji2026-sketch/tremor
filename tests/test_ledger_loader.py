"""Ledger loader: curation rules, scope gating, and unverified-date marking."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from tremor.config.scope import OutOfScope
from tremor.analog import independent_analog_count
from tremor.ledger.loader import (
    LEDGER_PATH,
    gate_ledger_event,
    ledger_summary,
    load_gated_events,
    to_event_rows,
)
from tremor.ledger.models import LedgerError, LedgerEvent, load_ledger, load_sanity_cases
from tremor.schemas.common import LicenseClass

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_ledger_file_parses() -> None:
    ledger = load_ledger(LEDGER_PATH)
    assert ledger.slice == "maritime_chokepoint_disruption"
    assert ledger.events  # non-empty; the exact count is not part of the schema


def test_every_seed_event_has_at_least_two_sources() -> None:
    for event in load_gated_events():
        assert len(event.sources) >= 2, event.id


def test_every_seed_event_has_confound_notes() -> None:
    for event in load_gated_events():
        assert event.confound_notes and event.confound_notes.strip(), event.id


def test_seed_file_rows_validate_through_the_ledger_schema() -> None:
    """Every row in the seed file validates as a LedgerEvent and passes the gate.

    This replaces the old count/date pins: the schema is the contract, not
    a fixed number of rows or a fixed verification flag.
    """
    raw = yaml.safe_load(LEDGER_PATH.read_text(encoding="utf-8"))
    assert raw.get("events"), "the seed ledger must not be empty"
    for row in raw["events"]:
        event = LedgerEvent.model_validate(row)
        gate_ledger_event(event)  # raises if the row is out of scope


def test_seed_event_ids_are_unique() -> None:
    """Duplicate ids would merge two events into one; the schema forbids it."""
    raw = yaml.safe_load(LEDGER_PATH.read_text(encoding="utf-8"))
    ids = [row["id"] for row in raw["events"]]
    assert len(ids) == len(set(ids)), (
        f"duplicate event id(s): {sorted({i for i in ids if ids.count(i) > 1})}"
    )


def test_unverified_flag_is_visible_in_the_summary() -> None:
    events = load_gated_events()
    summary = ledger_summary(events)
    assert "unverified" in summary.lower()
    unverified = sum(1 for e in events if not e.date_verified)
    assert f"{unverified} of {len(events)}" in summary


def test_msc_aries_is_marked_confounded_with_a_reason() -> None:
    events = {e.id: e for e in load_gated_events()}
    aries = events["msc_aries_seizure_2024"]
    assert aries.confounded is True
    assert aries.confound_reason and "strike" in aries.confound_reason.lower()


def test_magic_seas_and_eternity_c_are_marked_confounded() -> None:
    from tremor.ledger.models import load_curation_template

    rows = load_curation_template(
        REPO_ROOT / "ledger_seed" / "curation_vessel_attack_vessel_seizure.yaml"
    )
    by_date = {r["date"]: r for r in rows}
    magic = by_date["2025-07-06"]
    eternity = by_date["2025-07-07"]
    assert magic.get("confounded") is True and magic.get("confound_reason")
    assert eternity.get("confounded") is True and eternity.get("confound_reason")


def test_campaign_grouping_is_recorded() -> None:
    events = {e.id: e for e in load_gated_events()}
    assert events["galaxy_leader_seizure_2023"].campaign_id == "red_sea_2023_24"
    assert events["stena_impero_seizure_2019"].campaign_id == "gulf_of_oman_2019"
    assert events["fujairah_sabotage_2019"].campaign_id == "gulf_of_oman_2019"


def test_every_campaign_is_in_the_scope_allowlist() -> None:
    for event in load_gated_events():
        if event.campaign_id:
            gate_ledger_event(event)  # raises if not allowlisted


def test_approximate_date_carries_its_precision() -> None:
    events = {e.id: e for e in load_gated_events()}
    carrier = events["red_sea_carrier_suspension_2023_12"]
    assert carrier.occurred_at_precision.value == "week"


def test_all_ledger_events_pass_the_scope_gate() -> None:
    events = load_gated_events()
    assert events, "the ledger must not be empty"
    for event in events:
        gate_ledger_event(event)  # raises if any event leaves the allowlist


def test_out_of_scope_subtype_is_refused(tmp_path: Path) -> None:
    raw = yaml.safe_load(LEDGER_PATH.read_text(encoding="utf-8"))
    raw["events"][0]["subtype"] = "blockade"
    path = tmp_path / "bad.yaml"
    path.write_text(yaml.safe_dump(raw), encoding="utf-8")
    with pytest.raises(OutOfScope) as exc:
        load_gated_events(path)
    assert exc.value.reason == "subtype_not_allowed"


def test_out_of_scope_chokepoint_is_refused(tmp_path: Path) -> None:
    raw = yaml.safe_load(LEDGER_PATH.read_text(encoding="utf-8"))
    raw["events"][0]["chokepoint_id"] = "panama"
    path = tmp_path / "bad.yaml"
    path.write_text(yaml.safe_dump(raw), encoding="utf-8")
    with pytest.raises(OutOfScope) as exc:
        load_gated_events(path)
    assert exc.value.reason == "chokepoint_not_allowed"


def test_unlisted_campaign_is_refused(tmp_path: Path) -> None:
    raw = yaml.safe_load(LEDGER_PATH.read_text(encoding="utf-8"))
    raw["events"][0]["campaign_id"] = "made_up"
    path = tmp_path / "bad.yaml"
    path.write_text(yaml.safe_dump(raw), encoding="utf-8")
    with pytest.raises(OutOfScope) as exc:
        load_gated_events(path)
    assert exc.value.reason == "campaign_not_allowed"


# -- cluster_id must be a declared campaign -----------------------------------------------


def test_unknown_cluster_id_is_a_validation_failure(tmp_path: Path) -> None:
    """An unknown cluster_id is refused with a clear message, never accepted."""
    from tremor.ledger.loader import LedgerValidationError

    event = LedgerEvent.model_validate(_minimal(id="bad_cluster", cluster_id="hormuz_aug_2026")["events"][0])
    with pytest.raises(LedgerValidationError) as exc:
        gate_ledger_event(event)
    msg = str(exc.value)
    assert "not a declared campaign" in msg
    assert "hormuz_aug_2026" in msg


def test_cluster_id_equal_to_a_declared_campaign_passes() -> None:
    event = LedgerEvent.model_validate(_minimal(id="good_cluster", cluster_id="red_sea_2023_24")["events"][0])
    gate_ledger_event(event)  # does not raise


def test_missing_cluster_id_is_fine_but_counted_in_the_limits_box() -> None:
    event = LedgerEvent.model_validate(_minimal(id="no_cluster")["events"][0])
    assert event.cluster_id is None
    gate_ledger_event(event)  # does not raise

    ids = ["with_cluster", "no_cluster"]
    n_independent, n_lacking = independent_analog_count(ids, {"with_cluster": "red_sea_2023_24"})
    assert n_independent == 2
    assert n_lacking == 1


# -- curation rules ---------------------------------------------------------------------


def _minimal(**overrides) -> dict:
    event = {
        "id": "test_event",
        "event_type": "chokepoint_disruption",
        "subtype": "vessel_seizure",
        "chokepoint_id": "hormuz",
        "occurred_at": "2019-06-13T00:00:00Z",
        "first_reported_at": "2019-06-13T00:00:00Z",
        "actor_class": "unknown",
        "title": "Test",
        "confound_notes": "none",
        "sources": [
            {"id": "s1", "title": "A", "license_class": "research_only"},
            {"id": "s2", "title": "B", "license_class": "research_only"},
        ],
    }
    event.update(overrides)
    return {"version": 1, "slice": "maritime_chokepoint_disruption", "events": [event]}


def test_single_source_event_is_refused() -> None:
    doc = _minimal(sources=[{"id": "s1", "title": "A", "license_class": "research_only"}])
    with pytest.raises(ValidationError):
        LedgerEvent.model_validate(doc["events"][0])


def test_duplicate_source_ids_are_refused() -> None:
    doc = _minimal(
        sources=[
            {"id": "s1", "title": "A", "license_class": "research_only"},
            {"id": "s1", "title": "B", "license_class": "research_only"},
        ]
    )
    with pytest.raises(ValidationError):
        LedgerEvent.model_validate(doc["events"][0])


def test_duplicate_event_ids_are_refused(tmp_path: Path) -> None:
    doc = _minimal()
    doc["events"].append(dict(doc["events"][0]))
    path = tmp_path / "dupe.yaml"
    path.write_text(yaml.safe_dump(doc), encoding="utf-8")
    with pytest.raises(LedgerError) as exc:
        load_ledger(path)
    assert "duplicate" in str(exc.value)


def test_report_before_occurrence_by_days_is_refused() -> None:
    with pytest.raises(ValidationError):
        LedgerEvent.model_validate(_minimal(first_reported_at="2019-06-01T00:00:00Z")["events"][0])


def test_report_a_few_hours_before_occurrence_is_tolerated() -> None:
    """Clock skew between outlets is normal and must not fail curation."""
    event = LedgerEvent.model_validate(
        _minimal(
            occurred_at="2019-06-13T12:00:00Z",
            first_reported_at="2019-06-13T06:00:00Z",
        )["events"][0]
    )
    assert event.first_reported_at < event.occurred_at


def test_event_license_inherits_most_restrictive_source() -> None:
    event = LedgerEvent.model_validate(
        _minimal(
            sources=[
                {"id": "s1", "title": "A", "license_class": "commercial_ok"},
                {"id": "s2", "title": "B", "license_class": "research_only"},
            ]
        )["events"][0]
    )
    assert event.license_class is LicenseClass.RESEARCH_ONLY


def test_out_of_slice_event_must_live_in_sanity_cases(tmp_path: Path) -> None:
    doc = _minimal(is_out_of_slice=True)
    path = tmp_path / "oos.yaml"
    path.write_text(yaml.safe_dump(doc), encoding="utf-8")
    with pytest.raises(LedgerError) as exc:
        load_ledger(path)
    assert "sanity_cases" in str(exc.value)


def test_missing_confound_notes_are_refused_by_convention() -> None:
    """confound_notes is required practice, so an empty value is a curation failure."""
    doc = _minimal(confound_notes="")
    with pytest.raises(ValidationError):
        LedgerEvent.model_validate(doc["events"][0])


def test_future_dated_rows_are_rejected_not_patched(tmp_path: Path) -> None:
    """A known_at that would precede valid_from is a rejection, never a rewrite."""
    import json
    from datetime import UTC, datetime

    from tremor.ledger.models import LedgerEvent

    event = LedgerEvent.model_validate(
        _minimal(occurred_at="2099-01-01T00:00:00Z", first_reported_at="2099-01-01T00:00:00Z")["events"][0]
    )
    rejects_path = tmp_path / "rejects.json"
    rows = to_event_rows(
        [event],
        pipeline_run_id="run-test",
        known_at=datetime(2026, 1, 1, tzinfo=UTC),
        rejects_path=rejects_path,
    )
    assert rows == []
    rejects = json.loads(rejects_path.read_text(encoding="utf-8"))
    assert len(rejects) == 1
    assert rejects[0]["id"] == "test_event"
    assert "future_dated" in rejects[0]["reason"]
    summary = ledger_summary([], rejects=rejects)
    assert "rejected rows    : 1" in summary


def test_normal_rows_are_not_rejected(tmp_path: Path) -> None:
    from tremor.ledger.models import LedgerEvent

    event = LedgerEvent.model_validate(_minimal()["events"][0])
    rows = to_event_rows(
        [event],
        pipeline_run_id="run-test",
        rejects_path=tmp_path / "rejects.json",
    )
    assert len(rows) == 1
    assert (tmp_path / "rejects.json").read_text(encoding="utf-8").strip() == "[]"


# -- row conversion ---------------------------------------------------------------------


def test_event_rows_carry_provenance_and_temporal_triple() -> None:
    rows = to_event_rows(load_gated_events(), pipeline_run_id="run-test")
    assert len(rows) == len(load_gated_events())
    for row in rows:
        assert row["source_ids"] and len(row["source_ids"]) >= 2
        assert row["pipeline_run_id"] == "run-test"
        assert row["license_class"] in {"commercial_ok", "research_only", "academic_noncommercial"}
        assert row["valid_from"] <= row["known_at"]
        assert row["valid_to"].year == 9999


def test_ledger_rows_are_research_only_and_therefore_unpublishable() -> None:
    for row in to_event_rows(load_gated_events(), pipeline_run_id="run-test"):
        assert row["license_class"] == "research_only"


def test_campaign_id_is_written_to_the_row() -> None:
    rows = {r["id"]: r for r in to_event_rows(load_gated_events(), pipeline_run_id="run-test")}
    assert rows["galaxy_leader_seizure_2023"]["campaign_id"] == "red_sea_2023_24"


# -- sanity cases are separate -------------------------------------------------------------


def test_sanity_cases_are_not_in_the_ledger() -> None:
    ids = {e.id for e in load_gated_events()}
    assert "abqaiq_2019_out_of_slice" not in ids


def test_sanity_cases_load_separately_and_are_out_of_slice() -> None:
    cases = load_sanity_cases(LEDGER_PATH)
    assert len(cases) == 1
    assert cases[0].id == "abqaiq_2019_out_of_slice"
    assert cases[0].is_out_of_slice is True
