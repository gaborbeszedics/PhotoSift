"""Minimal path router with ``{param}`` support (ADR-0012)."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import unquote

from .http import Request, Response

Handler = Callable[[Request, dict[str, str]], Response]


@dataclass(frozen=True)
class Route:
    method: str
    pattern: str
    handler: Handler
    regex: re.Pattern[str]


def compile_pattern(pattern: str) -> re.Pattern[str]:
    """Turn ``/api/items/{item_id}`` into a regex with named groups."""
    return re.compile("^" + re.sub(r"\{(\w+)\}", r"(?P<\1>[^/]+)", pattern) + "$")


class Router:
    """Registers method+pattern routes and resolves incoming requests."""

    def __init__(self) -> None:
        self._routes: list[Route] = []

    def add(self, method: str, pattern: str, handler: Handler) -> None:
        self._routes.append(Route(method.upper(), pattern, handler, compile_pattern(pattern)))

    def resolve(self, method: str, path: str) -> tuple[Handler, dict[str, str]] | None:
        """Return ``(handler, path_params)`` or ``None`` when nothing matches.

        Path parameters are URL-decoded so ids containing reserved characters
        (e.g. absolute paths encoded as ``%2Fvolume2%2Fphoto%2Fa.jpg``) arrive
        at handlers in their original form.
        """
        wanted = method.upper()
        for route in self._routes:
            match = route.regex.match(path)
            if match is not None and route.method == wanted:
                return route.handler, {k: unquote(v) for k, v in match.groupdict().items()}
        return None

    def path_exists(self, path: str) -> bool:
        """True when any route matches the path (used to answer 405 vs 404)."""
        return any(route.regex.match(path) is not None for route in self._routes)
