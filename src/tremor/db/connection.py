"""DuckDB access.

Layering (assumption, M1): Parquet under `data/curated/` is the system of record.
This DuckDB catalog is a rebuildable projection over it; `data/derived/` is disposable.
Academic/Bloomberg-WRDS data lives in a separate directory and a separate DuckDB file
and must never be attached here.
"""

from __future__ import annotations

import os
from functools import lru_cache
from importlib import resources
from pathlib import Path

import duckdb

REPO_ROOT = Path(__file__).resolve().parents[3]
DATA_DIR = REPO_ROOT / "data"
CURATED_DIR = DATA_DIR / "curated"
DERIVED_DIR = DATA_DIR / "derived"
FIREWALL_DIR = DATA_DIR / "FIREWALL"

#: DuckDB files that hold firewalled academic data. Attaching one is a CI failure.
FIREWALLED_DUCKDB_FILES: frozenset[str] = frozenset({"academic.duckdb"})

MIGRATIONS_DIR = REPO_ROOT / "migrations"


class FirewallViolation(RuntimeError):
    """Raised when firewalled academic data is referenced from published code paths."""


def _ensure_dirs() -> None:
    for path in (DATA_DIR, CURATED_DIR, DERIVED_DIR):
        path.mkdir(parents=True, exist_ok=True)
    FIREWALL_DIR.mkdir(parents=True, exist_ok=True)
    (FIREWALL_DIR / "README.md").write_text(
        "Firewalled academic data (Bloomberg / WRDS).\n"
        "Nothing in this directory may be read by published Tremor code.\n"
        "`tests/test_firewall_isolation.py` fails CI if a published table references it.\n"
    )


@lru_cache(maxsize=1)
def connect(
    db_path: Path | str | None = None,
    read_only: bool = False,
) -> duckdb.DuckDBPyConnection:
    """Open the derived DuckDB catalog and apply migrations once."""
    _ensure_dirs()
    target = Path(db_path) if db_path is not None else DERIVED_DIR / "tremor.duckdb"
    if target.name in FIREWALLED_DUCKDB_FILES:
        raise FirewallViolation(f"refusing to open firewalled database: {target.name}")
    target.parent.mkdir(parents=True, exist_ok=True)

    con = duckdb.connect(str(target), read_only=read_only)
    if not read_only:
        apply_migrations(con)
    return con


def apply_migrations(con: duckdb.DuckDBPyConnection) -> list[str]:
    """Apply migrations/*.sql in filename order. Idempotent: re-running is a no-op."""
    applied: list[str] = []
    for script in sorted(MIGRATIONS_DIR.glob("*.sql")):
        con.execute(script.read_text(encoding="utf-8"))
        con.execute(
            "INSERT INTO schema_migration (version) VALUES (?) ON CONFLICT DO NOTHING",
            [script.stem],
        )
        applied.append(script.stem)
    return applied


def attach_parquet(con: duckdb.DuckDBPyConnection, name: str, parquet_dir: Path) -> str:
    """Register a curated Parquet directory as a view. Rebuildable, never authoritative."""
    files = sorted(parquet_dir.rglob("*.parquet"))
    if not files:
        return ""
    pattern = str(parquet_dir / "**" / "*.parquet")
    con.execute(
        f'CREATE OR REPLACE VIEW "{name}" AS '
        f"SELECT * FROM read_parquet('{pattern}', hive_partitioning=true)"
    )
    return name


def table_columns(con: duckdb.DuckDBPyConnection, table: str) -> list[str]:
    rows = con.execute(
        "SELECT column_name FROM information_schema.columns WHERE table_name = ? ORDER BY ordinal_position",
        [table],
    ).fetchall()
    return [r[0] for r in rows]


def known_tables(con: duckdb.DuckDBPyConnection) -> list[str]:
    rows = con.execute(
        "SELECT table_name FROM information_schema.tables WHERE table_schema = 'main' ORDER BY table_name"
    ).fetchall()
    return [r[0] for r in rows]


def is_firewalled_path(path: Path | str) -> bool:
    """True if a path lives inside the firewalled academic directory."""
    resolved = Path(path).resolve()
    if resolved.parent == FIREWALL_DIR or FIREWALL_DIR in resolved.parents:
        return True
    return resolved.name in FIREWALLED_DUCKDB_FILES


def env_flag(name: str, default: bool = False) -> bool:
    return os.environ.get(name, str(default)).lower() in {"1", "true", "yes"}


__all__ = [
    "CURATED_DIR",
    "DATA_DIR",
    "DERIVED_DIR",
    "FIREWALL_DIR",
    "FIREWALLED_DUCKDB_FILES",
    "MIGRATIONS_DIR",
    "FirewallViolation",
    "apply_migrations",
    "attach_parquet",
    "connect",
    "env_flag",
    "is_firewalled_path",
    "known_tables",
    "resources",
    "table_columns",
]
