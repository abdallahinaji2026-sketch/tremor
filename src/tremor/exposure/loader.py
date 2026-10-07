"""Load curated exposure edges from YAML into GraphPort (V2 item 4).

The YAML files under `data/exposure/` are the system of record; the graph is a
derived projection of them. Validation runs BEFORE anything is loaded: a row
that fails `validate_exposure_edge_rows` (evidence missing or unresolvable,
more than 3 hops, wrong event id, broken evidence note) refuses the whole file,
so a bad edge never reaches a report.

Only actually-fetched sources live in these files. `evidence_ref` points at an
evidence note carrying the source url, publication date, license and a
paraphrased claim — never a URL remembered rather than fetched.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

import yaml

from tremor.graph import GraphPort, NetworkxGraphBackend
from tremor.schemas.common import LicenseClass, most_restrictive
from tremor.schemas.exposure import ExposureEdge, validate_exposure_edge_rows

REPO_ROOT = Path(__file__).resolve().parents[3]
EXPOSURE_DIR = REPO_ROOT / "data" / "exposure"

#: Edge files loaded by default: one curated file per event that has exposure edges.
DEFAULT_EDGE_FILES: tuple[Path, ...] = (
    EXPOSURE_DIR / "edges_red_sea_carrier_suspension_2023_12.yaml",
)


class ExposureLoadError(RuntimeError):
    """A curated edge file failed validation, so nothing was loaded."""


@dataclass(frozen=True, slots=True)
class CuratedExposureFile:
    """One validated edge file: the event it belongs to, its edges, its license."""

    path: Path
    event_id: str
    edges: tuple[ExposureEdge, ...]
    license_class: LicenseClass

    @property
    def min_evidence_strength(self) -> float | None:
        """The weakest link on the event's curated paths, or None with no edges."""
        if not self.edges:
            return None
        return min(e.evidence_strength for e in self.edges)


def _validation_rows(rows: list[dict], *, base_dir: Path) -> list[dict]:
    """Resolve relative `evidence_ref` values for VALIDATION only.

    Evidence refs are written relative to the repo root; the validator checks
    them against the current working directory. Resolution never rewrites the
    stored row — the edge keeps the ref exactly as curated.
    """
    out: list[dict] = []
    for row in rows:
        ref = str(row.get("evidence_ref", ""))
        if ref and not Path(ref).exists() and (base_dir / ref).exists():
            row = {**row, "evidence_ref": str(base_dir / ref)}
        out.append(row)
    return out


def load_exposure_file(path: Path | str, *, base_dir: Path | None = None) -> CuratedExposureFile:
    """Read, validate and parse one edge file. Raises ExposureLoadError on any failure."""
    path = Path(path)
    if not path.exists():
        raise ExposureLoadError(f"edge file not found: {path}")
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    rows = list(raw.get("rows") or [])
    if not rows:
        raise ExposureLoadError(f"{path}: no edge rows")

    event_ids = {str(row.get("event_id", "")) for row in rows}
    if len(event_ids) != 1 or "" in event_ids:
        raise ExposureLoadError(f"{path}: rows must all name one event id, got {sorted(event_ids)}")

    failures = validate_exposure_edge_rows(_validation_rows(rows, base_dir=base_dir or REPO_ROOT))
    if failures:
        raise ExposureLoadError(f"{path}: edge validation refused the file: {failures}")

    edges = tuple(ExposureEdge.model_validate({k: v for k, v in row.items() if k != "event_id"}) for row in rows)
    return CuratedExposureFile(
        path=path,
        event_id=event_ids.pop(),
        edges=edges,
        license_class=most_restrictive([e.license_class for e in edges]),
    )


def load_exposure_files(paths: Iterable[Path | str] | None = None) -> tuple[CuratedExposureFile, ...]:
    """Load every edge file. Missing DEFAULT files are skipped; explicit paths must exist."""
    if paths is None:
        candidates = [p for p in DEFAULT_EDGE_FILES if p.exists()]
    else:
        candidates = [Path(p) for p in paths]
    return tuple(load_exposure_file(p) for p in candidates)


def build_exposure_graph(files: Iterable[CuratedExposureFile] | None = None) -> GraphPort:
    """Project validated edges into a GraphPort. Empty graph when no files exist."""
    graph = NetworkxGraphBackend()
    for curated in (load_exposure_files() if files is None else files):
        graph.add_edges(list(curated.edges))
    return graph


__all__ = [
    "DEFAULT_EDGE_FILES",
    "EXPOSURE_DIR",
    "CuratedExposureFile",
    "ExposureLoadError",
    "build_exposure_graph",
    "load_exposure_file",
    "load_exposure_files",
]
