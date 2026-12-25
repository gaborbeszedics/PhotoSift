"""Tests for the incremental scan orchestrator."""

from __future__ import annotations

from datetime import timedelta

from spmanager.checks import CheckConfig
from spmanager.models import MediaType
from spmanager.scanner import IncrementalScanner
from tests.conftest import make_item


def test_first_scan_marks_all_items_new(media_source, store):
    media_source.set_items([make_item("a"), make_item("b")])
    scanner = IncrementalScanner(media_source, store)
    report = scanner.scan()
    assert report.total_items == 2
    assert report.new_items == 2
    assert report.changed_items == 0
    assert report.unchanged_items == 0
    assert set(report.analyzed_item_ids) == {"a", "b"}


def test_second_scan_without_changes_is_all_unchanged(media_source, store):
    media_source.set_items([make_item("a")])
    scanner = IncrementalScanner(media_source, store)
    scanner.scan()
    report = scanner.scan()
    assert report.unchanged_items == 1
    assert report.new_items == 0
    assert report.analyzed_item_ids == []


def test_changed_fingerprint_triggers_reanalysis(media_source, store):
    media_source.set_items([make_item("a")])
    scanner = IncrementalScanner(media_source, store)
    scanner.scan()

    changed = make_item(
        "a", size_bytes=9999, modified_at=make_item("a").modified_at + timedelta(days=1)
    )
    media_source.set_items([changed])
    report = scanner.scan()
    assert report.changed_items == 1
    assert report.analyzed_item_ids == ["a"]


def test_new_item_added_between_scans(media_source, store):
    media_source.set_items([make_item("a")])
    scanner = IncrementalScanner(media_source, store)
    scanner.scan()

    media_source.set_items([make_item("a"), make_item("b")])
    report = scanner.scan()
    assert report.new_items == 1
    assert report.unchanged_items == 1
    assert report.analyzed_item_ids == ["b"]


def test_removed_item_is_deleted_from_store(media_source, store):
    media_source.set_items([make_item("a"), make_item("b")])
    scanner = IncrementalScanner(media_source, store)
    scanner.scan()

    media_source.set_items([make_item("a")])
    report = scanner.scan()
    assert report.removed_items == 1
    assert store.get_fingerprint("b") is None


def test_check_results_persisted_for_analyzed_items(media_source, store):
    media_source.set_items([make_item("v", media_type=MediaType.VIDEO, duration_seconds=2.0)])
    scanner = IncrementalScanner(media_source, store)
    scanner.scan()
    rows = store.get_check_results("v")
    names = {row["check_name"] for row in rows}
    assert {"resolution", "video_duration", "black_frame", "blur"} <= names
    duration_row = next(r for r in rows if r["check_name"] == "video_duration")
    assert duration_row["passed"] == 0


def test_custom_config_is_used(media_source, store):
    media_source.set_items([make_item("v", media_type=MediaType.VIDEO, duration_seconds=10.0)])
    scanner = IncrementalScanner(
        media_source, store, config=CheckConfig(min_video_duration_seconds=30.0)
    )
    scanner.scan()
    rows = store.get_check_results("v")
    duration_row = next(r for r in rows if r["check_name"] == "video_duration")
    assert duration_row["passed"] == 0


def test_empty_source_scan(media_source, store):
    scanner = IncrementalScanner(media_source, store)
    report = scanner.scan()
    assert report.total_items == 0
    assert report.new_items == 0
