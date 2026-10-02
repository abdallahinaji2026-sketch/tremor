"""Academic data (Bloomberg / WRDS) is firewalled: separate dir, separate DB, never published."""

from __future__ import annotations

from pathlib import Path

import pytest

from tremor.db.connection import (
    FIREWALL_DIR,
    FIREWALLED_DUCKDB_FILES,
    FirewallViolation,
    connect,
    is_firewalled_path,
    known_tables,
)
from tremor.db.license import assert_no_academic_source


def test_firewall_directory_exists_and_is_gitignored() -> None:
    assert FIREWALL_DIR.is_dir()
    ignore = (FIREWALL_DIR.parents[1] / ".gitignore").read_text(encoding="utf-8")
    assert "data/FIREWALL/" in ignore


def test_connect_refuses_the_academic_duckdb() -> None:
    with pytest.raises(FirewallViolation):
        connect(Path(FIREWALL_DIR / "academic.duckdb"))


def test_firewalled_paths_are_detected() -> None:
    assert is_firewalled_path(FIREWALL_DIR / "wrds_factors.parquet")
    assert is_firewalled_path(FIREWALL_DIR / "nested" / "bloomberg_2020.csv")
    assert is_firewalled_path("academic.duckdb")
    assert not is_firewalled_path("data/curated/event.parquet")
    assert not is_firewalled_path("data/derived/tremor.duckdb")


def test_assert_no_academic_source_blocks_firewalled_ids() -> None:
    with pytest.raises(FirewallViolation):
        assert_no_academic_source(["wrds/return_factors"], [])
    with pytest.raises(FirewallViolation):
        assert_no_academic_source(["bloomberg_ticker_map"], [])


def test_assert_no_academic_source_blocks_firewalled_paths() -> None:
    with pytest.raises(FirewallViolation):
        assert_no_academic_source([], [FIREWALL_DIR / "wrds.csv"])


def test_public_sources_pass_the_academic_check() -> None:
    assert_no_academic_source(["gdelt-20190614-1200", "reuters-2019-06-14"], ["data/curated/price.csv"])


def test_no_published_table_references_the_firewalled_directory() -> None:
    """CI's headline firewall test: the live catalog must be free of academic references."""
    con = connect()
    offenders: list[str] = []
    for table in known_tables(con):
        rows = con.execute(f'SELECT * FROM "{table}"').fetchall()
        columns = [d[0] for d in con.description]
        for row in rows:
            for col, value in zip(columns, row, strict=True):
                text = str(value)
                if "FIREWALL" in text or text in FIREWALLED_DUCKDB_FILES:
                    offenders.append(f"{table}.{col}={text}")
    assert not offenders, f"published table references firewalled academic data: {offenders}"


def test_scope_declares_the_firewall(scope) -> None:
    assert "data/FIREWALL" in scope.firewall_directories
    assert "academic.duckdb" in scope.firewall_duckdb_files
    assert scope.raw["firewall"]["fail_ci_if_referenced"] is True
