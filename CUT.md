# CUT.md — deliberately not built

Each entry is a decision, not a backlog item. If you want one, say so explicitly and
we either add it to `config/scope.yaml` (in-scope) or keep it here (out).

## Out of the slice
- Any event type other than `chokepoint_disruption`. No elections, no monetary policy,
  no conflict events not tied to a listed chokepoint.
- Any chokepoint other than Hormuz, Bab el-Mandeb, Suez. Panama, Malacca, Bosphorus,
  Danish Straits, USCG-entered Great Lakes: not in scope.
- Instrument classes other than the ETFs/equities/FRED series listed in `scope.yaml`.
  No options, no FX pairs, no crypto, no credit spreads as standalone instruments.

## Deliberately out of the product
- Portfolio holdings, position sizing, cost basis, P&L, risk limits. Permanently.
- User accounts, watchlists, per-user state, per-user reports, email capture, auth.
- Any field expressing action, recommendation, target price, expected direction.
  Enforced by `tests/test_schema_forbidden_fields.py`, not by convention.
- Alerts, webhooks, push notifications, "you should do X" language of any kind.

## Not built in M1–M6 (later phases)
- GDELT 2.0 live mode. (Candidate events only; not ground truth. Design stub `src/tremor/ingest/` is empty on purpose.)
- GLiNER + Claude extraction pipeline. Contract written down in `CLAUDE.md`; no code.
- Compliance-gate classifier for license classes. M1 ships the inheritance rule + publish refusal instead.
- FastAPI service. Static Jinja HTML only.
- Hosting, auth, billing, monitoring, backfill jobs, schedulers.
- Intraday prices. Daily bars only.
- Multi-hop graph beyond 3 (M3) and Kùzu backend (M4+); `networkx` first behind `GraphPort`.
- Portfolio backtesting, P&L attribution, strategy evaluation. Permanently out.

## Temporarily out (may be revisited)
- Non-maritime geopolitical event types.
- Equity single names beyond the listed tanker/dry-bulk names.
- Intraday or pre-market reactions.
- Real-time GDELT alerting.
