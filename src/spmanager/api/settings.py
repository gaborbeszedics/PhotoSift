"""Key-value settings store (JSON values) for the API layer.

Settings live in their own SQLite file (``app.db``) separate from scan state,
so a corrupted settings file can never take down the scan database.
"""

from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path
from typing import Any

from ..db import LockedConnection

_SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (
    key        TEXT PRIMARY KEY,
    value_json TEXT NOT NULL,
    updated_at REAL NOT NULL
);
"""


class SettingsStore:
    """Typed-ish JSON settings with sane defaults for known sections."""

    def __init__(self, db_path: str | Path) -> None:
        self._conn = LockedConnection(db_path)
        self._conn.row_factory = sqlite3.Row
        self._conn.executescript(_SCHEMA)
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()

    def get(self, key: str, default: Any = None) -> Any:
        row = self._conn.execute("SELECT value_json FROM settings WHERE key = ?", (key,)).fetchone()
        if row is None:
            return default
        parsed: object = json.loads(str(row["value_json"]))
        return parsed

    def set(self, key: str, value: Any) -> None:
        self._conn.execute(
            """
            INSERT INTO settings (key, value_json, updated_at) VALUES (?, ?, ?)
            ON CONFLICT(key) DO UPDATE SET
                value_json = excluded.value_json,
                updated_at = excluded.updated_at
            """,
            (key, json.dumps(value), time.time()),
        )
        self._conn.commit()

    def all(self) -> dict[str, Any]:
        rows = self._conn.execute("SELECT key, value_json FROM settings").fetchall()
        result: dict[str, Any] = {}
        for row in rows:
            parsed: object = json.loads(str(row["value_json"]))
            result[str(row["key"])] = parsed
        return result
