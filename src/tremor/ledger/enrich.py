"""`tremor curation enrich`: fetch source metadata into the source cache.

This is the ONLY network code in the curation path. `tremor curation merge` is
offline and consumes the cache.

For every distinct source URL missing from `ledger_seed/sources_cache.yaml`, it
fetches once and records:
  title         og:title, else the JSON-LD headline, else <title> (never invented)
  publisher     the og:site_name (the registry remains the authority in merge)
  retrieved_at  the REAL UTC fetch time (never a publication time)
  retrieval_method  "fetch"
Failures (paywall, 403, timeout) are listed for manual entry and never guessed.

Dry-run is the default: the metadata is fetched and printed but the cache file
is not written. `--apply` writes.
"""

from __future__ import annotations

import re
import ssl
import urllib.request
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from html import unescape
from pathlib import Path
from typing import Any

import yaml

from tremor.ledger.models import load_curation_template
from tremor.ledger.sources import (
    SOURCES_CACHE_PATH,
    load_sources_cache,
    load_source_registry,
    normalize_url,
    registry_entry_for,
    source_domain,
)

_UA = "Mozilla/5.0 (Tremor curation enrich; research script) AppleWebKit/537.36 Chrome/124 Safari/537.36"


@dataclass(frozen=True, slots=True)
class FetchResult:
    status: str  # "ok" | "failed" | "skipped"
    url: str
    original_url: str
    title: str | None = None
    title_source: str | None = None
    publisher: str | None = None
    retrieved_at: datetime | None = None
    error: str | None = None


def _meta_content(html: str, attributes: dict[str, str]) -> str | None:
    # match either property= or name=
    for prop in (attributes.get("property"), attributes.get("name")):
        if not prop:
            continue
        pattern = re.compile(
            rf'<meta\b[^>]*\b(?:property|name)=["\']{re.escape(prop)}["\'][^>]*\bcontent=["\']([^"\']*)["\']',
            re.IGNORECASE,
        )
        m = pattern.search(html)
        if not m:
            pattern = re.compile(
                rf'<meta\b[^>]*\bcontent=["\']([^"\']*)["\'][^>]*\b(?:property|name)=["\']{re.escape(prop)}["\']',
                re.IGNORECASE,
            )
            m = pattern.search(html)
        if m:
            return unescape(m.group(1)).strip()
    return None


def _json_ld_headline(html: str) -> str | None:
    for block in re.findall(r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', html, re.S | re.IGNORECASE):
        m = re.search(r'"headline"\s*:\s*"((?:[^"\\]|\\.)*)"', block)
        if m:
            return unescape(m.group(1).replace("\\/", "/")).strip()
    return None


def _page_title(html: str) -> str | None:
    m = re.search(r"<title[^>]*>(.*?)</title>", html, re.S | re.IGNORECASE)
    if not m:
        return None
    return re.sub(r"\s+", " ", unescape(m.group(1))).strip()


def _fetch(url: str, *, timeout: int) -> str:
    ctx = ssl.create_default_context()
    req = urllib.request.Request(url, headers={"User-Agent": _UA, "Accept": "text/html,application/xhtml+xml"})
    with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
        charset = resp.headers.get_content_charset() or "utf-8"
        return resp.read().decode(charset, errors="replace")


def fetch_metadata(url: str, *, registry: dict[str, Any] | None = None, timeout: int = 20) -> FetchResult:
    """Fetch one url and extract title/publisher. Never guesses a value."""
    try:
        html = _fetch(url, timeout=timeout)
        title = _meta_content(html, {"property": "og:title"}) or _json_ld_headline(html) or _page_title(html)
        title_source = "og:title" if _meta_content(html, {"property": "og:title"}) else ("json_ld" if _json_ld_headline(html) else ("<title>" if _page_title(html) else None))
        publisher = _meta_content(html, {"property": "og:site_name"}) or _meta_content(html, {"name": "og:site_name"})
        return FetchResult(
            status="ok" if (title or publisher) else "failed",
            url=normalize_url(url),
            original_url=url,
            title=title,
            title_source=title_source,
            publisher=publisher,
            retrieved_at=datetime.now(UTC),
            error=None if (title or publisher) else "no title or publisher found in the page",
        )
    except Exception as exc:  # noqa: BLE001 - a fetch failure is a listed result, not a crash
        return FetchResult(status="failed", url=normalize_url(url), original_url=url, error=f"{type(exc).__name__}: {exc}")


def distinct_source_urls(curation_paths: Iterable[Path | str]) -> tuple[list[str], set[str]]:
    """All source_urls across the given curation files, deduped, plus unknown domains."""
    seen: dict[str, str] = {}
    for path in curation_paths:
        for row in load_curation_template(path):
            for url in row.get("source_urls", []):
                seen.setdefault(normalize_url(url), url)
    registry = load_source_registry()
    unknown = {
        source_domain(raw) for raw in seen.values()
        if not _registry_has(registry, raw)
    }
    return list(seen.keys()), unknown


def _registry_has(registry: dict[str, Any], url: str) -> bool:
    try:
        registry_entry_for(url, registry)
        return True
    except ValueError:
        return False


def run_enrich(
    curation_paths: list[Path | str],
    *,
    apply: bool,
    timeout: int = 20,
    limit: int | None = None,
    cache_path: Path | str = SOURCES_CACHE_PATH,
) -> list[FetchResult]:
    """Fetch the URLs missing from the cache; write the cache only with apply=True."""
    cache = load_sources_cache(cache_path)
    urls, unknown = distinct_source_urls(curation_paths)
    missing = [u for u in urls if u not in cache]
    if limit is not None:
        missing = missing[:limit]

    results: list[FetchResult] = []
    for url in missing:
        results.append(fetch_metadata(url, timeout=timeout))

    if apply:
        entries: dict[str, dict[str, Any]] = {
            result.url: {
                "title": result.title,
                "publisher": result.publisher,
                "retrieved_at": result.retrieved_at.isoformat().replace("+00:00", "Z") if result.retrieved_at else None,
                "retrieval_method": "fetch",
            }
            for result in results
            if result.status == "ok" and result.title
        }
        new_cache = dict(cache)
        for url, entry in entries.items():
            new_cache[url] = {
                "title": entry["title"],
                "publisher": entry["publisher"],
                "retrieved_at": entry["retrieved_at"],
                "retrieval_method": "fetch",
            }
        _write_cache(new_cache, cache_path)

    out = list(results)
    if unknown:
        out.append(
            FetchResult(
                status="failed",
                url="<unknown domains>",
                original_url="",
                error="domains missing from config/source_registry.yaml: " + ", ".join(sorted(unknown)),
            )
        )
    return out


def _write_cache(cache: dict[str, dict[str, Any]], path: Path | str) -> None:
    path = Path(path)
    sorted_sources = {
        url: {
            k: cache[url][k]
            for k in ("title", "publisher", "retrieved_at", "retrieval_method")
            if k in cache[url]
        }
        for url in sorted(cache)
    }
    text = yaml.safe_dump({"version": "1", "sources": sorted_sources}, sort_keys=False, allow_unicode=True, width=120)
    path.write_text(text, encoding="utf-8")


def report(results: list[FetchResult]) -> str:
    lines = [f"{'status':<7} {'url':<72} title / note"]
    for r in results:
        if r.status == "ok":
            note = f"{r.title_source}: {r.title}" + (f"  [publisher={r.publisher}]" if r.publisher else "")
        else:
            note = r.error or ""
        lines.append(f"{r.status:<7} {r.url:<72} {note}")
    ok = sum(1 for r in results if r.status == "ok")
    failed = sum(1 for r in results if r.status == "failed")
    skipped = sum(1 for r in results if r.status == "skipped")
    lines.append(f"\nok={ok} failed={failed} skipped={skipped}")
    return "\n".join(lines)


__all__ = [
    "FetchResult",
    "distinct_source_urls",
    "fetch_metadata",
    "report",
    "run_enrich",
]