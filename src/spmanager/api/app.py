"""Application layer: wires stores, scan service, and HTTP endpoints (ADR-0012).

``App.handle`` is a pure request→response function; the socket adapter in
``server.py`` is the only I/O boundary, keeping endpoint logic unit-testable.
"""

from __future__ import annotations

import json
import logging
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import asdict
from pathlib import Path
from typing import Any, Protocol

from ..dsm.client import DsmClient, DsmCredentials
from ..dsm.photos import SynologyPhotosSource
from ..ffmpeg import CommandRunner, extract_jpeg_frame
from ..filesystem import FilesystemError, browse_dir, ensure_writable
from ..local_source import LocalFolderSource
from ..models import MediaItem
from ..scanner import STAGE_ENUMERATE, ScanEvent, ScanReport
from ..storage import REVIEW_STATUSES, ScanStore
from ..version import BUILD, BUILD_TIME, VERSION
from ..vision.client import VisionClient, VisionConfig
from ..webp_meta import inherit_metadata
from .auth import AuthStore
from .export import build_csv_export
from .http import ApiError, Request, Response
from .router import Router
from .settings import SettingsStore, parse_bool

logger = logging.getLogger(__name__)

#: Paths reachable without a session token.
PUBLIC_PATHS = frozenset({"/api/health", "/api/auth/status", "/api/auth/login", "/api/version"})

#: Sentinel returned in place of real secrets; PUT keeps the stored value when seen.
#: Legacy: GET now returns real values so the UI can reveal them on demand; the
#: sentinel is still accepted on PUT so older clients keep working.
MASKED = "__masked__"

#: Settings sections accepted by ``PUT /api/settings``.
SETTINGS_SECTIONS = ("vision", "scoring", "dsm")

#: Image extensions eligible for WebP compression (estimate + actual).
IMAGE_EXTS = frozenset({".jpg", ".jpeg", ".png", ".bmp", ".tiff", ".tif", ".gif"})

#: Image formats browsers cannot render natively. When served via ``/file`` these
#: are transcoded to JPEG with FFmpeg so the media viewer can display them.
NON_BROWSER_IMAGE_EXTS = frozenset({".heic", ".heif", ".tiff", ".tif"})

#: Sections carrying secret fields (kept for validation and legacy mask handling).
SECRET_FIELDS: dict[str, str] = {"vision": "api_key", "dsm": "password"}


class Scannable(Protocol):
    """Minimal scanner surface used by :class:`ScanService`."""

    def scan(
        self,
        progress: Callable[[MediaItem], None] | None = None,
        on_event: Callable[[ScanEvent], None] | None = None,
        *,
        force_full: bool = False,
    ) -> ScanReport: ...


def _sse_event(event_type: str, data: Any) -> bytes:
    return f"event: {event_type}\ndata: {json.dumps(data)}\n\n".encode()


def _tail_lines(path: Path, count: int, chunk_size: int = 8192) -> list[str]:
    """Return the last ``count`` lines of a text file without loading it all.

    Reads backwards in chunks so large service logs stay cheap to serve.
    """
    with path.open("rb") as handle:
        handle.seek(0, 2)
        position = handle.tell()
        collected: list[str] = []
        while position > 0 and len(collected) <= count:
            read_size = min(chunk_size, position)
            position -= read_size
            handle.seek(position)
            chunk = handle.read(read_size).decode("utf-8", errors="replace")
            lines = chunk.splitlines()
            collected = lines + collected
    return collected[-count:]


class ScanService:
    """Runs scans in a background thread and publishes progress events.

    Subscribers receive Server-Sent Event chunks: a status snapshot on connect,
    then one ``item`` event per analyzed item while a scan is running, ending
    with ``done`` or ``error``.
    """

    def __init__(self, scanner_factory: Callable[[], Scannable]) -> None:
        self._factory = scanner_factory
        self._lock = threading.Lock()
        self._subscribers: list[list[dict[str, Any]]] = []
        self.state = "idle"
        self.last_report: dict[str, Any] | None = None
        self.error: str | None = None
        self._ever_started = False
        self.progress: dict[str, Any] | None = None
        #: item_id -> current stage/path while items are being analyzed in
        #: parallel (Phase 2); cleared when an item finishes.
        self.item_stages: dict[str, dict[str, Any]] = {}
        #: Set by start(force_full=True): re-analyze every stored item.
        self._force_full = False

    def start(self, *, force_full: bool = False) -> bool:
        """Start a scan in the background. Returns False if one is running."""
        with self._lock:
            if self.state == "running":
                return False
            self.state = "running"
            self.error = None
            self._force_full = force_full
            self.progress = None
            self.item_stages = {}
            self._ever_started = True
            threading.Thread(target=self._run, daemon=True).start()
            return True

    def status(self) -> dict[str, Any]:
        with self._lock:
            return {
                "state": self.state,
                "last_report": self.last_report,
                "error": self.error,
                "progress": self.progress,
                "item_stages": dict(self.item_stages),
            }

    def reanalyze(self, item_id: str, target: str = "all") -> dict[str, Any] | None:
        """Re-run analysis for one stored item and rescore it.

        Builds a fresh scanner from the factory so the current settings (vision
        endpoint, scoring weights, worker config) apply. Returns the updated
        item detail, or None when the item is unknown or the configured source
        does not support single-item re-analysis.
        """
        scanner = self._factory()
        method = getattr(scanner, "reanalyze_item", None)
        if not callable(method):
            return None
        result: dict[str, Any] | None = method(item_id, target)
        return result

    def update_semantic(self, item_id: str, payload: dict[str, Any]) -> dict[str, Any] | None:
        """Persist a human-corrected semantic verdict via the scanner factory.

        Builds a fresh scanner so the current settings apply. Returns the
        updated item detail, or None when the item is unknown or the source
        does not support semantic updates.
        """
        scanner = self._factory()
        method = getattr(scanner, "update_semantic", None)
        if not callable(method):
            return None
        result: dict[str, Any] | None = method(item_id, payload)
        return result

    def _on_scan_event(self, event: ScanEvent) -> None:
        """Track scanner progress events and forward them to SSE subscribers."""
        with self._lock:
            if event.type == "scan_start":
                self.progress = {
                    "processed": 0,
                    "total": event.total,
                    "remaining": event.remaining,
                    "stage": None,
                    "current_path": None,
                    "eta_seconds": None,
                    # Folder enumeration is done; the bar now tracks analysis.
                    "phase": "analyze",
                }
            elif event.type == "stage" and event.stage == STAGE_ENUMERATE:
                # Emitted before list_items() returns: show an indeterminate
                # "reading folder" state until scan_start announces the total.
                self.progress = {
                    "processed": 0,
                    "total": 0,
                    "remaining": 0,
                    "stage": STAGE_ENUMERATE,
                    "current_path": None,
                    "eta_seconds": None,
                    "phase": "enumerate",
                }
            elif event.type == "stage" and self.progress is not None:
                self.progress["stage"] = event.stage
                self.progress["current_path"] = event.path
                if event.item_id is not None:
                    self.item_stages[event.item_id] = {
                        "stage": event.stage,
                        "path": event.path,
                    }
            elif event.type == "item_done" and self.progress is not None:
                self.progress["processed"] = event.processed
                self.progress["remaining"] = event.remaining
                self.progress["eta_seconds"] = event.eta_seconds
                self.progress["stage"] = None
                if event.item_id is not None:
                    self.item_stages.pop(event.item_id, None)
        self._publish(
            {
                "type": event.type,
                "stage": event.stage,
                "item_id": event.item_id,
                "path": event.path,
                "processed": event.processed,
                "remaining": event.remaining,
                "total": event.total,
                "eta_seconds": event.eta_seconds,
            }
        )

    def _publish(self, event: dict[str, Any]) -> None:
        for queue in list(self._subscribers):
            queue.append(event)

    def _run(self) -> None:
        try:
            scanner = self._factory()

            def on_item(item: MediaItem) -> None:
                self._publish({"type": "item", "item_id": item.item_id, "path": item.path})

            if self._force_full:
                report = scanner.scan(
                    progress=on_item, on_event=self._on_scan_event, force_full=True
                )
            else:
                report = scanner.scan(progress=on_item, on_event=self._on_scan_event)
            with self._lock:
                self.last_report = asdict(report)
                self.state = "done"
            self._publish({"type": "done", "report": self.last_report})
        except Exception as exc:  # surface any scanner failure to connected clients
            logger.exception("scan failed")
            with self._lock:
                self.error = str(exc)
                self.state = "error"
            self._publish({"type": "error", "message": str(exc)})

    def subscribe(self) -> Iterator[bytes]:
        """SSE generator: snapshot, then live events while a scan is running."""
        queue: list[dict[str, Any]] = []
        with self._lock:
            self._subscribers.append(queue)
            ever_started = self._ever_started
        try:
            yield _sse_event("status", self.status())
            if not ever_started:
                return
            while True:
                while queue:
                    event = queue.pop(0)
                    yield _sse_event(str(event.get("type", "event")), event)
                with self._lock:
                    running = self.state == "running"
                if not running:
                    while queue:  # final drain
                        event = queue.pop(0)
                        yield _sse_event(str(event.get("type", "event")), event)
                    break
                time.sleep(0.2)
        finally:
            with self._lock:
                if queue in self._subscribers:
                    self._subscribers.remove(queue)


class App:
    """Wires stores + services into HTTP endpoints; ``handle`` is pure logic."""

    def __init__(
        self,
        *,
        scan_store: ScanStore,
        auth_store: AuthStore,
        settings_store: SettingsStore,
        scanner_factory: Callable[[], Scannable],
        log_file: Path | None = None,
        thumbnail_runner: CommandRunner | None = None,
        ffmpeg_bin: str = "ffmpeg",
    ) -> None:
        self._scan_store = scan_store
        self._auth = auth_store
        self._settings = settings_store
        self._log_file = log_file
        self._thumbnail_runner = thumbnail_runner
        self._ffmpeg_bin = ffmpeg_bin
        self.scan_service = ScanService(scanner_factory)
        self._router = Router()
        self._register_routes()
        #: Throttle for opportunistic expired-session cleanup (see ``handle``).
        self._last_session_cleanup = time.monotonic()

    #: Expired session rows are purged at most once per hour, on authenticated
    #: requests, so tokens cannot accumulate without adding per-request cost.
    _SESSION_CLEANUP_INTERVAL_SECONDS = 3600.0

    # -- routing ------------------------------------------------------------

    def _register_routes(self) -> None:
        add = self._router.add
        add("GET", "/api/health", self._health)
        add("GET", "/api/version", self._version)
        add("GET", "/api/auth/status", self._auth_status)
        add("POST", "/api/auth/setup", self._auth_setup)
        add("POST", "/api/auth/login", self._auth_login)
        add("GET", "/api/items/{item_id}/thumbnail", self._get_thumbnail)
        add("GET", "/api/items/{item_id}/file", self._get_file)
        add("GET", "/api/items/{item_id}/compress-estimate", self._get_compress_estimate)
        add("POST", "/api/items/{item_id}/compress", self._compress_item)
        add("DELETE", "/api/items/{item_id}", self._delete_item)
        add("GET", "/api/fs/browse", self._browse_fs)
        add("POST", "/api/auth/logout", self._auth_logout)
        add("GET", "/api/auth/me", self._auth_me)
        add("GET", "/api/items", self._list_items)
        add("GET", "/api/items/{item_id}", self._get_item)
        add("GET", "/api/duplicates", self._list_duplicates)
        add("POST", "/api/items/{item_id}/reanalyze", self._reanalyze_item)
        add("PUT", "/api/items/{item_id}/semantic", self._update_semantic)
        add("PUT", "/api/items/{item_id}/review", self._set_review)
        add("GET", "/api/stats", self._stats)
        add("POST", "/api/scan", self._scan_start)
        add("GET", "/api/scan/status", self._scan_status)
        add("GET", "/api/scan/events", self._scan_events)
        add("POST", "/api/scan/reset", self._scan_reset)
        add("GET", "/api/settings", self._get_settings)
        add("PUT", "/api/settings", self._put_settings)
        add("POST", "/api/settings/dsm/test", self._test_dsm)
        add("POST", "/api/settings/vision/test", self._test_vision)
        add("GET", "/api/logs", self._logs)
        add("GET", "/api/export", self._export)

    def handle(self, request: Request) -> Response:
        """Route one request; converts :class:`ApiError` into a JSON response."""
        try:
            resolved = self._router.resolve(request.method, request.path)
            if resolved is None:
                if self._router.path_exists(request.path):
                    raise ApiError(405, "method not allowed")
                raise ApiError(404, "not found")
            handler, params = resolved
            token = request.bearer_token() or request.query.get("token")
            authenticated = token is not None and self._auth.validate(token)
            if not self._is_public(request.path) and not authenticated:
                raise ApiError(401, "authentication required")
            self._maybe_cleanup_sessions()
            return handler(request, params)
        except ApiError as exc:
            return Response.json({"error": exc.message}, status=exc.status)

    def _is_public(self, path: str) -> bool:
        if path in PUBLIC_PATHS:
            return True
        # First-run setup is open until an admin account exists.
        return path == "/api/auth/setup" and not self._auth.has_users()

    def _maybe_cleanup_sessions(self) -> None:
        """Purge expired session tokens at most once per hour (best effort)."""
        now = time.monotonic()
        if now - self._last_session_cleanup < self._SESSION_CLEANUP_INTERVAL_SECONDS:
            return
        self._last_session_cleanup = now
        try:
            removed = self._auth.cleanup_expired()
            if removed:
                logger.info("cleaned up %d expired session tokens", removed)
        except Exception:  # noqa: BLE001 - cleanup must never break a request
            logger.exception("session cleanup failed")

    # -- query helpers ---------------------------------------------------------

    @staticmethod
    def _query_int(query: dict[str, str], name: str, default: int) -> int:
        raw = query.get(name)
        if raw is None:
            return default
        try:
            return int(raw)
        except ValueError as exc:
            raise ApiError(400, f"invalid {name}: expected an integer") from exc

    @staticmethod
    def _query_float(query: dict[str, str], name: str) -> float | None:
        raw = query.get(name)
        if raw is None:
            return None
        try:
            return float(raw)
        except ValueError as exc:
            raise ApiError(400, f"invalid {name}: expected a number") from exc

    # -- health / auth ----------------------------------------------------------

    def _health(self, request: Request, params: dict[str, str]) -> Response:
        return Response.json({"status": "ok"})

    def _version(self, request: Request, params: dict[str, str]) -> Response:
        """Report the running package version and build metadata."""
        return Response.json({"version": VERSION, "build": BUILD, "built_at": BUILD_TIME})

    def _auth_status(self, request: Request, params: dict[str, str]) -> Response:
        token = request.bearer_token()
        authenticated = token is not None and self._auth.validate(token)
        return Response.json({"configured": self._auth.has_users(), "authenticated": authenticated})

    def _auth_setup(self, request: Request, params: dict[str, str]) -> Response:
        if self._auth.has_users():
            raise ApiError(409, "setup already completed")
        username, password = self._credentials(request.json())
        try:
            self._auth.setup(username, password)
        except ValueError as exc:
            raise ApiError(400, str(exc)) from exc
        token = self._auth.login(username, password)
        return Response.json({"token": token}, status=201)

    def _auth_login(self, request: Request, params: dict[str, str]) -> Response:
        username, password = self._credentials(request.json())
        token = self._auth.login(username, password)
        if token is None:
            raise ApiError(401, "invalid credentials")
        return Response.json({"token": token})

    def _auth_logout(self, request: Request, params: dict[str, str]) -> Response:
        token = request.bearer_token()
        if token:
            self._auth.logout(token)
        return Response.json({"ok": True})

    def _auth_me(self, request: Request, params: dict[str, str]) -> Response:
        token = request.bearer_token()
        username = self._auth.username_for(token) if token else None
        return Response.json({"username": username})

    @staticmethod
    def _credentials(body: Any) -> tuple[str, str]:
        if not isinstance(body, dict):
            raise ApiError(400, "payload must be a JSON object")
        username = body.get("username")
        password = body.get("password")
        if not isinstance(username, str) or not isinstance(password, str):
            raise ApiError(400, "username and password are required strings")
        return username, password

    # -- items --------------------------------------------------------------------

    def _list_items(self, request: Request, params: dict[str, str]) -> Response:
        query = request.query
        limit = max(1, min(self._query_int(query, "limit", 50), 500))
        offset = max(0, self._query_int(query, "offset", 0))
        category = query.get("category")
        review_status = query.get("review_status")
        search = query.get("q")
        min_score = self._query_float(query, "min_score")
        max_score = self._query_float(query, "max_score")
        sort_by = query.get("sort", "score").strip().lower()
        sort_order = query.get("order", "asc").strip().lower()
        # compressible=1 restricts the list to images the WebP converter can
        # handle, so the compression workspace paginates server-side instead
        # of downloading (and rendering) the whole library.
        compressible = query.get("compressible", "").strip().lower() in ("1", "true", "yes")
        path_exts = IMAGE_EXTS if compressible else None
        rows = self._scan_store.list_items(
            category=category,
            min_score=min_score,
            max_score=max_score,
            review_status=review_status,
            search=search,
            path_exts=path_exts,
            limit=limit,
            offset=offset,
            sort_by=sort_by,
            sort_order=sort_order,
        )
        total = self._scan_store.count_items(
            category=category,
            min_score=min_score,
            max_score=max_score,
            review_status=review_status,
            search=search,
            path_exts=path_exts,
        )
        # Attach a compact per-item check summary in one batch query so the
        # browse table can render check chips without N+1 detail requests.
        checks_by_item = self._scan_store.get_checks_for_items(
            [str(row["item_id"]) for row in rows]
        )
        items_payload: list[dict[str, Any]] = []
        for row in rows:
            payload = dict(row)
            payload["checks"] = checks_by_item.get(str(row["item_id"]), [])
            items_payload.append(payload)
        return Response.json(
            {
                "items": items_payload,
                "total": total,
                "limit": limit,
                "offset": offset,
            }
        )

    def _get_item(self, request: Request, params: dict[str, str]) -> Response:
        detail = self._scan_store.get_item_detail(params["item_id"])
        if detail is None:
            raise ApiError(404, "item not found")
        return Response.json(detail)

    def _list_duplicates(self, request: Request, params: dict[str, str]) -> Response:
        """Duplicate groups with full member details for the comparison workspace.

        Groups whose members dropped below two (e.g. after a deletion) are
        omitted; members are joined with their scores so the UI can show which
        copy is worth keeping.
        """
        groups = self._scan_store.get_duplicate_groups_detailed()
        return Response.json({"groups": groups})

    def _reanalyze_item(self, request: Request, params: dict[str, str]) -> Response:
        """Re-run one (or all) analyses for a single item and rescore it.

        Body ``{"target": "all" | "vision" | "<check_name>"}`` (default ``all``).
        Technical checks share one FFprobe pass, so any technical target re-runs
        the whole technical set; ``vision`` re-runs only the semantic analysis.
        """
        item_id = params["item_id"]
        if self._scan_store.get_item_path(item_id) is None:
            raise ApiError(404, "item not found")
        body = request.json()
        target = "all"
        if body is not None:
            if not isinstance(body, dict):
                raise ApiError(400, "payload must be a JSON object")
            raw_target = body.get("target", "all")
            if not isinstance(raw_target, str) or not raw_target.strip():
                raise ApiError(400, "target must be a string")
            target = raw_target.strip().lower()
        detail = self.scan_service.reanalyze(item_id, target)
        if detail is None:
            raise ApiError(503, "re-analysis unavailable for the configured source")
        return Response.json(detail)

    def _get_thumbnail(self, request: Request, params: dict[str, str]) -> Response:
        """JPEG preview frame for one item, extracted on demand with FFmpeg.

        Served as raw bytes so the UI can use it directly in ``<img>`` tags;
        the token may arrive via query string because image requests cannot
        carry Authorization headers.
        """
        path = self._scan_store.get_item_path(params["item_id"])
        if path is None:
            raise ApiError(404, "item not found")
        if self._thumbnail_runner is None:
            raise ApiError(503, "thumbnail extraction unavailable (no FFmpeg runner)")
        frame = extract_jpeg_frame(path, self._thumbnail_runner, ffmpeg_bin=self._ffmpeg_bin)
        if frame is None:
            raise ApiError(422, "could not extract a preview frame")
        # Thumbnails are stable per item; let the browser cache them so
        # navigating back to a list view does not re-extract every frame.
        return Response.bytes(
            frame,
            content_type="image/jpeg",
            extra_headers={"Cache-Control": "private, max-age=86400"},
        )

    #: Extension → MIME type for media files served via ``/file``.
    _MEDIA_MIME: dict[str, str] = {
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png": "image/png",
        ".gif": "image/gif",
        ".webp": "image/webp",
        ".bmp": "image/bmp",
        ".tiff": "image/tiff",
        ".tif": "image/tiff",
        ".mp4": "video/mp4",
        ".mov": "video/quicktime",
        ".avi": "video/x-msvideo",
        ".mkv": "video/x-matroska",
        ".webm": "video/webm",
        ".m4v": "video/x-m4v",
    }

    def _get_file(self, request: Request, params: dict[str, str]) -> Response:
        """Serve the original media file for full-screen viewing.

        The token may arrive via query string because ``<img>`` and ``<video>``
        tags cannot carry Authorization headers.
        """
        path_str = self._scan_store.get_item_path(params["item_id"])
        if path_str is None:
            raise ApiError(404, "item not found")
        file_path = Path(path_str)
        if not file_path.is_file():
            raise ApiError(404, "file no longer exists on disk")
        ext = file_path.suffix.lower()

        # Browsers cannot render HEIC/HEIF/TIFF natively; transcode to JPEG with
        # FFmpeg so the media viewer can display them. Fall back to the raw bytes
        # when transcoding is unavailable or fails.
        if ext in NON_BROWSER_IMAGE_EXTS and self._thumbnail_runner is not None:
            frame = extract_jpeg_frame(
                str(file_path),
                self._thumbnail_runner,
                max_width=8192,
                ffmpeg_bin=self._ffmpeg_bin,
            )
            if frame is not None:
                return Response.bytes(frame, content_type="image/jpeg")

        content_type = self._MEDIA_MIME.get(ext, "application/octet-stream")
        try:
            data = file_path.read_bytes()
        except OSError as exc:
            raise ApiError(500, f"could not read file: {exc}") from exc
        return Response.bytes(data, content_type=content_type)

    def _get_compress_estimate(self, request: Request, params: dict[str, str]) -> Response:
        """Estimate WebP compression for an image item.

        Returns JSON with current size/format and estimated WebP size/ratio.
        Uses FFmpeg to perform an actual conversion and measure the result.
        Only works for image files; videos return 422.
        """
        path_str = self._scan_store.get_item_path(params["item_id"])
        if path_str is None:
            raise ApiError(404, "item not found")
        file_path = Path(path_str)
        if not file_path.is_file():
            raise ApiError(404, "file no longer exists on disk")

        ext = file_path.suffix.lower()
        if ext not in IMAGE_EXTS:
            raise ApiError(422, "compression estimate only available for images")

        current_size = file_path.stat().st_size
        current_format = ext.lstrip(".").upper()

        # Use FFmpeg to convert to WebP and measure output size.
        if self._thumbnail_runner is None:
            raise ApiError(503, "compression estimate unavailable (no FFmpeg runner)")

        with tempfile.NamedTemporaryFile(suffix=".webp", delete=False) as tmp:
            tmp_path = tmp.name

        try:
            cmd = [
                self._ffmpeg_bin,
                "-y",
                "-i",
                str(file_path),
                "-vcodec",
                "libwebp",
                "-quality",
                "80",
                tmp_path,
            ]
            result = subprocess.run(cmd, capture_output=True, timeout=30)
            if result.returncode != 0:
                raise ApiError(422, "FFmpeg could not convert to WebP")

            estimated_size = Path(tmp_path).stat().st_size
            ratio = 1 - (estimated_size / current_size) if current_size > 0 else 0

            return Response.json(
                {
                    "current_format": current_format,
                    "current_size": current_size,
                    "estimated_format": "WEBP",
                    "estimated_size": estimated_size,
                    "compression_ratio": round(ratio, 3),
                    "savings_bytes": current_size - estimated_size,
                }
            )
        finally:
            Path(tmp_path).unlink(missing_ok=True)

    def _compress_item(self, request: Request, params: dict[str, str]) -> Response:
        """Convert an image to WebP, written alongside the original (``<name>.webp``).

        This is a user-initiated, write-permission-gated operation: the service
        user must be able to write into the item's folder. The original file is
        left untouched — removing it is a separate explicit delete action.
        """
        path_str = self._scan_store.get_item_path(params["item_id"])
        if path_str is None:
            raise ApiError(404, "item not found")
        file_path = Path(path_str)
        if not file_path.is_file():
            raise ApiError(404, "file no longer exists on disk")
        ext = file_path.suffix.lower()
        if ext not in IMAGE_EXTS:
            raise ApiError(422, "compression only available for images")
        if self._thumbnail_runner is None:
            raise ApiError(503, "compression unavailable (no FFmpeg runner)")

        try:
            ensure_writable(file_path.parent)
        except FilesystemError as exc:
            raise ApiError(exc.status, exc.message) from exc

        out_path = file_path.with_suffix(".webp")
        counter = 1
        while out_path.exists():
            out_path = file_path.with_name(f"{file_path.stem}-{counter}.webp")
            counter += 1

        cmd = [
            self._ffmpeg_bin,
            "-y",
            "-i",
            str(file_path),
            "-vcodec",
            "libwebp",
            "-quality",
            "80",
            str(out_path),
        ]
        result = subprocess.run(cmd, capture_output=True, timeout=120)
        if result.returncode != 0 or not out_path.is_file():
            out_path.unlink(missing_ok=True)
            raise ApiError(422, "FFmpeg could not convert the image to WebP")

        # Preserve the original capture date and Exif so Synology Photos does not
        # treat the new WebP as a fresh (today-dated) file. Best-effort: a
        # metadata failure must never break the compression itself.
        inherit_metadata(file_path, out_path)

        original_size = file_path.stat().st_size
        compressed_size = out_path.stat().st_size
        ratio = 1 - (compressed_size / original_size) if original_size > 0 else 0
        return Response.json(
            {
                "ok": True,
                "output_path": str(out_path),
                "original_size": original_size,
                "compressed_size": compressed_size,
                "compression_ratio": round(ratio, 3),
                "savings_bytes": original_size - compressed_size,
            }
        )

    def _delete_item(self, request: Request, params: dict[str, str]) -> Response:
        """Permanently delete an item's file and its database rows.

        User-initiated and write-permission-gated: unlinking a file requires the
        service user to have write access to the containing directory. This is the
        only destructive endpoint; it never runs automatically.
        """
        item_id = params["item_id"]
        path_str = self._scan_store.get_item_path(item_id)
        if path_str is None:
            raise ApiError(404, "item not found")
        file_path = Path(path_str)

        try:
            ensure_writable(file_path.parent)
        except FilesystemError as exc:
            raise ApiError(exc.status, exc.message) from exc

        if file_path.is_file():
            try:
                file_path.unlink()
            except OSError as exc:
                raise ApiError(500, f"could not delete file: {exc}") from exc

        self._scan_store.delete_item(item_id)
        return Response.json({"ok": True, "deleted": item_id})

    def _browse_fs(self, request: Request, params: dict[str, str]) -> Response:
        """List readable subdirectories for the visual folder picker.

        Query param ``path`` (default ``/``) selects the directory to list. Only
        directories the service user can read are returned; housekeeping folders
        are filtered out by :func:`browse_dir`.
        """
        path_str = request.query.get("path") or "/"
        try:
            result = browse_dir(path_str)
        except FilesystemError as exc:
            raise ApiError(exc.status, exc.message) from exc
        return Response.json(
            {
                "path": result.path,
                "parent": result.parent,
                "dirs": [{"name": d.name, "path": d.path} for d in result.dirs],
            }
        )

    def _update_semantic(self, request: Request, params: dict[str, str]) -> Response:
        item_id = params["item_id"]
        if self._scan_store.get_fingerprint(item_id) is None:
            raise ApiError(404, "item not found")
        body = request.json()
        if not isinstance(body, dict):
            raise ApiError(400, "payload must be a JSON object")
        description = body.get("description")
        tags = body.get("tags")
        quality_score = body.get("quality_score")
        relevance_score = body.get("relevance_score")
        issues = body.get("issues")
        if not isinstance(description, str):
            raise ApiError(400, "description must be a string")
        if not isinstance(tags, list) or not all(isinstance(tag, str) for tag in tags):
            raise ApiError(400, "tags must be an array of strings")
        if not isinstance(quality_score, (int, float)) or not 0 <= float(quality_score) <= 1:
            raise ApiError(400, "quality_score must be between 0 and 1")
        if not isinstance(relevance_score, (int, float)) or not 0 <= float(relevance_score) <= 1:
            raise ApiError(400, "relevance_score must be between 0 and 1")
        if issues is not None and (
            not isinstance(issues, list) or not all(isinstance(issue, str) for issue in issues)
        ):
            raise ApiError(400, "issues must be an array of strings")
        payload = {
            "quality_score": float(quality_score),
            "relevance_score": float(relevance_score),
            "description": description[:500],
            "tags": [tag.strip().lower() for tag in tags if tag.strip()][:8],
            "issues": [issue.strip().lower() for issue in (issues or []) if issue.strip()][:8],
        }
        detail = self.scan_service.update_semantic(item_id, payload)
        if detail is None:
            raise ApiError(503, "semantic update unavailable")
        return Response.json(detail)

    def _set_review(self, request: Request, params: dict[str, str]) -> Response:
        item_id = params["item_id"]
        if self._scan_store.get_fingerprint(item_id) is None:
            raise ApiError(404, "item not found")
        body = request.json()
        if not isinstance(body, dict):
            raise ApiError(400, "payload must be a JSON object")
        status = body.get("status")
        if not isinstance(status, str) or status not in REVIEW_STATUSES:
            raise ApiError(400, f"status must be one of {list(REVIEW_STATUSES)}")
        self._scan_store.set_review_status(item_id, status)
        return Response.json({"ok": True, "item_id": item_id, "review_status": status})

    # -- stats / scan ---------------------------------------------------------------

    def _stats(self, request: Request, params: dict[str, str]) -> Response:
        return Response.json(
            {
                "by_category": self._scan_store.count_by_category(),
                "total_items": self._scan_store.count_items(),
                "scan": self.scan_service.status(),
            }
        )

    def _scan_start(self, request: Request, params: dict[str, str]) -> Response:
        # Remember the interface locale so the vision analyzer can resolve the
        # "auto" response-language setting (see __main__._resolve_response_language).
        lang = request.query.get("lang")
        if isinstance(lang, str) and lang.strip():
            self._settings.set("ui_locale", lang.strip().lower())
        # ?full=1 re-analyzes every stored item from scratch (repair path for
        # wrong results); a normal scan only touches new/changed items.
        full = request.query.get("full", "").strip().lower() in ("1", "true", "yes")
        if not self.scan_service.start(force_full=full):
            raise ApiError(409, "a scan is already running")
        return Response.json({"started": True}, status=202)

    def _scan_status(self, request: Request, params: dict[str, str]) -> Response:
        return Response.json(self.scan_service.status())

    def _scan_events(self, request: Request, params: dict[str, str]) -> Response:
        return Response.sse(self.scan_service.subscribe())

    def _scan_reset(self, request: Request, params: dict[str, str]) -> Response:
        """Discard all stored scan results (used when switching source folders).

        Refuses while a scan is running so the store is not mutated mid-analysis.
        """
        if self.scan_service.status()["state"] == "running":
            raise ApiError(409, "a scan is already running")
        removed = self._scan_store.clear_all()
        return Response.json({"cleared": True, "removed": removed})

    # -- settings ---------------------------------------------------------------------

    def _settings_payload(self) -> dict[str, Any]:
        """Return stored settings with real secret values.

        The service is LAN-only and every endpoint requires an authenticated
        session, so secrets are returned in clear text; the UI masks them by
        default and reveals them via the eye toggle.
        """
        return self._settings.all()

    def _get_settings(self, request: Request, params: dict[str, str]) -> Response:
        return Response.json({"settings": self._settings_payload()})

    def _put_settings(self, request: Request, params: dict[str, str]) -> Response:
        body = request.json()
        if not isinstance(body, dict):
            raise ApiError(400, "settings payload must be a JSON object")
        for section, value in body.items():
            if section not in SETTINGS_SECTIONS:
                raise ApiError(400, f"unknown settings section: {section}")
            if not isinstance(value, dict):
                raise ApiError(400, f"settings section {section!r} must be a JSON object")
            secret_field = SECRET_FIELDS.get(section)
            if secret_field is not None and value.get(secret_field) == MASKED:
                # Legacy client echoed the old mask sentinel: keep the stored
                # secret untouched instead of overwriting it with the sentinel.
                existing = self._settings.get(section, {})
                value = {key: item for key, item in value.items() if key != secret_field}
                if isinstance(existing, dict) and existing.get(secret_field):
                    value[secret_field] = existing[secret_field]
            self._settings.set(section, value)
        return Response.json({"settings": self._settings_payload()})

    def _test_dsm(self, request: Request, params: dict[str, str]) -> Response:
        """Validate a DSM connection without persisting anything.

        Accepts the same fields as the ``dsm`` settings section; when the
        password is omitted or masked, the stored one is used.
        """
        body = request.json()
        if not isinstance(body, dict):
            raise ApiError(400, "payload must be a JSON object")
        stored = self._settings.get("dsm", {})
        stored = stored if isinstance(stored, dict) else {}

        def field(name: str) -> Any:
            value = body.get(name)
            if value is None or value == MASKED:
                return stored.get(name)
            return value

        host = field("host")
        account = field("account")
        folder_id = field("folder_id")
        source_type = field("source_type")
        if not isinstance(folder_id, str) or not folder_id.strip():
            raise ApiError(400, "folder_id is required")

        # Local mode scans a mounted directory; no DSM credentials needed.
        if source_type == "local":
            try:
                items = LocalFolderSource(folder_id.strip()).list_items()
            except Exception as exc:  # surface any failure to the UI
                logger.warning("Local folder test failed: %s", exc)
                return Response.json({"ok": False, "error": str(exc)})
            return Response.json({"ok": True, "items": len(items)})

        if not isinstance(host, str) or not host.strip():
            raise ApiError(400, "host is required")
        if not isinstance(account, str) or not account.strip():
            raise ApiError(400, "account is required")
        password = field("password")
        # Robust boolean parsing: a string "false" (e.g. from a hand-edited
        # settings file or a non-UI client) must not become True via bool().
        https = parse_bool(field("https"))
        port_raw = field("port")
        if isinstance(port_raw, str) and not port_raw.strip():
            port_raw = None  # empty field means "use the scheme's default port"
        port: int | None = None
        if port_raw is not None:
            text = str(port_raw).strip()
            if isinstance(port_raw, bool) or not text.isdigit():
                raise ApiError(400, "port must be an integer between 1 and 65535")
            port = int(text)
            if not 1 <= port <= 65535:
                raise ApiError(400, "port must be an integer between 1 and 65535")

        client = DsmClient(
            DsmCredentials(
                host=host.strip(),
                account=account.strip(),
                password=password if isinstance(password, str) else "",
                use_https=https,
                port=port,
            )
        )
        try:
            items = SynologyPhotosSource(client, folder_id).list_items()
        except Exception as exc:  # surface any connection failure to the UI
            logger.warning("DSM connection test failed: %s", exc)
            return Response.json({"ok": False, "error": str(exc)})
        return Response.json({"ok": True, "items": len(items)})

    def _test_vision(self, request: Request, params: dict[str, str]) -> Response:
        """Query the vision endpoint's ``/models`` list to verify connectivity.

        Accepts the same fields as the ``vision`` settings section; when the
        api_key is omitted or masked, the stored one is used. Returns the
        available model ids so the UI can offer them for selection.
        """
        body = request.json()
        if not isinstance(body, dict):
            raise ApiError(400, "payload must be a JSON object")
        stored = self._settings.get("vision", {})
        stored = stored if isinstance(stored, dict) else {}

        def field(name: str) -> Any:
            value = body.get(name)
            if value is None or value == MASKED:
                return stored.get(name)
            return value

        base_url = field("base_url")
        if not isinstance(base_url, str) or not base_url.strip():
            raise ApiError(400, "base_url is required")
        api_key = field("api_key")
        model = field("model")

        client = VisionClient(
            config=VisionConfig(
                base_url=base_url.strip(),
                api_key=api_key if isinstance(api_key, str) and api_key else None,
                model=model if isinstance(model, str) and model else "local-vision-model",
            )
        )
        try:
            models = client.list_models()
        except Exception as exc:  # surface any connection failure to the UI
            logger.warning("Vision connection test failed: %s", exc)
            return Response.json({"ok": False, "error": str(exc)})
        return Response.json({"ok": True, "models": models})

    # -- logs --------------------------------------------------------------------------

    def _logs(self, request: Request, params: dict[str, str]) -> Response:
        """Serve the tail of the service log file for the web UI.

        Returns an empty list when no log file is configured or it does not
        exist yet (e.g. running outside the SPK service wrapper).
        """
        raw = request.query.get("lines", "200")
        try:
            count = max(1, min(int(raw), 2000))
        except ValueError:
            raise ApiError(400, "lines must be an integer") from None
        if self._log_file is None or not self._log_file.is_file():
            return Response.json({"lines": [], "note": "no log file available"})
        try:
            lines = _tail_lines(self._log_file, count)
        except OSError as exc:
            logger.warning("failed to read log file: %s", exc)
            return Response.json({"lines": [], "note": f"unreadable: {exc}"})
        return Response.json({"lines": lines, "path": str(self._log_file)})

    # -- export ------------------------------------------------------------------------

    def _export(self, request: Request, params: dict[str, str]) -> Response:
        category = request.query.get("category")
        rows = self._scan_store.list_items(category=category, limit=100_000)
        csv_text = build_csv_export(rows)
        filename = f"spmanager-export-{time.strftime('%Y%m%d')}.csv"
        return Response.text(
            csv_text,
            content_type="text/csv; charset=utf-8",
            extra_headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
