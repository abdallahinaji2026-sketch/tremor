"""Rules 1 + 2: append-only writes, supersedes corrections, and the temporal triple."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest

from tremor.db.append import AppendOnlyViolation, append_rows, make_temporal, supersede
from tremor.db.bitemporal import (
    BitemporalError,
    as_known_at,
    current_rows,
    known_at,
    require_provenance_columns,
    require_temporal_columns,
    stamp,
    stamp_for_observation,
    world_valid_at,
)

#: Fixed instants shared across the temporal tests.
T0 = datetime(2019, 6, 14, 12, 0, tzinfo=UTC)
KNOWN = datetime(2019, 6, 14, 18, 0, tzinfo=UTC)

FAR = datetime(9999, 12, 31, tzinfo=UTC)


def _event_row(**overrides):
    row = {
        "id": "evt-001",
        "event_type": "chokepoint_disruption",
        "subtype": "vessel_seizure",
        "chokepoint_id": "hormuz",
        "first_reported_at": T0,
        "first_reported_precision": "minute",
        "verification_status": "pending",
        "license_class": "research_only",
        "valid_from": T0,
        "valid_to": FAR,
        "known_at": KNOWN,
        "pipeline_run_id": "run-1",
        "source_ids": ["src-1", "src-2"],
    }
    row.update(overrides)
    return row


# -- rule 2: bitemporal ------------------------------------------------------------------


def test_stamp_normalises_to_utc() -> None:
    naive = datetime(2019, 6, 14, 12, 0)
    result = stamp(valid_from=naive, known_at=naive)
    assert result.valid_from.tzinfo is UTC


def test_stamp_rejects_inverted_validity() -> None:
    with pytest.raises(BitemporalError):
        stamp(valid_from=T0, valid_to=T0 - timedelta(days=1), known_at=KNOWN)


def test_stamp_rejects_knowing_the_future() -> None:
    with pytest.raises(BitemporalError):
        stamp(valid_from=T0, known_at=T0 - timedelta(days=5))


def test_stamp_allows_knowing_later_than_true() -> None:
    result = stamp(valid_from=T0, known_at=T0 + timedelta(days=30))
    assert result.valid_to == FAR


def test_world_valid_at_window() -> None:
    assert world_valid_at(valid_from=T0, valid_to=FAR, as_of=T0)
    assert not world_valid_at(valid_from=T0, valid_to=FAR, as_of=T0 - timedelta(seconds=1))


def test_known_at_guard_blocks_lookahead() -> None:
    assert known_at(known_at_ts=KNOWN, as_of=KNOWN)
    assert not known_at(known_at_ts=KNOWN + timedelta(days=1), as_of=KNOWN)


def test_as_known_at_drops_later_knowledge() -> None:
    row = {"id": "x", "known_at": KNOWN + timedelta(days=90), "value": 1}
    assert "known_at" not in as_known_at(row, as_of=KNOWN)


def test_stamp_for_observation_accepts_a_plain_date() -> None:
    """Regression: a `date` must convert via datetime.combine, not a nonexistent helper."""
    result = stamp_for_observation(date(2019, 6, 14), known_at=KNOWN)
    assert result.valid_from == datetime(2019, 6, 14, 0, 0, tzinfo=UTC)
    assert result.valid_from.tzinfo is not None


def test_stamp_for_observation_accepts_a_datetime() -> None:
    result = stamp_for_observation(T0, known_at=KNOWN)
    assert result.valid_from == T0


def test_stamp_for_observation_date_and_datetime_agree() -> None:
    from_date = stamp_for_observation(date(2019, 6, 14), known_at=KNOWN)
    from_dt = stamp_for_observation(datetime(2019, 6, 14, tzinfo=UTC), known_at=KNOWN)
    assert from_date.valid_from == from_dt.valid_from


def test_require_column_helpers_return_missing() -> None:
    assert require_temporal_columns(["id", "valid_from"]) == ["valid_to", "known_at"]
    assert require_provenance_columns(["id", "license_class"]) == ["source_ids", "pipeline_run_id"]
    assert require_temporal_columns(["valid_from", "valid_to", "known_at"]) == []


# -- rule 1: append-only -----------------------------------------------------------------


def test_append_writes_row(con) -> None:
    assert append_rows(con, "event", [_event_row()]) == 1
    assert con.execute("SELECT count(*) FROM event").fetchone()[0] == 1


def test_append_is_idempotent(con) -> None:
    append_rows(con, "event", [_event_row()])
    assert append_rows(con, "event", [_event_row()]) == 0
    assert con.execute("SELECT count(*) FROM event").fetchone()[0] == 1


def test_correction_is_a_new_row_not_an_update(con) -> None:
    append_rows(con, "event", [_event_row()])
    corrected = _event_row(id="evt-002", chokepoint_id="bab_el_mandeb")
    assert (
        supersede(con, "event", old_id="evt-001", new_row=corrected, temporal=make_temporal(T0, KNOWN)) == 1
    )
    rows = con.execute("SELECT id, supersedes_id FROM event ORDER BY id").fetchall()
    assert rows == [("evt-001", None), ("evt-002", "evt-001")]
    # the original row is still physically present: nothing was overwritten
    assert con.execute("SELECT chokepoint_id FROM event WHERE id = 'evt-001'").fetchone()[0] == "hormuz"


def test_superseding_requires_explicit_flag(con) -> None:
    append_rows(con, "event", [_event_row()])
    with pytest.raises(AppendOnlyViolation):
        append_rows(con, "event", [_event_row(id="evt-002", supersedes_id="evt-001")])


def test_unknown_table_is_refused(con) -> None:
    with pytest.raises(AppendOnlyViolation):
        append_rows(con, "not_a_table", [_event_row()])


def test_missing_provenance_is_refused(con) -> None:
    row = _event_row()
    row.pop("license_class")
    with pytest.raises(AppendOnlyViolation):
        append_rows(con, "event", [row])


def test_missing_temporal_is_refused(con) -> None:
    row = _event_row()
    row.pop("known_at")
    with pytest.raises(AppendOnlyViolation):
        append_rows(con, "event", [row])


def test_every_table_carries_temporal_and_provenance_columns(con) -> None:
    from tremor.db.append import APPEND_ONLY_TABLES
    from tremor.db.connection import table_columns

    for table in sorted(APPEND_ONLY_TABLES):
        cols = table_columns(con, table)
        assert require_temporal_columns(cols) == [], table
        assert require_provenance_columns(cols) == [], table


def test_current_rows_filters_on_both_axes() -> None:
    now = datetime.now(UTC)
    rows = [
        {"valid_from": now - timedelta(days=1), "valid_to": now + timedelta(days=1), "known_at": now},
        {
            "valid_from": now - timedelta(days=1),
            "valid_to": now + timedelta(days=1),
            "known_at": now - timedelta(days=1),
        },
    ]
    assert len(current_rows(rows, as_of=now)) == 2
    assert len(current_rows(rows, as_of=now - timedelta(days=2))) == 0
