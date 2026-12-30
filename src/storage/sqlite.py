"""Persistência local simples. Rodar de novo no mesmo dia gera um novo snapshot."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    captured_at TEXT NOT NULL,
    query TEXT NOT NULL,
    sample_size INTEGER NOT NULL,
    price_min TEXT,
    price_median TEXT,
    price_max TEXT,
    payload_json TEXT NOT NULL
);
"""


class SnapshotStore:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.executescript(SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def save_snapshot(self, snapshot: dict[str, Any]) -> int:
        with self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO snapshots (
                    captured_at, query, sample_size, price_min, price_median, price_max, payload_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    snapshot["captured_at"],
                    snapshot["query"],
                    snapshot["sample_size"],
                    _as_text(snapshot.get("price_min")),
                    _as_text(snapshot.get("price_median")),
                    _as_text(snapshot.get("price_max")),
                    json.dumps(snapshot, ensure_ascii=False, default=str),
                ),
            )
            conn.commit()
            return int(cursor.lastrowid)

    def latest_for_query(self, query: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT payload_json FROM snapshots
                WHERE query = ?
                ORDER BY id DESC
                LIMIT 1
                """,
                (query,),
            ).fetchone()
        if row is None:
            return None
        return json.loads(row["payload_json"])


def _as_text(value: object) -> str | None:
    return None if value is None else str(value)
