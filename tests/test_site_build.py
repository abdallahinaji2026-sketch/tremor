"""Static site build tests: text gate, license gate, page smoke build."""

from __future__ import annotations

from pathlib import Path

import pytest

from tremor.site import SiteBuildError, build_site

OUT = Path("site")
ALL_PAGES = ("index.html", "about.html", "contact.html", "faq.html", "dashboard.html")
CHART_PAGES = ("charts.html", "gp.html", "comp.html", "g.html", "gpo.html")


def _research_build():
    return build_site(sources=(("ledger", "research_only"), ("prices", "research_only")))


def test_site_builds_all_pages() -> None:
    result = _research_build()
    assert set(result.pages) == set(ALL_PAGES) | set(CHART_PAGES)


def test_shareable_build_refuses_research_only() -> None:
    with pytest.raises(SiteBuildError, match="license gate"):
        build_site(shareable=True, sources=(("prices", "research_only"),))


def test_shareable_build_emits_no_chart_pages() -> None:
    # all-commercial sources let the shareable build pass; chart pages must not
    # exist in the output, even if a research build wrote them earlier.
    _research_build()  # research build first, so stale chart content exists
    result = build_site(shareable=True, sources=(("ledger", "commercial_ok"),))
    assert set(result.pages) == set(ALL_PAGES)
    for page in CHART_PAGES:
        assert not (OUT / page).exists(), f"{page} leaked into a shareable build"
    assert not (OUT / "assets").exists(), "price assets leaked into a shareable build"


def test_each_page_passes_advisory_gate() -> None:
    from tremor.report.render import gate_report_text

    _research_build()  # rebuild so chart pages are present to be gated
    for page in OUT.glob("*.html"):
        gate_report_text(page.read_text(encoding="utf-8"))  # raises on any hit


def test_chart_pages_disclose_price_license() -> None:
    _research_build()
    html = (OUT / "gp.html").read_text(encoding="utf-8")
    assert "prices=research_only" in html