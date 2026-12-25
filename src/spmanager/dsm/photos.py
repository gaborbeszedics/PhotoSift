"""Synology Photos media source backed by the official DSM HTTP API (ADR-0007).

Endpoint mapping is isolated in :func:`parse_browse_response` so it can be
tested against recorded fixtures without a NAS.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from ..models import MediaItem, MediaType
from .client import DsmClient

# File extensions treated as photos / videos when the API omits type info.
_PHOTO_EXTENSIONS = {".jpg", ".jpeg", ".png", ".heic", ".heif", ".webp", ".gif", ".bmp", ".tiff"}
_VIDEO_EXTENSIONS = {".mp4", ".mov", ".mkv", ".avi", ".m4v", ".mts"}


def _classify(path: str) -> MediaType | None:
    lowered = path.lower()
    for ext in _PHOTO_EXTENSIONS:
        if lowered.endswith(ext):
            return MediaType.PHOTO
    for ext in _VIDEO_EXTENSIONS:
        if lowered.endswith(ext):
            return MediaType.VIDEO
    return None


def parse_browse_response(payload: dict[str, Any]) -> list[MediaItem]:
    """Map a ``SYNO.FotoStation.Browse``-style response onto MediaItems.

    Tolerates missing optional fields (duration, dimensions) — the analysis
    pipeline treats unknowns neutrally.
    """
    files = payload.get("files") or []
    items: list[MediaItem] = []
    for entry in files:
        path = entry.get("path")
        if not path:
            continue
        media_type = _classify(path)
        if media_type is None:
            continue
        modified_raw = entry.get("modified_time") or entry.get("mtime")
        try:
            modified_at = datetime.fromtimestamp(int(modified_raw), tz=UTC)
        except (TypeError, ValueError):
            modified_at = datetime.now(UTC)
        items.append(
            MediaItem(
                item_id=str(entry.get("id") or entry.get("file_id") or path),
                path=path,
                media_type=media_type,
                size_bytes=int(entry.get("size", 0)),
                modified_at=modified_at,
                width=entry.get("width"),
                height=entry.get("height"),
                duration_seconds=entry.get("duration"),
            )
        )
    return items


class SynologyPhotosSource:
    """Lists media from a Synology Photos album/folder via the DSM API."""

    def __init__(self, client: DsmClient, folder_id: str) -> None:
        self._client = client
        self._folder_id = folder_id

    def list_items(self) -> list[MediaItem]:
        data = self._client.api_call(
            "SYNO.FotoStation.Browse",
            version="1",
            method="list",
            album_id=self._folder_id,
        )
        return parse_browse_response(data)
