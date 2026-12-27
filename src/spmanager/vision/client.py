"""Minimal OpenAI-compatible vision chat client.

Stdlib-only HTTP (ADR-0009) with an injectable transport so tests run without
a real inference server. Works against any server exposing
``POST /v1/chat/completions`` (llama.cpp, Ollama, vLLM, LM Studio, ...).
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Protocol


class VisionError(RuntimeError):
    """Raised when the vision endpoint cannot produce a usable response."""


@dataclass(frozen=True)
class VisionConfig:
    """Connection settings for one OpenAI-compatible endpoint.

    ``base_url`` should point at a LAN-local server in the default setup;
    nothing here is hardcoded to any specific machine (public repo rule).
    """

    base_url: str = "http://localhost:8080/v1"
    api_key: str | None = None
    model: str = "local-vision-model"
    timeout_seconds: float = 60.0
    max_retries: int = 2
    retry_backoff_seconds: float = 1.0


class VisionTransport(Protocol):
    """Performs one POST and returns the parsed JSON body."""

    def post_json(
        self, url: str, payload: dict[str, Any], headers: dict[str, str]
    ) -> dict[str, Any]: ...


class UrllibTransport:
    """Default transport built on urllib (stdlib only)."""

    def post_json(
        self, url: str, payload: dict[str, Any], headers: dict[str, str]
    ) -> dict[str, Any]:
        body = json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(url, data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=60) as response:  # noqa: S310
                raw = response.read().decode("utf-8")
        except (urllib.error.URLError, OSError) as exc:
            raise VisionError(f"request to {url} failed: {exc}") from exc
        try:
            parsed: object = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise VisionError(f"non-JSON response from {url}") from exc
        if not isinstance(parsed, dict):
            raise VisionError(f"unexpected JSON shape from {url}")
        return parsed


@dataclass
class VisionClient:
    """Chat-completions client with bounded retries on transient errors."""

    config: VisionConfig = field(default_factory=VisionConfig)
    transport: VisionTransport = field(default_factory=UrllibTransport)
    _sleep: Any = field(default=time.sleep, repr=False)

    def list_models(self) -> list[str]:
        """Query ``GET /models`` and return the available model ids.

        Used by the settings UI to verify connectivity and offer the real
        model names instead of guessing.
        """
        headers: dict[str, str] = {}
        if self.config.api_key:
            headers["Authorization"] = f"Bearer {self.config.api_key}"
        url = f"{self.config.base_url.rstrip('/')}/models"
        request = urllib.request.Request(url, headers=headers, method="GET")  # noqa: S310
        try:
            with urllib.request.urlopen(request, timeout=15) as response:  # noqa: S310
                raw = response.read().decode("utf-8")
        except (urllib.error.URLError, OSError) as exc:
            raise VisionError(f"request to {url} failed: {exc}") from exc
        try:
            parsed: object = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise VisionError(f"non-JSON response from {url}") from exc
        data = parsed.get("data") if isinstance(parsed, dict) else None
        if not isinstance(data, list):
            raise VisionError("unexpected /models response shape")
        models: list[str] = []
        for entry in data:
            if isinstance(entry, dict) and isinstance(entry.get("id"), str):
                models.append(entry["id"])
        return models

    def chat(self, messages: list[dict[str, Any]], *, response_format_json: bool = True) -> str:
        """Send a chat request and return the assistant message content."""
        payload: dict[str, Any] = {"model": self.config.model, "messages": messages}
        if response_format_json:
            payload["response_format"] = {"type": "json_object"}
        headers = {"Content-Type": "application/json"}
        if self.config.api_key:
            headers["Authorization"] = f"Bearer {self.config.api_key}"

        url = f"{self.config.base_url.rstrip('/')}/chat/completions"
        last_error: VisionError | None = None
        for attempt in range(self.config.max_retries + 1):
            try:
                data = self.transport.post_json(url, payload, headers)
            except VisionError as exc:
                last_error = exc
                if attempt < self.config.max_retries:
                    self._sleep(self.config.retry_backoff_seconds * (attempt + 1))
                    continue
                raise
            content = _extract_content(data)
            if content is None:
                last_error = VisionError("response missing choices/content")
                if attempt < self.config.max_retries:
                    self._sleep(self.config.retry_backoff_seconds * (attempt + 1))
                    continue
                raise last_error
            return content
        raise last_error or VisionError("vision request failed")


def _extract_content(data: dict[str, Any]) -> str | None:
    choices = data.get("choices")
    if not isinstance(choices, list) or not choices:
        return None
    message = choices[0].get("message") if isinstance(choices[0], dict) else None
    if not isinstance(message, dict):
        return None
    content = message.get("content")
    return content if isinstance(content, str) else None
