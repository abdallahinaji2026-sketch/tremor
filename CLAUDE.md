# LLM usage contract (binding)

Tremor calls an LLM for **extraction** and **drafting** only.

## The LLM may
- Parse a source document into structured features (actor, chokepoint, subtype, time precision).
- Draft narrative prose for a report.
- Propose candidate canonical entity names for matching.

## The LLM must never
- Emit `severity_v0`, `confidence_v0`, or any score. Scores come from deterministic code.
- Provide, infer, or comment on how markets reacted to an event. This is look-ahead leakage.
- Supply an instrument, exposure path, analog, or chokepoint not present in `config/scope.yaml`.
- Emit a field named action, recommendation, target price, position size, or expected direction.
  `tests/test_schema_forbidden_fields.py` fails CI if such a field appears anywhere in a schema.

Enforcement lives in code (`src/tremor/schemas/forbidden.py`), not in this file alone.

## Curation: `first_reported_at` is the earliest published timestamp among `source_urls`

For every curated event, `first_reported_at` is the **earliest published timestamp
among `source_urls`** (UTC ISO datetime). Rules that follow from it:

- For a press article the timestamp is the article's JSON-LD `datePublished`
  (the original publish time), never the page-displayed `dateModified`.
- When a primary source (UKMTO, CENTCOM, a Houthi statement, IRNA) published the
  event earlier than the press article, that source is added to `source_urls` and
  its timestamp wins.
- The value is never guessed. If no source has a known publish timestamp, the row
  does not enter the ledger (see the curation template's "not yet in the file"
  list).
- `occurred_at` (when the event happened) and `first_reported_at` (when it was
  first published) are separate, and `first_reported_at` may legitimately precede
  `occurred_at` by a few hours (clock skew between outlets) but not by days.

Ledger/schema enforcement lives in `src/tremor/ledger/models.py` and
`src/tremor/ledger/loader.py`; the curation template with the written rule is
`ledger_seed/curation_vessel_attack_vessel_seizure.yaml`.

## Analog eligibility: world time only, never `known_at`

One function decides this: `tremor.schemas.analog.check_analog_eligibility`.

A candidate is an analog of a target if and only if
`analog.first_reported_at < target.first_reported_at` (strictly).

`known_at` is **not** part of eligibility. The Curated Event Ledger is backfilled by
hand, so every row's `known_at` sits at ingest time; ranking on it would collapse the
entire history to a single ingestion instant and return either zero analogs or the
whole ledger. `known_at` is kept for provenance and bitemporal replay only.

The look-ahead guard that *does* apply is in world time, and it lives in
`tremor.db.bitemporal.known_at` for market data — where late knowledge is real
(a price bar from 2019 is genuinely learned in 2026, and a study anchored at the
event must not see a revised series).
