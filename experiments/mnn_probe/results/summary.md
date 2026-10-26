# MNN-LLM extraction probe — measured results

Generated: `2026-10-26T23:06:11Z`
Run id: `mnn-20261026T225228Z`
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
| Load seconds | 5.374 |

## Validity

| metric | rate | successes | failures |
|---|---|---|---|
| JSON object parsed | 100.0% | 42 | 0 |
| Schema valid | 42.9% | 18 | 24 |
| Relaxed schema: chokepoint aliases + ISO date normalized (secondary) | 71.4% | 30 | 12 |
| Run error free | 100.0% | 42 | 0 |

## Schema error breakdown

| error (value omitted) | occurrences |
|---|---|
| out_of_enum:chokepoint | 18 |
| not_number:severity | 12 |
| not_number:confidence | 12 |

## Field accuracy

| field | all runs | JSON-valid only | schema-valid only |
|---|---|---|---|
| event_type | 57.1% | 57.1% | 83.3% |
| vessel_name | 85.7% | 85.7% | 100.0% |
| chokepoint | 35.7% | 35.7% | 83.3% |
| chokepoint (alias-normalized) | 71.4% | 71.4% | 83.3% |
| actor_type | 78.6% | 78.6% | 100.0% |
| date_mentioned (exact) | 0.0% | 0.0% | 0.0% |
| date_mentioned (±1 day) | 0.0% | 0.0% | 0.0% |

Core 4-field correct distribution: `0/4`=3, `1/4`=9, `2/4`=3, `3/4`=15, `4/4`=12

Core + date 5-field correct distribution: `0/5`=3, `1/5`=9, `2/5`=3, `3/5`=15, `4/5`=12

Date status counts: `not_stated`=15, `wrong`=27

## Date discipline

| metric | runs |
|---|---|
| parsed runs | 42 |
| literal null | 9 |
| null-like string (e.g. "unknown") | 6 |
| concrete date | 27 |
| concrete date in strict YYYY-MM-DD | 12 |
| concrete date not in YYYY-MM-DD | 15 |

## Consistency across runs

| field | stable items | eligible items | rate |
|---|---|---|---|
| event_type | 14 | 14 | 100.0% |
| vessel | 14 | 14 | 100.0% |
| chokepoint | 14 | 14 | 100.0% |
| actor | 14 | 14 | 100.0% |
| all_core_fields | 6 | 6 | 100.0% |

## Latency and memory (per run)

| metric | n | median | p10 | p90 | mean |
|---|---|---|---|---|---|
| wall ms | 42 | 16798.875 | 13819.276 | 17961.286 | 16954.8188 |
| prefill/TTFT ms | 42 | 8022.04 | 7670.893 | 8506.875 | 8100.8612 |
| decode ms | 42 | 8729.22 | 5854.581 | 9619.786 | 8762.226 |
| generated tokens/s | 42 | 10.295 | 9.772 | 10.719 | 10.2036 |
| peak working set MB | 42 | 510.5 | 510.5 | 510.5 | 510.5 |
| prompt tokens | 42 | 471.5 | 468.0 | 474.0 | 471.2143 |
| generated tokens | 42 | 85.5 | 61.0 | 95.0 | 89.0714 |

Generation status: `LlmStatus.NORMAL_FINISHED`=39, `LlmStatus.MAX_TOKENS_FINISHED`=3

## Severity and confidence (unvalidated; no gold labels)

| field | n | mean | median | min | max | sd |
|---|---|---|---|---|---|---|
| severity | 30 | 0.84 | 0.9 | 0.6 | 0.9 | 0.12 |
| confidence | 30 | 0.889 | 0.9 | 0.8 | 0.99 | 0.0519 |

Spearman(confidence, core fields correct) = -0.2485; Spearman(confidence, core + exact date) = -0.2485.

Mean confidence by number of correct core fields:

| core fields correct | n | mean confidence | median confidence |
|---|---|---|---|
| 0 | 0 | None | None |
| 1 | 3 | 0.9 | 0.9 |
| 2 | 0 | None | None |
| 3 | 15 | 0.9 | 0.9 |
| 4 | 12 | 0.8725 | 0.85 |

## Per-item results

| item | gold type | pred type (mode) | pred vessel (mode) | pred chokepoint (mode) | pred actor (mode) | run1 core/4 |
|---|---|---|---|---|---|---|
| galaxy_leader_seizure_2023 | vessel_seizure | vessel_seizure | galaxy leader | unknown | non_state_actor_militia | 3 |
| rubymar_attack_2024 | vessel_attack | unknown | rubymar | bab_el_mandeb | non_state_actor_militia | 3 |
| tutor_attack_2024 | vessel_attack | unknown | tutor | unknown | non_state_actor_militia | 2 |
| sounion_attack_2024 | vessel_attack | closure_threat_official | sounion | red_sea | unknown | 1 |
| magic_seas_attack_2025 | vessel_attack | unknown | — | unknown | unknown | 0 |
| eternity_c_attack_2025 | vessel_attack | unknown | eternity c | red_sea | unknown | 1 |
| advantage_sweet_seizure_2023 | vessel_seizure | vessel_seizure | advantage sweet | gulf_of_oman | state_actor | 3 |
| niovi_seizure_2023 | vessel_seizure | vessel_seizure | niovi | hormuz | state_actor | 4 |
| st_nikolas_seizure_2024 | vessel_seizure | vessel_seizure | st nikolas | gulf_of_oman | state_actor | 3 |
| msc_aries_seizure_2024 | vessel_seizure | vessel_seizure | msc aries | hormuz | state_actor | 4 |
| talara_seizure_2025 | vessel_seizure | vessel_seizure | talara | hormuz | state_actor | 4 |
| fujairah_sabotage_2019 | vessel_attack | vessel_seizure | fujairah | fujairah | unknown | 1 |
| gulf_of_oman_attacks_2019 | vessel_attack | vessel_attack | front altair, kokuka courageous | gulf_of_oman | unknown | 3 |
| stena_impero_seizure_2019 | vessel_seizure | vessel_seizure | stena impero | hormuz | state_actor | 4 |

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
  "date_mentioned": "2021-04-01",
  "severity": null,
  "confidence": null,
  "one_line_summary": "Magic Seas attacked by small craft off Yemen."
}
```

Raw response:

```text
{"event_type":"unknown","vessel_name":"unknown","chokepoint":"unknown","actor_type":"unknown","date_mentioned":"2021-04-01","severity":null,"confidence":null,"one_line_summary":"Magic Seas attacked by small craft off Yemen."}

```

### `sounion_attack_2024` run 1 (wrong: event_type, chokepoint, actor_type, date; schema_valid=False; confidence=0.9)

```json
{
  "event_type": "closure_threat_official",
  "vessel_name": "Sounion",
  "chokepoint": "red sea",
  "actor_type": "unknown",
  "date_mentioned": "2017-08-01",
  "severity": 0.9,
  "confidence": 0.9,
  "one_line_summary": "Sounion attacked and set ablaze in the Red Sea."
}
```

Raw response:

```text
{"event_type":"closure_threat_official","vessel_name":"Sounion","chokepoint":"red sea","actor_type":"unknown","date_mentioned":"2017-08-01","severity":0.9,"confidence":0.9,"one_line_summary":"Sounion attacked and set ablaze in the Red Sea."}

```

### `eternity_c_attack_2025` run 1 (wrong: event_type, chokepoint, actor_type; schema_valid=False; confidence=None)

```json
{
  "event_type": "unknown",
  "vessel_name": "Eternity C",
  "chokepoint": "red_sea",
  "actor_type": "unknown",
  "date_mentioned": "unknown",
  "severity": null,
  "confidence": null,
  "one_line_summary": "Eternity C attacked in the Red Sea; crew killed."
}
```

Raw response:

```text
{"event_type":"unknown","vessel_name":"Eternity C","chokepoint":"red_sea","actor_type":"unknown","date_mentioned":"unknown","severity":null,"confidence":null,"one_line_summary":"Eternity C attacked in the Red Sea; crew killed."}

```

### `fujairah_sabotage_2019` run 1 (wrong: event_type, vessel_name, chokepoint; schema_valid=False; confidence=None)

```json
{
  "event_type": "vessel_seizure",
  "vessel_name": "Fujairah",
  "chokepoint": "fujairah",
  "actor_type": "unknown",
  "date_mentioned": "unknown",
  "severity": null,
  "confidence": null,
  "one_line_summary": "Four vessels sabotaged off Fujairah."
}
```

Raw response:

```text
{"event_type":"vessel_seizure","vessel_name":"Fujairah","chokepoint":"fujairah","actor_type":"unknown","date_mentioned":"unknown","severity":null,"confidence":null,"one_line_summary":"Four vessels sabotaged off Fujairah."}

```

### `tutor_attack_2024` run 1 (wrong: event_type, chokepoint; schema_valid=False; confidence=None)

```json
{
  "event_type": "unknown",
  "vessel_name": "Tutor",
  "chokepoint": "unknown",
  "actor_type": "non_state_actor_militia",
  "date_mentioned": null,
  "severity": null,
  "confidence": null,
  "one_line_summary": "Tutor attacked with an explosive boat in the Red Sea."
}
```

Raw response:

```text
{
  "event_type": "unknown",
  "vessel_name": "Tutor",
  "chokepoint": "unknown",
  "actor_type": "non_state_actor_militia",
  "date_mentioned": null,
  "severity": null,
  "confidence": null,
  "one_line_summary": "Tutor attacked with an explosive boat in the Red Sea."
}

```
