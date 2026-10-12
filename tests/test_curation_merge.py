"""`tremor curation merge` / `enrich`: outcome classification, atomic writes, sources.

The merge is offline by construction; these tests inject a registry and a cache so
no file outside tmp_path and no network is ever touched.
"""

from __future__ import annotations

import socket
from datetime import UTC, datetime
from pathlib import Path

import pytest
import yaml

from tremor.analog import independent_analog_count
from tremor.config.scope import OutOfScope
from tremor.ledger import enrich as enrich_mod
from tremor.ledger.loader import (
    assert_beachhead_has_cluster,
    find_campaign_without_cluster,
)
from tremor.ledger.merge import (
    MergeBlocked,
    apply_merge,
    build_event,
    plan_merge,
)
from tremor.ledger.models import load_ledger
from tremor.ledger.sources import (
    CachedSource,
    SourceCacheError,
    SourceRegistryEntry,
    SourceRegistryError,
    build_ledger_sources,
    load_sources_cache,
    normalize_url,
    source_id_for,
)
from tremor.schemas.common import LicenseClass

RETRIEVED_AT = datetime(2026, 10, 11, 9, 30, 0, tzinfo=UTC)

TWO_URLS = ["https://example.com/a", "https://example.org/b"]


def _registry() -> dict[str, SourceRegistryEntry]:
    entry = SourceRegistryEntry(
        publisher="Example",
        license_class=LicenseClass.RESEARCH_ONLY,
        source_type="open_web",
    )
    return {"example.com": entry, "example.org": entry}


def _cache(urls: list[str] | None = None) -> dict[str, CachedSource]:
    urls = urls or TWO_URLS
    return {
        normalize_url(url): CachedSource(
            url=url,
            title=f"Title for {url}",
            publisher="Example",
            retrieved_at=RETRIEVED_AT,
            retrieval_method="manual",
        )
        for url in urls
    }


def _row(**overrides) -> dict:
    row = {
        "id": "test_attack_2024",
        "date": "2024-02-18",
        "first_reported_at": "2024-02-18T21:29:00Z",
        "first_reported_precision": "minute",
        "source_urls": list(TWO_URLS),
        "actor_class": "non_state_actor_militia",
        "chokepoint_id": "bab_el_mandeb",
        "subtype": "vessel_attack",
        "date_verified": True,
        "cluster_id": "red_sea_2023_24",
        "independence_note": "same cluster as the campaign, not independent",
        "title": "Test attack",
        "confound_notes": "related to the same campaign",
    }
    row.update(overrides)
    return row


def _new_row(**overrides) -> dict:
    base = {
        "id": "brand_new",
        "date": "2025-03-01",
        "first_reported_at": "2025-03-01T10:00:00Z",
        "chokepoint_id": "hormuz",
        "subtype": "vessel_seizure",
    }
    base.update(overrides)
    return _row(**base)


def _event(**overrides) -> dict:
    event = {
        "id": "existing_attack_2024",
        "event_type": "chokepoint_disruption",
        "subtype": "vessel_attack",
        "chokepoint_id": "bab_el_mandeb",
        "occurred_at": "2024-02-18T00:00:00Z",
        "occurred_at_precision": "day",
        "first_reported_at": "2024-02-18T21:29:00Z",
        "first_reported_precision": "minute",
        "actor_class": "non_state_actor_militia",
        "title": "Existing attack",
        "vessels": ["Rubymar"],
        "campaign_id": "red_sea_2023_24",
        "verification_status": "verified",
        "date_verified": True,
        "cluster_id": "red_sea_2023_24",
        "confound_notes": "hand-written campaign note",
        "sources": [
            {
                "id": "s1",
                "title": "A",
                "publisher": "Example",
                "url": "https://example.com/a",
                "license_class": "research_only",
            },
            {
                "id": "s2",
                "title": "B",
                "publisher": "Example",
                "url": "https://example.org/b",
                "license_class": "research_only",
            },
        ],
    }
    event.update(overrides)
    return event


class _IndentedDumper(yaml.SafeDumper):
    """Match the real ledger: block sequences indented under their key."""

    def increase_indent(self, flow: bool = False, indentless: bool = False):
        return super().increase_indent(flow, False)


def _write_ledger(tmp_path: Path, events: list[dict]) -> Path:
    doc = {"version": 1, "slice": "maritime_chokepoint_disruption", "events": events}
    path = tmp_path / "events.yaml"
    path.write_text(
        yaml.dump(doc, Dumper=_IndentedDumper, sort_keys=False),
        encoding="utf-8",
    )
    return path


def _plan(rows: list[dict], tmp_path: Path, **kw):
    return plan_merge(rows, tmp_path / "events.yaml", registry=_registry(), cache=_cache(), **kw)


# ---------------------------------------------------------------------------
# source helpers
# ---------------------------------------------------------------------------


def test_normalize_url_folds_host_case_www_and_trackers() -> None:
    assert normalize_url("http://WWW.Example.com/Path?utm_source=x&id=2#frag") == (
        "https://example.com/Path?id=2"
    )


def test_source_id_is_deterministic_and_ignores_trackers() -> None:
    assert source_id_for("https://example.com/a") == source_id_for("https://example.com/a")
    assert source_id_for("https://www.example.com/a?utm_medium=email") == source_id_for(
        "https://example.com/a"
    )
    assert source_id_for("https://example.com/a").startswith("src_")
    assert len(source_id_for("https://example.com/a")) == 4 + 12


def test_build_sources_dedupes_by_normalized_url() -> None:
    sources = build_ledger_sources(
        ["https://example.com/a", "https://www.example.com/a?utm_source=x"],
        registry=_registry(),
        cache=_cache(["https://example.com/a"]),
    )
    assert len(sources) == 1


def test_build_sources_uses_the_real_retrieved_at_not_a_pub_time() -> None:
    sources = build_ledger_sources(TWO_URLS, registry=_registry(), cache=_cache())
    assert all(s.retrieved_at == RETRIEVED_AT for s in sources)


def test_build_sources_rejects_unknown_domain() -> None:
    with pytest.raises(SourceRegistryError):
        build_ledger_sources(["https://unknown.example/x"], registry=_registry(), cache={})


def test_build_sources_rejects_missing_cache_entry() -> None:
    with pytest.raises(SourceCacheError):
        build_ledger_sources(TWO_URLS, registry=_registry(), cache={})


# ---------------------------------------------------------------------------
# build_event mapping
# ---------------------------------------------------------------------------


def test_curation_cluster_lands_in_cluster_id_and_defaults_campaign_id() -> None:
    event = build_event(_row(), registry=_registry(), cache=_cache())
    assert event.cluster_id == "red_sea_2023_24"
    assert event.campaign_id == "red_sea_2023_24"


def test_explicit_campaign_id_wins_over_the_cluster_default() -> None:
    event = build_event(
        _row(campaign_id="red_sea_2023_24", cluster_id="red_sea_2023_24"),
        registry=_registry(),
        cache=_cache(),
    )
    assert event.campaign_id == "red_sea_2023_24"


def test_unknown_campaign_is_rejected() -> None:
    with pytest.raises(OutOfScope):
        build_event(_row(cluster_id="not_a_declared_campaign"), registry=_registry(), cache=_cache())


# ---------------------------------------------------------------------------
# outcomes
# ---------------------------------------------------------------------------


def test_missing_id_is_a_reject(tmp_path: Path) -> None:
    path = _write_ledger(tmp_path, [_event()])
    plan = plan_merge([_row(id="")], path, registry=_registry(), cache=_cache())
    assert plan.rows[0].outcome == "REJECT"


def test_add_without_title_is_refused(tmp_path: Path) -> None:
    path = _write_ledger(tmp_path, [_event()])
    plan = plan_merge([_new_row(title="")], path, registry=_registry(), cache=_cache())
    assert plan.rows[0].outcome == "REJECT"
    assert any("title" in r for r in plan.rows[0].reasons)


def test_add_without_confound_notes_is_refused(tmp_path: Path) -> None:
    path = _write_ledger(tmp_path, [_event()])
    plan = plan_merge(
        [_new_row(confound_notes="")], path, registry=_registry(), cache=_cache()
    )
    assert plan.rows[0].outcome == "REJECT"
    assert any("confound_notes" in r for r in plan.rows[0].reasons)


def test_confounded_without_reason_is_refused(tmp_path: Path) -> None:
    path = _write_ledger(tmp_path, [_event()])
    plan = plan_merge(
        [_row(id="brand_new", confounded=True, confound_reason=None)],
        path,
        registry=_registry(),
        cache=_cache(),
    )
    assert plan.rows[0].outcome == "REJECT"


def test_possible_duplicate_is_refused(tmp_path: Path) -> None:
    """Same subtype+chokepoint within a day under a different id is refused."""
    path = _write_ledger(tmp_path, [_event()])
    plan = plan_merge([_row(id="brand_new")], path, registry=_registry(), cache=_cache())
    assert plan.rows[0].outcome == "POSSIBLE_DUPLICATE"
    assert "existing_attack_2024" in plan.rows[0].reasons[0]


def test_cluster_id_set_to_a_different_value_is_a_conflict(tmp_path: Path) -> None:
    path = _write_ledger(tmp_path, [_event(cluster_id="red_sea_2025_resumption")])
    plan = _plan([_row(id="existing_attack_2024")], tmp_path)
    assert plan.rows[0].outcome == "CONFLICT"


def test_identity_mismatch_is_a_conflict(tmp_path: Path) -> None:
    """The old msc_aries misclassification: wrong chokepoint under a known id."""
    path = _write_ledger(
        tmp_path,
        [_event(id="msc_aries_seizure_2024", subtype="vessel_seizure", chokepoint_id="bab_el_mandeb", cluster_id="hormuz_seizures_2023_24")],
    )
    row = _row(
        id="msc_aries_seizure_2024",
        subtype="vessel_seizure",
        chokepoint_id="hormuz",
        cluster_id="hormuz_seizures_2023_24",
    )
    plan = _plan([row], tmp_path)
    assert plan.rows[0].outcome == "CONFLICT"
    assert any("chokepoint_id" in d for d in plan.rows[0].diffs)


def test_matching_event_is_unchanged(tmp_path: Path) -> None:
    path = _write_ledger(
        tmp_path,
        [
            _event(
                id="test_attack_2024",
                title="Test attack",
                confound_notes="related to the same campaign",
            )
        ],
    )
    plan = _plan([_row()], tmp_path)
    assert plan.rows[0].outcome == "UNCHANGED"


def test_owned_field_difference_is_an_update(tmp_path: Path) -> None:
    path = _write_ledger(tmp_path, [_event(id="test_attack_2024", actor_class="unknown", title="Test attack", confound_notes="related to the same campaign")])
    plan = _plan([_row()], tmp_path)
    assert plan.rows[0].outcome == "UPDATE"
    assert "actor_class" in plan.rows[0].updates


def test_seed_on_create_difference_is_info_not_update(tmp_path: Path) -> None:
    path = _write_ledger(
        tmp_path,
        [
            _event(
                id="test_attack_2024",
                title="A hand-written title",
                confound_notes="a hand-written note",
            )
        ],
    )
    plan = _plan([_row()], tmp_path)
    assert plan.rows[0].outcome == "UNCHANGED"
    assert any("seed-on-create" in line for line in plan.rows[0].info)
    assert "title" not in plan.rows[0].updates


def test_vessels_difference_is_an_update(tmp_path: Path) -> None:
    path = _write_ledger(tmp_path, [_event(id="test_attack_2024", vessels=["Old Name"])])
    plan = _plan([_row(vessels=["New Name"])], tmp_path)
    assert plan.rows[0].outcome == "UPDATE"
    assert plan.rows[0].updates["vessels"] == ("New Name",)


def test_omitted_vessels_leaves_the_ledger_list_alone(tmp_path: Path) -> None:
    """No `vessels` key in the row must never blank an existing list."""
    path = _write_ledger(tmp_path, [_event(id="test_attack_2024", vessels=["Hand Written"])])
    row = _row(id="test_attack_2024")
    assert "vessels" not in row
    plan = _plan([row], tmp_path)
    assert plan.rows[0].outcome == "UNCHANGED"
    assert "vessels" not in plan.rows[0].updates


def test_explicit_empty_vessels_clears_the_list(tmp_path: Path) -> None:
    path = _write_ledger(tmp_path, [_event(id="test_attack_2024", vessels=["Hand Written"])])
    plan = _plan([_row(vessels=[])], tmp_path)
    assert plan.rows[0].outcome == "UPDATE"
    assert plan.rows[0].updates["vessels"] == ()


def test_vessels_update_is_written_inline_and_preserves_the_file(tmp_path: Path) -> None:
    path = _write_ledger(tmp_path, [_event(id="test_attack_2024", vessels=["Old Name"])])
    plan = plan_merge(
        [_row(vessels=["Front Altair", "Kokuka Courageous"])],
        path,
        registry=_registry(),
        cache=_cache(),
    )
    apply_merge(plan, path, update_existing=True)
    text = path.read_text(encoding="utf-8")
    assert "vessels: [Front Altair, Kokuka Courageous]" in text
    reloaded = {e.id: e for e in load_ledger(path).events}
    assert reloaded["test_attack_2024"].vessels == ("Front Altair", "Kokuka Courageous")


def test_date_verified_flip_also_flips_verification_status(tmp_path: Path) -> None:
    path = _write_ledger(
        tmp_path,
        [_event(id="test_attack_2024", date_verified=False, verification_status="pending")],
    )
    plan = _plan([_row(date_verified=True)], tmp_path)
    assert plan.rows[0].outcome == "UPDATE"
    assert plan.rows[0].updates["date_verified"] is True
    assert plan.rows[0].updates["verification_status"] == "verified"


def test_rejected_status_is_not_resurrected_by_date_verified(tmp_path: Path) -> None:
    path = _write_ledger(
        tmp_path,
        [_event(id="test_attack_2024", date_verified=False, verification_status="rejected")],
    )
    plan = _plan([_row(date_verified=True)], tmp_path)
    assert "verification_status" not in plan.rows[0].updates


def test_date_verified_update_writes_both_lines(tmp_path: Path) -> None:
    path = _write_ledger(
        tmp_path,
        [_event(id="test_attack_2024", date_verified=False, verification_status="pending")],
    )
    apply_merge(_plan([_row(date_verified=True)], tmp_path), path, update_existing=True)
    text = path.read_text(encoding="utf-8")
    assert "date_verified: true" in text
    assert "verification_status: verified" in text
    reloaded = {e.id: e for e in load_ledger(path).events}
    assert reloaded["test_attack_2024"].date_verified is True
    assert reloaded["test_attack_2024"].verification_status.value == "verified"


def test_rows_are_ordered_by_occurred_at_then_id(tmp_path: Path) -> None:
    path = _write_ledger(tmp_path, [_event()])
    rows = [
        _row(id="zeta", date="2024-02-01", first_reported_at="2024-02-01T08:00:00Z"),
        _row(id="alpha", date="2024-03-01", first_reported_at="2024-03-01T08:00:00Z"),
        _row(id="beta", date="2024-02-01", first_reported_at="2024-02-01T09:00:00Z"),
    ]
    plan = plan_merge(rows, path, registry=_registry(), cache=_cache())
    assert [r.event_id for r in plan.rows] == ["beta", "zeta", "alpha"]


# ---------------------------------------------------------------------------
# apply / atomicity / idempotency
# ---------------------------------------------------------------------------


def test_apply_add_writes_and_replan_is_unchanged(tmp_path: Path) -> None:
    path = _write_ledger(tmp_path, [_event()])
    row = _new_row()
    plan = plan_merge([row], path, registry=_registry(), cache=_cache())
    assert plan.rows[0].outcome == "ADD"

    added, updated = apply_merge(plan, path, update_existing=False)
    assert (added, updated) == (1, 0)

    reloaded = load_ledger(path)
    assert {e.id for e in reloaded.events} == {"existing_attack_2024", "brand_new"}

    replan = plan_merge([row], path, registry=_registry(), cache=_cache())
    assert replan.rows[0].outcome == "UNCHANGED"


def test_add_block_preserves_the_original_file_prefix(tmp_path: Path) -> None:
    path = _write_ledger(tmp_path, [_event()])
    before = path.read_text(encoding="utf-8")
    row = _new_row()
    apply_merge(plan_merge([row], path, registry=_registry(), cache=_cache()), path, update_existing=False)
    after = path.read_text(encoding="utf-8")
    assert after.startswith(before.rstrip("\n"))


def test_add_block_is_block_style_sources_and_a_single_gap(tmp_path: Path) -> None:
    path = _write_ledger(tmp_path, [_event()])
    # Emulate the real ledger: the events list is followed by a comment section.
    body = path.read_text(encoding="utf-8").rstrip("\n")
    path.write_text(body + "\n\n# trailing section\nsanity_cases: []\n", encoding="utf-8")

    apply_merge(plan_merge([_new_row()], path, registry=_registry(), cache=_cache()), path, update_existing=False)
    out = path.read_text(encoding="utf-8")

    assert "\n\n\n" not in out  # no double blank line at the append boundary
    assert "\n\n# trailing section" in out
    new_block = out[out.index("- id: brand_new") :]
    assert "\n      - id: " in new_block  # block-style source entry
    assert "- {id:" not in new_block  # not PyYAML's default flow form


def test_atomic_failure_writes_nothing(tmp_path: Path) -> None:
    path = _write_ledger(tmp_path, [_event()])
    before = path.read_text(encoding="utf-8")
    rows = [
        _row(id="brand_new", date="2025-03-01", chokepoint_id="hormuz", subtype="vessel_seizure"),
        _row(id=""),  # a REJECT blocks the whole write
    ]
    plan = plan_merge(rows, path, registry=_registry(), cache=_cache())
    assert plan.blocked
    with pytest.raises(MergeBlocked):
        apply_merge(plan, path, update_existing=False)
    assert path.read_text(encoding="utf-8") == before


def test_update_existing_touches_only_owned_fields(tmp_path: Path) -> None:
    path = _write_ledger(
        tmp_path,
        [_event(id="test_attack_2024", cluster_id=None, actor_class="unknown", title="Hand title", confound_notes="Hand note", vessels=["Keep Me"])],
    )
    plan = _plan([_row()], tmp_path)
    assert plan.rows[0].outcome == "UPDATE"
    apply_merge(plan, path, update_existing=True)
    text = path.read_text(encoding="utf-8")
    assert "title: Hand title" in text
    assert "confound_notes: Hand note" in text
    assert "- Keep Me" in text
    assert "cluster_id: red_sea_2023_24" in text
    assert "actor_class: non_state_actor_militia" in text


def test_merge_makes_no_network_calls(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def _boom(*args, **kwargs):  # noqa: ANN002, ANN003
        raise AssertionError("merge must not touch the network")

    monkeypatch.setattr(socket, "socket", _boom)
    path = _write_ledger(tmp_path, [_event()])
    row = _new_row()
    plan = plan_merge([row], path, registry=_registry(), cache=_cache())
    assert plan.rows[0].outcome == "ADD"


# ---------------------------------------------------------------------------
# enrich (network mocked out)
# ---------------------------------------------------------------------------


def test_enrich_apply_writes_cache_without_guessing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    curation = tmp_path / "curation_x.yaml"
    curation.write_text(
        yaml.safe_dump({"rows": [{"id": "x", "source_urls": TWO_URLS}]}),
        encoding="utf-8",
    )
    calls: list[str] = []

    def fake_fetch(url: str, *, timeout: int = 20):
        calls.append(url)
        return enrich_mod.FetchResult(
            status="ok",
            url=normalize_url(url),
            original_url=url,
            title="Fetched title",
            title_source="og:title",
            publisher="Fetched Publisher",
            retrieved_at=RETRIEVED_AT,
        )

    monkeypatch.setattr(enrich_mod, "fetch_metadata", fake_fetch)
    cache_path = tmp_path / "sources_cache.yaml"
    results = enrich_mod.run_enrich([curation], apply=True, cache_path=cache_path)
    assert [r.status for r in results].count("ok") == 2
    assert len(calls) == 2

    cache = load_sources_cache(cache_path)
    assert len(cache) == 2
    assert all(entry.retrieved_at == RETRIEVED_AT for entry in cache.values())
    assert all(entry.retrieval_method == "fetch" for entry in cache.values())


def test_enrich_dry_run_does_not_write(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    curation = tmp_path / "curation_x.yaml"
    curation.write_text(yaml.safe_dump({"rows": [{"id": "x", "source_urls": TWO_URLS}]}), encoding="utf-8")
    monkeypatch.setattr(
        enrich_mod,
        "fetch_metadata",
        lambda url, *, timeout=20: enrich_mod.FetchResult(
            status="ok", url=normalize_url(url), original_url=url, title="T", retrieved_at=RETRIEVED_AT
        ),
    )
    cache_path = tmp_path / "sources_cache.yaml"
    enrich_mod.run_enrich([curation], apply=False, cache_path=cache_path)
    assert not cache_path.exists()


# ---------------------------------------------------------------------------
# loader / report checks and independence
# ---------------------------------------------------------------------------


def test_find_campaign_without_cluster_lists_campaign_events() -> None:
    from tremor.ledger.models import LedgerEvent

    no_cluster = _event(id="a", campaign_id="red_sea_2023_24", cluster_id=None)
    with_cluster = _event(id="b", campaign_id="red_sea_2023_24", cluster_id="red_sea_2023_24")
    events = [LedgerEvent.model_validate(no_cluster), LedgerEvent.model_validate(with_cluster)]
    assert find_campaign_without_cluster(events) == ["a"]


def test_beachhead_event_without_cluster_blocks_the_report() -> None:
    from tremor.ledger.models import LedgerEvent

    bad = LedgerEvent.model_validate(_event(id="bad", subtype="vessel_attack", campaign_id="red_sea_2023_24", cluster_id=None))
    assert assert_beachhead_has_cluster([bad]) == ["bad"]


def test_non_beachhead_event_without_cluster_does_not_block() -> None:
    from tremor.ledger.models import LedgerEvent

    ok = LedgerEvent.model_validate(
        _event(id="ok", subtype="carrier_route_suspension", campaign_id="red_sea_2023_24", cluster_id=None)
    )
    assert assert_beachhead_has_cluster([ok]) == []


def test_four_red_sea_events_are_one_independent_cluster() -> None:
    ids = ["galaxy_leader", "rubymar", "tutor", "sounion"]
    cluster_of = {event_id: "red_sea_2023_24" for event_id in ids}
    n_independent, n_lacking = independent_analog_count(ids, cluster_of)
    assert n_independent == 1
    assert n_lacking == 0
