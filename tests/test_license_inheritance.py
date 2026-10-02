"""Rule 3a: derived data inherits the MOST restrictive license class of its inputs."""

from __future__ import annotations

import pytest

from tremor.db.license import LicenseTracker, LicenseViolation, derive_license
from tremor.schemas.common import LicenseClass, most_restrictive

ALL = [
    LicenseClass.COMMERCIAL_OK,
    LicenseClass.RESEARCH_ONLY,
    LicenseClass.ACADEMIC_NONCOMMERCIAL,
]


def test_restrictiveness_ordering() -> None:
    assert most_restrictive([LicenseClass.COMMERCIAL_OK, LicenseClass.RESEARCH_ONLY]) is (
        LicenseClass.RESEARCH_ONLY
    )
    assert (
        most_restrictive([LicenseClass.RESEARCH_ONLY, LicenseClass.ACADEMIC_NONCOMMERCIAL])
        is LicenseClass.ACADEMIC_NONCOMMERCIAL
    )
    assert most_restrictive([LicenseClass.COMMERCIAL_OK]) is LicenseClass.COMMERCIAL_OK


@pytest.mark.parametrize("academic", [True, False])
@pytest.mark.parametrize("research", [True, False])
def test_single_noncommercial_input_contaminates(academic: bool, research: bool) -> None:
    inputs = [LicenseClass.COMMERCIAL_OK]
    if research:
        inputs.append(LicenseClass.RESEARCH_ONLY)
    if academic:
        inputs.append(LicenseClass.ACADEMIC_NONCOMMERCIAL)
    audit = derive_license("derived", inputs)
    if academic:
        assert audit.license_class is LicenseClass.ACADEMIC_NONCOMMERCIAL
    elif research:
        assert audit.license_class is LicenseClass.RESEARCH_ONLY
    else:
        assert audit.license_class is LicenseClass.COMMERCIAL_OK
    assert audit.publishable is (not (academic or research))


def test_derive_license_rejects_empty_inputs() -> None:
    with pytest.raises(LicenseViolation):
        derive_license("orphan", [])


def test_tracker_matches_derive_license() -> None:
    tracker = LicenseTracker("score_run").add_inputs(ALL)
    audit = tracker.resolve()
    assert audit.license_class is LicenseClass.ACADEMIC_NONCOMMERCIAL
    assert audit.inputs == tuple(ALL)
    assert not audit.publishable


def test_tracker_is_cumulative_not_last_wins() -> None:
    """Order must not matter: adding a permissive input last cannot loosen the class."""
    tracker = LicenseTracker("t")
    tracker.add_input(LicenseClass.RESEARCH_ONLY)
    tracker.add_input(LicenseClass.COMMERCIAL_OK)
    assert tracker.resolve().license_class is LicenseClass.RESEARCH_ONLY


def test_price_bar_research_only_taints_derived_reaction() -> None:
    """M2 shape: yfinance prices are research_only, so reactions over them cannot publish."""
    prices = derive_license("price_bar", [LicenseClass.RESEARCH_ONLY])
    reaction = derive_license("reaction", [prices.license_class, LicenseClass.COMMERCIAL_OK])
    assert reaction.license_class is LicenseClass.RESEARCH_ONLY
    assert reaction.publishable is False
