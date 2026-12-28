"""Endpoint-level tests for the API application layer (no sockets involved)."""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from urllib.parse import quote

import pytest

from spmanager.api.app import MASKED, App
from spmanager.api.auth import AuthStore
from spmanager.api.http import Request, Response
from spmanager.api.settings import SettingsStore
from spmanager.models import MediaType
from spmanager.scanner import ScanReport
from spmanager.storage import ScanStore
from tests.conftest import make_item


class FakeScanner:
    """Scannable returning a canned report; optionally slow or failing."""

    def __init__(self, *, delay: float = 0.0, fail: bool = False) -> None:
        self._delay = delay
        self._fail = fail
        self.progressed: list[str] = []

    def scan(self, progress=None, on_event=None):
        for item_id in ("a", "b"):
            if self._delay:
                time.sleep(self._delay)
            if progress is not None:
                progress(make_item(item_id))
                self.progressed.append(item_id)
        if self._fail:
            raise RuntimeError("boom")
        return ScanReport(total_items=2, new_items=2, analyzed_item_ids=["a", "b"])


class BlockingScanner:
    """Signals when its scan starts, then blocks until released.

    The progress callback fires *after* release so tests can subscribe to the
    event stream before any item event is published.
    """

    def __init__(self) -> None:
        self.release = threading.Event()
        self.started = threading.Event()

    def scan(self, progress=None, on_event=None):
        self.started.set()
        self.release.wait(timeout=5)
        if progress is not None:
            progress(make_item("a"))
        return ScanReport(total_items=1, new_items=1, analyzed_item_ids=["a"])


@pytest.fixture
def env(tmp_path: Path) -> SimpleNamespace:
    scan_store = ScanStore(tmp_path / "scan.db")
    auth_store = AuthStore(tmp_path / "auth.db")
    settings_store = SettingsStore(tmp_path / "settings.db")
    scanner = FakeScanner()
    app = App(
        scan_store=scan_store,
        auth_store=auth_store,
        settings_store=settings_store,
        scanner_factory=lambda: scanner,
    )
    yield SimpleNamespace(
        app=app,
        scan_store=scan_store,
        auth_store=auth_store,
        settings_store=settings_store,
        scanner=scanner,
    )
    scan_store.close()
    auth_store.close()
    settings_store.close()


def _split(path: str, query: str) -> tuple[str, str]:
    """Allow helpers to accept ``/api/items?limit=2`` style paths."""
    if "?" in path:
        path, _, embedded = path.partition("?")
        query = f"{embedded}&{query}" if query else embedded
    return path, query


def get(app: App, path: str, token: str | None = None, query: str = "") -> Response:
    path, query = _split(path, query)
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    return app.handle(Request.create("GET", path, query, headers))


def post(app: App, path: str, payload: Any = None, token: str | None = None) -> Response:
    path, query = _split(path, "")
    body = json.dumps(payload).encode() if payload is not None else b""
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    return app.handle(Request.create("POST", path, query, headers, body))


def put(app: App, path: str, payload: Any = None, token: str | None = None) -> Response:
    path, query = _split(path, "")
    body = json.dumps(payload).encode() if payload is not None else b""
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    return app.handle(Request.create("PUT", path, query, headers, body))


def delete(app: App, path: str, token: str | None = None) -> Response:
    path, query = _split(path, "")
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    return app.handle(Request.create("DELETE", path, query, headers))


def setup_admin(app: App) -> str:
    response = post(app, "/api/auth/setup", {"username": "admin", "password": "longpassword1"})
    assert response.status == 201
    token: str = json.loads(response.body)["token"]
    return token


def seed_item(
    store: ScanStore, item_id: str, *, score: float = 0.8, category: str = "keep"
) -> None:
    item = make_item(item_id)
    store.upsert_item(
        item.item_id,
        item.path,
        item.media_type,
        item.size_bytes,
        item.modified_at,
        width=item.width,
        height=item.height,
        duration_seconds=item.duration_seconds,
    )
    store.save_item_score(item_id, score, category, None)


def wait_for_scan(app: App, timeout: float = 5.0) -> dict[str, Any]:
    deadline = time.time() + timeout
    while time.time() < deadline:
        status = app.scan_service.status()
        if status["state"] in ("done", "error"):
            return status
        time.sleep(0.05)
    raise AssertionError("scan did not finish in time")


class TestHealthAndRouting:
    def test_health_is_public(self, env):
        response = get(env.app, "/api/health")
        assert response.status == 200
        assert json.loads(response.body) == {"status": "ok"}

    def test_unknown_path_404(self, env):
        assert get(env.app, "/api/nope").status == 404

    def test_wrong_method_405(self, env):
        headers = {}
        response = env.app.handle(Request.create("DELETE", "/api/health", "", headers))
        assert response.status == 405

    def test_version_is_public(self, env):
        response = get(env.app, "/api/version")
        assert response.status == 200
        payload = json.loads(response.body)
        assert payload["version"]
        assert "build" in payload
        assert "built_at" in payload


class TestAuthMiddleware:
    def test_protected_path_without_token_401(self, env):
        assert get(env.app, "/api/items").status == 401

    def test_invalid_token_401(self, env):
        assert get(env.app, "/api/items", token="bogus").status == 401

    def test_setup_open_only_before_configuration(self, env):
        response = post(
            env.app, "/api/auth/setup", {"username": "admin", "password": "longpassword1"}
        )
        assert response.status == 201
        # Now configured: setup without token is rejected (401), not 409.
        second = post(env.app, "/api/auth/setup", {"username": "x", "password": "longpassword2"})
        assert second.status == 401

    def test_login_and_me(self, env):
        token = setup_admin(env.app)
        me = get(env.app, "/api/auth/me", token=token)
        assert json.loads(me.body)["username"] == "admin"

    def test_login_wrong_credentials_401(self, env):
        setup_admin(env.app)
        response = post(env.app, "/api/auth/login", {"username": "admin", "password": "wrong"})
        assert response.status == 401

    def test_logout_invalidates_token(self, env):
        token = setup_admin(env.app)
        assert post(env.app, "/api/auth/logout", token=token).status == 200
        assert get(env.app, "/api/items", token=token).status == 401

    def test_auth_status_reports_configuration(self, env):
        before = json.loads(get(env.app, "/api/auth/status").body)
        assert before == {"configured": False, "authenticated": False}
        token = setup_admin(env.app)
        after = json.loads(get(env.app, "/api/auth/status", token=token).body)
        assert after == {"configured": True, "authenticated": True}

    def test_setup_rejects_weak_password(self, env):
        response = post(env.app, "/api/auth/setup", {"username": "admin", "password": "short"})
        assert response.status == 400


class TestItemsEndpoints:
    def test_list_items_requires_auth_then_works(self, env):
        token = setup_admin(env.app)
        seed_item(env.scan_store, "a")
        response = get(env.app, "/api/items", token=token)
        payload = json.loads(response.body)
        assert payload["total"] == 1
        assert payload["items"][0]["item_id"] == "a"

    def test_list_filters(self, env):
        token = setup_admin(env.app)
        seed_item(env.scan_store, "keep1", score=0.9, category="keep")
        seed_item(env.scan_store, "drop1", score=0.1, category="discard-candidate")
        payload = json.loads(get(env.app, "/api/items?category=keep", token=token).body)
        assert [i["item_id"] for i in payload["items"]] == ["keep1"]
        payload = json.loads(get(env.app, "/api/items?min_score=0.5", token=token).body)
        assert payload["total"] == 1
        payload = json.loads(get(env.app, "/api/items?q=drop", token=token).body)
        assert [i["item_id"] for i in payload["items"]] == ["drop1"]

    def test_pagination(self, env):
        token = setup_admin(env.app)
        for i in range(5):
            seed_item(env.scan_store, f"item{i}")
        payload = json.loads(get(env.app, "/api/items?limit=2&offset=2", token=token).body)
        assert len(payload["items"]) == 2
        assert payload["total"] == 5

    def test_list_items_compressible_filter(self, env):
        token = setup_admin(env.app)
        for item_id, ext in (("jpg1", "jpg"), ("heic1", "heic"), ("vid1", "mp4")):
            item = make_item(item_id)
            env.scan_store.upsert_item(
                item.item_id,
                f"/photos/{item_id}.{ext}",
                item.media_type,
                item.size_bytes,
                item.modified_at,
            )
        payload = json.loads(get(env.app, "/api/items?compressible=1", token=token).body)
        assert [i["item_id"] for i in payload["items"]] == ["jpg1"]
        assert payload["total"] == 1
        # Without the filter every seeded item is returned.
        payload = json.loads(get(env.app, "/api/items", token=token).body)
        assert payload["total"] == 3

    def test_invalid_query_param_400(self, env):
        token = setup_admin(env.app)
        assert get(env.app, "/api/items?limit=abc", token=token).status == 400
        assert get(env.app, "/api/items?min_score=xyz", token=token).status == 400

    def test_item_detail(self, env):
        token = setup_admin(env.app)
        seed_item(env.scan_store, "a")
        env.scan_store.save_check_result("a", "blur", True, 0.9)
        payload = json.loads(get(env.app, "/api/items/a", token=token).body)
        assert payload["item"]["item_id"] == "a"
        assert payload["score"]["total_score"] == 0.8
        assert payload["checks"][0]["check_name"] == "blur"

    def test_item_detail_404(self, env):
        token = setup_admin(env.app)
        assert get(env.app, "/api/items/missing", token=token).status == 404

    def test_item_detail_url_encoded_id(self, env):
        # Local-folder mode uses absolute paths as item ids; the frontend
        # percent-encodes them (%2F for slashes) and the router must decode.
        token = setup_admin(env.app)
        path_id = "/volume2/photo/Feltöltés/a.jpg"
        seed_item(env.scan_store, path_id)
        encoded = quote(path_id, safe="")
        payload = json.loads(get(env.app, f"/api/items/{encoded}", token=token).body)
        assert payload["item"]["item_id"] == path_id


class TestThumbnailEndpoint:
    """GET /api/items/{id}/thumbnail — on-demand JPEG preview frames."""

    JPEG_MAGIC = b"\xff\xd8\xff\xe0" + b"x" * 32

    class FakeRunner:
        def __init__(self, data=b"", rc=0):
            self._data = data
            self._rc = rc

        def run_bytes(self, args):
            return (self._rc, self._data, b"")

    def _app_with_runner(self, env, runner):
        from spmanager.api.app import App

        return App(
            scan_store=env.scan_store,
            auth_store=env.auth_store,
            settings_store=env.settings_store,
            scanner_factory=lambda: FakeScanner(),
            thumbnail_runner=runner,
        )

    def test_thumbnail_returns_jpeg_bytes(self, env):
        token = setup_admin(env.app)
        seed_item(env.scan_store, "a")
        app = self._app_with_runner(env, self.FakeRunner(data=self.JPEG_MAGIC))
        response = get(app, "/api/items/a/thumbnail", token=token)
        assert response.status == 200
        assert response.headers["Content-Type"] == "image/jpeg"
        assert response.body.startswith(self.JPEG_MAGIC[:3])

    def test_thumbnail_unknown_item_404(self, env):
        token = setup_admin(env.app)
        app = self._app_with_runner(env, self.FakeRunner(data=self.JPEG_MAGIC))
        assert get(app, "/api/items/missing/thumbnail", token=token).status == 404

    def test_thumbnail_extraction_failure_422(self, env):
        token = setup_admin(env.app)
        seed_item(env.scan_store, "a")
        app = self._app_with_runner(env, self.FakeRunner(data=b"", rc=1))
        response = get(app, "/api/items/a/thumbnail", token=token)
        assert response.status == 422

    def test_thumbnail_without_runner_503(self, env):
        token = setup_admin(env.app)
        seed_item(env.scan_store, "a")
        # env.app has no thumbnail_runner configured.
        assert get(env.app, "/api/items/a/thumbnail", token=token).status == 503

    def test_thumbnail_accepts_query_token(self, env):
        # <img> tags cannot send Authorization headers; the token rides in
        # the query string instead.
        token = setup_admin(env.app)
        seed_item(env.scan_store, "a")
        app = self._app_with_runner(env, self.FakeRunner(data=self.JPEG_MAGIC))
        response = get(app, f"/api/items/a/thumbnail?token={token}")
        assert response.status == 200

    def test_thumbnail_requires_auth(self, env):
        seed_item(env.scan_store, "a")
        app = self._app_with_runner(env, self.FakeRunner(data=self.JPEG_MAGIC))
        assert get(app, "/api/items/a/thumbnail").status == 401


class TestFileEndpoint:
    """GET /api/items/{id}/file — serve original media for full-screen viewing."""

    def _seed_with_file(self, env, item_id: str, filename: str, content: bytes) -> Path:
        """Seed an item and create a real file on disk at its path."""
        item = make_item(item_id)
        # Override the path to point to a temp file we control.
        file_path = env.scan_store._db_path.parent / filename
        file_path.write_bytes(content)
        env.scan_store.upsert_item(
            item.item_id,
            str(file_path),
            item.media_type,
            item.size_bytes,
            item.modified_at,
            width=item.width,
            height=item.height,
            duration_seconds=item.duration_seconds,
        )
        return file_path

    def test_file_returns_image_bytes(self, env):
        token = setup_admin(env.app)
        self._seed_with_file(env, "a", "test.jpg", b"\xff\xd8\xff\xe0" + b"x" * 100)
        response = get(env.app, "/api/items/a/file", token=token)
        assert response.status == 200
        assert response.headers["Content-Type"] == "image/jpeg"
        assert response.body.startswith(b"\xff\xd8")

    def test_file_returns_video_bytes(self, env):
        token = setup_admin(env.app)
        self._seed_with_file(env, "v", "clip.mp4", b"\x00\x00\x00\x18ftypmp42")
        response = get(env.app, "/api/items/v/file", token=token)
        assert response.status == 200
        assert response.headers["Content-Type"] == "video/mp4"

    def test_file_unknown_item_404(self, env):
        token = setup_admin(env.app)
        assert get(env.app, "/api/items/missing/file", token=token).status == 404

    def test_file_missing_on_disk_404(self, env):
        token = setup_admin(env.app)
        # Seed item but don't create the file.
        seed_item(env.scan_store, "a")
        assert get(env.app, "/api/items/a/file", token=token).status == 404

    def test_file_accepts_query_token(self, env):
        token = setup_admin(env.app)
        self._seed_with_file(env, "a", "test.png", b"\x89PNG" + b"x" * 50)
        response = get(env.app, f"/api/items/a/file?token={token}")
        assert response.status == 200

    def test_file_requires_auth(self, env):
        self._seed_with_file(env, "a", "test.jpg", b"\xff\xd8")
        assert get(env.app, "/api/items/a/file").status == 401

    def _app_with_runner(self, env, runner):
        from spmanager.api.app import App

        return App(
            scan_store=env.scan_store,
            auth_store=env.auth_store,
            settings_store=env.settings_store,
            scanner_factory=lambda: FakeScanner(),
            thumbnail_runner=runner,
        )

    def test_file_heic_transcoded_to_jpeg(self, env):
        # Browsers cannot render HEIC; the server transcodes it to JPEG via FFmpeg.
        token = setup_admin(env.app)
        self._seed_with_file(env, "h", "photo.heic", b"\x00\x00\x00\x1cheic" + b"x" * 50)
        runner = SimpleNamespace(run_bytes=lambda args: (0, b"\xff\xd8\xff\xe0JPEGDATA", b""))
        app = self._app_with_runner(env, runner)
        response = get(app, "/api/items/h/file", token=token)
        assert response.status == 200
        assert response.headers["Content-Type"] == "image/jpeg"
        assert response.body.startswith(b"\xff\xd8")

    def test_file_heic_falls_back_to_raw_when_transcode_fails(self, env):
        # When FFmpeg cannot decode the file, serve the original bytes unchanged.
        token = setup_admin(env.app)
        self._seed_with_file(env, "h", "photo.heic", b"RAWHEICDATA")
        runner = SimpleNamespace(run_bytes=lambda args: (1, b"", b"err"))
        app = self._app_with_runner(env, runner)
        response = get(app, "/api/items/h/file", token=token)
        assert response.status == 200
        assert response.body == b"RAWHEICDATA"

    def test_file_jpeg_not_transcoded(self, env):
        # Regular JPEGs are served as-is even when a runner is configured.
        token = setup_admin(env.app)
        self._seed_with_file(env, "a", "test.jpg", b"\xff\xd8\xff\xe0" + b"x" * 100)
        runner = SimpleNamespace(run_bytes=lambda args: (0, b"SHOULD_NOT_BE_USED", b""))
        app = self._app_with_runner(env, runner)
        response = get(app, "/api/items/a/file", token=token)
        assert response.status == 200
        assert response.body.startswith(b"\xff\xd8")


class TestCompressEstimateEndpoint:
    """GET /api/items/{id}/compress-estimate — WebP compression preview."""

    def _app_with_runner(self, env, runner):
        from spmanager.api.app import App

        return App(
            scan_store=env.scan_store,
            auth_store=env.auth_store,
            settings_store=env.settings_store,
            scanner_factory=lambda: FakeScanner(),
            thumbnail_runner=runner,
        )

    def test_video_returns_422(self, env):
        token = setup_admin(env.app)
        item = make_item("v", media_type=MediaType.VIDEO)
        # Create a .mp4 file.
        file_path = env.scan_store._db_path.parent / "clip.mp4"
        file_path.write_bytes(b"\x00\x00\x00\x18ftypmp42")
        env.scan_store.upsert_item(
            item.item_id, str(file_path), MediaType.VIDEO, item.size_bytes, item.modified_at
        )
        app = self._app_with_runner(env, SimpleNamespace(run_bytes=lambda args: (0, b"", b"")))
        response = get(app, "/api/items/v/compress-estimate", token=token)
        assert response.status == 422

    def test_unknown_item_404(self, env):
        token = setup_admin(env.app)
        app = self._app_with_runner(env, SimpleNamespace(run_bytes=lambda args: (0, b"", b"")))
        assert get(app, "/api/items/missing/compress-estimate", token=token).status == 404

    def test_without_runner_503(self, env):
        token = setup_admin(env.app)
        item = make_item("a")
        file_path = env.scan_store._db_path.parent / "test.jpg"
        file_path.write_bytes(b"\xff\xd8\xff\xe0" + b"x" * 100)
        env.scan_store.upsert_item(
            item.item_id, str(file_path), MediaType.PHOTO, item.size_bytes, item.modified_at
        )
        # env.app has no thumbnail_runner.
        assert get(env.app, "/api/items/a/compress-estimate", token=token).status == 503


class TestCompressEndpoint:
    """POST /api/items/{id}/compress — write-permission-gated WebP conversion."""

    def _app_with_runner(self, env, runner):
        from spmanager.api.app import App

        return App(
            scan_store=env.scan_store,
            auth_store=env.auth_store,
            settings_store=env.settings_store,
            scanner_factory=lambda: FakeScanner(),
            thumbnail_runner=runner,
        )

    def _seed_image(self, env, item_id: str, filename: str = "test.jpg") -> Path:
        item = make_item(item_id)
        file_path = env.scan_store._db_path.parent / filename
        file_path.write_bytes(b"\xff\xd8\xff\xe0" + b"x" * 100)
        env.scan_store.upsert_item(
            item.item_id, str(file_path), MediaType.PHOTO, item.size_bytes, item.modified_at
        )
        return file_path

    def test_unknown_item_404(self, env):
        token = setup_admin(env.app)
        app = self._app_with_runner(env, SimpleNamespace(run_bytes=lambda a: (0, b"", b"")))
        assert post(app, "/api/items/missing/compress", token=token).status == 404

    def test_video_returns_422(self, env):
        token = setup_admin(env.app)
        item = make_item("v", media_type=MediaType.VIDEO)
        file_path = env.scan_store._db_path.parent / "clip.mp4"
        file_path.write_bytes(b"\x00\x00\x00\x18ftypmp42")
        env.scan_store.upsert_item(
            item.item_id, str(file_path), MediaType.VIDEO, item.size_bytes, item.modified_at
        )
        app = self._app_with_runner(env, SimpleNamespace(run_bytes=lambda a: (0, b"", b"")))
        assert post(app, "/api/items/v/compress", token=token).status == 422

    def test_without_runner_503(self, env):
        token = setup_admin(env.app)
        self._seed_image(env, "a")
        # env.app has no thumbnail_runner.
        assert post(env.app, "/api/items/a/compress", token=token).status == 503

    def test_no_write_permission_403(self, env, monkeypatch):
        import spmanager.api.app as api_app

        token = setup_admin(env.app)
        self._seed_image(env, "a")

        def deny(_path):
            raise api_app.FilesystemError(403, "no write permission")

        monkeypatch.setattr(api_app, "ensure_writable", deny)
        app = self._app_with_runner(env, SimpleNamespace(run_bytes=lambda a: (0, b"", b"")))
        response = post(app, "/api/items/a/compress", token=token)
        assert response.status == 403
        assert "write permission" in json.loads(response.body)["error"]


class TestDeleteEndpoint:
    """DELETE /api/items/{id} — write-permission-gated permanent deletion."""

    def test_unknown_item_404(self, env):
        token = setup_admin(env.app)
        assert delete(env.app, "/api/items/missing", token=token).status == 404

    def test_deletes_file_and_db_row(self, env):
        token = setup_admin(env.app)
        item = make_item("a")
        file_path = env.scan_store._db_path.parent / "doomed.jpg"
        file_path.write_bytes(b"\xff\xd8" + b"x" * 50)
        env.scan_store.upsert_item(
            item.item_id, str(file_path), MediaType.PHOTO, item.size_bytes, item.modified_at
        )
        response = delete(env.app, "/api/items/a", token=token)
        assert response.status == 200
        assert json.loads(response.body)["deleted"] == "a"
        assert not file_path.exists()
        # DB row gone: listing no longer returns it.
        payload = json.loads(get(env.app, "/api/items", token=token).body)
        assert [i["item_id"] for i in payload["items"]] == []

    def test_no_write_permission_403(self, env, monkeypatch):
        import spmanager.api.app as api_app

        token = setup_admin(env.app)
        item = make_item("a")
        file_path = env.scan_store._db_path.parent / "locked.jpg"
        file_path.write_bytes(b"\xff\xd8")
        env.scan_store.upsert_item(
            item.item_id, str(file_path), MediaType.PHOTO, item.size_bytes, item.modified_at
        )

        def deny(_path):
            raise api_app.FilesystemError(403, "no write permission")

        monkeypatch.setattr(api_app, "ensure_writable", deny)
        response = delete(env.app, "/api/items/a", token=token)
        assert response.status == 403
        # File must remain untouched when the permission check fails.
        assert file_path.exists()

    def test_requires_auth(self, env):
        item = make_item("a")
        file_path = env.scan_store._db_path.parent / "auth.jpg"
        file_path.write_bytes(b"\xff\xd8")
        env.scan_store.upsert_item(
            item.item_id, str(file_path), MediaType.PHOTO, item.size_bytes, item.modified_at
        )
        assert delete(env.app, "/api/items/a").status == 401


class TestBrowseEndpoint:
    """GET /api/fs/browse — folder picker directory listing."""

    def test_lists_subdirectories(self, env, tmp_path):
        token = setup_admin(env.app)
        (tmp_path / "photos").mkdir()
        (tmp_path / "@eaDir").mkdir()  # housekeeping, filtered out
        response = get(env.app, f"/api/fs/browse?path={quote(str(tmp_path))}", token=token)
        assert response.status == 200
        payload = json.loads(response.body)
        names = [d["name"] for d in payload["dirs"]]
        assert names == ["photos"]

    def test_missing_path_404(self, env):
        token = setup_admin(env.app)
        response = get(env.app, "/api/fs/browse?path=/no/such/dir", token=token)
        assert response.status == 404

    def test_requires_auth(self, env):
        assert get(env.app, "/api/fs/browse").status == 401


class TestReviewWorkflow:
    def test_set_review_status(self, env):
        token = setup_admin(env.app)
        seed_item(env.scan_store, "a")
        response = put(env.app, "/api/items/a/review", {"status": "reviewed"}, token=token)
        assert response.status == 200
        payload = json.loads(get(env.app, "/api/items?review_status=reviewed", token=token).body)
        assert [i["item_id"] for i in payload["items"]] == ["a"]

    def test_invalid_status_400(self, env):
        token = setup_admin(env.app)
        seed_item(env.scan_store, "a")
        response = put(env.app, "/api/items/a/review", {"status": "deleted"}, token=token)
        assert response.status == 400

    def test_unknown_item_404(self, env):
        token = setup_admin(env.app)
        response = put(env.app, "/api/items/missing/review", {"status": "reviewed"}, token=token)
        assert response.status == 404


class TestStats:
    def test_category_counts(self, env):
        token = setup_admin(env.app)
        seed_item(env.scan_store, "a", category="keep")
        seed_item(env.scan_store, "b", category="discard-candidate")
        item = make_item("c")
        env.scan_store.upsert_item(
            item.item_id, item.path, item.media_type, item.size_bytes, item.modified_at
        )
        payload = json.loads(get(env.app, "/api/stats", token=token).body)
        assert payload["by_category"]["keep"] == 1
        assert payload["by_category"]["discard-candidate"] == 1
        assert payload["by_category"]["unscored"] == 1
        assert payload["total_items"] == 3


class TestScanEndpoints:
    def test_start_and_complete(self, env):
        token = setup_admin(env.app)
        response = post(env.app, "/api/scan", token=token)
        assert response.status == 202
        status = wait_for_scan(env.app)
        assert status["state"] == "done"
        assert status["last_report"]["total_items"] == 2

    def test_start_stores_ui_locale(self, env):
        token = setup_admin(env.app)
        post(env.app, "/api/scan?lang=hu", token=token)
        wait_for_scan(env.app)
        # The locale is remembered so the vision analyzer can resolve "auto".
        assert env.settings_store.get("ui_locale") == "hu"

    def test_start_without_lang_keeps_locale(self, env):
        env.settings_store.set("ui_locale", "hu")
        token = setup_admin(env.app)
        post(env.app, "/api/scan", token=token)
        wait_for_scan(env.app)
        assert env.settings_store.get("ui_locale") == "hu"

    def test_full_param_forces_full_rescan(self, env):
        """?full=1 makes the scanner re-analyze every stored item."""
        seen: list[bool] = []

        class RecordingScanner:
            def scan(self, progress=None, on_event=None, *, force_full=False):
                seen.append(force_full)
                return ScanReport(total_items=0)

        env.app.scan_service._factory = lambda: RecordingScanner()  # noqa: SLF001
        token = setup_admin(env.app)
        assert post(env.app, "/api/scan", token=token).status == 202
        wait_for_scan(env.app)
        assert post(env.app, "/api/scan?full=1", token=token).status == 202
        wait_for_scan(env.app)
        assert seen == [False, True]

    def test_concurrent_start_409(self, env):
        blocking = BlockingScanner()
        env.app.scan_service._factory = lambda: blocking  # noqa: SLF001 — test wiring
        token = setup_admin(env.app)
        assert post(env.app, "/api/scan", token=token).status == 202
        assert blocking.started.wait(timeout=5)
        assert post(env.app, "/api/scan", token=token).status == 409
        blocking.release.set()
        wait_for_scan(env.app)

    def test_scanner_failure_reported(self, env):
        env.app.scan_service._factory = lambda: FakeScanner(fail=True)  # noqa: SLF001
        token = setup_admin(env.app)
        post(env.app, "/api/scan", token=token)
        status = wait_for_scan(env.app)
        assert status["state"] == "error"
        assert status["error"] == "boom"

    def test_sse_endpoint_returns_stream(self, env):
        token = setup_admin(env.app)
        response = get(env.app, "/api/scan/events", token=token)
        assert response.stream is not None
        assert response.headers["Content-Type"] == "text/event-stream"
        first = next(response.stream)  # snapshot even when idle
        assert first.startswith(b"event: status")

    def test_sse_endpoint_accepts_query_token(self, env):
        # EventSource cannot send Authorization headers, so the browser UI
        # passes the session token via ?token= (the router accepts it for all
        # authenticated endpoints).
        token = setup_admin(env.app)
        response = get(env.app, "/api/scan/events", query=f"token={token}")
        assert response.stream is not None
        assert response.headers["Content-Type"] == "text/event-stream"
        assert next(response.stream).startswith(b"event: status")

    def test_sse_endpoint_rejects_missing_token(self, env):
        response = get(env.app, "/api/scan/events")
        assert response.status == 401

    def test_reset_requires_auth(self, env):
        seed_item(env.scan_store, "a")
        response = post(env.app, "/api/scan/reset")
        assert response.status == 401

    def test_reset_clears_all_results(self, env):
        token = setup_admin(env.app)
        seed_item(env.scan_store, "a", category="keep")
        seed_item(env.scan_store, "b", category="discard-candidate")
        env.scan_store.save_check_result("a", "blur", True, 0.9)
        env.scan_store.save_semantic_cache("a", "{}")
        assert env.scan_store.count_items() == 2
        response = post(env.app, "/api/scan/reset", token=token)
        assert response.status == 200
        body = json.loads(response.body)
        assert body == {"cleared": True, "removed": 2}
        assert env.scan_store.count_items() == 0
        assert env.scan_store.get_check_results("a") == []
        assert env.scan_store.get_semantic_cache("a") is None

    def test_reset_while_running_409(self, env):
        blocking = BlockingScanner()
        env.app.scan_service._factory = lambda: blocking  # noqa: SLF001 — test wiring
        token = setup_admin(env.app)
        assert post(env.app, "/api/scan", token=token).status == 202
        assert blocking.started.wait(timeout=5)
        assert post(env.app, "/api/scan/reset", token=token).status == 409
        blocking.release.set()
        wait_for_scan(env.app)


class TestSettingsEndpoints:
    def test_put_and_get_roundtrip(self, env):
        token = setup_admin(env.app)
        response = put(env.app, "/api/settings", {"vision": {"model": "m1"}}, token=token)
        assert response.status == 200
        payload = json.loads(get(env.app, "/api/settings", token=token).body)
        assert payload["settings"]["vision"] == {"model": "m1"}

    def test_api_key_returned_on_read(self, env):
        token = setup_admin(env.app)
        put(env.app, "/api/settings", {"vision": {"api_key": "secret"}}, token=token)
        payload = json.loads(get(env.app, "/api/settings", token=token).body)
        assert payload["settings"]["vision"]["api_key"] == "secret"

    def test_legacy_masked_key_preserved_on_write(self, env):
        token = setup_admin(env.app)
        put(env.app, "/api/settings", {"vision": {"api_key": "secret"}}, token=token)
        put(env.app, "/api/settings", {"vision": {"api_key": MASKED, "model": "m2"}}, token=token)
        stored = env.settings_store.get("vision")
        assert stored["api_key"] == "secret"
        assert stored["model"] == "m2"

    def test_dsm_section_roundtrip(self, env):
        token = setup_admin(env.app)
        payload = {
            "host": "nas.local",
            "account": "svc",
            "password": "hunter2",
            "folder_id": "album-1",
            "https": False,
        }
        response = put(env.app, "/api/settings", {"dsm": payload}, token=token)
        assert response.status == 200
        stored = env.settings_store.get("dsm")
        assert stored == payload

    def test_dsm_password_returned_on_read(self, env):
        token = setup_admin(env.app)
        put(
            env.app,
            "/api/settings",
            {"dsm": {"host": "nas.local", "password": "hunter2"}},
            token=token,
        )
        payload = json.loads(get(env.app, "/api/settings", token=token).body)
        assert payload["settings"]["dsm"]["password"] == "hunter2"

    def test_legacy_masked_dsm_password_preserved_on_write(self, env):
        token = setup_admin(env.app)
        put(env.app, "/api/settings", {"dsm": {"password": "hunter2"}}, token=token)
        put(
            env.app,
            "/api/settings",
            {"dsm": {"password": MASKED, "host": "nas.local"}},
            token=token,
        )
        stored = env.settings_store.get("dsm")
        assert stored["password"] == "hunter2"
        assert stored["host"] == "nas.local"

    def test_dsm_test_requires_fields(self, env):
        token = setup_admin(env.app)
        response = post(env.app, "/api/settings/dsm/test", {"host": "nas.local"}, token=token)
        assert response.status == 400

    def test_dsm_test_local_mode_lists_folder(self, env, tmp_path):
        token = setup_admin(env.app)
        media_dir = tmp_path / "photo"
        media_dir.mkdir()
        (media_dir / "a.jpg").write_bytes(b"x")
        (media_dir / "b.mp4").write_bytes(b"y")
        response = post(
            env.app,
            "/api/settings/dsm/test",
            {"source_type": "local", "folder_id": str(media_dir)},
            token=token,
        )
        assert response.status == 200
        payload = json.loads(response.body)
        assert payload["ok"] is True
        assert payload["items"] == 2

    def test_dsm_test_local_mode_missing_folder_reports_error(self, env):
        token = setup_admin(env.app)
        response = post(
            env.app,
            "/api/settings/dsm/test",
            {"source_type": "local", "folder_id": "/nonexistent/xyz"},
            token=token,
        )
        assert response.status == 200
        payload = json.loads(response.body)
        assert payload["ok"] is False
        assert "folder not found" in payload["error"]

    def test_vision_test_returns_models(self, env, monkeypatch):
        token = setup_admin(env.app)

        class FakeVisionClient:
            def __init__(self, config):
                self.config = config

            def list_models(self):
                return ["llava-7b", "qwen-vl"]

        monkeypatch.setattr("spmanager.api.app.VisionClient", FakeVisionClient)
        response = post(
            env.app,
            "/api/settings/vision/test",
            {"base_url": "http://nas.local:8080/v1"},
            token=token,
        )
        assert response.status == 200
        payload = json.loads(response.body)
        assert payload["ok"] is True
        assert payload["models"] == ["llava-7b", "qwen-vl"]

    def test_vision_test_requires_base_url(self, env):
        token = setup_admin(env.app)
        response = post(env.app, "/api/settings/vision/test", {}, token=token)
        assert response.status == 400

    def test_vision_test_reports_failure(self, env, monkeypatch):
        token = setup_admin(env.app)

        class FailingVisionClient:
            def __init__(self, config):
                pass

            def list_models(self):
                raise RuntimeError("connection refused")

        monkeypatch.setattr("spmanager.api.app.VisionClient", FailingVisionClient)
        response = post(
            env.app,
            "/api/settings/vision/test",
            {"base_url": "http://nas.local:8080/v1"},
            token=token,
        )
        assert response.status == 200
        payload = json.loads(response.body)
        assert payload["ok"] is False
        assert "connection refused" in payload["error"]

    def test_dsm_test_reports_success_with_item_count(self, env, monkeypatch):
        token = setup_admin(env.app)

        class FakeSource:
            def __init__(self, client, folder_id):
                self.folder_id = folder_id

            def list_items(self):
                return ["a", "b", "c"]

        monkeypatch.setattr("spmanager.api.app.SynologyPhotosSource", FakeSource)
        response = post(
            env.app,
            "/api/settings/dsm/test",
            {"host": "nas.local", "account": "svc", "password": "pw", "folder_id": "photos"},
            token=token,
        )
        assert response.status == 200
        payload = json.loads(response.body)
        assert payload == {"ok": True, "items": 3}

    def test_dsm_test_reports_failure_without_raising(self, env, monkeypatch):
        token = setup_admin(env.app)

        class BrokenSource:
            def __init__(self, client, folder_id):
                pass

            def list_items(self):
                raise RuntimeError("login failed: 403")

        monkeypatch.setattr("spmanager.api.app.SynologyPhotosSource", BrokenSource)
        response = post(
            env.app,
            "/api/settings/dsm/test",
            {"host": "nas.local", "account": "svc", "password": "pw", "folder_id": "photos"},
            token=token,
        )
        assert response.status == 200
        payload = json.loads(response.body)
        assert payload["ok"] is False
        assert "login failed" in payload["error"]

    def test_dsm_test_uses_stored_password_when_masked(self, env, monkeypatch):
        token = setup_admin(env.app)
        put(
            env.app,
            "/api/settings",
            {
                "dsm": {
                    "host": "nas.local",
                    "account": "svc",
                    "password": "real-pw",
                    "folder_id": "f",
                }
            },
            token=token,
        )
        seen: dict[str, object] = {}

        class RecordingSource:
            def __init__(self, client, folder_id):
                seen["host"] = client.credentials.host
                seen["password"] = client.credentials.password
                seen["folder"] = folder_id

            def list_items(self):
                return []

        monkeypatch.setattr("spmanager.api.app.SynologyPhotosSource", RecordingSource)
        response = post(
            env.app,
            "/api/settings/dsm/test",
            {"host": MASKED, "account": MASKED, "password": MASKED, "folder_id": MASKED},
            token=token,
        )
        assert response.status == 200
        assert seen == {"host": "nas.local", "password": "real-pw", "folder": "f"}

    def test_dsm_test_forwards_port(self, env, monkeypatch):
        token = setup_admin(env.app)
        seen: dict[str, object] = {}

        class RecordingSource:
            def __init__(self, client, folder_id):
                seen["port"] = client.credentials.port
                seen["base_url"] = client.base_url

            def list_items(self):
                return []

        monkeypatch.setattr("spmanager.api.app.SynologyPhotosSource", RecordingSource)
        response = post(
            env.app,
            "/api/settings/dsm/test",
            {
                "host": "127.0.0.1",
                "account": "svc",
                "password": "pw",
                "folder_id": "photo",
                "https": False,
                "port": 505,
            },
            token=token,
        )
        assert response.status == 200
        assert seen["port"] == 505
        assert ":505" in str(seen["base_url"])

    def test_dsm_test_string_false_https_is_not_true(self, env, monkeypatch):
        # bool("false") would be True; parse_bool must keep it False (H1).
        token = setup_admin(env.app)
        seen: dict[str, object] = {}

        class RecordingSource:
            def __init__(self, client, folder_id):
                seen["use_https"] = client.credentials.use_https

            def list_items(self):
                return []

        monkeypatch.setattr("spmanager.api.app.SynologyPhotosSource", RecordingSource)
        response = post(
            env.app,
            "/api/settings/dsm/test",
            {
                "host": "nas.local",
                "account": "svc",
                "password": "pw",
                "folder_id": "photo",
                "https": "false",
            },
            token=token,
        )
        assert response.status == 200
        assert seen["use_https"] is False

    def test_dsm_test_accepts_string_port(self, env, monkeypatch):
        token = setup_admin(env.app)
        seen: dict[str, object] = {}

        class RecordingSource:
            def __init__(self, client, folder_id):
                seen["port"] = client.credentials.port

            def list_items(self):
                return []

        monkeypatch.setattr("spmanager.api.app.SynologyPhotosSource", RecordingSource)
        response = post(
            env.app,
            "/api/settings/dsm/test",
            {
                "host": "nas.local",
                "account": "svc",
                "password": "pw",
                "folder_id": "photo",
                "port": "505",
            },
            token=token,
        )
        assert response.status == 200
        assert seen["port"] == 505

    def test_dsm_test_rejects_invalid_port(self, env):
        # Port must be an integer in 1-65535 (H3); anything else is a 400.
        token = setup_admin(env.app)
        for bad_port in (999999, "abc", -1, 0, True, 1.5):
            response = post(
                env.app,
                "/api/settings/dsm/test",
                {
                    "host": "nas.local",
                    "account": "svc",
                    "password": "pw",
                    "folder_id": "photo",
                    "port": bad_port,
                },
                token=token,
            )
            assert response.status == 400, f"port {bad_port!r} should be rejected"

    def test_unknown_section_400(self, env):
        token = setup_admin(env.app)
        response = put(env.app, "/api/settings", {"bogus": {}}, token=token)
        assert response.status == 400

    def test_non_object_section_400(self, env):
        token = setup_admin(env.app)
        response = put(env.app, "/api/settings", {"vision": "nope"}, token=token)
        assert response.status == 400


class TestLogsEndpoint:
    """``GET /api/logs`` serves the tail of the service log file."""

    def _app_with_log(self, tmp_path: Path, content: str | None) -> App:
        app = App(
            scan_store=ScanStore(tmp_path / "scan.db"),
            auth_store=AuthStore(tmp_path / "auth.db"),
            settings_store=SettingsStore(tmp_path / "settings.db"),
            scanner_factory=lambda: FakeScanner(),
            log_file=tmp_path / "photosift.log" if content is not None else None,
        )
        if content is not None:
            (tmp_path / "photosift.log").write_text(content, encoding="utf-8")
        return app

    def test_returns_tail_lines(self, tmp_path):
        app = self._app_with_log(tmp_path, "\n".join(f"line {i}" for i in range(10)))
        token = setup_admin(app)
        response = get(app, "/api/logs", token=token, query="lines=3")
        assert response.status == 200
        payload = json.loads(response.body)
        assert payload["lines"] == ["line 7", "line 8", "line 9"]

    def test_missing_file_returns_empty(self, tmp_path):
        app = self._app_with_log(tmp_path, None)
        token = setup_admin(app)
        response = get(app, "/api/logs", token=token)
        assert response.status == 200
        payload = json.loads(response.body)
        assert payload["lines"] == []
        assert "note" in payload

    def test_requires_auth(self, tmp_path):
        app = self._app_with_log(tmp_path, "hello")
        response = get(app, "/api/logs")
        assert response.status == 401

    def test_invalid_lines_400(self, tmp_path):
        app = self._app_with_log(tmp_path, "hello")
        token = setup_admin(app)
        response = get(app, "/api/logs", token=token, query="lines=abc")
        assert response.status == 400


class TestExport:
    def test_csv_export(self, env):
        token = setup_admin(env.app)
        seed_item(env.scan_store, "a", score=0.1, category="discard-candidate")
        response = get(env.app, "/api/export?category=discard-candidate", token=token)
        assert response.status == 200
        assert response.headers["Content-Type"].startswith("text/csv")
        assert "attachment" in response.headers.get("Content-Disposition", "")
        text = response.body.decode()
        lines = text.strip().splitlines()
        assert lines[0].startswith("item_id,path,media_type")
        assert any(line.startswith("a,") for line in lines[1:])


class TestScanServiceEvents:
    def test_progress_events_streamed(self):
        from spmanager.api.app import ScanService

        blocking = BlockingScanner()
        service = ScanService(lambda: blocking)
        assert service.start() is True
        assert blocking.started.wait(timeout=5)
        # Subscribe while the scan is running: snapshot, then live events.
        stream = service.subscribe()
        snapshot = next(stream)
        assert snapshot.startswith(b"event: status")
        blocking.release.set()
        events = b"".join(stream).decode()
        assert "event: item" in events
        assert "event: done" in events

    def test_start_returns_false_while_running(self):
        from spmanager.api.app import ScanService

        blocking = BlockingScanner()
        service = ScanService(lambda: blocking)
        assert service.start() is True
        assert blocking.started.wait(timeout=5)
        assert service.start() is False
        blocking.release.set()
        deadline = time.time() + 5
        while service.status()["state"] == "running" and time.time() < deadline:
            time.sleep(0.05)

    def test_progress_state_tracked_and_exposed(self):
        from spmanager.api.app import ScanService
        from spmanager.scanner import ScanEvent, ScanReport

        class EventingScanner:
            def scan(self, progress=None, on_event=None):
                if on_event is not None:
                    on_event(ScanEvent(type="scan_start", processed=0, remaining=2, total=3))
                    on_event(
                        ScanEvent(
                            type="stage",
                            stage="vision",
                            item_id="a",
                            path="/p/a.jpg",
                            processed=0,
                            remaining=2,
                            total=3,
                        )
                    )
                    on_event(
                        ScanEvent(
                            type="item_done",
                            item_id="a",
                            path="/p/a.jpg",
                            processed=1,
                            remaining=1,
                            total=3,
                            eta_seconds=42.0,
                        )
                    )
                return ScanReport(total_items=3, new_items=1)

        service = ScanService(EventingScanner)
        assert service.start() is True
        deadline = time.time() + 5
        while service.status()["state"] == "running" and time.time() < deadline:
            time.sleep(0.05)
        status = service.status()
        progress = status["progress"]
        assert progress is not None
        assert progress["processed"] == 1
        assert progress["remaining"] == 1
        assert progress["total"] == 3
        assert progress["eta_seconds"] == 42.0

    def test_item_stages_tracked_per_item(self):
        from spmanager.api.app import ScanService
        from spmanager.scanner import ScanEvent, ScanReport

        class TwoItemScanner:
            """Emits interleaved stage events for two items (parallel scan)."""

            def scan(self, progress=None, on_event=None):
                if on_event is not None:
                    on_event(ScanEvent(type="scan_start", processed=0, remaining=2, total=2))
                    on_event(ScanEvent(type="stage", stage="probe", item_id="a", path="/p/a.jpg"))
                    on_event(ScanEvent(type="stage", stage="vision", item_id="b", path="/p/b.jpg"))
                    on_event(ScanEvent(type="item_done", item_id="a", processed=1, remaining=1))
                    on_event(ScanEvent(type="item_done", item_id="b", processed=2, remaining=0))
                return ScanReport(total_items=2, new_items=2)

        service = ScanService(TwoItemScanner)
        assert service.start() is True
        deadline = time.time() + 5
        while service.status()["state"] == "running" and time.time() < deadline:
            time.sleep(0.05)
        status = service.status()
        # Both items finished, so their stage entries are cleared.
        assert status["item_stages"] == {}

    def test_enumerate_phase_exposed_while_reading(self):
        """The folder-read stage is tracked before scan_start announces totals."""
        from spmanager.api.app import ScanService
        from spmanager.scanner import ScanEvent, ScanReport

        class EnumerateScanner:
            def __init__(self) -> None:
                self.started = threading.Event()
                self.release = threading.Event()

            def scan(self, progress=None, on_event=None):
                if on_event is not None:
                    on_event(ScanEvent(type="stage", stage="enumerate"))
                self.started.set()
                self.release.wait(timeout=5)
                if on_event is not None:
                    on_event(ScanEvent(type="scan_start", processed=0, remaining=1, total=1))
                    on_event(
                        ScanEvent(
                            type="item_done",
                            item_id="a",
                            path="/p/a.jpg",
                            processed=1,
                            remaining=0,
                        )
                    )
                return ScanReport(total_items=1, new_items=1)

        scanner = EnumerateScanner()
        service = ScanService(lambda: scanner)
        assert service.start() is True
        assert scanner.started.wait(timeout=5)
        progress = service.status()["progress"]
        assert progress is not None
        assert progress["phase"] == "enumerate"
        assert progress["stage"] == "enumerate"
        scanner.release.set()


class TestReanalyzeEndpoint:
    """POST /api/items/{id}/reanalyze (rev 14 single-item re-analysis)."""

    def test_unknown_item_is_404(self, env):
        token = setup_admin(env.app)
        response = post(env.app, "/api/items/nope/reanalyze", {"target": "all"}, token)
        assert response.status == 404

    def test_scanner_without_reanalyze_is_503(self, env):
        token = setup_admin(env.app)
        seed_item(env.scan_store, "a")
        # FakeScanner has no reanalyze_item method.
        response = post(env.app, "/api/items/a/reanalyze", {"target": "all"}, token)
        assert response.status == 503

    def test_reanalyze_returns_updated_detail(self, env):
        token = setup_admin(env.app)
        seed_item(env.scan_store, "a")

        class ReanalyzingScanner(FakeScanner):
            def reanalyze_item(self, item_id, target="all"):
                assert target == "blur"
                return {"item_id": item_id, "score": {"total_score": 0.42}}

        env.app.scan_service = type(env.app.scan_service)(lambda: ReanalyzingScanner())
        response = post(env.app, "/api/items/a/reanalyze", {"target": "blur"}, token)
        assert response.status == 200
        payload = json.loads(response.body)
        assert payload["score"]["total_score"] == 0.42

    def test_invalid_target_is_400(self, env):
        token = setup_admin(env.app)
        seed_item(env.scan_store, "a")
        response = post(env.app, "/api/items/a/reanalyze", {"target": 5}, token)
        assert response.status == 400


class TestSemanticUpdateEndpoint:
    """PUT /api/items/{id}/semantic (rev 20 manual semantic corrections)."""

    PAYLOAD = {
        "quality_score": 0.7,
        "relevance_score": 0.9,
        "description": "a cat on a windowsill",
        "tags": ["cat"],
        "issues": [],
    }

    def test_unknown_item_is_404(self, env):
        token = setup_admin(env.app)
        response = put(env.app, "/api/items/nope/semantic", dict(self.PAYLOAD), token)
        assert response.status == 404

    def test_scanner_without_update_is_503(self, env):
        token = setup_admin(env.app)
        seed_item(env.scan_store, "a")
        # FakeScanner has no update_semantic method.
        response = put(env.app, "/api/items/a/semantic", dict(self.PAYLOAD), token)
        assert response.status == 503

    def test_out_of_range_score_is_400(self, env):
        token = setup_admin(env.app)
        seed_item(env.scan_store, "a")
        payload = {**self.PAYLOAD, "quality_score": 5}
        response = put(env.app, "/api/items/a/semantic", payload, token)
        assert response.status == 400

    def test_update_returns_detail(self, env):
        token = setup_admin(env.app)
        seed_item(env.scan_store, "a")

        class SemanticUpdatingScanner(FakeScanner):
            def update_semantic(self, item_id, payload):
                return {"item": {"item_id": item_id}, "semantic": payload}

        env.app.scan_service = type(env.app.scan_service)(lambda: SemanticUpdatingScanner())
        response = put(env.app, "/api/items/a/semantic", dict(self.PAYLOAD), token)
        assert response.status == 200
        body = json.loads(response.body)
        assert body["semantic"]["description"] == "a cat on a windowsill"


class TestSessionCleanup:
    """Expired session tokens are purged opportunistically, not per request."""

    def test_cleanup_runs_when_interval_elapsed(self, env):
        token = setup_admin(env.app)
        # Pretend the last cleanup was ancient so the next request triggers one.
        env.app._last_session_cleanup = -1e18  # noqa: SLF001 - behavior check
        calls = {"n": 0}
        original = env.auth_store.cleanup_expired

        def counting_cleanup():
            calls["n"] += 1
            return original()

        env.auth_store.cleanup_expired = counting_cleanup  # type: ignore[method-assign]
        get(env.app, "/api/items", token)
        assert calls["n"] == 1
        # Second request within the window must not clean up again.
        get(env.app, "/api/items", token)
        assert calls["n"] == 1

    def test_list_items_includes_check_summaries(self, env):
        token = setup_admin(env.app)
        seed_item(env.scan_store, "a")
        env.scan_store.save_check_result("a", "blur", True, 0.9, "{}")
        response = get(env.app, "/api/items", token)
        assert response.status == 200
        payload = json.loads(response.body)
        item = next(i for i in payload["items"] if i["item_id"] == "a")
        assert item["checks"] == [{"check_name": "blur", "passed": True}]


class TestDuplicatesEndpoint:
    def test_requires_auth(self, env):
        assert get(env.app, "/api/duplicates").status == 401

    def test_groups_with_members_and_scores(self, env):
        token = setup_admin(env.app)
        seed_item(env.scan_store, "a", score=0.8, category="keep")
        seed_item(env.scan_store, "b", score=0.3, category="review")
        env.scan_store.replace_duplicate_groups([("a", ["a", "b"])])
        response = get(env.app, "/api/duplicates", token)
        assert response.status == 200
        payload = json.loads(response.body)
        assert len(payload["groups"]) == 1
        members = {m["item_id"]: m for m in payload["groups"][0]["members"]}
        assert set(members) == {"a", "b"}
        assert members["a"]["total_score"] == pytest.approx(0.8)
        assert members["b"]["path"]

    def test_empty_when_no_groups(self, env):
        token = setup_admin(env.app)
        seed_item(env.scan_store, "a")
        payload = json.loads(get(env.app, "/api/duplicates", token).body)
        assert payload["groups"] == []

    def test_group_below_two_members_omitted(self, env):
        token = setup_admin(env.app)
        seed_item(env.scan_store, "a")
        # A stale reference to a deleted item must not surface as a group.
        env.scan_store.replace_duplicate_groups([("a", ["a", "ghost"])])
        payload = json.loads(get(env.app, "/api/duplicates", token).body)
        assert payload["groups"] == []
