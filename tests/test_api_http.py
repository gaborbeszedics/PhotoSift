"""Tests for API request/response primitives."""

from __future__ import annotations

import pytest

from spmanager.api.http import ApiError, Request, Response


class TestRequestCreate:
    def test_normalizes_method_and_headers(self):
        request = Request.create("get", "/api/items", headers={"Content-Type": "text/plain"})
        assert request.method == "GET"
        assert request.headers["content-type"] == "text/plain"

    def test_flattens_query_string(self):
        request = Request.create("GET", "/x", "a=1&b=2&a=3")
        assert request.query == {"a": "1", "b": "2"}

    def test_empty_defaults(self):
        request = Request.create("POST", "/x")
        assert request.query == {}
        assert request.headers == {}
        assert request.body == b""


class TestRequestJson:
    def test_parses_valid_json(self):
        request = Request.create("POST", "/x", body=b'{"a": 1}')
        assert request.json() == {"a": 1}

    def test_empty_body_raises_400(self):
        with pytest.raises(ApiError) as exc_info:
            Request.create("POST", "/x").json()
        assert exc_info.value.status == 400

    def test_invalid_json_raises_400(self):
        with pytest.raises(ApiError) as exc_info:
            Request.create("POST", "/x", body=b"not json").json()
        assert exc_info.value.status == 400


class TestBearerToken:
    def test_extracts_token(self):
        request = Request.create("GET", "/x", headers={"Authorization": "Bearer abc123"})
        assert request.bearer_token() == "abc123"

    def test_case_insensitive_scheme(self):
        request = Request.create("GET", "/x", headers={"authorization": "bearer tok"})
        assert request.bearer_token() == "tok"

    def test_missing_header_returns_none(self):
        assert Request.create("GET", "/x").bearer_token() is None

    def test_empty_token_returns_none(self):
        request = Request.create("GET", "/x", headers={"Authorization": "Bearer "})
        assert request.bearer_token() is None


class TestResponseHelpers:
    def test_json_serializes_payload(self):
        response = Response.json({"a": 1})
        assert response.status == 200
        assert response.body == b'{"a": 1}'
        assert "application/json" in response.headers["Content-Type"]

    def test_text_with_extra_headers(self):
        response = Response.text("hi", content_type="text/csv", extra_headers={"X-A": "1"})
        assert response.body == b"hi"
        assert response.headers["Content-Type"] == "text/csv"
        assert response.headers["X-A"] == "1"

    def test_sse_sets_stream_and_content_type(self):
        def events():
            yield b"data: x\n\n"

        response = Response.sse(events())
        assert response.stream is not None
        assert response.headers["Content-Type"] == "text/event-stream"
