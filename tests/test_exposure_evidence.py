"""Step-4 tests: evidence-mandatory edges, 3-hop limit, license gate on rendered sources,
and exposure_confidence reacting to evidence removal."""

from __future__ import annotations

from pathlib import Path

import pytest

from tremor.report.render import build_score_summaries
from tremor.schemas.exposure import validate_exposure_edge_rows

EDGE = {
    "id": "e1",
    "event_id": "red_sea_carrier_suspension_2023_12",
    "from_ref": "bab_el_mandeb",
    "to_ref": "BNO",
    "channel": "input_cost",
    "hop_count": 1,
    "evidence_ref": "data/exposure/evidence_redsea_bno_001.yaml",
    "evidence_strength": 0.2,
    "license_class": "research_only",
    "source_ids": ["s1"],
    "pipeline_run_id": "run-1",
    "valid_from": "2023-12-15T00:00:00Z",
    "known_at": "2023-12-15T00:00:00Z",
}


def test_evidence_ref_must_resolve(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    bad = dict(EDGE, evidence_ref=str(tmp_path / "nope.yaml"))
    failures = validate_exposure_edge_rows([bad])
    assert "e1" in failures and any("does not resolve" in p for p in failures["e1"])


def test_hop_count_over_3_rejected() -> None:
    bad = dict(EDGE, hop_count=4)
    failures = validate_exposure_edge_rows([bad])
    assert "e1" in failures


def test_shareable_report_refuses_research_only_sources() -> None:
    from dataclasses import replace

    from tremor.report import ReportInputs, render_event_report

    inputs = ReportInputs(
        event_id="x", event_type="chokepoint_disruption", subtype="vessel_attack",
        chokepoint_id="hormuz", license_class="commercial_ok", pipeline_run_id="r",
        shareable=True, sources=(("argus", "research_only"),),
    )
    with pytest.raises(ValueError, match="license audit"):
        render_event_report(inputs)


def test_exposure_confidence_changes_when_evidence_removed() -> None:
    class R:
        event_id = "e"
        instrument_id = "BNO"
        residual_std = 0.02

        def car(self, label):
            return 0.01

    with_evidence = build_score_summaries(
        [R()], analog_sample_size=8, source_count=3, corroboration=0.5, time_precision_score=1.0,
        path_strength=0.2, analog_support=None,
    )[0]
    no_evidence = build_score_summaries(
        [R()], analog_sample_size=8, source_count=3, corroboration=0.5, time_precision_score=1.0,
        path_strength=None, analog_support=None,
    )[0]
    assert with_evidence.exposure_confidence_value is not None
    assert no_evidence.exposure_confidence_value is None
    assert no_evidence.status == "insufficient_data"
