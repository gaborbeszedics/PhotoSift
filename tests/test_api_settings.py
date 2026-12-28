"""Tests for the key-value settings store."""

from __future__ import annotations

from pathlib import Path

import pytest

from spmanager.api.settings import SettingsStore, parse_bool


@pytest.fixture
def settings(tmp_path: Path):
    store = SettingsStore(tmp_path / "settings.db")
    yield store
    store.close()


def test_get_missing_returns_default(settings):
    assert settings.get("vision", {"a": 1}) == {"a": 1}
    assert settings.get("nope") is None


def test_set_and_get_roundtrip(settings):
    settings.set("vision", {"base_url": "http://x/v1", "model": "m"})
    assert settings.get("vision") == {"base_url": "http://x/v1", "model": "m"}


def test_set_overwrites(settings):
    settings.set("scoring", {"keep_threshold": 0.6})
    settings.set("scoring", {"keep_threshold": 0.7})
    assert settings.get("scoring") == {"keep_threshold": 0.7}


def test_all_returns_every_section(settings):
    settings.set("vision", {"model": "m"})
    settings.set("scoring", {"semantic_weight": 0.3})
    assert settings.all() == {
        "vision": {"model": "m"},
        "scoring": {"semantic_weight": 0.3},
    }


def test_all_empty_by_default(settings):
    assert settings.all() == {}


class TestParseBool:
    """parse_bool keeps string booleans from flipping via bool() (H1)."""

    def test_json_booleans_pass_through(self):
        assert parse_bool(True) is True
        assert parse_bool(False) is False

    def test_string_false_is_not_true(self):
        # The bug this guards against: bool("false") == True.
        assert parse_bool("false") is False
        assert parse_bool("FALSE") is False
        assert parse_bool(" false ") is False
        assert parse_bool("no") is False
        assert parse_bool("off") is False
        assert parse_bool("") is False

    def test_string_true_variants(self):
        assert parse_bool("true") is True
        assert parse_bool("1") is True
        assert parse_bool("yes") is True
        assert parse_bool("ON") is True

    def test_numbers_map_to_nonzero(self):
        assert parse_bool(1) is True
        assert parse_bool(0) is False
        assert parse_bool(2.5) is True

    def test_none_and_unknown_fall_back_to_default(self):
        assert parse_bool(None) is True
        assert parse_bool(None, default=False) is False
        assert parse_bool("maybe") is True
        assert parse_bool({"x": 1}, default=False) is False
