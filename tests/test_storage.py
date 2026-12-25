"""Tests for the SQLite scan store."""

from __future__ import annotations

import json
from datetime import timedelta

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

    def test_replace_duplicate_groups_roundtrip(self, store):
        groups = [("a", ["a", "b"]), ("c", ["c", "d", "e"])]
        store.replace_duplicate_groups(groups)
        assert store.get_duplicate_groups() == groups

    def test_replace_clears_previous_groups(self, store):
        store.replace_duplicate_groups([("a", ["a", "b"])])
        store.replace_duplicate_groups([])
        assert store.get_duplicate_groups() == []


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
