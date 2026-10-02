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
