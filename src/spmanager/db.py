"""Thread-safe SQLite connection wrapper shared by all stores.

The API server (``ThreadingHTTPServer``) and the background scan worker share
store connections across threads. Python's :mod:`sqlite3` refuses cross-thread
use by default and does not serialize concurrent access on its own, so every
statement goes through an ``RLock`` here. Granularity is per-statement, which
is sufficient for this service's access pattern (one scan worker + low-rate
API requests).
"""

from __future__ import annotations

import sqlite3
import threading
from pathlib import Path
from typing import Any


class LockedConnection:
    """Serializes SQLite access across threads."""

    def __init__(self, db_path: str | Path) -> None:
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._lock = threading.RLock()

    @property
    def row_factory(self) -> Any:
        return self._conn.row_factory

    @row_factory.setter
    def row_factory(self, value: Any) -> None:
        self._conn.row_factory = value

    def execute(self, sql: str, params: Any = ()) -> sqlite3.Cursor:
        with self._lock:
            return self._conn.execute(sql, params)

    def executemany(self, sql: str, seq_of_params: Any) -> sqlite3.Cursor:
        with self._lock:
            return self._conn.executemany(sql, seq_of_params)

    def executescript(self, script: str) -> None:
        with self._lock:
            self._conn.executescript(script)

    def commit(self) -> None:
        with self._lock:
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()
