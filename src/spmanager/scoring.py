"""Scoring engine v1 (Q07): weighted aggregation + hard rules + categories.

Combines technical check results and (optionally) the semantic analysis into
a single transparent score and a review category. Pure logic — fully unit
testable, no I/O.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass, field

from .models import CheckResult
from .vision.analysis import SemanticAnalysis


class Category(enum.Enum):
    """Review category assigned to a scored item."""

    KEEP = "keep"
    REVIEW = "review"
    DISCARD_CANDIDATE = "discard-candidate"


# Default weights per technical check (must sum with semantic weight to 1.0
# after normalization; missing checks are simply skipped and weights renormalized).
DEFAULT_CHECK_WEIGHTS: dict[str, float] = {
    "resolution": 0.15,
    "corruption": 0.20,
    "video_duration": 0.15,
    "black_frame": 0.20,
    "blur": 0.15,
    "exposure": 0.15,
}

DEFAULT_SEMANTIC_WEIGHT = 0.30


@dataclass(frozen=True)
class ScoringConfig:
    """Tunable scoring parameters (conservative v1 defaults)."""

    check_weights: dict[str, float] = field(default_factory=lambda: dict(DEFAULT_CHECK_WEIGHTS))
    semantic_weight: float = DEFAULT_SEMANTIC_WEIGHT
    keep_threshold: float = 0.65
    review_threshold: float = 0.40


@dataclass(frozen=True)
class ItemScore:
    """Final score for one media item."""

    total_score: float
    category: Category
    hard_rule_triggered: str | None = None
    contributions: dict[str, float] = field(default_factory=dict)


def _semantic_score(analysis: SemanticAnalysis | None) -> float | None:
    if analysis is None:
        return None
    # Relevance dominates; quality is a secondary signal.
    return 0.7 * analysis.relevance_score + 0.3 * analysis.quality_score


def score_item(
    check_results: list[CheckResult],
    semantic: SemanticAnalysis | None = None,
    config: ScoringConfig = ScoringConfig(),
) -> ItemScore:
    """Aggregate check results (+ optional semantic analysis) into a score."""
    contributions: dict[str, float] = {}
    weighted_sum = 0.0
    weight_total = 0.0

    for result in check_results:
        weight = config.check_weights.get(result.check_name)
        if weight is None:
            continue
        contributions[result.check_name] = result.score * weight
        weighted_sum += result.score * weight
        weight_total += weight

    sem = _semantic_score(semantic)
    if sem is not None:
        contributions["semantic"] = sem * config.semantic_weight
        weighted_sum += sem * config.semantic_weight
        weight_total += config.semantic_weight

    # Hard rules override the weighted score entirely.
    hard_rule = _hard_rule(check_results, semantic)
    if hard_rule is not None:
        return ItemScore(
            total_score=0.0,
            category=Category.DISCARD_CANDIDATE,
            hard_rule_triggered=hard_rule,
            contributions=contributions,
        )

    total = weighted_sum / weight_total if weight_total > 0 else 0.5

    if total >= config.keep_threshold:
        category = Category.KEEP
    elif total >= config.review_threshold:
        category = Category.REVIEW
    else:
        category = Category.DISCARD_CANDIDATE

    return ItemScore(total_score=round(total, 4), category=category, contributions=contributions)


def _hard_rule(check_results: list[CheckResult], semantic: SemanticAnalysis | None) -> str | None:
    """Rules that force DISCARD_CANDIDATE regardless of the weighted score."""
    by_name = {r.check_name: r for r in check_results}

    corruption = by_name.get("corruption")
    if corruption is not None and not corruption.passed:
        return "undecodable_file"

    black = by_name.get("black_frame")
    if black is not None and not black.passed:
        return "black_frame"

    duration = by_name.get("video_duration")
    if (
        duration is not None
        and not duration.passed
        and duration.details.get("reason") == "too_short"
    ):
        return "too_short_video"

    if semantic is not None and "accidental" in semantic.issues and semantic.relevance_score < 0.2:
        return "accidental_shot"

    return None
