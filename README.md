# Tremor v1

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

## Stack

Python 3.12 · uv · DuckDB over Parquet (Parquet is the system of record, DuckDB is a
rebuildable catalog) · Pydantic · Jinja for static HTML reports. FastAPI is later, not now.

The exposure graph sits behind `GraphPort`; `networkx` first, Kùzu later. It is a
projection, never the system of record.

## Layout

```
config/        scope.yaml (the gate), scoring params
migrations/    DuckDB DDL
src/tremor/    config, db, schemas  (+ study, graph, analog, scoring, report in M2+)
tests/         pytest, including the CI-enforced rule tests
data/curated/  Parquet — the system of record
data/derived/  DuckDB catalog — disposable
data/FIREWALL/ academic data (Bloomberg/WRDS) — never read by published code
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
uv run pytest
```

## Milestones

M1 repo skeleton (current) → M2 ledger + prices + event study → M3 exposure graph →
M4 analog matching → M5 scoring v0 + evaluation → M6 static HTML report.
