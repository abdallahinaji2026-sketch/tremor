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

## Subtypes removed from the allowlist (M2 review)
The scope shipped with eight subtypes; two were cut for the same reason — **too few
events per subtype to support a useful analog group or a stable score**:
- `vessel_sabotage` — folded into `vessel_attack`; "sabotage" vs "attack" was an
  editorial distinction we could not source consistently, and splitting it left n=1.
- `convoy_route_closure` — folded into `carrier_route_suspension`; only the Red Sea
  carrier suspensions populate it, which is a campaign, not a subtype.

The remaining six are: `vessel_attack`, `vessel_seizure`, `blockage_accident`,
`closure_threat_official`, `military_strike_near_route`, `carrier_route_suspension`.
`mining_threat` and `gps_interference` were also dropped: no ledger event yet uses
them, and an allowlist entry with zero members is a promise we cannot keep.

## Future-dated facts (scheduled events) are NOT supported
The bitemporal invariant is `known_at >= valid_from`: a fact cannot be known before
it is true. That rule is what makes the look-ahead guard sound, and it is
non-negotiable. Its consequence is that **Tremor cannot represent a scheduled,
future-dated fact** — an announced closure effective next month, a planned strike
window, a declared no-fly zone starting later.

Workarounds we rejected: faking `valid_from` at announcement time (destroys world
time), back-dating `known_at` (falsifies provenance), or a second "scheduled" table
that bypasses the invariant (a hole in the look-ahead guard). If scheduled events
ever matter, the invariant needs revisiting as an explicit, documented decision —
not a quiet exception in one loader.

## Temporarily out (may be revisited)
- Non-maritime geopolitical event types.
- Equity single names beyond the listed tanker/dry-bulk names.
- Intraday or pre-market reactions.
- Real-time GDELT alerting.
