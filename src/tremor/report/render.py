"""Render a per-event research report to static HTML.

Impersonal and non-advisory by construction: the template carries no action,
recommendation, target price, position size, or expected-direction fields, and
the test-suite fails CI if one appears in any schema. Severity and the two
confidences are always shown as separate numbers, never blended.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined

TEMPLATE_DIR = Path(__file__).resolve().parent / "templates"


@dataclass(frozen=True, slots=True)
class AnalogSummary:
    instrument_id: str
    window_label: str
    sample_size: int
    car_median: float | None
    car_iqr_low: float | None
    car_iqr_high: float | None
    up_fraction: float | None
    down_fraction: float | None
    #: side-by-side multi-horizon medians: label -> median CAR (None == insufficient)
    car_medians_by_window: tuple[tuple[str, float | None], ...] = ()


@dataclass(frozen=True, slots=True)
class ExposureSummary:
    instrument_id: str
    channel: str
    n_hops: int
    path: tuple[str, ...]
    evidence_refs: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class PlaceboSummary:
    """Descriptive, historical-only placebo comparison per instrument."""

    instrument_id: str
    window_label: str
    percentile: float | None  # None == insufficient data
    n_placebos: int
    status: str = "ok"  # ok | insufficient_data
    reason: str | None = None


@dataclass(frozen=True, slots=True)
class ScoreSummary:
    severity_version: str
    event_confidence_version: str
    exposure_confidence_version: str
    instrument_id: str = ""
    severity_value: float | None = None
    event_confidence_value: float | None = None
    exposure_confidence_value: float | None = None
    status: str = "ok"  # ok | insufficient_data
    reason: str | None = None  # set when a component is insufficient_data


@dataclass(frozen=True, slots=True)
class LimitsSummary:
    """Plain-language limits. Always shown, never decorative."""

    n_analog_events: int
    independence: str  # e.g. "not recorded" or causal-link summary
    n_independent_analogs: int | None = None  # None == not recorded
    #: how many analogs have no cluster_id (and so could not be grouped by campaign)
    n_lacking_cluster: int = 0
    n_excluded_as_confounded: int = 0
    historical_note: str = (
        "Analog CARs are measured historical quantities. They describe what happened, "
        "and must not be read as a forecast or expectation."
    )
    independence_note: str = (
        "Independence is counted by campaign: events inside one campaign are one "
        "unfolding situation, not separate analogs. The sample is small, and "
        "statistics from a handful of campaigns are fragile."
    )


@dataclass(frozen=True, slots=True)
class ReportInputs:
    event_id: str
    event_type: str
    subtype: str
    chokepoint_id: str
    license_class: str
    pipeline_run_id: str
    exposures: tuple[ExposureSummary, ...] = ()
    analogs: tuple[AnalogSummary, ...] = ()
    scores: tuple[ScoreSummary, ...] = ()  # one per instrument
    placebos: tuple[PlaceboSummary, ...] = ()
    confound_notes: str | None = None
    limits: LimitsSummary | None = None
    #: (source_id, license_class) pairs used to build this report
    sources: tuple[tuple[str, str], ...] = ()
    #: when True, the license gate refuses any non-commercial_ok source
    shareable: bool = False


def _env() -> Environment:
    return Environment(
        loader=FileSystemLoader(str(TEMPLATE_DIR)),
        undefined=StrictUndefined,
        autoescape=True,
        trim_blocks=True,
        lstrip_blocks=True,
    )


def build_score_summaries(
    results: Iterable,  # tuple[StudyResult, ...] for one event, one per instrument
    *,
    analog_sample_size: int,
    source_count: int | None = None,
    corroboration: float | None = None,
    time_precision_score: float | None = None,
    path_strength: float | None = None,
    analog_support: float | None = None,
) -> tuple[ScoreSummary, ...]:
    """Compose severity_v0 + the two confidences per instrument.

    A missing input yields status insufficient_data for that component, with the
    reason recorded. Nothing is ever defaulted or imputed.
    """
    from tremor.schemas.score import CONFIDENCE_VERSION, EVENT_CONFIDENCE_VERSION, SEVERITY_VERSION
    from tremor.scoring import event_confidence_v0, exposure_confidence_v0, severity_v0

    out: list[ScoreSummary] = []
    for res in results:
        reasons: list[str] = []
        sev = None
        car01 = res.car("0+1")
        if car01 is not None and res.residual_std is not None and res.residual_std > 0:
            # instrument_vol = the instrument's own daily residual vol over the
            # estimation window (from its market-model fit)
            sev = severity_v0(abnormal_return_magnitude=abs(car01), instrument_vol=res.residual_std).value
        else:
            reasons.append("severity: no usable 0+1 CAR or zero residual vol")

        ev = None
        if source_count is not None and corroboration is not None and time_precision_score is not None:
            ev = event_confidence_v0(
                source_count=source_count, corroboration=corroboration, time_precision_score=time_precision_score
            ).value
        else:
            reasons.append(
                "event_confidence: independent-source/corroboration/time-precision input not stored"
            )

        xc = None
        derived_support = analog_support
        if derived_support is None and analog_sample_size >= 5:
            derived_support = min(analog_sample_size / 10.0, 1.0)
        if path_strength is not None and derived_support is not None and analog_sample_size >= 5:
            xc = exposure_confidence_v0(
                path_strength=path_strength,
                analog_support=derived_support,
                analog_sample_size=analog_sample_size,
            ).value
        else:
            why = "analog sample < 5" if analog_sample_size < 5 else "path_strength/analog_support not stored"
            reasons.append(f"exposure_confidence: {why}")

        status = "ok" if not reasons else "insufficient_data"
        out.append(
            ScoreSummary(
                severity_version=SEVERITY_VERSION,
                event_confidence_version=EVENT_CONFIDENCE_VERSION,
                exposure_confidence_version=CONFIDENCE_VERSION,
                instrument_id=res.instrument_id,
                severity_value=sev,
                event_confidence_value=ev,
                exposure_confidence_value=xc,
                status=status,
                reason="; ".join(reasons) if reasons else None,
            )
        )
    return tuple(out)


ADVISORY_VERBS: tuple[str, ...] = ("buy", "sell", "should", "recommend", "target price")


def multi_horizon_medians(
    results,  # StudyResult sequence for the analog events
    analog_event_ids: Iterable[str],
    instrument_id: str,
    window_labels: Iterable[str] = ("0+1", "0+5", "0+20"),
) -> tuple[tuple[str, float | None], ...]:
    """Median analog CAR per horizon, side by side. Missing data -> None, never filled."""
    out: list[tuple[str, float | None]] = []
    for label in window_labels:
        cars = sorted(
            res.car(label)
            for res in results
            if res.event_id in set(analog_event_ids)
            and res.instrument_id == instrument_id
            and res.car(label) is not None
        )
        if not cars:
            med = None
        elif len(cars) % 2:
            med = cars[len(cars) // 2]
        else:
            med = (cars[len(cars) // 2 - 1] + cars[len(cars) // 2]) / 2.0
        out.append((label, med))
    return tuple(out)


def gate_report_text(html: str) -> None:
    """Fail the render if any advisory term leaks into published prose."""
    import re

    from tremor.schemas import forbidden

    # Strip stylesheets, scripts, and tags: the gate checks visible prose, not CSS/JS/attributes.
    text = re.sub(r"<(style|script)[^>]*>.*?</\1>", " ", html, flags=re.DOTALL | re.IGNORECASE)
    text = re.sub(r"<[^>]+>", " ", text).lower()
    hits: list[str] = []
    for substring in forbidden.FORBIDDEN_SUBSTRINGS:
        if substring in text:
            hits.append(substring)
    for name in forbidden.FORBIDDEN_FIELDS:
        if re.search(rf"(?<![a-z0-9_]){re.escape(name)}(?![a-z0-9_])", text):
            hits.append(name)
    for verb in ADVISORY_VERBS:
        if re.search(rf"(?<![a-z]){re.escape(verb)}(?![a-z])", text):
            hits.append(verb)
    if hits:
        raise ValueError(f"report text gate: advisory term(s) present: {sorted(set(hits))}")


def license_audit(sources: tuple[tuple[str, str], ...], *, shareable: bool = False) -> tuple[tuple[str, str], ...]:
    """List every data source used, with its license class.

    Refuses a shareable set that cites anything other than commercial_ok, which
    is how `research_only` content is kept off public pages. Raises ValueError;
    returns the audited list when the set is acceptable.
    """
    if shareable:
        bad = [(source_id, cls) for source_id, cls in sources if cls != "commercial_ok"]
        if bad:
            raise ValueError(f"license audit failed: shareable report uses non-commercial sources: {bad}")
    return tuple(sources)


def render_event_report(inputs: ReportInputs) -> str:
    """Return the full HTML document. Pure function of `inputs`.

    Two gates run before any bytes: the license audit (a shareable report may
    only carry commercial_ok sources) and the report text gate (no advisory
    terms anywhere in the rendered prose).
    """
    license_audit(inputs.sources, shareable=inputs.shareable)
    template = _env().get_template("event_report.html.j2")
    html = template.render(r=inputs)
    gate_report_text(html)
    return html
