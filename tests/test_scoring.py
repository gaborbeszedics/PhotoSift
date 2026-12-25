"""Tests for the scoring engine v1."""

from __future__ import annotations

from spmanager.models import CheckResult
from spmanager.scoring import Category, ScoringConfig, score_item
from spmanager.vision.analysis import SemanticAnalysis


def check(name: str, passed: bool, score: float, **details) -> CheckResult:
    return CheckResult(name, passed, score, details)


GOOD_RESULTS = [
    check("resolution", True, 1.0),
    check("corruption", True, 1.0),
    check("black_frame", True, 1.0),
    check("blur", True, 0.9),
    check("exposure", True, 0.9),
]


class TestWeightedAggregation:
    def test_all_good_scores_keep(self):
        score = score_item(GOOD_RESULTS)
        assert score.category is Category.KEEP
        assert score.total_score > 0.65

    def test_missing_checks_renormalize_weights(self):
        # Only resolution + corruption present; weights renormalize to 1.0.
        score = score_item([check("resolution", True, 1.0), check("corruption", True, 1.0)])
        assert score.total_score == 1.0

    def test_no_checks_defaults_neutral(self):
        score = score_item([])
        assert score.total_score == 0.5
        assert score.category is Category.REVIEW

    def test_unknown_check_ignored(self):
        score = score_item(GOOD_RESULTS + [check("mystery", True, 0.0)])
        assert score.total_score > 0.65

    def test_contributions_recorded(self):
        score = score_item(GOOD_RESULTS)
        assert "resolution" in score.contributions
        assert all(c >= 0.0 for c in score.contributions.values())


class TestSemanticIntegration:
    def _semantic(self, relevance: float, quality: float = 0.8) -> SemanticAnalysis:
        return SemanticAnalysis(quality, relevance, "desc", ("tag",), ())

    def test_high_relevance_pushes_to_keep(self):
        mediocre = [check("resolution", True, 0.5), check("blur", True, 0.5)]
        without = score_item(mediocre)
        with_semantic = score_item(mediocre, self._semantic(1.0))
        assert with_semantic.total_score > without.total_score

    def test_low_relevance_pulls_down(self):
        good = GOOD_RESULTS
        high = score_item(good, self._semantic(1.0))
        low = score_item(good, self._semantic(0.0))
        assert high.total_score > low.total_score


class TestHardRules:
    def test_corruption_forces_discard(self):
        results = GOOD_RESULTS + [check("corruption", False, 0.0)]
        score = score_item(results)
        assert score.category is Category.DISCARD_CANDIDATE
        assert score.hard_rule_triggered == "undecodable_file"
        assert score.total_score == 0.0

    def test_black_frame_forces_discard(self):
        results = [r for r in GOOD_RESULTS if r.check_name != "black_frame"]
        results.append(check("black_frame", False, 0.0))
        score = score_item(results)
        assert score.category is Category.DISCARD_CANDIDATE
        assert score.hard_rule_triggered == "black_frame"

    def test_too_short_video_forces_discard(self):
        results = GOOD_RESULTS + [
            check("video_duration", False, 0.0, reason="too_short"),
        ]
        score = score_item(results)
        assert score.hard_rule_triggered == "too_short_video"

    def test_long_video_not_hard_rule(self):
        results = GOOD_RESULTS + [
            check("video_duration", False, 0.25, reason="suspiciously_long"),
        ]
        score = score_item(results)
        assert score.hard_rule_triggered is None

    def test_accidental_shot_with_low_relevance_forces_discard(self):
        semantic = SemanticAnalysis(0.5, 0.1, "desc", (), ("accidental",))
        score = score_item(GOOD_RESULTS, semantic)
        assert score.category is Category.DISCARD_CANDIDATE
        assert score.hard_rule_triggered == "accidental_shot"

    def test_accidental_issue_alone_not_hard_rule(self):
        semantic = SemanticAnalysis(0.5, 0.6, "desc", (), ("accidental",))
        score = score_item(GOOD_RESULTS, semantic)
        assert score.hard_rule_triggered is None


class TestCategoryThresholds:
    def test_custom_thresholds(self):
        config = ScoringConfig(keep_threshold=0.9, review_threshold=0.7)
        results = [check("resolution", True, 0.8), check("corruption", True, 0.8)]
        score = score_item(results, config=config)
        assert score.category is Category.REVIEW

    def test_boundary_keep(self):
        # resolution=1.0 (w=0.15), corruption=1.0 (w=0.20) => total 1.0 >= keep
        score = score_item([check("resolution", True, 1.0), check("corruption", True, 1.0)])
        assert score.category is Category.KEEP

    def test_boundary_discard(self):
        results = [check("resolution", False, 0.0), check("corruption", True, 1.0)]
        score = score_item(results)
        # 0.20 / 0.35 ≈ 0.571 => review band with defaults
        assert score.category is Category.REVIEW
