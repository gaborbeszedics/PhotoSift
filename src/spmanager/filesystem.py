"""Filesystem helpers for destructive operations and folder browsing.

Write-access checks matter because the service runs as a dedicated low-privilege
user (``sc-photosift`` on Synology). Compression and deletion only succeed when
that user has write permission on the target folder; the UI and docs must make
this explicit so users grant the right permissions before using those features.

All functions raise :class:`FilesystemError` with an HTTP-friendly status code so
the API layer can map failures to responses without leaking tracebacks.
"""

from __future__ import annotations

import os
import tempfile
from dataclasses import dataclass
from pathlib import Path

#: Synology / system housekeeping folders never offered in the folder picker.
_HOUSEKEEPING = frozenset({"@eaDir", "#recycle", "@tmp", "#snapshot", "@eadir"})


class FilesystemError(Exception):
    """Base error carrying an HTTP-friendly status code and message."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


def ensure_writable(dir_path: Path) -> None:
    """Raise :class:`FilesystemError` (403/404) if ``dir_path`` is not writable.

    Write access is probed by creating and removing a temporary file, which
    reflects the real permissions of the service user — more reliable than
    ``os.access`` on network/SMB mounts where access bits can be misleading.
    """
    if not dir_path.is_dir():
        raise FilesystemError(404, f"directory does not exist: {dir_path}")
    try:
        with tempfile.NamedTemporaryFile(
            dir=str(dir_path), prefix=".photosift-write-test-", delete=True
        ):
            pass
    except OSError as exc:
        reason = exc.strerror or str(exc)
        raise FilesystemError(
            403,
            f"the service user has no write permission on {dir_path} ({reason}). "
            "Grant write access to this folder for the PhotoSift service account.",
        ) from exc


@dataclass(frozen=True)
class DirEntry:
    """One selectable subdirectory in the folder picker."""

    name: str
    path: str


@dataclass(frozen=True)
class BrowseResult:
    """A directory listing: current path, its parent (for breadcrumbs), children."""

    path: str
    parent: str | None
    dirs: list[DirEntry]


def browse_dir(path_str: str, *, skip_hidden: bool = True) -> BrowseResult:
    """List readable subdirectories of ``path_str`` for the visual folder picker.

    Only directories the service user can read and traverse are returned; hidden
    entries (dotfiles) and Synology housekeeping folders are skipped. Raises
    :class:`FilesystemError` (403/404/422) when the path is missing, unreadable,
    or not a directory.
    """
    target = Path(path_str)
    if not target.exists():
        raise FilesystemError(404, f"path does not exist: {path_str}")
    if not target.is_dir():
        raise FilesystemError(422, f"not a directory: {path_str}")
    try:
        entries = list(target.iterdir())
    except OSError as exc:
        reason = exc.strerror or str(exc)
        raise FilesystemError(403, f"cannot read directory {path_str} ({reason})") from exc

    dirs: list[DirEntry] = []
    for entry in entries:
        name = entry.name
        if skip_hidden and (name.startswith(".") or name in _HOUSEKEEPING):
            continue
        try:
            if not entry.is_dir():
                continue
            if not os.access(entry, os.R_OK | os.X_OK):
                continue
        except OSError:
            continue
        dirs.append(DirEntry(name=name, path=str(entry)))
    dirs.sort(key=lambda d: d.name.lower())

    resolved = str(target)
    parent = str(target.parent) if resolved != str(target.parent) else None
    return BrowseResult(path=resolved, parent=parent, dirs=dirs)
