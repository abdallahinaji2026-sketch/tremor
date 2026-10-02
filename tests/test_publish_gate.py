"""Rule 3b: the publish step refuses anything not commercial_ok."""

from __future__ import annotations

import duckdb
import pytest

from tremor.db.license import PublishRefused, assert_publishable
from tremor.schemas.common import LicenseClass, is_publishable


def test_commercial_ok_passes() -> None:
    assert_publishable([{"id": "a", "license_class": "commercial_ok"}], label="score_run")


@pytest.mark.parametrize(
    "bad", ["research_only", "academic_noncommercial", None, "", "unrestricted", "public_domain"]
)
def test_non_commercial_is_refused(bad: str | None) -> None:
    with pytest.raises(PublishRefused):
        assert_publishable([{"id": "x", "license_class": bad}], label="score_run")


def test_refusal_names_every_offender() -> None:
    rows = [
        {"id": "ok", "license_class": "commercial_ok"},
        {"id": "bad-1", "license_class": "research_only"},
        {"id": "bad-2", "license_class": "academic_noncommercial"},
    ]
    with pytest.raises(PublishRefused) as exc:
        assert_publishable(rows, label="reaction")
    message = str(exc.value)
    assert "bad-1" in message
    assert "bad-2" in message
    assert "2" in message


def test_gate_is_all_or_nothing() -> None:
    """One bad row blocks the batch; partial publication is not offered."""
    rows = [{"id": f"r{i}", "license_class": "commercial_ok"} for i in range(5)]
    rows.append({"id": "poison", "license_class": "research_only"})
    with pytest.raises(PublishRefused):
        assert_publishable(rows)


def test_publishable_set_is_exactly_commercial_ok() -> None:
    assert is_publishable(LicenseClass.COMMERCIAL_OK)
    assert not is_publishable(LicenseClass.RESEARCH_ONLY)
    assert not is_publishable(LicenseClass.ACADEMIC_NONCOMMERCIAL)


def test_publication_log_constrains_license_in_sql(con) -> None:
    """Belt and braces: the table itself refuses a non-commercial row."""
    with pytest.raises(duckdb.ConstraintException):
        con.execute(
            """
            INSERT INTO publication_log
                (id, target, license_class, published_at, pipeline_run_id,
                 valid_from, valid_to, known_at, source_ids)
            VALUES ('p1', 'score_run/1', 'research_only', now(), 'run-1',
                    now(), TIMESTAMP '9999-12-31 00:00:00', now(), ['s1'])
            """
        )
