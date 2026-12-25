"""ThreadingHTTPServer adapter (ADR-0012): the only I/O boundary of the API.

Translates socket requests into :class:`~spmanager.api.http.Request` objects,
delegates to :meth:`App.handle`, and writes responses back — including
streaming Server-Sent Event bodies.
"""

from __future__ import annotations

import logging
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import ClassVar
from urllib.parse import urlsplit

from .app import App
from .http import Request, Response

logger = logging.getLogger(__name__)


class _RequestHandler(BaseHTTPRequestHandler):
    """Per-connection handler bound to one :class:`App` instance."""

    app: ClassVar[App]

    def do_GET(self) -> None:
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


class AppServer:
    """Owns the HTTP server lifecycle; ``serve_forever`` runs in a thread."""

    def __init__(self, app: App, host: str = "127.0.0.1", port: int = 0) -> None:
        handler_class = type("BoundRequestHandler", (_RequestHandler,), {"app": app})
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
