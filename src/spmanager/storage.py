"""SQLite persistence for scan state and results (ADR-0008).

The store keeps a fingerprint per media item so incremental scans can detect
new, changed, and removed items without re-analyzing everything.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from .db import LockedConnection
from .duplicates import from_signed64, to_signed64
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
    review_status TEXT NOT NULL DEFAULT 'none',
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

#: Valid values for ``items.review_status`` (review workflow, Phase 3).
REVIEW_STATUSES = ("none", "reviewed", "ignored")


class ScanStore:
    """Thin wrapper around the SQLite scan-state database."""

    def __init__(self, db_path: str | Path) -> None:
        self._db_path = Path(db_path)
        self._conn = LockedConnection(self._db_path)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._conn.executescript(_SCHEMA)
        self._migrate()
        self._conn.commit()

    def _migrate(self) -> None:
        """Apply in-place schema migrations for databases created by older versions."""
        columns = {row["name"] for row in self._conn.execute("PRAGMA table_info(items)")}
        if "review_status" not in columns:
            self._conn.execute(
                "ALTER TABLE items ADD COLUMN review_status TEXT NOT NULL DEFAULT 'none'"
            )

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> ScanStore:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    # -- item bookkeeping -------------------------------------------------

    def get_fingerprint(self, item_id: str) -> Fingerprint | None:
        row = self._conn.query_one(
            "SELECT path, size_bytes, modified_at FROM items WHERE item_id = ?",
            (item_id,),
        )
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
        rows = self._conn.query_all("SELECT item_id FROM items")
        removed = [row["item_id"] for row in rows if row["item_id"] not in seen_item_ids]
        if removed:
            self._conn.executemany(
                "DELETE FROM items WHERE item_id = ?", [(rid,) for rid in removed]
            )
            self._conn.commit()
        return removed

    def delete_item(self, item_id: str) -> bool:
        """Permanently remove an item and its dependent rows. Returns True if it existed.

        ``check_results`` and ``item_scores`` cascade automatically (foreign keys);
        the semantic cache entry is removed explicitly, and the duplicate snapshot
        is rebuilt: groups anchored at this item are dropped, and the item is
        removed from other groups' member lists (a group left with fewer than two
        members is no longer a duplicate). Used by the explicit user-initiated
        delete endpoint.
        """
        if self.get_fingerprint(item_id) is None:
            return False
        self._conn.execute("DELETE FROM semantic_cache WHERE cache_key = ?", (item_id,))
        remaining: list[tuple[str, list[str]]] = []
        for anchor, members in self.get_duplicate_groups():
            if anchor == item_id:
                continue
            kept = [m for m in members if m != item_id]
            if len(kept) >= 2:
                remaining.append((anchor, kept))
        self._conn.execute("DELETE FROM duplicate_groups")
        self._conn.executemany(
            "INSERT INTO duplicate_groups (anchor_id, member_ids_json) VALUES (?, ?)",
            [(anchor, json.dumps(members)) for anchor, members in remaining],
        )
        self._conn.execute("DELETE FROM items WHERE item_id = ?", (item_id,))
        self._conn.commit()
        return True

    def clear_all(self) -> int:
        """Remove every stored item and all dependent analysis rows. Returns count removed.

        Used when the user switches to a different source folder so that results from
        the previous folder do not linger in the overview. ``check_results`` and
        ``item_scores`` cascade from ``items``; the semantic cache and duplicate-group
        snapshots are cleared explicitly.
        """
        rows = self._conn.query_all("SELECT COUNT(*) AS n FROM items")
        removed = int(rows[0]["n"]) if rows else 0
        self._conn.execute("DELETE FROM items")
        self._conn.execute("DELETE FROM semantic_cache")
        self._conn.execute("DELETE FROM duplicate_groups")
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
        return self._conn.query_all("SELECT * FROM check_results WHERE item_id = ?", (item_id,))

    def delete_check_result(self, item_id: str, check_name: str) -> None:
        """Remove one stored check row (used to clear the vision-failure marker)."""
        self._conn.execute(
            "DELETE FROM check_results WHERE item_id = ? AND check_name = ?",
            (item_id, check_name),
        )
        self._conn.commit()

    def get_checks_for_items(self, item_ids: list[str]) -> dict[str, list[dict[str, object]]]:
        """Batch-load compact check summaries for many items in one query.

        Returns ``item_id -> [{check_name, passed}, …]`` so list endpoints can
        attach per-item check status without an N+1 query round trip.
        """
        if not item_ids:
            return {}
        placeholders = ",".join("?" * len(item_ids))
        rows = self._conn.query_all(
            f"""
            SELECT item_id, check_name, passed
            FROM check_results
            WHERE item_id IN ({placeholders})
            ORDER BY item_id, check_name
            """,
            list(item_ids),
        )
        result: dict[str, list[dict[str, object]]] = {}
        for row in rows:
            result.setdefault(str(row["item_id"]), []).append(
                {"check_name": str(row["check_name"]), "passed": bool(row["passed"])}
            )
        return result

    # -- duplicate detection ----------------------------------------------

    def save_dhash(self, item_id: str, dhash: int) -> None:
        # SQLite INTEGER is signed 64-bit; store hashes as signed values.
        self._conn.execute(
            "UPDATE items SET dhash = ? WHERE item_id = ?",
            (to_signed64(dhash), item_id),
        )
        self._conn.commit()

    def get_all_hashes(self) -> dict[str, int]:
        rows = self._conn.query_all("SELECT item_id, dhash FROM items WHERE dhash IS NOT NULL")
        return {row["item_id"]: from_signed64(row["dhash"]) for row in rows}

    def replace_duplicate_groups(self, groups: list[tuple[str, list[str]]]) -> None:
        """Replace the stored duplicate-group snapshot (full refresh per scan)."""
        self._conn.execute("DELETE FROM duplicate_groups")
        self._conn.executemany(
            "INSERT INTO duplicate_groups (anchor_id, member_ids_json) VALUES (?, ?)",
            [(anchor, json.dumps(members)) for anchor, members in groups],
        )
        self._conn.commit()

    def get_duplicate_groups(self) -> list[tuple[str, list[str]]]:
        rows = self._conn.query_all("SELECT anchor_id, member_ids_json FROM duplicate_groups")
        return [(row["anchor_id"], json.loads(row["member_ids_json"])) for row in rows]

    def get_duplicate_groups_detailed(self) -> list[dict[str, object]]:
        """Duplicate groups with full item rows (joined with scores) per member.

        Members that no longer exist in ``items`` (deleted between scans) are
        skipped; groups left with fewer than two members are dropped. Used by
        the duplicates comparison workspace.
        """
        groups: list[dict[str, object]] = []
        for anchor, members in self.get_duplicate_groups():
            payloads: list[dict[str, object]] = []
            for member_id in members:
                row = self._conn.query_one(
                    """
                    SELECT i.item_id, i.path, i.media_type, i.size_bytes, i.modified_at,
                           i.width, i.height, i.duration_seconds, i.review_status,
                           s.total_score, s.category, s.hard_rule
                    FROM items i
                    LEFT JOIN item_scores s ON s.item_id = i.item_id
                    WHERE i.item_id = ?
                    """,
                    (member_id,),
                )
                if row is not None:
                    payloads.append(dict(row))
            if len(payloads) >= 2:
                groups.append({"anchor_id": anchor, "members": payloads})
        return groups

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
        row = self._conn.query_one(
            "SELECT payload_json FROM semantic_cache WHERE cache_key = ?", (cache_key,)
        )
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
        return self._conn.query_one("SELECT * FROM item_scores WHERE item_id = ?", (item_id,))

    # -- review workflow ----------------------------------------------------

    def set_review_status(self, item_id: str, status: str) -> None:
        """Set the human review status of an item (none/reviewed/ignored)."""
        if status not in REVIEW_STATUSES:
            raise ValueError(f"invalid review status: {status!r}")
        self._conn.execute(
            "UPDATE items SET review_status = ? WHERE item_id = ?", (status, item_id)
        )
        self._conn.commit()

    # -- browsing / dashboard queries ---------------------------------------

    @staticmethod
    def _build_item_filters(
        category: str | None,
        min_score: float | None,
        max_score: float | None,
        review_status: str | None,
        search: str | None,
        path_exts: frozenset[str] | None = None,
    ) -> tuple[str, list[object]]:
        clauses: list[str] = []
        params: list[object] = []
        if category is not None:
            clauses.append("s.category = ?")
            params.append(category)
        if min_score is not None:
            clauses.append("s.total_score >= ?")
            params.append(min_score)
        if max_score is not None:
            clauses.append("s.total_score <= ?")
            params.append(max_score)
        if review_status is not None:
            clauses.append("i.review_status = ?")
            params.append(review_status)
        if search:
            clauses.append("i.path LIKE ?")
            params.append(f"%{search}%")
        if path_exts:
            # Case-insensitive suffix match per extension, OR-ed together.
            ext_clauses = " OR ".join(["LOWER(i.path) LIKE ?"] * len(path_exts))
            clauses.append(f"({ext_clauses})")
            params.extend(f"%{ext}" for ext in sorted(path_exts))
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        return where, params

    def list_items(
        self,
        *,
        category: str | None = None,
        min_score: float | None = None,
        max_score: float | None = None,
        review_status: str | None = None,
        search: str | None = None,
        path_exts: frozenset[str] | None = None,
        limit: int = 50,
        offset: int = 0,
        sort_by: str = "score",
        sort_order: str = "asc",
    ) -> list[sqlite3.Row]:
        """List items joined with their scores; unscored items have NULL score fields."""
        where, params = self._build_item_filters(
            category, min_score, max_score, review_status, search, path_exts
        )
        sort_columns = {
            "path": "i.path",
            "type": "i.media_type",
            "size": "i.size_bytes",
            "score": "s.total_score",
            "category": "s.category",
            "review": "i.review_status",
            "modified": "i.modified_at",
        }
        sort_column = sort_columns.get(sort_by, "s.total_score")
        direction = "DESC" if sort_order.lower() == "desc" else "ASC"
        rows = self._conn.query_all(
            f"""
            SELECT i.item_id, i.path, i.media_type, i.size_bytes, i.modified_at,
                   i.width, i.height, i.duration_seconds, i.review_status,
                   s.total_score, s.category, s.hard_rule
            FROM items i
            LEFT JOIN item_scores s ON s.item_id = i.item_id
            {where}
            ORDER BY {sort_column} {direction}, i.path ASC
            LIMIT ? OFFSET ?
            """,
            [*params, limit, offset],
        )
        return list(rows)

    def count_items(
        self,
        *,
        category: str | None = None,
        min_score: float | None = None,
        max_score: float | None = None,
        review_status: str | None = None,
        search: str | None = None,
        path_exts: frozenset[str] | None = None,
    ) -> int:
        """Count items matching the same filters as :meth:`list_items` (no pagination)."""
        where, params = self._build_item_filters(
            category, min_score, max_score, review_status, search, path_exts
        )
        row = self._conn.query_one(
            f"""
            SELECT COUNT(*) AS n
            FROM items i
            LEFT JOIN item_scores s ON s.item_id = i.item_id
            {where}
            """,
            params,
        )
        return int(row["n"]) if row is not None else 0

    def get_item_path(self, item_id: str) -> str | None:
        """Filesystem path of one item, or None when unknown."""
        row = self._conn.query_one("SELECT path FROM items WHERE item_id = ?", (item_id,))
        return row["path"] if row is not None else None

    def get_item_meta(self, item_id: str) -> dict[str, object] | None:
        """Full ``items`` row as a dict, for rebuilding a MediaItem on re-analysis."""
        row = self._conn.query_one("SELECT * FROM items WHERE item_id = ?", (item_id,))
        return dict(row) if row is not None else None

    def get_item_detail(self, item_id: str) -> dict[str, object] | None:
        """Full detail for one item: metadata, score, checks, semantic payload, duplicates."""
        item = self._conn.query_one("SELECT * FROM items WHERE item_id = ?", (item_id,))
        if item is None:
            return None
        score = self.get_item_score(item_id)
        checks = [dict(row) for row in self.get_check_results(item_id)]
        semantic_raw = self.get_semantic_cache(item_id)
        semantic: object = None
        if semantic_raw is not None:
            try:
                semantic = json.loads(semantic_raw)
            except json.JSONDecodeError:
                semantic = None
        duplicates: list[str] = []
        for _anchor, members in self.get_duplicate_groups():
            if item_id in members:
                duplicates = [m for m in members if m != item_id]
                break
        return {
            "item": dict(item),
            "score": dict(score) if score is not None else None,
            "checks": checks,
            "semantic": semantic,
            "duplicates": duplicates,
        }

    def count_by_category(self) -> dict[str, int]:
        """Scored-item counts per category, plus ``unscored`` for items without a score."""
        rows = self._conn.query_all(
            "SELECT category, COUNT(*) AS n FROM item_scores GROUP BY category"
        )
        counts: dict[str, int] = {row["category"]: row["n"] for row in rows}
        total_row = self._conn.query_one("SELECT COUNT(*) AS n FROM items")
        total = total_row["n"] if total_row is not None else 0
        scored = sum(counts.values())
        counts["unscored"] = max(0, total - scored)
        return counts
