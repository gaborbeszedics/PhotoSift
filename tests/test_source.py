"""Tests for the media source protocol."""

from __future__ import annotations

from spmanager.source import MediaSource, MediaSourceError
from tests.conftest import FakeMediaSource, make_item


def test_fake_source_satisfies_protocol():
    assert isinstance(FakeMediaSource(), MediaSource)


def test_list_items_returns_copy(media_source):
    media_source.set_items([make_item("a")])
    items = media_source.list_items()
    items.append(make_item("b"))
    assert len(media_source.list_items()) == 1


def test_set_items_replaces_content(media_source):
    media_source.set_items([make_item("a")])
    media_source.set_items([make_item("b"), make_item("c")])
    assert {i.item_id for i in media_source.list_items()} == {"b", "c"}


def test_media_source_error_is_runtime_error():
    assert issubclass(MediaSourceError, RuntimeError)
