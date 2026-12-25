"""Tests for the thread-safe SQLite connection wrapper."""

from __future__ import annotations

import sqlite3
import threading
from pathlib import Path

from spmanager.db import LockedConnection


def test_basic_roundtrip(tmp_path: Path):
    conn = LockedConnection(tmp_path / "t.db")
    conn.row_factory = sqlite3.Row
    conn.executescript("CREATE TABLE t (x INTEGER)")
    conn.execute("INSERT INTO t VALUES (?)", (42,))
    conn.commit()
    row = conn.execute("SELECT x FROM t").fetchone()
    assert row is not None
    assert row["x"] == 42
    conn.close()


def test_concurrent_writes_do_not_corrupt(tmp_path: Path):
    conn = LockedConnection(tmp_path / "t.db")
    conn.row_factory = sqlite3.Row
    conn.executescript("CREATE TABLE t (x INTEGER)")
    conn.commit()

    errors: list[BaseException] = []

    def writer(start: int) -> None:
        try:
            for i in range(start, start + 50):
                conn.execute("INSERT INTO t VALUES (?)", (i,))
                conn.commit()
        except BaseException as exc:  # pragma: no cover — failure path
            errors.append(exc)

    threads = [threading.Thread(target=writer, args=(n * 100,)) for n in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)

    assert not errors
    count = conn.execute("SELECT COUNT(*) AS n FROM t").fetchone()
    assert count is not None
    assert count["n"] == 200
    conn.close()
