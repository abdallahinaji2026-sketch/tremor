"""M6: static HTML report rendering. Non-advisory by construction."""

from __future__ import annotations

from tremor.report import AnalogSummary, ReportInputs, render_event_report
from tremor.report.render import ExposureSummary, ScoreSummary
from tremor.schemas import forbidden


def _inputs(**overrides) -> ReportInputs:
    base = dict(
        event_id="hormuz_2024_04_13_strike",
        event_type="chokepoint_disruption",
        subtype="military_strike_near_route",
        chokepoint_id="hormuz",
        license_class="commercial_ok",
        pipeline_run_id="run-1",
        exposures=(
            ExposureSummary(
                instrument_id="ZIM",
                channel="route_disruption",
                n_hops=2,
                path=("hormuz", "tanker_rate", "ZIM"),
                evidence_refs=("evidence/e1.yaml", "evidence/e2.yaml"),
            ),
        ),
        analogs=(
            AnalogSummary(
                instrument_id="ZIM",
                window_label="0+5",
                sample_size=7,
                car_median=0.031,
                car_iqr_low=-0.012,
                car_iqr_high=0.094,
                up_fraction=0.57,
                down_fraction=0.43,
            ),
        ),
        scores=(
            ScoreSummary(
                severity_version="severity_v0",
                severity_value=3.0,
                event_confidence_version="confidence_v0",
                event_confidence_value=0.82,
                exposure_confidence_version="confidence_v0",
                exposure_confidence_value=0.5,
            ),
        ),
    )
    base.update(overrides)
    return ReportInputs(**base)


def test_report_renders_required_sections() -> None:
    html = render_event_report(_inputs())
    assert "Exposure paths" in html
    assert "Analog events summary" in html
    assert "event_confidence" in html and "exposure_confidence" in html
    assert "severity_v0" in html
    assert "commercial_ok" in html


def test_report_placebo_section_is_historical_only() -> None:
    from tremor.report.render import PlaceboSummary

    placebos = (
        PlaceboSummary(instrument_id="BNO", window_label="0+5", percentile=97.5, n_placebos=200),
    )
    html = render_event_report(_inputs(placebos=placebos))
    assert "How unusual was this move historically?" in html
    assert "98" in html
    assert "of 200" in html
    assert "Not a probability of anything future" in html


def test_report_placebo_small_sample_is_stated() -> None:
    from tremor.report.render import PlaceboSummary

    placebos = (
        PlaceboSummary(instrument_id="BNO", window_label="0+5", percentile=88.0, n_placebos=20),
    )
    html = render_event_report(_inputs(placebos=placebos))
    assert "placebo sample is small" in html


def test_report_placebo_missing_shows_insufficient() -> None:
    from tremor.report.render import PlaceboSummary

    placebos = (
        PlaceboSummary(
            instrument_id="BNO",
            window_label="0+5",
            percentile=None,
            n_placebos=12,
            status="insufficient_data",
            reason="only 12 of 200 placebo windows fully priced",
        ),
    )
    html = render_event_report(_inputs(placebos=placebos))
    assert "insufficient_data" in html


def test_report_never_merges_severity_and_confidence() -> None:
    html = render_event_report(_inputs())
    assert "\"severity\"" not in html
    # both confidence numbers appear as separate cells
    assert html.count("confidence_v0") >= 2


def test_report_contains_no_advisory_fields() -> None:
    import re

    raw = render_event_report(_inputs())
    # ignore CSS/JS noise (box-sizing, font-weight); the gate checks prose
    html = re.sub(r"<(style|script)[^>]*>.*?</\1>", " ", raw, flags=re.DOTALL | re.IGNORECASE).lower()
    for name in forbidden.FORBIDDEN_FIELDS:
        assert f">{name}<" not in html
        assert f"{name}:" not in html
    for sub in forbidden.FORBIDDEN_SUBSTRINGS:
        assert sub not in html


def test_text_gate_fails_on_advisory_terms() -> None:
    import pytest

    from tremor.report.render import gate_report_text

    with pytest.raises(ValueError, match="report text gate"):
        gate_report_text("<html>you should buy this instrument</html>")
    with pytest.raises(ValueError, match="report text gate"):
        gate_report_text("<html>our recommendation: hold</html>")
    # a clean report passes
    gate_report_text(render_event_report(_inputs()))


def test_multi_horizon_medians_are_side_by_side() -> None:
    from datetime import date

    from tremor.report.render import multi_horizon_medians

    class _W:
        def __init__(self, label, car):
            self.label = label
            self._car = car

    class _Res:
        def __init__(self, event_id, car_map):
            self.event_id = event_id
            self.instrument_id = "BNO"
            self._car_map = car_map

        def car(self, label):
            return self._car_map.get(label)

    results = [
        _Res("a1", {"0+1": 0.01, "0+5": 0.02, "0+20": 0.05}),
        _Res("a2", {"0+1": -0.01, "0+5": 0.04, "0+20": None}),
    ]
    horizons = multi_horizon_medians(results, ["a1", "a2"], "BNO")
    assert [label for label, _ in horizons] == ["0+1", "0+5", "0+20"]
    assert horizons[0][1] == 0.0  # median of 0.01, -0.01
    assert horizons[1][1] == 0.03  # median of 0.02, 0.04
    assert horizons[2][1] == 0.05  # only a1 priced at 0+20


def test_limits_box_pluralizes_events_without_a_cluster() -> None:
    from dataclasses import replace

    from tremor.report.render import LimitsSummary

    base = _inputs()
    one = replace(
        base,
        limits=LimitsSummary(
            n_analog_events=3,
            independence="distinct cluster_ids were used",
            n_independent_analogs=2,
            n_lacking_cluster=1,
        ),
    )
    assert "1 event lacks cluster_id" in render_event_report(one)

    two = replace(
        base,
        limits=LimitsSummary(
            n_analog_events=3,
            independence="distinct cluster_ids were used",
            n_independent_analogs=2,
            n_lacking_cluster=2,
        ),
    )
    assert "2 events lack cluster_id" in render_event_report(two)


def test_report_renders_three_horizons_side_by_side() -> None:
    from dataclasses import replace

    base = _inputs()
    analog = replace(
        base.analogs[0],
        car_medians_by_window=(("0+1", 0.005), ("0+5", 0.031), ("0+20", 0.072)),
    )
    html = render_event_report(replace(base, analogs=(analog,)))
    assert "median CAR 0+1" in html and "median CAR 0+5" in html and "median CAR 0+20" in html
    assert "+0.50%" in html
    assert "+3.10%" in html
    assert "+7.20%" in html


def test_report_horizon_missing_is_a_dash_not_a_zero() -> None:
    from dataclasses import replace

    base = _inputs()
    analog = replace(
        base.analogs[0],
        car_medians_by_window=(("0+1", 0.005), ("0+5", 0.031), ("0+20", None)),
    )
    html = render_event_report(replace(base, analogs=(analog,)))
    # the 0+20 cell shows an em dash, never a fabricated zero
    assert "—" in html


def test_shareable_report_refuses_research_only_sources() -> None:
    import dataclasses

    import pytest

    inputs = _inputs()
    with pytest.raises(ValueError, match="license audit"):
        render_event_report(
            dataclasses.replace(inputs, shareable=True, sources=(("events.yaml", "research_only"),))
        )
    render_event_report(dataclasses.replace(inputs, shareable=True, sources=(("feed", "commercial_ok"),)))


def test_report_escapes_and_handles_missing_stats() -> None:
    html = render_event_report(_inputs(analogs=(), scores=(), exposures=()))
    assert "Insufficient data" in html
    assert "No scores emitted" in html
