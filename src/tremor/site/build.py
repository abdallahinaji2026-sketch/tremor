"""Build the static site from the existing pipeline artifacts.

Rules enforced here:
- every page's text goes through `gate_report_text` (forbidden.py + advisory verbs);
- no page may carry price-derived sections derived from research_only sources;
- `shareable=True` refuses the whole build if any source is research_only.

Chart pages (GP / COMP / G / GPO) derive from the curated price feed, which is
`research_only` today. Under the license rules they are therefore rendered in
research builds ONLY (the default), disclosed as `prices=research_only`, and
never emitted by a `shareable` build. A `shareable` build also removes any
chart pages/assets left over from an earlier research build, so the output
folder can never quietly carry research_only chart content.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from tremor.charts import ChartDataError, load_chart_payload
from tremor.report.render import gate_report_text

TEMPLATE_DIR = Path(__file__).resolve().parent / "templates"
OUT_DIR = Path(__file__).resolve().parents[3] / "site"
ASSET_SRC = Path(__file__).resolve().parent / "assets"

#: static pages rendered for every build mode
STATIC_PAGES: tuple[tuple[str, str], ...] = (
    ("index.html.j2", "index.html"),
    ("about.html.j2", "about.html"),
    ("contact.html.j2", "contact.html"),
    ("faq.html.j2", "faq.html"),
    ("dashboard.html.j2", "dashboard.html"),
)

#: chart pages rendered only for research (non-shareable) builds
CHART_PAGES: tuple[tuple[str, str], ...] = (
    ("charts.html.j2", "charts.html"),
    ("gp.html.j2", "gp.html"),
    ("comp.html.j2", "comp.html"),
    ("g.html.j2", "g.html"),
    ("gpo.html.j2", "gpo.html"),
)

ASSET_NAMES: tuple[str, ...] = ("tremor_math.js", "tremor_charts.js")
ASSET_DST = OUT_DIR / "assets"


class SiteBuildError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class BuildResult:
    pages: tuple[str, ...]
    shareable: bool
    sources_license: tuple[tuple[str, str], ...]


def _env() -> Environment:
    return Environment(
        loader=FileSystemLoader(str(TEMPLATE_DIR)),
        undefined=StrictUndefined,
        autoescape=True,
        trim_blocks=True,
        lstrip_blocks=True,
    )


def _merge_license(
    sources: tuple[tuple[str, str], ...], entry: tuple[str, str]
) -> tuple[tuple[str, str], ...]:
    """Disclose a derived source exactly once, preserving caller order."""
    if any(s == entry[0] for s, _ in sources):
        return sources
    return tuple(sources) + (entry,)


def _chart_config(payload) -> dict:
    from tremor.charts import EXAMPLE_FORMULAS, FUNCTION_REFERENCE

    return {
        "examples": list(EXAMPLE_FORMULAS),
        "functions": [[sig, desc] for sig, desc in FUNCTION_REFERENCE],
        "default_ticker": payload.tickers[0],
        "license_class": payload.license_class.value,
        "source": payload.source,
    }


def _write_assets(payload) -> None:
    """Emit the shared chart assets: price payload + math/chart JavaScript."""
    ASSET_DST.mkdir(parents=True, exist_ok=True)
    (ASSET_DST / "prices.js").write_text(payload.to_js(), encoding="utf-8")
    for name in ASSET_NAMES:
        (ASSET_DST / name).write_text((ASSET_SRC / name).read_text(encoding="utf-8"), encoding="utf-8")


def _remove_chart_artifacts() -> None:
    """A shareable build must not leave research_only chart content behind."""
    for _tmpl, out_name in CHART_PAGES:
        (OUT_DIR / out_name).unlink(missing_ok=True)
    if ASSET_DST.exists():
        for name in list(ASSET_DST.iterdir()):
            name.unlink(missing_ok=True)
        ASSET_DST.rmdir()


def build_site(
    *,
    shareable: bool = False,
    sources: tuple[tuple[str, str], ...] = (),
    dashboard_data: dict | None = None,
) -> BuildResult:
    bad = [(s, c) for s, c in sources if shareable and c != "commercial_ok"]
    if bad:
        raise SiteBuildError(f"license gate: shareable site cannot cite non-commercial sources: {bad}")

    # Chart pages are price-derived; the price feed is research_only, so they
    # belong to research builds only and are dropped (and cleaned up) for
    # shareable builds.
    payload = None
    chart_ctx: dict | None = None
    chart_json = "{}"
    if not shareable:
        try:
            payload = load_chart_payload()
        except ChartDataError as exc:
            raise SiteBuildError(f"cannot build research chart pages: {exc}") from exc
        sources = _merge_license(sources, ("prices", payload.license_class.value))
        chart_ctx = _chart_config(payload)
        chart_json = json.dumps(chart_ctx, separators=(",", ":"), ensure_ascii=True)
        gate_report_text(chart_json)  # the config is embedded raw; gate it on its own
    else:
        _remove_chart_artifacts()

    env = _env()
    produced: list[str] = []
    pages = list(STATIC_PAGES)
    if chart_ctx:
        pages += list(CHART_PAGES)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for tmpl, out_name in pages:
        html = env.get_template(tmpl).render(
            sources=sources,
            shareable=shareable,
            dashboard=dashboard_data or {},
            chart=chart_ctx or {},
            chart_json=chart_json,
        )
        try:
            gate_report_text(html)
        except ValueError as exc:
            raise SiteBuildError(f"text gate failed on {out_name}: {exc}") from exc
        (OUT_DIR / out_name).write_text(html, encoding="utf-8")
        produced.append(out_name)

    if payload is not None:
        _write_assets(payload)

    return BuildResult(pages=tuple(produced), shareable=shareable, sources_license=sources)