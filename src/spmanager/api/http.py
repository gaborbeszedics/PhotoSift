"""Request/response primitives for the stdlib API layer (ADR-0012).

Kept framework-free so endpoint logic is unit-testable without sockets.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import parse_qs


class ApiError(Exception):
    """Raised by handlers to produce a JSON error response."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


@dataclass(frozen=True)
class Request:
    """One inbound HTTP request, normalized for handler consumption."""

    method: str
    path: str
    query: dict[str, str]
    headers: dict[str, str]
    body: bytes

    @classmethod
    def create(
        cls,
        method: str,
        path: str,
        query_string: str = "",
        headers: dict[str, str] | None = None,
        body: bytes = b"",
    ) -> Request:
        flat_query = {key: values[0] for key, values in parse_qs(query_string).items()}
        return cls(
            method=method.upper(),
            path=path,
            query=flat_query,
            headers={key.lower(): value for key, value in (headers or {}).items()},
            body=body,
        )

    def json(self) -> Any:
        """Parse the body as JSON; raises :class:`ApiError` (400) on bad input."""
        if not self.body:
            raise ApiError(400, "request body is required")
        try:
            return json.loads(self.body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ApiError(400, f"invalid JSON body: {exc}") from exc

    def bearer_token(self) -> str | None:
        """Extract the token from an ``Authorization: Bearer <token>`` header."""
        auth = self.headers.get("authorization", "")
        if auth.lower().startswith("bearer "):
            return auth[7:].strip() or None
        return None


@dataclass
class Response:
    """One outbound HTTP response.

    ``stream`` is used for Server-Sent Events: when set, the server writes the
    iterator's chunks and closes the connection instead of sending a body.
    """

    status: int = 200
    body: bytes = b""
    headers: dict[str, str] = field(
        default_factory=lambda: {"Content-Type": "application/json; charset=utf-8"}
    )
    stream: Iterator[bytes] | None = None

    @classmethod
    def json(cls, payload: Any, status: int = 200) -> Response:
        return cls(status=status, body=json.dumps(payload).encode("utf-8"))

    @classmethod
    def text(
        cls,
        text: str,
        *,
        status: int = 200,
        content_type: str = "text/plain; charset=utf-8",
        extra_headers: dict[str, str] | None = None,
    ) -> Response:
        headers = {"Content-Type": content_type}
        if extra_headers:
            headers.update(extra_headers)
        return cls(status=status, body=text.encode("utf-8"), headers=headers)

    @classmethod
    def sse(cls, events: Iterator[bytes]) -> Response:
        return cls(
            body=b"",
            headers={
                "Content-Type": "text/event-stream",
                "Cache-Control": "no-cache",
            },
            stream=events,
        )

    @classmethod
    def bytes(
        cls,
        data: bytes,
        *,
        content_type: str,
        status: int = 200,
        extra_headers: dict[str, str] | None = None,
    ) -> Response:
        """Raw binary response (thumbnails, exports)."""
        headers = {"Content-Type": content_type}
        if extra_headers:
            headers.update(extra_headers)
        return cls(status=status, body=data, headers=headers)
