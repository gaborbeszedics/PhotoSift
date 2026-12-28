"""Tests for the incremental scan orchestrator."""

from __future__ import annotations

import json
from datetime import timedelta

from spmanager.checks import PIXEL_FRAME_HEIGHT, PIXEL_FRAME_WIDTH, CheckConfig
from spmanager.models import MediaType
from spmanager.scanner import IncrementalScanner
from spmanager.vision.analysis import VisionAnalyzer
from tests.conftest import make_item

#: Size of the grayscale frame the scanner requests for pixel-level checks.
PIXEL_FRAME_BYTES = PIXEL_FRAME_WIDTH * PIXEL_FRAME_HEIGHT


def ramp_frame(decreasing: bool = False) -> bytes:
    """Full-size 480x360 horizontal ramp for dHash wiring tests.

    Block-averaged to 9x8 the ramp keeps its direction, so the increasing
    variant hashes to 0 (no left pixel brighter than its right neighbour) and
    the decreasing one sets all 64 bits.
    """
    if decreasing:
        return bytes(
            255 - (x * 255) // (PIXEL_FRAME_WIDTH - 1)
            for y in range(PIXEL_FRAME_HEIGHT)
            for x in range(PIXEL_FRAME_WIDTH)
        )
    return bytes(
        (x * 255) // (PIXEL_FRAME_WIDTH - 1)
        for y in range(PIXEL_FRAME_HEIGHT)
        for x in range(PIXEL_FRAME_WIDTH)
    )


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


def test_force_full_rescan_reanalyzes_unchanged_items(media_source, store):
    """force_full=True is the repair path: even unchanged items are re-analyzed."""
    media_source.set_items([make_item("a"), make_item("b")])
    scanner = IncrementalScanner(media_source, store)
    scanner.scan()

    report = scanner.scan(force_full=True)
    assert report.unchanged_items == 0
    assert set(report.analyzed_item_ids) == {"a", "b"}
    # A subsequent normal scan is incremental again.
    report = scanner.scan()
    assert report.unchanged_items == 2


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


def test_progress_callback_called_per_analyzed_item(media_source, store):
    media_source.set_items([make_item("a"), make_item("b")])
    scanner = IncrementalScanner(media_source, store)
    seen: list[str] = []
    scanner.scan(progress=lambda item: seen.append(item.item_id))
    assert seen == ["a", "b"]


def test_progress_callback_not_called_for_unchanged(media_source, store):
    media_source.set_items([make_item("a")])
    scanner = IncrementalScanner(media_source, store)
    scanner.scan()
    seen: list[str] = []
    scanner.scan(progress=lambda item: seen.append(item.item_id))
    assert seen == []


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
        runner = FakeProbeRunner(probe_json=probe_payload(), gray=ramp_frame())
        scanner = IncrementalScanner(media_source, store, probe_runner=runner)
        scanner.scan()
        hashes = store.get_all_hashes()
        assert "a" in hashes
        # The ramp frame is block-averaged to 9x8: no left pixel is brighter
        # than its right neighbour, so the dHash is all zeros.
        assert hashes["a"] == 0

    def test_pixel_checks_measured_from_gray_frame(self, media_source, store):
        """A decodable gray frame turns black_frame/blur/exposure into real measurements."""
        media_source.set_items([make_item("a")])
        runner = FakeProbeRunner(probe_json=probe_payload(), gray=ramp_frame())
        scanner = IncrementalScanner(media_source, store, probe_runner=runner)
        scanner.scan()
        rows = {r["check_name"]: r for r in store.get_check_results("a")}
        for name in ("black_frame", "blur", "exposure"):
            details = json.loads(rows[name]["details_json"])
            assert details.get("reason") != "not_measured"
        # The ramp spans the full luma range and is not black.
        black = json.loads(rows["black_frame"]["details_json"])
        assert black["luma_mean"] > 16.0
        exposure = json.loads(rows["exposure"]["details_json"])
        assert (exposure["y_min"], exposure["y_max"]) == (0, 255)

    def test_identical_frames_cluster_as_duplicates(self, media_source, store):
        media_source.set_items([make_item("a"), make_item("b")])
        runner = FakeProbeRunner(probe_json=probe_payload(), gray=bytes(PIXEL_FRAME_BYTES))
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
                gray = (
                    bytes(PIXEL_FRAME_BYTES)
                    if AlternatingRunner.calls % 2 == 1
                    else ramp_frame(decreasing=True)
                )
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


class FakeVisionClient:
    """Fake VisionClient returning a canned JSON response."""

    def __init__(self, response: str | Exception) -> None:
        self._response = response
        self.calls = 0

    def chat(self, messages, *, response_format_json=True):
        self.calls += 1
        if isinstance(self._response, Exception):
            raise self._response
        return self._response


class FrameAwareRunner(FakeProbeRunner):
    """Returns JPEG bytes for mjpeg extraction; empty gray keeps pixel checks neutral."""

    def __init__(self, jpeg: bytes = b"\xff\xd8\xff\xd9", gray: bytes = b"") -> None:
        super().__init__(probe_json=probe_payload(), gray=gray)
        self._jpeg = jpeg

    def run_bytes(self, args):
        if "mjpeg" in args:
            return (0, self._jpeg, b"")
        return (0, self._gray, b"")


class TestSemanticIntegration:
    GOOD_ANALYSIS = json.dumps(
        {
            "quality_score": 0.9,
            "relevance_score": 0.95,
            "description": "A nice photo.",
            "tags": ["family"],
            "issues": [],
        }
    )

    def test_score_persisted_for_analyzed_items(self, media_source, store):
        media_source.set_items([make_item("a")])
        scanner = IncrementalScanner(media_source, store, probe_runner=FrameAwareRunner())
        scanner.scan()
        row = store.get_item_score("a")
        assert row is not None
        assert 0.0 <= row["total_score"] <= 1.0
        assert row["category"] in ("keep", "review", "discard-candidate")

    def test_analyzer_result_increases_score(self, media_source, store):
        media_source.set_items([make_item("a")])
        runner = FrameAwareRunner()
        without = IncrementalScanner(media_source, store, probe_runner=runner)
        without.scan()
        base_score = store.get_item_score("a")["total_score"]

        media_source.set_items([])
        store.mark_missing(set())
        media_source.set_items([make_item("a")])
        client = FakeVisionClient(self.GOOD_ANALYSIS)
        analyzer = VisionAnalyzer(client)
        with_semantic = IncrementalScanner(
            media_source, store, probe_runner=runner, analyzer=analyzer
        )
        with_semantic.scan()
        assert client.calls == 1
        assert store.get_item_score("a")["total_score"] > base_score

    def test_endpoint_failure_falls_back_to_technical_only(self, media_source, store):
        from spmanager.vision.client import VisionError

        media_source.set_items([make_item("a")])
        runner = FrameAwareRunner()
        client = FakeVisionClient(VisionError("connection refused"))
        analyzer = VisionAnalyzer(client)
        scanner = IncrementalScanner(media_source, store, probe_runner=runner, analyzer=analyzer)
        report = scanner.scan()
        assert report.analyzed_item_ids == ["a"]
        row = store.get_item_score("a")
        assert row is not None
        assert "semantic" not in json.loads(row["details_json"])

    def test_semantic_cache_prevents_reanalysis(self, media_source, store):
        media_source.set_items([make_item("a")])
        runner = FrameAwareRunner()
        client = FakeVisionClient(self.GOOD_ANALYSIS)
        analyzer = VisionAnalyzer(client)
        scanner = IncrementalScanner(media_source, store, probe_runner=runner, analyzer=analyzer)
        scanner.scan()
        assert client.calls == 1
        assert store.get_semantic_cache("a") is not None

        # Change the fingerprint to force re-analysis; cache must be reused.
        changed = make_item(
            "a",
            size_bytes=4242,
            modified_at=make_item("a").modified_at + timedelta(days=1),
        )
        media_source.set_items([changed])
        scanner.scan()
        assert client.calls == 1  # served from cache, not re-analyzed

    def test_no_analyzer_means_no_semantic_contribution(self, media_source, store):
        media_source.set_items([make_item("a")])
        scanner = IncrementalScanner(media_source, store, probe_runner=FrameAwareRunner())
        scanner.scan()
        row = store.get_item_score("a")
        assert "semantic" not in json.loads(row["details_json"])


class TestScanEvents:
    """Phase 1 progress events: scan_start, stage, item_done with ETA."""

    def test_scan_start_emitted_with_totals(self, media_source, store):
        media_source.set_items([make_item("a"), make_item("b")])
        scanner = IncrementalScanner(media_source, store)
        events = []
        scanner.scan(on_event=events.append)
        starts = [e for e in events if e.type == "scan_start"]
        assert len(starts) == 1
        assert starts[0].total == 2
        assert starts[0].remaining == 2
        assert starts[0].processed == 0

    def test_enumerate_stage_precedes_scan_start(self, media_source, store):
        # The folder-read phase must be announced before list_items() runs so
        # the UI can show feedback while a large tree is being enumerated; the
        # total only becomes known at scan_start, before any per-item work.
        media_source.set_items([make_item("a"), make_item("b")])
        scanner = IncrementalScanner(media_source, store)
        events = []
        scanner.scan(on_event=events.append)
        assert events[0].type == "stage"
        assert events[0].stage == "enumerate"
        start_idx = next(i for i, e in enumerate(events) if e.type == "scan_start")
        first_analysis = next(
            i
            for i, e in enumerate(events)
            if e.type in ("stage", "item_done") and e.stage != "enumerate"
        )
        assert start_idx < first_analysis

    def test_scan_start_reports_only_pending(self, media_source, store):
        media_source.set_items([make_item("a")])
        scanner = IncrementalScanner(media_source, store)
        scanner.scan()  # first scan: everything analyzed
        events = []
        media_source.set_items([make_item("a"), make_item("b")])
        scanner.scan(on_event=events.append)
        # scan_start now fires as soon as the folder is enumerated, so it reports
        # the full inventory (total == 2). Only the new item is actually analyzed,
        # which the item_done events reflect.
        start = next(e for e in events if e.type == "scan_start")
        assert start.total == 2
        done = [e for e in events if e.type == "item_done"]
        assert len(done) == 1  # only the new item "b" needed analysis

    def test_stage_events_emitted_in_order(self, media_source, store):
        media_source.set_items([make_item("a")])
        runner = FrameAwareRunner()
        client = FakeVisionClient(TestSemanticIntegration.GOOD_ANALYSIS)
        analyzer = VisionAnalyzer(client)
        scanner = IncrementalScanner(media_source, store, probe_runner=runner, analyzer=analyzer)
        events = []
        scanner.scan(on_event=events.append)
        stages = [e.stage for e in events if e.type == "stage"]
        assert stages == ["enumerate", "probe", "checks", "frame", "vision", "scoring"]

    def test_item_done_carries_counts_and_eta(self, media_source, store):
        media_source.set_items([make_item("a"), make_item("b")])
        scanner = IncrementalScanner(media_source, store)
        events = []
        scanner.scan(on_event=events.append)
        done = [e for e in events if e.type == "item_done"]
        assert len(done) == 2
        assert [(e.processed, e.remaining) for e in done] == [(1, 1), (2, 0)]
        assert all(e.eta_seconds is not None and e.eta_seconds >= 0 for e in done)

    def test_no_events_without_callback(self, media_source, store):
        # Backward compatibility: scan() without on_event still works.
        media_source.set_items([make_item("a")])
        scanner = IncrementalScanner(media_source, store)
        report = scanner.scan()
        assert report.analyzed_item_ids == ["a"]


class TestParallelAnalysis:
    """Phase 2: ThreadPoolExecutor-based parallel analysis."""

    def test_parallel_scan_analyzes_all_items(self, media_source, store):
        media_source.set_items([make_item(f"item-{i}") for i in range(8)])
        scanner = IncrementalScanner(media_source, store, max_workers=4)
        report = scanner.scan()
        assert report.new_items == 8
        assert set(report.analyzed_item_ids) == {f"item-{i}" for i in range(8)}

    def test_parallel_matches_sequential_results(self, media_source, store):
        items = [make_item(f"p{i}") for i in range(6)]
        media_source.set_items(items)
        ids = [f"p{i}" for i in range(6)]
        IncrementalScanner(media_source, store, max_workers=1).scan()
        seq_scores = {i: store.get_item_score(i)["total_score"] for i in ids}

        # Fresh store for the parallel run to avoid fingerprint short-circuits.
        import tempfile
        from pathlib import Path

        from spmanager.storage import ScanStore

        with tempfile.TemporaryDirectory() as tmp:
            par_store = ScanStore(Path(tmp) / "par.db")
            IncrementalScanner(media_source, par_store, max_workers=4).scan()
            par_scores = {i: par_store.get_item_score(i)["total_score"] for i in ids}
            par_store.close()
        assert par_scores == seq_scores

    def test_parallel_progress_events_are_complete(self, media_source, store):
        media_source.set_items([make_item(f"w{i}") for i in range(5)])
        scanner = IncrementalScanner(media_source, store, max_workers=3)
        events = []
        scanner.scan(on_event=events.append)
        done = [e for e in events if e.type == "item_done"]
        assert len(done) == 5
        assert sorted(e.processed for e in done) == [1, 2, 3, 4, 5]
        # Exactly one event reports the final state.
        final = [e for e in done if e.remaining == 0]
        assert len(final) == 1

    def test_worker_exception_isolated_per_item(self, media_source, store):
        # One broken file must not abort the whole cycle: the scan completes
        # and records the failed items instead of raising.
        media_source.set_items([make_item("a"), make_item("b")])

        class BrokenRunner(FakeProbeRunner):
            def run(self, args):
                raise RuntimeError("worker boom")

        scanner = IncrementalScanner(
            media_source, store, probe_runner=BrokenRunner(), max_workers=2
        )
        report = scanner.scan()
        assert report.failed_items == 2
        assert set(report.failed_item_ids) == {"a", "b"}
        assert report.analyzed_item_ids == []

    def test_sequential_worker_exception_isolated(self, media_source, store):
        media_source.set_items([make_item("a")])

        class BrokenRunner(FakeProbeRunner):
            def run(self, args):
                raise RuntimeError("worker boom")

        scanner = IncrementalScanner(media_source, store, probe_runner=BrokenRunner())
        report = scanner.scan()
        assert report.failed_items == 1
        assert report.failed_item_ids == ["a"]

    def test_max_workers_below_one_clamps_to_one(self, media_source, store):
        media_source.set_items([make_item("a")])
        scanner = IncrementalScanner(media_source, store, max_workers=0)
        assert scanner._max_workers == 1  # noqa: SLF001 - behavior check
        report = scanner.scan()
        assert report.analyzed_item_ids == ["a"]


class TestVisionFailureMarker:
    """A failed semantic analysis must be visible, not silent."""

    def test_endpoint_failure_records_vision_marker(self, media_source, store):
        from spmanager.vision.client import VisionError

        media_source.set_items([make_item("a")])
        client = FakeVisionClient(VisionError("connection refused"))
        analyzer = VisionAnalyzer(client)
        scanner = IncrementalScanner(
            media_source, store, probe_runner=FrameAwareRunner(), analyzer=analyzer
        )
        scanner.scan()
        rows = {r["check_name"]: r for r in store.get_check_results("a")}
        assert "vision" in rows
        assert json.loads(rows["vision"]["details_json"])["reason"] == "unavailable"

    def test_successful_analysis_leaves_no_marker(self, media_source, store):
        media_source.set_items([make_item("a")])
        client = FakeVisionClient(TestSemanticIntegration.GOOD_ANALYSIS)
        analyzer = VisionAnalyzer(client)
        scanner = IncrementalScanner(
            media_source, store, probe_runner=FrameAwareRunner(), analyzer=analyzer
        )
        scanner.scan()
        rows = {r["check_name"]: r for r in store.get_check_results("a")}
        assert "vision" not in rows


class TestReanalyzeItem:
    """Single-item re-analysis with rescoring (rev 14)."""

    def test_unknown_item_returns_none(self, media_source, store):
        scanner = IncrementalScanner(media_source, store)
        assert scanner.reanalyze_item("nope") is None

    def test_reanalyze_reruns_checks_and_rescores(self, media_source, store):
        media_source.set_items([make_item("a")])
        scanner = IncrementalScanner(media_source, store, probe_runner=FrameAwareRunner())
        scanner.scan()
        before = store.get_item_score("a")["total_score"]
        detail = scanner.reanalyze_item("a", "all")
        assert detail is not None
        after = store.get_item_score("a")["total_score"]
        assert after == before  # deterministic re-run yields the same score
        assert detail["score"]["total_score"] == after

    def test_vision_reanalyze_bypasses_cache(self, media_source, store):
        media_source.set_items([make_item("a")])
        client = FakeVisionClient(TestSemanticIntegration.GOOD_ANALYSIS)
        analyzer = VisionAnalyzer(client)
        scanner = IncrementalScanner(
            media_source, store, probe_runner=FrameAwareRunner(), analyzer=analyzer
        )
        scanner.scan()
        assert client.calls == 1
        detail = scanner.reanalyze_item("a", "vision")
        assert client.calls == 2  # cache bypassed: a fresh model call happened
        assert detail is not None
        assert detail["semantic"] is not None

    def test_technical_target_keeps_semantic_contribution(self, media_source, store):
        media_source.set_items([make_item("a")])
        client = FakeVisionClient(TestSemanticIntegration.GOOD_ANALYSIS)
        analyzer = VisionAnalyzer(client)
        scanner = IncrementalScanner(
            media_source, store, probe_runner=FrameAwareRunner(), analyzer=analyzer
        )
        scanner.scan()
        detail = scanner.reanalyze_item("a", "blur")
        assert detail is not None
        contributions = json.loads(detail["score"]["details_json"])
        assert "semantic" in contributions  # cached verdict still counted


class TestSemanticUpdate:
    """Human-corrected semantic verdicts are persisted and rescored (rev 20)."""

    PAYLOAD = {
        "quality_score": 0.9,
        "relevance_score": 0.8,
        "description": "a sunset over the lake",
        "tags": ["Sunset", " lake "],
        "issues": [],
    }

    def test_unknown_item_returns_none(self, media_source, store):
        scanner = IncrementalScanner(media_source, store)
        assert scanner.update_semantic("nope", dict(self.PAYLOAD)) is None

    def test_update_persists_and_rescores(self, media_source, store):
        media_source.set_items([make_item("a")])
        scanner = IncrementalScanner(media_source, store)
        scanner.scan()
        detail = scanner.update_semantic("a", dict(self.PAYLOAD))
        assert detail is not None
        semantic = detail["semantic"]
        assert semantic["description"] == "a sunset over the lake"
        # Tags are normalized: trimmed and lowercased.
        assert semantic["tags"] == ["sunset", "lake"]
        # The stored score was recalculated with the corrected verdict.
        contributions = json.loads(store.get_item_score("a")["details_json"])
        assert "semantic" in contributions
        # The cached payload reflects the correction, not the model output.
        cached = json.loads(store.get_semantic_cache("a"))
        assert cached["quality_score"] == 0.9
