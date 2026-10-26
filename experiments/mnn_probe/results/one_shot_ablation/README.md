# One-shot prompt ablation (superseded, kept for transparency)

This directory preserves the first full 42-run pass, made with the earlier
one-shot prompt: a synthetic seizure example with `actor_type: unknown`.

That prompt made the model's event-type and actor behaviour look worse than it
is: every seizure row was labelled correctly, most attacks were labelled
`unknown`, and no attributed actor was ever assigned. A six-item pilot with a
balanced two-shot prompt (one Iranian seizure, one Houthi attack) assigned
actors correctly on several attributed rows (Tutor, Rubymar, Advantage Sweet,
Niovi) while Magic Seas still failed; the two-shot prompt became the primary
run in `../runs.jsonl` and `../summary.md`.

The files here are the original raw records, metadata, and scores. The report
uses them only for the prompt-ablation comparison. They are not the measured
headline result.
