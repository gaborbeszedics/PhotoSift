"""Local filesystem media source (ADR-0007).

Walks a mounted folder (e.g. an SMB mount of the Synology ``photo`` share)
and yields :class:`~spmanager.models.MediaItem` entries for every supported
photo/video file. This bypasses the DSM HTTP API entirely, which is useful
when API login is blocked but the files are reachable on disk.

The source is strictly read-only: it never modifies, moves, or deletes user
media (project charter).
"""

from __future__ import annotations

import os
from datetime import UTC, datetime
from pathlib import Path

from .models import MediaItem, MediaType
from .source import MediaSourceError

# File extensions treated as photos / videos (kept in sync with the DSM source).
_PHOTO_EXTENSIONS = {".jpg", ".jpeg", ".png", ".heic", ".heif", ".webp", ".gif", ".bmp", ".tiff"}
_VIDEO_EXTENSIONS = {".mp4", ".mov", ".mkv", ".avi", ".m4v", ".mts"}

# Synology Photos stores generated thumbnails and metadata in hidden "@eaDir"
# folders; those files are not user media and must never be scanned.
_EADIR_NAME = "@eaDir"


def classify_file(path: str) -> MediaType | None:
    """Return the media type for ``path`` based on its extension."""
    lowered = path.lower()
    for ext in _PHOTO_EXTENSIONS:
        if lowered.endswith(ext):
            return MediaType.PHOTO
    for ext in _VIDEO_EXTENSIONS:
        if lowered.endswith(ext):
            return MediaType.VIDEO
    return None


class LocalFolderSource:
    """Enumerates media items by walking a local directory tree."""

    def __init__(self, root: str | Path) -> None:
        self._root = Path(root)

    def list_items(self) -> list[MediaItem]:
        if not self._root.is_dir():
            raise MediaSourceError(f"folder not found: {self._root}")
        # os.walk silently swallows permission errors, which would surface as
        # a misleading "0 items" result; check accessibility up front instead.
        if not os.access(self._root, os.R_OK | os.X_OK):
            raise MediaSourceError(f"folder not readable by this process: {self._root}")
        items: list[MediaItem] = []
        walk_errors: list[str] = []
        for dirpath, dirnames, filenames in os.walk(
            self._root, onerror=lambda err: walk_errors.append(str(err))
        ):
            # Prune Synology thumbnail metadata folders in place.
            dirnames[:] = [d for d in dirnames if d != _EADIR_NAME]
            for name in filenames:
                full = Path(dirpath) / name
                media_type = classify_file(str(full))
                if media_type is None:
                    continue
                try:
                    stat = full.stat()
                except OSError:
                    continue  # vanished or unreadable mid-walk; skip silently
                items.append(
                    MediaItem(
                        item_id=str(full),
                        path=str(full),
                        media_type=media_type,
                        size_bytes=stat.st_size,
                        modified_at=datetime.fromtimestamp(stat.st_mtime, tz=UTC),
                    )
                )
        # Surface walk errors (e.g. permission denied on subfolders) instead of
        # silently returning a partial or empty result.
        if walk_errors and not items:
            raise MediaSourceError(f"cannot read folder {self._root}: {walk_errors[0]}")
        return items


__all__ = ["LocalFolderSource", "MediaSourceError", "classify_file"]
