"""Synology Photos media source backed by the official DSM HTTP API (ADR-0007).

The source lists a shared folder through ``SYNO.FileStation.List`` — an
officially documented, stable DSM endpoint — instead of the undocumented
Photos-internal APIs. Synology Photos stores its library in the ``photo``
shared folder by default, so pointing the source at that folder covers the
whole library.

Response mapping is isolated in :func:`parse_filestation_response` so it can
be tested against recorded fixtures without a NAS.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from ..models import MediaItem, MediaType
from .client import DsmClient

# File extensions treated as photos / videos when the API omits type info.
_PHOTO_EXTENSIONS = {".jpg", ".jpeg", ".png", ".heic", ".heif", ".webp", ".gif", ".bmp", ".tiff"}
_VIDEO_EXTENSIONS = {".mp4", ".mov", ".mkv", ".avi", ".m4v", ".mts"}

#: FileStation returns at most this many entries per call.
_PAGE_SIZE = 1000


def _classify(path: str) -> MediaType | None:
    lowered = path.lower()
    for ext in _PHOTO_EXTENSIONS:
        if lowered.endswith(ext):
            return MediaType.PHOTO
    for ext in _VIDEO_EXTENSIONS:
        if lowered.endswith(ext):
            return MediaType.VIDEO
    return None


def normalize_folder_path(folder_id: str) -> str:
    """Normalize a user-entered folder to an absolute FileStation path.

    The default Synology Photos shared folder is ``photo`` (no "s"); the
    common ``photos`` spelling is accepted as an alias. Both map to
    ``/photo``; anything else is used as given, with a leading slash added
    when missing.
    """
    value = folder_id.strip()
    if value in ("photos", "photo"):
        return "/photo"
    if not value.startswith("/"):
        value = f"/{value}"
    return value


def parse_filestation_response(payload: dict[str, Any], folder_path: str) -> list[MediaItem]:
    """Map a FileStation ``files`` list onto MediaItems.

    FileStation entries carry ``path`` relative to the share root; full paths
    are built from ``folder_path``. Tolerates missing optional fields — the
    analysis pipeline treats unknowns neutrally.
    """
    files = payload.get("files") or []
    items: list[MediaItem] = []
    for entry in files:
        relative = entry.get("path")
        if not relative:
            continue
        full_path = f"{folder_path.rstrip('/')}/{relative.lstrip('/')}"
        media_type = _classify(full_path)
        if media_type is None:
            continue
        modified_raw = entry.get("mtime") or entry.get("modified_time")
        try:
            # FileStation may report mtime as int, float, or numeric string;
            # int("1699999999.5") would raise and silently fall back to "now".
            modified_at = datetime.fromtimestamp(int(float(modified_raw)), tz=UTC)
        except (TypeError, ValueError):
            modified_at = datetime.now(UTC)
        items.append(
            MediaItem(
                item_id=str(entry.get("id") or full_path),
                path=full_path,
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
    """Lists media from a shared folder via the official FileStation API."""

    def __init__(self, client: DsmClient, folder_id: str) -> None:
        self._client = client
        self._folder_path = normalize_folder_path(folder_id)

    def list_items(self) -> list[MediaItem]:
        self._client.login()
        items: list[MediaItem] = []
        start = 0
        while True:
            data = self._client.api_call(
                "SYNO.FileStation.List",
                version="2",
                method="list",
                folder_path=self._folder_path,
                additional='{"share_id":true}',
                offset=str(start),
                limit=str(_PAGE_SIZE),
            )
            items.extend(parse_filestation_response(data, self._folder_path))
            additional = data.get("additional") or {}
            next_offset = additional.get("offset")
            if isinstance(next_offset, int) and next_offset > start:
                start = next_offset
            elif len(data.get("files") or []) >= _PAGE_SIZE:
                # Some FileStation versions omit ``additional.offset``; stepping
                # by the page size keeps large libraries from being silently
                # truncated after the first page.
                start += _PAGE_SIZE
            else:
                break
        return items
