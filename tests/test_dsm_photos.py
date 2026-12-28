"""Tests for the Synology Photos source and response mapping."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from spmanager.dsm.client import DsmClient, DsmCredentials
from spmanager.dsm.photos import (
    SynologyPhotosSource,
    normalize_folder_path,
    parse_filestation_response,
)
from spmanager.models import MediaType
from spmanager.source import MediaSource
from tests.test_dsm_client import LOGIN_OK, FakeTransport


def test_source_satisfies_protocol():
    creds = DsmCredentials(host="nas.example", account="u", password="p")
    client = DsmClient(creds, transport=FakeTransport({}))
    assert isinstance(SynologyPhotosSource(client, "1"), MediaSource)


@pytest.mark.parametrize(
    "folder_id,expected",
    [
        ("photos", "/photo"),
        ("photo", "/photo"),
        ("  photos  ", "/photo"),
        ("/photo", "/photo"),
        ("media", "/media"),
        ("/media/2024", "/media/2024"),
    ],
)
def test_normalize_folder_path(folder_id, expected):
    assert normalize_folder_path(folder_id) == expected


def test_parse_maps_photo_entry():
    payload = {
        "files": [
            {
                "id": 101,
                "path": "album/IMG_0001.JPG",
                "size": 2048576,
                "mtime": 1735689600,
                "width": 4032,
                "height": 3024,
            }
        ]
    }
    items = parse_filestation_response(payload, "/photo")
    assert len(items) == 1
    item = items[0]
    assert item.item_id == "101"
    assert item.path == "/photo/album/IMG_0001.JPG"
    assert item.media_type is MediaType.PHOTO
    assert item.size_bytes == 2048576
    assert item.modified_at == datetime.fromtimestamp(1735689600, tz=UTC)
    assert (item.width, item.height) == (4032, 3024)


def test_parse_maps_video_entry():
    payload = {
        "files": [
            {
                "id": 202,
                "path": "album/clip.MP4",
                "size": 10_000_000,
                "mtime": 1735689600,
                "duration": 12.5,
            }
        ]
    }
    items = parse_filestation_response(payload, "/photo")
    assert items[0].media_type is MediaType.VIDEO
    assert items[0].duration_seconds == 12.5


def test_parse_skips_unknown_and_missing_path():
    payload = {
        "files": [
            {"id": 1, "path": "album/readme.txt", "size": 10},
            {"id": 2, "size": 10},
            {"id": 3, "path": "album/ok.png", "size": 10, "mtime": 1735689600},
        ]
    }
    items = parse_filestation_response(payload, "/photo")
    assert [i.item_id for i in items] == ["3"]


def test_parse_handles_empty_and_missing_files():
    assert parse_filestation_response({}, "/photo") == []
    assert parse_filestation_response({"files": []}, "/photo") == []


def test_parse_invalid_timestamp_falls_back_to_now():
    payload = {"files": [{"id": 1, "path": "a.jpg", "size": 5, "mtime": "not-a-number"}]}
    items = parse_filestation_response(payload, "/p")
    assert items[0].modified_at.tzinfo is not None


def test_parse_item_id_falls_back_to_full_path():
    payload = {"files": [{"path": "a.jpg", "size": 5, "mtime": 1735689600}]}
    items = parse_filestation_response(payload, "/photo")
    assert items[0].item_id == "/photo/a.jpg"


def test_source_list_items_logs_in_and_calls_filestation():
    responses = dict(LOGIN_OK)
    responses[("SYNO.FileStation.List", "list")] = {
        "success": True,
        "data": {
            "files": [{"id": 1, "path": "a.jpg", "size": 5, "mtime": 1735689600}],
            "additional": {},
        },
    }
    client = DsmClient(
        DsmCredentials(host="nas.example", account="u", password="p"),
        transport=FakeTransport(responses),
    )
    source = SynologyPhotosSource(client, "photos")
    items = source.list_items()
    assert len(items) == 1
    assert items[0].item_id == "1"
    assert items[0].path == "/photo/a.jpg"
    # login happened first, then the FileStation call with the normalized path.
    apis = [params.get("api") for _, params in client.transport.calls]  # noqa: SLF001
    assert apis == ["SYNO.API.Auth", "SYNO.FileStation.List"]
    list_params = client.transport.calls[-1][1]  # noqa: SLF001
    assert list_params["folder_path"] == "/photo"


def test_source_paginates_until_no_more_offset():
    responses = dict(LOGIN_OK)
    pages = [
        {
            "success": True,
            "data": {
                "files": [{"id": 1, "path": "a.jpg", "size": 5, "mtime": 1735689600}],
                "additional": {"offset": 1},
            },
        },
        {
            "success": True,
            "data": {
                "files": [{"id": 2, "path": "b.jpg", "size": 5, "mtime": 1735689600}],
                "additional": {},
            },
        },
    ]

    class PagedTransport(FakeTransport):
        def __init__(self) -> None:
            super().__init__(responses)
            self._list_calls = 0

        def get_json(self, url, params):  # noqa: ANN001, ARG002
            self.calls.append((url, params))
            key = (params.get("api", ""), params.get("method", ""))
            if key == ("SYNO.FileStation.List", "list"):
                page = pages[self._list_calls]
                self._list_calls += 1
                return page
            return super().get_json(url, params)

    client = DsmClient(
        DsmCredentials(host="nas.example", account="u", password="p"),
        transport=PagedTransport(),
    )
    items = SynologyPhotosSource(client, "photos").list_items()
    assert [i.item_id for i in items] == ["1", "2"]


def test_parse_float_mtime_string_does_not_fall_back_to_now():
    # FileStation may report mtime as a numeric string with a fractional part;
    # int("...") would raise and silently stamp the item with "now".
    payload = {"files": [{"id": 1, "path": "a.jpg", "size": 5, "mtime": "1735689600.75"}]}
    items = parse_filestation_response(payload, "/photo")
    assert items[0].modified_at == datetime.fromtimestamp(1735689600, tz=UTC)


def test_source_paginates_without_additional_offset():
    # Some FileStation versions omit additional.offset; a full page must still
    # advance by the page size instead of truncating the library at 1000 items.
    from spmanager.dsm.photos import _PAGE_SIZE

    full_page = {
        "success": True,
        "data": {
            "files": [
                {"id": i, "path": f"f{i}.jpg", "size": 5, "mtime": 1735689600}
                for i in range(_PAGE_SIZE)
            ],
            "additional": {},
        },
    }
    last_page = {
        "success": True,
        "data": {
            "files": [{"id": _PAGE_SIZE, "path": "last.jpg", "size": 5, "mtime": 1735689600}],
            "additional": {},
        },
    }

    responses = dict(LOGIN_OK)

    class PagedTransport(FakeTransport):
        def __init__(self) -> None:
            super().__init__(responses)
            self._list_calls = 0

        def get_json(self, url, params):  # noqa: ANN001, ARG002
            self.calls.append((url, params))
            key = (params.get("api", ""), params.get("method", ""))
            if key == ("SYNO.FileStation.List", "list"):
                page = full_page if self._list_calls == 0 else last_page
                self._list_calls += 1
                return page
            return super().get_json(url, params)

    client = DsmClient(
        DsmCredentials(host="nas.example", account="u", password="p"),
        transport=PagedTransport(),
    )
    items = SynologyPhotosSource(client, "photos").list_items()
    assert len(items) == _PAGE_SIZE + 1
    offsets = [
        params.get("offset")
        for url, params in client.transport.calls  # noqa: SLF001
        if params.get("api") == "SYNO.FileStation.List"
    ]
    assert offsets == ["0", str(_PAGE_SIZE)]


@pytest.mark.parametrize(
    "path,expected",
    [
        ("/a/b.HEIC", MediaType.PHOTO),
        ("/a/b.MOV", MediaType.VIDEO),
        ("/a/b.mkv", MediaType.VIDEO),
        ("/a/b.webp", MediaType.PHOTO),
    ],
)
def test_classification_by_extension(path, expected):
    payload = {"files": [{"id": 1, "path": path.lstrip("/"), "size": 1, "mtime": 1735689600}]}
    assert parse_filestation_response(payload, "/")[0].media_type is expected
