"""Media source abstraction (ADR-0007).

v1 ships a single official-API-backed implementation. The protocol exists so
that alternative sources (e.g. filesystem traversal, planned future option)
can be added without touching the analysis pipeline.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from .models import MediaItem


@runtime_checkable
class MediaSource(Protocol):
    """Enumerates media items from a configured location."""

    def list_items(self) -> list[MediaItem]:
        """Return all currently visible media items.

        Implementations must be read-only: this package never modifies,
        moves, or deletes user media (project charter).
        """
        ...


class MediaSourceError(RuntimeError):
    """Raised when a media source cannot fulfill a request."""
