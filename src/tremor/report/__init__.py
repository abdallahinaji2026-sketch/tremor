"""Static HTML report rendering (M6). Jinja2, no server, no user state."""

from tremor.report.index import INDEX_COLUMNS, IndexRow, render_index, write_index
from tremor.report.pipeline import (
    EventReportArtifact,
    ReportBuildError,
    ReportBuildResult,
    build_reports,
)
from tremor.report.render import (
    AnalogSummary,
    ExposureSummary,
    LimitsSummary,
    ReportInputs,
    ScoreSummary,
    build_score_summaries,
    gate_report_text,
    license_audit,
    render_event_report,
)

__all__ = [
    "INDEX_COLUMNS",
    "AnalogSummary",
    "EventReportArtifact",
    "ExposureSummary",
    "IndexRow",
    "LimitsSummary",
    "ReportBuildError",
    "ReportBuildResult",
    "ReportInputs",
    "ScoreSummary",
    "build_reports",
    "build_score_summaries",
    "gate_report_text",
    "license_audit",
    "render_event_report",
    "render_index",
    "write_index",
]
