"""Tests for semantic analysis parsing, caching, and fallback."""

from __future__ import annotations

import json

import pytest

from spmanager.vision.analysis import (
    SemanticAnalysis,
    VisionAnalyzer,
    encode_frame_jpeg_uri,
    parse_analysis_response,
)
from spmanager.vision.client import VisionError
from tests.conftest import make_item


class FakeClient:
    def __init__(self, response: str | Exception) -> None:
        self._response = response
        self.calls = 0

    def chat(self, messages, *, response_format_json=True):
        self.calls += 1
        if isinstance(self._response, Exception):
            raise self._response
        return self._response


VALID_RESPONSE = json.dumps(
    {
        "quality_score": 0.8,
        "relevance_score": 0.9,
        "description": "A family photo at the park.",
        "tags": ["family", "park", "summer"],
        "issues": [],
    }
)


class TestParseAnalysisResponse:
    def test_valid_response(self):
        analysis = parse_analysis_response(VALID_RESPONSE)
        assert analysis.quality_score == 0.8
        assert analysis.relevance_score == 0.9
        assert analysis.description == "A family photo at the park."
        assert analysis.tags == ("family", "park", "summer")
        assert analysis.issues == ()

    def test_invalid_json_raises(self):
        with pytest.raises(ValueError, match="not valid JSON"):
            parse_analysis_response("not json")

    def test_non_object_raises(self):
        with pytest.raises(ValueError, match="not a JSON object"):
            parse_analysis_response("[1, 2, 3]")

    def test_scores_clamped_to_unit_interval(self):
        analysis = parse_analysis_response(
            json.dumps(
                {
                    "quality_score": 5.0,
                    "relevance_score": -2.0,
                }
            )
        )
        assert analysis.quality_score == 1.0
        assert analysis.relevance_score == 0.0

    def test_missing_scores_default_neutral(self):
        analysis = parse_analysis_response("{}")
        assert analysis.quality_score == 0.5
        assert analysis.relevance_score == 0.5

    def test_unknown_issues_filtered(self):
        analysis = parse_analysis_response(
            json.dumps(
                {
                    "quality_score": 0.5,
                    "relevance_score": 0.5,
                    "issues": ["blurry", "made-up-issue", "dark"],
                }
            )
        )
        assert analysis.issues == ("blurry", "dark")

    def test_tags_lowercased_and_capped(self):
        analysis = parse_analysis_response(
            json.dumps(
                {
                    "quality_score": 0.5,
                    "relevance_score": 0.5,
                    "tags": ["  Family ", "PARK"] + [f"t{i}" for i in range(10)],
                }
            )
        )
        assert len(analysis.tags) == 8
        assert analysis.tags[0] == "family"

    def test_description_truncated(self):
        analysis = parse_analysis_response(
            json.dumps(
                {
                    "quality_score": 0.5,
                    "relevance_score": 0.5,
                    "description": "x" * 1000,
                }
            )
        )
        assert len(analysis.description) == 500


class TestVisionAnalyzer:
    def test_analyze_returns_parsed_analysis(self):
        analyzer = VisionAnalyzer(FakeClient(VALID_RESPONSE))
        analysis = analyzer.analyze(make_item("a"), ["Zm9v"])
        assert isinstance(analysis, SemanticAnalysis)
        assert analysis.relevance_score == 0.9

    def test_no_frames_returns_none(self):
        analyzer = VisionAnalyzer(FakeClient(VALID_RESPONSE))
        assert analyzer.analyze(make_item("a"), []) is None

    def test_endpoint_failure_falls_back_to_none(self):
        analyzer = VisionAnalyzer(FakeClient(VisionError("connection refused")))
        assert analyzer.analyze(make_item("a"), ["Zm9v"]) is None

    def test_garbage_response_falls_back_to_none(self):
        analyzer = VisionAnalyzer(FakeClient("sorry, I cannot help with that"))
        assert analyzer.analyze(make_item("a"), ["Zm9v"]) is None

    def test_cache_hit_avoids_second_call(self):
        cache: dict[str, str] = {}
        client = FakeClient(VALID_RESPONSE)
        analyzer = VisionAnalyzer(
            client,
            cache_get=cache.get,
            cache_put=lambda k, v: cache.__setitem__(k, v),
        )
        item = make_item("a")
        first = analyzer.analyze(item, ["Zm9v"])
        second = analyzer.analyze(item, ["Zm9v"])
        assert client.calls == 1
        assert first == second
        assert "a" in cache

    def test_corrupt_cache_entry_triggers_reanalysis(self):
        cache = {"a": "not json"}
        client = FakeClient(VALID_RESPONSE)
        analyzer = VisionAnalyzer(
            client,
            cache_get=cache.get,
            cache_put=lambda k, v: cache.__setitem__(k, v),
        )
        analysis = analyzer.analyze(make_item("a"), ["Zm9v"])
        assert client.calls == 1
        assert analysis is not None


def test_encode_frame_jpeg_uri():
    import base64

    assert encode_frame_jpeg_uri(b"\xff\xd8") == base64.b64encode(b"\xff\xd8").decode("ascii")
