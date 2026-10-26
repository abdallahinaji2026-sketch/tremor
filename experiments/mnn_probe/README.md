# MNN-LLM extraction probe (isolated)

This directory is an experiment, not a product feature. It asks whether a
local 4-bit Qwen2.5-0.5B-Instruct running through Alibaba MNN can replace a
cloud LLM call for Tremor's structured extraction step.

- `SETUP.md` — environment, model download, and the one command to run it.
- `REPORT.md` — measured results, the three worst raw failures, caveats, and
  the go/no-go recommendation.
- `inputs/` — the stored headlines used as input, plus a TODO for full article
  text that a human would need to paste. Nothing is scraped.
- `results/` — raw runs, metadata, aggregate scores and generated tables.

The probe reads `ledger_seed/curation_vessel_attack_vessel_seizure.yaml` only.
Its enums mirror `config/scope.yaml`; it does not import `src/tremor`, does not
write `ledger_seed/events.yaml`, and does not touch the ledger, bitemporal
database, graph, event study or report code.

Quick start after setup:

```powershell
experiments\mnn_probe\.venv\Scripts\python.exe experiments\mnn_probe\run_all.py --runs 3
```
