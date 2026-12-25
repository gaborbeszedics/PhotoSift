"""Tests for the Synology Photos source and response mapping."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from spmanager.dsm.client import DsmClient, DsmCredentials
from spmanager.dsm.photos import SynologyPhotosSource, parse_browse_response
from spmanager.models import MediaType
from spmanager.source import MediaSource
from tests.test_dsm_client import LOGIN_OK, FakeTransport


def test_source_satisfies_protocol():
    creds = DsmCredentials(host="nas.example", account="u", password="p")
    client = DsmClient(creds, transport=FakeTransport({}))
    assert isinstance(SynologyPhotosSource(client, "1"), MediaSource)


def test_parse_maps_photo_entry():
    payload = {
        "files": [
            {
                "id": 101,
                "path": "/photo/album/IMG_0001.JPG",
                "size": 2048576,
                "modified_time": 1735689600,
                "width": 4032,
                "height": 3024,
            }
        ]
    }
    items = parse_browse_response(payload)
    assert len(items) == 1
    item = items[0]
    assert item.item_id == "101"
    assert item.media_type is MediaType.PHOTO
    assert item.size_bytes == 2048576
    assert item.modified_at == datetime.fromtimestamp(1735689600, tz=UTC)
    assert (item.width, item.height) == (4032, 3024)


def test_parse_maps_video_entry():
    payload = {
        "files": [
            {
                "id": 202,
                "path": "/photo/album/clip.MP4",
                "size": 10_000_000,
                "mtime": 1735689600,
                "duration": 12.5,
            }
        ]
    }
    items = parse_browse_response(payload)
    assert items[0].media_type is MediaType.VIDEO
    assert items[0].duration_seconds == 12.5


def test_parse_skips_unknown_and_missing_path():
    payload = {
        "files": [
            {"id": 1, "path": "/photo/album/readme.txt", "size": 10},
            {"id": 2, "size": 10},
            {"id": 3, "path": "/photo/album/ok.png", "size": 10, "modified_time": 1735689600},
        ]
    }
    items = parse_browse_response(payload)
    assert [i.item_id for i in items] == ["3"]


def test_parse_handles_empty_and_missing_files():
    assert parse_browse_response({}) == []
    assert parse_browse_response({"files": []}) == []


def test_parse_invalid_timestamp_falls_back_to_now():
    payload = {"files": [{"id": 1, "path": "/p/a.jpg", "size": 5, "modified_time": "not-a-number"}]}
    items = parse_browse_response(payload)
    assert items[0].modified_at.tzinfo is not None


def test_source_list_items_calls_api():
    responses = dict(LOGIN_OK)
    responses[("SYNO.FotoStation.Browse", "list")] = {
        "success": True,
        "data": {"files": [{"id": 1, "path": "/p/a.jpg", "size": 5, "modified_time": 1735689600}]},
    }
    client = DsmClient(
        DsmCredentials(host="nas.example", account="u", password="p"),
        transport=FakeTransport(responses),
    )
    client.login()
    source = SynologyPhotosSource(client, "42")
    items = source.list_items()
    assert len(items) == 1
    assert items[0].item_id == "1"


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
    payload = {"files": [{"id": 1, "path": path, "size": 1, "modified_time": 1735689600}]}
    assert parse_browse_response(payload)[0].media_type is expected
