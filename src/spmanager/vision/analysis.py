"""Semantic analysis orchestration: parse, validate, cache, fallback (Q05)."""

from __future__ import annotations

import base64
import json
import logging
from dataclasses import dataclass, field
from typing import Any

from ..models import MediaItem
from .client import VisionClient, VisionError
from .prompts import build_analysis_messages

logger = logging.getLogger(__name__)

_VALID_ISSUES = {
    "blurry",
    "dark",
    "overexposed",
    "accidental",
    "duplicate-looking",
    "no-subject",
    "text-only",
}


@dataclass(frozen=True)
class SemanticAnalysis:
    """Validated result of one vision-model analysis."""

    quality_score: float
    relevance_score: float
    description: str
    tags: tuple[str, ...]
    issues: tuple[str, ...] = field(default_factory=tuple)


def _clamp01(value: object) -> float:
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return 0.5
    return max(0.0, min(1.0, number))


def parse_analysis_response(text: str) -> SemanticAnalysis:
    """Parse and validate the model's JSON response.

    Raises :class:`ValueError` when the payload is unusable; callers decide
    whether to fall back to technical-only mode.
    """
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"model response is not valid JSON: {exc}") from exc
    if not isinstance(payload, dict):
        raise ValueError("model response is not a JSON object")

    quality = _clamp01(payload.get("quality_score"))
    relevance = _clamp01(payload.get("relevance_score"))
    description = str(payload.get("description", ""))[:500]

    raw_tags = payload.get("tags")
    tags: tuple[str, ...] = ()
    if isinstance(raw_tags, list):
        tags = tuple(str(t).strip().lower() for t in raw_tags if str(t).strip())[:8]

    raw_issues = payload.get("issues")
    issues: tuple[str, ...] = ()
    if isinstance(raw_issues, list):
        issues = tuple(i for i in raw_issues if i in _VALID_ISSUES)

    return SemanticAnalysis(
        quality_score=quality,
        relevance_score=relevance,
        description=description,
        tags=tags,
        issues=issues,
    )


class VisionAnalyzer:
    """Analyzes media items via a vision endpoint with caching and fallback.

    When the endpoint is unreachable or returns garbage, ``analyze`` returns
    ``None`` — the pipeline then continues in technical-only mode (Phase 2
    exit criterion). Results are cached by item id + fingerprint so unchanged
    items are never re-analyzed.
    """

    def __init__(
        self,
        client: VisionClient,
        *,
        cache_get: Any = None,
        cache_put: Any = None,
        response_language: str | None = None,
    ) -> None:
        self._client = client
        self._cache_get = cache_get
        self._cache_put = cache_put
        #: Language code (e.g. "hu") requested for free-text fields, or None to
        #: let the model use its default. Resolved from settings at scan time.
        self._response_language = response_language

    def analyze(
        self,
        item: MediaItem,
        frames_base64: list[str],
        *,
        cache_key: str | None = None,
        cache_get: Any = None,
        cache_put: Any = None,
        use_cache: bool = True,
    ) -> SemanticAnalysis | None:
        """Analyze one item; returns None when semantic analysis is unavailable.

        ``cache_get``/``cache_put`` override the constructor-provided cache
        callbacks for this call (used by the scanner to plug in SQLite).
        ``use_cache=False`` skips both reading and writing the cache, forcing
        a fresh model call (single-item re-analysis).
        """
        if not frames_base64:
            return None

        cache_get = cache_get if cache_get is not None else self._cache_get
        cache_put = cache_put if cache_put is not None else self._cache_put
        key = cache_key or item.item_id
        if use_cache and cache_get is not None:
            cached = cache_get(key)
            if cached is not None:
                try:
                    return parse_analysis_response(cached)
                except ValueError:
                    logger.warning("cached analysis for %s is corrupt; re-analyzing", key)

        messages = build_analysis_messages(item, frames_base64, language=self._response_language)
        try:
            raw = self._client.chat(messages)
            analysis = parse_analysis_response(raw)
        except (VisionError, ValueError) as exc:
            logger.warning("semantic analysis unavailable for %s: %s", item.path, exc)
            return None

        if cache_put is not None:
            cache_put(
                key,
                json.dumps(
                    {
                        "quality_score": analysis.quality_score,
                        "relevance_score": analysis.relevance_score,
                        "description": analysis.description,
                        "tags": list(analysis.tags),
                        "issues": list(analysis.issues),
                    }
                ),
            )
        return analysis


def encode_frame_jpeg_uri(frame_bytes: bytes) -> str:
    """Encode raw frame bytes as a base64 string for the message payload."""
    return base64.b64encode(frame_bytes).decode("ascii")
