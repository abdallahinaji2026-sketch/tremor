from __future__ import annotations

from pathlib import Path
import duckdb

DB_PATH = Path(__file__).resolve().parents[2] / "tremor.duckdb"


def get_conn() -> duckdb.DuckDBPyConnection:
    conn = duckdb.connect(str(DB_PATH))
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS event_status_overrides (
            event_id VARCHAR PRIMARY KEY,
            status VARCHAR NOT NULL,
            updated_at VARCHAR NOT NULL
        );
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS market_snapshots (
            symbol VARCHAR PRIMARY KEY,
            name VARCHAR NOT NULL,
            asset_class VARCHAR NOT NULL,
            price DOUBLE NOT NULL,
            change_pct DOUBLE NOT NULL,
            unit VARCHAR NOT NULL,
            sparkline_json VARCHAR NOT NULL,
            feed_status VARCHAR NOT NULL,
            updated_at VARCHAR NOT NULL
        );
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS news_items (
            id VARCHAR PRIMARY KEY,
            title VARCHAR NOT NULL,
            source VARCHAR NOT NULL,
            link VARCHAR NOT NULL,
            published_at VARCHAR NOT NULL
        );
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS action_logs (
            id VARCHAR PRIMARY KEY,
            actor VARCHAR NOT NULL,
            action_type VARCHAR NOT NULL,
            target_id VARCHAR NOT NULL,
            detail VARCHAR NOT NULL,
            created_at VARCHAR NOT NULL
        );
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS entity_resolutions (
            canonical_object_pk VARCHAR PRIMARY KEY,
            winner_object_pk VARCHAR NOT NULL,
            other_object_pks_json VARCHAR NOT NULL,
            label VARCHAR NOT NULL,
            confidence DOUBLE NOT NULL,
            status VARCHAR NOT NULL,
            updated_at VARCHAR NOT NULL
        );
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS ontology_edits (
            object_id VARCHAR NOT NULL,
            property_key VARCHAR NOT NULL,
            value_json VARCHAR NOT NULL,
            conflict_strategy VARCHAR NOT NULL,
            updated_by VARCHAR NOT NULL,
            updated_at VARCHAR NOT NULL,
            PRIMARY KEY (object_id, property_key)
        );
        """
    )
    return conn


def log_action(actor: str, action_type: str, target_id: str, detail: str) -> None:
    from datetime import datetime, timezone
    import uuid

    conn = get_conn()
    try:
        conn.execute(
            "INSERT INTO action_logs (id, actor, action_type, target_id, detail, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            [
                f"ACT-{uuid.uuid4().hex[:8].upper()}",
                actor,
                action_type,
                target_id,
                detail,
                datetime.now(timezone.utc).isoformat(),
            ],
        )
    finally:
        conn.close()


def get_action_logs(limit: int = 50) -> list[dict]:
    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT id, actor, action_type, target_id, detail, created_at FROM action_logs ORDER BY created_at DESC LIMIT ?",
            [limit],
        ).fetchall()
        return [
            {
                "id": r[0],
                "actor": r[1],
                "action_type": r[2],
                "target_id": r[3],
                "detail": r[4],
                "created_at": r[5],
            }
            for r in rows
        ]
    finally:
        conn.close()
