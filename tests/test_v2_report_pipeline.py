"""V2 items 0, 4, 5, 6: derived corroboration, exposure edges -> GraphPort,
analog stats materialized with a run id, gated reports + gated index page."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from pathlib import Path

import pytest
import yaml

from tremor.exposure import ExposureLoadError, build_exposure_graph, load_exposure_file, load_exposure_files
from tremor.ledger.loader import load_gated_events
from tremor.report.index import INDEX_COLUMNS, IndexRow, render_index
from tremor.report.render import build_score_summaries, gate_report_text, license_audit

NOW = datetime(2026, 10, 7, 12, 0, tzinfo=UTC)


# -- item 0: corroboration is derived, missing input -> insufficient_data ----------

class _Result:
    event_id = "e"
    instrument_id = "BNO"
    residual_std = 0.02
    confound_notes = "none"

    def car(self, label: str) -> float | None:
        return 0.01


def test_missing_corroboration_is_insufficient_data_not_a_default() -> None:
    summary = build_score_summaries(
        [_Result()],
        analog_sample_size=8,
        source_count=None,  # ledger sources carry no urls yet
        corroboration=None,
        time_precision_score=0.7,
    )[0]
    assert summary.event_confidence_value is None
    assert summary.status == "insufficient_data"
    assert "event_confidence" in (summary.reason or "")


def test_derived_corroboration_feeds_event_confidence() -> None:
    from tremor.scoring import derive_corroboration

    corr = derive_corroboration(source_count=3, source_type_count=2)
    summary = build_score_summaries(
        [_Result()],
        analog_sample_size=8,
        source_count=3,
        corroboration=corr,
        time_precision_score=0.7,
    )[0]
    assert summary.event_confidence_value is not None
    assert summary.event_confidence_version == "confidence_v2"


# -- item 4: validated edges -> GraphPort ------------------------------------------

def test_validated_edges_load_into_graph_and_render_paths() -> None:
    curated = load_exposure_files()
    assert len(curated) == 1
    assert curated[0].event_id == "red_sea_carrier_suspension_2023_12"
    assert curated[0].min_evidence_strength == pytest.approx(0.2)

    graph = build_exposure_graph(curated)
    assert len(graph) == 1
    paths = graph.paths_to_instrument(instrument_id="BNO")
    assert len(paths) == 1
    path = paths[0]
    assert path.n_hops == 1
    assert path.hops[0].from_ref == "bab_el_mandeb"
    assert path.hops[0].to_ref == "BNO"
    assert path.hops[0].evidence_ref.endswith("evidence_redsea_bno_001.yaml")
    assert graph.channels_for("BNO") == ("input_cost",)


def test_edge_file_with_unresolvable_evidence_refuses(tmp_path: Path) -> None:
    bad = {
        "rows": [
            {
                "id": "edge_bad",
                "event_id": "red_sea_carrier_suspension_2023_12",
                "from_ref": "bab_el_mandeb",
                "to_ref": "BNO",
                "channel": "input_cost",
                "hop_count": 1,
                "evidence_ref": str(tmp_path / "never_fetched.yaml"),
                "evidence_strength": 0.2,
                "license_class": "research_only",
                "source_ids": ["s1"],
                "pipeline_run_id": "run-1",
                "valid_from": "2023-12-15T00:00:00Z",
                "known_at": "2023-12-15T00:00:00Z",
            }
        ]
    }
    path = tmp_path / "edges.yaml"
    path.write_text(yaml.safe_dump(bad), encoding="utf-8")
    with pytest.raises(ExposureLoadError, match="refused the file"):
        load_exposure_file(path)


# -- item 5: report text gate + license audit ---------------------------------------

@pytest.mark.parametrize("term", ["buy", "sell", "should", "recommend", "target price"])
def test_text_gate_blocks_every_advisory_term(term: str) -> None:
    with pytest.raises(ValueError, match="report text gate"):
        gate_report_text(f"<html><body><p>this instrument is a {term} candidate</p></body></html>")


def test_text_gate_allows_a_clean_report() -> None:
    gate_report_text("<html><body><p>severity_v0, event_confidence, exposure_confidence</p></body></html>")


def test_license_audit_refuses_shareable_research_only() -> None:
    sources = (("ledger_seed/events.yaml", "research_only"),)
    with pytest.raises(ValueError, match="license audit failed"):
        license_audit(sources, shareable=True)
    # the same sources are fine for a non-shareable report
    assert license_audit(sources, shareable=False) == sources
    assert license_audit((("feed", "commercial_ok"),), shareable=True) == (("feed", "commercial_ok"),)


# -- item 6: index.html, one row per event ------------------------------------------

def _rows() -> list[IndexRow]:
    return [
        IndexRow(
            event_id="ever_given_2021",
            subtype="blockage_accident",
            n_analogs=3,
            n_independent_analogs=None,
            price_coverage="13 instruments studied",
            score_status="partial",
            report_href="report_ever_given_2021.html",
        ),
        IndexRow(
            event_id="red_sea_carrier_suspension_2023_12",
            subtype="carrier_route_suspension",
            n_analogs=5,
            n_independent_analogs=2,
            price_coverage="14 instruments studied",
            score_status="ok",
        ),
    ]


def test_index_has_one_row_per_event_with_required_columns() -> None:
    html = render_index(_rows(), pipeline_run_id="run-x")
    for column in INDEX_COLUMNS:
        assert f">{column}<" in html
    assert html.count('class="event"') == 2
    assert "report_ever_given_2021.html" in html
    assert "not recorded" in html
    assert "13 instruments studied" in html
    assert "pipeline run run-x" in html


def test_index_is_gated_like_a_report() -> None:
    bad = IndexRow(
        event_id="x",
        subtype="vessel_attack you should buy",
        n_analogs=0,
        n_independent_analogs=None,
        price_coverage="0 instruments studied",
        score_status="insufficient_data",
    )
    with pytest.raises(ValueError, match="report text gate"):
        render_index([bad], pipeline_run_id="run-x")


# -- the whole build: ledger -> study -> analog -> DuckDB -> reports -> index --------

def test_build_reports_materializes_stats_and_writes_gated_pages(
    tmp_path: Path, con
) -> None:
    from tremor.report.pipeline import build_reports

    result = build_reports(out_dir=tmp_path, con=con, pipeline_run_id="v2-test-run", now=NOW)

    # one artifact + one report per ledger event
    assert len(result.events) == len(load_gated_events())
    for artifact in result.events:
        assert (tmp_path / artifact.report_name).exists()

    # analog stats are in DuckDB, keyed by run id, append-only and idempotent
    rows = con.execute(
        "SELECT event_id, instrument_id, n, n_independent, car_median, car_iqr_low, car_iqr_high, "
        "license_class, pipeline_run_id FROM analog_stats WHERE pipeline_run_id = ?",
        ["v2-test-run"],
    ).fetchall()
    assert rows, "no analog stats materialized"
    assert {r[0] for r in rows} == {a.event_id for a in result.events if a.analog_stats_rows}
    assert all(r[8] == "v2-test-run" for r in rows)
    assert all(r[7] == "research_only" for r in rows)
    # median/IQR are computed where the sample allows, NULLs where it does not
    assert any(r[4] is not None for r in rows)
    # n_independent is computed from distinct cluster_ids now that the seed
    # events carry cluster_id (it stays NULL only for an event with no analogs)
    assert any(r[3] is not None for r in rows)

    again = build_reports(out_dir=tmp_path, con=con, pipeline_run_id="v2-test-run", now=NOW)
    assert again.analog_stats_rows_written == 0  # idempotent on the natural key

    # the Red Sea report renders its evidence-backed exposure path
    red_sea = (tmp_path / "report_red_sea_carrier_suspension_2023_12.html").read_text(encoding="utf-8")
    assert "bab_el_mandeb" in red_sea and "BNO" in red_sea
    assert "evidence_redsea_bno_001.yaml" in red_sea
    assert "event_confidence (confidence_v2)" in red_sea
    # the Limits box always reports the confounded-exclusion count
    assert "Excluded as confounded" in red_sea

    # every other event borrows no exposure edges
    other = (tmp_path / "report_ever_given_2021.html").read_text(encoding="utf-8")
    assert "bab_el_mandeb" not in other

    # the three advertised horizons are all populated from the same analog set
    with_analogs = (tmp_path / "report_magic_seas_attack_2025.html").read_text(encoding="utf-8")
    row = re.search(r"<tr>\s*<td>BNO</td>.*?</tr>", with_analogs, re.DOTALL)
    assert row is not None
    cells = [c.strip() for c in re.findall(r"<td>(.*?)</td>", row.group(0), re.DOTALL)]
    assert len(cells) == 9  # instrument, window, n, median, IQR, up/down, 0+1, 0+5, 0+20
    assert cells[6].endswith("%") and cells[7].endswith("%") and cells[8].endswith("%")

    # index: one row per event, through the same text gate
    index = (tmp_path / "index.html").read_text(encoding="utf-8")
    for artifact in result.events:
        assert artifact.event_id in index
        assert artifact.report_name in index
    for column in INDEX_COLUMNS:
        assert f">{column}<" in index
    gate_report_text(index)


# -- the side-by-side horizons are wired into the build -----------------------------

def test_analog_summaries_carry_the_three_horizons_the_report_advertises() -> None:
    from tremor.report.pipeline import _analog_summaries

    class _Res:
        def __init__(self, event_id: str, instrument_id: str, cars: dict[str, float | None]):
            self.event_id = event_id
            self.instrument_id = instrument_id
            self._cars = cars

        def car(self, label: str) -> float | None:
            return self._cars.get(label)

    results = [
        _Res("a1", "BNO", {"0+1": 0.01, "0+5": 0.02, "0+20": 0.05}),
        _Res("a2", "BNO", {"0+1": -0.01, "0+5": 0.04, "0+20": None}),
    ]
    # the shape the caller reads back from analog_stats(status='ok')
    stored = [("BNO", "0+5", 2, 0.03, -0.01, 0.05)]

    rows = _analog_summaries(stored, results, ["a1", "a2"])

    assert len(rows) == 1
    assert [label for label, _ in rows[0].car_medians_by_window] == ["0+1", "0+5", "0+20"]
    values = dict(rows[0].car_medians_by_window)
    assert values["0+1"] == 0.0
    assert values["0+5"] == 0.03
    assert values["0+20"] == 0.05  # only a1 priced at 0+20; never imputed


def test_stored_median_agrees_with_the_side_by_side_horizon_median() -> None:
    from tremor.db.append import build_analog_stats_rows
    from tremor.report.render import multi_horizon_medians

    class _Res:
        def __init__(self, event_id: str, instrument_id: str, cars: dict[str, float | None]):
            self.event_id = event_id
            self.instrument_id = instrument_id
            self._cars = cars

        def car(self, label: str) -> float | None:
            return self._cars.get(label)

    analog_ids = ["a1", "a2", "a3", "a4"]
    results = [
        _Res(eid, "BNO", {"0+5": car})
        for eid, car in zip(analog_ids, (0.01, 0.02, 0.04, 0.05), strict=True)
    ]
    rows = build_analog_stats_rows(
        target_event_id="target",
        analog_event_ids=analog_ids,
        n_independent_analogs=2,
        results=results,
        pipeline_run_id="median-consistency",
        known_at=NOW,
    )
    bno = next(row for row in rows if row["instrument_id"] == "BNO")
    side_by_side = dict(
        multi_horizon_medians(results, analog_ids, "BNO", window_labels=("0+5",))
    )
    # even sample: average the two middle values (0.02, 0.04), never the upper one
    assert bno["car_median"] == side_by_side["0+5"] == 0.03


# -- confounded events are excluded from the analog pool and reported ---------------

def test_confounded_exclusions_counts_only_otherwise_eligible_priors() -> None:
    from types import SimpleNamespace

    from tremor.report.pipeline import _confounded_exclusions

    def ev(eid: str, day: int, *, confounded: bool = False, cluster: str | None = None):
        return SimpleNamespace(
            id=eid,
            confounded=confounded,
            first_reported_at=datetime(2024, 1, day, tzinfo=UTC),
            cluster_id=cluster,
        )

    target = ev("target", 10, cluster="c")
    events = [
        target,
        ev("eligible_confounded", 5, confounded=True),                     # counts
        ev("later_confounded", 20, confounded=True),                       # not prior
        ev("same_cluster_confounded", 4, confounded=True, cluster="c"),    # same cluster
        ev("target_itself", 10, confounded=True, cluster="c"),             # the target
        ev("clean_prior", 3),                                              # not confounded
    ]
    assert _confounded_exclusions(target, events) == 1
