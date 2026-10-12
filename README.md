# Tremor

Event-driven geopolitical risk analytics for **maritime chokepoint disruptions**
(Strait of Hormuz, Bab el-Mandeb, Suez). One event type. ~20 instruments.

For a confirmed event Tremor shows:
1. which instruments are exposed, via explicit evidence-backed paths;
2. how past analogous events moved those instruments, with sample sizes and intervals;
3. two separate scores: `event_confidence` and `exposure_confidence`.

Tremor publishes **impersonal, non-advisory research only**. There are no action,
recommendation, target price, position size, or expected-direction fields anywhere —
enforced by a CI test, not by convention.

## The rules this codebase is built around

| # | Rule | Where it lives |
|---|------|----------------|
| 1 | Append-only; corrections are new rows with `supersedes_id` | `db/append.py`, `test_append_only.py` |
| 2 | Bitemporal: `valid_from`/`valid_to` + `known_at` | `db/bitemporal.py`, `test_append_only.py` |
| 3 | `source_ids` + `pipeline_run_id` + `license_class`; derived inherits the most restrictive; publish refuses non-`commercial_ok`; academic firewall | `db/license.py`, `test_license_inheritance.py`, `test_publish_gate.py`, `test_firewall_isolation.py` |
| 4 | Deterministic versioned scores; two confidences kept separate; severity is ordinal 1-5 | `schemas/score.py` |
| 5 | Look-ahead protection: the LLM extracts, code scores | `db/bitemporal.known_at`, `schemas/analog.py`, `CLAUDE.md` |
| 6 | No advisory fields in any output schema | `schemas/forbidden.py`, `test_schema_forbidden_fields.py` |
| 7 | `scope.yaml` gates everything; `CUT.md` records what is deliberately absent | `config/scope.py`, `CUT.md`, `test_scope_gate.py` |
| 8 | No portfolio inputs, no user state, no per-user outputs | `schemas/forbidden.py`, `scope.yaml` `refusals` |
| 9 | Every generated site page passes the advisory-text gate; price-derived chart pages are `research_only` and never appear in a shareable build | `report/render.py::gate_report_text`, `site/build.py`, `test_site_build.py`, `test_charts_site.py` |

**Curation rule — `first_reported_at`.** For every curated event, `first_reported_at`
is the earliest published timestamp among `source_urls`: a press article's JSON-LD
`datePublished`, or the primary source (UKMTO, CENTCOM, Houthi statement, IRNA) when
it published first. Never guessed, never `dateModified`. Written contract:
`ledger_seed/curation_vessel_attack_vessel_seizure.yaml` and `CLAUDE.md`.

## Stack

Python 3.12 · uv · DuckDB over Parquet (Parquet is the system of record, DuckDB is a
rebuildable catalog) · Pydantic · Jinja for static HTML. No backend, no frameworks
in the browser: chart pages are static HTML + vanilla SVG rendered client-side from
data embedded at build time. FastAPI is later, not now.

The exposure graph sits behind `GraphPort`; `networkx` first, Kùzu later. It is a
projection, never the system of record.

## Layout

```
config/        scope.yaml (the gate), scoring params
migrations/    DuckDB DDL
src/tremor/    config, db, schemas, ledger, prices, study, graph, analog,
               scoring, report, exposure, site, charts
tests/         pytest, including the CI-enforced rule tests
data/curated/  Parquet — the system of record; prices.csv for the chart feed
data/derived/  DuckDB catalog — disposable
data/FIREWALL/ academic data (Bloomberg/WRDS) — never read by published code
site/          generated static site — build output, gitignored
CUT.md         deliberately not built
```

## Usage

```powershell
uv sync --group dev
uv run tremor scope validate     # validate the allowlist
uv run tremor db init            # apply migrations (idempotent)
uv run tremor db tables
uv run tremor license check research_only commercial_ok
uv run tremor publish dry-run    # watch the gate refuse research_only rows
uv run tremor ledger show        # list verified ledger events
uv run tremor prices fetch       # daily bars -> data/curated/prices.csv (research_only)
uv run tremor site build         # render the static site into site/ (chart pages included)
uv run tremor site build --shareable  # refuses if any source is not commercial_ok
uv run pytest
```

## Chart tools

`site build` renders five chart pages plus the site hub, all reading the same
curated daily price feed (`data/curated/prices.csv`). Charts are interactive,
framework-free SVG; the formula evaluator runs in the browser but is pinned to a
Python reference implementation by a node parity harness
(`tests/test_charts_js_parity.py`).

| Page | Tool | What it does |
|------|------|--------------|
| `charts.html` | hub | links the four tools, states the data/ license situation |
| `gp.html` | GP — Graph Price | closing-price line + volume bars; optional SMA/EMA overlays and a Bollinger band |
| `comp.html` | COMP — Comparative Return | rebases each selected series to 100 and overlays them; legend shows window change |
| `g.html` | G — Custom Chart Builder | free-form formulas evaluated per bar, drawn as overlays or in a lower pane |
| `gpo.html` | GPO — Bar Chart Price | daily OHLC candles or bars, with a volume pane |

**Formula language** (G builder): fields `open`, `high`, `low`, `close`, `volume`;
functions `SMA`, `EMA`, `RSI`, `STDDEV`, `BB_UPPER`, `BB_LOWER`, `ABS`, `LOG`,
`SQRT`, `MIN`, `MAX`; arithmetic `+ - * / ^`, unary minus, parentheses. Window sizes
must be integer literals. Missing bars stay empty (never zero), rolling functions
return empty until a full clean window, and division by zero yields an empty result —
in both the Python reference and the JS port.

**License and text gates apply to the site like everywhere else.** The price feed is
`research_only`, so chart pages inherit that class, disclose
`prices=research_only` in the footer, and are emitted **only** by a non-shareable
`site build`. A `--shareable` build fails entirely if any source is not
`commercial_ok` and deletes any stale chart pages/assets left by an earlier
research build. Every page's visible text passes `gate_report_text`; because page
scans strip scripts, the JS string literals and the embedded `window.TREMOR_CONFIG`
JSON are gated separately in Python at build time.

## Milestones

M1 repo skeleton · M2 ledger + prices + event study · M3 release-ready static site
(hub, dashboard, exposure/analog/score sections) + interactive chart tools
(GP/COMP/G/GPO), license/text-gated builds, and the v2 pipeline modules
(graph → analog matching → scoring → report → exposure evidence).