"""Tests for the key-value settings store."""

from __future__ import annotations

from pathlib import Path

import pytest

from spmanager.api.settings import SettingsStore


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
