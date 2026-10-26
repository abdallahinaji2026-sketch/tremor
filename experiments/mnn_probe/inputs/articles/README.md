# Article text directory

The curated seed file stores headlines and source URLs, not article bodies. This
probe does **not** scrape.

To test extraction on full articles, paste the article text into a file named
after the curated row id, for example:

```
inputs/articles/galaxy_leader_seizure_2023.txt
```

Then run:

```
python experiments/mnn_probe/build_inputs.py
python experiments/mnn_probe/run_all.py
```

`run_probe.py` uses the article file when it exists and non-empty, and otherwise
falls back to the stored headline. It records which one it used in `input_kind`
on every run.

Pasted article text is gitignored because its copyright status is unknown. The
`inputs/TODO.md` file lists every row and its stored source URLs.
