"""Thread-safe SQLite connection wrapper shared by all stores.

The API server (``ThreadingHTTPServer``) and the background scan worker share
store connections across threads. Python's :mod:`sqlite3` refuses cross-thread
use by default and does not serialize concurrent access on its own, so every
statement goes through an ``RLock`` here.

.. warning::
    A single sqlite3 connection keeps ONE result set per cursor. If thread A
    calls ``execute()`` (which releases the lock after returning the cursor)
    and thread B executes another statement before A calls ``fetchone()``,
    B's statement resets A's cursor — A then reads ``None`` or another row's
    data. Therefore reads MUST use :meth:`query_one` / :meth:`query_all`,
    which hold the lock across execute *and* fetch. Plain :meth:`execute` is
    only safe for write statements (INSERT/UPDATE/DELETE) that are not
    followed by a fetch.
"""

from __future__ import annotations

import sqlite3
import threading
from pathlib import Path
from typing import Any, cast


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

    def query_one(self, sql: str, params: Any = ()) -> sqlite3.Row | None:
        """Execute a SELECT and fetch one row atomically under the lock."""
        with self._lock:
            cursor = self._conn.execute(sql, params)
            try:
                row = cursor.fetchone()
                return cast("sqlite3.Row | None", row)
            finally:
                cursor.close()

    def query_all(self, sql: str, params: Any = ()) -> list[sqlite3.Row]:
        """Execute a SELECT and fetch all rows atomically under the lock."""
        with self._lock:
            cursor = self._conn.execute(sql, params)
            try:
                return cursor.fetchall()
            finally:
                cursor.close()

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
