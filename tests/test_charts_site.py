"""Chart page build tests: asset emission, gates, config embedding, JS hygiene."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from tremor.report.render import gate_report_text
from tremor.site import build_site

OUT = Path("site")
ASSETS = OUT / "assets"
CHART_PAGES = ("charts.html", "gp.html", "comp.html", "g.html", "gpo.html")


@pytest.fixture(scope="module", autouse=True)
def _built() -> None:
    build_site(sources=(("ledger", "research_only"), ("prices", "research_only")))


def test_assets_emitted() -> None:
    for name in ("prices.js", "tremor_math.js", "tremor_charts.js"):
        assert (ASSETS / name).exists(), name


def test_prices_asset_is_script_assignable_json() -> None:
    js = (ASSETS / "prices.js").read_text(encoding="utf-8")
    assert js.startswith("window.TREMOR_PRICES = ")
    data = json.loads(js[len("window.TREMOR_PRICES = ") :].rstrip().rstrip(";"))
    assert data["license_class"] == "research_only"
    assert len(data["tickers"]) == 15


def test_chart_pages_include_data_and_scripts() -> None:
    # the hub page links to the tools but renders no chart itself
    for page in CHART_PAGES[1:]:
        html = (OUT / page).read_text(encoding="utf-8")
        assert "assets/prices.js" in html, page
        assert "assets/tremor_math.js" in html, page
        assert "assets/tremor_charts.js" in html, page
        assert 'window.TREMOR_CONFIG = ' in html, page


def test_hub_links_all_four_tools() -> None:
    html = (OUT / "charts.html").read_text(encoding="utf-8")
    for href in ("gp.html", "comp.html", "g.html", "gpo.html"):
        assert f'href="{href}"' in html


def test_builder_reference_and_examples_rendered() -> None:
    html = (OUT / "g.html").read_text(encoding="utf-8")
    assert "SMA(close, 20)" in html
    assert "BB_UPPER(close, 20, 2) - BB_LOWER(close, 20, 2)" in html
    assert "RSI(close, 14)" in html


def test_embedded_config_json_is_gated() -> None:
    html = (OUT / "g.html").read_text(encoding="utf-8")
    match = re.search(r"window\.TREMOR_CONFIG = (\{.*?\});</script>", html, re.DOTALL)
    assert match, "config JSON not found"
    gate_report_text(match.group(1))  # raises if any advisory term leaks


def test_config_matches_payload_default_ticker() -> None:
    html = (OUT / "gp.html").read_text(encoding="utf-8")
    match = re.search(r"window\.TREMOR_CONFIG = (\{.*?\});</script>", html, re.DOTALL)
    cfg = json.loads(match.group(1))
    assert cfg["license_class"] == "research_only"
    assert cfg["default_ticker"]
    assert cfg["source"].startswith("data/curated/prices.csv")


def test_js_string_literals_pass_gate() -> None:
    """Every user-visible string inside the shipped JS is non-advisory.

    The page-level gate strips <script> content, so this test gates the JS
    literals themselves: anything a chart can display passes the same scan.
    """
    for name in ("tremor_math.js", "tremor_charts.js"):
        literals = _string_literals(ASSETS / name)
        assert literals
        gate_report_text(" ".join(literals))


def _string_literals(path: Path) -> list[str]:
    """Extract JS string literals with a single-pass lexer.

    A plain regex treats a *closing* quote as an opening one and swallows the
    code in between, so it cannot verify literals reliably. A regex comment
    strip has the same class of bug (it mangles `http://` inside a string).
    The lexer below skips `//` and `/* */` comments only while outside a
    string, and honors escapes inside strings.
    """
    text = path.read_text(encoding="utf-8")
    out: list[str] = []
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c in "\"'":
            quote = c
            i += 1
            buf: list[str] = []
            while i < n:
                ch = text[i]
                if ch == "\\":
                    if i + 1 < n:
                        buf.append(text[i : i + 2])
                        i += 2
                        continue
                elif ch == quote:
                    i += 1
                    break
                buf.append(ch)
                i += 1
            out.append("".join(buf))
        elif c == "/" and text[i : i + 2] == "//":
            nl = text.find("\n", i)
            i = n if nl == -1 else nl + 1
        elif c == "/" and text[i : i + 2] == "/*":
            end = text.find("*/", i + 2)
            i = n if end == -1 else end + 2
        else:
            i += 1
    return out