"""Tests for prompt construction."""

from __future__ import annotations

from spmanager.models import MediaType
from spmanager.vision.prompts import (
    ANALYSIS_INSTRUCTIONS,
    LANGUAGE_NAMES,
    build_analysis_messages,
    language_directive,
)
from tests.conftest import make_item


def test_messages_have_system_and_user_roles():
    item = make_item("a")
    messages = build_analysis_messages(item, ["Zm9v"])
    assert [m["role"] for m in messages] == ["system", "user"]
    assert messages[0]["content"] == ANALYSIS_INSTRUCTIONS


def test_user_content_contains_image_parts():
    item = make_item("a")
    messages = build_analysis_messages(item, ["Zm9v", "YmFy"])
    content = messages[1]["content"]
    image_parts = [p for p in content if p.get("type") == "image_url"]
    assert len(image_parts) == 2
    assert image_parts[0]["image_url"]["url"].startswith("data:image/jpeg;base64,Zm9v")


def test_context_includes_filename_and_duration():
    item = make_item("v1", media_type=MediaType.VIDEO, duration_seconds=12.5)
    messages = build_analysis_messages(item, ["Zm9v"])
    context_parts = [p for p in messages[1]["content"] if p.get("type") == "text"]
    context_text = context_parts[-1]["text"]
    assert "video" in context_text
    assert "v1.mp4" in context_text
    assert "12.5s" in context_text


def test_instructions_mention_required_json_keys():
    for key in ("quality_score", "relevance_score", "description", "tags", "issues"):
        assert key in ANALYSIS_INSTRUCTIONS


def test_language_directive_empty_for_unknown_or_missing():
    assert language_directive(None) == ""
    assert language_directive("") == ""
    assert language_directive("klingon") == ""


def test_language_directive_names_supported_language():
    directive = language_directive("hu")
    assert "Hungarian" in directive
    assert "description" in directive
    assert "tags" in directive
    # JSON keys and the issues enum must stay English.
    assert "English" in directive


def test_build_messages_with_language_appends_directive():
    item = make_item("a")
    messages = build_analysis_messages(item, ["Zm9v"], language="hu")
    system_text = messages[0]["content"]
    assert system_text.startswith(ANALYSIS_INSTRUCTIONS)
    assert "Hungarian" in system_text
    # The first user text part carries the same instructions.
    first_user_text = messages[1]["content"][0]["text"]
    assert "Hungarian" in first_user_text


def test_build_messages_without_language_is_unchanged():
    item = make_item("a")
    messages = build_analysis_messages(item, ["Zm9v"])
    assert messages[0]["content"] == ANALYSIS_INSTRUCTIONS


def test_language_names_cover_ui_locales():
    # Every locale offered in the web UI must have a prompt language name.
    for code in ("en", "hu"):
        assert code in LANGUAGE_NAMES
