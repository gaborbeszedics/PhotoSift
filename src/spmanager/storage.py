"""SQLite persistence for scan state and results (ADR-0008).

The store keeps a fingerprint per media item so incremental scans can detect
new, changed, and removed items without re-analyzing everything.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from .models import Fingerprint, MediaType

_SCHEMA = """
CREATE TABLE IF NOT EXISTS items (
    item_id     TEXT PRIMARY KEY,
    path        TEXT NOT NULL UNIQUE,
    media_type  TEXT NOT NULL,
    size_bytes  INTEGER NOT NULL,
    modified_at REAL NOT NULL,
    width       INTEGER,
    height      INTEGER,
    duration_seconds REAL,
    dhash       INTEGER,
    first_seen_at   REAL NOT NULL,
    last_seen_at    REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS duplicate_groups (
    anchor_id   TEXT PRIMARY KEY,
    member_ids_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS check_results (
    item_id     TEXT NOT NULL REFERENCES items(item_id) ON DELETE CASCADE,
    check_name  TEXT NOT NULL,
    passed      INTEGER NOT NULL,
    score       REAL NOT NULL,
    details_json TEXT NOT NULL DEFAULT '{}',
    checked_at  REAL NOT NULL,
    PRIMARY KEY (item_id, check_name)
);

CREATE TABLE IF NOT EXISTS semantic_cache (
    cache_key    TEXT PRIMARY KEY,
    payload_json TEXT NOT NULL,
    created_at   REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS item_scores (
    item_id      TEXT PRIMARY KEY REFERENCES items(item_id) ON DELETE CASCADE,
    total_score  REAL NOT NULL,
    category     TEXT NOT NULL,
    hard_rule    TEXT,
    details_json TEXT NOT NULL DEFAULT '{}',
    scored_at    REAL NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_items_last_seen ON items(last_seen_at);
"""


class ScanStore:
    """Thin wrapper around the SQLite scan-state database."""

    def __init__(self, db_path: str | Path) -> None:
        self._db_path = Path(db_path)
        self._conn = sqlite3.connect(self._db_path)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._conn.executescript(_SCHEMA)
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> ScanStore:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    # -- item bookkeeping -------------------------------------------------

    def get_fingerprint(self, item_id: str) -> Fingerprint | None:
        row = self._conn.execute(
            "SELECT path, size_bytes, modified_at FROM items WHERE item_id = ?",
            (item_id,),
        ).fetchone()
        if row is None:
            return None
        return Fingerprint(
            path=row["path"],
            size_bytes=row["size_bytes"],
            # Store timestamps as UTC epoch; always read back as aware UTC.
            modified_at=datetime.fromtimestamp(row["modified_at"], tz=UTC),
        )

    def upsert_item(
        self,
        item_id: str,
        path: str,
        media_type: MediaType,
        size_bytes: int,
        modified_at: datetime,
        *,
        width: int | None = None,
        height: int | None = None,
        duration_seconds: float | None = None,
    ) -> bool:
        """Insert or refresh an item. Returns True if the fingerprint changed."""
        now = datetime.now(UTC).timestamp()
        existing = self.get_fingerprint(item_id)
        changed = existing is None or existing != Fingerprint(path, size_bytes, modified_at)
        self._conn.execute(
            """
            INSERT INTO items (item_id, path, media_type, size_bytes, modified_at,
                               width, height, duration_seconds, first_seen_at, last_seen_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(item_id) DO UPDATE SET
                path = excluded.path,
                media_type = excluded.media_type,
                size_bytes = excluded.size_bytes,
                modified_at = excluded.modified_at,
                width = excluded.width,
                height = excluded.height,
                duration_seconds = excluded.duration_seconds,
                last_seen_at = excluded.last_seen_at
            """,
            (
                item_id,
                path,
                media_type.value,
                size_bytes,
                modified_at.timestamp(),
                width,
                height,
                duration_seconds,
                now,
                now,
            ),
        )
        self._conn.commit()
        return changed

    def mark_missing(self, seen_item_ids: set[str]) -> list[str]:
        """Mark items not present in the latest scan as missing. Returns removed ids."""
        rows = self._conn.execute("SELECT item_id FROM items").fetchall()
        removed = [row["item_id"] for row in rows if row["item_id"] not in seen_item_ids]
        if removed:
            self._conn.executemany(
                "DELETE FROM items WHERE item_id = ?", [(rid,) for rid in removed]
            )
            self._conn.commit()
        return removed

    # -- check results ----------------------------------------------------

    def save_check_result(
        self, item_id: str, check_name: str, passed: bool, score: float, details_json: str = "{}"
    ) -> None:
        self._conn.execute(
            """
            INSERT INTO check_results (item_id, check_name, passed, score, details_json, checked_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(item_id, check_name) DO UPDATE SET
                passed = excluded.passed,
                score = excluded.score,
                details_json = excluded.details_json,
                checked_at = excluded.checked_at
            """,
            (item_id, check_name, int(passed), score, details_json, datetime.now(UTC).timestamp()),
        )
        self._conn.commit()

    def get_check_results(self, item_id: str) -> list[sqlite3.Row]:
        return self._conn.execute(
            "SELECT * FROM check_results WHERE item_id = ?", (item_id,)
        ).fetchall()

    # -- duplicate detection ----------------------------------------------

    def save_dhash(self, item_id: str, dhash: int) -> None:
        self._conn.execute("UPDATE items SET dhash = ? WHERE item_id = ?", (dhash, item_id))
        self._conn.commit()

    def get_all_hashes(self) -> dict[str, int]:
        rows = self._conn.execute(
            "SELECT item_id, dhash FROM items WHERE dhash IS NOT NULL"
        ).fetchall()
        return {row["item_id"]: row["dhash"] for row in rows}

    def replace_duplicate_groups(self, groups: list[tuple[str, list[str]]]) -> None:
        """Replace the stored duplicate-group snapshot (full refresh per scan)."""
        self._conn.execute("DELETE FROM duplicate_groups")
        self._conn.executemany(
            "INSERT INTO duplicate_groups (anchor_id, member_ids_json) VALUES (?, ?)",
            [(anchor, json.dumps(members)) for anchor, members in groups],
        )
        self._conn.commit()

    def get_duplicate_groups(self) -> list[tuple[str, list[str]]]:
        rows = self._conn.execute(
            "SELECT anchor_id, member_ids_json FROM duplicate_groups"
        ).fetchall()
        return [(row["anchor_id"], json.loads(row["member_ids_json"])) for row in rows]

    # -- semantic analysis cache -------------------------------------------

    def save_semantic_cache(self, cache_key: str, payload_json: str) -> None:
        self._conn.execute(
            """
            INSERT INTO semantic_cache (cache_key, payload_json, created_at)
            VALUES (?, ?, ?)
            ON CONFLICT(cache_key) DO UPDATE SET
                payload_json = excluded.payload_json,
                created_at = excluded.created_at
            """,
            (cache_key, payload_json, datetime.now(UTC).timestamp()),
        )
        self._conn.commit()

    def get_semantic_cache(self, cache_key: str) -> str | None:
        row = self._conn.execute(
            "SELECT payload_json FROM semantic_cache WHERE cache_key = ?", (cache_key,)
        ).fetchone()
        return row["payload_json"] if row else None

    # -- item scores ---------------------------------------------------------

    def save_item_score(
        self,
        item_id: str,
        total_score: float,
        category: str,
        hard_rule: str | None,
        details_json: str = "{}",
    ) -> None:
        self._conn.execute(
            """
            INSERT INTO item_scores (item_id, total_score, category, hard_rule,
                                     details_json, scored_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(item_id) DO UPDATE SET
                total_score = excluded.total_score,
                category = excluded.category,
                hard_rule = excluded.hard_rule,
                details_json = excluded.details_json,
                scored_at = excluded.scored_at
            """,
            (
                item_id,
                total_score,
                category,
                hard_rule,
                details_json,
                datetime.now(UTC).timestamp(),
            ),
        )
        self._conn.commit()

    def get_item_score(self, item_id: str) -> sqlite3.Row | None:
        row = self._conn.execute(
            "SELECT * FROM item_scores WHERE item_id = ?", (item_id,)
        ).fetchone()
        if row is None:
            return None
        result: sqlite3.Row = row
        return result
