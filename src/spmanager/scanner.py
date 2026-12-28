"""Incremental scan orchestrator (ADR-0008: polling-based).

A scan cycle:
1. Enumerate items from the configured :class:`MediaSource`.
2. For each item, compare its fingerprint with the stored one.
3. Analyze only new/changed items; persist results.
4. Remove items that disappeared from the source.
"""

from __future__ import annotations

import base64
import json
import logging
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import cast

from .checks import (
    PIXEL_FRAME_HEIGHT,
    PIXEL_FRAME_WIDTH,
    CheckConfig,
    frame_luma_stats,
    laplacian_variance,
    run_technical_checks,
)
from .duplicates import cluster_duplicates, dhash_from_gray, gray_block_average
from .ffmpeg import CommandRunner, extract_jpeg_frame, probe_media
from .models import CheckResult, MediaItem, MediaType
from .scoring import ScoringConfig, score_item
from .source import MediaSource
from .storage import ScanStore
from .vision.analysis import SemanticAnalysis, VisionAnalyzer

logger = logging.getLogger(__name__)


@dataclass
class ScanReport:
    """Summary of one scan cycle."""

    total_items: int = 0
    new_items: int = 0
    changed_items: int = 0
    unchanged_items: int = 0
    removed_items: int = 0
    duplicate_groups: int = 0
    analyzed_item_ids: list[str] = field(default_factory=list)
    #: Items whose analysis raised an exception; the scan continues past them.
    failed_items: int = 0
    failed_item_ids: list[str] = field(default_factory=list)


#: Analysis stages emitted per item, in order.
STAGE_ENUMERATE = "enumerate"
STAGE_PROBE = "probe"
STAGE_CHECKS = "checks"
STAGE_FRAME = "frame"
STAGE_VISION = "vision"
STAGE_SCORING = "scoring"


@dataclass(frozen=True)
class PixelMeasurements:
    """Pixel-level check inputs derived from one grayscale frame.

    Produced by a single FFmpeg decode (see ``PIXEL_FRAME_WIDTH/HEIGHT``) and
    fed into the black_frame, blur and exposure checks; the same frame is
    block-averaged to 9x8 for the duplicate dHash.
    """

    luma_mean: float
    luma_std: float
    laplacian_variance: float
    y_min: int
    y_max: int


@dataclass(frozen=True)
class ScanEvent:
    """Progress event emitted during a scan cycle.

    ``type`` is one of ``scan_start``, ``stage``, or ``item_done``. Stage and
    item events carry the current ``processed``/``remaining`` counts so the
    API layer can compute progress and ETA without extra bookkeeping.
    """

    type: str
    stage: str | None = None
    item_id: str | None = None
    path: str | None = None
    processed: int = 0
    remaining: int = 0
    total: int = 0
    eta_seconds: float | None = None


class IncrementalScanner:
    """Coordinates source enumeration, change detection, and analysis.

    When a ``probe_runner`` is supplied, each analyzed item is additionally
    probed with FFmpeg/ffprobe for measured metadata and a dHash is computed
    for duplicate clustering. Without a runner the scanner works on source
    metadata only (useful for tests and metadata-only passes).
    """

    def __init__(
        self,
        source: MediaSource,
        store: ScanStore,
        config: CheckConfig | None = None,
        probe_runner: CommandRunner | None = None,
        *,
        ffmpeg_bin: str = "ffmpeg",
        ffprobe_bin: str = "ffprobe",
        duplicate_threshold: int = 5,
        analyzer: VisionAnalyzer | None = None,
        scoring_config: ScoringConfig | None = None,
        max_workers: int = 1,
    ) -> None:
        self._source = source
        self._store = store
        self._config = config or CheckConfig()
        self._probe_runner = probe_runner
        self._ffmpeg_bin = ffmpeg_bin
        self._ffprobe_bin = ffprobe_bin
        self._duplicate_threshold = duplicate_threshold
        self._analyzer = analyzer
        self._scoring_config = scoring_config or ScoringConfig()
        #: Number of analysis workers; 1 keeps the sequential behavior.
        self._max_workers = max(1, max_workers)
        #: Guards report mutations when analysis runs in parallel.
        self._report_lock = threading.Lock()

    def scan(
        self,
        progress: Callable[[MediaItem], None] | None = None,
        on_event: Callable[[ScanEvent], None] | None = None,
        *,
        force_full: bool = False,
    ) -> ScanReport:
        """Run one scan cycle.

        ``progress`` is called after each analyzed item (used by the API layer
        to stream live scan progress over SSE). ``on_event`` receives richer
        :class:`ScanEvent` updates: a ``scan_start`` event with the total item
        count as soon as the folder is enumerated, per-item ``stage`` events
        during analysis, and an ``item_done`` event carrying processed/remaining
        counts and an ETA.

        ``force_full=True`` re-analyzes **every** item regardless of stored
        fingerprints — the repair path when previously recorded results are
        wrong (a normal incremental scan only touches new/changed items).
        """
        report = ScanReport()
        # Announce the (potentially slow) folder-read phase before it starts so
        # the UI can show feedback while ``list_items`` walks the tree; the
        # total is unknown until enumeration finishes.
        if on_event is not None:
            on_event(ScanEvent(type="stage", stage=STAGE_ENUMERATE))
        items = self._source.list_items()
        report.total_items = len(items)

        # Announce the full inventory right away so the UI can show the total
        # before the (slower) fingerprint and analysis passes begin. ``remaining``
        # is a best-effort estimate until pass 1 determines which items are pending;
        # the per-item events below carry the accurate counts.
        if on_event is not None:
            on_event(
                ScanEvent(type="scan_start", processed=0, remaining=len(items), total=len(items))
            )

        seen_ids: set[str] = set()

        # Pass 1: fingerprint check only, so the pending list (and therefore
        # progress totals) is known before any analysis starts.
        pending: list[MediaItem] = []
        for item in items:
            seen_ids.add(item.item_id)
            # Check existence BEFORE upsert: upsert returns True for both
            # brand-new and changed items, so the prior state decides.
            existed_before = self._store.get_fingerprint(item.item_id) is not None
            fingerprint_changed = self._store.upsert_item(
                item.item_id,
                item.path,
                item.media_type,
                item.size_bytes,
                item.modified_at,
                width=item.width,
                height=item.height,
                duration_seconds=item.duration_seconds,
            )
            previous = self._store.get_check_results(item.item_id)
            if not force_full and not fingerprint_changed and previous:
                report.unchanged_items += 1
                continue
            if existed_before:
                report.changed_items += 1
            else:
                report.new_items += 1
            pending.append(item)

        # Pass 2: analyze pending items, emitting stage + progress events.
        # With max_workers > 1 the analysis runs in a thread pool (ffprobe /
        # ffmpeg subprocesses and vision HTTP calls are I/O-bound); store
        # writes are serialized by LockedConnection and report mutations by
        # _report_lock. item_done/progress events stay ordered by completion.
        started = time.monotonic()
        done_count = 0

        def run_item(index: int, item: MediaItem) -> None:
            nonlocal done_count
            if on_event is not None:
                elapsed = time.monotonic() - started
                per_item = elapsed / (done_count or 1)
                on_event(
                    ScanEvent(
                        type="stage",
                        stage=STAGE_PROBE,
                        item_id=item.item_id,
                        path=item.path,
                        processed=done_count,
                        remaining=len(pending) - done_count,
                        total=len(items),
                        eta_seconds=per_item * (len(pending) - done_count),
                    )
                )
            # One broken file must never abort the whole cycle: isolate
            # per-item failures, record them in the report, and continue.
            try:
                self._analyze(item, report, on_event=on_event, index=index, pending=pending)
            except Exception:  # noqa: BLE001 - deliberate per-item isolation
                logger.exception("analysis failed for %s", item.path)
                with self._report_lock:
                    report.failed_items += 1
                    report.failed_item_ids.append(item.item_id)
            if progress is not None:
                progress(item)
            with self._report_lock:
                done_count += 1
                completed = done_count
            if on_event is not None:
                elapsed = time.monotonic() - started
                per_item = elapsed / completed
                remaining = len(pending) - completed
                on_event(
                    ScanEvent(
                        type="item_done",
                        item_id=item.item_id,
                        path=item.path,
                        processed=completed,
                        remaining=remaining,
                        total=len(items),
                        eta_seconds=per_item * remaining,
                    )
                )

        if self._max_workers == 1:
            for index, item in enumerate(pending):
                run_item(index, item)
        else:
            with ThreadPoolExecutor(max_workers=self._max_workers) as pool:
                futures = [pool.submit(run_item, index, item) for index, item in enumerate(pending)]
                for future in futures:
                    future.result()  # re-raise worker exceptions on the scan thread

        report.removed_items = len(self._store.mark_missing(seen_ids))
        report.duplicate_groups = self._cluster_duplicates()
        logger.info(
            "scan complete: %d total, %d new, %d changed, %d unchanged, %d removed, "
            "%d duplicate groups",
            report.total_items,
            report.new_items,
            report.changed_items,
            report.unchanged_items,
            report.removed_items,
            report.duplicate_groups,
        )
        return report

    def _analyze(
        self,
        item: MediaItem,
        report: ScanReport,
        *,
        on_event: Callable[[ScanEvent], None] | None = None,
        index: int = 0,
        pending: list[MediaItem] | None = None,
    ) -> None:
        duration = item.duration_seconds
        width = item.width
        height = item.height
        probe_ok: bool | None = None
        pixel: PixelMeasurements | None = None

        def emit(stage: str) -> None:
            if on_event is None:
                return
            remaining = (len(pending) - index - 1) if pending is not None else 0
            on_event(
                ScanEvent(
                    type="stage",
                    stage=stage,
                    item_id=item.item_id,
                    path=item.path,
                    processed=index,
                    remaining=remaining,
                )
            )

        if self._probe_runner is not None:
            probe = probe_media(item.path, self._probe_runner, self._ffprobe_bin)
            probe_ok = probe.ok
            duration = probe.duration_seconds if probe.duration_seconds is not None else duration
            width = probe.width if probe.width is not None else width
            height = probe.height if probe.height is not None else height
            pixel = self._pixel_measurements(item, probe_ok)

        emit(STAGE_CHECKS)
        results = run_technical_checks(
            item.media_type,
            duration_seconds=duration,
            width=width,
            height=height,
            probe_ok=probe_ok,
            config=self._config,
            luma_mean=pixel.luma_mean if pixel else None,
            luma_std=pixel.luma_std if pixel else None,
            laplacian_variance=pixel.laplacian_variance if pixel else None,
            y_min=pixel.y_min if pixel else None,
            y_max=pixel.y_max if pixel else None,
        )
        for result in results:
            self._store.save_check_result(
                item.item_id,
                result.check_name,
                result.passed,
                result.score,
                json.dumps(result.details, sort_keys=True),
            )

        if self._analyzer is not None and self._probe_runner is not None:
            emit(STAGE_FRAME)
        semantic = self._semantic_analysis(item)
        if self._analyzer is not None and self._probe_runner is not None:
            emit(STAGE_VISION)
        self._record_vision_status(item.item_id, semantic)
        emit(STAGE_SCORING)
        score = score_item(results, semantic, self._scoring_config)
        self._store.save_item_score(
            item.item_id,
            score.total_score,
            score.category.value,
            score.hard_rule_triggered,
            json.dumps(score.contributions, sort_keys=True),
        )
        with self._report_lock:
            report.analyzed_item_ids.append(item.item_id)

    def _semantic_analysis(
        self, item: MediaItem, *, use_cache: bool = True
    ) -> SemanticAnalysis | None:
        """Run semantic analysis when an analyzer is configured (best effort).

        ``use_cache=False`` forces a fresh model call (used by single-item
        re-analysis so the user actually gets a new verdict).
        """
        if self._analyzer is None or self._probe_runner is None:
            return None
        frame = extract_jpeg_frame(item.path, self._probe_runner, ffmpeg_bin=self._ffmpeg_bin)
        if frame is None:
            # Make the skip visible: without a decodable frame no request is
            # ever sent to the vision endpoint (the ffmpeg layer logs why).
            logger.warning("semantic analysis skipped for %s: no decodable frame", item.path)
            return None
        frames_b64 = [base64.b64encode(frame).decode("ascii")]
        return self._analyzer.analyze(
            item,
            frames_b64,
            use_cache=use_cache,
            cache_get=self._store.get_semantic_cache,
            cache_put=self._store.save_semantic_cache,
        )

    def _record_vision_status(self, item_id: str, semantic: SemanticAnalysis | None) -> None:
        """Persist an informational ``vision`` check row when semantic analysis failed.

        The row is not part of the scoring weights; it only makes the failure
        visible in the UI so the item can be marked as partially analyzed and
        the semantic check re-run on demand. A successful analysis removes any
        stale marker.
        """
        if self._analyzer is None or self._probe_runner is None:
            return
        if semantic is None:
            self._store.save_check_result(
                item_id, "vision", False, 0.0, json.dumps({"reason": "unavailable"})
            )
        else:
            self._store.delete_check_result(item_id, "vision")

    def _pixel_measurements(
        self, item: MediaItem, probe_ok: bool | None
    ) -> PixelMeasurements | None:
        """Extract one grayscale frame and derive pixel-level check inputs.

        A single FFmpeg decode feeds the black_frame/blur/exposure statistics
        and the duplicate dHash (block-averaged to 9x8). Returns ``None`` when
        no measurement is possible; failures are logged, never fatal.
        """
        if self._probe_runner is None or not probe_ok:
            return None
        from .ffmpeg import extract_gray_bytes

        gray = extract_gray_bytes(
            item.path,
            self._probe_runner,
            width=PIXEL_FRAME_WIDTH,
            height=PIXEL_FRAME_HEIGHT,
            ffmpeg_bin=self._ffmpeg_bin,
        )
        if gray is None:
            return None
        try:
            mean, std, y_min, y_max = frame_luma_stats(gray)
            variance = laplacian_variance(gray, PIXEL_FRAME_WIDTH, PIXEL_FRAME_HEIGHT)
        except ValueError:
            logger.warning("pixel measurement failed for %s (unexpected geometry)", item.path)
            return None
        try:
            small = gray_block_average(gray, PIXEL_FRAME_WIDTH, PIXEL_FRAME_HEIGHT)
            self._store.save_dhash(item.item_id, dhash_from_gray(small))
        except ValueError:
            logger.warning("dHash extraction produced unexpected geometry for %s", item.path)
        return PixelMeasurements(
            luma_mean=mean,
            luma_std=std,
            laplacian_variance=variance,
            y_min=y_min,
            y_max=y_max,
        )

    #: Technical check names this scanner can re-run (see :meth:`reanalyze_item`).
    TECHNICAL_CHECKS = frozenset(
        {"resolution", "corruption", "video_duration", "black_frame", "blur", "exposure"}
    )

    def update_semantic(self, item_id: str, payload: dict[str, object]) -> dict[str, object] | None:
        """Persist a human-corrected semantic verdict and recalculate the item score."""
        if self._store.get_item_meta(item_id) is None:
            return None
        try:
            raw = json.dumps(payload, ensure_ascii=False)
            from .vision.analysis import parse_analysis_response

            semantic = parse_analysis_response(raw)
        except (ValueError, TypeError):
            return None
        # Store the normalized verdict (trimmed/lowercased tags, clamped
        # scores) so the cache always matches what scoring consumed.
        normalized = json.dumps(
            {
                "quality_score": semantic.quality_score,
                "relevance_score": semantic.relevance_score,
                "description": semantic.description,
                "tags": list(semantic.tags),
                "issues": list(semantic.issues),
            },
            ensure_ascii=False,
        )
        self._store.save_semantic_cache(item_id, normalized)
        self._record_vision_status(item_id, semantic)
        results = self._stored_check_results(item_id)
        score = score_item(results, semantic, self._scoring_config)
        self._store.save_item_score(
            item_id,
            score.total_score,
            score.category.value,
            score.hard_rule_triggered,
            json.dumps(score.contributions, sort_keys=True),
        )
        return self._store.get_item_detail(item_id)

    def reanalyze_item(self, item_id: str, target: str = "all") -> dict[str, object] | None:
        """Re-run analysis for one stored item and rescore it.

        ``target`` is ``"all"``, ``"vision"``, or a technical check name. The
        technical checks share a single FFprobe pass, so any technical target
        re-runs the whole technical set; ``"vision"`` re-runs only the semantic
        analysis (bypassing the cache). Scoring always runs afterwards so the
        stored score reflects the fresh results together with the remaining
        stored ones. Returns the updated item detail, or None when unknown.
        """
        meta = self._store.get_item_meta(item_id)
        if meta is None:
            return None
        logger.info("re-analyzing item %s (%s), target=%s", item_id, meta["path"], target)
        item = MediaItem(
            item_id=item_id,
            path=str(meta["path"]),
            media_type=MediaType(str(meta["media_type"])),
            size_bytes=cast(int, meta["size_bytes"]),
            modified_at=datetime.fromtimestamp(cast(float, meta["modified_at"]), tz=UTC),
            width=cast("int | None", meta["width"]),
            height=cast("int | None", meta["height"]),
            duration_seconds=cast("float | None", meta["duration_seconds"]),
        )
        run_technical = target == "all" or target in self.TECHNICAL_CHECKS
        run_semantic = target == "all" or target == "vision"

        results = self._stored_check_results(item_id)
        if run_technical and self._probe_runner is not None:
            probe = probe_media(item.path, self._probe_runner, self._ffprobe_bin)
            duration = (
                probe.duration_seconds
                if probe.duration_seconds is not None
                else item.duration_seconds
            )
            width = probe.width if probe.width is not None else item.width
            height = probe.height if probe.height is not None else item.height
            pixel = self._pixel_measurements(item, probe.ok)
            results = run_technical_checks(
                item.media_type,
                duration_seconds=duration,
                width=width,
                height=height,
                probe_ok=probe.ok,
                config=self._config,
                luma_mean=pixel.luma_mean if pixel else None,
                luma_std=pixel.luma_std if pixel else None,
                laplacian_variance=pixel.laplacian_variance if pixel else None,
                y_min=pixel.y_min if pixel else None,
                y_max=pixel.y_max if pixel else None,
            )
            for result in results:
                self._store.save_check_result(
                    item.item_id,
                    result.check_name,
                    result.passed,
                    result.score,
                    json.dumps(result.details, sort_keys=True),
                )

        semantic: SemanticAnalysis | None = None
        if run_semantic and self._analyzer is not None and self._probe_runner is not None:
            semantic = self._semantic_analysis(item, use_cache=False)
            if semantic is None:
                logger.warning(
                    "re-analysis of %s produced no semantic verdict (target=%s)",
                    item.path,
                    target,
                )
            self._record_vision_status(item.item_id, semantic)
        elif semantic is None and not run_semantic:
            # Keep any previously cached verdict for scoring purposes.
            cached = self._store.get_semantic_cache(item_id)
            if cached is not None:
                try:
                    from .vision.analysis import parse_analysis_response

                    semantic = parse_analysis_response(cached)
                except ValueError:
                    semantic = None

        score = score_item(results, semantic, self._scoring_config)
        self._store.save_item_score(
            item.item_id,
            score.total_score,
            score.category.value,
            score.hard_rule_triggered,
            json.dumps(score.contributions, sort_keys=True),
        )
        return self._store.get_item_detail(item_id)

    def _stored_check_results(self, item_id: str) -> list[CheckResult]:
        """Rebuild CheckResult objects from stored rows (excluding the vision marker)."""
        results: list[CheckResult] = []
        for row in self._store.get_check_results(item_id):
            name = str(row["check_name"])
            if name == "vision":
                continue
            try:
                details = json.loads(str(row["details_json"]))
            except json.JSONDecodeError:
                details = {}
            results.append(CheckResult(name, bool(row["passed"]), float(row["score"]), details))
        return results

    def _cluster_duplicates(self) -> int:
        """Recompute duplicate groups from stored hashes; returns group count."""
        hashes = self._store.get_all_hashes()
        groups = cluster_duplicates(hashes, threshold=self._duplicate_threshold)
        self._store.replace_duplicate_groups([(g.anchor_id, list(g.member_ids)) for g in groups])
        return len(groups)
