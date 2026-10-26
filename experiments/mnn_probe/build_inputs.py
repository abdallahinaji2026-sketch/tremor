"""Build the probe's input manifest from the curated seed file, and a TODO list.

No network access. No scraping. The curated file stores headlines, not article
bodies, so the headline is the default input. A human can paste an article into
inputs/articles/<id>.txt; that file is then used instead of the headline.
"""

from __future__ import annotations

import json

from common import ARTICLES_DIR, CURATION_PATH, ITEMS_PATH, PROBE_DIR, load_curation


def main() -> None:
    rows = load_curation()
    ARTICLES_DIR.mkdir(parents=True, exist_ok=True)
    ITEMS_PATH.parent.mkdir(parents=True, exist_ok=True)

    items: list[dict[str, object]] = []
    todo_lines: list[str] = []
    available = 0

    for row in rows:
        event_id = str(row["id"])
        article_file = ARTICLES_DIR / f"{event_id}.txt"
        has_article = (
            article_file.exists() and bool(article_file.read_text(encoding="utf-8").strip())
        )
        if has_article:
            available += 1
        items.append(
            {
                "id": event_id,
                "title": str(row["title"]),
                "article_path": (
                    article_file.relative_to(PROBE_DIR).as_posix() if has_article else None
                ),
            }
        )

        sources = row.get("source_urls") or []
        source_lines = "\n".join(f"  - {url}" for url in sources)
        todo_lines.append(
            "\n".join(
                [
                    f"### `{event_id}`",
                    "",
                    f"**Stored headline:** {row['title']}",
                    "",
                    f"**Full article text:** {'available' if has_article else 'NOT PASTED'}",
                    "",
                    f"Paste into `inputs/articles/{event_id}.txt`",
                    "",
                    "<details><summary>Source URLs</summary>",
                    "",
                    source_lines or "  - (none stored)",
                    "",
                    "</details>",
                    "",
                ]
            )
        )

    with ITEMS_PATH.open("w", encoding="utf-8", newline="\n") as handle:
        for item in items:
            handle.write(json.dumps(item, ensure_ascii=False) + "\n")

    header = f"""\
# Inputs TODO: article text for the MNN extraction probe

The curated file `{CURATION_PATH.relative_to(PROBE_DIR.parents[1]).as_posix()}`
stores a headline, date, sources and labels for each row, but **not the article
body**. This probe does not scrape. It therefore runs on the stored headline
unless a human pastes the source article into `inputs/articles/<id>.txt`.

- Rows in the curated file: **{len(rows)}**
- Article text available now: **{available}**
- Rows currently runnable on a headline: **{len(rows)}**

To strengthen the probe:

1. Paste the full article text (UTF-8, plain text) into
   `inputs/articles/<id>.txt`, one file per row.
2. Run `python experiments/mnn_probe/build_inputs.py` to refresh the manifest.
3. Re-run `python experiments/mnn_probe/run_all.py`.

`run_probe.py` records `input_kind` as `article` or `headline` for every run, so
headline-only and article-backed results are never mixed silently.

---

"""
    (PROBE_DIR / "inputs" / "TODO.md").write_text(
        header + "\n".join(todo_lines), encoding="utf-8", newline="\n"
    )
    print(f"wrote {ITEMS_PATH} ({len(items)} items, {available} with article text)")
    print(f"wrote {PROBE_DIR / 'inputs' / 'TODO.md'}")


if __name__ == "__main__":
    main()
