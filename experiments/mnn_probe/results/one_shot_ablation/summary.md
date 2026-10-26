# MNN-LLM extraction probe — measured results

Generated: `2026-10-26T22:49:41Z`
Run id: `mnn-20261026T223756Z`
Items: **14**; runs per item: **3**; total runs: **42**

## Environment

| field | value |
|---|---|
| OS | Windows-11-10.0.26300-SP0 |
| CPU | 13th Gen Intel(R) Core(TM) i7-13620H |
| CPU cores | 10 physical / 16 logical |
| RAM | 15.71 GB |
| GPU | NVIDIA GeForce RTX 2050, 4096 MiB |
| Python | 3.12.15 |
| MNN | 3.6.1 |
| Model | c880456f5ae3d591fd8fc6c32a742cc6ace500cb |
| Backend | cpu |
| Threads | 8 |
| Sampler | greedy |
| Load seconds | 6.436 |

## Validity

| metric | rate | successes | failures |
|---|---|---|---|
| JSON object parsed | 100.0% | 42 | 0 |
| Schema valid | 28.6% | 12 | 30 |
| Relaxed schema: chokepoint aliases + ISO date normalized (secondary) | 57.1% | 24 | 18 |
| Run error free | 100.0% | 42 | 0 |

## Schema error breakdown

| error (value omitted) | occurrences |
|---|---|
| out_of_enum:chokepoint | 24 |
| not_number:severity | 15 |
| not_number:confidence | 15 |

## Field accuracy

| field | all runs | JSON-valid only | schema-valid only |
|---|---|---|---|
| event_type | 57.1% | 57.1% | 100.0% |
| vessel_name | 85.7% | 85.7% | 100.0% |
| chokepoint | 28.6% | 28.6% | 100.0% |
| chokepoint (alias-normalized) | 71.4% | 71.4% | 100.0% |
| actor_type | 14.3% | 14.3% | 0.0% |
| date_mentioned (exact) | 0.0% | 0.0% | 0.0% |
| date_mentioned (±1 day) | 0.0% | 0.0% | 0.0% |

Date status counts: `not_stated`=3, `wrong`=39

## Date discipline

| metric | runs |
|---|---|
| parsed runs | 42 |
| emitted a non-null date | 39 |
| emitted null (abstained) | 3 |
| non-null in strict YYYY-MM-DD | 15 |
| non-null but not YYYY-MM-DD | 24 |

## Consistency across runs

| field | stable items | eligible items | rate |
|---|---|---|---|
| event_type | 14 | 14 | 100.0% |
| vessel | 14 | 14 | 100.0% |
| chokepoint | 14 | 14 | 100.0% |
| actor | 14 | 14 | 100.0% |
| all_core_fields | 4 | 4 | 100.0% |

## Latency and memory (per run)

| metric | n | median | p10 | p90 | mean |
|---|---|---|---|---|---|
| wall ms | 42 | 15207.57 | 13766.002 | 16819.329 | 15201.6433 |
| prefill/TTFT ms | 42 | 6819.005 | 6119.787 | 7342.226 | 6729.865 |
| decode ms | 42 | 8303.22 | 6747.16 | 9576.786 | 8387.1724 |
| generated tokens/s | 42 | 9.215 | 8.647 | 10.627 | 9.529 |
| peak working set MB | 42 | 510.5 | 510.5 | 510.5 | 510.5 |
| prompt tokens | 42 | 373.5 | 370.0 | 376.0 | 373.2143 |
| generated tokens | 42 | 83.0 | 69.0 | 88.0 | 79.5714 |

## Severity and confidence (unvalidated; no gold labels)

| field | n | mean | median | min | max | sd |
|---|---|---|---|---|---|---|
| severity | 27 | 0.9 | 0.9 | 0.9 | 0.9 | 0.0 |
| confidence | 27 | 0.9 | 0.9 | 0.9 | 0.9 | 0.0 |

Spearman(confidence, core fields correct) = None; Spearman(confidence, core + exact date) = None.

Mean confidence by number of correct core fields:

| core fields correct | n | mean confidence | median confidence |
|---|---|---|---|
| 0 | 0 | None | None |
| 1 | 3 | 0.9 | 0.9 |
| 2 | 9 | 0.9 | 0.9 |
| 3 | 15 | 0.9 | 0.9 |
| 4 | 0 | None | None |

## Per-item results

| item | gold type | pred type (mode) | pred vessel (mode) | pred chokepoint (mode) | pred actor (mode) | run1 core/4 |
|---|---|---|---|---|---|---|
| galaxy_leader_seizure_2023 | vessel_seizure | vessel_seizure | galaxy leader | houthi_forces | unknown | 2 |
| rubymar_attack_2024 | vessel_attack | unknown | rubymar | babe_el_mandeb | unknown | 1 |
| tutor_attack_2024 | vessel_attack | unknown | tutor | red_sea | unknown | 1 |
| sounion_attack_2024 | vessel_attack | unknown | sounion | red_sea | unknown | 1 |
| magic_seas_attack_2025 | vessel_attack | unknown | — | unknown | unknown | 0 |
| eternity_c_attack_2025 | vessel_attack | unknown | eternity c | red_sea | unknown | 1 |
| advantage_sweet_seizure_2023 | vessel_seizure | vessel_seizure | advantage sweet | gulf_of_oman | unknown | 2 |
| niovi_seizure_2023 | vessel_seizure | vessel_seizure | niovi | hormuz | unknown | 3 |
| st_nikolas_seizure_2024 | vessel_seizure | vessel_seizure | st nikolas | gulf_of_oman | unknown | 2 |
| msc_aries_seizure_2024 | vessel_seizure | vessel_seizure | msc aries | hormuz | unknown | 3 |
| talara_seizure_2025 | vessel_seizure | vessel_seizure | talara | hormuz | unknown | 3 |
| fujairah_sabotage_2019 | vessel_attack | unknown | fujairah | unknown | unknown | 1 |
| gulf_of_oman_attacks_2019 | vessel_attack | vessel_attack | front altair, kokuka courageous | gulf_of_oman | unknown | 3 |
| stena_impero_seizure_2019 | vessel_seizure | vessel_seizure | stena impero | hormuz | unknown | 3 |

## Advisory-language screen

Runs with at least one flagged word: **0**

## Cloud baseline

Not run: no ANTHROPIC_API_KEY/CLAUDE_API_KEY in the environment, and no tremor_mvp.py at the repository root, src/, scripts/, or experiments/. No cloud extraction path exists in this revision, so there is no baseline to reuse.

## Worst failures

### `magic_seas_attack_2025` run 1 (wrong: event_type, vessel_name, chokepoint, actor_type, date; schema_valid=False; confidence=None)

```json
{
  "event_type": "unknown",
  "vessel_name": "unknown",
  "chokepoint": "unknown",
  "actor_type": "unknown",
  "date_mentioned": "2019-04-28T14:18:19Z",
  "severity": null,
  "confidence": null,
  "one_line_summary": "Magic Seas attacked by small craft off Yemen."
}
```

Raw response:

```text
{"event_type":"unknown","vessel_name":"unknown","chokepoint":"unknown","actor_type":"unknown","date_mentioned":"2019-04-28T14:18:19Z","severity":null,"confidence":null,"one_line_summary":"Magic Seas attacked by small craft off Yemen."}

```

### `magic_seas_attack_2025` run 2 (wrong: event_type, vessel_name, chokepoint, actor_type, date; schema_valid=False; confidence=None)

```json
{
  "event_type": "unknown",
  "vessel_name": "unknown",
  "chokepoint": "unknown",
  "actor_type": "unknown",
  "date_mentioned": "2019-04-28T14:18:19Z",
  "severity": null,
  "confidence": null,
  "one_line_summary": "Magic Seas attacked by small craft off Yemen."
}
```

Raw response:

```text
{"event_type":"unknown","vessel_name":"unknown","chokepoint":"unknown","actor_type":"unknown","date_mentioned":"2019-04-28T14:18:19Z","severity":null,"confidence":null,"one_line_summary":"Magic Seas attacked by small craft off Yemen."}

```

### `magic_seas_attack_2025` run 3 (wrong: event_type, vessel_name, chokepoint, actor_type, date; schema_valid=False; confidence=None)

```json
{
  "event_type": "unknown",
  "vessel_name": "unknown",
  "chokepoint": "unknown",
  "actor_type": "unknown",
  "date_mentioned": "2019-04-28T14:18:19Z",
  "severity": null,
  "confidence": null,
  "one_line_summary": "Magic Seas attacked by small craft off Yemen."
}
```

Raw response:

```text
{"event_type":"unknown","vessel_name":"unknown","chokepoint":"unknown","actor_type":"unknown","date_mentioned":"2019-04-28T14:18:19Z","severity":null,"confidence":null,"one_line_summary":"Magic Seas attacked by small craft off Yemen."}

```

### `tutor_attack_2024` run 1 (wrong: event_type, chokepoint, actor_type, date; schema_valid=False; confidence=0.9)

```json
{
  "event_type": "unknown",
  "vessel_name": "Tutor",
  "chokepoint": "red sea",
  "actor_type": "unknown",
  "date_mentioned": "2017-04-01",
  "severity": 0.9,
  "confidence": 0.9,
  "one_line_summary": "Tutor was attacked with an explosive boat in the Red Sea."
}
```

Raw response:

```text
{"event_type":"unknown","vessel_name":"Tutor","chokepoint":"red sea","actor_type":"unknown","date_mentioned":"2017-04-01","severity":0.9,"confidence":0.9,"one_line_summary":"Tutor was attacked with an explosive boat in the Red Sea."}

```

### `tutor_attack_2024` run 2 (wrong: event_type, chokepoint, actor_type, date; schema_valid=False; confidence=0.9)

```json
{
  "event_type": "unknown",
  "vessel_name": "Tutor",
  "chokepoint": "red sea",
  "actor_type": "unknown",
  "date_mentioned": "2017-04-01",
  "severity": 0.9,
  "confidence": 0.9,
  "one_line_summary": "Tutor was attacked with an explosive boat in the Red Sea."
}
```

Raw response:

```text
{"event_type":"unknown","vessel_name":"Tutor","chokepoint":"red sea","actor_type":"unknown","date_mentioned":"2017-04-01","severity":0.9,"confidence":0.9,"one_line_summary":"Tutor was attacked with an explosive boat in the Red Sea."}

```
