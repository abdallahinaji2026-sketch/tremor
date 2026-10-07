"""data/derived/index.html: one row per event (V2 item 6).

A plain table — event, subtype, n_analogs, n_independent_analogs, price
coverage, score status, link to the report. It goes through the same report
text gate as every report: an advisory term anywhere fails the render.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from tremor.report.render import _env, gate_report_text

#: The index has exactly these columns, in this order.
INDEX_COLUMNS: tuple[str, ...] = (
    "event",
    "subtype",
    "n_analogs",
    "n_independent_analogs",
    "price_coverage",
    "score_status",
    "report",
)


@dataclass(frozen=True, slots=True)
class IndexRow:
    """One event's summary line. `report_href` is "" when no report was written."""

    event_id: str
    subtype: str
    n_analogs: int
    n_independent_analogs: int | None  # None == not recorded
    price_coverage: str
    score_status: str  # ok | partial | insufficient_data
    report_href: str = ""

    @property
    def n_independent_display(self) -> str:
        return "not recorded" if self.n_independent_analogs is None else str(self.n_independent_analogs)


def render_index(rows: Sequence[IndexRow], *, pipeline_run_id: str) -> str:
    """Render and gate the index page. Raises ValueError on any advisory term."""
    html = _env().get_template("index.html.j2").render(rows=rows, pipeline_run_id=pipeline_run_id)
    gate_report_text(html)
    return html


def write_index(rows: Sequence[IndexRow], path: Path | str, *, pipeline_run_id: str) -> Path:
    """Render, gate, then write. Nothing ungated ever reaches the filesystem."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_index(rows, pipeline_run_id=pipeline_run_id), encoding="utf-8")
    return path


__all__ = ["INDEX_COLUMNS", "IndexRow", "render_index", "write_index"]
