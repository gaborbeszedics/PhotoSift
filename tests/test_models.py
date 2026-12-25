"""Tests for core domain models."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from spmanager.models import CheckResult, Fingerprint, MediaItem, MediaType


def test_media_item_is_frozen():
    item = MediaItem(
        item_id="a",
        path="/p/a.jpg",
        media_type=MediaType.PHOTO,
        size_bytes=1,
        modified_at=datetime.now(UTC),
    )
    with pytest.raises(AttributeError):
        item.path = "/other"  # type: ignore[misc]


def test_media_item_equality():
    ts = datetime(2026, 1, 1, tzinfo=UTC)
    a = MediaItem("x", "/p/x.jpg", MediaType.PHOTO, 10, ts)
    b = MediaItem("x", "/p/x.jpg", MediaType.PHOTO, 10, ts)
    assert a == b


def test_fingerprint_as_tuple_roundtrip():
    ts = datetime(2026, 5, 1, 12, 0, tzinfo=UTC)
    fp = Fingerprint("/p/x.jpg", 42, ts)
    path, size, mtime = fp.as_tuple()
    assert (path, size) == ("/p/x.jpg", 42)
    assert mtime == ts.timestamp()


def test_check_result_rejects_out_of_range_score():
    with pytest.raises(ValueError, match="score must be within"):
        CheckResult("c", passed=True, score=1.5)
    with pytest.raises(ValueError, match="score must be within"):
        CheckResult("c", passed=True, score=-0.1)


def test_check_result_accepts_boundary_scores():
    assert CheckResult("c", True, 0.0).score == 0.0
    assert CheckResult("c", True, 1.0).score == 1.0
