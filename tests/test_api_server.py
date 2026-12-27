"""End-to-end tests over real sockets: AppServer + urllib client."""

from __future__ import annotations

import contextlib
import json
import threading
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import pytest

from spmanager.api.app import App
from spmanager.api.auth import AuthStore
from spmanager.api.server import AppServer
from spmanager.api.settings import SettingsStore
from spmanager.scanner import ScanReport
from spmanager.storage import ScanStore
from tests.conftest import make_item


class TinyScanner:
    def scan(self, progress=None, on_event=None):
        item = make_item("a")
        if progress is not None:
            progress(item)
        return ScanReport(total_items=1, new_items=1, analyzed_item_ids=["a"])


@pytest.fixture
def server(tmp_path: Path):
    scan_store = ScanStore(tmp_path / "scan.db")
    auth_store = AuthStore(tmp_path / "auth.db")
    settings_store = SettingsStore(tmp_path / "settings.db")
    app = App(
        scan_store=scan_store,
        auth_store=auth_store,
        settings_store=settings_store,
        scanner_factory=TinyScanner,
    )
    with AppServer(app, host="127.0.0.1", port=0) as srv:
        yield srv, app, scan_store
    scan_store.close()
    auth_store.close()
    settings_store.close()


def url_for(server, path: str) -> str:
    srv, _, _ = server
    return f"http://127.0.0.1:{srv.port}{path}"


def request(
    server, method: str, path: str, payload: Any = None, token: str | None = None
) -> tuple[int, bytes, dict[str, str]]:
    srv, _, _ = server
    body = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url_for(server, path), data=body, method=method)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=10) as response:
            return response.status, response.read(), dict(response.headers)
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read(), dict(exc.headers)


def test_health_over_socket(server):
    status, body, _ = request(server, "GET", "/api/health")
    assert status == 200
    assert json.loads(body) == {"status": "ok"}


def test_full_auth_and_items_flow(server):
    _, app, scan_store = server
    item = make_item("a")
    scan_store.upsert_item(
        item.item_id, item.path, item.media_type, item.size_bytes, item.modified_at
    )
    scan_store.save_item_score("a", 0.75, "keep", None)

    status, body, _ = request(
        server, "POST", "/api/auth/setup", {"username": "admin", "password": "longpassword1"}
    )
    assert status == 201
    token: str = json.loads(body)["token"]

    status, body, _ = request(server, "GET", "/api/items", token=token)
    assert status == 200
    payload = json.loads(body)
    assert payload["total"] == 1
    assert payload["items"][0]["item_id"] == "a"

    status, _, _ = request(server, "GET", "/api/items")
    assert status == 401


def test_404_over_socket(server):
    status, body, _ = request(server, "GET", "/api/does-not-exist")
    assert status == 404
    assert json.loads(body)["error"] == "not found"


class GatedScanner:
    """Blocks until released so the SSE client can connect mid-scan."""

    def __init__(self) -> None:
        self.release = threading.Event()
        self.started = threading.Event()

    def scan(self, progress=None, on_event=None):
        self.started.set()
        self.release.wait(timeout=5)
        if progress is not None:
            progress(make_item("a"))
        return ScanReport(total_items=1, new_items=1, analyzed_item_ids=["a"])


def test_scan_and_sse_over_socket(tmp_path: Path):
    from spmanager.api.app import App
    from spmanager.api.auth import AuthStore
    from spmanager.api.server import AppServer
    from spmanager.api.settings import SettingsStore
    from spmanager.storage import ScanStore

    gated = GatedScanner()
    scan_store = ScanStore(tmp_path / "scan.db")
    auth_store = AuthStore(tmp_path / "auth.db")
    settings_store = SettingsStore(tmp_path / "settings.db")
    app = App(
        scan_store=scan_store,
        auth_store=auth_store,
        settings_store=settings_store,
        scanner_factory=lambda: gated,
    )
    with AppServer(app, host="127.0.0.1", port=0) as srv:
        base = f"http://127.0.0.1:{srv.port}"

        def call(method: str, path: str, payload: Any = None, token: str | None = None):
            body = json.dumps(payload).encode() if payload is not None else None
            req = urllib.request.Request(base + path, data=body, method=method)
            req.add_header("Content-Type", "application/json")
            if token:
                req.add_header("Authorization", f"Bearer {token}")
            try:
                with urllib.request.urlopen(req, timeout=10) as response:
                    return response.status, response.read()
            except urllib.error.HTTPError as exc:
                return exc.code, exc.read()

        status, body = call(
            "POST", "/api/auth/setup", {"username": "admin", "password": "longpassword1"}
        )
        assert status == 201
        token: str = json.loads(body)["token"]

        status, _ = call("POST", "/api/scan", token=token)
        assert status == 202
        assert gated.started.wait(timeout=5)

        # Stream SSE events until the scan finishes.
        req = urllib.request.Request(
            base + "/api/scan/events",
            headers={"Authorization": f"Bearer {token}"},
        )
        events = b""
        with urllib.request.urlopen(req, timeout=10) as response:
            assert response.headers["Content-Type"].startswith("text/event-stream")
            released = False
            for line in response:
                events += line
                # Let the scan finish once the client is connected and has
                # received its status snapshot.
                if not released and b"event: status" in events:
                    gated.release.set()
                    released = True
                if b"event: done" in events or b"event: error" in events:
                    break
        decoded = events.decode()
        assert "event: status" in decoded
        assert "event: item" in decoded
        assert "event: done" in decoded
    scan_store.close()
    auth_store.close()
    settings_store.close()


# -- static web UI serving ---------------------------------------------------


@pytest.fixture
def web_root(tmp_path: Path) -> Path:
    root = tmp_path / "web"
    (root / "assets").mkdir(parents=True)
    (root / "index.html").write_text("<html>photosift</html>", encoding="utf-8")
    (root / "assets" / "app.js").write_text("console.log(1)", encoding="utf-8")
    return root


@contextlib.contextmanager
def make_static_server(tmp_path: Path, web_root: Path):
    scan_store = ScanStore(tmp_path / "scan2.db")
    auth_store = AuthStore(tmp_path / "auth2.db")
    settings_store = SettingsStore(tmp_path / "settings2.db")
    app = App(
        scan_store=scan_store,
        auth_store=auth_store,
        settings_store=settings_store,
        scanner_factory=TinyScanner,
    )
    srv = AppServer(app, host="127.0.0.1", port=0, web_dir=web_root)
    srv.start()
    yield srv, scan_store, auth_store, settings_store
    srv.stop()
    scan_store.close()
    auth_store.close()
    settings_store.close()


def get_static(srv, path: str) -> tuple[int, bytes, dict[str, str]]:
    req = urllib.request.Request(f"http://127.0.0.1:{srv.port}{path}")
    try:
        with urllib.request.urlopen(req, timeout=10) as response:
            return response.status, response.read(), dict(response.headers)
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read(), dict(exc.headers)


def test_root_serves_index_html(tmp_path: Path, web_root: Path):
    with make_static_server(tmp_path, web_root) as (srv, *_):
        status, body, headers = get_static(srv, "/")
        assert status == 200
        assert body == b"<html>photosift</html>"
        assert headers["Content-Type"].startswith("text/html")


def test_asset_served_with_content_type(tmp_path: Path, web_root: Path):
    with make_static_server(tmp_path, web_root) as (srv, *_):
        status, body, headers = get_static(srv, "/assets/app.js")
        assert status == 200
        assert body == b"console.log(1)"
        assert "javascript" in headers["Content-Type"]


def test_unknown_path_falls_back_to_index_html(tmp_path: Path, web_root: Path):
    with make_static_server(tmp_path, web_root) as (srv, *_):
        status, body, _ = get_static(srv, "/some/spa/route")
        assert status == 200
        assert body == b"<html>photosift</html>"


def test_api_paths_still_reach_the_app(tmp_path: Path, web_root: Path):
    with make_static_server(tmp_path, web_root) as (srv, *_):
        status, body, _ = get_static(srv, "/api/health")
        assert status == 200
        assert json.loads(body) == {"status": "ok"}


def test_path_traversal_is_blocked(tmp_path: Path, web_root: Path):
    secret = tmp_path / "secret.txt"
    secret.write_text("top secret", encoding="utf-8")
    with make_static_server(tmp_path, web_root) as (srv, *_):
        status, body, _ = get_static(srv, "/../secret.txt")
        # Either the SPA fallback (index.html) or a 404 — never the secret.
        assert b"top secret" not in body


def test_without_web_dir_api_only(tmp_path: Path):
    scan_store = ScanStore(tmp_path / "scan3.db")
    auth_store = AuthStore(tmp_path / "auth3.db")
    settings_store = SettingsStore(tmp_path / "settings3.db")
    app = App(
        scan_store=scan_store,
        auth_store=auth_store,
        settings_store=settings_store,
        scanner_factory=TinyScanner,
    )
    with AppServer(app, host="127.0.0.1", port=0) as srv:
        status, body, _ = get_static(srv, "/")
        assert status == 404
        assert json.loads(body) == {"error": "not found"}
    scan_store.close()
    auth_store.close()
    settings_store.close()


def test_handle_error_swallows_client_disconnects():
    """Browser preconnect/keep-alive resets must not spam the service log."""
    from spmanager.api.server import _RequestHandler

    handler = _RequestHandler.__new__(_RequestHandler)
    try:
        raise ConnectionResetError("reset by peer")
    except ConnectionResetError:
        handler.handle_error(None, ("127.0.0.1", 1234))  # must not raise or log

    try:
        raise BrokenPipeError("pipe gone")
    except BrokenPipeError:
        handler.handle_error(None, ("127.0.0.1", 1234))  # must not raise or log
