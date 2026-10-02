"""Ledger loader: curation rules, scope gating, and unverified-date marking."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from tremor.config.scope import OutOfScope
from tremor.ledger.loader import (
    LEDGER_PATH,
    gate_ledger_event,
    ledger_summary,
    load_gated_events,
    to_event_rows,
)
from tremor.ledger.models import LedgerError, LedgerEvent, load_ledger, load_sanity_cases
from tremor.schemas.common import LicenseClass, VerificationStatus

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_ledger_file_parses() -> None:
    ledger = load_ledger(LEDGER_PATH)
    assert ledger.slice == "maritime_chokepoint_disruption"
    assert len(ledger.events) == 8


def test_every_seed_event_has_at_least_two_sources() -> None:
    for event in load_gated_events():
        assert len(event.sources) >= 2, event.id


def test_every_seed_event_has_confound_notes() -> None:
    for event in load_gated_events():
        assert event.confound_notes and event.confound_notes.strip(), event.id


def test_all_seed_dates_are_marked_unverified() -> None:
    """Until the founder confirms them, no seed date may claim to be verified."""
    for event in load_gated_events():
        assert event.date_confidence == "unverified", event.id
        assert event.verification_status is VerificationStatus.PENDING, event.id


def test_unverified_flag_is_visible_in_the_summary() -> None:
    summary = ledger_summary(load_gated_events())
    assert "unverified" in summary.lower()
    assert "8 of 8" in summary


def test_campaign_grouping_is_recorded() -> None:
    events = {e.id: e for e in load_gated_events()}
    assert events["galaxy_leader_seizure_2023"].campaign_id == "red_sea_2023_24"
    assert events["stena_impero_seizure_2019"].campaign_id == "gulf_of_oman_2019"
    assert events["fujairah_sabotage_2019"].campaign_id is None


def test_every_campaign_is_in_the_scope_allowlist() -> None:
    for event in load_gated_events():
        if event.campaign_id:
            gate_ledger_event(event)  # raises if not allowlisted


def test_approximate_date_carries_its_precision() -> None:
    events = {e.id: e for e in load_gated_events()}
    carrier = events["red_sea_carrier_suspension_2023_12"]
    assert carrier.occurred_at_precision.value == "week"


def test_all_ledger_events_pass_the_scope_gate() -> None:
    assert len(load_gated_events()) == 8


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


# -- row conversion ---------------------------------------------------------------------


def test_event_rows_carry_provenance_and_temporal_triple() -> None:
    rows = to_event_rows(load_gated_events(), pipeline_run_id="run-test")
    assert len(rows) == 8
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
