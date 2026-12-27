"""Tests for the local filesystem media source (ADR-0007)."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from spmanager.local_source import LocalFolderSource, classify_file
from spmanager.models import MediaType
from spmanager.source import MediaSourceError


def test_classify_file_extensions():
    assert classify_file("a/photo.JPG") is MediaType.PHOTO
    assert classify_file("b/clip.MOV") is MediaType.VIDEO
    assert classify_file("c/notes.txt") is None


def test_list_items_walks_tree(tmp_path: Path):
    (tmp_path / "sub").mkdir()
    (tmp_path / "a.jpg").write_bytes(b"x" * 10)
    (tmp_path / "sub" / "b.mp4").write_bytes(b"y" * 20)
    (tmp_path / "skip.txt").write_text("ignored")

    items = LocalFolderSource(tmp_path).list_items()
    by_name = {Path(item.path).name: item for item in items}
    assert set(by_name) == {"a.jpg", "b.mp4"}
    assert by_name["a.jpg"].media_type is MediaType.PHOTO
    assert by_name["a.jpg"].size_bytes == 10
    assert by_name["b.mp4"].media_type is MediaType.VIDEO
    assert by_name["b.mp4"].size_bytes == 20


def test_eadir_folders_are_skipped(tmp_path: Path):
    # Synology Photos stores generated thumbnails in @eaDir metadata folders;
    # they must never appear as scanned media items.
    (tmp_path / "a.jpg").write_bytes(b"x" * 10)
    eadir = tmp_path / "@eaDir"
    eadir.mkdir()
    (eadir / "SYNOPHOTO_THUMB_a.JPG").write_bytes(b"thumb")
    nested = tmp_path / "sub" / "@eaDir"
    nested.mkdir(parents=True)
    (nested / "SYNOPHOTO_THUMB_b.MP4").write_bytes(b"thumb")

    items = LocalFolderSource(tmp_path).list_items()
    assert [Path(item.path).name for item in items] == ["a.jpg"]


def test_missing_folder_raises():
    with pytest.raises(MediaSourceError, match="folder not found"):
        LocalFolderSource("/nonexistent/path/xyz").list_items()


@pytest.mark.skipif(
    not hasattr(os, "geteuid") or os.geteuid() == 0,
    reason="POSIX-only; root bypasses permission checks",
)
def test_unreadable_folder_raises_not_empty(tmp_path: Path):
    """A folder the process cannot read must raise, not silently return 0 items."""
    locked = tmp_path / "locked"
    locked.mkdir()
    (locked / "a.jpg").write_bytes(b"x")
    locked.chmod(0o000)
    try:
        with pytest.raises(MediaSourceError, match="not readable"):
            LocalFolderSource(locked).list_items()
    finally:
        locked.chmod(0o755)


def test_empty_folder_returns_no_items(tmp_path: Path):
    assert LocalFolderSource(tmp_path).list_items() == []
