"""Tests for the OpenAI-compatible vision client."""

from __future__ import annotations

from typing import Any

import pytest

from spmanager.vision.client import UrllibTransport, VisionClient, VisionConfig, VisionError


class FakeTransport:
    def __init__(self, responses: list[dict[str, Any] | Exception]) -> None:
        self._responses = list(responses)
        self.calls: list[tuple[str, dict[str, Any], dict[str, str]]] = []

    def post_json(self, url, payload, headers):
        self.calls.append((url, payload, headers))
        response = self._responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


def chat_response(content: str) -> dict[str, Any]:
    return {"choices": [{"message": {"role": "assistant", "content": content}}]}


def make_client(responses, **config_kwargs) -> tuple[VisionClient, FakeTransport]:
    config = VisionConfig(**config_kwargs)
    transport = FakeTransport(responses)
    sleeps: list[float] = []
    client = VisionClient(config, transport=transport, _sleep=sleeps.append)
    return client, transport


def test_chat_returns_content():
    client, _ = make_client([chat_response("hello")])
    assert client.chat([{"role": "user", "content": "hi"}]) == "hello"


def test_chat_sends_json_response_format_and_url():
    client, transport = make_client([chat_response("ok")], base_url="http://nas.local:8080/v1/")
    client.chat([{"role": "user", "content": "hi"}])
    url, payload, _ = transport.calls[0]
    assert url == "http://nas.local:8080/v1/chat/completions"
    assert payload["response_format"] == {"type": "json_object"}


def test_chat_without_json_format():
    client, transport = make_client([chat_response("ok")])
    client.chat([{"role": "user", "content": "hi"}], response_format_json=False)
    _, payload, _ = transport.calls[0]
    assert "response_format" not in payload


def test_api_key_header_sent_when_configured():
    client, transport = make_client([chat_response("ok")], api_key="secret123")
    client.chat([{"role": "user", "content": "hi"}])
    _, _, headers = transport.calls[0]
    assert headers["Authorization"] == "Bearer secret123"


def test_no_auth_header_without_api_key():
    client, transport = make_client([chat_response("ok")])
    client.chat([{"role": "user", "content": "hi"}])
    _, _, headers = transport.calls[0]
    assert "Authorization" not in headers


def test_retries_on_transient_error_then_succeeds():
    client, transport = make_client(
        [VisionError("boom"), chat_response("recovered")], max_retries=2
    )
    assert client.chat([{"role": "user", "content": "hi"}]) == "recovered"
    assert len(transport.calls) == 2


def test_raises_after_max_retries():
    client, transport = make_client(
        [VisionError("e1"), VisionError("e2"), VisionError("e3")], max_retries=2
    )
    with pytest.raises(VisionError):
        client.chat([{"role": "user", "content": "hi"}])
    assert len(transport.calls) == 3


def test_missing_content_retried_then_raises():
    client, _ = make_client([{"choices": []}, {"choices": []}], max_retries=1)
    with pytest.raises(VisionError, match="missing choices"):
        client.chat([{"role": "user", "content": "hi"}])


def test_backoff_sleeps_increase():
    sleeps: list[float] = []
    transport = FakeTransport([VisionError("e1"), VisionError("e2"), chat_response("ok")])
    client = VisionClient(
        VisionConfig(retry_backoff_seconds=0.5, max_retries=2),
        transport=transport,
        _sleep=sleeps.append,
    )
    client.chat([{"role": "user", "content": "hi"}])
    assert sleeps == [0.5, 1.0]


def test_urllib_transport_constructible():
    # Smoke test: real HTTP is covered on-device.
    assert hasattr(UrllibTransport(), "post_json")
