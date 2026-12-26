"""ThreadingHTTPServer adapter (ADR-0012): the only I/O boundary of the API.

Translates socket requests into :class:`~spmanager.api.http.Request` objects,
delegates to :meth:`App.handle`, and writes responses back — including
streaming Server-Sent Event bodies. When a ``web_dir`` is configured, non-
``/api`` GET requests are served from that directory (single-page-app style:
unknown paths fall back to ``index.html``).
"""

from __future__ import annotations

import logging
import mimetypes
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, ClassVar
from urllib.parse import unquote, urlsplit

from .app import App
from .http import Request, Response

logger = logging.getLogger(__name__)

#: Content types for the built web UI; mimetypes covers most of them, these
#: entries pin the ones that matter (and vary across Python versions).
_EXTRA_TYPES = {
    ".js": "text/javascript",
    ".css": "text/css",
    ".html": "text/html",
    ".json": "application/json",
    ".svg": "image/svg+xml",
    ".map": "application/json",
}


def _content_type(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix in _EXTRA_TYPES:
        return _EXTRA_TYPES[suffix]
    guessed, _ = mimetypes.guess_type(path.name)
    return guessed or "application/octet-stream"


class StaticFiles:
    """Serves a built SPA directory with path-traversal protection."""

    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    def resolve(self, url_path: str) -> bytes | None:
        """Return file bytes for ``url_path``, or None when not servable.

        Unknown paths fall back to ``index.html`` (SPA client-side routing);
        returns None only when the fallback itself is missing.
        """
        relative = unquote(urlsplit(url_path).path).lstrip("/")
        candidate = (self._root / relative).resolve() if relative else self._root
        if not candidate.is_file():
            candidate = self._root / "index.html"
        try:
            candidate.relative_to(self._root)
        except ValueError:
            # Path traversal attempt — never serve outside the web root.
            return None
        if not candidate.is_file():
            return None
        return candidate.read_bytes()

    def content_type(self, url_path: str) -> str:
        relative = unquote(urlsplit(url_path).path).lstrip("/")
        candidate = (self._root / relative).resolve() if relative else self._root
        if not candidate.is_file():
            candidate = self._root / "index.html"
        return _content_type(candidate)


class _RequestHandler(BaseHTTPRequestHandler):
    """Per-connection handler bound to one :class:`App` instance."""

    app: ClassVar[App]
    static: ClassVar[StaticFiles | None] = None

    def do_GET(self) -> None:
        parsed_path = urlsplit(self.path).path
        if not parsed_path.startswith("/api/") and self.static is not None:
            body = self.static.resolve(self.path)
            if body is not None:
                self.send_response(200)
                self.send_header("Content-Type", self.static.content_type(self.path))
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
        self._dispatch("GET")

    def do_POST(self) -> None:
        self._dispatch("POST")

    def do_PUT(self) -> None:
        self._dispatch("PUT")

    def do_DELETE(self) -> None:
        self._dispatch("DELETE")

    def _dispatch(self, method: str) -> None:
        parsed = urlsplit(self.path)
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = 0
        body = self.rfile.read(length) if length > 0 else b""
        headers = {key: value for key, value in self.headers.items()}
        request = Request.create(method, parsed.path, parsed.query, headers, body)
        response = self.app.handle(request)
        self._write(response)

    def _write(self, response: Response) -> None:
        self.send_response(response.status)
        for key, value in response.headers.items():
            self.send_header(key, value)
        if response.stream is not None:
            # SSE over HTTP/1.0 semantics: stream chunks until the generator
            # ends, then close the connection (EventSource handles this fine).
            self.end_headers()
            try:
                for chunk in response.stream:
                    self.wfile.write(chunk)
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, OSError):
                logger.debug("SSE client disconnected")
            return
        self.send_header("Content-Length", str(len(response.body)))
        self.end_headers()
        self.wfile.write(response.body)

    def log_message(self, format: str, *args: object) -> None:
        logger.debug("%s - %s", self.address_string(), format % args)

    def handle_error(self, request: Any, client_address: Any) -> None:  # noqa: ARG002
        """Swallow client disconnect noise; browsers routinely reset idle
        sockets (preconnect/keep-alive), which would otherwise spam the log
        with full tracebacks on every shutdown or navigation."""
        exc = sys.exc_info()[1]
        if isinstance(exc, (ConnectionResetError, BrokenPipeError)):
            logger.debug("client %s disconnected before responding", client_address)
            return
        # socketserver.BaseRequestHandler.handle_error exists at runtime but is
        # not exposed through the http.server stubs.
        super().handle_error(request, client_address)  # type: ignore[misc]


class AppServer:
    """Owns the HTTP server lifecycle; ``serve_forever`` runs in a thread."""

    def __init__(
        self, app: App, host: str = "127.0.0.1", port: int = 0, web_dir: Path | None = None
    ) -> None:
        static = StaticFiles(web_dir) if web_dir is not None else None
        handler_class = type(
            "BoundRequestHandler", (_RequestHandler,), {"app": app, "static": static}
        )
        self._server = ThreadingHTTPServer((host, port), handler_class)
        self._thread: threading.Thread | None = None

    @property
    def port(self) -> int:
        return int(self._server.server_address[1])

    def start(self) -> None:
        if self._thread is not None:
            return
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._server.shutdown()
        self._server.server_close()
        if self._thread is not None:
            self._thread.join(timeout=5)
            self._thread = None

    def __enter__(self) -> AppServer:
        self.start()
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.stop()
