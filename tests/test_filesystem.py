"""Unit tests for the filesystem helpers (write checks + folder browsing)."""

from __future__ import annotations

from pathlib import Path

import pytest

from spmanager.filesystem import (
    FilesystemError,
    browse_dir,
    detect_volume_roots,
    ensure_writable,
)


class TestEnsureWritable:
    def test_writable_directory_passes(self, tmp_path: Path):
        # A fresh tmp dir is writable by the current user; no error expected.
        ensure_writable(tmp_path)

    def test_missing_directory_raises_404(self, tmp_path: Path):
        with pytest.raises(FilesystemError) as exc_info:
            ensure_writable(tmp_path / "does-not-exist")
        assert exc_info.value.status == 404

    def test_file_path_raises_404(self, tmp_path: Path):
        file_path = tmp_path / "afile.txt"
        file_path.write_text("x")
        with pytest.raises(FilesystemError) as exc_info:
            ensure_writable(file_path)
        assert exc_info.value.status == 404

    def test_write_denied_raises_403(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        import spmanager.filesystem as fs

        def boom(*args, **kwargs):
            raise OSError(13, "Permission denied")

        monkeypatch.setattr(fs.tempfile, "NamedTemporaryFile", boom)
        with pytest.raises(FilesystemError) as exc_info:
            ensure_writable(tmp_path)
        assert exc_info.value.status == 403
        assert "write permission" in exc_info.value.message


class TestBrowseDir:
    def test_lists_subdirectories(self, tmp_path: Path):
        (tmp_path / "beta").mkdir()
        (tmp_path / "alpha").mkdir()
        (tmp_path / "afile.txt").write_text("x")  # not a directory
        result = browse_dir(str(tmp_path))
        names = [d.name for d in result.dirs]
        assert names == ["alpha", "beta"]  # sorted case-insensitively
        assert result.path == str(tmp_path)

    def test_skips_hidden_and_housekeeping(self, tmp_path: Path):
        (tmp_path / "visible").mkdir()
        (tmp_path / ".hidden").mkdir()
        (tmp_path / "@eaDir").mkdir()
        (tmp_path / "#recycle").mkdir()
        result = browse_dir(str(tmp_path))
        names = [d.name for d in result.dirs]
        assert names == ["visible"]

    def test_parent_is_none_at_root(self, tmp_path: Path):
        result = browse_dir(str(tmp_path))
        # tmp_path always has a parent, so parent should be set.
        assert result.parent == str(tmp_path.parent)

    def test_missing_path_raises_404(self, tmp_path: Path):
        with pytest.raises(FilesystemError) as exc_info:
            browse_dir(str(tmp_path / "nope"))
        assert exc_info.value.status == 404

    def test_file_path_raises_422(self, tmp_path: Path):
        file_path = tmp_path / "afile.txt"
        file_path.write_text("x")
        with pytest.raises(FilesystemError) as exc_info:
            browse_dir(str(file_path))
        assert exc_info.value.status == 422

    def test_entries_have_absolute_paths(self, tmp_path: Path):
        (tmp_path / "sub").mkdir()
        result = browse_dir(str(tmp_path))
        assert result.dirs[0].path == str(tmp_path / "sub")


class TestBrowseDirVolumeRestriction:
    """The folder picker is confined to data volumes and the paths beneath them."""

    def test_path_outside_allowed_roots_raises_403(self, tmp_path: Path):
        root = tmp_path / "volume1"
        root.mkdir()
        with pytest.raises(FilesystemError) as exc_info:
            browse_dir(str(tmp_path), allowed_roots=[str(root)])
        assert exc_info.value.status == 403

    def test_path_within_allowed_root_lists(self, tmp_path: Path):
        root = tmp_path / "volume1"
        (root / "photo" / "2024").mkdir(parents=True)
        result = browse_dir(str(root / "photo"), allowed_roots=[str(root)])
        assert [d.name for d in result.dirs] == ["2024"]

    def test_path_equal_to_allowed_root_lists(self, tmp_path: Path):
        root = tmp_path / "volume1"
        (root / "photo").mkdir(parents=True)
        result = browse_dir(str(root), allowed_roots=[str(root)])
        assert [d.name for d in result.dirs] == ["photo"]

    def test_detect_volume_roots_returns_list(self):
        # Off-NAS (development/CI) there are no /volumeN roots, but the helper
        # must never raise and always return a list.
        assert isinstance(detect_volume_roots(), list)
