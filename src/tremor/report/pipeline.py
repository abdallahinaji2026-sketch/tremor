"""Build every event report and data/derived/index.html from pipeline artifacts.

    ledger -> study -> analog matching -> exposure graph -> DuckDB -> reports -> index

One deterministic pass, in this order:

  1. load and gate the curated ledger (scope.yaml);
  2. run the event study over the curated price CSV;
  3. match analogs (cluster exclusion on by default: linked events are not
     independent evidence);
  4. validate the curated exposure edge files and project them into GraphPort;
  5. materialize analog stats (median/IQR of CAR, n, n_independent) into the
     append-only `analog_stats` table, keyed by pipeline_run_id — the report
     then reads back what was actually stored;
  6. render one report per event, each passing the report text gate and the
     license audit inside `render_event_report`;
  7. render data/derived/index.html, one row per event, through the same gate.

No live ingest, no LLM extraction, no new data sources: every input is a file
already curated in this repo.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from tremor.analog import features_for, independent_analog_count, match_analogs
from tremor.db.append import append_rows, build_analog_stats_rows
from tremor.db.connection import DERIVED_DIR, REPO_ROOT, connect
from tremor.exposure import CuratedExposureFile, build_exposure_graph, load_exposure_files
from tremor.ledger.loader import assert_beachhead_has_cluster, load_gated_events
from tremor.ledger.models import LedgerEvent
from tremor.report.index import IndexRow, write_index
from tremor.report.render import (
    AnalogSummary,
    ExposureSummary,
    LimitsSummary,
    ReportInputs,
    multi_horizon_medians,
    render_event_report,
)
from tremor.study.pipeline import M2Result, run_m2

DEFAULT_PRICE_CSV = REPO_ROOT / "data" / "curated" / "prices.csv"
INDEX_NAME = "index.html"

#: Sources every report cites. Both are research_only, which is why reports are
#: never built with shareable=True from these inputs alone.
REPORT_SOURCES: tuple[tuple[str, str], ...] = (
    ("ledger_seed/events.yaml", "research_only"),
    ("data/curated/prices.csv", "research_only"),
)


class ReportBuildError(RuntimeError):
    """The build refused: a gate failed, and nothing further was rendered."""


@dataclass(frozen=True, slots=True)
class EventReportArtifact:
    """What happened to one event during the build."""

    event_id: str
    report_name: str  # report_<event_id>.html, relative to out_dir
    n_analogs: int
    n_independent_analogs: int | None  # None == not recorded
    n_lacking_cluster: int
    n_instruments: int  # price coverage: instruments with a StudyResult
    score_status: str  # ok | partial | insufficient_data
    analog_stats_rows: int  # rows materialized for this run
    exposure_paths: int


@dataclass(frozen=True, slots=True)
class ReportBuildResult:
    pipeline_run_id: str
    out_dir: Path
    events: tuple[EventReportArtifact, ...]
    index_name: str
    analog_stats_rows_written: int
    exposure_files: tuple[str, ...]

    @property
    def index_path(self) -> Path:
        return self.out_dir / self.index_name


def _score_status(scores) -> str:
    """ok only when every instrument row is complete; partial when a component
    (usually severity) was computed but a confidence was not; otherwise
    insufficient_data. Nothing here is ever imputed."""
    if not scores:
        return "insufficient_data"
    if all(s.status == "ok" for s in scores):
        return "ok"
    any_value = any(
        s.severity_value is not None
        or s.event_confidence_value is not None
        or s.exposure_confidence_value is not None
        for s in scores
    )
    return "partial" if any_value else "insufficient_data"


def _analog_summaries(stored, results, analog_ids: Sequence[str]) -> tuple[AnalogSummary, ...]:
    """Turn the analog_stats rows stored for this run into report rows.

    The stored table carries the 0+5 window; the side-by-side 0+1 / 0+5 / 0+20
    cells are computed from the same analog set so the report shows every
    horizon it advertises. A missing horizon stays ``None`` (rendered as an em
    dash), never a fabricated zero.
    """
    return tuple(
        AnalogSummary(
            instrument_id=instrument,
            window_label=window,
            sample_size=n,
            car_median=median,
            car_iqr_low=low,
            car_iqr_high=high,
            up_fraction=None,
            down_fraction=None,
            car_medians_by_window=multi_horizon_medians(results, analog_ids, instrument),
        )
        for instrument, window, n, median, low, high in stored
    )


def _match_all_analogs(events: Sequence[LedgerEvent], *, run_id: str, now: datetime):
    """Analog sets for every event, with same-cluster candidates excluded."""
    cluster_of = {e.id: e.cluster_id for e in events}
    candidates = [
        (
            other.id,
            features_for(
                subtype=other.subtype,
                chokepoint_id=other.chokepoint_id,
                actor_class=other.actor_class.value,
            ),
            other.first_reported_at,
            other.license_class,
            getattr(other, 'confounded', False),
        )
        for other in events
    ]
    return {
        event.id: match_analogs(
            event_id=event.id,
            target_features=features_for(
                subtype=event.subtype,
                chokepoint_id=event.chokepoint_id,
                actor_class=event.actor_class.value,
            ),
            target_first_reported_at=event.first_reported_at,
            candidates=candidates,
            pipeline_run_id=run_id,
            source_ids=("ledger",),
            now=now,
            target_cluster_id=event.cluster_id,
            cluster_of=cluster_of,
        )
        for event in events
    }


def _confounded_exclusions(event: LedgerEvent, events: Sequence[LedgerEvent]) -> int:
    """Candidates dropped from THIS target's analog pool solely because they are
    flagged confounded.

    Counts a candidate only when it would otherwise have qualified: strictly
    prior to the target, not the target itself, and not in the target's cluster.
    The analog engine drops confounded candidates by default, so this is the
    number the Limits box must report as excluded.
    """
    n = 0
    for other in events:
        if other.id == event.id or not other.confounded:
            continue
        if other.first_reported_at >= event.first_reported_at:
            continue
        if other.cluster_id is not None and other.cluster_id == event.cluster_id:
            continue
        n += 1
    return n


def _exposure_summaries(graph, event_id: str, edge_file: CuratedExposureFile | None, instruments) -> list[ExposureSummary]:
    """Render the event's evidence-backed paths into report rows.

    Exposure edges belong to ONE event (the file names it); another event's
    report must not borrow them.
    """
    if edge_file is None or edge_file.event_id != event_id:
        return []
    out: list[ExposureSummary] = []
    for instrument in sorted(instruments):
        for path in graph.paths_to_instrument(instrument_id=instrument):
            out.append(
                ExposureSummary(
                    instrument_id=instrument,
                    channel=str(path.hops[0].channel),
                    n_hops=path.n_hops,
                    path=(path.hops[0].from_ref, *(h.to_ref for h in path.hops)),
                    evidence_refs=tuple(h.evidence_ref for h in path.hops),
                )
            )
    return out


def build_reports(
    *,
    price_csv: Path | str | None = None,
    out_dir: Path | str | None = None,
    con=None,
    pipeline_run_id: str | None = None,
    now: datetime | None = None,
    exposure_files: Sequence[Path | str] | None = None,
) -> ReportBuildResult:
    """Run the whole report build and return what was written.

    Raises ReportBuildError when a gate refuses (text gate or license audit):
    the failure names the event, and no further pages are rendered.
    """
    now = now or datetime.now(UTC)
    run_id = pipeline_run_id or f"report-build-{now.astimezone(UTC).strftime('%Y%m%dT%H%M%SZ')}"
    out = Path(out_dir) if out_dir is not None else DERIVED_DIR
    out.mkdir(parents=True, exist_ok=True)
    csv_path = Path(price_csv) if price_csv is not None else DEFAULT_PRICE_CSV
    con = con if con is not None else connect()

    events = load_gated_events()
    missing_cluster = assert_beachhead_has_cluster(events)
    if missing_cluster:
        # cluster_id is explicit and never derived; a beachhead event that joined a
        # campaign without one cannot be grouped for independence. Backfill it in
        # the ledger (see `tremor curation merge`) rather than guessing here.
        raise ReportBuildError(
            "beachhead events have a campaign but no cluster_id: "
            + ", ".join(missing_cluster)
        )
    m2: M2Result = run_m2(price_csv=str(csv_path))
    analog_sets = _match_all_analogs(events, run_id=run_id, now=now)
    cluster_of = {e.id: e.cluster_id for e in events}

    curated_files = load_exposure_files(exposure_files)
    graph = build_exposure_graph(curated_files)
    edges_by_event = {f.event_id: f for f in curated_files}

    studied: dict[str, set[str]] = {}
    for row in m2.results:
        studied.setdefault(row.event_id, set()).add(row.instrument_id)

    artifacts: list[EventReportArtifact] = []
    index_rows: list[IndexRow] = []
    stats_written = 0

    for event in events:
        analog_ids = [a.analog_event_id for a in analog_sets[event.id].analogs]
        n_independent, n_lacking = independent_analog_count(analog_ids, cluster_of)
        event_instruments = studied.get(event.id, set())

        # -- 5. materialize analog stats (append-only, idempotent on run id) -----
        stats_rows = build_analog_stats_rows(
            target_event_id=event.id,
            analog_event_ids=analog_ids,
            n_independent_analogs=n_independent,
            results=m2.results,
            pipeline_run_id=run_id,
            known_at=now,
            license_class=event.license_class.value,
        )
        stats_written += append_rows(con, "analog_stats", stats_rows)

        # The report reads back what was actually stored for THIS run.
        stored = con.execute(
            "SELECT instrument_id, window_label, n, car_median, car_iqr_low, car_iqr_high "
            "FROM analog_stats WHERE event_id = ? AND pipeline_run_id = ? AND status = 'ok' "
            "ORDER BY instrument_id, window_label",
            [event.id, run_id],
        ).fetchall()
        analogs = _analog_summaries(stored, m2.results, analog_ids)

        edge_file = edges_by_event.get(event.id)
        exposures = _exposure_summaries(graph, event.id, edge_file, event_instruments)
        results = [r for r in m2.results if r.event_id == event.id]
        scores = build_scores_for(event, results, analog_ids=analog_ids, edge_file=edge_file)

        sources = list(REPORT_SOURCES)
        if edge_file is not None:
            sources.append((edge_file.path.name, edge_file.license_class.value))

        inputs = ReportInputs(
            event_id=event.id,
            event_type=event.event_type.value,
            subtype=event.subtype,
            chokepoint_id=event.chokepoint_id,
            license_class=event.license_class.value,
            pipeline_run_id=run_id,
            exposures=tuple(exposures),
            analogs=analogs,
            scores=scores,
            confound_notes=next(
                (r.confound_notes for r in results if getattr(r, "confound_notes", None)), None
            ),
            limits=LimitsSummary(
                n_analog_events=len(analog_ids),
                independence=(
                    "not recorded: no cluster_id on analogs yet; analog groups may be non-independent"
                    if all(o.cluster_id is None for o in events)
                    else "distinct cluster_ids were used; analogs in the event's own cluster were excluded"
                ),
                n_independent_analogs=n_independent,
                n_lacking_cluster=n_lacking,
                n_excluded_as_confounded=_confounded_exclusions(event, events),
            ),
            sources=tuple(sources),
            shareable=False,
        )

        report_name = f"report_{event.id}.html"
        try:
            html = render_event_report(inputs)
        except ValueError as exc:
            raise ReportBuildError(f"{event.id}: report refused: {exc}") from exc
        (out / report_name).write_text(html, encoding="utf-8")

        score_status = _score_status(scores)
        artifacts.append(
            EventReportArtifact(
                event_id=event.id,
                report_name=report_name,
                n_analogs=len(analog_ids),
                n_independent_analogs=n_independent,
                n_lacking_cluster=n_lacking,
                n_instruments=len(event_instruments),
                score_status=score_status,
                analog_stats_rows=len(stats_rows),
                exposure_paths=len(exposures),
            )
        )
        index_rows.append(
            IndexRow(
                event_id=event.id,
                subtype=event.subtype,
                n_analogs=len(analog_ids),
                n_independent_analogs=n_independent,
                price_coverage=f"{len(event_instruments)} instruments studied",
                score_status=score_status,
                report_href=report_name,
            )
        )

    index_path = write_index(index_rows, out / INDEX_NAME, pipeline_run_id=run_id)
    return ReportBuildResult(
        pipeline_run_id=run_id,
        out_dir=out,
        events=tuple(artifacts),
        index_name=index_path.name,
        analog_stats_rows_written=stats_written,
        exposure_files=tuple(f.path.name for f in curated_files),
    )


def build_scores_for(event: LedgerEvent, results, *, analog_ids, edge_file: CuratedExposureFile | None):
    """Severity + both confidences for one event.

    Every input is derived from stored data: independent source domains and
    source-type diversity (corroboration) from source_urls, time precision from
    the curation fields, path strength from the event's validated edges.
    Missing input -> insufficient_data, never a default.
    """
    from tremor.report.render import build_score_summaries

    return build_score_summaries(
        results,
        analog_sample_size=len(analog_ids),
        source_count=event.independent_source_count,
        corroboration=event.corroboration,
        time_precision_score=event.time_precision_score,
        path_strength=edge_file.min_evidence_strength if edge_file is not None else None,
        analog_support=None,
    )


__all__ = [
    "DEFAULT_PRICE_CSV",
    "INDEX_NAME",
    "REPORT_SOURCES",
    "EventReportArtifact",
    "ReportBuildError",
    "ReportBuildResult",
    "build_reports",
    "build_scores_for",
]
