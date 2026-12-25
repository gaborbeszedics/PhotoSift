"""Tests for the incremental scan orchestrator."""

from __future__ import annotations

import json
from datetime import timedelta

from spmanager.checks import CheckConfig
from spmanager.models import MediaType
from spmanager.scanner import IncrementalScanner
from tests.conftest import make_item


class FakeProbeRunner:
    """Fake CommandRunner returning canned ffprobe/ffmpeg output."""

    def __init__(self, probe_json: str = "", gray: bytes = b"", rc: int = 0) -> None:
        self._probe_json = probe_json
        self._gray = gray
        self._rc = rc

    def run(self, args):
        if args[0] == "ffprobe":
            return (self._rc, self._probe_json, "")
        return (0, "", "")

    def run_bytes(self, args):
        return (self._rc, self._gray, b"")


def probe_payload(duration="12.5", width=1920, height=1080) -> str:
    return json.dumps(
        {
            "streams": [{"codec_type": "video", "width": width, "height": height}],
            "format": {"duration": duration},
        }
    )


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


class TestProbeIntegration:
    def test_probe_overrides_metadata_and_persists_corruption_check(self, media_source, store):
        media_source.set_items([make_item("a")])
        runner = FakeProbeRunner(probe_json=probe_payload(duration="3.0", width=640, height=480))
        scanner = IncrementalScanner(media_source, store, probe_runner=runner)
        scanner.scan()
        rows = {r["check_name"]: r for r in store.get_check_results("a")}
        assert rows["corruption"]["passed"] == 1
        # Measured duration 3.0 s on a photo does not trigger video_duration,
        # but resolution check must use the measured 640x480 (passes, > 64px).
        assert rows["resolution"]["passed"] == 1

    def test_failed_probe_marks_corruption(self, media_source, store):
        media_source.set_items([make_item("a")])
        runner = FakeProbeRunner(probe_json="not json", rc=1)
        scanner = IncrementalScanner(media_source, store, probe_runner=runner)
        scanner.scan()
        rows = {r["check_name"]: r for r in store.get_check_results("a")}
        assert rows["corruption"]["passed"] == 0

    def test_dhash_computed_and_stored(self, media_source, store):
        media_source.set_items([make_item("a")])
        runner = FakeProbeRunner(probe_json=probe_payload(), gray=bytes(range(72)))
        scanner = IncrementalScanner(media_source, store, probe_runner=runner)
        scanner.scan()
        hashes = store.get_all_hashes()
        assert "a" in hashes
        # bytes(range(72)) is an increasing gradient: no left pixel is brighter
        # than its right neighbour, so the dHash is all zeros.
        assert hashes["a"] == 0

    def test_identical_frames_cluster_as_duplicates(self, media_source, store):
        media_source.set_items([make_item("a"), make_item("b")])
        runner = FakeProbeRunner(probe_json=probe_payload(), gray=bytes(72))
        scanner = IncrementalScanner(media_source, store, probe_runner=runner)
        report = scanner.scan()
        assert report.duplicate_groups == 1
        groups = store.get_duplicate_groups()
        assert len(groups) == 1
        assert set(groups[0][1]) == {"a", "b"}

    def test_different_frames_no_duplicates(self, media_source, store):
        media_source.set_items([make_item("a"), make_item("b")])

        class AlternatingRunner(FakeProbeRunner):
            calls = 0

            def run_bytes(self, args):
                AlternatingRunner.calls += 1
                gray = bytes(72) if AlternatingRunner.calls % 2 == 1 else bytes(range(72))
                return (0, gray, b"")

        scanner = IncrementalScanner(media_source, store, probe_runner=AlternatingRunner())
        report = scanner.scan()
        assert report.duplicate_groups == 0

    def test_no_runner_skips_probe_and_dhash(self, media_source, store):
        media_source.set_items([make_item("a")])
        scanner = IncrementalScanner(media_source, store)
        scanner.scan()
        rows = {r["check_name"]: r for r in store.get_check_results("a")}
        assert json.loads(rows["corruption"]["details_json"])["reason"] == "not_probed"
        assert store.get_all_hashes() == {}
