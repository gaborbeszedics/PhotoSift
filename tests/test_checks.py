"""Tests for the technical quality checks."""

from __future__ import annotations

import pytest

from spmanager.checks import (
    CheckConfig,
    check_black_frame,
    check_blur,
    check_corruption,
    check_exposure,
    check_resolution,
    check_video_duration,
    run_technical_checks,
)
from spmanager.models import MediaType


class TestVideoDuration:
    def test_none_passes_neutrally(self):
        r = check_video_duration(None)
        assert r.passed is True
        assert r.score == 0.5
        assert r.details["reason"] == "unknown_duration"

    @pytest.mark.parametrize("duration", [0.1, 1.0, 4.9])
    def test_too_short_fails(self, duration):
        r = check_video_duration(duration)
        assert r.passed is False
        assert r.score == 0.0
        assert r.details["reason"] == "too_short"

    def test_suspiciously_long_fails(self):
        r = check_video_duration(4 * 3600)
        assert r.passed is False
        assert r.score == 0.25
        assert r.details["reason"] == "suspiciously_long"

    @pytest.mark.parametrize("duration,expected_min", [(5.0, 0.0), (30.0, 0.4), (60.0, 1.0)])
    def test_normal_scores_ramp(self, duration, expected_min):
        r = check_video_duration(duration)
        assert r.passed is True
        assert r.score >= expected_min - 1e-9

    def test_custom_threshold(self):
        cfg = CheckConfig(min_video_duration_seconds=30.0)
        assert check_video_duration(10.0, cfg).passed is False
        assert check_video_duration(45.0, cfg).passed is True


class TestResolution:
    def test_none_passes_neutrally(self):
        r = check_resolution(None, None)
        assert r.passed is True and r.score == 0.5

    @pytest.mark.parametrize("w,h", [(10, 10), (63, 5000), (5000, 20)])
    def test_too_small_fails(self, w, h):
        r = check_resolution(w, h)
        assert r.passed is False
        assert r.score == 0.0

    def test_full_hd_passes_with_high_score(self):
        r = check_resolution(1920, 1080)
        assert r.passed is True
        assert r.score == pytest.approx(1.0)

    def test_score_scales_with_smaller_side(self):
        small = check_resolution(540, 960)
        large = check_resolution(1080, 1920)
        assert small.score < large.score


class TestBlackFrame:
    def test_none_passes_neutrally(self):
        r = check_black_frame(None, None)
        assert r.passed is True and r.score == 0.5

    def test_uniform_darkness_is_black(self):
        r = check_black_frame(luma_mean=8.0, luma_std=1.0)
        assert r.passed is False
        assert r.score == 0.0

    def test_dark_but_varied_passes(self):
        # Low mean but high std => real content in shadow, not a black frame.
        r = check_black_frame(luma_mean=8.0, luma_std=30.0)
        assert r.passed is True

    def test_bright_frame_passes(self):
        r = check_black_frame(luma_mean=128.0, luma_std=60.0)
        assert r.passed is True and r.score == 1.0


class TestBlur:
    def test_none_passes_neutrally(self):
        r = check_blur(None)
        assert r.passed is True and r.score == 0.5

    @pytest.mark.parametrize("variance", [0.0, 10.0, 99.0])
    def test_low_variance_fails(self, variance):
        r = check_blur(variance)
        assert r.passed is False
        assert 0.0 <= r.score < 1.0

    def test_sharp_passes_with_high_score(self):
        r = check_blur(5000.0)
        assert r.passed is True
        assert r.score > 0.9

    def test_score_monotonic_in_variance(self):
        scores = [check_blur(v).score for v in (1, 50, 100, 500, 5000)]
        assert scores == sorted(scores)


class TestExposure:
    def test_none_passes_neutrally(self):
        r = check_exposure(None, None)
        assert r.passed is True and r.score == 0.5

    def test_underexposed_fails(self):
        r = check_exposure(y_min=0.0, y_max=40.0)
        assert r.passed is False
        assert r.details["reason"] == "underexposed"

    def test_overexposed_fails(self):
        r = check_exposure(y_min=235.0, y_max=255.0)
        assert r.passed is False
        assert r.details["reason"] == "overexposed"

    def test_normal_passes_with_span_score(self):
        r = check_exposure(y_min=10.0, y_max=240.0)
        assert r.passed is True
        assert r.score == pytest.approx(1.0)

    def test_narrow_span_scores_lower(self):
        wide = check_exposure(10.0, 240.0)
        narrow = check_exposure(100.0, 150.0)
        assert narrow.score < wide.score


class TestCorruption:
    def test_none_passes_neutrally(self):
        r = check_corruption(None)
        assert r.passed is True and r.score == 0.5

    def test_undecodable_fails(self):
        r = check_corruption(False)
        assert r.passed is False and r.score == 0.0

    def test_decodable_passes(self):
        r = check_corruption(True)
        assert r.passed is True and r.score == 1.0


class TestRunTechnicalChecks:
    def test_photo_skips_duration_check(self):
        names = {r.check_name for r in run_technical_checks(MediaType.PHOTO)}
        assert "video_duration" not in names
        assert {"resolution", "black_frame", "blur", "exposure", "corruption"} <= names

    def test_video_includes_duration_check(self):
        results = run_technical_checks(MediaType.VIDEO, duration_seconds=2.0)
        names = {r.check_name for r in results}
        assert "video_duration" in names
        duration_result = next(r for r in results if r.check_name == "video_duration")
        assert duration_result.passed is False

    def test_all_results_have_valid_scores(self):
        results = run_technical_checks(
            MediaType.VIDEO, duration_seconds=30.0, width=1920, height=1080
        )
        for r in results:
            assert 0.0 <= r.score <= 1.0
