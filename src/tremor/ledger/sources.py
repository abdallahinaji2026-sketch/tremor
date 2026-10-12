"""Source registry, source cache, and deterministic source ids for curation merge.

Everything here is OFFLINE by construction: nothing fetches. `tremor curation
enrich` is the only network code; it fills `ledger_seed/sources_cache.yaml`.
`tremor curation merge` consumes the cache and the registry, never the network.

A ledger `source` needs id/title/publisher/url/license_class/retrieved_at (see
`LedgerSource`). A curation row only carries bare `source_urls`. The mapping is:

  id            <- "src_" + sha256(normalized url)[:12]   (deterministic, deduped)
  url           <- the normalized url
  publisher     <- source_registry.yaml (authority)
  license_class <- source_registry.yaml (authority)
  title         <- sources_cache.yaml (from curation enrich, or a manual entry)
  retrieved_at  <- sources_cache.yaml (the real fetch time; never a pub time)
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import yaml

from tremor.ledger.models import LedgerSource
from tremor.schemas.common import LicenseClass

REPO_ROOT = Path(__file__).resolve().parents[3]
SOURCE_REGISTRY_PATH = REPO_ROOT / "config" / "source_registry.yaml"
SOURCES_CACHE_PATH = REPO_ROOT / "ledger_seed" / "sources_cache.yaml"

#: Query params that identify a campaign/click, not the document. Dropped when
#: normalizing so two links to the same page share one id.
_TRACKING_PARAMS = frozenset(
    {"gclid", "fbclid", "mc_cid", "mc_eid", "igshid", "ref", "ref_src", "cmpid"}
)


class SourceError(ValueError):
    """Base class for source registry/cache failures."""


class SourceRegistryError(SourceError):
    """A source url's domain is not declared in config/source_registry.yaml."""


class SourceCacheError(SourceError):
    """A source url has no entry in ledger_seed/sources_cache.yaml."""


def normalize_url(url: str) -> str:
    """Canonical form used for the source id and as the cache key.

    Lowercases the scheme+host, drops a leading ``www.``, drops the fragment and
    tracking query params. The path is kept verbatim (a trailing slash can be a
    different page). http is folded to https so the two links share one id.
    """
    parts = urlsplit(url.strip())
    scheme = parts.scheme.lower()
    if scheme in ("http", "https"):
        scheme = "https"
    host = parts.netloc.lower()
    if host.startswith("www."):
        host = host[4:]
    query = [
        (key, value)
        for key, value in parse_qsl(parts.query, keep_blank_values=True)
        if not key.lower().startswith("utm_") and key.lower() not in _TRACKING_PARAMS
    ]
    return urlunsplit((scheme, host, parts.path, urlencode(query), ""))


def source_id_for(url: str) -> str:
    """Deterministic, stable id: ``src_`` + first 12 hex of sha256(normalized url)."""
    digest = sha256(normalize_url(url).encode("utf-8")).hexdigest()
    return f"src_{digest[:12]}"


def source_domain(url: str) -> str:
    return urlsplit(normalize_url(url)).netloc


@dataclass(frozen=True, slots=True)
class SourceRegistryEntry:
    publisher: str
    license_class: LicenseClass
    source_type: str
    origin: str | None = None


@dataclass(frozen=True, slots=True)
class CachedSource:
    url: str
    title: str
    publisher: str | None
    retrieved_at: datetime
    retrieval_method: str  # "fetch" | "manual"


def load_source_registry(path: Path | str | None = None) -> dict[str, SourceRegistryEntry]:
    path = Path(path) if path is not None else SOURCE_REGISTRY_PATH
    if not path.exists():
        raise SourceRegistryError(f"source registry not found: {path}")
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    domains = raw.get("domains") or {}
    registry: dict[str, SourceRegistryEntry] = {}
    for domain, entry in domains.items():
        entry = entry or {}
        try:
            registry[domain.lower()] = SourceRegistryEntry(
                publisher=entry["publisher"],
                license_class=LicenseClass(entry["license_class"]),
                source_type=entry.get("source_type", "open_web"),
                origin=entry.get("origin"),
            )
        except (KeyError, ValueError) as exc:
            raise SourceRegistryError(f"{path.name}: domain {domain!r} is malformed: {exc}") from exc
    return registry


def registry_entry_for(url: str, registry: Mapping[str, SourceRegistryEntry]) -> SourceRegistryEntry:
    """Exact host, else the longest declared parent domain, else raise."""
    host = source_domain(url)
    while host:
        if host in registry:
            return registry[host]
        if "." not in host:
            break
        host = host.split(".", 1)[1]
    raise SourceRegistryError(
        f"domain {source_domain(url)!r} is not in config/source_registry.yaml; add it before merging"
    )


def load_sources_cache(path: Path | str | None = None) -> dict[str, CachedSource]:
    path = Path(path) if path is not None else SOURCES_CACHE_PATH
    if not path.exists():
        return {}
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    sources = raw.get("sources") or {}
    cache: dict[str, CachedSource] = {}
    for url, entry in sources.items():
        entry = entry or {}
        retrieved = entry.get("retrieved_at")
        if isinstance(retrieved, str):
            retrieved = datetime.fromisoformat(retrieved.replace("Z", "+00:00"))
        cache[normalize_url(url)] = CachedSource(
            url=url,
            title=entry.get("title", ""),
            publisher=entry.get("publisher"),
            retrieved_at=retrieved,
            retrieval_method=entry.get("retrieval_method", "fetch"),
        )
    return cache


def build_ledger_sources(
    source_urls: Iterable[str],
    *,
    registry: Mapping[str, SourceRegistryEntry] | None = None,
    cache: Mapping[str, CachedSource] | None = None,
) -> tuple[LedgerSource, ...]:
    """Turn a curation row's `source_urls` into ledger `sources`.

    Raises SourceError (a REJECT) when a domain is unknown or a cache entry is
    missing. Never defaults title/publisher/license_class/retrieved_at.
    """
    registry = registry if registry is not None else load_source_registry()
    cache = cache if cache is not None else load_sources_cache()
    out: list[LedgerSource] = []
    seen: set[str] = set()
    for raw in source_urls:
        normalized = normalize_url(raw)
        sid = source_id_for(raw)
        if sid in seen:
            continue
        seen.add(sid)
        entry = registry_entry_for(raw, registry)
        cached = cache.get(normalized)
        if cached is None:
            raise SourceCacheError(
                f"no cache entry for {normalized}; run `tremor curation enrich` first"
            )
        title = (cached.title or "").strip()
        publisher = (entry.publisher or cached.publisher or "").strip()
        if not title:
            raise SourceCacheError(f"{normalized}: cached title is empty")
        if not publisher:
            raise SourceCacheError(f"{normalized}: no publisher (registry or cache)")
        if cached.retrieved_at is None:
            raise SourceCacheError(f"{normalized}: cached retrieved_at is missing")
        out.append(
            LedgerSource(
                id=sid,
                title=title,
                publisher=publisher,
                url=normalized,
                license_class=entry.license_class,
                retrieved_at=cached.retrieved_at,
            )
        )
    return tuple(out)


__all__ = [
    "SOURCE_REGISTRY_PATH",
    "SOURCES_CACHE_PATH",
    "CachedSource",
    "SourceCacheError",
    "SourceError",
    "SourceRegistryEntry",
    "SourceRegistryError",
    "build_ledger_sources",
    "load_source_registry",
    "load_sources_cache",
    "normalize_url",
    "registry_entry_for",
    "source_domain",
    "source_id_for",
]
