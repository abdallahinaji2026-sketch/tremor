"""Rule 6: output schemas carry no advisory or user-state fields. CI fails if one appears."""

from __future__ import annotations

import importlib
import pkgutil

import pytest
from pydantic import BaseModel

from tremor.db.connection import MIGRATIONS_DIR, connect
from tremor.schemas import forbidden

SCHEMA_PACKAGE = "tremor.schemas"


def _iter_models(namespace: dict[str, object]) -> list[tuple[str, type[BaseModel]]]:
    found: list[tuple[str, type[BaseModel]]] = []
    for name, obj in namespace.items():
        if isinstance(obj, type) and issubclass(obj, BaseModel) and obj is not BaseModel:
            found.append((name, obj))
    return found


def _all_schema_models() -> list[tuple[str, type[BaseModel]]]:
    models: list[tuple[str, type[BaseModel]]] = []
    package = importlib.import_module(SCHEMA_PACKAGE)
    for _, mod_name, _ in pkgutil.walk_packages(package.__path__, prefix=f"{SCHEMA_PACKAGE}."):
        module = importlib.import_module(mod_name)
        models.extend(_iter_models(vars(module)))
    # de-duplicate by class identity
    seen: set[int] = set()
    unique: list[tuple[str, type[BaseModel]]] = []
    for name, cls in models:
        if id(cls) in seen:
            continue
        seen.add(id(cls))
        unique.append((name, cls))
    return unique


ALL_MODELS = _all_schema_models()


def test_schemas_were_discovered() -> None:
    """Guard against the walker silently finding nothing and passing vacuously."""
    names = {name for name, _ in ALL_MODELS}
    assert {"Event", "ExposureEdge", "Reaction", "AnalogLink", "ScoreRun", "SeverityScore"} <= names


@pytest.mark.parametrize(("schema_name", "model"), ALL_MODELS, ids=[n for n, _ in ALL_MODELS])
def test_no_advisory_fields_in_schema(schema_name: str, model: type[BaseModel]) -> None:
    offenders = [f for f in model.model_fields if forbidden.is_forbidden_field(f)]
    assert not offenders, (
        f"{schema_name} declares advisory/user-state field(s) {offenders}. "
        "Tremor publishes impersonal, non-advisory research only. See CUT.md."
    )


def test_no_advisory_columns_in_schema_sql() -> None:
    """Same rule at the storage layer: a column named `expected_direction` is a defect."""
    offenders: list[str] = []
    for script in sorted(MIGRATIONS_DIR.glob("*.sql")):
        for raw_line in script.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("--"):
                continue
            token = line.split()[0].strip("(),").lower()
            if forbidden.is_forbidden_column(token):
                offenders.append(f"{script.name}: {line}")
    assert not offenders, f"advisory columns found in migrations: {offenders}"


def test_denylist_itself_catches_obvious_violations() -> None:
    for name in (
        "action",
        "target_price",
        "position_size",
        "expected_direction",
        "recommendation",
        "user_id",
        "Buy",
    ):
        assert forbidden.is_forbidden_field(name), f"{name} should be denied"


def test_denylist_does_not_catch_legitimate_fields() -> None:
    for name in (
        "car",
        "car_t_stat",
        "observed_sign",
        "severity",
        "exposure_confidence",
        "channel",
        "path_hops",
        "sample_size",
        "license_class",
    ):
        assert not forbidden.is_forbidden_field(name), f"{name} should be allowed"


def test_migrations_contain_no_advisory_column() -> None:
    con = connect()
    from tremor.db.connection import known_tables

    offenders: list[str] = []
    for table in known_tables(con):
        cols = con.execute(
            "SELECT column_name FROM information_schema.columns WHERE table_name = ?", [table]
        ).fetchall()
        for (col,) in cols:
            if forbidden.is_forbidden_column(col):
                offenders.append(f"{table}.{col}")
    assert not offenders, f"advisory columns present in the live catalog: {offenders}"
