"""Tests for the SQLite scan store."""

from __future__ import annotations

import json
from datetime import timedelta

import pytest

from spmanager.models import MediaType
from tests.conftest import make_item


def test_upsert_inserts_new_item(store):
    item = make_item("i1")
    changed = store.upsert_item(
        item.item_id,
        item.path,
        item.media_type,
        item.size_bytes,
        item.modified_at,
        width=item.width,
        height=item.height,
    )
    assert changed is True
    fp = store.get_fingerprint("i1")
    assert fp is not None
    assert fp.path == item.path


def test_upsert_unchanged_returns_false(store):
    item = make_item("i1")
    store.upsert_item(item.item_id, item.path, item.media_type, item.size_bytes, item.modified_at)
    changed = store.upsert_item(
        item.item_id, item.path, item.media_type, item.size_bytes, item.modified_at
    )
    assert changed is False


def test_upsert_changed_fingerprint_returns_true(store):
    item = make_item("i1")
    store.upsert_item(item.item_id, item.path, item.media_type, item.size_bytes, item.modified_at)
    new_ts = item.modified_at + timedelta(days=1)
    changed = store.upsert_item(item.item_id, item.path, item.media_type, item.size_bytes, new_ts)
    assert changed is True
    fp = store.get_fingerprint("i1")
    assert fp is not None and fp.modified_at == new_ts


def test_get_fingerprint_missing_returns_none(store):
    assert store.get_fingerprint("nope") is None


def test_mark_missing_removes_absent_items(store):
    for i in ("a", "b", "c"):
        item = make_item(i)
        store.upsert_item(
            item.item_id, item.path, item.media_type, item.size_bytes, item.modified_at
        )
    removed = store.mark_missing({"a"})
    assert removed == ["b", "c"] or set(removed) == {"b", "c"}
    assert store.get_fingerprint("a") is not None
    assert store.get_fingerprint("b") is None


def test_check_result_roundtrip(store):
    item = make_item("i1")
    store.upsert_item(item.item_id, item.path, item.media_type, item.size_bytes, item.modified_at)
    details = {"reason": "too_short"}
    store.save_check_result("i1", "video_duration", False, 0.0, json.dumps(details))
    rows = store.get_check_results("i1")
    assert len(rows) == 1
    assert rows[0]["check_name"] == "video_duration"
    assert rows[0]["passed"] == 0
    assert json.loads(rows[0]["details_json"]) == details


def test_check_result_upsert_overwrites(store):
    item = make_item("i1")
    store.upsert_item(item.item_id, item.path, item.media_type, item.size_bytes, item.modified_at)
    store.save_check_result("i1", "blur", False, 0.2)
    store.save_check_result("i1", "blur", True, 0.9)
    rows = store.get_check_results("i1")
    assert len(rows) == 1
    assert rows[0]["passed"] == 1
    assert rows[0]["score"] == 0.9


def test_deleting_item_cascades_check_results(store):
    item = make_item("i1")
    store.upsert_item(item.item_id, item.path, item.media_type, item.size_bytes, item.modified_at)
    store.save_check_result("i1", "blur", True, 0.9)
    store.mark_missing(set())
    assert store.get_check_results("i1") == []


def test_clear_all_removes_everything(store):
    for i in ("a", "b"):
        item = make_item(i)
        store.upsert_item(
            item.item_id, item.path, item.media_type, item.size_bytes, item.modified_at
        )
    store.save_check_result("a", "blur", True, 0.9)
    store.save_item_score("a", 0.8, "keep", None)
    store.save_semantic_cache("a", "{}")
    store.replace_duplicate_groups([("a", ["a", "b"])])
    assert store.count_items() == 2

    removed = store.clear_all()

    assert removed == 2
    assert store.count_items() == 0
    assert store.get_check_results("a") == []
    assert store.get_semantic_cache("a") is None
    assert store.get_duplicate_groups() == []


def test_clear_all_empty_store_returns_zero(store):
    assert store.clear_all() == 0


def test_video_item_stores_duration(store):
    item = make_item("v1", media_type=MediaType.VIDEO, duration_seconds=12.5)
    store.upsert_item(
        item.item_id,
        item.path,
        item.media_type,
        item.size_bytes,
        item.modified_at,
        duration_seconds=item.duration_seconds,
    )
    row = store._conn.execute(  # noqa: SLF001 - test-only introspection
        "SELECT duration_seconds FROM items WHERE item_id = ?", ("v1",)
    ).fetchone()
    assert row["duration_seconds"] == 12.5


class TestDhashStorage:
    def _add_item(self, store, item_id):
        from tests.conftest import make_item

        item = make_item(item_id)
        store.upsert_item(
            item.item_id, item.path, item.media_type, item.size_bytes, item.modified_at
        )

    def test_save_and_get_hashes(self, store):
        self._add_item(store, "a")
        self._add_item(store, "b")
        store.save_dhash("a", 12345)
        hashes = store.get_all_hashes()
        assert hashes == {"a": 12345}

    def test_items_without_hash_excluded(self, store):
        self._add_item(store, "a")
        assert store.get_all_hashes() == {}

    def test_high_bit_hash_roundtrip(self, store):
        # Hashes with the top bit set exceed SQLite's signed INTEGER range;
        # they must survive a save/load roundtrip unchanged.
        self._add_item(store, "a")
        big = (1 << 64) - 1
        store.save_dhash("a", big)
        assert store.get_all_hashes() == {"a": big}

    def test_top_bit_hash_roundtrip(self, store):
        self._add_item(store, "a")
        top = 1 << 63
        store.save_dhash("a", top)
        assert store.get_all_hashes() == {"a": top}

    def test_replace_duplicate_groups_roundtrip(self, store):
        groups = [("a", ["a", "b"]), ("c", ["c", "d", "e"])]
        store.replace_duplicate_groups(groups)
        assert store.get_duplicate_groups() == groups

    def test_replace_clears_previous_groups(self, store):
        store.replace_duplicate_groups([("a", ["a", "b"])])
        store.replace_duplicate_groups([])
        assert store.get_duplicate_groups() == []


class TestDeleteItemDuplicateCleanup:
    def _add(self, store, item_id):
        item = make_item(item_id)
        store.upsert_item(
            item.item_id, item.path, item.media_type, item.size_bytes, item.modified_at
        )

    def test_delete_anchor_removes_group(self, store):
        for i in ("a", "b"):
            self._add(store, i)
        store.replace_duplicate_groups([("a", ["a", "b"])])
        assert store.delete_item("a") is True
        assert store.get_duplicate_groups() == []

    def test_delete_member_drops_it_from_other_group(self, store):
        for i in ("a", "b", "c"):
            self._add(store, i)
        store.replace_duplicate_groups([("a", ["a", "b", "c"])])
        assert store.delete_item("b") is True
        assert store.get_duplicate_groups() == [("a", ["a", "c"])]

    def test_group_falling_below_two_members_is_dropped(self, store):
        for i in ("a", "b"):
            self._add(store, i)
        store.replace_duplicate_groups([("a", ["a", "b"])])
        assert store.delete_item("b") is True
        assert store.get_duplicate_groups() == []


class TestDuplicateGroupsDetailed:
    def _add(self, store, item_id, score=None):
        item = make_item(item_id)
        store.upsert_item(
            item.item_id, item.path, item.media_type, item.size_bytes, item.modified_at
        )
        if score is not None:
            store.save_item_score(item_id, score, "keep", None)

    def test_members_joined_with_scores(self, store):
        self._add(store, "a", score=0.8)
        self._add(store, "b")
        store.replace_duplicate_groups([("a", ["a", "b"])])
        groups = store.get_duplicate_groups_detailed()
        assert len(groups) == 1
        assert groups[0]["anchor_id"] == "a"
        members = {m["item_id"]: m for m in groups[0]["members"]}
        assert set(members) == {"a", "b"}
        assert members["a"]["total_score"] == pytest.approx(0.8)
        assert members["b"]["total_score"] is None

    def test_missing_member_skipped(self, store):
        self._add(store, "a")
        self._add(store, "b")
        # Group references a third item that was never stored (deleted earlier).
        store.replace_duplicate_groups([("a", ["a", "b", "ghost"])])
        groups = store.get_duplicate_groups_detailed()
        assert len(groups) == 1
        assert {m["item_id"] for m in groups[0]["members"]} == {"a", "b"}

    def test_group_below_two_members_dropped(self, store):
        self._add(store, "a")
        store.replace_duplicate_groups([("a", ["a", "ghost"])])
        assert store.get_duplicate_groups_detailed() == []


class TestSemanticCache:
    def test_roundtrip(self, store):
        store.save_semantic_cache("key1", '{"quality_score": 0.8}')
        assert store.get_semantic_cache("key1") == '{"quality_score": 0.8}'

    def test_missing_key_returns_none(self, store):
        assert store.get_semantic_cache("nope") is None

    def test_upsert_overwrites(self, store):
        store.save_semantic_cache("k", "first")
        store.save_semantic_cache("k", "second")
        assert store.get_semantic_cache("k") == "second"


class TestItemScores:
    def _add_item(self, store, item_id):
        from tests.conftest import make_item

        item = make_item(item_id)
        store.upsert_item(
            item.item_id, item.path, item.media_type, item.size_bytes, item.modified_at
        )

    def test_roundtrip(self, store):
        self._add_item(store, "a")
        store.save_item_score("a", 0.72, "keep", None, '{"resolution": 0.15}')
        row = store.get_item_score("a")
        assert row is not None
        assert row["total_score"] == 0.72
        assert row["category"] == "keep"
        assert row["hard_rule"] is None

    def test_missing_returns_none(self, store):
        assert store.get_item_score("nope") is None

    def test_upsert_overwrites(self, store):
        self._add_item(store, "a")
        store.save_item_score("a", 0.3, "review", None)
        store.save_item_score("a", 0.9, "keep", None)
        row = store.get_item_score("a")
        assert row["total_score"] == 0.9
        assert row["category"] == "keep"

    def test_deleting_item_cascades_score(self, store):
        self._add_item(store, "a")
        store.save_item_score("a", 0.5, "review", None)
        store.mark_missing(set())
        assert store.get_item_score("a") is None


class TestReviewStatus:
    def _add(self, store, item_id):
        from tests.conftest import make_item

        item = make_item(item_id)
        store.upsert_item(
            item.item_id, item.path, item.media_type, item.size_bytes, item.modified_at
        )

    def test_default_is_none(self, store):
        self._add(store, "a")
        rows = store.list_items()
        assert rows[0]["review_status"] == "none"

    def test_set_and_filter(self, store):
        self._add(store, "a")
        self._add(store, "b")
        store.set_review_status("a", "reviewed")
        rows = store.list_items(review_status="reviewed")
        assert [r["item_id"] for r in rows] == ["a"]

    def test_invalid_status_raises(self, store):
        self._add(store, "a")
        with pytest.raises(ValueError, match="invalid review status"):
            store.set_review_status("a", "deleted")


class TestListAndStats:
    def _seed(self, store, item_id, score=None, category="keep"):
        from tests.conftest import make_item

        item = make_item(item_id)
        store.upsert_item(
            item.item_id, item.path, item.media_type, item.size_bytes, item.modified_at
        )
        if score is not None:
            store.save_item_score(item_id, score, category, None)

    def test_unscored_items_have_null_score_fields(self, store):
        self._seed(store, "a")
        rows = store.list_items()
        assert rows[0]["total_score"] is None
        assert rows[0]["category"] is None

    def test_count_matches_list_without_pagination(self, store):
        for i in range(7):
            self._seed(store, f"i{i}", score=0.5)
        assert store.count_items() == 7
        assert len(store.list_items(limit=3)) == 3
        assert store.count_items(category="keep") == 7
        assert store.count_items(min_score=0.6) == 0

    def test_count_by_category_includes_unscored(self, store):
        self._seed(store, "a", score=0.9, category="keep")
        self._seed(store, "b", score=0.1, category="discard-candidate")
        self._seed(store, "c")
        counts = store.count_by_category()
        assert counts["keep"] == 1
        assert counts["discard-candidate"] == 1
        assert counts["unscored"] == 1

    def test_item_detail_shape(self, store):
        self._seed(store, "a", score=0.8)
        store.save_check_result("a", "blur", True, 0.9)
        detail = store.get_item_detail("a")
        assert detail is not None
        assert detail["item"]["item_id"] == "a"
        assert detail["score"]["total_score"] == 0.8
        assert detail["checks"][0]["check_name"] == "blur"
        assert detail["semantic"] is None
        assert detail["duplicates"] == []

    def test_item_detail_missing_returns_none(self, store):
        assert store.get_item_detail("nope") is None


class TestMigration:
    def test_old_database_gains_review_status_column(self, tmp_path):
        import sqlite3

        db_path = tmp_path / "old.db"
        # Simulate a pre-Phase-3 database without the review_status column.
        conn = sqlite3.connect(db_path)
        conn.execute(
            """
            CREATE TABLE items (
                item_id TEXT PRIMARY KEY, path TEXT NOT NULL UNIQUE,
                media_type TEXT NOT NULL, size_bytes INTEGER NOT NULL,
                modified_at REAL NOT NULL, width INTEGER, height INTEGER,
                duration_seconds REAL, dhash INTEGER,
                first_seen_at REAL NOT NULL, last_seen_at REAL NOT NULL
            )
            """
        )
        conn.execute(
            "INSERT INTO items VALUES ('a', '/p/a.jpg', 'photo', 1, 2.0, "
            "NULL, NULL, NULL, NULL, 3.0, 4.0)"
        )
        conn.commit()
        conn.close()

        from spmanager.storage import ScanStore

        with ScanStore(db_path) as store:
            rows = store.list_items()
            assert rows[0]["review_status"] == "none"
