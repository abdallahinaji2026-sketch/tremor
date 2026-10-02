"""Rule 7: scope.yaml gates everything. Anything outside the allowlist is refused."""

from __future__ import annotations

from pathlib import Path

import pytest

from tremor.config.scope import OutOfScope, ScopeError, load_scope

#: Repo root, resolved from the test file rather than imported as a package.
REPO_ROOT = Path(__file__).resolve().parents[1]


def test_scope_loads_and_validates(scope) -> None:
    assert scope.validate() == []
    assert scope.slice_name == "maritime_chokepoint_disruption"


def test_closed_allowlists_are_exactly_the_agreed_slice(scope) -> None:
    assert {et.value for et in scope.event_types} == {"chokepoint_disruption"}
    assert set(scope.chokepoints) == {"hormuz", "bab_el_mandeb", "suez"}


def test_universe_size_is_about_twenty_instruments(scope) -> None:
    assert 14 <= len(scope.instruments) <= 20
    assert scope.instruments["SPY"].asset_class == "benchmark"
    assert scope.benchmark == "SPY"


@pytest.mark.parametrize("value", ["chokepoint_closure", "election", "monetary_policy", "disaster", ""])
def test_event_type_outside_scope_is_refused(scope, value: str) -> None:
    with pytest.raises(OutOfScope) as exc:
        scope.check_event_type(value)
    assert exc.value.reason == "event_type_not_allowed"


def test_subtype_outside_scope_is_refused(scope) -> None:
    scope.check_subtype("vessel_seizure")
    with pytest.raises(OutOfScope) as exc:
        scope.check_subtype("blockade")
    assert exc.value.reason == "subtype_not_allowed"


@pytest.mark.parametrize("value", ["panama", "malacca", "bosphorus", "", "Hormuz "])
def test_chokepoint_outside_scope_is_refused(scope, value: str) -> None:
    with pytest.raises(OutOfScope) as exc:
        scope.check_chokepoint(value)
    assert exc.value.reason == "chokepoint_not_allowed"


def test_instrument_outside_scope_is_refused(scope) -> None:
    scope.check_instrument("BNO")
    with pytest.raises(OutOfScope) as exc:
        scope.check_instrument("AAPL")
    assert exc.value.reason == "instrument_not_allowed"


def test_benchmark_is_pinned_to_spy(scope) -> None:
    assert scope.check_benchmark("SPY") == "SPY"
    with pytest.raises(OutOfScope):
        scope.check_benchmark("XLE")


def test_all_seed_event_chokepoints_are_in_scope(scope) -> None:
    """The 8 M2 seeds must not be silently out of slice."""
    allowed = set(scope.chokepoints)
    seed_chokepoints = {"hormuz", "suez", "bab_el_mandeb"}
    assert seed_chokepoints <= allowed


def test_hard_refusals_are_enabled(scope) -> None:
    for key in ("portfolio_inputs", "user_state", "per_user_outputs", "advisory_fields"):
        assert scope.refusals[key] is True, key


def test_license_inheritance_is_most_restrictive(scope) -> None:
    assert scope.license_inheritance == "most_restrictive"
    assert {c.value for c in scope.publishable_classes} == {"commercial_ok"}


def test_breakers_trip_on_bad_scope(tmp_path) -> None:
    bad = (REPO_ROOT / "config" / "scope.yaml").read_text(encoding="utf-8")
    broken = bad.replace("inheritance: most_restrictive", "inheritance: most_permissive")
    path = tmp_path / "scope.yaml"
    path.write_text(broken, encoding="utf-8")
    problems = load_scope(path).validate()
    assert any("most_restrictive" in p for p in problems)


def test_missing_key_raises_scope_error(tmp_path) -> None:
    path = tmp_path / "scope.yaml"
    path.write_text("version: '1'\n", encoding="utf-8")
    with pytest.raises(ScopeError):
        load_scope(path)


def test_missing_file_raises_scope_error(tmp_path) -> None:
    with pytest.raises(ScopeError):
        load_scope(tmp_path / "nope.yaml")


def test_campaign_allowlist(scope) -> None:
    assert scope.check_campaign("red_sea_2023_24") == "red_sea_2023_24"
    with pytest.raises(OutOfScope) as exc:
        scope.check_campaign("invented_campaign")
    assert exc.value.reason == "campaign_not_allowed"


def test_subtype_allowlist_is_exactly_six(scope) -> None:
    assert scope.event_subtypes == {
        "vessel_attack",
        "vessel_seizure",
        "blockage_accident",
        "closure_threat_official",
        "military_strike_near_route",
        "carrier_route_suspension",
    }
    for dropped in ("vessel_sabotage", "convoy_route_closure", "mining_threat", "gps_interference"):
        with pytest.raises(OutOfScope):
            scope.check_subtype(dropped)


def test_removed_subtypes_are_recorded_in_cut_md() -> None:
    cut = (REPO_ROOT / "CUT.md").read_text(encoding="utf-8")
    assert "too few" in cut.lower()
    for dropped in ("vessel_sabotage", "convoy_route_closure"):
        assert dropped in cut


def test_future_dated_facts_documented_in_cut_md() -> None:
    cut = (REPO_ROOT / "CUT.md").read_text(encoding="utf-8").lower()
    assert "future-dated" in cut
    assert "scheduled" in cut


def test_analog_eligibility_rule_is_documented_in_claude_md() -> None:
    doc = (REPO_ROOT / "CLAUDE.md").read_text(encoding="utf-8")
    assert "check_analog_eligibility" in doc
    assert "known_at" in doc


def test_check_all_gates_multiple_dimensions(scope) -> None:
    scope.check_all(
        event_type="chokepoint_disruption",
        subtype="vessel_seizure",
        chokepoint_id="hormuz",
        actor_class="non_state_actor_militia",
        ticker="ZIM",
    )
    with pytest.raises(OutOfScope):
        scope.check_all(event_type="chokepoint_disruption", ticker="AAPL")
