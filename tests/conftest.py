"""Shared test fixtures."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from spmanager.models import MediaItem, MediaType
from spmanager.source import MediaSource


class FakeMediaSource(MediaSource):
    """In-memory media source for tests (never touches a real NAS)."""

    def __init__(self, items: list[MediaItem] | None = None) -> None:
        self._items = list(items or [])

    def set_items(self, items: list[MediaItem]) -> None:
        self._items = list(items)

    def list_items(self) -> list[MediaItem]:
        return list(self._items)


@pytest.fixture
def media_source() -> FakeMediaSource:
    return FakeMediaSource()


@pytest.fixture
def store(tmp_path: Path):
    from spmanager.storage import ScanStore

    with ScanStore(tmp_path / "scan.db") as s:
        yield s


def make_item(
    item_id: str = "item-1",
    *,
    media_type: MediaType = MediaType.PHOTO,
    size_bytes: int = 1024,
    modified_at: datetime | None = None,
    width: int | None = 4000,
    height: int | None = 3000,
    duration_seconds: float | None = None,
) -> MediaItem:
    ext = "jpg" if media_type is MediaType.PHOTO else "mp4"
    return MediaItem(
        item_id=item_id,
        path=f"/photos/{item_id}.{ext}",
        media_type=media_type,
        size_bytes=size_bytes,
        modified_at=modified_at or datetime(2026, 1, 1, tzinfo=UTC),
        width=width,
        height=height,
        duration_seconds=duration_seconds,
    )
