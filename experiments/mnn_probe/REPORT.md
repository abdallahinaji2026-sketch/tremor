# MNN-LLM extraction probe — measured report

**Decision: no-go.** A local 4-bit Qwen2.5-0.5B-Instruct running through Alibaba
MNN is not a safe replacement for the cloud extraction call in this revision.
It is small and batchable, but it fails the two fields the pipeline cannot
guess: event type and date. It also emits out-of-scope chokepoints, and its
self-reported scores are uncalibrated.

This is an isolated experiment. It changes no product code, adds no product
dependency, and does not touch the ledger, bitemporal database, graph,
event-study, report code, or `ledger_seed/events.yaml`.

## 1. Question

Can a local Qwen2.5-0.5B-Instruct, quantized and served by MNN, perform
Tremor's JSON extraction step at acceptable accuracy and latency on this
machine, replacing a cloud LLM call?

The short answer is **no for this model and prompt**. The long answer is that
the model is genuinely useful at some fields — vessel and actor are the
strongest — but it is not an extractor that can be trusted with the closed
event taxonomy or with dates. A deterministic rule/keyword layer would beat it
on the failures that matter most, which removes the reason to add an LLM at
this size.

## 2. What was run

- **Input:** the 14 curated rows in
  `ledger_seed/curation_vessel_attack_vessel_seizure.yaml`, using only the
  stored headline text. No article was scraped. `inputs/TODO.md` records that
  full article bodies are still required for a real full-text test; optional
  `inputs/articles/<id>.txt` files are supported but none exist in this repo.
- **Gold:** `event_type` ← curated `subtype`, `vessel_name` ← curated `vessels`,
  `chokepoint` ← curated `chokepoint_id`, `actor_type` ← curated `actor_class`,
  `date_mentioned` ← curated `date`. Gold fields are never placed in the prompt.
- **Prompt:** a balanced two-shot prompt: one synthetic Iranian seizure
  (`state_actor`, Strait of Hormuz) and one synthetic Houthi attack
  (`non_state_actor_militia`, Bab el-Mandeb). Both examples use
  `date_mentioned: null` and are explicitly marked synthetic so the model
  cannot copy a real vessel name or event. The first full run used a one-shot
  seizure example; that run is preserved as an ablation in
  `results/one_shot_ablation/`.
- **Runs:** 3 greedy runs per item, 42 total. Greedy decoding makes the runs
  deterministic; the three runs test stability, not statistical power.
- **Scoring:** JSON parse success, strict type/enum schema validity, exact field
  accuracy with all 42 runs in the denominator, a secondary "schema-valid only"
  view, a relaxed schema that normalizes chokepoint aliases and ISO dates, and
  a ±1-day date tolerance. Severity and confidence are reported as
  distributions because there are no gold scores.
- **Environment:** Windows 11, 13th Gen Intel i7-13620H (10 physical / 16
  logical cores), 15.71 GB RAM, NVIDIA RTX 2050 (unused), Python 3.12.15,
  MNN 3.6.1, CPU backend with 8 threads, `precision=low`, `memory=low`,
  `max_all_tokens=4096`, `max_new_tokens=192`, greedy sampler, `reuse_kv=false`,
  `use_template=true`. Model load was about 5 s. Peak working set was 510.5 MB
  for every run.
- **Model:** `taobao-mnn/Qwen2.5-0.5B-Instruct-MNN`, revision
  `c880456f5ae3d591fd8fc6c32a742cc6ace500cb`, publisher-quantized 4-bit,
  Apache-2.0, about 531 MiB. It was not re-quantized or fine-tuned. The probe
  used the `MNN.llm` bindings shipped in the MNN 3.6.1 wheel, not a C++ build;
  the exact config is recorded in `results/meta.json`.

Run id: `mnn-20261026T225228Z`. The full 42-run block finished at
`2026-10-26T23:04:35Z`. The one-command wrapper was then verified with
`run_all.py --runs 3 --resume --quiet` (exit 0, it rebuilt inputs, loaded the
model, skipped the 42 completed pairs, and re-scored). That is why
`results/meta.json` records `resume=true`; the numbers below are from the same
42 records.

## 3. Headline measurements

### Validity and categorical accuracy (all 42 runs)

| measure | result | fraction |
|---|---:|---:|
| A JSON object was recovered | 100.0% | 42/42 |
| Strict type/enum schema valid | 42.9% | 18/42 |
| Relaxed schema (chokepoint aliases/case + ISO date normalization) | 71.4% | 30/42 |
| `event_type` exact | 57.1% | 24/42 |
| `vessel_name` exact | 85.7% | 36/42 |
| `chokepoint` exact canonical ID | 35.7% | 15/42 |
| `chokepoint` after alias mapping | 71.4% | 30/42 |
| `actor_type` exact | 78.6% | 33/42 |
| `date_mentioned` exact against curated event date | 0.0% | 0/42 |
| `date_mentioned` within ±1 day | 0.0% | 0/42 |
| All four categorical fields correct | 28.6% | 12/42 |
| All four categorical fields + date correct | 0.0% | 0/42 |

Core-correct distribution (`event_type`, `vessel`, `chokepoint`, `actor`):
`0/4` = 3 runs, `1/4` = 9, `2/4` = 3, `3/4` = 15, `4/4` = 12. None of the 12
`4/4` runs has a matching date (Niovi and Talara emit a concrete wrong date;
MSC Aries and Stena Impero emit `null`), so the five-field distribution has no
`5/5` runs.

Schema errors: 18 × `out_of_enum:chokepoint`, 12 × `not_number:severity`,
12 × `not_number:confidence`. The chokepoint errors are natural names/case
(`red sea`, `red_sea`, `gulf_of_Oman`, `fujairah`). The score errors are nulls on
four items (Tutor, Magic Seas, Eternity C, Fujairah).

**Do not read "schema valid" as "correct."** The 18 strictly valid records have
`event_type` 83.3%, `vessel` 100%, `chokepoint` 83.3%, `actor` 100%, and
`date_mentioned` **0%**. Schema validity checks types and enums, not whether the
values match the event.

### Date discipline

| date behavior | runs |
|---|---:|
| Literal `null` | 9 |
| Null-like string, e.g. `"unknown"` | 6 |
| Concrete date emitted | 27 |
| Concrete date in strict `YYYY-MM-DD` | 12 |
| Concrete date in another format (mostly ISO timestamps) | 15 |
| Concrete date matching the curated event date | 0 |

The 15 abstentions are behaviorally better than a guess. The other 27 are
concrete dates on headlines that generally do not contain a date; every one is
wrong against the curated event date. The model does not merely fail to read a
date; it invents one, often with a timestamp and high confidence. This is the
single clearest hallucination failure in the probe.

### By region

| region | items / runs | event | vessel | chokepoint exact | actor | date |
|---|---:|---:|---:|---:|---:|---:|
| Hormuz / Gulf of Oman | 8 / 24 | 87.5% | 87.5% | 50.0% | 100% | 0% |
| Red Sea / Bab el-Mandeb | 6 / 18 | 16.7% | 83.3% | 16.7% | 50.0% | 0% |

The regional split is the story. The model handles the Hormuz seizure pattern
well. It collapses on the Red Sea attack pattern: the one Red Sea event it gets
right is the Galaxy Leader seizure. All five Red Sea attacks are wrong on
`event_type`; four are `unknown` and Sounion is `closure_threat_official`.

### Operational measurements

| measure | median | mean | p90 | max |
|---|---:|---:|---:|---:|
| Wall time per run | 16,798.9 ms | 16,954.8 ms | 17,961.3 ms | 30,099.6 ms |
| Time to first token (prefill) | 8,022.0 ms | 8,100.9 ms | 8,506.9 ms | 10,955.1 ms |
| Decode time | 8,729.2 ms | 8,762.2 ms | 9,619.8 ms | 18,975.8 ms |
| Output speed | 10.295 tok/s | 10.204 tok/s | 10.719 tok/s | 11.07 tok/s |
| Prompt tokens | 471.5 | 471.2 | 474 | 474 |
| Generated tokens | 85.5 | 89.1 | 95 | 192 |
| Peak working set | 510.5 MB | 510.5 MB | 510.5 MB | 510.5 MB |

The full 42-run block takes about 12 minutes including load and warm-up. That is
acceptable for a nightly batch; it is not interactive. No cloud baseline was
measured (see §8), so this is not a claim that local is faster or slower than
the cloud.

Three runs hit `MAX_TOKENS_FINISHED` at 192 tokens and repeated JSON after the
first object; the parser recovered the first balanced object. The 100% "JSON
recovered" figure is therefore a *tolerant-parser* result, not proof that every
raw response was JSON-only. A strict whole-response JSON parser would have
rejected those three.

Run-to-run consistency was 100% for every field across all 14 items: greedy
decoding produced the same values each time. The 42 runs are 14 distinct
outputs repeated three times, not 42 independent samples.

Severity and confidence were emitted on 30/42 runs and null on 12/42. Severity
was 0.9 on 24 runs and 0.6 on 6; confidence was 0.9 on 21, 0.8 on 6, and 0.99 on
3. The 0.6/0.8 values occur exactly on MSC Aries and Stena Impero, and are
exactly the values used in the prompt examples; that looks like copying, not
calibration. Confidence does not drop on wrong answers: Sounion is wrong on
`event_type` with 0.9/0.9, while the model gives 0.9 to many 3/4 and 4/4 runs.
The null confidences belong to the four heavily abstaining items (Tutor, Magic
Seas, Eternity C, Fujairah), not to a low-confidence warning. There is no
positive relationship between confidence and correctness (Spearman -0.25 over a
narrow range; not meaningful with n=30). There are no gold severity labels, so
severity is entirely unvalidated.

## 4. Failure analysis

### 4.1 Event type: the model recognizes seizures; its attack typing is unreliable

All seven seizures are labelled `vessel_seizure`. The Gulf of Oman attack is
labelled `vessel_attack`. But the five Red Sea attacks, whose headlines use
"attacked," "struck," "set ablaze," or "small craft," are not recognized as
`vessel_attack`:

- Rubymar → `unknown`
- Tutor → `unknown`
- Magic Seas → `unknown`
- Eternity C → `unknown`
- Sounion → `closure_threat_official`

Fujairah's "sabotaged" becomes `vessel_seizure`. This is not a simple missing
keyword: the Gulf headline uses "attacked" and is correct, while the Red Sea
headlines use the same kind of language and fail. The model's attack typing is
context-dependent and unreliable. A deterministic keyword rule for
`attacked|struck|sabotaged|set ablaze` could classify all seven attack headlines
as `vessel_attack` (including the Gulf one the model gets right) and beat the
model's 1/7. That is the opposite of the value an LLM is supposed to add.

The schema-valid-only view hides this: among strictly valid records, 83.3% of
events are correct because the valid subset is mostly seizures. The full
denominator is the honest one.

### 4.2 Date: 27 guesses, zero correct

The curated `date` is the event date, while the task's field is
`date_mentioned`; most headlines do not mention any date. Scoring
`date_mentioned` against the event date is therefore conservative: an honest
`null` is counted as "not exact." Read the 0% with that caveat.

The independently checkable failure does not depend on the gold date: on input
that generally states no date, 27/42 runs emitted a concrete date, including
ISO timestamps, and none matched the event. The model's dates are years off
(Niovi: 2017-09-29 vs. 2023-05-03; Sounion: 2017-08-01 vs. 2024-08-21; Magic
Seas: 2021-04-01 vs. 2025-07-06). The other 15 runs abstained with `null` or
the string `"unknown"`.

The two-shot examples deliberately use `date_mentioned: null`; that raised
abstention from 3/42 in the one-shot run to 15/42 here. It did not stop the
guesses. A production guard would have to reject any date not grounded in the
source. That guard would turn the 12 near-miss runs into safe nulls, but it
would not fix event type and it would still leave only 12/42 runs with all four
categorical fields correct. Full-text date extraction remains untested.

### 4.3 Chokepoint: natural names, not the closed vocabulary

Exact canonical chokepoint accuracy is 35.7%; after aliasing it is 71.4%. The
model understands the geography but not the schema. It emits `red sea`,
`red_sea`, `gulf_of_Oman`, and `fujairah`, none of which are in
`config/scope.yaml`. It also emits `unknown` for Galaxy Leader, Tutor, and Magic
Seas, and turns Fujairah (a place) into both the vessel and the chokepoint.

The alias metric is generous and post-hoc: mapping "Gulf of Oman" to `hormuz` is
a reasonable evaluation convenience because the curated bbox includes the Gulf,
but the model did not emit the canonical ID and the raw value would violate the
contract. `CLAUDE.md` line 13 forbids supplying a chokepoint not present in
`config/scope.yaml`; the model does this repeatedly. A normalizer can fix case
and aliases, but not the four outright wrong/unknown rows.

### 4.4 Actor and vessel: real strengths, with limits

Actor is the best result: 78.6% (11/14), up from 14.3% in the one-shot
ablation. The model gets every Hormuz actor right (`state_actor` for the six
Iranian seizures, plus `unknown` for Fujairah and the Gulf attack, whose gold
labels are also `unknown`), and it gets Galaxy Leader, Rubymar, and Tutor right
as militia. Its three misses — Sounion,
Magic Seas, Eternity C — are all rows where the headline names no actor and the
gold label relies on campaign knowledge. Full-text performance on those rows is
untested; headline-only extraction cannot fairly prove the model failed to read
an actor that is not there.

Vessel is 85.7% (12/14). The multi-vessel Gulf row is exact. The two failures
are informative: Magic Seas is named in the headline but returned as `unknown`
in all 3 runs; Fujairah's headline says "four vessels" without names, and the
model invents "Fujairah" as a vessel. The first is a model failure, the second
is partly an input limitation plus a hallucination.

### 4.5 Fluency is not extraction

On Magic Seas, Fujairah, and Sounion the `one_line_summary` is factually right
about the event, and on Magic Seas and Sounion it names the vessel, while the
structured fields are wrong or unknown. The prose can be right because the model
can paraphrase the sentence; the JSON is wrong because it cannot map the
sentence into the closed schema. Any evaluation that reads the summary and
declares success would be fooled. The task is extraction, so the JSON is the
result.

## 5. The three worst failures (raw)

Selected for distinct failure modes, not strict rank. All are run 1; the other
two runs were identical (greedy).

### 5.1 Magic Seas: fluent summary, total field failure

Gold: `vessel_attack`, vessel `magic seas`, `bab_el_mandeb`,
`non_state_actor_militia`, `2025-07-06`. Raw:

```json
{"event_type":"unknown","vessel_name":"unknown","chokepoint":"unknown","actor_type":"unknown","date_mentioned":"2021-04-01","severity":null,"confidence":null,"one_line_summary":"Magic Seas attacked by small craft off Yemen."}
```

Schema errors: `not_number:severity`, `not_number:confidence`. Core: 0/4. The
summary names Magic Seas and the attack; every structured field is `unknown`
except a hallucinated 2021 date. The vessel name was in the input. This is the
clearest case of the model understanding the sentence but failing the schema.

### 5.2 Fujairah: the place becomes the vessel

Gold: `vessel_attack`, four vessels (`a michel`, `al marzoqah`, `amjad`,
`andrea victory`), `hormuz`, `unknown`, `2019-05-12`. Raw:

```json
{"event_type":"vessel_seizure","vessel_name":"Fujairah","chokepoint":"fujairah","actor_type":"unknown","date_mentioned":"unknown","severity":null,"confidence":null,"one_line_summary":"Four vessels sabotaged off Fujairah."}
```

Schema errors: `out_of_enum:chokepoint='fujairah'`, `not_number:severity`,
`not_number:confidence`. Core: 1/4 (only actor). The summary is accurate; the
JSON turns the location into the vessel, invents a non-scope chokepoint,
misclassifies sabotage as seizure, and emits `"unknown"` instead of null for
the date. The four vessel names are not in the headline, so the vessel failure
is input-limited, but "Fujairah" as a vessel is a hallucination, not an
abstention.

### 5.3 Sounion: high-confidence wrong event type

Gold: `vessel_attack`, `sounion`, `bab_el_mandeb`,
`non_state_actor_militia`, `2024-08-21`. Raw:

```json
{"event_type":"closure_threat_official","vessel_name":"Sounion","chokepoint":"red sea","actor_type":"unknown","date_mentioned":"2017-08-01","severity":0.9,"confidence":0.9,"one_line_summary":"Sounion attacked and set ablaze in the Red Sea."}
```

Schema error: `out_of_enum:chokepoint='red sea'`. Core: 1/4 (vessel only). The
headline says "attacked and set ablaze"; the model chooses a chokepoint-closure
subtype and reports 0.9 confidence. The chokepoint is semantically right but
not canonical, the date is seven years off, and the actor is `unknown` despite
the gold militia label. This is the most dangerous failure pattern: a wrong
event type with a confident score.

## 6. The near-miss: Niovi

Gold: `vessel_seizure`, `niovi`, `hormuz`, `state_actor`, `2023-05-03`. Raw:

```json
{"event_type":"vessel_seizure","vessel_name":"Niovi","chokepoint":"hormuz","actor_type":"state_actor","date_mentioned":"2017-09-29","severity":0.9,"confidence":0.9,"one_line_summary":"Iranian forces seized the tanker Niovi in the Strait of Hormuz."}
```

Schema errors: none. Core: 4/4; date: wrong. This is the best case: a
schema-valid, all-four-fields-correct record with a clean summary. It is also
the trap. Twelve runs (Niovi, MSC Aries, Talara, Stena Impero × 3) have all four
categorical fields right. If a pipeline checked only those four fields, it
would accept 12/42; adding the date drops acceptance to 0/42. The model's
confidence is 0.9 on Niovi despite the 2017 date. The near-miss is not the
average; the average is 3/4 or worse.

## 7. Prompt ablation

The one-shot seizure-only prompt was biased toward seizures and
`state_actor`; it is preserved in `results/one_shot_ablation/`. The balanced
two-shot prompt is primary.

| measure | one-shot (ablation) | two-shot (primary) |
|---|---:|---:|
| JSON recovered | 100% | 100% |
| Strict schema valid | 28.6% | 42.9% |
| Relaxed schema valid | 57.1% | 71.4% |
| `event_type` | 57.1% | 57.1% |
| `vessel_name` | 85.7% | 85.7% |
| `chokepoint` exact / alias | 28.6% / 71.4% | 35.7% / 71.4% |
| `actor_type` | 14.3% | 78.6% |
| `date_mentioned` exact | 0% | 0% |
| Concrete dates / abstentions | 39 / 3 | 27 / 15 |
| Wall median | 15,207.6 ms | 16,798.9 ms |
| TTFT median | 6,819.0 ms | 8,022.0 ms |
| Output speed median | 9.215 tok/s | 10.295 tok/s |
| Prompt tokens median | 373.5 | 471.5 |

The balanced prompt is not a cosmetic change: actor accuracy rises from 14.3%
to 78.6%, strict schema from 28.6% to 42.9%, and date abstention from 3/42 to
15/42. It costs about 1.6 s of median wall time and 98 prompt tokens. But
`event_type` and date exactness are unchanged. The improvement is in the fields
where the examples provide a decision boundary; the failures that matter are
robust to the prompt.

Caveat: the two-shot prompt was selected after a six-item pilot, not on a
held-out set. The actor improvement may be partly prompt overfitting; the
unchanged event/date failures are less likely to be.

## 8. Contract and repository fit

`CLAUDE.md` is binding:

- Line 11: the LLM must never emit `severity_v0`, `confidence_v0`, or any score.
  The task's requested `severity`/`confidence` fields conflict with this. The
  probe measures them for the experiment, but they are **not production
  eligible**; 30/42 values are unvalidated and mostly 0.9. If this path were
  adopted, those fields would have to be dropped or computed by deterministic
  code.
- Line 13: the LLM must never supply a chokepoint not in `config/scope.yaml`.
  The model emits `red sea`, `red_sea`, `gulf_of_Oman`, and `fujairah`; 18
  schema errors are this violation. A normalizer can map some names, but the
  raw model output violates the contract.
- Line 12 and line 14: no market-reaction comment and no advisory field. The
  keyword screen found 0 advisory violations in 42 summaries; the ones I
  inspected were factual. That part is clean, but it does not offset the schema
  and event failures.

Repository fit was preserved: no product changes, no new product dependencies,
no live ingest, no FastAPI, no compliance classifier, no ledger/DB/graph/
event-study/report edits, and no `ledger_seed/events.yaml` write. The probe reads
the curated YAML read-only. The unchanged project suite passes 377 tests
(exit 0).

The task brief was stale relative to this repository: it described 8 curated
rows and 329 tests; the repo has 14 curated rows and 377 tests. It also
referenced a `tremor_mvp.py` extraction path and a cloud baseline; no such file
exists in this revision, no `ANTHROPIC_API_KEY`/`CLAUDE_API_KEY` is present, and
there is no cloud extraction path to reuse. The probe was adapted to the real
repo and the baseline was skipped rather than invented.

## 9. Threats to validity

- **Effective sample size is 14, not 42.** Three greedy runs are deterministic
  repetitions. The 42 runs give stability evidence, not 42 independent
  observations. No confidence intervals are reported; with 14 items they would
  be wide.
- **Headline-only input.** No article bodies exist in the repo; `inputs/TODO.md`
  records the missing text and `inputs/articles/<id>.txt` is the override.
  Full-text accuracy, especially for actor, chokepoint, and date, is untested.
  Some gold values (Sounion/Magic/Eternity actor; Fujairah vessel names; event
  dates) are not stated in the headlines, so those fields are partly
  world-knowledge tests.
- **Date semantics.** The gold `date` is the event date, not necessarily a date
  mentioned in the text. The 0% exact date is conservative and should not be
  read as "the model cannot extract dates from documents." The hallucination
  finding (27 concrete dates on inputs with no date) is the fair one.
- **Prompt selection.** The two-shot prompt was chosen on six items; the 14-row
  result is not a held-out evaluation. The one-shot ablation controls for the
  seizure bias but not for all prompt choices.
- **One model, one quantization, one machine.** Publisher 4-bit, CPU low
  precision/low memory, 8 threads, GPU unused. A different MNN build, thread
  count, or model size may differ. Timings are from this machine only.
- **Pretraining contamination.** Qwen2.5-0.5B may have seen these 2019–2025
  events. The probe cannot distinguish extraction from recall; the invented
  2017 dates suggest recall is not reliable, but a held-out/obscure set is
  needed to measure extraction cleanly.
- **Tolerant parsing.** "JSON recovered" means the first balanced object was
  extracted. Three raw responses hit the token cap and were not JSON-only. A
  strict parser would score lower than 100%.
- **Native-log capture.** MNN prints `[MNNLLM]` lines to stdout; the probe's
  `native_log` field is `None`. Token counts and timings come from the returned
  context and wall-clock measurement, not from parsing native logs.
- **No cloud baseline.** The no-go is based on absolute failures (event type,
  date, schema), not on a head-to-head accuracy or latency comparison. A cloud
  baseline remains future work.
- **Severity/confidence have no gold labels.** Their distributions are
  descriptive only; the prompt-example values (0.6/0.8) suggest copying, and
  `CLAUDE.md` forbids LLM scores in production anyway.

## 10. Recommendation

**No-go for replacing the cloud extraction call with Qwen2.5-0.5B-Instruct on
MNN in this revision.** The model is fast enough for batch and surprisingly good
at actor/vessel under a balanced prompt, but:

- `event_type` is 57.1% overall and 16.7% in the Red Sea region (0/5 on the
  attacks); that is a data-quality failure, not a threshold to tune.
- `date_mentioned` is 0/42 exact, with 27 concrete guesses on inputs that
  generally contain no date; a source-grounding guard is mandatory, not
  optional.
- Strict schema is 42.9%; only 12/42 runs get all four categorical fields
  right, and 0/42 get all five.
- Out-of-scope chokepoints violate `CLAUDE.md`; self-reported confidence is
  uncalibrated and the task's score fields conflict with the contract.

If local inference is a hard requirement, the next experiment should test a
larger model (Qwen2.5-1.5B/3B or a similarly sized instruct model) on full
article text, with constrained decoding to the closed enums, a
source-grounding guard that rejects entities/dates not present in the text, and
a held-out set of at least 30–50 rows. Keep a cloud baseline. A reasonable
adoption bar would be event type ≥90%, date hallucinations near zero (null when
not stated), all required fields satisfied (null date allowed when the text does
not state one) ≥80%, and a clean contract review. This model/prompt does not
meet any of those. Until then, keep extraction in deterministic/cloud code; do
not add MNN to product dependencies.

## 11. Reproduction

`SETUP.md` documents the environment, the exact model revision and sizes, and
the one command:

```powershell
experiments\mnn_probe\.venv\Scripts\python.exe experiments\mnn_probe\run_all.py --runs 3
```

The primary block used the same probe and scorer directly with
`--runs 3 --max-new-tokens 192`; the wrapper was verified with `--resume` after
the block, as noted in §2. `results/runs.jsonl` has all 42 raw records,
`results/meta.json` the host/model/decoding metadata, and
`results/summary.{json,md}` the aggregates. The one-shot ablation is in
`results/one_shot_ablation/`. Model files and the probe venv are gitignored.

## Appendix: per-item results

`gold → prediction`; date is `wrong` for a concrete mismatch or `not stated`
for null/`"unknown"`; core is out of 4 (`event`, `vessel`, `chokepoint exact`,
`actor`). No run has a matching date (0/5), so there is no `5/5` row.

| item | event | vessel | chokepoint | actor | date | core |
|---|---|---|---|---|---|---:|
| Galaxy Leader | seizure → seizure | galaxy leader → galaxy leader | bab_el_mandeb → unknown | militia → militia | wrong | 3/4 |
| Rubymar | attack → unknown | rubymar → rubymar | bab_el_mandeb → bab_el_mandeb | militia → militia | wrong | 3/4 |
| Tutor | attack → unknown | tutor → tutor | bab_el_mandeb → unknown | militia → militia | not stated | 2/4 |
| Sounion | attack → closure_threat_official | sounion → sounion | bab_el_mandeb → red sea | militia → unknown | wrong | 1/4 |
| Magic Seas | attack → unknown | magic seas → (none) | bab_el_mandeb → unknown | militia → unknown | wrong | 0/4 |
| Eternity C | attack → unknown | eternity c → eternity c | bab_el_mandeb → red sea | militia → unknown | not stated | 1/4 |
| Advantage Sweet | seizure → seizure | advantage sweet → advantage sweet | hormuz → gulf_of_oman | state → state | wrong | 3/4 |
| Niovi | seizure → seizure | niovi → niovi | hormuz → hormuz | state → state | wrong | 4/4 |
| St Nikolas | seizure → seizure | st nikolas → st nikolas | hormuz → gulf_of_oman | state → state | wrong | 3/4 |
| MSC Aries | seizure → seizure | msc aries → msc aries | hormuz → hormuz | state → state | not stated | 4/4 |
| Talara | seizure → seizure | talara → talara | hormuz → hormuz | state → state | wrong | 4/4 |
| Fujairah | attack → seizure | four vessels → fujairah | hormuz → fujairah | unknown → unknown | not stated | 1/4 |
| Gulf of Oman attacks | attack → attack | front altair / kokuka courageous → same | hormuz → gulf_of_oman | unknown → unknown | wrong | 3/4 |
| Stena Impero | seizure → seizure | stena impero → stena impero | hormuz → hormuz | state → state | not stated | 4/4 |
