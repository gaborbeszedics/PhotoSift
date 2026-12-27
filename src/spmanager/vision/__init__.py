"""AI semantic analysis layer (Phase 2).

OpenAI-compatible vision client, prompt construction, response parsing with
caching, and graceful fallback to technical-only mode when the endpoint is
unavailable.
"""

from .analysis import SemanticAnalysis, VisionAnalyzer, parse_analysis_response
from .client import UrllibTransport, VisionClient, VisionConfig, VisionError, VisionTransport
from .prompts import (
    ANALYSIS_INSTRUCTIONS,
    LANGUAGE_NAMES,
    build_analysis_messages,
    language_directive,
)

__all__ = [
    "SemanticAnalysis",
    "VisionAnalyzer",
    "parse_analysis_response",
    "UrllibTransport",
    "VisionClient",
    "VisionConfig",
    "VisionError",
    "VisionTransport",
    "ANALYSIS_INSTRUCTIONS",
    "LANGUAGE_NAMES",
    "build_analysis_messages",
    "language_directive",
]
