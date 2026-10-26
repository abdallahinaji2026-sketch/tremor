# MNN-LLM extraction probe: setup

This is an isolated experiment under `experiments/mnn_probe/`. It is **not** part
of the Tremor product, it is not imported by `src/`, and it does not change the
ledger, the bitemporal database, the graph, event studies, reports, or
`ledger_seed/`. The curated seed file is read only; the probe's enum lists
mirror `config/scope.yaml`.

The question: can a small Qwen-family model running locally through Alibaba MNN
do the structured extraction that a cloud LLM call would otherwise do, at an
acceptable accuracy and latency on this machine?

## What is measured

For every curated row and every run:

- one JSON extraction with the fixed schema: `event_type`, `vessel_name`,
  `chokepoint`, `actor_type`, `date_mentioned`, `severity`, `confidence`,
  `one_line_summary`;
- JSON parse success and schema validity (parse failures count as field
  failures in the primary accuracy table);
- exact match against the curated gold for the four categorical fields and the
  date, plus a ±1-day date tolerance;
- run-to-run stability across three runs;
- wall time, native prefill time (reported as TTFT), decode time, generated
  tokens/s, prompt/generated token counts, and peak working set;
- severity and confidence distributions. **There are no gold severity or
  confidence labels in the curated file**, so these fields are reported but not
  scored. `CLAUDE.md` also says the product LLM must not emit scores; the probe
  includes them only because the experiment brief asks for them, and the report
  treats any production use as a separate contract decision.

The input is the stored headline unless a human pastes the full article into
`inputs/articles/<id>.txt`. See `inputs/TODO.md`; this probe never scrapes.

## Environment used

Recorded automatically in `results/meta.json`; the measured report is
`REPORT.md`. The short version:

- Windows 11 Pro, 64-bit, build 10.0.26300
- 13th Gen Intel Core i7-13620H, 10 physical / 16 logical cores
- NVIDIA GeForce RTX 2050, 4 GB (not used; inference is CPU-only)
- Python 3.12.15 in `experiments/mnn_probe/.venv`
- `MNN==3.6.1` from PyPI, `cp312-cp312-win_amd64` wheel
- 8 CPU threads, `precision: low`, `memory: low`, greedy decoding

The PyPI wheel ships the LLM runtime (`_mnncengine.llm` and a Python wrapper), so
no CMake/MSVC build of `llm_demo` is required. That is why this probe is
Python-only. A prebuilt Windows release zip also exists, but was not needed.

### `MNN.llm` import quirk

In this wheel, `from _mnncengine import *` puts the C extension's `llm` module on
`MNN`, so this binds the C module, which does not expose `LlmStatus`:

```python
import MNN.llm as mllm   # observed: _mnncengine.llm
```

Use the package module explicitly:

```python
import importlib
mllm = importlib.import_module("MNN.llm")
```

`run_probe.py` does this. The public API used here is the one documented at
`https://mnn-docs.readthedocs.io/en/latest/pymnn/llm.html` (source:
`docs/pymnn/llm.md` in the MNN repository): `create`, `set_config`, `load`,
`response`, `reset`, `context`, `get_log`.

## Install

From the repository root:

```powershell
uv venv --python 3.12 experiments\mnn_probe\.venv
uv pip install --python experiments\mnn_probe\.venv\Scripts\python.exe -r experiments\mnn_probe\requirements.txt
```

## Download the model

The probe uses the publisher's pre-exported 4-bit MNN model, not a fresh export:

- repository: `taobao-mnn/Qwen2.5-0.5B-Instruct-MNN`
- revision: `c880456f5ae3d591fd8fc6c32a742cc6ace500cb`
- base model: `Qwen/Qwen2.5-0.5B-Instruct`
- license: Apache-2.0
- quantization: 4-bit, done by the publisher with MNN `llmexport`; this probe
  does not re-quantize.

```powershell
$dest = "experiments\mnn_probe\models\Qwen2.5-0.5B-Instruct-MNN"
New-Item -ItemType Directory -Force -Path $dest | Out-Null
$base = "https://huggingface.co/taobao-mnn/Qwen2.5-0.5B-Instruct-MNN/resolve/main"
foreach ($f in @(
  "config.json",
  "llm_config.json",
  "llm.mnn",
  "llm.mnn.json",
  "llm.mnn.weight",
  "tokenizer.txt",
  "embeddings_bf16.bin"
)) {
  curl.exe -L --retry 5 --retry-delay 3 -C - -o "$dest\$f" "$base/$f"
}
```

The download is about 531 MiB. `-C -` makes it resumable. Verify the sizes
before running; `run_probe.py` checks them and refuses to run on a partial or
changed download:

```powershell
Get-ChildItem $dest | Select-Object Name, Length
```

Expected sizes are in `model_manifest.json` (for example, `llm.mnn.weight` is
277,967,498 bytes and `embeddings_bf16.bin` is 272,269,312 bytes). The model
directory is gitignored.

## Run the probe with one command

After the venv and model are in place:

```powershell
experiments\mnn_probe\.venv\Scripts\python.exe experiments\mnn_probe\run_all.py --runs 3
```

`run_all.py` rebuilds `inputs/items.jsonl` and `inputs/TODO.md`, then runs the
model over all items three times, then scores the result. It writes:

- `results/runs.jsonl` — one raw record per attempt, including the full prompt,
  raw response, parsed JSON, schema errors, timings, token counts and memory;
- `results/meta.json` — host, MNN version, model revision and SHA-256 hashes,
  decoding config, load time and warm-up;
- `results/summary.json` — all aggregate metrics;
- `results/summary.md` — the same tables in Markdown, for `REPORT.md`.

`run_all.py` forwards extra arguments to `run_probe.py`. Useful smoke tests:

```powershell
# one item, one run, custom output
experiments\mnn_probe\.venv\Scripts\python.exe experiments\mnn_probe\run_probe.py --item galaxy_leader_seizure_2023 --runs 1 --out experiments\mnn_probe\results\smoke.jsonl

# resume an interrupted run without redoing completed item/run pairs
experiments\mnn_probe\.venv\Scripts\python.exe experiments\mnn_probe\run_probe.py --resume
```

## Fixed prompt and decoding

The prompt is in `common.py` (`PROMPT_TEMPLATE`). It is a greedy-decoded
two-shot prompt: two synthetic examples (an Iranian seizure and a Houthi
attack) illustrate both common event types, both actor classes and the two
main chokepoints, with an explicit instruction not to copy their values. The
examples do not come from the 14 curated rows. The prompt asks for facts stated
in the headline only, permits `null` for an unnamed vessel or an unstated date,
and forbids advice.

Decoding config sent through `set_config`:

```text
backend_type = cpu
thread_num = 8
precision = low
memory = low
max_all_tokens = 4096
max_new_tokens = 192
reuse_kv = false
use_template = true
sampler_type = greedy
```

`sampler_type: greedy` is the deterministic setting used for the three runs. If
a future MNN build renames it, the probe records the config it used; the
temperature options exist in `run_probe.py`, but they were not exercised in this
measurement. Greedy was fixed before the run. The balanced two-shot prompt was chosen after a six-item
pilot showed that the earlier one-shot prompt (a seizure example with
`actor_type: unknown`) under-assigned actors. The full one-shot run is kept as
an ablation in `results/one_shot_ablation/`. `REPORT.md` discloses the
selection and does not treat the 14-row result as a held-out estimate of prompt
quality.

## One model, no cloud baseline

The experiment brief asks for a comparison with "the existing Claude-based
extraction path". This repository has **no `tremor_mvp.py`** at the root, in
`src/`, in `scripts/`, or in `experiments/`, and the environment used for this
run has no `ANTHROPIC_API_KEY` or `CLAUDE_API_KEY`. No cloud call was made and
no cloud numbers are invented. `score.py` records that absence in
`results/summary.json` under `baseline`.

## Tests and repository hygiene

The probe adds no dependency to the product and changes no product code. The
project test suite is run unchanged:

```powershell
.venv\Scripts\python.exe -m pytest -q
```

The probe's own `.venv`, downloaded model files and pasted article text are
gitignored. Only files under `experiments/mnn_probe/` (plus the probe-local
`.gitignore`) are part of the experiment.
