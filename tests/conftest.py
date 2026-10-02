"""Shared fixtures. Every test gets a fresh in-memory DuckDB with migrations applied."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import duckdb
import pytest
import yaml

from tremor.config.scope import Scope, load_scope
from tremor.db.append import make_temporal
from tremor.db.connection import apply_migrations

REPO_ROOT = Path(__file__).resolve().parents[1]

T0 = datetime(2019, 6, 14, 12, 0, tzinfo=UTC)
KNOWN = datetime(2019, 6, 14, 18, 0, tzinfo=UTC)


@pytest.fixture
def con() -> duckdb.DuckDBPyConnection:
    connection = duckdb.connect(":memory:")
    apply_migrations(connection)
    yield connection
    connection.close()


@pytest.fixture(scope="session")
def scope() -> Scope:
    return load_scope(REPO_ROOT / "config" / "scope.yaml")


@pytest.fixture
def temporal():
    return make_temporal(valid_from=T0, known_at=KNOWN)


@pytest.fixture
def scope_yaml() -> dict:
    return yaml.safe_load((REPO_ROOT / "config" / "scope.yaml").read_text(encoding="utf-8"))


@pytest.fixture
def now() -> datetime:
    return datetime.now(UTC)
