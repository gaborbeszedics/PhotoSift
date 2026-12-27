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

from .checks import CheckConfig, run_technical_checks
from .duplicates import cluster_duplicates, dhash_from_gray
from .ffmpeg import CommandRunner, extract_jpeg_frame, probe_media
from .models import MediaItem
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


#: Analysis stages emitted per item, in order.
STAGE_PROBE = "probe"
STAGE_CHECKS = "checks"
STAGE_FRAME = "frame"
STAGE_VISION = "vision"
STAGE_SCORING = "scoring"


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
    ) -> ScanReport:
        """Run one scan cycle.

        ``progress`` is called after each analyzed item (used by the API layer
        to stream live scan progress over SSE). ``on_event`` receives richer
        :class:`ScanEvent` updates: a ``scan_start`` event with the total item
        count as soon as the folder is enumerated, per-item ``stage`` events
        during analysis, and an ``item_done`` event carrying processed/remaining
        counts and an ETA.
        """
        report = ScanReport()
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
            if not fingerprint_changed and previous:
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
            self._analyze(item, report, on_event=on_event, index=index, pending=pending)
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
            self._compute_dhash(item, probe_ok)

        emit(STAGE_CHECKS)
        results = run_technical_checks(
            item.media_type,
            duration_seconds=duration,
            width=width,
            height=height,
            probe_ok=probe_ok,
            config=self._config,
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

    def _semantic_analysis(self, item: MediaItem) -> SemanticAnalysis | None:
        """Run semantic analysis when an analyzer is configured (best effort)."""
        if self._analyzer is None or self._probe_runner is None:
            return None
        frame = extract_jpeg_frame(item.path, self._probe_runner, ffmpeg_bin=self._ffmpeg_bin)
        if frame is None:
            return None
        frames_b64 = [base64.b64encode(frame).decode("ascii")]
        return self._analyzer.analyze(
            item,
            frames_b64,
            cache_get=self._store.get_semantic_cache,
            cache_put=self._store.save_semantic_cache,
        )

    def _compute_dhash(self, item: MediaItem, probe_ok: bool | None) -> None:
        """Extract a grayscale frame and store its dHash (best effort)."""
        if self._probe_runner is None or not probe_ok:
            return
        from .ffmpeg import extract_gray_bytes

        gray = extract_gray_bytes(item.path, self._probe_runner, ffmpeg_bin=self._ffmpeg_bin)
        if gray is None:
            return
        try:
            self._store.save_dhash(item.item_id, dhash_from_gray(gray))
        except ValueError:
            logger.warning("dHash extraction produced unexpected geometry for %s", item.path)

    def _cluster_duplicates(self) -> int:
        """Recompute duplicate groups from stored hashes; returns group count."""
        hashes = self._store.get_all_hashes()
        groups = cluster_duplicates(hashes, threshold=self._duplicate_threshold)
        self._store.replace_duplicate_groups([(g.anchor_id, list(g.member_ids)) for g in groups])
        return len(groups)
